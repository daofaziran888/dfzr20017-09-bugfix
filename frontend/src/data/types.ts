/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean | unknown
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  /** 表单/筛选使用的前三个字段之外，可显式指定筛选字段。 */
  filterFields?: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  /** 表格在 fields 之外追加展示的服务端字段（如生效凭据号）。 */
  extraColumns?: string[]
  /** 非遗项目行是否提供“原单工作台”入口。 */
  orderWorkbench?: boolean
  /** 文创开发登记产品时必须校验的项目生效凭据字段。 */
  credentialField?: string
  /** 文创开发页是否提供打样许可台账入口。 */
  permitLedger?: boolean
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
  code?: string | null
  details?: Record<string, unknown> | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 项目生效凭据世代。 */
export type CredentialRecord = {
  credential_no: string
  generation: number
  project_id: number
  project_name: string
  registration_no: string
  status: '有效' | '已失效' | string
  issued_action: string
  issued_at: string
  receipt_no: string
  revoked_at?: string | null
  revoke_action?: string
  revoke_reason?: string
}

/** 录入/操作回执。 */
export type ReceiptRecord = {
  receipt_no: string
  kind: string
  action: string
  result: string
  message: string
  credential_no?: string
  operator?: string
  at: string
  request_credential?: string
  reject_code?: string
}

/** 原单中的跨模块引用。 */
export type ProjectReference = {
  module: string
  module_name: string
  id: number
  title: string
  link_field: string
  link_value: string
  status: string
  pending: boolean
  abnormal: boolean
  credential_no: string
  credential_state: string
  reference_source: string
  is_old_page_replay: boolean
  qualification_usable: boolean
  borrow_allowed: boolean
  record: EntryRow
}

/** 打样许可及其原单判定。 */
export type ProofingPermit = EntryRow & {
  许可编号: string
  项目档案ID: number
  项目名称: string
  项目生效凭据: string
  文创负责人: string
  许可用途: string
  限额件数: number
  已用件数: number
  剩余件数: number
  状态: string
  实物试产状态: string
  撤回处理结果: string
  撤回处理备注?: string
  操作记录?: { at: string; action: string; result: string; message: string; operator?: string }[]
  trial?: { verdict: string; code: string; reason: string }
}

/** 经办人原单工作台聚合视图。 */
export type ProjectOrder = {
  project: EntryRow & {
    项目名称: string
    登记编号?: string
    生效凭据号?: string
    凭据状态?: string
    凭据记录?: CredentialRecord[]
    回执记录?: ReceiptRecord[]
  }
  project_id: number
  verdict: '可试产' | '待补审' | '不可试产' | '无打样许可' | string
  summary: {
    pending_references: number
    references_total: number
    permits_total: number
    trial_allowed: boolean
    review_required: boolean
    withdrawn: boolean
    active_credential: string
  }
  credentials: CredentialRecord[]
  receipts: ReceiptRecord[]
  references: ProjectReference[]
  pending_references: ProjectReference[]
  proofing_permits: ProofingPermit[]
  next_actions: string[]
}

export type CredentialVerify = {
  valid: boolean
  code: string
  message: string
  project_id: number | null
  project_name: string
  credential_no: string
  project_status: string
  credential?: CredentialRecord | null
}
