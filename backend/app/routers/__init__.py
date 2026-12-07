"""业务路由汇总：专用流程路由先注册，统一资源路由兜底。"""
from __future__ import annotations

from app.routers import diff_review, prediction, resource

# 专用路由必须排在 resource 之前：/api/diff_review/compare 等静态路径
# 不能被 /api/{module}/{entry_id} 这类动态路径抢先匹配。
ROUTERS = [diff_review.router, prediction.router, resource.router]
