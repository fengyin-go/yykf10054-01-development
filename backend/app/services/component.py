"""部件关联领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ComponentService(BaseModuleService):
    MODULE = "component"
    ENTITY = "部件"
    OPERATION_TERM = "部件确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["部件编号", "部件名称", "适用设备", "现有数量", "负责人", "附注"]
    REQUIRED_FIELDS = ["部件编号", "部件名称", "适用设备"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"部件确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
