"""润滑油分析领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class LubricationService(BaseModuleService):
    MODULE = "lubrication"
    ENTITY = "润滑油"
    OPERATION_TERM = "油样确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["油样编号", "采样日期", "粘度数值", "铁谱等级", "负责人", "附注"]
    REQUIRED_FIELDS = ["油样编号", "采样日期", "粘度数值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"油样确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
