"""诊断模型领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ModelService(BaseModuleService):
    MODULE = "model"
    ENTITY = "模型"
    OPERATION_TERM = "模型确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["模型版本", "训练日期", "准确率值", "部署状态", "负责人", "附注"]
    REQUIRED_FIELDS = ["模型版本", "训练日期", "准确率值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"模型确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
