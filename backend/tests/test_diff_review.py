"""差异复核单跨模块场景测试：同设备两笔预测、核对快照、送审幂等、漂移阻断与签字回查。"""
from __future__ import annotations

import uuid

import pytest

from app.services import SERVICES
from app.services.diff_review import gateway, sync_review_record
from app.store import store


@pytest.fixture(autouse=True)
def gateway_connected():
    gateway.set_connected(True)
    yield
    gateway.set_connected(True)


def _create_prediction(code: str, device: str, bases, confidence: str = "0.5") -> dict:
    svc = SERVICES["prediction"]
    entry, missing = svc.create_entry(
        {
            "预测编号": code,
            "设备编号": device,
            "预测故障": f"{code} 故障",
            "置信度值": confidence,
            "负责人": "运维员",
            "分类依据": bases,
        }
    )
    assert entry is not None and not missing
    return entry


def _pair_codes():
    suffix = uuid.uuid4().hex[:8]
    device = f"PUMP-{suffix}"
    p17 = _create_prediction(f"P17-{suffix}", device, ["振动异常"], "1")
    p18 = _create_prediction(f"P18-{suffix}", device, ["振动异常", "绝缘"], "0.5")
    other = _create_prediction(f"P99-{suffix}", f"PUMP-OTHER-{suffix}", ["振动异常"], "0.9")
    return device, p17, p18, other


def test_compare_requires_same_device_and_reports_diff():
    svc = SERVICES["diff_review"]
    device, p17, p18, other = _pair_codes()
    ok = svc.compare(p17["预测编号"], p18["预测编号"])
    assert ok["ok"] is True
    comp = ok["comparison"]
    assert comp["device"] == device
    assert comp["confidence_compare"] == {"a": 1.0, "b": 0.5}
    assert comp["basis_diff"]["only_b"] == ["绝缘"]

    bad = svc.compare(p17["预测编号"], other["预测编号"])
    assert bad["ok"] is False and "同一台设备" in bad["message"]


