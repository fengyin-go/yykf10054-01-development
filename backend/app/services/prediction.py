"""诊断预测领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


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
