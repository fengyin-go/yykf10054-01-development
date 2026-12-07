"""差异复核单领域服务：同一设备两笔预测的对照核对、送审受理、人工领取与签字。

核心不变量
----------
1. 一张差异复核单只能关联同一台设备的两笔预测（创建时强校验）。
2. 运维员在对照页核对的「那一对分类依据」会被冻结成核对快照；
   送审包与工程师签字都绑定这份快照，预测随后被重新推断更正
   （如 P18 新增「润滑不良」）不会因刷新或重投进入该次签字。
3. 一笔送审（一个送审号）只对应一个可继续办理的结果；
   断开受理答复通道后按原送审号重试是幂等的，不会重复建单。
4. 签字结论的每条引用都必须命中运维员核对过的依据，且同时覆盖两笔预测；
   已签结论保留签字当时的两笔材料快照，可随时回查。
"""
from __future__ import annotations

import copy
import hashlib
import json
import threading
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.prediction import confidence_number, normalize_basis
from app.store import store


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def basis_hash(code: str, basis: str) -> str:
    return hashlib.sha1(f"{code}::{basis}".encode("utf-8")).hexdigest()[:12]


def material_hash(brief: dict[str, Any]) -> str:
    canonical = {
        key: brief.get(key)
        for key in (
            "预测编号",
            "设备编号",
            "预测故障",
            "置信度值",
            "confidence",
            "分类依据",
            "evidence_version",
        )
    }
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


