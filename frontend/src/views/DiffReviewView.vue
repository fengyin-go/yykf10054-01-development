<template>
  <section class="page diff-page" data-testid="diff-review-page">
    <header class="page-head">
      <div>
        <h2>差异复核单</h2>
        <p class="page-desc">
          运维员把同一台设备两笔预测的对照差异送成人工可接办的复核单；工程师从人工研判领取、
          核查原送审号并签字，结论只能引用运维员核对过的那一对分类依据。
        </p>
      </div>
      <div class="page-actions gateway-bar">
        <span class="gateway-status" :class="gateway?.connected ? 'on' : 'off'" data-testid="gateway-status">
          送审答复通道：{{ gateway ? (gateway.connected ? '已连通' : '已断开') : '读取中…' }}
        </span>
        <button class="btn" data-testid="gateway-disconnect" type="button" @click="toggleGateway(false)">
          断开送审答复
        </button>
        <button class="btn" data-testid="gateway-connect" type="button" @click="toggleGateway(true)">
          恢复送审答复
        </button>
        <RouterLink class="btn primary" to="/prediction/compare">新增两笔对照</RouterLink>
      </div>
    </header>

    <p
      v-if="message"
      class="flow-message"
      :class="messageOk ? 'ok' : 'error-text'"
      role="alert"
      data-testid="diff-message"
    >
      {{ message }}
    </p>

    <div class="diff-layout">
      <aside class="panel list-panel">
        <div class="panel-title-row">
          <h3>复核单队列</h3>
          <button class="link" type="button" data-testid="refresh-list" @click="loadList">刷新</button>
        </div>
        <ul class="ticket-list" data-testid="ticket-list">
          <li v-for="item in tickets" :key="String(item.id)">
            <button
              type="button"
              class="ticket-item"
              :class="{ active: item.id === selectedId }"
              :data-testid="`open-ticket-${item.id}`"
              @click="openTicket(item.id)"
            >
              <span class="ticket-code">{{ item.差异复核单号 }}</span>
              <span class="ticket-device">{{ item.设备编号 }}</span>
              <span class="ticket-pair">{{ item.预测A编号 }} + {{ item.预测B编号 }}</span>
              <span class="status-badge" :data-status="item.status">{{ item.status }}</span>
              <span v-if="item.active_submission_no" class="ticket-sno">{{ item.active_submission_no }}</span>
            </button>
          </li>
          <li v-if="!tickets.length" class="empty-tip">
            暂无差异复核单。<RouterLink to="/prediction/compare">去诊断预测页对照两笔预测 →</RouterLink>
          </li>
        </ul>
      </aside>

      <section v-if="ticket" class="detail-column" data-testid="ticket-detail">
        <div class="panel detail-head-panel">
          <div class="detail-head">
            <div>
              <h3>{{ ticket.差异复核单号 }}
                <span class="status-badge big" :data-status="ticket.status" data-testid="ticket-status">{{ ticket.status }}</span>
              </h3>
              <p class="muted">
                设备 <strong>{{ ticket.设备编号 }}</strong>｜关联预测
                <strong data-testid="ticket-pair-codes">{{ ticket.预测A编号 }} + {{ ticket.预测B编号 }}</strong>
                ｜负责人 {{ ticket.负责人 }}
                <template v-if="ticket.claim">｜领取人 {{ ticket.claim.engineer }}（{{ ticket.claim.claimed_at }}）</template>
              </p>
            </div>
            <button class="btn" type="button" data-testid="refresh-detail" @click="loadDetail()">刷新单据</button>
          </div>
        </div>

        <!-- 两笔材料：核对快照 vs 当前依据 -->
        <div class="panel">
          <h3>两笔预测材料</h3>
          <div class="material-grid">
            <article
              v-for="side in liveSides"
              :key="side.side"
              class="material-card"
              :class="{ drifted: side.stale }"
              :data-testid="`material-${side.side}`"
            >
              <header>
                <span class="side-tag" :class="`side-${side.side}`">{{ side.side === 'a' ? '预测 A' : '预测 B' }}</span>
                <strong data-testid="material-code">{{ side.code }}</strong>
                <span class="confidence">置信度 {{ formatConfidence(ticket.pair[side.side].confidence) }}</span>
              </header>
              <p class="muted fault-line">预测故障：{{ ticket.pair[side.side].预测故障 || '—' }}</p>
              <div class="material-row">
                <span class="row-label">核对时冻结依据：</span>
                <span
                  v-for="basis in ticket.materials[side.side].分类依据"
                  :key="`frozen-${basis}`"
                  class="basis-tag"
                  :class="basis === '绝缘' ? 'only-b' : 'common'"
                >{{ basis }}</span>
                <span v-if="!ticket.materials[side.side].分类依据.length" class="muted">—</span>
              </div>
              <div class="material-row">
                <span class="row-label">当前模型依据：</span>
                <span
                  v-for="(basis, basisIndex) in side.live"
                  :key="`live-${basis}`"
                  class="basis-tag"
                  :class="liveBasisClass(side, basis)"
                  :data-testid="`live-basis-${side.code}-${basisIndex}`"
                  :data-basis="basis"
                >{{ basis }}</span>
                <span v-if="!side.live.length" class="muted">—</span>
                <span v-if="side.stale" class="drift-flag" data-testid="drift-flag">依据已重新推断更新</span>
              </div>
              <div class="material-row reinfer-row">
                <button
                  class="btn small"
                  type="button"
                  :data-testid="`reinfer-${side.code}`"
                  :disabled="busy"
                  @click="reinferSide(side.code)"
                >
                  触发该笔重新推断（更正依据）
                </button>
                <span class="muted">模拟模型在新证据到达后重推，如 P18 更正为「润滑不良」</span>
              </div>
            </article>
          </div>
        </div>

        <!-- 原送审号办理核查 -->
        <div class="panel hand-panel" :class="{ stale: hand && !hand.processable_now }">
          <div class="panel-title-row">
            <h3>原送审号办理核查</h3>
            <button class="link" type="button" data-testid="handlability-check" @click="loadDetail()">
              核查原送审号现在能否办理
            </button>
          </div>
          <p class="verdict" data-testid="handlability-result">{{ hand?.verdict || '正在核查…' }}</p>
          <div v-if="hand" class="hand-facts">
            <span>原送审号：<strong data-testid="hand-submission-no">{{ hand.original_submission_no || '（尚未送审）' }}</strong></span>
            <span>送审状态：{{ hand.submission_status || '—' }}</span>
            <span>
              能否继续办理：
              <strong :class="hand.processable_now ? 'ok-text' : 'error-text'" data-testid="processable-flag">
                {{ hand.processable_now ? '可以办理' : '不能按当前材料办理' }}
              </strong>
            </span>
            <span v-if="hand.recheck_from.length" data-testid="recheck-from">
              运维员应从 <strong class="error-text">{{ hand.recheck_from.join('、') }}</strong> 重新核对
            </span>
          </div>
        </div>

        <!-- 运维员核对 -->
        <div class="panel">
          <h3>运维员核对分类依据</h3>
          <p class="hint">
            勾选两笔预测当前的分类依据后保存核对。送审包与工程师签字绑定的是送审时的核对快照；
            核对之后模型新推断出的依据（如「润滑不良」）不会自动进入签字。
          </p>
          <div class="recheck-grid">
            <div v-for="side in liveSides" :key="`rc-${side.side}`" class="recheck-col">
              <div class="recheck-code">{{ side.code }}（{{ side.side === 'a' ? 'A' : 'B' }}）</div>
              <label
                v-for="(basis, index) in side.live"
                :key="`rc-item-${basis}`"
                class="basis-check"
                :data-testid="`recheck-row-${side.side}-${index}`"
              >
                <input
                  type="checkbox"
                  :data-testid="`recheck-check-${side.side}-${index}`"
                  :checked="Boolean(recheckSel[citeKey(side.code, basis)])"
                  @change="recheckSel[citeKey(side.code, basis)] = ($event.target as HTMLInputElement).checked"
                />
                <span class="basis-tag" :class="liveBasisClass(side, basis)">{{ basis }}</span>
              </label>
              <p v-if="!side.live.length" class="muted">当前无依据标签</p>
            </div>
          </div>
          <div class="checked-pair" data-testid="checked-pair">
            <span class="row-label">已核对并冻结的那一对：</span>
            <span v-for="item in ticket.checked_basis" :key="`cp-${item.预测编号}-${item.basis}`"
                  class="basis-tag locked" :data-testid="`checked-pair-item-${item.预测编号}-${item.basis}`">
              {{ item.预测编号 }} · {{ item.basis }}
            </span>
            <span v-if="!ticket.checked_basis.length" class="muted">尚未核对</span>
          </div>
          <button class="btn" type="button" data-testid="recheck-submit" :disabled="busy" @click="saveRecheck">
            保存核对（或重新核对）
          </button>
        </div>

        <!-- 送审与答复 -->
        <div class="panel">
          <h3>送审与送审受理答复</h3>
          <div v-if="!ticket.submissions.length">
            <p class="hint">核对完成后发起送审，系统生成送审号；答复通道连通时立即收到受理答复。</p>
            <button class="btn primary" type="button" data-testid="submit-ticket" :disabled="busy" @click="doSubmit">
              发起送审
            </button>
          </div>
          <div v-else>
            <div
              v-for="sub in ticket.submissions"
              :key="sub.送审号"
              class="submission-block"
              data-testid="submission-block"
            >
              <div class="sub-head">
                送审号 <strong class="sno" data-testid="submission-no">{{ sub.送审号 }}</strong>
                <span class="status-badge" :data-status="sub.status">{{ sub.status }}</span>
                <span class="muted">{{ sub.created_at }}｜{{ sub.by }}</span>
              </div>
              <div class="sub-pair">送审核对对：{{ sub.package.pair_text }}</div>
              <div v-if="sub.reply" class="reply-box" data-testid="acceptance-reply">
                <strong>{{ sub.reply.type }}（{{ sub.reply.reply_no }}）</strong>
                <p>{{ sub.reply.message }}</p>
              </div>
              <div v-else class="reply-box pending">尚未收到受理答复（通道可能断开）</div>
              <ul class="attempt-list" data-testid="attempt-list">
                <li v-for="(attempt, idx) in sub.attempts" :key="idx">
                  <span class="muted">{{ attempt.at }}</span>
                  {{ attempt.kind === 'submit' ? '首次提交' : '按原提交重试' }}
                  ｜答复通道{{ attempt.channel_connected ? '连通' : '断开' }}
                  ｜<span :class="attempt.ok ? 'ok-text' : 'error-text'">{{ attempt.result }}</span>
                </li>
              </ul>
            </div>
            <button class="btn" type="button" data-testid="retry-submit" :disabled="busy" @click="doRetry">
              按原送审号重试
            </button>
          </div>
        </div>

        <!-- 人工研判签字 -->
        <div class="panel review-panel">
          <h3>人工研判 · 领取与签出故障结论</h3>
          <div class="claim-row">
            <label class="engineer-field">
              签字工程师
              <input v-model="engineerName" data-testid="engineer-name" placeholder="工程师姓名" />
            </label>
            <button class="btn primary" type="button" data-testid="claim-ticket" :disabled="busy" @click="doClaim">
              {{ ticket.claim ? `已领取（${ticket.claim.engineer}）` : '领取差异复核单' }}
            </button>
          </div>

          <div v-if="ticket.sign" class="signed-card" data-testid="signed-conclusion">
            <h4>✅ 已签出的故障结论</h4>
            <p class="conclusion-text" data-testid="signed-conclusion-text">{{ ticket.sign.conclusion }}</p>
            <div class="cite-line">
              结论引用的核对依据：
              <span
                v-for="cite in ticket.sign.citations"
                :key="`sc-${cite.预测编号}-${cite.basis}`"
                class="basis-tag locked"
                data-testid="signed-citation"
              >{{ cite.预测编号 }} · {{ cite.basis }}</span>
            </div>
            <p class="muted">
              签字人 {{ ticket.sign.engineer }}｜{{ ticket.sign.signed_at }}｜关联送审号 {{ ticket.sign.submission_no }}
            </p>
            <h4>按当时的两笔材料回查</h4>
            <div class="archive-grid" data-testid="archive-materials">
              <div v-for="side in ['a', 'b'] as const" :key="`arch-${side}`" class="archive-col">
                <div><strong>{{ ticket.sign.materials_at_sign[side].预测编号 }}</strong>
                  ｜置信度 {{ formatConfidence(ticket.sign.materials_at_sign[side].confidence) }}</div>
                <div class="archive-bases">
                  <span
                    v-for="basis in ticket.sign.materials_at_sign[side].分类依据"
                    :key="`arch-b-${basis}`"
                    class="basis-tag common"
                  >{{ basis }}</span>
                </div>
                <div class="muted">证据版本 v{{ ticket.sign.materials_at_sign[side].evidence_version }}</div>
              </div>
            </div>
            <p v-if="ticket.sign.freshness.stale_codes.length" class="hint">
              签字时已记录：签字后模型对 {{ ticket.sign.freshness.stale_codes.join('、') }} 有过重新推断；
              本结论仍按签字当时冻结的两笔材料归档。
            </p>
          </div>

          <div v-else class="sign-form">
            <p class="hint">
              签字引用只能勾选运维员核对过的那一对依据（来自送审快照，共
              {{ hand?.signable_evidence.length ?? 0 }} 项）；未被核对的新依据不会出现在这里，
              刷新或重投也无法带入。
            </p>
            <div class="citation-checks" data-testid="sign-citation-list">
              <label
                v-for="(cite, index) in hand?.signable_evidence ?? []"
                :key="`cite-${index}`"
                class="basis-check citation"
              >
                <input
                  type="checkbox"
                  :data-testid="`sign-citation-${index}`"
                  :data-code="cite.预测编号"
                  :data-basis="cite.basis"
                  :checked="Boolean(signCite[citeKey(cite.预测编号, cite.basis)])"
                  @change="signCite[citeKey(cite.预测编号, cite.basis)] = ($event.target as HTMLInputElement).checked"
                />
                <span class="basis-tag" :class="cite.basis === '绝缘' ? 'only-b' : 'common'">
                  {{ cite.预测编号 }} · {{ cite.basis }}
                </span>
              </label>
              <p v-if="!hand?.signable_evidence?.length" class="muted">
                暂无可签字的核对依据：请先完成核对与送审受理。
              </p>
            </div>
            <label class="conclusion-field">
              故障结论（必须关联两笔预测并引用上述核对依据）
              <textarea
                v-model="conclusion"
                rows="4"
                data-testid="sign-conclusion"
                placeholder="例如：P17 振动异常（置信度 1）与 P18 独有绝缘线索（置信度 0.5）对照后，判定泵体振动伴随绝缘劣化……"
              ></textarea>
            </label>
            <button class="btn primary big" type="button" data-testid="sign-ticket" :disabled="signing || busy" @click="doSign">
              {{ signing ? '签字中…' : '领取并签字出具故障结论' }}
            </button>
            <p class="muted">若尚未领取，签字会自动以填写的工程师姓名领取。</p>
          </div>
        </div>

        <!-- 轨迹 -->
        <div class="panel">
          <h3>办理轨迹</h3>
          <ul class="event-list" data-testid="ticket-events">
            <li v-for="(event, index) in ticket.events" :key="`ev-${index}`">
              <span class="event-at">{{ event.at }}</span>
              <span class="event-type">{{ event.type }}</span>
              <span class="event-msg">{{ event.message }}</span>
            </li>
          </ul>
        </div>
      </section>

      <section v-else class="panel placeholder-panel">
        <p>从左侧选择一张差异复核单查看办理，或先到诊断预测页把同一台设备的两笔预测放在一起对照。</p>
        <RouterLink class="btn primary" to="/prediction/compare" data-testid="placeholder-compare">
          去两笔预测对照
        </RouterLink>
      </section>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { listEntries } from '@/api/backend-service'
