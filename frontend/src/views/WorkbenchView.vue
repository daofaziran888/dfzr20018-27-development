<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button v-if="meta.key === 'shipment' || meta.key === 'rejection_handover'"
          class="btn" data-testid="open-handover" type="button" @click="openHandover">
          拒收交接回查
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in createFormFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="createRequired.includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showAction" class="modal-backdrop" data-testid="action-modal">
      <form class="modal" @submit.prevent="submitAction">
        <h3>{{ pendingAction }} · 箱 {{ activeRow?.箱号 ?? activeRow?.id }}</h3>
        <p v-if="actionHint" class="page-desc">{{ actionHint }}</p>
        <label v-for="field in actionFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="actionValues[field]" :data-testid="`action-input-${field}`" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showAction = false">取消</button>
          <button class="btn primary" data-testid="submit-action" type="submit" :disabled="acting">
            {{ acting ? '提交中…' : '确认执行' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showHandover" class="modal-backdrop" data-testid="handover-modal">
      <div class="modal">
        <h3>拒收交接回查</h3>
        <form class="filter-bar" @submit.prevent="loadHandover">
          <label class="filter-item">
            <span>{{ meta.key === 'shipment' ? '发运单' : '交接单号' }}</span>
            <input v-model="handoverQuery" data-testid="handover-query" :placeholder="meta.key === 'shipment' ? '如 SHIP-003（填登记编号或行号）' : '如 JB-2026-1205-01'" />
          </label>
          <button class="btn" data-testid="handover-load" type="submit">回查</button>
        </form>
        <p v-if="handoverError" class="error-text">{{ handoverError }}</p>
        <dl v-if="handoverView" class="dag-detail" data-testid="handover-result">
          <template v-if="'交接单号' in handoverView">
            <dt>交接单号</dt><dd>{{ handoverView.交接单号 }} · 共 {{ handoverView.箱数 }} 箱</dd>
            <dt>已拒收箱</dt><dd>{{ listText(handoverView.已拒收箱号) }}</dd>
            <dt>已实际收回</dt><dd>{{ listText(handoverView.已实际收回箱号) }}</dd>
            <dt>仍在车上</dt><dd>{{ listText(handoverView.仍在车箱号) }}</dd>
            <dt>待仓库回执</dt><dd>{{ listText(handoverView.待仓库回执箱号) }}</dd>
            <dt>已进待验</dt><dd>{{ listText(handoverView.已进待验箱号) }}</dd>
            <dt>可继续交付</dt><dd>{{ listText(handoverView.可继续交付箱号) }}</dd>
            <dt>须先撤回交仓</dt><dd>{{ listText(handoverView.须先撤回交仓箱号) }}</dd>
          </template>
          <template v-else>
            <dt>发运单</dt><dd>{{ handoverView.发运单 }} · 处置状态：{{ handoverView.处置状态 }}</dd>
            <dt>拒收箱数</dt><dd>{{ handoverView.拒收箱数 }}（在车 {{ handoverView.在车箱数 }}，已收回 {{ handoverView.已收回箱数 }}）</dd>
            <dt>待仓库回执</dt><dd>{{ listText(handoverView.待仓库回执箱号) }}</dd>
            <dt>可继续交付</dt><dd>{{ listText(handoverView.可继续交付箱号) }}</dd>
            <dt>须先撤回交仓</dt><dd>{{ listText(handoverView.须先撤回交仓箱号) }}</dd>
          </template>
        </dl>
        <div class="page-actions">
          <button class="btn" type="button" @click="showHandover = false">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  handoverDetail,
  listEntries,
  moduleMeta,
  runAction as applyAction,
  shipmentHandover,
} from '@/api/backend-service'
import type { EntryRow, HandoverDetail, ShipmentHandover } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const createFormFields = meta.createFields ?? meta.fields
const createRequired = createFormFields.slice(0, 3)

const showAction = ref(false)
const acting = ref(false)
const activeRow = ref<EntryRow | null>(null)
const pendingAction = ref('')
const actionValues = ref<Record<string, string>>({})
const actionFields = computed(() =>
  pendingAction.value ? (meta.actionValues?.[pendingAction.value] ?? []) : [],
)
const actionHint = computed(() => {
  if (!pendingAction.value || !activeRow.value) return ''
  if (pendingAction.value === '提交拒收回执') return '只回执本箱：同车其他箱和早先签领不受影响'
  if (pendingAction.value === '仓库回执') return '仓库只在原拒收单接这一箱，待验区只生成一份库存'
  if (pendingAction.value === '撤回交仓') return '撤回待回仓凭据后，仍可继续交付的箱才可按新址出车'
  if (pendingAction.value === '确认签领') return '已卸待回执或已进待验的箱不能凭新址签领'
  return ''
})

const showHandover = ref(false)
const handoverQuery = ref('')
const handoverError = ref('')
const handoverView = ref<HandoverDetail | ShipmentHandover | null>(null)

const statConfirmedStatus = meta.statuses.includes('已确认')
  ? '已确认'
  : meta.statuses.includes('已回仓')
    ? '已回仓'
    : meta.statuses[meta.statuses.length - 1]
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === statConfirmedStatus).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(createFormFields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  const fields = meta.actionValues?.[action] ?? []
  if (fields.length) {
    activeRow.value = row
    pendingAction.value = action
    actionValues.value = Object.fromEntries(fields.map((field) => [field, '']))
    showAction.value = true
    return
  }
  await performAction(action, row, {})
}

async function submitAction() {
  if (!activeRow.value) return
  await performAction(pendingAction.value, activeRow.value, actionValues.value)
}

async function performAction(action: string, row: EntryRow, values: Record<string, string>) {
  acting.value = true
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message)
    showAction.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    acting.value = false
  }
}

function openHandover() {
  handoverQuery.value = ''
  handoverView.value = null
  handoverError.value = ''
  showHandover.value = true
}

function listText(items: string[] | undefined) {
  return items && items.length ? items.join('、') : '无'
}

async function loadHandover() {
  handoverError.value = ''
  handoverView.value = null
  const query = handoverQuery.value.trim()
  if (!query) {
    handoverError.value = '请填写交接单号或发运单'
    return
  }
  try {
    if (meta.key === 'shipment') {
      const numeric = Number(query)
      const shipment = Number.isInteger(numeric)
        ? { id: numeric }
        : rows.value.find((row) => String(row.登记编号) === query)
      if (!shipment || !Number(shipment.id)) {
        handoverError.value = `当前列表没有发运单 ${query}，请先查询后再回查`
        return
      }
      handoverView.value = await shipmentHandover(Number(shipment.id))
    } else {
      handoverView.value = await handoverDetail(query)
    }
  } catch (error) {
    handoverError.value = error instanceof Error ? error.message : '回查失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
