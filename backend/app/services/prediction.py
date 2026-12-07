"""诊断预测领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

在通用登记能力之外，预测记录额外携带结构化「分类依据」（evidence），
供同一设备两笔预测的对照、核对与差异复核单签字引用；
``重新推断`` 动作模拟本地分类模型在新证据到达后更正故障依据。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def normalize_basis(value: Any) -> list[str]:
    """把分类依据归一化为去重后的标签列表。

    支持列表、JSON 数组字符串，以及用顿号/逗号/分号/换行分隔的文本。
    """
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        raw_items = list(value)
    else:
        text = str(value).strip()
        if not text:
            return []
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    raw_items = parsed
                else:
                    raw_items = [text]
            except (json.JSONDecodeError, ValueError):
                raw_items = re.split(r"[、,，;；\n]+", text)
        else:
            raw_items = re.split(r"[、,，;；\n]+", text)
    bases: list[str] = []
    for item in raw_items:
        label = str(item).strip()
        if label and label not in bases:
            bases.append(label)
    return bases


def confidence_number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace("%", "").strip())
    except (TypeError, ValueError):
        return None


class PredictionService(BaseModuleService):
    MODULE = "prediction"
    ENTITY = "预测"
    OPERATION_TERM = "预测确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["预测编号", "设备编号", "预测故障", "置信度值", "负责人", "附注"]
    REQUIRED_FIELDS = ["预测编号", "设备编号", "预测故障"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"预测确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---- 登记时把结构化依据一并落库 -------------------------------------
    def _create_entry(
        self, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return entry, missing
        bases = normalize_basis(
            values.get("分类依据")
            if values.get("分类依据") is not None
            else values.get("依据") or values.get("evidence")
        )
        entry["分类依据"] = bases
        entry["evidence"] = list(bases)
        conf = confidence_number(entry.get("置信度值"))
        if conf is not None:
            entry["置信度数值"] = conf
        entry["evidence_version"] = 1
        entry["evidence_history"] = [
            {"version": 1, "at": now_text(), "bases": bases, "source": "诊断登记"}
        ]
        return entry, []

    # ---- 重新推断：新证据到达后更正故障依据 -----------------------------
    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        if action in ("重新推断", "模型重新推断", "重新诊断"):
            entry = self._reinfer(entry_id, values)
            if entry is None:
                return None, f"预测 {entry_id} 不存在或已归档"
            bases = entry.get("分类依据") or []
            return entry, (
                f"预测 {entry.get('预测编号')} 重新推断完成，"
                f"故障依据已更正为：{'、'.join(bases) if bases else '（无分类依据）'}"
            )
        return super()._run_action(entry_id, action, values)

    def _reinfer(self, entry_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        current = normalize_basis(entry.get("分类依据") or entry.get("evidence"))
        explicit = values.get("分类依据")
        if explicit is None:
            explicit = values.get("依据") or values.get("bases") or values.get("evidence")
        if explicit is not None and str(explicit).strip():
            bases = normalize_basis(explicit)
        else:
            # 演示用本地模型的确定性更正规则：第二次诊断追加的「绝缘」是待证实线索，
            # 润滑油分析带来「润滑不良」证据后，模型更正分类依据。
            bases = [label for label in current if label != "绝缘"]
            if "润滑不良" not in bases:
                bases.append("润滑不良")
        history = list(entry.get("evidence_history") or [])
        version = int(entry.get("evidence_version", len(history) + 1) or 1) + 1
        history.append(
            {
                "version": version,
                "at": now_text(),
                "bases": bases,
                "source": values.get("source") or "重新推断",
                "note": str(values.get("note") or "重新推断完成并更正故障依据"),
            }
        )
        entry["分类依据"] = bases
        entry["evidence"] = list(bases)
        entry["evidence_version"] = version
        entry["evidence_history"] = history
        entry["last_reinfer_at"] = now_text()
        entry["reinferred"] = True
        if values.get("预测故障"):
            entry["预测故障"] = str(values["预测故障"]).strip()
        if values.get("置信度值") is not None and str(values["置信度值"]).strip():
            entry["置信度值"] = str(values["置信度值"]).strip()
            conf = confidence_number(entry["置信度值"])
            if conf is not None:
                entry["置信度数值"] = conf
        return entry

    def reinfer_by_code(
        self, code: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        """供专用路由按预测编号（如 P18）触发重新推断。"""
        target = next(
            (
                row
                for row in store.rows(self.MODULE)
                if str(row.get("预测编号", "")).strip() == str(code).strip()
            ),
            None,
        )
        if target is None:
            return None, f"预测编号 {code} 不存在"
        with store.edit(self.MODULE):
            entry = self._reinfer(int(target["id"]), values or {})
        return entry, ""
