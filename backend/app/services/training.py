"""训练样本领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class TrainingService(BaseModuleService):
    MODULE = "training"
    ENTITY = "样本"
    OPERATION_TERM = "样本确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["样本编号", "故障现象", "标注类型", "标注人员", "负责人", "附注"]
    REQUIRED_FIELDS = ["样本编号", "故障现象", "标注类型"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"样本确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
