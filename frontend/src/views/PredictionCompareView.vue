<template>
  <section class="page compare-page" data-testid="prediction-compare-page">
    <header class="page-head">
      <div>
        <h2>两笔诊断预测对照 · 差异复核入口</h2>
        <p class="page-desc">
          运维员选择同一台设备的两笔诊断预测并排核对：置信度高低、分类依据的共同项与独有项。
          勾选确认的「那一对分类依据」会冻结进差异复核单，作为工程师签字的唯一引用范围。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" data-testid="goto-diff-list" to="/diff_review">
          打开差异复核单
        </RouterLink>
        <RouterLink class="btn ghost" to="/prediction">返回诊断预测列表</RouterLink>
      </div>
    </header>

    <div class="compare-form card">
      <label class="field">
        <span>设备（可选筛选）</span>
        <select v-model="deviceFilter" data-testid="compare-device">
          <option value="">全部设备</option>
          <option v-for="device in options?.devices ?? []" :key="device" :value="device">{{ device }}</option>
        </select>
      </label>
      <label class="field">
        <span>预测 A（先发生的诊断）</span>
        <select v-model="aRef" data-testid="compare-a">
          <option value="">请选择预测 A</option>
          <option v-for="item in filteredPredictions" :key="`a-${item.prediction_id}`" :value="item.预测编号">
            {{ item.预测编号 }}｜{{ item.设备编号 }}｜置信度 {{ formatConfidence(item.confidence) }}
          </option>
        </select>
      </label>
      <label class="field">
        <span>预测 B（追加依据后的第二次诊断）</span>
        <select v-model="bRef" data-testid="compare-b">
          <option value="">请选择预测 B</option>
          <option v-for="item in filteredPredictions" :key="`b-${item.prediction_id}`" :value="item.预测编号">
            {{ item.预测编号 }}｜{{ item.设备编号 }}｜置信度 {{ formatConfidence(item.confidence) }}
          </option>
        </select>
      </label>
      <button class="btn primary" data-testid="compare-run" type="button" :disabled="loading" @click="runCompare">
        {{ loading ? '对照中…' : '开始对照' }}
      </button>
    </div>

    <p v-if="errorMessage" class="error-text compare-message" role="alert" data-testid="compare-message">
      {{ errorMessage }}
    </p>

    <div v-if="comparison" class="compare-result" data-testid="compare-result">
      <div class="compare-device-line">
        同一台设备：<strong data-testid="compare-device-value">{{ comparison.device }}</strong>
        <span class="hint">差异单只能关联这台设备的两笔预测</span>
      </div>

      <div class="compare-grid">
        <article
          v-for="side in sides"
          :key="side.key"
          class="compare-card"
          :data-testid="`compare-card-${side.key}`"
        >
          <header class="compare-card-head">
            <span class="side-tag" :class="`side-${side.key}`">{{ side.label }}</span>
            <strong class="pred-code" :data-testid="`pred-code-${side.key}`">
              {{ comparison[side.key].预测编号 }}
            </strong>
          </header>
          <dl class="compare-meta">
            <dt>设备编号</dt>
            <dd>{{ comparison[side.key].设备编号 }}</dd>
            <dt>预测故障</dt>
            <dd>{{ comparison[side.key].预测故障 || '—' }}</dd>
            <dt>置信度</dt>
            <dd>
              <strong class="confidence" :data-testid="`confidence-${side.key}`">
                {{ formatConfidence(comparison[side.key].confidence) }}
              </strong>
            </dd>
          </dl>

          <div class="basis-block">
            <div class="basis-title">
              分类依据（勾选运维员核对过的依据）
              <span
                v-if="uniqueBases(side.key).length"
                class="diff-badge only-b"
                :data-testid="`basis-card-diff-${side.key}`"
              >
                本笔独有：{{ uniqueBases(side.key).join('、') }}
              </span>
              <span v-else class="diff-badge common">与另一笔共同依据为主</span>
            </div>
            <ul class="basis-list">
              <li v-for="(basis, index) in comparison[side.key].分类依据" :key="basis">
                <label class="basis-check" :data-testid="`basis-check-row-${side.key}-${index}`">
                  <input
                    type="checkbox"
                    :data-testid="`basis-check-${side.key}-${index}`"
                    :data-code="comparison[side.key].预测编号"
                    :data-basis="basis"
                    :checked="isSelected(side.key, comparison[side.key].预测编号, basis)"
                    @change="toggleBasis(side.key, comparison[side.key].预测编号, basis, ($event.target as HTMLInputElement).checked)"
                  />
                  <span class="basis-tag" :class="basisClass(side.key, basis)">{{ basis }}</span>
                  <span v-if="isOnly(side.key, basis)" class="unique-flag" :data-testid="`basis-unique-${side.key}-${index}`">
                    第二次独有
                  </span>
                </label>
              </li>
              <li v-if="!comparison[side.key].分类依据.length" class="muted">暂无结构化分类依据</li>
            </ul>
          </div>
        </article>
      </div>

      <div class="diff-summary card" data-testid="basis-diff-summary">
        <div><span class="diff-label">共同依据：</span>
          <span v-for="b in comparison.basis_diff.common" :key="`c-${b}`" class="basis-tag common">{{ b }}</span>
          <span v-if="!comparison.basis_diff.common.length" class="muted">无</span>
        </div>
        <div><span class="diff-label">仅 A（{{ comparison.a.预测编号 }}）：</span>
          <span v-for="b in comparison.basis_diff.only_a" :key="`oa-${b}`" class="basis-tag only-a">{{ b }}</span>
          <span v-if="!comparison.basis_diff.only_a.length" class="muted">无</span>
        </div>
        <div data-testid="basis-diff-only-b">
          <span class="diff-label">仅 B（{{ comparison.b.预测编号 }}）独有：</span>
          <span v-for="b in comparison.basis_diff.only_b" :key="`ob-${b}`" class="basis-tag only-b">{{ b }}</span>
          <span v-if="!comparison.basis_diff.only_b.length" class="muted">无</span>
        </div>
      </div>

      <div class="create-bar">
        <p class="create-hint" data-testid="selected-pair-preview">
          已选核对对：<strong>{{ selectedPairText || '尚未勾选' }}</strong>
        </p>
        <button
          class="btn primary big"
          data-testid="confirm-create-diff"
          type="button"
          :disabled="creating"
          @click="createTicket"
        >
          {{ creating ? '正在生成差异复核单…' : '确认核对这一对依据并生成差异复核单' }}
        </button>
      </div>
      <p v-if="createMessage" class="error-text" role="alert" data-testid="create-message">{{ createMessage }}</p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { diffApi, type CompareResponse, type OptionsResponse, type PredictionBrief } from '@/api/diff'