import {
  diffApi,
  type DiffTicket,
  type FlowResult,
  type GatewayStatus,
  type Handlability,
  type OptionsResponse,
  type PredictionBrief,
} from '@/api/diff'

const route = useRoute()
const router = useRouter()

const tickets = ref<DiffTicket[]>([])
const selectedId = ref<number | null>(null)
const ticket = ref<DiffTicket | null>(null)
const hand = ref<Handlability | null>(null)
const options = ref<OptionsResponse | null>(null)
const gateway = ref<GatewayStatus | null>(null)
const message = ref('')
const messageOk = ref(true)
const busy = ref(false)
const signing = ref(false)
const engineerName = ref('工程师-周工')
const conclusion = ref('')
const signCite = ref<Record<string, boolean>>({})
const recheckSel = ref<Record<string, boolean>>({})

function citeKey(code: string, basis: string): string {
  return `${code}|${basis}`
}

function formatConfidence(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return String(value)
}

function liveBrief(code: string): PredictionBrief | undefined {
  return options.value?.predictions.find((item) => item.预测编号 === code)
}

const liveSides = computed(() => {
  const current = ticket.value
  if (!current) return []
  const build = (side: 'a' | 'b', code: string, frozen: string[]) => {
    const live = liveBrief(code)?.分类依据 ?? frozen
    return {
      side,
      code,
      frozen,
      live,
      stale: Boolean(hand.value?.stale.some((item) => item.预测编号 === code)),
    }
  }
  return [
    build('a', current.预测A编号, current.materials.a.分类依据),
    build('b', current.预测B编号, current.materials.b.分类依据),
  ]
})

