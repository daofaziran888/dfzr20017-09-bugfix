"""非遗项目原单工作台与文创打样许可接口。

- ``/api/project-flow/projects/{id}/order``：经办人从非遗项目工作台进入的原单视图，
  聚合项目凭据、录入回执、待处理引用、打样许可与“可试产/待补审”判定；
- ``/api/project-flow/receipts/{no}``：原录入回执查询（撤回后仍可查）；
- ``/api/project-flow/credentials/verify``：项目生效凭据校验；
- ``/api/project-flow/proofing-permits``：一件打样许可台账与动作；
- ``/api/project-flow/scenario/bootstrap``：编排/复用标准处置场景。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app import flow
from app.schemas import ActionPayload, ActionResult, EntryPayload
from app.services import FLOW_SERVICES, SERVICES
from app.routers.resource import _create_result

router = APIRouter(prefix="/api/project-flow", tags=["项目生效凭据与打样流程"])

heritage_service = SERVICES["heritage_item"]
permit_service = FLOW_SERVICES["proofing_permit"]


@router.get("/projects/{project_id}/order")
def project_order(project_id: int) -> dict[str, Any]:
    order = flow.build_project_order(project_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"项目档案 {project_id} 不存在或已归档")
    return order


@router.get("/projects/{project_id}/receipts")
def project_receipts(project_id: int) -> dict[str, Any]:
    project = heritage_service.get_entry(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"项目档案 {project_id} 不存在或已归档")
    return {
        "project_id": project_id,
        "project_name": project.get("项目名称", ""),
        "receipts": list(reversed(flow.receipt_records(project))),
    }


@router.get("/projects/{project_id}/credentials")
def project_credentials(project_id: int) -> dict[str, Any]:
    project = heritage_service.get_entry(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"项目档案 {project_id} 不存在或已归档")
    return {
        "project_id": project_id,
        "project_name": project.get("项目名称", ""),
        "current_credential": project.get("生效凭据号", ""),
        "credential_status": project.get("凭据状态", ""),
        "credentials": flow.credential_records(project),
    }


@router.get("/projects/{project_id}/references")
def project_references(project_id: int) -> dict[str, Any]:
    project = heritage_service.get_entry(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"项目档案 {project_id} 不存在或已归档")
    references = flow.gather_references(project)
    return {
        "project_id": project_id,
        "project_name": project.get("项目名称", ""),
        "total": len(references),
        "pending_total": sum(1 for ref in references if ref["pending"]),
        "references": references,
    }


@router.get("/receipts/{receipt_no}")
def get_receipt(receipt_no: str) -> dict[str, Any]:
    found = flow.find_receipt(receipt_no)
    if found is None:
        raise HTTPException(status_code=404, detail=f"录入回执 {receipt_no} 不存在")
    return found


@router.get("/credentials/verify")
def verify_credential(
    credential_no: str = Query(..., description="项目生效凭据号"),
    expected_project: str = Query(default="", description="登记时填写的关联项目名称"),
) -> dict[str, Any]:
    return flow.verify_credential(credential_no, expected_project)


@router.get("/proofing-permits")
def list_proofing_permits(
    project_id: int | None = Query(default=None),
    project_name: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    items, total = permit_service.list_entries(page=1, size=200)
    if project_id is not None:
        items = [p for p in items if p.get("项目档案ID") == project_id]
    if project_name:
        items = [p for p in items if project_name in str(p.get("项目名称", ""))]
    if status:
        items = [p for p in items if p.get("状态") == status]
    for permit in items:
        permit["剩余件数"] = flow.permit_remaining(permit)
        project = flow.find_project(project_id=permit.get("项目档案ID"), name=str(permit.get("项目名称") or ""))
        permit["trial"] = flow.permit_verdict(permit, project)
    return {"items": items, "total": len(items)}


@router.get("/proofing-permits/{permit_id}")
def get_proofing_permit(permit_id: int) -> dict[str, Any]:
    permit = permit_service.get_entry(permit_id)
    if permit is None:
        raise HTTPException(status_code=404, detail=f"打样许可 {permit_id} 不存在")
    project = flow.find_project(project_id=permit.get("项目档案ID"), name=str(permit.get("项目名称") or ""))
    permit["剩余件数"] = flow.permit_remaining(permit)
    permit["trial"] = flow.permit_verdict(permit, project)
    return permit


@router.post("/proofing-permits", response_model=ActionResult)
def create_proofing_permit(payload: EntryPayload) -> ActionResult:
    # 同时兼容 {values: {...}} 与把业务字段直接放在顶层的调用方式。
    values: dict[str, Any] = {**(payload.model_extra or {}), **(payload.values or {})}
    with flow.request_context({"remark": payload.remark, **values}):
        return _create_result(permit_service, values)


@router.post("/proofing-permits/{permit_id}/actions", response_model=ActionResult)
def run_proofing_permit_action(permit_id: int, payload: ActionPayload) -> ActionResult:
    ctx: dict[str, Any] = {
        "action": payload.action.strip(),
        "remark": payload.remark,
        "credential": payload.credential,
        "operator": payload.operator,
        **payload.context_fields(),
    }
    with flow.request_context(ctx):
        entry, message = permit_service.run_action(permit_id, payload.action.strip())
    code = None
    if entry is not None:
        trial = flow.permit_verdict(
            entry, flow.find_project(project_id=entry.get("项目档案ID"), name=str(entry.get("项目名称") or ""))
        )
        code = trial.get("code")
    return ActionResult(ok=entry is not None, message=message, entry=entry, code=code)


@router.post("/scenario/bootstrap")
def bootstrap_scenario() -> dict[str, Any]:
    """编排/复用题目叙述的标准场景，返回经办人原单视图。"""
    return flow.ensure_canonical_scenario()
