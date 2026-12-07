"""诊断预测专用接口：在通用动作之外提供按编号触发的重新推断。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import SERVICES

router = APIRouter(prefix="/api/prediction", tags=["诊断预测"])

prediction_service = SERVICES["prediction"]


class ReinferBody(BaseModel):
    bases: list[str] | str | None = None
    分类依据: list[str] | str | None = None
    依据: list[str] | str | None = None
    evidence: list[str] | str | None = None
    预测故障: str | None = None
    置信度值: str | float | None = None
    note: str | None = None
    source: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)
    model_config = {"extra": "allow"}

    def as_values(self) -> dict[str, Any]:
        data = self.model_dump(exclude={"values"}, exclude_none=True)
        merged = dict(self.values or {})
        for key, value in data.items():
            merged.setdefault(key, value)
        return merged


@router.post("/reinfer-code/{code}")
def reinfer_by_code(code: str, body: ReinferBody | None = None) -> dict[str, Any]:
    entry, message = prediction_service.reinfer_by_code(code, (body.as_values() if body else {}))
    return {"ok": entry is not None, "message": message or "重新推断完成", "entry": entry}


@router.post("/{entry_id}/reinfer")
def reinfer_by_id(entry_id: int, body: ReinferBody | None = None) -> dict[str, Any]:
    entry, message = prediction_service.run_action(
        entry_id, "重新推断", body.as_values() if body else {}
    )
    return {"ok": entry is not None, "message": message, "entry": entry}