def test_ticket_binding_check_submit_drift_sign_archive():
    svc = SERVICES["diff_review"]
    device, p17, p18, _ = _pair_codes()
    code_a, code_b = p17["预测编号"], p18["预测编号"]

    # 跨设备建单被拒
    cross = svc.create_ticket(
        {"a": code_a, "b": "P99-" + code_b.split("-", 1)[1],
         "checked_basis": [{"预测编号": code_a, "basis": "振动异常"}]}
    )
    # P99 属于另一台设备（后缀相同但设备名不同），应拒绝
    assert cross["ok"] is False and "同一台设备" in cross["message"]

    created = svc.create_ticket(
        {
            "a": code_a,
            "b": code_b,
            "by": "运维员-小李",
            "checked_basis": [
                {"预测编号": code_a, "basis": "振动异常"},
                {"预测编号": code_b, "basis": "绝缘"},
            ],
        }
    )
    assert created["ok"] is True, created
    ticket = created["ticket"]
    tid = ticket["id"]
    assert ticket["status"] == "已核对"
    assert {(i["预测编号"], i["basis"]) for i in ticket["checked_basis"]} == {
        (code_a, "振动异常"),
        (code_b, "绝缘"),
    }

    # 核对不属于该预测的依据被拒
    bad_check = svc.check_ticket(tid, [{"预测编号": code_b, "basis": "润滑不良"}])
    assert bad_check["ok"] is False

    # 送审并立即收到受理答复
    submitted = svc.submit_ticket(tid)
    assert submitted["ok"] is True, submitted
    sub = submitted["submission"]
    sno = sub["送审号"]
    assert sub["status"] == "已受理" and sub["reply"]["type"] == "送审受理答复"
    assert svc.detail(tid)["handlability"]["processable_now"] is True

    # P18 重新推断更正为润滑不良
    reinf = SERVICES["prediction"].reinfer_by_code(
        code_b, {"分类依据": ["振动异常", "润滑不良"]}
    )
    assert reinf[0] is not None and "润滑不良" in reinf[0]["分类依据"]

    hand = svc.detail(tid)["handlability"]
    assert hand["processable_now"] is False
    assert hand["recheck_from"] == [code_b]
    assert hand["stale"][0]["added_bases"] == ["润滑不良"]
    assert hand["signable_pair_text"].endswith("绝缘") or "绝缘" in hand["signable_pair_text"]
    assert all("润滑不良" not in e["basis"] for e in hand["signable_evidence"])

    # 工程师领取
    claimed = svc.claim_ticket(tid, "工程师-周工")
    assert claimed["ok"] and claimed["ticket"]["status"] == "已领取"

    # 用未核对的新依据签字被拒
    bad_sign = svc.sign_ticket(
        tid,
        conclusion="尝试带入新依据",
        citations=[{"预测编号": code_a, "basis": "振动异常"},
                    {"预测编号": code_b, "basis": "润滑不良"}],
        engineer="工程师-周工",
    )
    assert bad_sign["ok"] is False
    assert bad_sign["code"] == "CITATION_NOT_CHECKED"
    assert code_b in bad_sign["message"] and "重新核对" in bad_sign["message"]
    assert svc.get_ticket(tid)["sign"] is None

    # 断开答复通道后按原号重试：幂等、不新增送审
    svc.set_gateway(False)
    retry_down = svc.retry_ticket(tid, sno)
    assert retry_down["ok"] is False and retry_down["code"] == "REPLY_CHANNEL_DOWN"
    assert len(svc.get_ticket(tid)["submissions"]) == 1
    assert len(svc.get_ticket(tid)["submissions"][0]["attempts"]) == 2

    # 恢复后原号重试仍只有一笔
    svc.set_gateway(True)
    retry_ok = svc.retry_ticket(tid, sno)
    assert retry_ok["ok"] is True and retry_ok["idempotent"] is True
    ticket_now = svc.get_ticket(tid)
    assert len(ticket_now["submissions"]) == 1
    assert len(ticket_now["submissions"][0]["attempts"]) == 3

    # 用冻结的核对对签字成功
    signed = svc.sign_ticket(
        tid,
        conclusion="对照两次推断，结论关联两笔预测的核对依据：振动异常与绝缘。",
        citations=[{"预测编号": code_a, "basis": "振动异常"},
                   {"预测编号": code_b, "basis": "绝缘"}],
        engineer="工程师-周工",
    )
    assert signed["ok"] is True, signed
    final = signed["ticket"]
    assert final["status"] == "已签字"
    assert {(c["预测编号"], c["basis"]) for c in final["sign"]["citations"]} == {
        (code_a, "振动异常"),
        (code_b, "绝缘"),
    }
    # 当时两笔材料回查：P18 仍是旧依据（含绝缘、不含润滑不良）
    mat_b = final["sign"]["materials_at_sign"]["b"]
    assert mat_b["分类依据"] == ["振动异常", "绝缘"]
    assert final["sign"]["freshness"]["stale_codes"] == [code_b]

    # 同步出的人工研判记录可回查
    mirror = sync_review_record(final)
    assert mirror["研判编号"] == f"REVI-D{tid:04d}"
    assert mirror["status"] == "已确认" and mirror["最终结论"]
    reviews = store.rows("review")
    assert any(r.get("研判编号") == f"REVI-D{tid:04d}" for r in reviews)


def test_one_submission_per_check_version_is_idempotent():
    svc = SERVICES["diff_review"]
    device, p17, p18, _ = _pair_codes()
    created = svc.create_ticket(
        {
            "a": p17["预测编号"], "b": p18["预测编号"],
            "checked_basis": [
                {"预测编号": p17["预测编号"], "basis": "振动异常"},
                {"预测编号": p18["预测编号"], "basis": "绝缘"},
            ],
        }
    )
    tid = created["ticket"]["id"]
    first = svc.submit_ticket(tid)
    # 同一核对版本再次发起送审：幂等返回原送审，不产生第二笔
    second = svc.submit_ticket(tid)
    assert second["ok"] is True and second.get("idempotent") is True
    ticket = svc.get_ticket(tid)
    assert len(ticket["submissions"]) == 1
    assert first["submission"]["送审号"] == second["submission"]["送审号"]
