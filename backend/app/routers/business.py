"""跨模块业务接口：提供模块间关联查询和工作流数据。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app import flow
from app.business import (
    aggregate_annual_data,
    calculate_funding_priority,
    count_master_trainings,
    get_endangerment_level,
    get_inheritor_names,
    get_heritage_item_names,
    get_restoration_recommendations,
    get_training_quota,
    get_workshop_names,
    get_document_titles,
)
from app.services import FLOW_SERVICES

router = APIRouter(prefix="/api/business", tags=["跨模块业务"])

permit_service = FLOW_SERVICES["proofing_permit"]


@router.get("/heritage-items")
def list_heritage_items() -> list[str]:
    """已确认的非遗项目名称列表，供传承人、技艺实录等模块引用。"""
    return get_heritage_item_names()


@router.get("/inheritors")
def list_inheritors() -> list[str]:
    """已确认的传承人姓名列表，供授徒、展演等模块引用。"""
    return get_inheritor_names()


@router.get("/workshops")
def list_workshops() -> list[str]:
    """已确认传习所名称列表。"""
    return get_workshop_names()


@router.get("/document-titles")
def list_document_titles() -> list[str]:
    """已确认文献档案标题列表。"""
    return get_document_titles()


@router.get("/funding-priority")
def funding_priority(project: str) -> dict:
    """根据项目名称查询拨款优先级和建议金额。"""
    return calculate_funding_priority(project)


@router.get("/endanger-level")
def endanger_level(project: str) -> dict:
    """查询项目的濒危等级。"""
    level = get_endangerment_level(project)
    return {"project": project, "endanger_level": level or "未评估"}


@router.get("/training-quota")
def training_quota(master: str) -> dict:
    """查询传承人的授徒名额上限和已用名额。"""
    quota = get_training_quota(master)
    used = count_master_trainings(master)
    return {"master": master, "quota": quota, "used": used, "remaining": max(0, quota - used)}


@router.get("/restoration-recommendations")
def restoration_recommendations() -> list[dict]:
    """从田野调查中提取的修复建议列表。"""
    return get_restoration_recommendations()


@router.get("/aggregate/{year}")
def aggregate_report(year: str) -> dict:
    """聚合所有模块数据，用于生成年度报告。"""
    return aggregate_annual_data(year)


# ---- 项目生效凭据 / 原单工作台 / 打样许可（与 /api/project-flow 同源别名） ----

@router.get("/verify-credential")
def verify_project_credential(
    credential_no: str = Query(..., description="项目生效凭据号"),
    expected_project: str = Query(default=""),
) -> dict:
    """校验项目生效凭据是否仍有效（文创登记产品、批准打样许可时使用）。"""
    return flow.verify_credential(credential_no, expected_project)


@router.get("/project-order/{project_id}")
def project_order(project_id: int) -> dict:
    """经办人从非遗项目工作台进入的原单视图：可试产还是待补审。"""
    order = flow.build_project_order(project_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"项目档案 {project_id} 不存在或已归档")
    return order


@router.get("/proofing-permits")
def list_proofing_permits() -> dict:
    """已批准/在途的打样许可台账，含剩余一件用量与原单判定。"""
    items, total = permit_service.list_entries(page=1, size=200)
    for permit in items:
        permit["剩余件数"] = flow.permit_remaining(permit)
        project = flow.find_project(
            project_id=permit.get("项目档案ID"), name=str(permit.get("项目名称") or "")
        )
        permit["trial"] = flow.permit_verdict(permit, project)
    return {"items": items, "total": len(items) if total is None else total}