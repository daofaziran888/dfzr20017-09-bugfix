<template>
  <section class="page" data-module="proofing_permit" data-testid="proofing-permits-page">
    <header class="page-head">
      <div>
        <h2>文创打样许可台账</h2>
        <p class="page-desc">
          打样许可凭项目生效凭据批准，核准用量（如只限一件）独立于项目档案；项目撤回不自动终止许可，
          须登记实物试产情况、原许可用途与撤回处理结果。旧页面重放的产品草稿不得借用本台账用量。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create-permit" type="button" @click="openCreate">
          批准打样许可
        </button>
        <button class="btn" data-testid="refresh-permits" type="button" @click="load">刷新</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>
    <p v-if="noticeMessage" class="notice-text" role="status">{{ noticeMessage }}</p>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>许可编号</th><th>项目</th><th>文创负责人</th><th>原许可用途</th>
            <th>核准/已用/剩余</th><th>状态</th><th>实物试产</th><th>撤回处理</th>
            <th>判定</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="permit in permits" :key="permit.id" :data-testid="`permit-row-${permit.id}`">
            <td class="mono">{{ permit.许可编号 }}</td>
            <td>
              {{ permit.项目名称 }}
              <br />
              <RouterLink class="link" :to="`/project-order/${permit.项目档案ID}`" data-testid="open-order">
                查看原单
              </RouterLink>
            </td>
            <td>{{ permit.文创负责人 || '—' }}</td>
            <td class="purpose-cell">{{ permit.许可用途 }}</td>
            <td>{{ permit.限额件数 }} / {{ permit.已用件数 }} / <b>{{ permit.剩余件数 }}</b></td>
            <td><span class="status-pill" :data-status="permit.status">{{ permit.status }}</span></td>
            <td>{{ permit.实物试产状态 }}</td>
            <td>{{ permit.撤回处理结果 || '未登记' }}</td>
            <td>
              <span class="verdict-chip" :class="chipClass(permit.trial?.verdict ?? '')">
                {{ permit.trial?.verdict ?? '—' }}
              </span>
            </td>
            <td class="row-actions">
              <button
                v-if="permit.trial?.verdict === '可试产' && Number(permit.剩余件数) > 0"
                class="link"
                type="button"
                :data-testid="`permit-start-${permit.id}`"
                @click="act(permit, '启动试产')"
              >启动试产</button>
              <button
                v-if="permit.status === '待补审'"
                class="link"
                type="button"
                :data-testid="`permit-review-${permit.id}`"
                @click="act(permit, '补审通过')"
              >补审通过</button>
              <button
                class="link"
                type="button"
                :data-testid="`permit-withdraw-${permit.id}`"
                @click="openWithdrawal(permit)"
              >登记撤回处理</button>
              <button
                v-if="permit.实物试产状态 === '试产中'"
                class="link"
                type="button"
                @click="act(permit, '完成试产')"
              >完成试产</button>
              <button
                v-if="permit.status !== '已终止'"
                class="link danger-link"
                type="button"
                @click="act(permit, '终止许可')"
              >终止许可</button>
            </td>
          </tr>
          <tr v-if="!permits.length">
            <td colspan="10" class="empty-state">暂无打样许可</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-permit-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>批准打样许可</h3>
        <p class="form-hint">许可只能凭当前有效的项目生效凭据批准；项目已撤回或凭据失效时将被拒绝。</p>
        <label class="create-field"><span>项目档案 ID（与项目名称至少填一项）</span>
          <input v-model="form.项目档案ID" data-testid="permit-create-project-id" placeholder="如 4" />
        </label>
        <label class="create-field"><span>项目名称</span>
          <input v-model="form.项目名称" data-testid="permit-create-project-name" />
        </label>
        <label class="create-field"><span>项目生效凭据号 *</span>
          <input v-model="form.项目生效凭据" required data-testid="permit-create-credential" placeholder="如 YXJ-HERI-CX-2026-007-G1" />
        </label>
        <label class="create-field"><span>文创负责人</span>
          <input v-model="form.文创负责人" data-testid="permit-create-owner" />
        </label>
        <label class="create-field"><span>原许可用途 *</span>
          <input v-model="form.许可用途" required data-testid="permit-create-purpose" placeholder="如：纹样丝巾单件打样" />
        </label>
        <label class="create-field"><span>核准件数（只限一件填 1）</span>
          <input v-model="form.限额件数" type="number" min="1" data-testid="permit-create-quota" />
        </label>
        <label class="create-field"><span>许可编号（留空自动生成）</span>
          <input v-model="form.许可编号" data-testid="permit-create-no" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-create-permit" :disabled="creating">
            {{ creating ? '提交中…' : '批准许可' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="withdrawalPermit" class="modal-backdrop" data-testid="permit-withdrawal-modal">
      <form class="modal" @submit.prevent="submitWithdrawal">
        <h3>登记撤回处理 — {{ withdrawalPermit.许可编号 }}</h3>
        <label class="create-field"><span>实物是否已经试产</span>
          <select v-model="withdrawalForm.physical" data-testid="permit-withdrawal-physical">
            <option value="未启动">未启动</option>
            <option value="试产中">试产中</option>
            <option value="已试产">已试产</option>
          </select>
        </label>
        <label class="create-field"><span>项目撤回处理结果</span>
          <select v-model="withdrawalForm.decision" data-testid="permit-withdrawal-decision">
            <option value="继续履行">继续履行</option>
            <option value="待补审">待补审</option>
            <option value="终止">终止</option>
          </select>
        </label>
        <label class="create-field"><span>处理备注</span>
          <textarea v-model="withdrawalForm.note" rows="3" data-testid="permit-withdrawal-note"></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="withdrawalPermit = null">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-permit-withdrawal">提交</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { createProofingPermit, listProofingPermits, runPermitAction } from '@/api/backend-service'
import type { ProofingPermit } from '@/data/types'

const permits = ref<ProofingPermit[]>([])
const errorMessage = ref('')
const noticeMessage = ref('')
const showCreate = ref(false)
const creating = ref(false)
const form = ref<Record<string, string>>({
  项目档案ID: '', 项目名称: '', 项目生效凭据: '', 文创负责人: '',
  许可用途: '', 限额件数: '1', 许可编号: '',
})
const withdrawalPermit = ref<ProofingPermit | null>(null)
const withdrawalForm = ref({ physical: '未启动', decision: '继续履行', note: '' })

function chipClass(verdict: string): string {
  if (verdict === '可试产') return 'chip-allow'
  if (verdict === '待补审') return 'chip-review'
  return 'chip-deny'
}

async function load() {
  errorMessage.value = ''
  try {
    permits.value = await listProofingPermits()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '打样许可读取失败'
  }
}

function openCreate() {
  form.value = {
    项目档案ID: '', 项目名称: '', 项目生效凭据: '', 文创负责人: '',
    许可用途: '', 限额件数: '1', 许可编号: '',
  }
  errorMessage.value = ''
  noticeMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const values: Record<string, string> = { ...form.value }
    if (!values['项目档案ID']) delete values['项目档案ID']
    const result = await createProofingPermit(values)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    noticeMessage.value = result.message
    await load()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '许可批准失败'
  } finally {
    creating.value = false
  }
}

function openWithdrawal(permit: ProofingPermit) {
  withdrawalPermit.value = permit
  withdrawalForm.value = {
    physical: permit.实物试产状态 || '未启动',
    decision: ['继续履行', '待补审', '终止'].includes(permit.撤回处理结果) ? permit.撤回处理结果 : '继续履行',
    note: permit.撤回处理备注 || '',
  }
}

async function submitWithdrawal() {
  if (!withdrawalPermit.value) return
  errorMessage.value = ''
  try {
    const result = await runPermitAction(withdrawalPermit.value.id, '登记撤回处理', {
      实物是否已经试产: withdrawalForm.value.physical,
      处理结果: withdrawalForm.value.decision,
      处理备注: withdrawalForm.value.note,
      operator: '文创负责人',
    })
    if (!result.ok) throw new Error(result.message)
    withdrawalPermit.value = null
    noticeMessage.value = result.message
    await load()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '撤回处理登记失败'
  }
}

async function act(permit: ProofingPermit, action: string) {
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const result = await runPermitAction(permit.id, action, { operator: '文创负责人' })
    if (!result.ok) throw new Error(result.message)
    noticeMessage.value = result.message
    await load()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '许可操作失败'
  }
}

onMounted(load)
</script>
