#!/usr/bin/env python3
"""差异复核单场景的端到端核验脚本（仅用标准库，打在运行中的后端上）。

用法：
    python3 verify_diff_flow.py [BASE_URL]

它按任务叙述走完整条链路：
P17（振动异常，置信度1）→ P18（追加绝缘，置信度0.5）→ 对照核对那一对依据
→ 建差异单（只能同设备）→ 送审受理答复 → P18 重新推断更正为「润滑不良」
→ 工程师领取/核查原送审号 → 未核对新依据不得进入签字 → 断链按原号幂等重试
→ 用冻结的核对对签字 → 按当时两笔材料回查。
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8011"

PASS = 0
FAIL = 0


def call(method: str, path: str, body: dict | None = None, expect_status: int = 200):
    url = f"{BASE}{path}"
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        status = exc.code
    try:
        payload = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        payload = {"_raw": raw}
    assert status == expect_status, f"{method} {path} 状态 {status} != {expect_status}: {raw[:300]}"
    return payload


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} {detail}")


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> int:
    section("0. 健康检查")
    health = call("GET", "/api/health")
    check("后端健康", health.get("ok") is True, str(health))
    check("已注册 diff_review 模块", health.get("modules", 0) >= 21, str(health))

    section("1. 运维员对同一台泵先后登记 P17（振动异常/置信度1）与 P18（追加绝缘/置信度0.5）")
    p17 = call("POST", "/api/prediction", {"values": {
        "预测编号": "P17", "设备编号": "PUMP-01", "预测故障": "泵体振动异常",
        "置信度值": "1", "负责人": "运维员-小李",
        "分类依据": ["振动异常"], "附注": "第一次诊断：输入振动异常",
    }})
    check("P17 登记成功", p17.get("ok") is True, str(p17))
    p17_entry = p17["entry"]
    check("P17 结构化依据=[振动异常]", p17_entry.get("分类依据") == ["振动异常"], str(p17_entry.get("分类依据")))
    check("P17 置信度数值=1", p17_entry.get("置信度数值") == 1.0, str(p17_entry.get("置信度数值")))
    id17 = p17_entry["id"]

    p18 = call("POST", "/api/prediction", {"values": {
        "预测编号": "P18", "设备编号": "PUMP-01", "预测故障": "振动叠加绝缘异常",
        "置信度值": "0.5", "负责人": "运维员-小李",
        "分类依据": "振动异常、绝缘", "附注": "第二次诊断：增加绝缘参数",
    }})
    check("P18 登记成功", p18.get("ok") is True, str(p18))
    p18_entry = p18["entry"]
    check("P18 依据归一化=[振动异常, 绝缘]", p18_entry.get("分类依据") == ["振动异常", "绝缘"],
          str(p18_entry.get("分类依据")))
    check("P18 置信度数值=0.5", p18_entry.get("置信度数值") == 0.5, str(p18_entry.get("置信度数值")))
    id18 = p18_entry["id"]

    p99 = call("POST", "/api/prediction", {"values": {
        "预测编号": "P99", "设备编号": "PUMP-OTHER", "预测故障": "另一台泵",
        "置信度值": "0.9", "分类依据": ["振动异常"],
    }})
    id99 = p99["entry"]["id"]

    section("2. 对照接口核对两次置信度与第二次独有的绝缘")
    cmp1 = call("GET", "/api/diff_review/compare?a=P17&b=P18")
    check("对照返回 ok", cmp1.get("ok") is True, str(cmp1))
    comp = cmp1["comparison"]
    check("同一设备 PUMP-01", comp.get("device") == "PUMP-01", str(comp.get("device")))
    check("两次置信度为 1 和 0.5",
          comp["confidence_compare"] == {"a": 1.0, "b": 0.5}, str(comp["confidence_compare"]))
    check("共同依据=[振动异常]", comp["basis_diff"]["common"] == ["振动异常"], str(comp["basis_diff"]))
    check("第二次独有依据=[绝缘]", comp["basis_diff"]["only_b"] == ["绝缘"], str(comp["basis_diff"]))
    check("P17 无独有依据", comp["basis_diff"]["only_a"] == [], str(comp["basis_diff"]))

    section("3. 差异单只能关联同一台设备的两笔预测")
    bad = call("POST", "/api/diff_review/tickets", {
        "a": "P17", "b": "P99",
        "checked_basis": [{"预测编号": "P17", "basis": "振动异常"},
                          {"预测编号": "P99", "basis": "振动异常"}],
    })
    check("跨设备建单被拒", bad.get("ok") is False and "同一台设备" in bad.get("message", ""), str(bad))

    cross_get = call("GET", f"/api/diff_review/compare?a={id17}&b={id99}")
    check("对照接口也拒绝跨设备", cross_get.get("ok") is False and "同一台设备" in cross_get.get("message", ""),
          str(cross_get))

    section("4. 运维员核对那一对分类依据并生成差异复核单")
    created = call("POST", "/api/diff_review/tickets", {
        "a": "P17", "b": "P18", "by": "运维员-小李",
        "checked_basis": [
            {"预测编号": "P17", "basis": "振动异常"},
            {"预测编号": "P18", "basis": "绝缘"},
        ],
    })
    check("差异单创建成功", created.get("ok") is True, str(created))
    ticket = created["ticket"]
    tid = ticket["id"]
    check("单号 DC-0001", ticket["差异复核单号"] == "DC-0001", ticket.get("差异复核单号"))
    check("状态=已核对", ticket["status"] == "已核对", ticket.get("status"))
    checked = ticket["checked_basis"]
    check("冻结核对对为 P17·振动异常 + P18·绝缘",
          {(i["预测编号"], i["basis"]) for i in checked} == {("P17", "振动异常"), ("P18", "绝缘")},
          str(checked))
    check("核对快照保留 P18 旧材料含绝缘",
          ticket["materials"]["b"]["分类依据"] == ["振动异常", "绝缘"], str(ticket["materials"]["b"]))

    # 未核对的依据不能被登记为核对项
    bad_check = call("POST", f"/api/diff_review/tickets/{tid}/check", {
        "items": [{"预测编号": "P18", "basis": "润滑不良"}]})
    check("核对不存在的依据被拒", bad_check.get("ok") is False, str(bad_check))

    section("5. 发起送审，收到送审受理答复")
    sub = call("POST", f"/api/diff_review/tickets/{tid}/submit", {"by": "运维员-小李"})
    check("送审成功", sub.get("ok") is True, str(sub))
    submission = sub["submission"]
    sno = submission["送审号"]
    check("生成送审号 SS-", sno.startswith("SS-"), sno)
    check("送审状态=已受理", submission["status"] == "已受理", submission.get("status"))
    reply = submission.get("reply") or {}
    check("收到送审受理答复", reply.get("type") == "送审受理答复" and reply.get("accepted") is True, str(reply))
    check("受理答复引用核对对", "振动异常" in reply.get("message", "") and "绝缘" in reply.get("message", ""),
          reply.get("message", ""))
    detail = call("GET", f"/api/diff_review/tickets/{tid}")
    check("单据状态=已受理", detail["ticket"]["status"] == "已受理", detail["ticket"]["status"])
    check("办理核查：变更前可办理", detail["handlability"]["processable_now"] is True,
          str(detail["handlability"]))

    section("6. P18 重新推断完成，故障依据更正为润滑不良")
    reinf = call("POST", "/api/prediction/reinfer-code/P18", {
        "分类依据": ["振动异常", "润滑不良"], "note": "重新推断：润滑油分析证据更正",
    })
    check("P18 重新推断接口成功", reinf.get("ok") is True, str(reinf))
    new_p18 = reinf["entry"]
    check("P18 新依据含润滑不良", "润滑不良" in new_p18["分类依据"], str(new_p18["分类依据"]))
    check("P18 依据版本升到 2", new_p18.get("evidence_version") == 2, str(new_p18.get("evidence_version")))

    # 通用动作通道同样可以触发重新推断（在无关的 P99 上验证，避免污染本单 P17/P18 材料）
    reinf_action = call("POST", f"/api/prediction/{id99}/actions", {"action": "重新推断"})
    check("通用动作触发重新推断可用", reinf_action.get("ok") is True, str(reinf_action))
    check("默认更正规则给无绝缘线索的预测补入润滑不良",
          "润滑不良" in (reinf_action.get("entry") or {}).get("分类依据", []),
          str(reinf_action.get("entry", {}).get("分类依据")))

    section("7. 工程师在人工研判领取，核查原送审号能否办理")
    hand = call("GET", f"/api/diff_review/tickets/{tid}/handlability")["handlability"]
    check("变更后原送审号不可按当前材料办理", hand["processable_now"] is False, str(hand))
    check("核查结论点名 P18", "P18" in hand["verdict"], hand["verdict"])
    check("给出重新核对来源=P18", hand["recheck_from"] == ["P18"], str(hand["recheck_from"]))
    stale_p18 = next((s for s in hand["stale"] if s["预测编号"] == "P18"), None)
    check("P18 新增依据=润滑不良", stale_p18 and stale_p18["added_bases"] == ["润滑不良"], str(stale_p18))
    check("P18 被更正掉的依据=绝缘", stale_p18 and stale_p18["removed_bases"] == ["绝缘"], str(stale_p18))
    signable = {(i["预测编号"], i["basis"]) for i in hand["signable_evidence"]}
    check("实际可签字证据仍是旧核对对（无润滑不良）",
          signable == {("P17", "振动异常"), ("P18", "绝缘")}, str(signable))

    claim = call("POST", f"/api/diff_review/tickets/{tid}/claim", {"engineer": "工程师-周工"})
    check("工程师领取成功", claim.get("ok") is True and claim["ticket"]["status"] == "已领取", str(claim))

    section("8. 尝试用未核对的新依据签字 → 必须被驳回")
    bad_sign = call("POST", f"/api/diff_review/tickets/{tid}/sign", {
        "engineer": "工程师-周工",
        "conclusion": "依据最新润滑证据判定润滑不良（尝试带入刷新后的新依据）",
        "citations": [{"预测编号": "P17", "basis": "振动异常"},
                      {"预测编号": "P18", "basis": "润滑不良"}],
    })
    check("带新依据签字被拒", bad_sign.get("ok") is False, str(bad_sign))
    check("驳回码=CITATION_NOT_CHECKED", bad_sign.get("code") == "CITATION_NOT_CHECKED", bad_sign.get("code"))
    check("驳回信息点名润滑不良与 P18 重新核对",
          "润滑不良" in bad_sign.get("message", "") and "P18" in bad_sign.get("message", ""),
          bad_sign.get("message", ""))
    after_bad = call("GET", f"/api/diff_review/tickets/{tid}")["ticket"]
    check("被驳回后没有产生签字结论", after_bad.get("sign") is None, str(after_bad.get("sign")))
    check("冻结核对对未被刷新污染",
          {(i["预测编号"], i["basis"]) for i in after_bad["checked_basis"]}
          == {("P17", "振动异常"), ("P18", "绝缘")}, str(after_bad["checked_basis"]))
    check("送审包内也没有润滑不良",
          all("润滑不良" not in json.dumps(s, ensure_ascii=False)
              for s in after_bad["submissions"]), "送审包被污染")

    section("9. 断开送审答复后按原提交重试：幂等、一笔送审一个结果")
    disc = call("POST", "/api/diff_review/gateway/disconnect")
    check("答复通道已断开", disc.get("connected") is False, str(disc))

    retry_down = call("POST", f"/api/diff_review/tickets/{tid}/retry", {"submission_no": sno})
    check("断链重试返回通道断开", retry_down.get("ok") is False
          and retry_down.get("code") == "REPLY_CHANNEL_DOWN", str(retry_down))
    t_after_retry = call("GET", f"/api/diff_review/tickets/{tid}")["ticket"]
    check("送审记录仍只有一笔", len(t_after_retry["submissions"]) == 1,
          str(len(t_after_retry["submissions"])))
    sub0 = t_after_retry["submissions"][0]
    check("原送审号不变", sub0["送审号"] == sno, sub0["送审号"])
    check("原受理答复保留", sub0["status"] == "已受理" and sub0.get("reply"), str(sub0["status"]))
    check("重试留下尝试记录（submit+retry）", len(sub0["attempts"]) == 2, str(sub0["attempts"]))

    # 走通用资源动作通道再重试一次（不带送审号，用当前活动号）
    generic_retry = call("POST", f"/api/diff_review/{tid}/actions", {"action": "按原送审号重试"})
    check("通用动作重试被识别且不新增单据",
          generic_retry.get("ok") is False and "送审答复通道已断开" in generic_retry.get("message", ""),
          str(generic_retry))
    t_generic = call("GET", f"/api/diff_review/tickets/{tid}")["ticket"]
    check("通用重试后仍只有一笔送审", len(t_generic["submissions"]) == 1,
          str(len(t_generic["submissions"])))

    # 恢复通道后再按原号重试：幂等成功，依然只有一笔
    call("POST", "/api/diff_review/gateway/connect")
    retry_ok = call("POST", f"/api/diff_review/tickets/{tid}/retry", {"submission_no": sno})
    check("恢复后原号重试幂等成功", retry_ok.get("ok") is True and retry_ok.get("idempotent") is True,
          str(retry_ok))
    t_idem = call("GET", f"/api/diff_review/tickets/{tid}")["ticket"]
    check("幂等重试后送审仍只有一笔", len(t_idem["submissions"]) == 1,
          str(len(t_idem["submissions"])))

    section("10. 回到人工研判，按实际可签字的冻结证据完成签字")
    final_hand = call("GET", f"/api/diff_review/tickets/{tid}/handlability")["handlability"]
    check("签字证据仍限定为核对对",
          {(i["预测编号"], i["basis"]) for i in final_hand["signable_evidence"]}
          == {("P17", "振动异常"), ("P18", "绝缘")}, str(final_hand["signable_evidence"]))

    sign = call("POST", f"/api/diff_review/tickets/{tid}/sign", {
        "engineer": "工程师-周工",
        "conclusion": (
            "对照两次诊断：P17 振动异常置信度1，支持泵体振动类故障；"
            "P18 置信度0.5，在振动基础上独有绝缘线索，需按该核对对关联研判，"
            "结论为泵体振动伴随绝缘劣化待修。"
        ),
        "citations": [{"预测编号": "P17", "basis": "振动异常"},
                      {"预测编号": "P18", "basis": "绝缘"}],
    })
    check("按核对对签字成功", sign.get("ok") is True, str(sign))
    signed_ticket = sign["ticket"]
    check("单据状态=已签字", signed_ticket["status"] == "已签字", signed_ticket.get("status"))
    srec = signed_ticket["sign"]
    check("签字记录关联两笔预测引用",
          {(c["预测编号"], c["basis"]) for c in srec["citations"]}
          == {("P17", "振动异常"), ("P18", "绝缘")}, str(srec.get("citations")))
    mat = srec["materials_at_sign"]
    check("回查材料：P17 当时依据=振动异常", mat["a"]["分类依据"] == ["振动异常"], str(mat["a"]["分类依据"]))
    check("回查材料：P18 当时依据=[振动异常,绝缘]（不含润滑不良）",
          mat["b"]["分类依据"] == ["振动异常", "绝缘"], str(mat["b"]["分类依据"]))
    check("签字快照记录了漂移事实（P18 已更新）",
          srec["freshness"]["stale_codes"] == ["P18"], str(srec["freshness"]))

    section("11. 已签结论可按当时两笔材料回查，并同步到人工研判模块")
    archived = call("GET", f"/api/diff_review/tickets/{tid}")["ticket"]
    check("详情回查保留签字结论", bool(archived.get("sign") and archived["sign"]["conclusion"]), "")
    check("回查保留当时两笔材料",
          archived["sign"]["materials_at_sign"]["b"]["分类依据"] == ["振动异常", "绝缘"], "")

    reviews = call("GET", "/api/review?size=200")
    mirror = next((r for r in reviews["items"] if r.get("研判编号") == f"REVI-D{tid:04d}"), None)
    check("人工研判中生成对应研判记录", mirror is not None, str([r.get("研判编号") for r in reviews["items"]]))
    if mirror:
        check("研判记录已确认并写入最终结论", mirror.get("status") == "已确认" and bool(mirror.get("最终结论")),
              str(mirror.get("status")))
        check("研判原预测项关联 P17+P18 与送审号",
              "P17" in mirror.get("原预测项", "") and "P18" in mirror.get("原预测项", "") and sno in mirror.get("原预测项", ""),
              mirror.get("原预测项"))
        check("研判意见引用核对依据", "振动异常" in mirror.get("研判意见", "") and "绝缘" in mirror.get("研判意见", ""),
              mirror.get("研判意见"))

    diff_list = call("GET", "/api/diff_review?size=200")
    check("差异复核单列表可查且总数=1", diff_list.get("total") == 1, str(diff_list.get("total")))

    section("12. 汇总")
    print(f"\n通过 {PASS} 项，失败 {FAIL} 项")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