class ReviewGateway:
    """模拟「送审受理答复」通道。

    默认连通：送审后立即收到受理答复。验收脚本可以调用
    ``disconnect()`` 模拟答复通道断开，再按原送审号重试，
    以验证幂等与「一笔送审一个结果」。
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.connected = True
        self.reply_seq = 0
        self.calls: list[dict[str, Any]] = []

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "ok": True,
                "channel": "diff-submission-reply",
                "connected": self.connected,
                "message": "送审受理答复通道已连通"
                if self.connected
                else "送审受理答复通道已断开",
            }

    def set_connected(self, connected: bool) -> dict[str, Any]:
        with self._lock:
            self.connected = bool(connected)
            self.calls.append({"at": now_text(), "event": "connect" if connected else "disconnect"})
            return self.status()

    def next_reply_no(self) -> str:
        with self._lock:
            self.reply_seq += 1
            return f"SL-{self.reply_seq:04d}"


gateway = ReviewGateway()


def prediction_rows() -> list[dict[str, Any]]:
    return list(store.rows("prediction"))


def resolve_prediction_ref(ref: Any) -> dict[str, Any] | None:
    """按预测行 id、预测编号（P17）或编号片段解析预测记录。"""
    if ref is None:
        return None
    if isinstance(ref, dict):
        ref = ref.get("prediction_id") or ref.get("id") or ref.get("预测编号") or ref.get("code")
    text = str(ref).strip()
    if not text:
        return None
    rows = prediction_rows()
    if text.isdigit():
        hit = next((r for r in rows if int(r.get("id", -1)) == int(text)), None)
        if hit:
            return hit
    hit = next(
        (r for r in rows if str(r.get("预测编号", "")).strip() == text),
        None,
    )
    if hit:
        return hit
    return next(
        (
            r
            for r in rows
            if text.casefold() in str(r.get("预测编号", "")).casefold()
        ),
        None,
    )


def prediction_brief(row: dict[str, Any]) -> dict[str, Any]:
    """抽取对照/快照所需的预测材料摘要。"""
    bases = normalize_basis(row.get("分类依据") or row.get("evidence") or row.get("依据"))
    conf_raw = row.get("置信度值", "")
    conf = row.get("置信度数值")
    conf_value = float(conf) if conf is not None and conf != "" else confidence_number(conf_raw)
    brief = {
        "prediction_id": row.get("id"),
        "预测编号": row.get("预测编号"),
        "设备编号": row.get("设备编号"),
        "预测故障": row.get("预测故障"),
        "置信度值": conf_raw,
        "confidence": conf_value,
        "分类依据": bases,
        "evidence_version": int(row.get("evidence_version", 1) or 1),
        "evidence_history": row.get("evidence_history") or [],
        "material_hash": "",
    }
    brief["material_hash"] = material_hash(brief)
    return brief


def compare_predictions(ref_a: Any, ref_b: Any) -> tuple[dict[str, Any] | None, str]:
    row_a = resolve_prediction_ref(ref_a)
    row_b = resolve_prediction_ref(ref_b)
    if row_a is None:
        return None, f"预测 A（{ref_a}）不存在，请先在诊断预测中登记"
    if row_b is None:
        return None, f"预测 B（{ref_b}）不存在，请先在诊断预测中登记"
    a = prediction_brief(row_a)
    b = prediction_brief(row_b)
    device_a = str(a["设备编号"] or "").strip()
    device_b = str(b["设备编号"] or "").strip()
    if not device_a or device_a != device_b:
        return None, (
            f"差异单只能关联同一台设备的两笔预测："
            f"{a['预测编号']} 属于设备 {device_a or '（未填写）'}，"
            f"{b['预测编号']} 属于设备 {device_b or '（未填写）'}"
        )
    set_a, set_b = set(a["分类依据"]), set(b["分类依据"])
    result = {
        "ok": True,
        "device": device_a,
        "a": a,
        "b": b,
        "basis_diff": {
            "common": sorted(set_a & set_b),
            "only_a": sorted(set_a - set_b),
            "only_b": sorted(set_b - set_a),
        },
        "confidence_compare": {"a": a["confidence"], "b": b["confidence"]},
    }
    return result, ""


def parse_citation(item: Any) -> tuple[str, str] | None:
    """把多种引用写法归一化为 (预测编号, 分类依据)。"""
    if isinstance(item, dict):
        code = item.get("预测编号") or item.get("code") or item.get("prediction_code")
        basis = item.get("basis") or item.get("依据") or item.get("分类依据")
        if code is not None and basis is not None:
            return str(code).strip(), str(basis).strip()
        return None
    text = str(item).strip()
    if not text:
        return None
    for sep in ("：", ":", "·", "/", "|", "－", "-"):
        if sep in text:
            code, basis = text.split(sep, 1)
            code, basis = code.strip(), basis.strip()
            if code and basis:
                return code, basis
    return None


def active_submission(ticket: dict[str, Any]) -> dict[str, Any] | None:
    submissions = ticket.get("submissions") or []
    no = ticket.get("active_submission_no")
    if no:
        for sub in submissions:
            if sub.get("送审号") == no:
                return sub
    return submissions[-1] if submissions else None


def handlability(ticket: dict[str, Any]) -> dict[str, Any]:
    """核查原送审号此刻能否办理，并指出需要重新核对的预测。"""
    sub = active_submission(ticket)
    check_no = sub.get("check_no") if sub else ticket.get("check_no")
    check = next(
        (c for c in ticket.get("check_versions", []) if c.get("no") == check_no),
        (ticket.get("check_versions") or [{}])[-1],
    )
    side_snapshots = check.get("side_snapshots") or ticket.get("materials") or {}
    stale: list[dict[str, Any]] = []
    for side in ("a", "b"):
        frozen = side_snapshots.get(side)
        if not frozen:
            continue
        current_row = resolve_prediction_ref(frozen.get("prediction_id") or frozen.get("预测编号"))
        if current_row is None:
            continue
        current = prediction_brief(current_row)
        if current["material_hash"] != frozen.get("material_hash"):
            frozen_bases = list(frozen.get("分类依据") or [])
            current_bases = list(current.get("分类依据") or [])
            stale.append(
                {
                    "side": side,
                    "prediction_id": current.get("id"),
                    "预测编号": current.get("预测编号"),
                    "设备编号": current.get("设备编号"),
                    "frozen_bases": frozen_bases,
                    "current_bases": current_bases,
                    "added_bases": sorted(set(current_bases) - set(frozen_bases)),
                    "removed_bases": sorted(set(frozen_bases) - set(current_bases)),
                    "evidence_version": current.get("evidence_version"),
                }
            )
    recheck_from = [item["预测编号"] for item in stale]
    submission_ok = bool(sub and sub.get("status") == "已受理" and sub.get("reply"))
    processable_now = submission_ok and not stale
    pair_items = list((sub or {}).get("package", {}).get("items") or ticket.get("checked_basis") or [])
    pair_text = "、".join(
        f"{it.get('预测编号')}·{it.get('basis')}" for it in pair_items
    )
    if processable_now:
        verdict = f"原送审号 {sub.get('送审号')} 对应材料与运维员核对的两笔材料一致，可以办理签字。"
    elif stale:
        codes = "、".join(recheck_from)
        changes = "；".join(
            f"{item['预测编号']} 新增依据「{'、'.join(item['added_bases']) or '—'}」"
            for item in stale
        )
        verdict = (
            f"原送审号 {sub.get('送审号') if sub else '（无）'} 现在不能按原材料办理："
            f"{changes}。请运维员从 {codes} 重新核对两笔预测的分类依据并重新送审；"
            f"本次签字仍只能引用已核对的那一对依据（{pair_text}）。"
        )
    else:
        verdict = "差异单尚未收到送审受理答复，暂不能办理签字。"
    return {
        "ok": True,
        "original_submission_no": (sub or {}).get("送审号", ""),
        "submission_status": (sub or {}).get("status", ""),
        "processable_now": processable_now,
        "can_process_now": processable_now,
        "stale": stale,
        "stale_predictions": stale,
        "recheck_from": recheck_from,
        "verdict": verdict,
        "signable_evidence": [
            {"预测编号": it.get("预测编号"), "basis": it.get("basis"), "side": it.get("side")}
            for it in pair_items
        ],
        "signable_pair_text": pair_text,
    }


def sync_review_record(ticket: dict[str, Any]) -> dict[str, Any] | None:
    """把差异单的办理状态同步成一条人工研判记录，便于工程师从人工研判回查。"""
    with store.edit("review"):
        rows = store.rows("review")
        code = f"REVI-D{int(ticket['id']):04d}"
        row = next((r for r in rows if str(r.get("研判编号")) == code), None)
        sub = active_submission(ticket)
        hand = handlability(ticket)
        pair_text = hand["signable_pair_text"] or "、".join(
            f"{ticket.get('预测A编号')} / {ticket.get('预测B编号')}"
        )
        if row is None:
            row = {
                "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
                "status": "待确认",
                "pending": True,
                "abnormal": False,
                "研判编号": code,
                "原预测项": (
                    f"差异复核单 {ticket.get('差异复核单号')}｜"
                    f"{ticket.get('预测A编号')} + {ticket.get('预测B编号')}"
                    f"（设备 {ticket.get('设备编号')}）｜送审号 {ticket.get('active_submission_no') or '—'}"
                ),
                "研判意见": f"差异单已建立，待运维员核对依据并送审（核对对：{pair_text}）",
                "最终结论": "",
                "负责人": "工程师",
                "附注": f"差异复核单 {ticket.get('差异复核单号')}",
            }
            rows.append(row)
        if ticket.get("claim"):
            row["负责人"] = ticket["claim"].get("engineer") or row.get("负责人") or "工程师"
        sign = ticket.get("sign")
        if sign:
            cites = "、".join(
                f"{c.get('预测编号')}依据「{c.get('basis')}」" for c in sign.get("citations", [])
            )
            row["研判意见"] = f"工程师签字结论：{sign.get('conclusion')}；引用核对依据：{cites}"
            row["最终结论"] = sign.get("conclusion")
            row["status"] = "已确认"
            row["pending"] = False
            row["abnormal"] = False
            row["附注"] = (
                f"差异复核单 {ticket.get('差异复核单号')}｜送审号 {sign.get('submission_no')}"
                f"｜签字时间 {sign.get('signed_at')}"
            )
        elif sub and sub.get("status") == "已受理":
            row["研判意见"] = (
                f"差异单 {ticket.get('差异复核单号')} 已收到受理答复（送审号 "
                f"{sub.get('送审号')}），工程师可领取并按核对对 {pair_text} 签字。"
            )
            row["status"] = "待确认"
            row["pending"] = True
        return row


class DiffReviewService(BaseModuleService):
    MODULE = "diff_review"
    ENTITY = "差异复核单"
    LIST_FIELDS = [
        "差异复核单号",
        "设备编号",
        "预测A编号",
        "预测B编号",
        "当前送审号",
        "单据状态",
        "负责人",
        "附注",
    ]
    REQUIRED_FIELDS = ["差异复核单号", "设备编号"]
    STATUS_ORDER = ["待核对", "已核对", "已送审", "已受理", "已领取", "已签字", "已关闭"]
    ACTION_RULES = {
        "核对依据": "已核对",
        "重新核对": "已核对",
        "送审": "已送审",
        "领取复核单": "已领取",
        "签字结论": "已签字",
        "关闭单据": "已关闭",
    }
    NEGATIVE_ACTIONS = ["关闭单据"]

    # ------------------------------------------------------------------
    # 查询 / 对照
    # ------------------------------------------------------------------
    def options(self) -> dict[str, Any]:
        briefs = [prediction_brief(row) for row in prediction_rows()]
        devices = sorted({str(b["设备编号"] or "") for b in briefs if b["设备编号"]})
        return {"ok": True, "devices": devices, "predictions": briefs}

    def compare(self, ref_a: Any, ref_b: Any) -> dict[str, Any]:
        comparison, error = compare_predictions(ref_a, ref_b)
        if error:
            return {"ok": False, "message": error}
        return {"ok": True, "comparison": comparison}

    def get_ticket(self, ticket_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, ticket_id)

    def detail(self, ticket_id: int) -> dict[str, Any] | None:
        ticket = store.find(self.MODULE, ticket_id)
        if ticket is None:
            return None
        return {"ok": True, "ticket": ticket, "handlability": handlability(ticket)}

    # ------------------------------------------------------------------
    # 创建差异单（可同时完成运维员核对）
    # ------------------------------------------------------------------
    def create_ticket(self, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(self.MODULE):
            return self._create_ticket_locked(values)

    def _create_ticket_locked(self, values: dict[str, Any]) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        refs = self._extract_pair_refs(values)
        if refs is None:
            return {"ok": False, "message": "请选择同一台设备的两笔预测（prediction_ids / a / b）"}
        ref_a, ref_b = refs
        comparison, error = compare_predictions(ref_a, ref_b)
        if error:
            return {"ok": False, "message": error}
        a, b = comparison["a"], comparison["b"]
        ticket_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        code = str(values.get("差异复核单号") or values.get("code") or f"DC-{ticket_id:04d}").strip()
        if any(str(row.get("差异复核单号")) == code for row in rows):
            return {"ok": False, "message": f"差异复核单号 {code} 已存在"}
        ticket: dict[str, Any] = {
            "id": ticket_id,
            "status": "待核对",
            "pending": True,
            "abnormal": False,
            "差异复核单号": code,
            "设备编号": comparison["device"],
            "预测A编号": a["预测编号"],
            "预测B编号": b["预测编号"],
            "prediction_ids": [a["prediction_id"], b["prediction_id"]],
            "当前送审号": "",
            "单据状态": "待核对",
            "负责人": str(values.get("by") or values.get("operator") or "运维员"),
            "附注": str(values.get("remark") or values.get("附注") or ""),
            "pair": {"a": a, "b": b},
            "materials": {"a": copy.deepcopy(a), "b": copy.deepcopy(b)},
            "checked_basis": [],
            "check_no": 0,
            "check_versions": [],
            "submissions": [],
            "active_submission_no": "",
            "claim": None,
            "sign": None,
            "events": [
                {
                    "at": now_text(),
                    "type": "created",
                    "message": (
                        f"创建差异复核单 {code}：关联同一设备 {comparison['device']} 的 "
                        f"{a['预测编号']}（置信度 {a['confidence']}）与 "
                        f"{b['预测编号']}（置信度 {b['confidence']}）；"
                        f"第二次独有依据：{'、'.join(comparison['basis_diff']['only_b']) or '无'}"
                    ),
                }
            ],
        }
        rows.append(ticket)
        items = values.get("checked_basis")
        if items is not None and str(items).strip() != "":
            result = self._apply_check_locked(
                ticket, items, by=str(values.get("by") or "运维员")
            )
            if not result["ok"]:
                return result
        return {"ok": True, "message": f"差异复核单 {code} 已创建", "ticket": ticket}

    @staticmethod
    def _extract_pair_refs(values: dict[str, Any]) -> tuple[Any, Any] | None:
        ids = values.get("prediction_ids") or values.get("predictionIds")
        if isinstance(ids, (list, tuple)) and len(ids) >= 2:
            return ids[0], ids[1]
        a = values.get("a") or values.get("预测A") or values.get("预测A编号") or values.get("left")
        b = values.get("b") or values.get("预测B") or values.get("预测B编号") or values.get("right")
        if a is not None and b is not None:
            return a, b
        return None

    # ------------------------------------------------------------------
    # 运维员核对分类依据（可重复核对，生成新版本快照）
    # ------------------------------------------------------------------
    def check_ticket(self, ticket_id: int, items: list[Any], by: str | None = None) -> dict[str, Any]:
        with store.edit(self.MODULE):
            ticket = store.find(self.MODULE, ticket_id)
            if ticket is None:
                return {"ok": False, "message": f"差异复核单 {ticket_id} 不存在"}
            return self._apply_check_locked(ticket, items or [], by=by or "运维员")

    def _apply_check_locked(
        self, ticket: dict[str, Any], items: list[Any], by: str
    ) -> dict[str, Any]:
        if ticket.get("status") == "已关闭":
            return {"ok": False, "message": "差异复核单已关闭，不能再核对"}
        normalized: list[dict[str, Any]] = []
        for raw in items:
            citation = parse_citation(raw)
            if citation is None and isinstance(raw, dict):
                # 可能直接传了完整依据对象
                code = raw.get("预测编号") or raw.get("code")
                basis = raw.get("basis") or raw.get("依据") or raw.get("分类依据")
                citation = (str(code).strip(), str(basis).strip()) if code and basis else None
            if citation is None:
                return {"ok": False, "message": f"无法识别的核对依据：{raw}"}
            code, basis = citation
            side = self._side_of(ticket, code)
            if side is None:
                return {
                    "ok": False,
                    "message": (
                        f"核对依据「{basis}」所属预测 {code} 不在差异单 "
                        f"{ticket.get('差异复核单号')} 关联的 "
                        f"{ticket.get('预测A编号')}/{ticket.get('预测B编号')} 之中"
                    ),
                }
            row = resolve_prediction_ref(code) or resolve_prediction_ref(
                ticket["prediction_ids"][0 if side == "a" else 1]
            )
            brief = prediction_brief(row) if row else ticket["materials"][side]
            allowed = set(brief.get("分类依据") or []) | set(
                ticket["materials"][side].get("分类依据") or []
            )
            if basis not in allowed:
                return {
                    "ok": False,
                    "message": (
                        f"分类依据「{basis}」不属于 {code} 的诊断分类依据"
                        f"（现有：{'、'.join(sorted(allowed)) or '空'}），不能核对"
                    ),
                }
            item = {
                "prediction_id": brief.get("prediction_id"),
                "预测编号": code,
                "side": side,
                "basis": basis,
                "basis_hash": basis_hash(code, basis),
                "side_material_hash": brief.get("material_hash"),
            }
            if not any(
                it["预测编号"] == code and it["basis"] == basis for it in normalized
            ):
                normalized.append(item)
        if not normalized:
            return {"ok": False, "message": "请至少勾选一项运维员核对过的分类依据"}
        normalized.sort(key=lambda it: (0 if it["side"] == "a" else 1, it["basis"]))
        check_no = len(ticket.get("check_versions") or []) + 1
        side_snapshots = {
            "a": copy.deepcopy(ticket["materials"]["a"]),
            "b": copy.deepcopy(ticket["materials"]["b"]),
        }
        # 用核对时刻的最新预测材料刷新侧快照（核对动作本身意味着运维员看到了当前依据）。
        for side in ("a", "b"):
            pid = ticket["prediction_ids"][0 if side == "a" else 1]
            row = resolve_prediction_ref(pid)
            if row is not None:
                side_snapshots[side] = prediction_brief(row)
        version = {
            "no": check_no,
            "at": now_text(),
            "by": by,
            "items": normalized,
            "side_snapshots": side_snapshots,
        }
        ticket.setdefault("check_versions", []).append(version)
        ticket["checked_basis"] = normalized
        ticket["check_no"] = check_no
        if ticket.get("status") in ("待核对",):
            ticket["status"] = "已核对"
            ticket["单据状态"] = "已核对"
            ticket["pending"] = True
        ticket.setdefault("events", []).append(
            {
                "at": now_text(),
                "type": "checked",
                "message": (
                    f"{by} 完成第 {check_no} 次核对，确认分类依据对："
                    + "、".join(f"{it['预测编号']}·{it['basis']}" for it in normalized)
                ),
            }
        )
        return {
            "ok": True,
            "message": f"已核对 {len(normalized)} 项分类依据，签字结论只能引用这一对依据",
            "ticket": ticket,
            "checked_basis": normalized,
        }

    @staticmethod
    def _side_of(ticket: dict[str, Any], code: str) -> str | None:
        if str(ticket.get("预测A编号", "")).strip() == code:
            return "a"
        if str(ticket.get("预测B编号", "")).strip() == code:
            return "b"
        for side, pid in (("a", ticket.get("prediction_ids", [None, None])[0]),
                          ("b", ticket.get("prediction_ids", [None, None])[1])):
            row = resolve_prediction_ref(pid)
            if row and str(row.get("预测编号", "")).strip() == code:
                return side
        return None

    # ------------------------------------------------------------------
    # 送审与受理答复（含断链后按原送审号幂等重试）
    # ------------------------------------------------------------------
    def submit_ticket(
        self,
        ticket_id: int,
        submission_no: str | None = None,
        by: str | None = None,
    ) -> dict[str, Any]:
        with store.edit(self.MODULE):
            ticket = store.find(self.MODULE, ticket_id)
            if ticket is None:
                return {"ok": False, "message": f"差异复核单 {ticket_id} 不存在"}
            return self._submit_locked(ticket, submission_no, by or ticket.get("负责人") or "运维员")

    def _submit_locked(
        self, ticket: dict[str, Any], submission_no: str | None, by: str
    ) -> dict[str, Any]:
        # 按原送审号重试：幂等命中已有送审。
        if submission_no and str(submission_no).strip():
            return self._retry_locked(ticket, str(submission_no).strip(), by)

        existing = active_submission(ticket)
        latest_check_no = ticket.get("check_no") or 0
        if existing and existing.get("check_no") == latest_check_no:
            # 同一核对版本已经送过审：不允许再产生一笔送审。
            return {
                "ok": True,
                "idempotent": True,
                "message": f"该核对对已按送审号 {existing.get('送审号')} 送审，未重复建单",
                "ticket": ticket,
                "submission": existing,
                "handlability": handlability(ticket),
            }
        if not ticket.get("checked_basis"):
            return {"ok": False, "message": "请先在对照中核对两笔预测的分类依据，再发起送审"}

        rows = store.rows(self.MODULE)
        total_subs = sum(len(t.get("submissions") or []) for t in rows)
        date_part = datetime.now().strftime("%Y%m%d")
        no = f"SS-{date_part}-{total_subs + 1:04d}"
        items = copy.deepcopy(ticket["checked_basis"])
        pair_text = "、".join(f"{it['预测编号']}·{it['basis']}" for it in items)
        submission: dict[str, Any] = {
            "送审号": no,
            "seq": total_subs + 1,
            "created_at": now_text(),
            "by": by,
            "check_no": ticket.get("check_no") or 1,
            "package": {"items": items, "pair_text": pair_text},
            "status": "待答复",
            "reply": None,
            "attempts": [],
        }
        connected = gateway.connected
        submission["attempts"].append(
            {
                "at": now_text(),
                "kind": "submit",
                "channel_connected": connected,
                "ok": connected,
                "result": "送审已发出，等待受理答复" if not connected else "送审已发出",
            }
        )
        if connected:
            reply_no = gateway.next_reply_no()
            submission["status"] = "已受理"
            submission["reply"] = {
                "type": "送审受理答复",
                "accepted": True,
                "reply_no": reply_no,
                "at": now_text(),
                "message": (
                    f"受理答复（{reply_no}）：差异复核单 {ticket.get('差异复核单号')} "
                    f"的两笔预测对照材料（{pair_text}）已受理，送审号 {no}，"
                    "请人工研判工程师领取并签字。"
                ),
            }
            ticket["status"] = "已受理"
            ticket["单据状态"] = "已受理"
            ticket["pending"] = True
            ticket.setdefault("events", []).append(
                {
                    "at": now_text(),
                    "type": "accepted",
                    "message": f"送审 {no} 收到送审受理答复（{reply_no}），材料对：{pair_text}",
                }
            )
        else:
            ticket["status"] = "已送审"
            ticket["单据状态"] = "已送审"
            ticket["pending"] = True
            ticket.setdefault("events", []).append(
                {
                    "at": now_text(),
                    "type": "submitted",
                    "message": f"送审 {no} 已提交；送审受理答复通道断开，尚未收到答复",
                }
            )
        ticket.setdefault("submissions", []).append(submission)
        ticket["active_submission_no"] = no
        ticket["当前送审号"] = no
        return {
            "ok": True,
            "message": (
                f"送审 {no} 已受理并收到受理答复"
                if connected
                else f"送审 {no} 已提交，但受理答复通道断开"
            ),
            "ticket": ticket,
            "submission": submission,
            "handlability": handlability(ticket),
        }

    def retry_ticket(
        self, ticket_id: int, submission_no: str | None = None, by: str | None = None
    ) -> dict[str, Any]:
        with store.edit(self.MODULE):
            ticket = store.find(self.MODULE, ticket_id)
            if ticket is None:
                return {"ok": False, "message": f"差异复核单 {ticket_id} 不存在"}
            no = submission_no or ticket.get("active_submission_no")
            if not no:
                return {"ok": False, "message": "该差异单还没有送审号，无法按原提交重试"}
            return self._retry_locked(ticket, str(no).strip(), by or ticket.get("负责人") or "运维员")

    def _retry_locked(self, ticket: dict[str, Any], no: str, by: str) -> dict[str, Any]:
        sub = next(
            (s for s in ticket.get("submissions", []) if s.get("送审号") == no),
            None,
        )
        if sub is None:
            return {
                "ok": False,
                "message": f"送审号 {no} 不属于差异单 {ticket.get('差异复核单号')}，不能按原提交重试",
            }
        connected = gateway.connected
        sub.setdefault("attempts", []).append(
            {
                "at": now_text(),
                "kind": "retry",
                "by": by,
                "channel_connected": connected,
                "ok": False,
                "result": "",
            }
        )
        attempt = sub["attempts"][-1]
        if connected and sub.get("status") == "待答复":
            reply_no = gateway.next_reply_no()
            sub["status"] = "已受理"
            sub["reply"] = {
                "type": "送审受理答复",
                "accepted": True,
                "reply_no": reply_no,
                "at": now_text(),
                "message": (
                    f"重试后收到受理答复（{reply_no}）：送审号 {no} 材料受理有效，"
                    "请人工研判领取签字。"
                ),
            }
            attempt["ok"] = True
            attempt["result"] = "重试成功并收到受理答复"
            ticket["status"] = "已受理"
            ticket["单据状态"] = "已受理"
            ticket.setdefault("events", []).append(
                {"at": now_text(), "type": "accepted",
                 "message": f"按原送审号 {no} 重试，收到受理答复（{reply_no}），未重复建单"}
            )
            return {
                "ok": True,
                "idempotent": True,
                "message": f"已按原送审号 {no} 重试并收到受理答复；仍只有这一笔送审结果",
                "ticket": ticket,
                "submission": sub,
                "handlability": handlability(ticket),
            }
        if connected and sub.get("status") == "已受理":
            attempt["ok"] = True
            attempt["result"] = "原送审号已受理，重试为幂等核对，不产生新送审"
            ticket.setdefault("events", []).append(
                {"at": now_text(), "type": "retry",
                 "message": f"按原送审号 {no} 重试：原受理答复有效，幂等返回，未重复建单"}
            )
            return {
                "ok": True,
                "idempotent": True,
                "message": f"原送审号 {no} 已受理，按原提交重试不会生成新单；唯一可办理结果不变",
                "ticket": ticket,
                "submission": sub,
                "handlability": handlability(ticket),
            }
        # 通道断开：重试无法取得新答复，但原送审记录与既有受理结果保留。
        attempt["result"] = "送审答复通道断开，重试未收到答复；沿用原送审记录"
        ticket.setdefault("events", []).append(
            {"at": now_text(), "type": "retry_failed",
             "message": f"断开送审答复后按原送审号 {no} 重试：通道断开，未重复建单，原结果保留"}
        )
        return {
            "ok": False,
            "code": "REPLY_CHANNEL_DOWN",
            "idempotent": True,
            "message": (
                f"送审答复通道已断开，按原送审号 {no} 重试未收到答复；"
                "该送审号仍是唯一送审记录，未产生第二笔可办理结果。"
                + ("此前已收到受理答复，原受理结果继续有效。" if sub.get("reply") else "")
            ),
            "ticket": ticket,
            "submission": sub,
            "handlability": handlability(ticket),
        }

    # ------------------------------------------------------------------
    # 通道控制
    # ------------------------------------------------------------------
    def set_gateway(self, connected: bool) -> dict[str, Any]:
        return gateway.set_connected(connected)

    def gateway_status(self) -> dict[str, Any]:
        return gateway.status()

    def gateway_action_on_ticket(self, ticket_id: int, connected: bool) -> dict[str, Any]:
        with store.edit(self.MODULE):
            ticket = store.find(self.MODULE, ticket_id)
            if ticket is None:
                return {"ok": False, "message": f"差异复核单 {ticket_id} 不存在"}
            status = gateway.set_connected(connected)
            ticket.setdefault("events", []).append(
                {
                    "at": now_text(),
                    "type": "gateway",
                    "message": "断开送审答复通道" if not connected else "恢复送审答复通道",
                }
            )
            return {"ok": True, "message": status["message"], "ticket": ticket, "gateway": status}

    # ------------------------------------------------------------------
    # 工程师领取与签字
    # ------------------------------------------------------------------
    def claim_ticket(self, ticket_id: int, engineer: str | None = None) -> dict[str, Any]:
        with store.edit(self.MODULE):
            ticket = store.find(self.MODULE, ticket_id)
            if ticket is None:
                return {"ok": False, "message": f"差异复核单 {ticket_id} 不存在"}
            return self._claim_locked(ticket, engineer)

    def _claim_locked(self, ticket: dict[str, Any], engineer: str | None) -> dict[str, Any]:
        if ticket.get("status") == "已关闭":
            return {"ok": False, "message": "差异复核单已关闭"}
        name = (engineer or "").strip() or (ticket.get("claim") or {}).get("engineer") or "值班工程师"
        if not ticket.get("claim"):
            ticket["claim"] = {"engineer": name, "claimed_at": now_text()}
            ticket.setdefault("events", []).append(
                {"at": now_text(), "type": "claimed", "message": f"工程师 {name} 在人工研判领取差异复核单"}
            )
        else:
            ticket["claim"]["engineer"] = name
        if ticket.get("status") not in ("已签字",):
            ticket["status"] = "已领取"
            ticket["单据状态"] = "已领取"
            ticket["pending"] = True
        return {
            "ok": True,
            "message": f"工程师 {name} 已领取差异复核单 {ticket.get('差异复核单号')}",
            "ticket": ticket,
            "handlability": handlability(ticket),
        }

    def sign_ticket(
        self,
        ticket_id: int,
        conclusion: str,
        citations: list[Any],
        engineer: str | None = None,
    ) -> dict[str, Any]:
        with store.edit(self.MODULE):
            ticket = store.find(self.MODULE, ticket_id)
            if ticket is None:
                return {"ok": False, "message": f"差异复核单 {ticket_id} 不存在"}
            return self._sign_locked(ticket, conclusion, citations or [], engineer)

    def _sign_locked(
        self,
        ticket: dict[str, Any],
        conclusion: str,
        citations: list[Any],
        engineer: str | None,
    ) -> dict[str, Any]:
        if ticket.get("status") == "已关闭":
            return {"ok": False, "message": "差异复核单已关闭，不能签字"}
        conclusion_text = str(conclusion or "").strip()
        if not conclusion_text:
            return {"ok": False, "message": "请填写故障结论后再签字"}
        sub = active_submission(ticket)
        if not sub or sub.get("status") != "已受理" or not sub.get("reply"):
            return {
                "ok": False,
                "code": "NOT_ACCEPTED",
                "message": "差异单尚未收到送审受理答复，原送审号不可办理，请先完成送审受理",
                "handlability": handlability(ticket),
            }
        package_items = sub.get("package", {}).get("items") or ticket.get("checked_basis") or []
        allowed = {(it["预测编号"], it["basis"]): it for it in package_items}
        parsed: list[tuple[str, str]] = []
        for raw in citations:
            pair = parse_citation(raw)
            if pair is None:
                return {"ok": False, "message": f"无法识别的结论引用：{raw}"}
            parsed.append(pair)
        if not parsed:
            return {
                "ok": False,
                "code": "NO_CITATION",
                "message": (
                    "故障结论必须引用运维员核对过的那一对分类依据："
                    + "、".join(f"{c}·{b}" for c, b in allowed)
                ),
                "handlability": handlability(ticket),
            }
        bad = [pair for pair in parsed if pair not in allowed]
        if bad:
            hand = handlability(ticket)
            unchecked = []
            for stale in hand["stale"]:
                for basis in stale.get("added_bases", []):
                    unchecked.append(f"{stale['预测编号']}·{basis}")
            hint = ""
            if unchecked:
                hint = (
                    f"其中 {('、'.join(unchecked))} 是核对后重新推断产生的新依据，"
                    "未经运维员核对，不能因刷新或重投进入本次签字；"
                    f"请运维员从 {('、'.join(hand['recheck_from']) or '对应预测')} 重新核对。"
                )
            ticket.setdefault("events", []).append(
                {
                    "at": now_text(),
                    "type": "sign_rejected",
                    "message": "签字被驳回：引用了未核对依据 "
                    + "、".join(f"{c}·{b}" for c, b in bad),
                }
            )
            return {
                "ok": False,
                "code": "CITATION_NOT_CHECKED",
                "message": (
                    "结论只能引用运维员核对过的分类依据（"
                    + "、".join(f"{c}·{b}" for c, b in allowed)
                    + f"）；非法引用："
                    + "、".join(f"{c}·{b}" for c, b in bad)
                    + "。" + hint
                ),
                "recheck_from": hand["recheck_from"],
                "handlability": hand,
            }
        covered_codes = {code for code, _ in parsed}
        required_codes = {it["预测编号"] for it in package_items}
        missing_codes = required_codes - covered_codes
        if missing_codes:
            return {
                "ok": False,
                "code": "PAIR_INCOMPLETE",
                "message": (
                    "结论必须同时关联两笔预测，尚缺对 "
                    + "、".join(sorted(missing_codes))
                    + " 的核对依据引用"
                ),
                "handlability": handlability(ticket),
            }
        # 自动领取（若工程师直接签字）。
        name = (engineer or "").strip() or (ticket.get("claim") or {}).get("engineer") or "值班工程师"
        if not ticket.get("claim"):
            ticket["claim"] = {"engineer": name, "claimed_at": now_text()}
        check = next(
            (c for c in ticket.get("check_versions", []) if c.get("no") == sub.get("check_no")),
            (ticket.get("check_versions") or [{}])[-1],
        )
        materials_at_sign = copy.deepcopy(check.get("side_snapshots") or ticket["materials"])
        hand = handlability(ticket)
        sign_record = {
            "conclusion": conclusion_text,
            "citations": [
                {
                    "预测编号": code,
                    "basis": basis,
                    "basis_hash": allowed[(code, basis)]["basis_hash"],
                }
                for code, basis in parsed
            ],
            "engineer": name,
            "signed_at": now_text(),
            "submission_no": sub.get("送审号"),
            "check_no": sub.get("check_no"),
            "materials_at_sign": materials_at_sign,
            "freshness": {
                "processable_now": hand["processable_now"],
                "stale_codes": hand["recheck_from"],
                "stale": hand["stale"],
            },
        }
        ticket["sign"] = sign_record
        ticket["status"] = "已签字"
        ticket["单据状态"] = "已签字"
        ticket["pending"] = False
        ticket["abnormal"] = False
        ticket.setdefault("events", []).append(
            {
                "at": now_text(),
                "type": "signed",
                "message": (
                    f"工程师 {name} 签字出具结论：{conclusion_text}；"
                    "引用依据 "
                    + "、".join(f"{c['预测编号']}·{c['basis']}" for c in sign_record["citations"])
                ),
            }
        )
        return {
            "ok": True,
            "message": "差异复核单已签字，故障结论已关联两笔预测及其核对依据",
            "ticket": ticket,
            "sign": sign_record,
            "handlability": hand,
        }

    def close_ticket(self, ticket_id: int) -> dict[str, Any]:
        with store.edit(self.MODULE):
            ticket = store.find(self.MODULE, ticket_id)
            if ticket is None:
                return {"ok": False, "message": f"差异复核单 {ticket_id} 不存在"}
            ticket["status"] = "已关闭"
            ticket["单据状态"] = "已关闭"
            ticket["pending"] = False
            ticket.setdefault("events", []).append({"at": now_text(), "type": "closed", "message": "差异复核单已关闭"})
            return {"ok": True, "message": "差异复核单已关闭", "ticket": ticket}

    # ------------------------------------------------------------------
    # 通用资源动作入口（POST /api/diff_review/{id}/actions）适配器
    # ------------------------------------------------------------------
    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        ticket = store.find(self.MODULE, entry_id)
        if ticket is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action in ("核对依据", "重新核对", "核对"):
            result = self._apply_check_locked(ticket, values.get("items") or values.get("checked_basis") or [],
                                              by=str(values.get("by") or "运维员"))
        elif action in ("送审", "提交送审"):
            result = self._submit_locked(ticket, values.get("submission_no") or values.get("送审号"),
                                         by=str(values.get("by") or "运维员"))
        elif action in ("重试送审", "按原提交重试", "按原送审号重试"):
            result = self._retry_locked(ticket, str(values.get("submission_no") or values.get("送审号")
                                                     or ticket.get("active_submission_no") or ""),
                                        by=str(values.get("by") or "运维员"))
        elif action in ("领取复核单", "领取"):
            result = self._claim_locked(ticket, values.get("engineer") or values.get("签字人"))
        elif action in ("签字", "签字结论"):
            result = self._sign_locked(
                ticket,
                values.get("结论") or values.get("conclusion") or "",
                values.get("citations") or values.get("引用依据") or [],
                values.get("engineer") or values.get("签字人"),
            )
        elif action == "核查办理":
            return ticket, handlability(ticket)["verdict"]
        elif action in ("断开送审答复",):
            status = gateway.set_connected(False)
            ticket.setdefault("events", []).append(
                {"at": now_text(), "type": "gateway", "message": "断开送审答复通道"}
            )
            return ticket, status["message"]
        elif action in ("恢复送审答复",):
            status = gateway.set_connected(True)
            ticket.setdefault("events", []).append(
                {"at": now_text(), "type": "gateway", "message": "恢复送审答复通道"}
            )
            return ticket, status["message"]
        elif action in ("关闭单据",):
            ticket["status"] = "已关闭"
            ticket["单据状态"] = "已关闭"
            ticket["pending"] = False
            ticket.setdefault("events", []).append(
                {"at": now_text(), "type": "closed", "message": "差异复核单已关闭"}
            )
            return ticket, "差异复核单已关闭"
        else:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if not result.get("ok"):
            return None, result["message"]
        return result.get("ticket", ticket), result["message"]

    def after_action_commit(
        self, entry: dict[str, Any], action: str, values: dict[str, Any] | None = None
    ) -> None:
        if action in (
            "送审",
            "提交送审",
            "重试送审",
            "按原提交重试",
            "按原送审号重试",
            "领取复核单",
            "领取",
            "签字",
            "签字结论",
        ):
            sync_review_record(entry)
