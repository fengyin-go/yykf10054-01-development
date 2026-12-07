"""差异复核单专用接口：对照、建单、核对、送审受理、重试、领取、签字与通道控制。

通用资源路由（/api/{module}）仍保留列表/详情/登记/动作能力；
这里的专用路由承载跨两笔预测的完整流程，返回值统一带 ``ok/message``，
业务校验失败也是 HTTP 200 + ``ok:false``（与现有 ActionResult 约定一致）。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import SERVICES
from app.services.diff_review import sync_review_record

router = APIRouter(prefix="/api/diff_review", tags=["差异复核单"])

diff_service = SERVICES["diff_review"]


class FlexibleBody(BaseModel):
    """流程参数很灵活：既收专用字段，也兼容通用 {values: {...}} 包裹。"""

    values: dict[str, Any] = Field(default_factory=dict)
    model_config = {"extra": "allow"}

    def as_values(self) -> dict[str, Any]:
        data = self.model_dump(exclude={"values"}, exclude_none=True)
        merged = dict(self.values or {})
        for key, value in data.items():
            merged.setdefault(key, value)
        return merged


@router.get("/options")
def options() -> dict[str, Any]:
    """对照页下拉所需的设备清单与全部预测材料摘要。"""
    return diff_service.options()


@router.get("/compare")
def compare_get(a: str, b: str) -> dict[str, Any]:
    result = diff_service.compare(a, b)
    if not result.get("ok"):
        return result
    return result


@router.post("/compare")
def compare_post(body: FlexibleBody) -> dict[str, Any]:
    values = body.as_values()
    ids = values.get("prediction_ids")
    if isinstance(ids, (list, tuple)) and len(ids) >= 2:
        ref_a, ref_b = ids[0], ids[1]
    else:
        ref_a = values.get("a") or values.get("预测A")
        ref_b = values.get("b") or values.get("预测B")
    return diff_service.compare(ref_a, ref_b)


@router.get("/gateway")
def gateway_status() -> dict[str, Any]:
    return diff_service.gateway_status()


@router.post("/gateway/connect")
def gateway_connect() -> dict[str, Any]:
    return diff_service.set_gateway(True)


@router.post("/gateway/disconnect")
def gateway_disconnect() -> dict[str, Any]:
    return diff_service.set_gateway(False)


@router.post("/gateway")
def gateway_set(body: FlexibleBody) -> dict[str, Any]:
    values = body.as_values()
    connected = bool(values.get("connected", True))
    return diff_service.set_gateway(connected)


@router.post("/tickets")
def create_ticket(body: FlexibleBody) -> dict[str, Any]:
    result = diff_service.create_ticket(body.as_values())
    return result


@router.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: int) -> dict[str, Any]:
    detail = diff_service.detail(ticket_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"差异复核单 {ticket_id} 不存在")
    return detail


@router.get("/tickets/{ticket_id}/handlability")
def handlability(ticket_id: int) -> dict[str, Any]:
    detail = diff_service.detail(ticket_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"差异复核单 {ticket_id} 不存在")
    return {"ok": True, "ticket_id": ticket_id, "handlability": detail["handlability"]}


@router.post("/tickets/{ticket_id}/check")
def check_ticket(ticket_id: int, body: FlexibleBody) -> dict[str, Any]:
    values = body.as_values()
    items = values.get("items") or values.get("checked_basis") or values.get("核对依据") or []
    result = diff_service.check_ticket(ticket_id, items, by=values.get("by") or "运维员")
    return result


@router.post("/tickets/{ticket_id}/submit")
def submit_ticket(ticket_id: int, body: FlexibleBody) -> dict[str, Any]:
    values = body.as_values()
    result = diff_service.submit_ticket(
        ticket_id,
        submission_no=values.get("submission_no") or values.get("送审号"),
        by=values.get("by") or "运维员",
    )
    if result.get("ok") and result.get("ticket"):
        sync_review_record(result["ticket"])
    return result


@router.post("/tickets/{ticket_id}/retry")
def retry_ticket(ticket_id: int, body: FlexibleBody | None = None) -> dict[str, Any]:
    values = body.as_values() if body is not None else {}
    result = diff_service.retry_ticket(
        ticket_id,
        submission_no=values.get("submission_no") or values.get("送审号"),
        by=values.get("by") or "运维员",
    )
    if result.get("ticket"):
        sync_review_record(result["ticket"])
    return result


@router.post("/tickets/{ticket_id}/claim")
def claim_ticket(ticket_id: int, body: FlexibleBody | None = None) -> dict[str, Any]:
    values = body.as_values() if body is not None else {}
    result = diff_service.claim_ticket(ticket_id, engineer=values.get("engineer") or values.get("签字人"))
    if result.get("ok") and result.get("ticket"):
        sync_review_record(result["ticket"])
    return result


@router.post("/tickets/{ticket_id}/sign")
def sign_ticket(ticket_id: int, body: FlexibleBody) -> dict[str, Any]:
    values = body.as_values()
    result = diff_service.sign_ticket(
        ticket_id,
        conclusion=values.get("conclusion") or values.get("结论") or "",
        citations=values.get("citations") or values.get("引用依据") or [],
        engineer=values.get("engineer") or values.get("签字人"),
    )
    if result.get("ok") and result.get("ticket"):
        sync_review_record(result["ticket"])
    return result
