"""运行参数领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ParameterService(BaseModuleService):
    def after_create(self, entry):
        cur = entry.get("当前数值", ""); nor = entry.get("正常范围", "")
        if cur and nor and cur != nor:
            from app.store import store
            pr = store.rows("prediction"); pid = max((int(r.get("id",0)) for r in pr), default=0) + 1
            pr.append({"id": pid, "预测编号": f"PR-{pid}", "设备编号": entry.get("参数编号","").split("-")[0] if "-" in entry.get("参数编号","") else "",
                "预测故障": "参数异常", "置信度值": "0.75", "负责人": entry.get("负责人",""),
                "附注": f"当前={cur}, 正常={nor}", "status": "草稿", "pending": True, "abnormal": False})
            ar = store.rows("alarm"); aid = max((int(r.get("id",0)) for r in ar), default=0) + 1
            ar.append({"id": aid, "策略编号": f"AL-{aid}", "告警级别": "一般", "通知方式": "系统通知",
                "触发条件": f"参数{entry.get('参数编号','')}偏离正常范围",
                "负责人": entry.get("负责人",""), "附注": "", "status": "草稿", "pending": True, "abnormal": True})
    MODULE = "parameter"
    ENTITY = "参数"
    OPERATION_TERM = "参数确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["参数编号", "参数名称", "当前数值", "正常范围", "负责人", "附注"]
    REQUIRED_FIELDS = ["参数编号", "参数名称", "当前数值"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"参数确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
