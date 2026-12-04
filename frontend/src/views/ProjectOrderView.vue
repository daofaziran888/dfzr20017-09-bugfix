<template>
  <section class="page order-page" data-testid="project-order-page">
    <header class="page-head">
      <div>
        <button class="btn ghost back-btn" type="button" data-testid="back-to-heritage" @click="goBack">
          ← 返回非遗项目工作台
        </button>
        <h2>项目原单工作台</h2>
        <p class="page-desc">
          经办人从非遗项目工作台进入原单，核对项目生效凭据、原录入回执、待处理引用与打样许可，
          判定当前是「可试产」还是「待补审」。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="reload-order" type="button" :disabled="loading" @click="load">
          {{ loading ? '刷新中…' : '刷新原单' }}
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text order-alert" role="alert">{{ errorMessage }}</p>
    <p v-if="actionMessage" class="notice-text order-alert" role="status">{{ actionMessage }}</p>

    <div v-if="loading && !order" class="order-loading">正在读取原单…</div>

    <template v-else-if="order">
      <!-- 总判定 -->
      <article
        class="verdict-banner"
        :class="verdictClass"
        data-testid="order-verdict"
        :data-verdict="order.verdict"
      >
        <div class="verdict-main">
          <span class="verdict-label">原单处置判定</span>
          <strong class="verdict-value">{{ order.verdict }}</strong>
        </div>
        <div class="verdict-meta">
          <span>待处理引用 <b data-testid="pending-ref-count">{{ order.summary.pending_references }}</b> 份</span>
          <span>打样许可 <b>{{ order.summary.permits_total }}</b> 份</span>
          <span>当前凭据 <b>{{ order.summary.active_credential || '无有效凭据' }}</b></span>
        </div>
      </article>

      <ul v-if="order.next_actions.length" class="next-actions" data-testid="next-actions">
        <li v-for="(tip, idx) in order.next_actions" :key="idx">{{ tip }}</li>
      </ul>

      <!-- 项目档案与凭据 -->
      <div class="order-grid">
        <section class="order-card" data-testid="project-card">
          <h3>项目档案</h3>
          <dl class="detail-list">
            <dt>项目名称</dt><dd>{{ order.project['项目名称'] }}</dd>
            <dt>登记编号</dt><dd>{{ order.project['登记编号'] || '—' }}</dd>
            <dt>当前状态</dt>
            <dd><span class="status-pill" :data-status="order.project.status">{{ order.project.status }}</span></dd>
            <dt>生效凭据号</dt><dd class="mono">{{ order.project['生效凭据号'] || '—' }}</dd>
            <dt>凭据状态</dt>
            <dd>
              <span class="cred-badge" :class="credentialBadgeClass(order.project['凭据状态'] as string)">
                {{ order.project['凭据状态'] || '—' }}
              </span>
            </dd>
            <dt>负责人</dt><dd>{{ order.project['负责人'] || '—' }}</dd>
            <dt>备注</dt><dd>{{ order.project['备注说明'] || '—' }}</dd>
          </dl>
          <div class="card-actions">
            <button
              class="btn"
              type="button"
              data-testid="simulate-replay"
              @click="simulateOldReplay"
            >
              模拟旧页面重放「录入项目」
            </button>
          </div>
        </section>

        <!-- 原录入回执 -->
        <section class="order-card" data-testid="receipts-card">
          <h3>原录入回执（撤回后仍可查）</h3>
          <div class="receipt-list">
            <article
              v-for="receipt in order.receipts"
              :key="receipt.receipt_no"
              class="receipt-item"
              :data-testid="`receipt-${receipt.receipt_no}`"
            >
              <div class="receipt-head">
                <span class="receipt-kind">{{ receipt.kind }}</span>
                <span class="receipt-result" :class="`result-${receipt.result}`">{{ receipt.result }}</span>
                <span class="receipt-at">{{ receipt.at }}</span>
              </div>
              <p class="receipt-msg">{{ receipt.message }}</p>
              <p class="receipt-no mono">回执号：{{ receipt.receipt_no }}</p>
              <p v-if="receipt.credential_no" class="receipt-no mono">凭据号：{{ receipt.credential_no }}</p>
            </article>
            <p v-if="!order.receipts.length" class="empty-state">暂无回执记录</p>
          </div>
        </section>
      </div>

      <!-- 待处理引用 -->
      <section class="order-card" data-testid="references-card">
        <h3>同一份项目档案的引用（{{ order.references.length }}，其中待处理 {{ order.summary.pending_references }}）</h3>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>来源模块</th><th>引用记录</th><th>关联字段</th><th>状态</th>
                <th>凭据</th><th>旧页重放</th><th>可否借用资格</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="ref in order.references"
                :key="`${ref.module}-${ref.id}`"
                :data-testid="`reference-row-${ref.module}-${ref.id}`"
              >
                <td>{{ ref.module_name }}</td>
                <td>{{ ref.title }}<br /><span class="muted mono">#{{ ref.id }}</span></td>
                <td>{{ ref.link_field }}：{{ ref.link_value }}</td>
                <td><span class="status-pill" :data-status="ref.status">{{ ref.status }}</span></td>
                <td>
                  <span class="cred-badge" :class="ref.qualification_usable ? 'cred-valid' : 'cred-revoked'">
                    {{ ref.credential_state }}
                  </span>
                </td>
                <td>{{ ref.is_old_page_replay ? '是（旧页面重放）' : '否' }}</td>
                <td>
                  <span :class="ref.borrow_allowed ? 'tag-allow' : 'tag-deny'">
                    {{ ref.borrow_allowed ? '可随有效凭据核验' : '不可借用' }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- 打样许可 -->
      <section class="order-card" data-testid="permits-card">
        <h3>文创打样许可（真实获准的一件用量，与旧录入残留资格分开）</h3>
        <div v-for="permit in order.proofing_permits" :key="permit.id" class="permit-block" :data-testid="`permit-${permit.id}`">
          <div class="permit-head">
            <div>
              <strong class="mono">{{ permit.许可编号 }}</strong>
              <span class="status-pill" :data-status="permit.status">{{ permit.status }}</span>
              <span
                class="verdict-chip"
                :class="verdictChipClass(permit.trial?.verdict ?? '')"
                data-testid="permit-trial-verdict"
              >
                {{ permit.trial?.verdict ?? '—' }}
              </span>
            </div>
            <div class="card-actions">
              <button class="btn" type="button" data-testid="record-withdrawal" @click="openWithdrawal(permit)">
                登记撤回处理
              </button>
              <button
                v-if="permit.status === '待补审'"
                class="btn primary"
                type="button"
                data-testid="review-pass"
                :disabled="busyId === permit.id"
                @click="actOnPermit(permit, '补审通过')"
              >
                补审通过
              </button>
              <button
                v-if="permit.trial?.verdict === '可试产' && permit.剩余件数 > 0"
                class="btn primary"
                type="button"
                data-testid="start-proofing"
                :disabled="busyId === permit.id"
                @click="actOnPermit(permit, '启动试产')"
              >
                启动打样（消费 {{ permit.剩余件数 }} 件）
              </button>
              <button
                v-if="permit.实物试产状态 === '试产中'"
                class="btn"
                type="button"
                data-testid="finish-trial"
                :disabled="busyId === permit.id"
                @click="actOnPermit(permit, '完成试产')"
              >
                登记实物已试产
              </button>
              <button
                v-if="permit.status !== '已终止'"
                class="btn danger"
                type="button"
                data-testid="terminate-permit"
                :disabled="busyId === permit.id"
                @click="actOnPermit(permit, '终止许可')"
              >
                终止许可
              </button>
            </div>
          </div>
          <p class="permit-reason">{{ permit.trial?.reason }}</p>
          <dl class="detail-list permit-details">
            <dt>文创负责人</dt><dd>{{ permit.文创负责人 || '—' }}</dd>
            <dt>原许可用途</dt><dd>{{ permit.许可用途 }}</dd>
            <dt>核准 / 已用 / 剩余</dt>
            <dd><b>{{ permit.限额件数 }}</b> / {{ permit.已用件数 }} / <b data-testid="permit-remaining">{{ permit.剩余件数 }}</b> 件</dd>
            <dt>实物是否已经试产</dt><dd>{{ permit.实物试产状态 }}</dd>
            <dt>项目撤回处理结果</dt><dd>{{ permit.撤回处理结果 || '未登记（待补审）' }}</dd>
            <dt>撤回处理备注</dt><dd>{{ permit.撤回处理备注 || '—' }}</dd>
            <dt>许可凭据</dt><dd class="mono">{{ permit.项目生效凭据 }}</dd>
          </dl>
          <details class="permit-log">
            <summary>许可操作记录（{{ permit.操作记录?.length ?? 0 }}）</summary>
            <ul>
              <li v-for="(log, i) in permit.操作记录 ?? []" :key="i">
                <span class="mono">{{ log.at }}</span> · {{ log.action }}（{{ log.result }}）— {{ log.message }}
              </li>
            </ul>
          </details>
        </div>
        <p v-if="!order.proofing_permits.length" class="empty-state">该项目暂无打样许可。</p>
      </section>
    </template>

    <!-- 撤回处理登记弹窗 -->
    <div v-if="withdrawalPermit" class="modal-backdrop" data-testid="withdrawal-modal">
      <form class="modal" @submit.prevent="submitWithdrawal">
        <h3>登记项目撤回处理 — {{ withdrawalPermit.许可编号 }}</h3>
        <label class="create-field">
          <span>实物是否已经试产</span>
          <select v-model="withdrawalForm.physical" data-testid="withdrawal-physical">
            <option value="未启动">未启动（原样件尚未启动）</option>
            <option value="试产中">试产中</option>
            <option value="已试产">已试产（实物已经试产）</option>
          </select>
        </label>
        <label class="create-field">
          <span>项目撤回处理结果</span>
          <select v-model="withdrawalForm.decision" data-testid="withdrawal-decision">
            <option value="继续履行">继续履行（许可保留可消费用量）</option>
            <option value="待补审">待补审（补审通过前不得打样）</option>
            <option value="终止">终止（许可不再可用）</option>
          </select>
        </label>
        <label class="create-field">
          <span>处理备注（原许可用途与核验情况）</span>
          <textarea v-model="withdrawalForm.note" rows="3" data-testid="withdrawal-note"></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="withdrawalPermit = null">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-withdrawal" :disabled="submitting">
            {{ submitting ? '提交中…' : '提交处理结果' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { getProjectOrder, runAction, runPermitAction } from '@/api/backend-service'
import type { ProjectOrder, ProofingPermit } from '@/data/types'

const route = useRoute()
const router = useRouter()
const projectId = computed(() => String(route.params.projectId ?? ''))

const order = ref<ProjectOrder | null>(null)
const loading = ref(false)
const errorMessage = ref('')
const actionMessage = ref('')
const busyId = ref<number | null>(null)
const withdrawalPermit = ref<ProofingPermit | null>(null)
const submitting = ref(false)
const withdrawalForm = ref({ physical: '未启动', decision: '继续履行', note: '' })

const verdictClass = computed(() => {
  switch (order.value?.verdict) {
    case '可试产': return 'verdict-allow'
    case '待补审': return 'verdict-review'
    case '不可试产': return 'verdict-deny'
    default: return 'verdict-none'
  }
})

function credentialBadgeClass(state: string): string {
  if (state === '有效') return 'cred-valid'
  if (state === '已失效') return 'cred-revoked'
  return 'cred-none'
}

function verdictChipClass(verdict: string): string {
  if (verdict === '可试产') return 'chip-allow'
  if (verdict === '待补审') return 'chip-review'
  return 'chip-deny'
}

function goBack() {
  void router.push('/heritage_item')
}

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    order.value = await getProjectOrder(projectId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '原单读取失败'
  } finally {
    loading.value = false
  }
}

async function simulateOldReplay() {
  if (!order.value) return
  actionMessage.value = ''
  errorMessage.value = ''
  try {
    const credential = String(order.value.project['生效凭据号'] ?? '')
    const result = await runAction('heritage_item', order.value.project_id, '录入项目', { credential })
    if (result.ok) {
      actionMessage.value = `重放未被拦截？${result.message}`
    } else {
      actionMessage.value = `旧页面重放已按凭据拦截：${result.message}`
    }
    await load()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '重放模拟失败'
  }
}

function openWithdrawal(permit: ProofingPermit) {
  withdrawalPermit.value = permit
  withdrawalForm.value = {
    physical: permit.实物试产状态 === '试产中' ? '试产中' : permit.实物试产状态 === '已试产' ? '已试产' : '未启动',
    decision: ['继续履行', '待补审', '终止'].includes(permit.撤回处理结果) ? permit.撤回处理结果 : '继续履行',
    note: permit.撤回处理备注 || '',
  }
}

async function submitWithdrawal() {
  if (!withdrawalPermit.value) return
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await runPermitAction(withdrawalPermit.value.id, '登记撤回处理', {
      实物是否已经试产: withdrawalForm.value.physical,
      处理结果: withdrawalForm.value.decision,
      处理备注: withdrawalForm.value.note,
      operator: '经办人',
    })
    if (!result.ok) throw new Error(result.message)
    withdrawalPermit.value = null
    actionMessage.value = result.message
    await load()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '撤回处理登记失败'
  } finally {
    submitting.value = false
  }
}

async function actOnPermit(permit: ProofingPermit, action: string) {
  busyId.value = permit.id
  errorMessage.value = ''
  actionMessage.value = ''
  try {
    const result = await runPermitAction(permit.id, action, { operator: '经办人' })
    if (!result.ok) throw new Error(result.message)
    actionMessage.value = result.message
    await load()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '许可动作失败'
  } finally {
    busyId.value = null
  }
}

onMounted(load)
</script>