const route = useRoute()
const router = useRouter()

const options = ref<OptionsResponse | null>(null)
const loading = ref(false)
const creating = ref(false)
const errorMessage = ref('')
const createMessage = ref('')
const deviceFilter = ref('')
const aRef = ref('')
const bRef = ref('')
const comparison = ref<CompareResponse['comparison'] | null>(null)
const selected = ref<Record<string, boolean>>({})

const sides = [
  { key: 'a' as const, label: '预测 A' },
  { key: 'b' as const, label: '预测 B' },
]

const filteredPredictions = computed<PredictionBrief[]>(() => {
  const all = options.value?.predictions ?? []
  if (!deviceFilter.value) return all
  return all.filter((item) => item.设备编号 === deviceFilter.value)
})

function formatConfidence(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return Number.isInteger(value) ? String(value) : String(value)
}

function keyOf(side: 'a' | 'b', code: string, basis: string): string {
  return `${side}|${code}|${basis}`
}

function isSelected(side: 'a' | 'b', code: string, basis: string): boolean {
  return Boolean(selected.value[keyOf(side, code, basis)])
}

function isOnly(side: 'a' | 'b', basis: string): boolean {
  if (!comparison.value) return false
  return side === 'b'
    ? comparison.value.basis_diff.only_b.includes(basis)
    : comparison.value.basis_diff.only_a.includes(basis)
}

function uniqueBases(side: 'a' | 'b'): string[] {
  if (!comparison.value) return []
  return side === 'b' ? comparison.value.basis_diff.only_b : comparison.value.basis_diff.only_a
}

function basisClass(side: 'a' | 'b', basis: string): string {
  if (isOnly(side, basis)) return side === 'b' ? 'only-b' : 'only-a'
  if (comparison.value?.basis_diff.common.includes(basis)) return 'common'
  return 'plain'
}

function toggleBasis(side: 'a' | 'b', code: string, basis: string, checked: boolean) {
  selected.value[keyOf(side, code, basis)] = checked
}

const selectedItems = computed(() => {
  if (!comparison.value) return []
  const items: { 预测编号: string; basis: string; side: 'a' | 'b' }[] = []
  for (const side of ['a', 'b'] as const) {
    const brief = comparison.value[side]
    for (const basis of brief.分类依据) {
      if (selected.value[keyOf(side, brief.预测编号, basis)]) {
        items.push({ 预测编号: brief.预测编号, basis, side })
      }
    }
  }
  return items
})

const selectedPairText = computed(() =>
  selectedItems.value.map((item) => `${item.预测编号}·${item.basis}`).join(' + '),
)

function applyRecommendedSelection(comp: NonNullable<CompareResponse['comparison']>) {
  const next: Record<string, boolean> = {}
  const pick = (side: 'a' | 'b') => {
    const brief = comp[side]
    const unique = side === 'b' ? comp.basis_diff.only_b : comp.basis_diff.only_a
    const chosenBasis = unique[0] ?? brief.分类依据[0]
    for (const basis of brief.分类依据) {
      next[keyOf(side, brief.预测编号, basis)] = basis === chosenBasis
    }
  }
  pick('a')
  pick('b')
  selected.value = next
}

