"""停机记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DowntimeService(BaseModuleService):
    def after_create(self, entry):
        from app.store import store
        dev = entry.get("设备编号", ""); hrs = float(entry.get("停机时长","0") or "0")
        for row in store.rows("mtbf"):
            if dev and dev in row.get("指标编号", ""):
                mtbf = float(row.get("MTBF值","0") or "0"); mttr = float(row.get("MTTR值","0") or "0")
                if hrs > 0:
                    row["MTTR值"] = str(round(mttr*0.8+hrs*0.2, 1))
                    row["MTBF值"] = str(round(mtbf*0.95, 1))
    MODULE = "downtime"
    ENTITY = "停机"
    OPERATION_TERM = "停机确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["停机编号", "设备编号", "停机时长", "停机原因", "负责人", "附注"]
    REQUIRED_FIELDS = ["停机编号", "设备编号", "停机时长"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"停机确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
