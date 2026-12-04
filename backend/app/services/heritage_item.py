"""非遗项目领域服务：管理项目档案生命周期、项目生效凭据与录入回执。

修复要点：项目撤回后，旧页面重放同一次「录入项目」不得把档案复活为已确认。
所有确认类操作按“同一次项目生效凭据”识别重复或过期：

- 草稿/待确认下的「录入项目」：正常生效，签发新凭据世代 + 录入回执；
- 已确认下再次「录入项目」：同一有效凭据的重复提交，幂等返回原回执；
- 已撤回下「录入项目」：旧凭据已失效，判定为过期/重复重放并拦截（留痕）；
- 「撤回记录」：失效当前凭据并留痕，不自动处置下游打样许可；
- 「重新办理确认」：仅允许从已撤回进入，签发全新凭据世代，这才是恢复保护
  名录的合法授权；重复撤回、打开旧项目页均不能替代。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app import flow


CONFIRM_ACTION = "录入项目"
RECONFIRM_ACTION = "重新办理确认"
WITHDRAW_ACTION = "撤回记录"


class HeritageItemService(BaseModuleService):
    MODULE = "heritage_item"
    ENTITY = "项目档案"
    OPERATION_TERM = "录入项目"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "项目名称", "所属类别", "申报地区", "保护单位", "登记编号", "负责人",
        "生效版本", "生效凭据号", "凭据状态", "备注说明",
    ]
    REQUIRED_FIELDS = ["项目名称", "所属类别", "申报地区"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "录入项目": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "重新办理确认": "已确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 检查项目名称是否重复（已撤回项目不占用同名提醒，允许作为新申报重新登记）
        name = values.get("项目名称", "")
        if name:
            existing = [r for r in store.rows(self.MODULE)
                        if r.get("项目名称") == name and r.get("status") != "已撤回"]
            if existing:
                values["备注说明"] = (values.get("备注说明", "") +
                                       f"[提醒：项目名称「{name}」已存在]").strip()
        return super()._create_entry(values)

    def _operator(self) -> str:
        ctx = flow.current_context()
        return str(ctx.get("operator") or ctx.get("负责人") or "").strip()

    def _reject_replay_after_withdrawal(
        self, entry: dict[str, Any], req_credential: str
    ) -> tuple[dict[str, Any] | None, str]:
        """已撤回项目上的旧「录入项目」重放：按凭据识别为过期操作并拦截。"""
        cred = flow.find_credential(entry, req_credential)
        original = flow.original_receipt(entry, cred)
        cred_no = (cred or {}).get("credential_no", "")
        flow.append_receipt(
            entry,
            kind="旧操作重放拦截",
            action=CONFIRM_ACTION,
            result="rejected_expired",
            message=(
                f"旧页面重放「{CONFIRM_ACTION}」被拦截：项目已撤回，"
                f"生效凭据「{cred_no or '原凭据'}」已失效，属于同一次项目生效凭据的重复/过期操作。"
            ),
            credential_no=cred_no,
            operator=self._operator(),
            extra={
                "request_credential": req_credential,
                "reject_code": "CREDENTIAL_EXPIRED" if cred else "PROJECT_WITHDRAWN",
            },
        )
        receipt_hint = f"原录入回执「{original['receipt_no']}」" if original else "原录入回执"
        message = (
            f"项目档案「{entry.get('项目名称', '')}」已撤回，"
            f"原项目生效凭据「{cred_no or '—'}」已随撤回失效；"
            f"旧页面再次发送的「{CONFIRM_ACTION}」是同一次生效凭据的重复/过期操作，"
            f"已按凭据识别拦截，项目档案不会恢复为已确认，也不能冒充一次新申报。"
            f"如确需恢复保护名录，请重新办理确认（新申报或执行「{RECONFIRM_ACTION}」）并取得新凭据；"
            f"{receipt_hint}仍可从非遗项目工作台的原单中查询。"
        )
        return None, message

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        ctx = flow.current_context()
        req_credential = flow.context_credential(ctx)
        operator = self._operator()
        name = str(entry.get("项目名称") or "")
        status = entry.get("status")

        # 1) 核心修复：撤回后旧页面重放「录入项目」——拦截，绝不复活。
        if action == CONFIRM_ACTION and status == "已撤回":
            return self._reject_replay_after_withdrawal(entry, req_credential)

        # 2) 已确认状态下重复「录入项目」：核对凭据，幂等或判定过期。
        if action == CONFIRM_ACTION and status == "已确认":
            active = flow.active_credential(entry)
            active_no = (active or {}).get("credential_no", "")
            if req_credential and active_no and req_credential != active_no:
                stale = flow.find_credential(entry, req_credential)
                flow.append_receipt(
                    entry,
                    kind="过期凭据重放拦截",
                    action=CONFIRM_ACTION,
                    result="rejected_expired",
                    message=f"提交凭据「{req_credential}」为旧世代凭据，当前有效凭据为「{active_no}」。",
                    credential_no=req_credential,
                    operator=operator,
                    extra={"reject_code": "CREDENTIAL_GENERATION_MISMATCH"},
                )
                return None, (
                    f"提交的项目生效凭据「{req_credential}」已过期（当前有效凭据为「{active_no}」），"
                    "该重复操作不予执行；请使用原单中的当前凭据或重新办理确认。"
                )
            receipt = flow.append_receipt(
                entry,
                kind="重复确认识别",
                action=CONFIRM_ACTION,
                result="duplicate",
                message=(
                    f"项目已处于已确认状态，生效凭据「{active_no}」仍有效；"
                    "本次为同一次项目生效凭据的重复操作，不重复签发、不改变档案。"
                ),
                credential_no=active_no,
                operator=operator,
            )
            return entry, (
                f"重复操作已识别：项目「{name}」已确认，生效凭据「{active_no}」有效；"
                f"原录入回执「{receipt['receipt_no']}」可查，未重复签发凭据。"
            )

        # 3) 重新办理确认：撤回项目恢复保护名录的唯一授权入口，签发新世代凭据。
        if action == RECONFIRM_ACTION:
            if status != "已撤回":
                return None, (
                    f"「{RECONFIRM_ACTION}」仅适用于已撤回项目；项目「{name}」当前状态为「{status}」，"
                    "无需重新办理。"
                )
            result = super()._run_action(entry_id, action)
            if result[0] is None:
                return result
            cred, receipt = flow.issue_credential(
                entry,
                action=RECONFIRM_ACTION,
                operator=operator,
                kind="重新办理确认",
                message=(
                    "经办人重新办理确认，项目恢复保护名录并签发新的项目生效凭据；"
                    "旧撤回凭据保持失效，旧页面重放仍会被拦截。"
                ),
            )
            entry["abnormal"] = False
            return entry, (
                f"已重新办理确认：项目「{name}」恢复为已确认并重新载入保护名录，"
                f"新生效凭据「{cred['credential_no']}」，新录入回执「{receipt['receipt_no']}」；"
                "重复撤回或打开旧项目页不能替代本次授权。"
            )

        # 4) 撤回记录：失效凭据 + 全程留痕；不自动终止既有打样许可。
        if action == WITHDRAW_ACTION:
            already_withdrawn = status == "已撤回"
            result = super()._run_action(entry_id, action)
            if result[0] is None:
                return result
            if already_withdrawn:
                flow.append_receipt(
                    entry,
                    kind="重复撤回",
                    action=WITHDRAW_ACTION,
                    result="duplicate_withdrawal",
                    message="项目此前已撤回；重复撤回仅留痕，不产生任何新的授权。",
                    credential_no=str(entry.get("生效凭据号") or ""),
                    operator=operator,
                )
                return entry, (
                    f"项目「{name}」已是已撤回状态，重复撤回已记录；"
                    "重复撤回不能恢复保护名录，确需恢复请执行「重新办理确认」。"
                )
            revoked = flow.revoke_credentials(entry, reason="项目档案撤回")
            cred_no = revoked[0]["credential_no"] if revoked else str(entry.get("生效凭据号") or "")
            flow.append_receipt(
                entry,
                kind="项目撤回",
                action=WITHDRAW_ACTION,
                result="withdrawn",
                message=(
                    f"项目档案撤回，生效凭据「{cred_no}」失效；停止新申报不自动决定既有打样许可是否终止，"
                    "须在原单登记实物是否已经试产、原许可用途和项目撤回处理结果。"
                ),
                credential_no=cred_no,
                operator=operator,
            )
            return entry, (
                f"项目「{name}」已撤回，项目生效凭据「{cred_no or '—'}」已失效；"
                "下游待处理引用与已批准打样许可请从非遗项目工作台进入原单核对处理。"
            )

        # 5) 常规流转（提交确认，以及草稿/待确认下直接录入项目）。
        result = super()._run_action(entry_id, action)
        if result[0] is not None and action == CONFIRM_ACTION and entry.get("status") == "已确认":
            if flow.active_credential(entry) is None:
                cred, receipt = flow.issue_credential(
                    entry,
                    action=CONFIRM_ACTION,
                    operator=operator,
                    kind="项目录入确认",
                    message=f"「{CONFIRM_ACTION}」完成，项目进入保护名录并签发项目生效凭据。",
                )
                return entry, (
                    f"项目「{name}」已确认，签发项目生效凭据「{cred['credential_no']}」；"
                    f"录入回执「{receipt['receipt_no']}」已留存，可在原单随时查询。"
                )
        return result
