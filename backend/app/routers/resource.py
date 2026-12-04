"""统一资源接口：查询、导出、登记和动作按模块 key 分派到领域服务。"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.schemas import ActionPayload, ActionResult, EntryPayload, PageResult
from app.services import service_for
from app import flow
from app.flow import request_context

router = APIRouter(prefix="/api", tags=["业务资源"])


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


def _create_result(service, values: dict[str, Any]) -> ActionResult:
    entry, errors = service.create_entry(values)
    if errors:
        required = set(getattr(service, "REQUIRED_FIELDS", []))
        # 基类返回的是缺失字段名；领域规则拒绝返回的是完整说明文案。
        if entry is None and errors and all(str(e) in required for e in errors):
            return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(errors)}")
        return ActionResult(ok=False, message="；".join(str(e) for e in errors))
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, total = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, _ = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=1, size=1_000_000)
    output = io.StringIO()
    output.write("﻿")  # UTF-8 BOM，方便 Excel 识别中文
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *service.LIST_FIELDS, "status"])
    for item in items:
        values = [item.get("id"), *(item.get(field, "") for field in service.LIST_FIELDS),
                  item.get("status", "")]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{module}.csv"'},
    )


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    with request_context({"remark": payload.remark, **(payload.values or {})}):
        return _create_result(service, payload.values)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    ctx: dict[str, Any] = {
        "action": payload.action.strip(),
        "remark": payload.remark,
        "credential": payload.credential,
        "operator": payload.operator,
        **payload.context_fields(),
    }
    with request_context(ctx):
        entry, message = service.run_action(entry_id, payload.action.strip())
    return ActionResult(ok=entry is not None, message=message, entry=entry)


# ---- 非遗项目原单的自然路径别名（三段路径，不与 /{module}/{entry_id} 冲突） ----

@router.get("/heritage_item/{entry_id}/receipts")
def heritage_receipts(entry_id: int) -> dict[str, Any]:
    """原录入回执台账：项目撤回、旧操作重放拦截等记录均在此可查。"""
    project = require_service("heritage_item").get_entry(entry_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"项目档案 {entry_id} 不存在或已归档")
    return {
        "project_id": entry_id,
        "project_name": project.get("项目名称", ""),
        "receipts": list(reversed(flow.receipt_records(project))),
    }


@router.get("/heritage_item/{entry_id}/order")
def heritage_order(entry_id: int) -> dict[str, Any]:
    """经办人从非遗项目工作台进入的原单视图：可试产 / 待补审判定。"""
    order = flow.build_project_order(entry_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"项目档案 {entry_id} 不存在或已归档")
    return order


@router.get("/heritage_item/{entry_id}/workbench")
def heritage_workbench(entry_id: int) -> dict[str, Any]:
    """``/order`` 的工作台语义别名。"""
    return heritage_order(entry_id)