async function runCompare() {
  errorMessage.value = ''
  createMessage.value = ''
  comparison.value = null
  if (!aRef.value || !bRef.value) {
    errorMessage.value = '请先选择同一台设备的两笔预测'
    return
  }
  if (aRef.value === bRef.value) {
    errorMessage.value = '请选择两笔不同的预测'
    return
  }
  loading.value = true
  try {
    const result = await diffApi.compare(aRef.value, bRef.value)
    if (!result.ok || !result.comparison) {
      errorMessage.value = result.message || '对照失败'
      return
    }
    comparison.value = result.comparison
    deviceFilter.value = result.comparison.device
    applyRecommendedSelection(result.comparison)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '对照读取失败'
  } finally {
    loading.value = false
  }
}

async function createTicket() {
  createMessage.value = ''
  if (!comparison.value) return
  const items = selectedItems.value
  const sidesCovered = new Set(items.map((item) => item.预测编号))
  if (items.length < 2 || sidesCovered.size < 2) {
    createMessage.value = '请为两笔预测各勾选至少一项核对依据，形成运维员核对过的那一对分类依据'
    return
  }
  creating.value = true
  try {
    const result = await diffApi.createTicket({
      a: aRef.value,
      b: bRef.value,
      checked_basis: items.map((item) => ({ 预测编号: item.预测编号, basis: item.basis })),
      by: '运维员',
    })
    if (!result.ok || !result.ticket) {
      createMessage.value = result.message || '差异复核单生成失败'
      return
    }
    await router.push({ path: '/diff_review', query: { id: String(result.ticket.id) } })
  } catch (error) {
    createMessage.value = error instanceof Error ? error.message : '差异复核单生成失败'
  } finally {
    creating.value = false
  }
}

onMounted(async () => {
  try {
    options.value = await diffApi.options()
    const queryA = typeof route.query.a === 'string' ? route.query.a : ''
    const queryB = typeof route.query.b === 'string' ? route.query.b : ''
    if (queryA && queryB) {
      aRef.value = queryA
      bRef.value = queryB
      await runCompare()
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '预测选项读取失败'
  }
})
</script>

<style scoped>
.card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
}
.compare-form {
  display: grid;
  grid-template-columns: 180px 1fr 1fr auto;
  gap: 12px;
  align-items: end;
  margin: 16px 0;
}
.field { display: flex; flex-direction: column; gap: 6px; font-size: 13px; color: var(--muted); }
.field select { min-height: 40px; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; }
.compare-message { margin: 8px 0; }
.compare-device-line { font-size: 14px; margin: 14px 0 10px; }
.compare-device-line .hint { color: var(--muted); margin-left: 10px; font-size: 12px; }
.compare-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.compare-card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
}
.compare-card-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
.side-tag { font-size: 12px; padding: 2px 8px; border-radius: 999px; background: #e6ede7; color: #344e40; }
.side-tag.side-b { background: #e8eefc; color: #1f4bb8; }
.pred-code { font-size: 18px; }
.compare-meta { display: grid; grid-template-columns: 84px 1fr; gap: 6px 10px; margin: 0 0 12px; }
.compare-meta dt { color: var(--muted); font-size: 12px; }
.compare-meta dd { margin: 0; font-size: 13px; word-break: break-all; }
.confidence { font-size: 22px; font-family: 'IBM Plex Mono', monospace; color: #175849; }
.basis-block { border-top: 1px dashed var(--border); padding-top: 10px; }
.basis-title { font-size: 13px; font-weight: 600; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; }
.basis-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.basis-check { display: flex; align-items: center; gap: 8px; cursor: pointer; font-size: 13px; }
.basis-check input { width: 16px; height: 16px; }
.basis-tag {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  border: 1px solid var(--border);
  background: #f6f8fb;
}
.basis-tag.common { background: #e6ede7; border-color: #b9cdc0; color: #163e32; }
.basis-tag.only-a { background: #fdf1e3; border-color: #ecc9a3; color: #8a4b12; }
.basis-tag.only-b { background: #fdecec; border-color: #f0b8b8; color: #9b1c1c; font-weight: 700; }
.diff-badge { font-size: 11px; padding: 1px 8px; border-radius: 999px; }
.diff-badge.only-b { background: #fdecec; color: #9b1c1c; }
.diff-badge.common { background: #e6ede7; color: #163e32; }
.unique-flag { font-size: 11px; color: #9b1c1c; }
.muted { color: var(--muted); font-size: 12px; }
.diff-summary { margin-top: 14px; display: flex; flex-direction: column; gap: 8px; font-size: 13px; }
.diff-label { font-weight: 600; }
.create-bar {
  margin-top: 16px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.create-hint { margin: 0; font-size: 13px; }
.btn.big { min-height: 44px; padding: 10px 18px; font-size: 14px; }
@media (max-width: 900px) {
  .compare-form { grid-template-columns: 1fr; }
  .compare-grid { grid-template-columns: 1fr; }
}
</style>
