"""维修记录领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class RepairLogService(BaseModuleService):
    MODULE = "repair_log"
    ENTITY = "维修记录"
    OPERATION_TERM = "维修确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["记录编号", "故障类型", "报修时间", "处置状态", "负责人", "附注"]
    REQUIRED_FIELDS = ["记录编号", "故障类型", "报修时间"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"维修确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