function liveBasisClass(side: { side: 'a' | 'b'; stale: boolean }, basis: string): string {
  if (basis === '润滑不良') return 'only-b'
  const frozen = ticket.value?.materials[side.side].分类依据 ?? []
  if (frozen.includes(basis)) return 'common'
  return 'plain'
}

function flash(text: string, ok: boolean) {
  message.value = text
  messageOk.value = ok
}

async function loadList() {
  try {
    const page = await listEntries('diff_review')
    tickets.value = (page.items as unknown as DiffTicket[])
  } catch (error) {
    flash(error instanceof Error ? error.message : '差异复核单列表读取失败', false)
  }
}

async function loadOptions() {
  try {
    options.value = await diffApi.options()
  } catch {
    options.value = null
  }
}

async function loadGateway() {
  try {
    gateway.value = await diffApi.gatewayStatus()
  } catch {
    gateway.value = null
  }
}

function initSelections(current: DiffTicket, handle: Handlability) {
  const cites: Record<string, boolean> = {}
  for (const cite of handle.signable_evidence) {
    cites[citeKey(cite.预测编号, cite.basis)] = true
  }
  signCite.value = cites
  const recheck: Record<string, boolean> = {}
  for (const item of current.checked_basis) {
    recheck[citeKey(item.预测编号, item.basis)] = true
  }
  recheckSel.value = recheck
}

