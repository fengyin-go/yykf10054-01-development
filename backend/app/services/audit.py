"""诊断审计领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class AuditService(BaseModuleService):
    MODULE = "audit"
    ENTITY = "审计"
    OPERATION_TERM = "审计确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["审计编号", "诊断时间", "模型版本", "诊断摘要", "负责人", "附注"]
    REQUIRED_FIELDS = ["审计编号", "诊断时间", "模型版本"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"审计确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
