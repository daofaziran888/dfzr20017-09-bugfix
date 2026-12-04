"""文创开发领域服务：基于非遗技艺开发文创产品。

产品登记时必须用“项目生效凭据”校验关联项目：
- 携带有效凭据：校验通过后登记，凭据状态记为有效，并与项目档案绑定；
- 携带失效/不存在凭据：直接拒绝登记（旧页面重放不得借过期资格入库）；
- 不携带凭据（例如旧页面重放产生的草稿）：保留为草稿并标记“未提供凭据”，
  这类未办结草稿不得借用任何打样许可的一件用量。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.business import get_heritage_item_names
from app import flow


CREDENTIAL_FIELD = "项目生效凭据"


class ProductDevService(BaseModuleService):
    MODULE = "product_dev"
    ENTITY = "产品档案"
    OPERATION_TERM = "登记产品"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "产品名称", "融入技艺", "设计稿号", CREDENTIAL_FIELD, "试产日期",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["产品名称", "融入技艺", "设计稿号"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记产品": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        craft = str(values.get("融入技艺", "") or "").strip()
        credential = str(
            values.get(CREDENTIAL_FIELD)
            or values.get("生效凭据号")
            or values.get("项目凭据号")
            or values.get("项目凭据")
            or values.get("凭据号")
            or values.get("credential")
            or values.get("credential_no")
            or ""
        ).strip()

        if credential:
            # 新产品登记：以项目生效凭据做硬校验。
            verdict = flow.verify_credential(credential, expected_project=craft or None)
            if not verdict["valid"]:
                return None, [f"产品登记凭据校验未通过：{verdict['message']}"]
            values[CREDENTIAL_FIELD] = verdict["credential_no"]
            entry, missing = super()._create_entry(values)
            if entry is not None:
                entry["项目档案ID"] = verdict["project_id"]
                entry["凭据校验状态"] = "有效"
                entry["凭据校验时间"] = flow.ts_text()
                entry["凭据关联项目"] = verdict["project_name"]
                entry["资格来源"] = "项目生效凭据"
            return entry, missing

        # 无凭据路径：兼容旧页面/直接接口登记，仅做名称提醒并标记未校验。
        if craft and craft not in get_heritage_item_names():
            values["备注说明"] = (
                values.get("备注说明", "")
                + f"[提醒：融入技艺「{craft}」未在已确认非遗项目中找到；"
                  "登记产品时请补填有效的项目生效凭据]"
            ).strip()
        entry, missing = super()._create_entry(values)
        if entry is not None:
            entry[CREDENTIAL_FIELD] = ""
            entry["凭据校验状态"] = "未提供"
            entry["资格来源"] = "名称关联（无生效凭据）"
            if str(values.get("引用来源") or ""):
                entry["引用来源"] = str(values.get("引用来源"))
        return entry, missing

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        result = super()._run_action(entry_id, action)
        # 产品确认时复核其登记凭据（若登记时带过凭据）；无凭据的旧草稿维持原有宽松流转，
        # 但其资格永远不能用于消费打样许可用量。
        if result[0] is not None and action == "登记产品":
            entry = result[0]
            credential = str(entry.get(CREDENTIAL_FIELD) or "").strip()
            if credential:
                verdict = flow.verify_credential(credential)
                entry["凭据校验状态"] = "有效" if verdict["valid"] else "已失效"
                if not verdict["valid"]:
                    entry["备注说明"] = (
                        str(entry.get("备注说明", ""))
                        + f"[凭据复核：{verdict['message']}]"
                    ).strip()
        return result