async function loadDetail(id?: number) {
  const tid = id ?? selectedId.value
  if (!tid) return
  selectedId.value = tid
  try {
    const detail = await diffApi.ticket(tid)
    ticket.value = detail.ticket
    hand.value = detail.handlability
    initSelections(detail.ticket, detail.handlability)
  } catch (error) {
    flash(error instanceof Error ? error.message : '差异复核单详情读取失败', false)
  }
}

async function openTicket(id: number) {
  await router.replace({ query: { id: String(id) } })
  await loadDetail(id)
}

async function runFlow(action: () => Promise<FlowResult>) {
  busy.value = true
  try {
    const result = await action()
    flash(result.message, result.ok)
    await Promise.all([loadList(), loadDetail()])
    return result
  } catch (error) {
    flash(error instanceof Error ? error.message : '操作失败', false)
    await loadList()
    return null
  } finally {
    busy.value = false
  }
}

async function toggleGateway(connect: boolean) {
  try {
    gateway.value = connect ? await diffApi.connectGateway() : await diffApi.disconnectGateway()
    flash(gateway.value.message, true)
  } catch (error) {
    flash(error instanceof Error ? error.message : '通道控制失败', false)
  }
}

async function reinferSide(code: string) {
  await runFlow(() =>
    diffApi.reinferCode(code, {
      分类依据: ['振动异常', '润滑不良'],
      note: '验收场景：P18 重新推断完成并更正故障依据，新证据为润滑不良',
    }),
  )
  await loadOptions()
}

