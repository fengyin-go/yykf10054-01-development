"""振动监测领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class VibrationService(BaseModuleService):
    MODULE = "vibration"
    ENTITY = "振动"
    OPERATION_TERM = "振动确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["监测编号", "振动频率", "振幅数值", "报警触发", "负责人", "附注"]
    REQUIRED_FIELDS = ["监测编号", "振动频率", "振幅数值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"振动确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
