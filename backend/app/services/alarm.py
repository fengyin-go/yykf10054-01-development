"""告警策略领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class AlarmService(BaseModuleService):
    MODULE = "alarm"
    ENTITY = "告警"
    OPERATION_TERM = "策略确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["策略编号", "告警级别", "通知方式", "触发条件", "负责人", "附注"]
    REQUIRED_FIELDS = ["策略编号", "告警级别", "通知方式"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"策略确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
