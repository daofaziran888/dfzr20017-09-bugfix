"""文创打样许可领域服务：管理“只限一件”的真实打样用量及其撤回处理。

与通用 18 模块不同，打样许可是文创开发侧的独立资格台账（store key 同为
``proofing_permit``），通过 ``FLOW_SERVICES`` 暴露同一套资源路由契约，
同时由 ``app.routers.project_flow`` 提供原单工作台接口。

关键边界：
- 许可只能凭**当前有效**的项目生效凭据批准；
- 项目撤回不会自动终止许可，终止/补审/继续履行由经办人登记处理结果决定；
- 启动试产只消费许可自身的剩余核准用量；旧页面重放产生的产品草稿没有
  调用本服务消费用量的路径，不能借用该资格。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app import flow


class ProofingPermitService(BaseModuleService):
    MODULE = "proofing_permit"
    ENTITY = "打样许可"
    OPERATION_TERM = "批准打样许可"
    LIST_FIELDS = [
        "许可编号", "项目名称", "项目登记编号", "项目生效凭据", "文创负责人",
        "许可用途", "限额件数", "已用件数", "剩余件数", "状态",
        "实物试产状态", "撤回处理结果", "批准时间", "试产启动时间",
        "撤回处理时间", "备注说明",
    ]
    REQUIRED_FIELDS = ["项目名称", "许可用途"]
    STATUS_ORDER = [
        flow.PERMIT_PENDING, flow.PERMIT_APPROVED, flow.PERMIT_REVIEW,
        flow.PERMIT_DONE, flow.PERMIT_TERMINATED,
    ]
    ACTION_RULES = {
        "批准许可": flow.PERMIT_APPROVED,
        "登记撤回处理": flow.PERMIT_APPROVED,  # 目标状态由处理结果决定
        "补审通过": flow.PERMIT_APPROVED,
        "启动试产": flow.PERMIT_APPROVED,
        "完成试产": flow.PERMIT_DONE,
        "终止许可": flow.PERMIT_TERMINATED,
    }
    NEGATIVE_ACTIONS = ["终止许可"]

    # 动作别名：兼容不同页面/脚本的叫法。
    ACTION_ALIASES = {
        "开始打样": "启动试产",
        "消费打样用量": "启动试产",
        "登记处理结果": "登记撤回处理",
        "撤回处理登记": "登记撤回处理",
        "补审": "补审通过",
        "终止打样许可": "终止许可",
    }

    def normalize_action(self, action: str) -> str:
        action = (action or "").strip()
        return self.ACTION_ALIASES.get(action, action)

    # ---- 登记（创建即批准，批准时强制校验项目生效凭据） ----

    def _resolve_project(self, values: dict[str, Any]) -> dict[str, Any] | None:
        pid = values.get("项目档案ID") or values.get("project_id") or values.get("project_id_int")
        if pid not in (None, "", 0):
            try:
                found = store.find(flow.PROJECT_MODULE, int(pid))
                if found:
                    return found
            except (TypeError, ValueError):
                pass
        name = str(values.get("项目名称") or values.get("项目") or "").strip()
        if name:
            return flow.find_project(name=name)
        credential = str(values.get("项目生效凭据") or values.get("credential") or "").strip()
        if credential:
            _, project = flow.find_credential_global(credential)
            return project
        return None

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        name = str(values.get("项目名称") or "").strip()
        purpose = str(values.get("许可用途") or "").strip()
        if not name and not values.get("项目档案ID"):
            return None, ["项目名称"]
        if not purpose:
            return None, ["许可用途"]

        project = self._resolve_project(values)
        if project is None:
            return None, [f"打样许可关联的非遗项目不存在：{name or values.get('项目档案ID')}"]

        credential_no = flow.context_credential(values) or str(
            values.get("项目生效凭据") or values.get("credential") or ""
        ).strip()
        if not credential_no:
            return None, [
                "批准打样许可必须提供项目生效凭据（从非遗项目原录入回执获取），"
                "以区分真实获准资格与旧页面残留关联。"
            ]
        verdict = flow.verify_credential(credential_no, expected_project=project.get("项目名称", ""))
        if not verdict["valid"]:
            return None, [f"打样许可无法批准：{verdict['message']}"]

        quota = flow.parse_quota(values.get("限额件数", 1), 1)
        rows = store.rows(self.MODULE)
        permit_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        operator = str(values.get("文创负责人") or values.get("负责人") or "").strip()
        now = flow.ts_text()
        permit = {
            "id": permit_id,
            "许可编号": str(values.get("许可编号") or "").strip() or flow.new_permit_no(permit_id),
            "项目档案ID": project.get("id"),
            "项目名称": project.get("项目名称", ""),
            "项目登记编号": str(project.get("登记编号") or "").strip(),
            "项目生效凭据": verdict["credential_no"],
            "文创负责人": operator,
            "许可用途": purpose,
            "限额件数": quota,
            "已用件数": 0,
            "剩余件数": quota,
            "状态": flow.PERMIT_APPROVED,
            "实物试产状态": flow.PHYSICAL_NOT_STARTED,
            "试产启动时间": "",
            "批准时间": now,
            "创建时间": now,
            "撤回处理结果": "",
            "撤回处理备注": "",
            "撤回处理时间": "",
            "备注说明": str(values.get("备注说明") or "").strip(),
            "pending": False,
            "abnormal": False,
            "操作记录": [
                {
                    "at": now,
                    "action": "批准许可",
                    "result": "accepted",
                    "operator": operator,
                    "message": (
                        f"凭项目生效凭据「{verdict['credential_no']}」批准仅限 {quota} 件的打样许可，"
                        f"原用途：{purpose}"
                    ),
                }
            ],
        }
        rows.append(permit)
        return permit, []

    # ---- 动作流转 ----

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        action = self.normalize_action(action)
        permit = store.find(self.MODULE, entry_id)
        if permit is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        ctx = flow.current_context()
        handler = {
            "批准许可": self._act_approve,
            "登记撤回处理": self._act_record_withdrawal,
            "补审通过": self._act_review_pass,
            "启动试产": self._act_start_trial,
            "完成试产": self._act_finish_trial,
            "终止许可": self._act_terminate,
        }[action]
        return handler(permit, ctx)

    def _project_of(self, permit: dict[str, Any]) -> dict[str, Any] | None:
        return flow.find_project(
            project_id=permit.get("项目档案ID"), name=str(permit.get("项目名称") or "")
        )

    def _act_approve(self, permit: dict[str, Any], ctx: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if permit.get("状态") != flow.PERMIT_PENDING:
            return permit, f"打样许可「{permit.get('许可编号')}」当前状态为「{permit.get('状态')}」，无需重复批准。"
        verdict = flow.verify_credential(str(permit.get("项目生效凭据") or ""))
        if not verdict["valid"]:
            return None, f"批准失败：{verdict['message']}"
        permit["状态"] = flow.PERMIT_APPROVED
        permit["批准时间"] = flow.ts_text()
        flow.append_permit_log(
            permit, action="批准许可", result="accepted",
            message=f"凭据复核有效，批准 {permit.get('限额件数', 1)} 件用量。",
            operator=str(ctx.get("operator") or ""),
        )
        return permit, f"打样许可「{permit.get('许可编号')}」已批准。"

    def _act_record_withdrawal(self, permit: dict[str, Any], ctx: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        decision = flow.normalize_decision(
            ctx.get("处理结果") or ctx.get("撤回处理结果") or ctx.get("decision") or ctx.get("result")
        )
        if not decision:
            return None, "请登记项目撤回处理结果：继续履行 / 待补审 / 终止。"
        physical = flow.normalize_physical(
            ctx.get("实物是否已经试产")
            or ctx.get("physical_started")
            or ctx.get("实物试产状态")
            or ctx.get("physical")
        )
        note = str(ctx.get("处理备注") or ctx.get("withdrawal_note") or ctx.get("remark") or "").strip()
        operator = str(ctx.get("operator") or ctx.get("负责人") or "").strip()

        permit["撤回处理结果"] = decision
        permit["撤回处理备注"] = note
        permit["撤回处理时间"] = flow.ts_text()
        if physical:
            permit["实物试产状态"] = physical
        if decision == flow.DECISION_TERMINATE:
            permit["状态"] = flow.PERMIT_TERMINATED
            permit["abnormal"] = True
        elif decision == flow.DECISION_REVIEW:
            permit["状态"] = flow.PERMIT_REVIEW
        else:
            permit["状态"] = flow.PERMIT_APPROVED
            permit["abnormal"] = False

        flow.append_permit_log(
            permit,
            action="登记撤回处理",
            result=decision,
            operator=operator,
            message=(
                f"登记项目撤回处理结果「{decision}」；实物是否已试产：{permit.get('实物试产状态')}；"
                f"原许可用途：{permit.get('许可用途')}；备注：{note or '无'}"
            ),
        )
        verdict = flow.permit_verdict(permit, self._project_of(permit))
        return permit, (
            f"已记录撤回处理：决定「{decision}」、实物状态「{permit.get('实物试产状态')}」。"
            f"原单判定：{verdict['verdict']}——{verdict['reason']}"
        )

    def _act_review_pass(self, permit: dict[str, Any], ctx: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if permit.get("状态") != flow.PERMIT_REVIEW:
            return None, f"许可当前状态为「{permit.get('状态')}」，不在待补审状态，无需补审通过。"
        permit["状态"] = flow.PERMIT_APPROVED
        permit["补审通过时间"] = flow.ts_text()
        # 补审通过意味着此前“待补审”的撤回处理结论被复核推翻，转为继续履行；
        # 原待补审记录仍保留在操作日志中。
        permit["撤回处理结果"] = flow.DECISION_CONTINUE
        flow.append_permit_log(
            permit, action="补审通过", result="accepted",
            message="撤回处理补审通过，处理结论更新为「继续履行」，恢复许可的可消费用量。",
            operator=str(ctx.get("operator") or ""),
        )
        verdict = flow.permit_verdict(permit, self._project_of(permit))
        return permit, f"补审已通过，原单判定更新为「{verdict['verdict']}」。"

    def _act_start_trial(self, permit: dict[str, Any], ctx: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        project = self._project_of(permit)
        verdict = flow.permit_verdict(permit, project)
        if verdict["verdict"] != "可试产":
            return None, f"当前判定为「{verdict['verdict']}」，不能启动打样：{verdict['reason']}"
        quota = flow.parse_quota(permit.get("限额件数"), 1)
        used = flow.parse_count(permit.get("已用件数"), 0)
        if used >= quota:
            return None, f"打样用量已满：核准 {quota} 件，已消费 {used} 件。"
        used += 1
        permit["已用件数"] = used
        permit["剩余件数"] = max(0, quota - used)
        if not permit.get("试产启动时间"):
            permit["试产启动时间"] = flow.ts_text()
        permit["实物试产状态"] = flow.PHYSICAL_TRIALING
        flow.append_permit_log(
            permit, action="启动试产", result="consumed",
            operator=str(ctx.get("operator") or ""),
            message=(
                f"依据真实获准且仍可消费的许可启动原样试产，消费核准用量 1 件"
                f"（累计 {used}/{quota}，剩余 {permit['剩余件数']} 件）。"
            ),
        )
        return permit, (
            f"已启动「{permit.get('许可编号')}」原样件试产，消费一件用量（{used}/{quota}），"
            f"剩余 {permit['剩余件数']} 件。旧页面重放草稿不参与本次用量。"
        )

    def _act_finish_trial(self, permit: dict[str, Any], ctx: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if permit.get("实物试产状态") == flow.PHYSICAL_NOT_STARTED:
            return None, "原样件尚未启动试产，不能登记完成；请先执行「启动试产」。"
        permit["实物试产状态"] = flow.PHYSICAL_TRIED
        permit["试产完成时间"] = flow.ts_text()
        flow.append_permit_log(
            permit, action="完成试产", result="completed",
            operator=str(ctx.get("operator") or ""),
            message="实物试产已完成，登记实物状态为「已试产」。",
        )
        return permit, f"许可「{permit.get('许可编号')}」的实物试产已登记完成。"

    def _act_terminate(self, permit: dict[str, Any], ctx: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if permit.get("状态") == flow.PERMIT_TERMINATED:
            return permit, f"许可「{permit.get('许可编号')}」已是终止状态。"
        permit["状态"] = flow.PERMIT_TERMINATED
        permit["abnormal"] = True
        reason = str(ctx.get("终止原因") or ctx.get("remark") or "").strip()
        flow.append_permit_log(
            permit, action="终止许可", result="terminated",
            operator=str(ctx.get("operator") or ""),
            message=f"许可被终止。{('原因：' + reason) if reason else ''}",
        )
        return permit, f"打样许可「{permit.get('许可编号')}」已终止，剩余用量不得再消费。"
