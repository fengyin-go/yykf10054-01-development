"""可靠性指标领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class MtbfService(BaseModuleService):
    MODULE = "mtbf"
    ENTITY = "可靠性"
    OPERATION_TERM = "指标确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["指标编号", "MTBF值", "MTTR值", "统计周期", "负责人", "附注"]
    REQUIRED_FIELDS = ["指标编号", "MTBF值", "MTTR值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"指标确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