async function doSubmit() {
  if (!ticket.value) return
  await runFlow(() => diffApi.submit(ticket.value!.id, { by: '运维员' }))
}

async function doRetry() {
  if (!ticket.value) return
  await runFlow(() => diffApi.retry(ticket.value!.id, ticket.value!.active_submission_no || undefined))
}

async function doClaim() {
  if (!ticket.value) return
  await runFlow(() => diffApi.claim(ticket.value!.id, engineerName.value.trim() || '工程师'))
}

async function saveRecheck() {
  if (!ticket.value) return
  const items: { 预测编号: string; basis: string }[] = []
  for (const side of liveSides.value) {
    for (const basis of side.live) {
      if (recheckSel.value[citeKey(side.code, basis)]) {
        items.push({ 预测编号: side.code, basis })
      }
    }
  }
  if (!items.length) {
    flash('请至少勾选一项分类依据再保存核对', false)
    return
  }
  await runFlow(() => diffApi.check(ticket.value!.id, items, '运维员'))
}

async function doSign() {
  if (!ticket.value) return
  if (!conclusion.value.trim()) {
    flash('请填写故障结论', false)
    return
  }
  const citations = (hand.value?.signable_evidence ?? [])
    .filter((cite) => signCite.value[citeKey(cite.预测编号, cite.basis)])
    .map((cite) => ({ 预测编号: cite.预测编号, basis: cite.basis }))
  if (!citations.length) {
    flash('请勾选结论要引用的核对依据（那一对）', false)
    return
  }
  signing.value = true
  try {
    const result = await runFlow(() =>
      diffApi.sign(ticket.value!.id, {
        conclusion: conclusion.value.trim(),
        citations,
        engineer: engineerName.value.trim() || '工程师',
      }),
    )
    if (result?.ok) conclusion.value = ''
  } finally {
    signing.value = false
  }
}

