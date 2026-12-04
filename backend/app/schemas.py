"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None
    # 稳定的业务码（如 CREDENTIAL_EXPIRED / TRIAL_ALLOWED），供前端与脚本判别。
    code: str | None = None
    details: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    # 允许动作携带任意结构化字段（处理结果、实物试产情况、凭据号等），
    # 路由会把它们合并进领域服务的请求上下文。
    model_config = ConfigDict(extra="allow")

    action: str
    remark: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)
    credential: str | None = None
    operator: str | None = None

    def context_fields(self) -> dict[str, Any]:
        """合并嵌套 values 与顶层额外字段（顶层已知字段之外的业务参数）。"""
        known = {"action", "remark", "values", "credential", "operator"}
        merged: dict[str, Any] = dict(self.values or {})
        for key, value in self.model_dump().items():
            if key not in known and value is not None:
                merged.setdefault(key, value)
        return merged
