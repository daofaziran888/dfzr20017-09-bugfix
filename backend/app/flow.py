"""项目生效凭据、录入回执、跨模块引用与打样许可的领域规则。

核心约定（对应“旧确认不得复活撤回项目”的修复）：

- 非遗项目每次“录入项目/重新办理确认”生效时，签发一次**项目生效凭据**（凭据世代），
  并追加一条不可变的**录入回执**；凭据号同时登记在项目档案上。
- 项目“撤回记录”后，当前有效凭据立即标记为“已失效”。旧页面重放同一次
  “录入项目”时，服务端按同一份凭据识别为重复/过期操作并拦截，项目保持“已撤回”。
- 恢复保护名录必须重新办理确认（新的凭据世代）；重复撤回、打开旧项目页都不构成授权。
- 文创登记产品时必须携带项目生效凭据做校验；没有凭据的旧页面重放草稿只保留为草稿，
  不得借用任何打样许可用量。
- 已批准的“一件打样许可”是独立于项目凭据的真实资格：项目撤回不自动终止它，
  但必须登记实物是否已试产、原许可用途与撤回处理结果；只有许可本身仍有效且
  仍有可消费用量时，才能启动打样。
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import Any
import uuid

from app.store import store

# ---- 状态与动作词汇（与前端模块配置、业务文案保持一致） ----

PROJECT_MODULE = "heritage_item"
PERMIT_MODULE = "proofing_permit"
PRODUCT_MODULE = "product_dev"

STATUS_DRAFT = "草稿"
STATUS_PENDING = "待确认"
STATUS_CONFIRMED = "已确认"
STATUS_WITHDRAWN = "已撤回"

CRED_ACTIVE = "有效"
CRED_REVOKED = "已失效"

PERMIT_PENDING = "待批准"
PERMIT_APPROVED = "已批准"
PERMIT_REVIEW = "待补审"
PERMIT_DONE = "已完成"
PERMIT_TERMINATED = "已终止"

PHYSICAL_NOT_STARTED = "未启动"
PHYSICAL_TRIALING = "试产中"
PHYSICAL_TRIED = "已试产"

DECISION_CONTINUE = "继续履行"
DECISION_REVIEW = "待补审"
DECISION_TERMINATE = "终止"

DECISION_ALIASES = {
    "继续履行": DECISION_CONTINUE,
    "继续有效": DECISION_CONTINUE,
    "保留": DECISION_CONTINUE,
    "维持": DECISION_CONTINUE,
    "可试产": DECISION_CONTINUE,
    "待补审": DECISION_REVIEW,
    "补审": DECISION_REVIEW,
    "补充审查": DECISION_REVIEW,
    "终止": DECISION_TERMINATE,
    "终止许可": DECISION_TERMINATE,
    "停止": DECISION_TERMINATE,
}

PHYSICAL_ALIASES = {
    "未启动": PHYSICAL_NOT_STARTED,
    "否": PHYSICAL_NOT_STARTED,
    "false": PHYSICAL_NOT_STARTED,
    "0": PHYSICAL_NOT_STARTED,
    "原样件还未启动": PHYSICAL_NOT_STARTED,
    "试产中": PHYSICAL_TRIALING,
    "进行中": PHYSICAL_TRIALING,
    "已试产": PHYSICAL_TRIED,
    "是": PHYSICAL_TRIED,
    "true": PHYSICAL_TRIED,
    "1": PHYSICAL_TRIED,
    "实物已经试产": PHYSICAL_TRIED,
}

# 各下游模块中“引用同一项目档案”的链接字段与展示名称字段。
REFERENCE_LINK_FIELDS: dict[str, list[str]] = {
    "skill_record": ["关联项目"],
    "product_dev": ["融入技艺"],
    "festival": ["参与项目"],
    "endangerment": ["评估项目"],
    "funding": ["拨款项目"],
    "audit": ["评审项目"],
    "training": ["传授技艺"],
}
REFERENCE_TITLE_FIELDS: dict[str, str] = {
    "skill_record": "记录形式",
    "product_dev": "产品名称",
    "festival": "节庆名称",
    "endangerment": "评估项目",
    "funding": "拨款项目",
    "audit": "评审项目",
    "training": "徒弟姓名",
}
MODULE_DISPLAY_NAMES: dict[str, str] = {
    "heritage_item": "非遗项目",
    "inheritor": "传承人名录",
    "skill_record": "技艺实录",
    "workshop": "传习所",
    "training": "授徒记录",
    "exhibition": "展演活动",
    "survey": "田野调查",
    "endangerment": "濒危评估",
    "funding": "专项经费",
    "audit": "专家评审",
    "documentation": "文献档案",
    "restoration": "修复保护",
    "product_dev": "文创开发",
    "festival": "民俗节庆",
    "digital_archive": "数字档案",
    "cooperation": "合作交流",
    "rights": "知识产权",
    "annual_report": "年度报告",
    "proofing_permit": "打样许可",
}

CANONICAL_PROJECT_NAME = "潮绣钉金绣技艺"
CANONICAL_PROJECT_ID = 4
CANONICAL_PERMIT_ID = 1

# 请求级上下文：通用资源路由把动作附加字段（凭据号、撤回处理结果等）放进来，
# 避免改动所有模块服务的方法签名。
_REQUEST_CTX: ContextVar[dict[str, Any] | None] = ContextVar(
    "project_flow_request_context", default=None
)


@contextmanager
def request_context(data: dict[str, Any] | None):
    token = _REQUEST_CTX.set(dict(data or {}))
    try:
        yield
    finally:
        _REQUEST_CTX.reset(token)


def current_context() -> dict[str, Any]:
    return dict(_REQUEST_CTX.get() or {})


def context_credential(ctx: dict[str, Any] | None = None) -> str:
    ctx = ctx if ctx is not None else current_context()
    for key in (
        "credential", "credential_no", "project_credential",
        "项目生效凭据", "生效凭据号", "项目凭据号", "项目凭据", "凭据号",
    ):
        value = ctx.get(key)
        if value and str(value).strip():
            return str(value).strip()
    return ""


def ts_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _token() -> str:
    return uuid.uuid4().hex[:8].upper()


def new_receipt_no(project_id: Any) -> str:
    return f"HZSL-{int(project_id or 0):04d}-{datetime.now():%Y%m%d%H%M%S}-{_token()}"


def new_credential_no(project: dict[str, Any], generation: int) -> str:
    reg = str(project.get("登记编号") or "").strip() or f"HERI-{int(project.get('id', 0) or 0):04d}"
    return f"YXJ-{reg}-G{generation}"


def new_permit_no(permit_id: int) -> str:
    return f"DY-{permit_id:04d}-{datetime.now():%Y%m%d}"


def normalize_decision(raw: Any) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    if text in DECISION_ALIASES:
        return DECISION_ALIASES[text]
    for alias, canonical in DECISION_ALIASES.items():
        if alias in text:
            return canonical
    return ""


def normalize_physical(raw: Any) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    if text in PHYSICAL_ALIASES:
        return PHYSICAL_ALIASES[text]
    for alias, canonical in PHYSICAL_ALIASES.items():
        if alias in text:
            return canonical
    return text


def parse_quota(raw: Any, default: int = 1) -> int:
    """核准用量：至少为 1。"""
    try:
        value = int(float(raw))
    except (TypeError, ValueError):
        return default
    return max(1, value)


def parse_count(raw: Any, default: int = 0) -> int:
    """已消费用量：允许为 0。"""
    try:
        value = int(float(raw))
    except (TypeError, ValueError):
        return default
    return max(0, value)


# ---------------------------------------------------------------------------
# 项目凭据与回执（台账内嵌在项目档案行内，随 heritage_item 事务一起持久化）
# ---------------------------------------------------------------------------

def credential_records(project: dict[str, Any]) -> list[dict[str, Any]]:
    records = project.get("凭据记录")
    if not isinstance(records, list):
        records = []
        project["凭据记录"] = records
    return records


def receipt_records(project: dict[str, Any]) -> list[dict[str, Any]]:
    records = project.get("回执记录")
    if not isinstance(records, list):
        records = []
        project["回执记录"] = records
    return records


def find_credential(project: dict[str, Any], credential_no: str = "") -> dict[str, Any] | None:
    """按凭据号找世代；未给号时返回最近一次有效凭据，否则返回最近一世代。"""
    creds = credential_records(project)
    if credential_no:
        for cred in creds:
            if cred.get("credential_no") == credential_no or cred.get("凭据号") == credential_no:
                return cred
        top = str(project.get("生效凭据号") or "").strip()
        if top and top == credential_no:
            return next((c for c in creds if c.get("credential_no") == top), None)
    active = [c for c in creds if c.get("status") == CRED_ACTIVE]
    if active:
        return active[-1]
    return creds[-1] if creds else None


def active_credential(project: dict[str, Any]) -> dict[str, Any] | None:
    return next((c for c in credential_records(project) if c.get("status") == CRED_ACTIVE), None)


def original_receipt(project: dict[str, Any], credential: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """找到某次生效凭据对应的原始录入回执（优先凭据上记录的 receipt_no）。"""
    receipts = receipt_records(project)
    if credential and credential.get("receipt_no"):
        hit = next((r for r in receipts if r.get("receipt_no") == credential["receipt_no"]), None)
        if hit:
            return hit
    for receipt in receipts:
        if receipt.get("kind") in ("项目录入确认", "重新办理确认") and receipt.get("result") == "accepted":
            return receipt
    return receipts[0] if receipts else None


def append_receipt(
    project: dict[str, Any],
    *,
    kind: str,
    action: str,
    result: str,
    message: str,
    credential_no: str = "",
    operator: str = "",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    receipt = {
        "receipt_no": new_receipt_no(project.get("id")),
        "kind": kind,
        "action": action,
        "result": result,
        "message": message,
        "credential_no": credential_no,
        "operator": operator,
        "at": ts_text(),
    }
    if extra:
        receipt.update(extra)
    receipt_records(project).append(receipt)
    project["最近回执号"] = receipt["receipt_no"]
    return receipt


def issue_credential(
    project: dict[str, Any],
    *,
    action: str = "录入项目",
    operator: str = "",
    kind: str = "项目录入确认",
    message: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """为项目当前这次生效签发新的凭据世代与录入回执。"""
    creds = credential_records(project)
    generation = max((int(c.get("generation", 0) or 0) for c in creds), default=0) + 1
    cred_no = new_credential_no(project, generation)
    receipt = append_receipt(
        project,
        kind=kind,
        action=action,
        result="accepted",
        message=message or f"项目确认生效，签发项目生效凭据「{cred_no}」，凭此凭据识别同一次生效操作。",
        credential_no=cred_no,
        operator=operator,
    )
    cred = {
        "credential_no": cred_no,
        "generation": generation,
        "project_id": project.get("id"),
        "project_name": project.get("项目名称", ""),
        "registration_no": str(project.get("登记编号") or "").strip(),
        "status": CRED_ACTIVE,
        "issued_action": action,
        "issued_at": ts_text(),
        "receipt_no": receipt["receipt_no"],
        "revoked_at": None,
        "revoke_action": "",
        "revoke_reason": "",
    }
    creds.append(cred)
    project["生效凭据号"] = cred_no
    project["项目生效凭据"] = cred_no
    project["凭据状态"] = CRED_ACTIVE
    project["凭据版本"] = generation
    return cred, receipt


def revoke_credentials(
    project: dict[str, Any], *, action: str = "撤回记录", reason: str = "项目档案撤回"
) -> list[dict[str, Any]]:
    revoked: list[dict[str, Any]] = []
    for cred in credential_records(project):
        if cred.get("status") == CRED_ACTIVE:
            cred["status"] = CRED_REVOKED
            cred["revoked_at"] = ts_text()
            cred["revoke_action"] = action
            cred["revoke_reason"] = reason
            revoked.append(cred)
    if credential_records(project):
        project["凭据状态"] = CRED_REVOKED
    project["撤回时间"] = ts_text()
    project["撤回动作"] = action
    return revoked


def find_project(project_id: Any = None, name: str = "") -> dict[str, Any] | None:
    if project_id not in (None, "", 0):
        try:
            found = store.find(PROJECT_MODULE, int(project_id))
            if found:
                return found
        except (TypeError, ValueError):
            pass
    name = str(name or "").strip()
    if name:
        return next(
            (r for r in store.rows(PROJECT_MODULE) if str(r.get("项目名称") or "").strip() == name),
            None,
        )
    return None


def find_credential_global(credential_no: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """在全部项目档案中按凭据号定位 (项目行, 凭据记录)。"""
    credential_no = str(credential_no or "").strip()
    if not credential_no:
        return None, None
    for project in store.rows(PROJECT_MODULE):
        cred = find_credential(project, credential_no)
        if cred and (cred.get("credential_no") == credential_no or project.get("生效凭据号") == credential_no):
            return project, cred
    return None, None


def verify_credential(credential_no: str, expected_project: str = "") -> dict[str, Any]:
    """校验项目生效凭据当前是否可用于登记/批准。"""
    credential_no = str(credential_no or "").strip()
    if not credential_no:
        return {
            "valid": False,
            "code": "CREDENTIAL_MISSING",
            "message": "缺少项目生效凭据，请从非遗项目原录入回执中获取凭据号。",
            "project_id": None,
            "project_name": "",
            "credential_no": "",
            "project_status": "",
            "credential": None,
        }
    project, cred = find_credential_global(credential_no)
    if project is None or cred is None:
        return {
            "valid": False,
            "code": "CREDENTIAL_NOT_FOUND",
            "message": f"项目生效凭据「{credential_no}」不存在，请核对非遗项目原录入回执。",
            "project_id": None,
            "project_name": "",
            "credential_no": credential_no,
            "project_status": "",
            "credential": None,
        }
    project_name = str(project.get("项目名称") or "")
    expected = str(expected_project or "").strip()
    if expected and expected != project_name and expected not in project_name and project_name not in expected:
        return {
            "valid": False,
            "code": "PROJECT_MISMATCH",
            "message": f"凭据属于项目「{project_name}」，与登记的关联项目「{expected}」不一致。",
            "project_id": project.get("id"),
            "project_name": project_name,
            "credential_no": cred.get("credential_no"),
            "project_status": project.get("status", ""),
            "credential": cred,
        }
    if cred.get("status") == CRED_REVOKED or project.get("status") == STATUS_WITHDRAWN:
        return {
            "valid": False,
            "code": "CREDENTIAL_REVOKED",
            "message": (
                f"项目「{project_name}」已撤回，生效凭据「{cred.get('credential_no', credential_no)}」已失效；"
                "旧页面重放属于同一次凭据的过期操作，不能复活项目或冒充新申报，"
                "恢复保护名录须重新办理确认并取得新凭据。"
            ),
            "project_id": project.get("id"),
            "project_name": project_name,
            "credential_no": cred.get("credential_no"),
            "project_status": project.get("status", ""),
            "credential": cred,
        }
    if project.get("status") != STATUS_CONFIRMED or cred.get("status") != CRED_ACTIVE:
        return {
            "valid": False,
            "code": "PROJECT_NOT_CONFIRMED",
            "message": f"项目「{project_name}」当前状态为「{project.get('status', '未知')}」，凭据尚未生效。",
            "project_id": project.get("id"),
            "project_name": project_name,
            "credential_no": cred.get("credential_no"),
            "project_status": project.get("status", ""),
            "credential": cred,
        }
    return {
        "valid": True,
        "code": "OK",
        "message": f"项目「{project_name}」生效凭据「{cred.get('credential_no')}」校验有效。",
        "project_id": project.get("id"),
        "project_name": project_name,
        "credential_no": cred.get("credential_no"),
        "project_status": project.get("status", ""),
        "credential": cred,
    }


def find_receipt(receipt_no: str) -> dict[str, Any] | None:
    receipt_no = str(receipt_no or "").strip()
    if not receipt_no:
        return None
    for project in store.rows(PROJECT_MODULE):
        for receipt in receipt_records(project):
            if receipt.get("receipt_no") == receipt_no:
                return {
                    "receipt": receipt,
                    "project_id": project.get("id"),
                    "project_name": project.get("项目名称", ""),
                    "project_status": project.get("status", ""),
                }
    return None


# ---------------------------------------------------------------------------
# 跨模块引用盘点
# ---------------------------------------------------------------------------

def _row_references_project(row: dict[str, Any], project: dict[str, Any], link_fields: list[str]) -> bool:
    pid = project.get("id")
    if row.get("项目档案ID") == pid or row.get("project_id") == pid:
        return True
    cred_nos = {c.get("credential_no") for c in credential_records(project) if c.get("credential_no")}
    row_cred = str(row.get("项目生效凭据") or row.get("生效凭据号") or row.get("项目凭据号") or "").strip()
    if row_cred and row_cred in cred_nos:
        return True
    name = str(project.get("项目名称") or "").strip()
    if name:
        for field in link_fields:
            value = str(row.get(field) or "").strip()
            if value and (value == name or name in value or value in name):
                return True
    return False


def gather_references(project: dict[str, Any]) -> list[dict[str, Any]]:
    """盘点所有引用同一份项目档案的下游记录，并标注凭据资格是否仍可用。"""
    result: list[dict[str, Any]] = []
    project_cred_nos = {
        c.get("credential_no"): c
        for c in credential_records(project)
        if c.get("credential_no")
    }
    for module, link_fields in REFERENCE_LINK_FIELDS.items():
        for row in store.rows(module):
            if not _row_references_project(row, project, link_fields):
                continue
            row_cred = str(row.get("项目生效凭据") or row.get("生效凭据号") or row.get("项目凭据号") or "").strip()
            cred_record = project_cred_nos.get(row_cred) if row_cred else None
            status = str(row.get("status") or "")
            pending = bool(row.get("pending")) or status in (STATUS_DRAFT, STATUS_PENDING)
            replay_source = str(row.get("引用来源") or row.get("source") or "")
            is_replay = bool(row.get("旧页面重放")) or "旧页面重放" in replay_source or "重放" in replay_source
            if row_cred:
                credential_state = cred_record.get("status") if cred_record else "凭据号不在项目台账"
            else:
                credential_state = "未携带项目生效凭据（仅名称关联）"
            # 残留引用不具备可消费资格：凭据缺失/失效，或记录本身尚未办结。
            qualification_usable = (
                bool(row_cred)
                and cred_record is not None
                and cred_record.get("status") == CRED_ACTIVE
                and project.get("status") == STATUS_CONFIRMED
                and status == STATUS_CONFIRMED
            )
            title_field = REFERENCE_TITLE_FIELDS.get(module, link_fields[0])
            result.append(
                {
                    "module": module,
                    "module_name": MODULE_DISPLAY_NAMES.get(module, module),
                    "id": row.get("id"),
                    "title": str(row.get(title_field) or row.get(link_fields[0]) or ""),
                    "link_field": link_fields[0],
                    "link_value": str(row.get(link_fields[0]) or ""),
                    "status": status,
                    "pending": pending,
                    "abnormal": bool(row.get("abnormal")),
                    "credential_no": row_cred,
                    "credential_state": credential_state,
                    "reference_source": replay_source,
                    "is_old_page_replay": is_replay,
                    "qualification_usable": qualification_usable,
                    "borrow_allowed": False if is_replay or not qualification_usable else True,
                    "record": row,
                }
            )
    result.sort(key=lambda item: (not item["pending"], item["module"], int(item["id"] or 0)))
    return result


# ---------------------------------------------------------------------------
# 打样许可：独立于项目凭据的“真实获准 + 一件用量”资格
# ---------------------------------------------------------------------------

def permit_remaining(permit: dict[str, Any]) -> int:
    quota = parse_quota(permit.get("限额件数"), 1)
    used = parse_count(permit.get("已用件数"), 0)
    return max(0, quota - used)


def permit_links_project(permit: dict[str, Any], project: dict[str, Any]) -> bool:
    if permit.get("项目档案ID") == project.get("id"):
        return True
    if str(permit.get("项目名称") or "").strip() == str(project.get("项目名称") or "").strip():
        return True
    cred = str(permit.get("项目生效凭据") or "").strip()
    return bool(cred and any(c.get("credential_no") == cred for c in credential_records(project)))


def permit_verdict(permit: dict[str, Any], project: dict[str, Any] | None = None) -> dict[str, str]:
    """计算原单当前对打样许可的判定：可试产 / 待补审 / 不可试产。"""
    status = str(permit.get("状态") or "")
    remaining = permit_remaining(permit)
    decision = str(permit.get("撤回处理结果") or "").strip()
    project_status = str((project or {}).get("status") or "")

    if status == PERMIT_TERMINATED or decision == DECISION_TERMINATE:
        return {
            "verdict": "不可试产",
            "code": "PERMIT_TERMINATED",
            "reason": "打样许可已按撤回处理结果终止，不得再启动或消费用量。",
        }
    if remaining <= 0:
        return {
            "verdict": "不可试产",
            "code": "QUOTA_EXHAUSTED",
            "reason": f"许可核准 {parse_quota(permit.get('限额件数'), 1)} 件用量已全部消费，不能再次打样。",
        }
    if status == PERMIT_REVIEW:
        return {
            "verdict": "待补审",
            "code": "REVIEW_PENDING",
            "reason": "项目撤回后的处理结果登记为「待补审」，补审通过前不得启动打样。",
        }
    if status == PERMIT_PENDING:
        return {
            "verdict": "待补审",
            "code": "PERMIT_NOT_APPROVED",
            "reason": "打样许可尚待批准，不能启动试产。",
        }
    if project_status == STATUS_WITHDRAWN and not decision:
        return {
            "verdict": "待补审",
            "code": "WITHDRAWAL_HANDLING_REQUIRED",
            "reason": "项目已撤回，但尚未登记实物是否试产、原许可用途与撤回处理结果，需经办人补审后再定。",
        }
    if status == PERMIT_APPROVED and remaining > 0:
        if project_status == STATUS_WITHDRAWN:
            return {
                "verdict": "可试产",
                "code": "TRIAL_ALLOWED_AFTER_WITHDRAWAL",
                "reason": (
                    f"该许可为真实获批资格，撤回处理结果为「{decision or DECISION_CONTINUE}」，"
                    f"实物状态「{permit.get('实物试产状态', PHYSICAL_NOT_STARTED)}」，仍有 {remaining} 件可消费用量。"
                ),
            }
        return {
            "verdict": "可试产",
            "code": "TRIAL_ALLOWED",
            "reason": f"许可已批准且仍有 {remaining} 件可消费用量，可按原用途启动一件原样试产。",
        }
    return {
        "verdict": "待补审",
        "code": "PERMIT_STATE_UNCLEAR",
        "reason": f"许可当前状态「{status or '未知'}」，需人工补审确认。",
    }


def append_permit_log(permit: dict[str, Any], *, action: str, result: str, message: str, operator: str = "") -> dict[str, Any]:
    logs = permit.setdefault("操作记录", [])
    if not isinstance(logs, list):
        logs = []
        permit["操作记录"] = logs
    entry = {"at": ts_text(), "action": action, "result": result, "message": message, "operator": operator}
    logs.append(entry)
    return entry


# ---------------------------------------------------------------------------
# 经办人原单工作台聚合
# ---------------------------------------------------------------------------

def build_project_order(project_id: int) -> dict[str, Any] | None:
    project = find_project(project_id=project_id)
    if project is None:
        return None

    references = gather_references(project)
    permits = [
        p for p in store.rows(PERMIT_MODULE)
        if permit_links_project(p, project)
    ]
    permit_views: list[dict[str, Any]] = []
    for permit in permits:
        verdict = permit_verdict(permit, project)
        view = dict(permit)
        view["剩余件数"] = permit_remaining(permit)
        view["trial"] = verdict
        permit_views.append(view)

    verdicts = [view["trial"]["verdict"] for view in permit_views]
    if "可试产" in verdicts:
        top_verdict = "可试产"
    elif "待补审" in verdicts:
        top_verdict = "待补审"
    elif permit_views:
        top_verdict = "不可试产"
    else:
        top_verdict = "无打样许可"

    pending_refs = [ref for ref in references if ref["pending"]]
    next_actions: list[str] = []
    if project.get("status") == STATUS_WITHDRAWN:
        if not any(p.get("撤回处理结果") for p in permits):
            next_actions.append("登记项目撤回处理结果（实物试产情况 / 处理决定 / 备注）")
        if any(v["trial"]["code"] == "REVIEW_PENDING" for v in permit_views):
            next_actions.append("补审通过后启动唯一一件打样用量")
    if top_verdict == "可试产":
        next_actions.append("在打样许可上执行「启动试产」，消费且仅消费一件核准用量")
    if project.get("status") == STATUS_WITHDRAWN:
        next_actions.append("如需恢复保护名录，对项目执行「重新办理确认」取得新凭据")

    return {
        "project": project,
        "project_id": project.get("id"),
        "verdict": top_verdict,
        "summary": {
            "pending_references": len(pending_refs),
            "references_total": len(references),
            "permits_total": len(permit_views),
            "trial_allowed": top_verdict == "可试产",
            "review_required": top_verdict == "待补审",
            "withdrawn": project.get("status") == STATUS_WITHDRAWN,
            "active_credential": (active_credential(project) or {}).get("credential_no") or "",
        },
        "credentials": credential_records(project),
        "receipts": list(reversed(receipt_records(project))),
        "references": references,
        "pending_references": pending_refs,
        "proofing_permits": permit_views,
        "next_actions": next_actions,
    }


# ---------------------------------------------------------------------------
# 标准场景编排（供 bootstrap 接口与测试复用）
# ---------------------------------------------------------------------------

def ensure_canonical_scenario() -> dict[str, Any]:
    """确保叙述中的标准场景存在：撤回项目 + ≥2 待处理引用 + 一件未启动打样许可 + 旧页重放草稿。

    若种子数据已包含同名场景则直接返回原单；否则通过领域服务按真实顺序编排。
    """
    existing = find_project(name=CANONICAL_PROJECT_NAME)
    if existing is not None:
        order = build_project_order(existing["id"])
        assert order is not None
        return order

    # 延迟导入，避免服务层与流程层的导入环。
    from app.services.heritage_item import HeritageItemService
    from app.services.product_dev import ProductDevService
    from app.services.proofing_permit import ProofingPermitService
    from app.services.skill_record import SkillRecordService

    hsvc = HeritageItemService()
    project, _ = hsvc.create_entry(
        {
            "项目名称": CANONICAL_PROJECT_NAME,
            "所属类别": "传统美术",
            "申报地区": "广东省潮州市",
            "保护单位": "潮州市工艺美术保护中心",
            "登记编号": "HERI-CX-2026-007",
            "负责人": "陈守正",
            "生效版本": "G1",
            "备注说明": "标准演练场景项目。",
        }
    )
    assert project is not None
    pid = project["id"]
    confirmed, msg = hsvc.run_action(pid, "录入项目")
    assert confirmed is not None, msg
    credential_no = confirmed["生效凭据号"]

    permit_svc = ProofingPermitService()
    permit, errors = permit_svc.create_entry(
        {
            "项目档案ID": pid,
            "项目名称": CANONICAL_PROJECT_NAME,
            "项目生效凭据": credential_no,
            "文创负责人": "林砚秋",
            "许可用途": "潮绣钉金绣纹样文创丝巾单件打样（原样件），仅限一件",
            "限额件数": 1,
        }
    )
    assert permit is not None, errors

    psvc = ProductDevService()
    replay_draft, _ = psvc.create_entry(
        {
            "产品名称": "潮绣钉金绣·丝巾打样草稿（旧页重放）",
            "融入技艺": CANONICAL_PROJECT_NAME,
            "设计稿号": "DES-REPLAY-001",
            "引用来源": "旧页面重放",
            "备注说明": "仅由旧录入页面重放生成，无有效项目生效凭据，不得借用打样用量。",
        }
    )
    assert replay_draft is not None

    ssvc = SkillRecordService()
    skill, _ = ssvc.create_entry(
        {
            "关联项目": CANONICAL_PROJECT_NAME,
            "记录日期": "2026-11-28",
            "记录形式": "工序实录视频",
            "存储位置": "/records/chaoxiu-dingjin.mp4",
            "登记编号": "SKIL-CX-007",
            "负责人": "陈守正",
        }
    )
    assert skill is not None

    withdrawn, msg = hsvc.run_action(pid, "撤回记录")
    assert withdrawn is not None, msg

    # 经办人登记撤回处理结果：实物未启动，许可保留唯一一件用量。
    with request_context(
        {
            "action": "登记撤回处理",
            "实物是否已经试产": PHYSICAL_NOT_STARTED,
            "处理结果": DECISION_CONTINUE,
            "处理备注": "原样件尚未试产；原许可用途为单件丝巾打样；项目撤回不自动终止许可。",
            "operator": "经办人",
        }
    ):
        handled, hmsg = permit_svc.run_action(permit["id"], "登记撤回处理")
    assert handled is not None, hmsg

    order = build_project_order(pid)
    assert order is not None
    return order