onMounted(async () => {
  await Promise.all([loadOptions(), loadGateway(), loadList()])
  const queryId = typeof route.query.id === 'string' ? Number(route.query.id) : NaN
  if (Number.isFinite(queryId) && queryId > 0) {
    await loadDetail(queryId)
  }
})
</script>

<style scoped>
.diff-layout {
  display: grid;
  grid-template-columns: 330px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}
.panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
  margin-bottom: 14px;
}
.panel h3 { margin: 0 0 10px; font-size: 16px; }
.panel-title-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.gateway-bar { flex-wrap: wrap; }
.gateway-status {
  font-size: 12px;
  padding: 6px 10px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: #fff;
}
.gateway-status.on { color: #163e32; background: #e6ede7; border-color: #b9cdc0; }
.gateway-status.off { color: #9b1c1c; background: #fdecec; border-color: #f0b8b8; font-weight: 700; }
.flow-message { padding: 10px 14px; border-radius: 8px; font-size: 13px; margin: 0 0 12px; background: #e6ede7; color: #163e32; border: 1px solid #b9cdc0; }
.flow-message.error-text { background: #fdecec; color: #b42318; border-color: #f0b8b8; }
.list-panel { position: sticky; top: 12px; max-height: calc(100vh - 40px); overflow: auto; }
.ticket-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.ticket-item {
  width: 100%;
  text-align: left;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fafbfc;
  padding: 10px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font: inherit;
}
.ticket-item.active { border-color: var(--brand); box-shadow: 0 0 0 2px rgb(31 111 235 / 12%); background: #f4f8ff; }
.ticket-code { font-weight: 700; font-size: 14px; }
.ticket-device, .ticket-pair, .ticket-sno { font-size: 12px; color: var(--muted); }
.ticket-sno { font-family: monospace; }
.empty-tip { font-size: 13px; color: var(--muted); line-height: 1.7; }
.detail-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.detail-head h3 { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.status-badge {
  display: inline-block;
  font-size: 12px;
  padding: 2px 10px;
  border-radius: 999px;
  background: #eef2f0;
  color: #344e40;
  border: 1px solid var(--border);
  white-space: nowrap;
}
.status-badge.big { font-size: 13px; padding: 3px 12px; }
.status-badge[data-status='已受理'] { background: #e8eefc; color: #1f4bb8; border-color: #c3d2f5; }
.status-badge[data-status='已领取'] { background: #fdf1e3; color: #8a4b12; border-color: #ecc9a3; }
.status-badge[data-status='已签字'] { background: #e6ede7; color: #163e32; border-color: #9fc3ad; font-weight: 700; }
.status-badge[data-status='已送审'] { background: #f3eefe; color: #5b21b6; border-color: #d9cdf7; }
.muted { color: var(--muted); font-size: 12px; }
.hint { font-size: 12.5px; color: var(--muted); line-height: 1.7; margin: 6px 0 10px; }
.material-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.material-card { border: 1px solid var(--border); border-radius: 8px; padding: 12px; background: #fafbfc; }
.material-card.drifted { border-color: #e0a4a4; background: #fff8f8; }
.material-card header { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; flex-wrap: wrap; }
.side-tag { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: #e6ede7; color: #344e40; }
.side-tag.side-b { background: #e8eefc; color: #1f4bb8; }
.confidence { margin-left: auto; font-family: 'IBM Plex Mono', monospace; font-weight: 700; }
.fault-line { margin: 0 0 8px; }
.material-row { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.row-label { font-size: 12px; color: var(--muted); }
.basis-tag { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 12px; border: 1px solid var(--border); background: #f6f8fb; }
.basis-tag.common { background: #e6ede7; border-color: #b9cdc0; color: #163e32; }
.basis-tag.only-b { background: #fdecec; border-color: #f0b8b8; color: #9b1c1c; font-weight: 700; }
.basis-tag.locked { background: #e8eefc; border-color: #c3d2f5; color: #1f4bb8; font-weight: 700; }
.drift-flag { font-size: 11px; color: #9b1c1c; font-weight: 700; }
.reinfer-row { margin-top: 10px; align-items: center; }
.btn.small { min-height: 32px; padding: 4px 10px; font-size: 12px; }
.hand-panel.stale { border-color: #e0a4a4; }
.verdict { font-size: 13.5px; line-height: 1.8; margin: 8px 0; }
.hand-facts { display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 13px; }
.ok-text { color: #16794c; font-weight: 700; }
.error-text { color: #b42318; }
.recheck-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 10px; }
.recheck-col { border: 1px dashed var(--border); border-radius: 8px; padding: 10px; display: flex; flex-direction: column; gap: 8px; }
.recheck-code { font-weight: 700; font-size: 13px; }
.basis-check { display: flex; align-items: center; gap: 8px; font-size: 13px; cursor: pointer; }
.basis-check input { width: 16px; height: 16px; }
.checked-pair { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin: 10px 0; }
.submission-block { border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-bottom: 10px; background: #fafbfc; }
.sub-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.sno { font-family: 'IBM Plex Mono', monospace; font-size: 14px; color: #1f4bb8; }
.sub-pair { font-size: 13px; margin: 6px 0; }
.reply-box { margin-top: 8px; padding: 10px 12px; border-radius: 8px; background: #e6ede7; border: 1px solid #b9cdc0; font-size: 13px; line-height: 1.7; }
.reply-box.pending { background: #f3f4f6; border-color: var(--border); color: var(--muted); }
.reply-box p { margin: 4px 0 0; }
.attempt-list { list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 4px; font-size: 12px; }
.claim-row { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; margin-bottom: 12px; }
.engineer-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.engineer-field input { min-height: 40px; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; min-width: 200px; }
.citation-checks { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
.basis-check.citation { border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; background: #fafbfc; }
.conclusion-field { display: flex; flex-direction: column; gap: 6px; font-size: 13px; margin-bottom: 12px; }
.conclusion-field textarea { border: 1px solid #9eafa4; border-radius: 6px; padding: 10px; font: inherit; line-height: 1.7; resize: vertical; }
.btn.big { min-height: 44px; padding: 10px 18px; }
.signed-card { border: 1px solid #9fc3ad; background: #f3f8f5; border-radius: 10px; padding: 14px; }
.signed-card h4 { margin: 0 0 8px; color: #163e32; }
.conclusion-text { font-size: 14px; line-height: 1.9; margin: 0 0 10px; }
.cite-line { font-size: 13px; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 8px; }
.archive-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin: 8px 0; }
.archive-col { border: 1px solid var(--border); border-radius: 8px; background: #fff; padding: 10px; font-size: 13px; display: flex; flex-direction: column; gap: 6px; }
.archive-bases { display: flex; flex-wrap: wrap; gap: 6px; }
.event-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.event-list li { display: grid; grid-template-columns: 140px 88px 1fr; gap: 10px; font-size: 12.5px; line-height: 1.6; padding-bottom: 8px; border-bottom: 1px dashed var(--border); }
.event-at { color: var(--muted); font-family: monospace; }
.event-type { color: #1f4bb8; font-weight: 700; }
.placeholder-panel { text-align: center; padding: 48px 20px; color: var(--muted); }
@media (max-width: 1100px) {
  .diff-layout { grid-template-columns: 1fr; }
  .list-panel { position: static; max-height: none; }
  .material-grid, .recheck-grid, .archive-grid { grid-template-columns: 1fr; }
  .event-list li { grid-template-columns: 1fr; gap: 2px; }
}
</style>
