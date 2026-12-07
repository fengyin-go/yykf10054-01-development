/** 差异复核单流程接口封装：对照、建单、核对、送审、通道控制、领取与签字。 */
import { request } from './client'

export interface PredictionBrief {
  prediction_id: number
  预测编号: string
  设备编号: string
  预测故障: string
  置信度值: string | number
  confidence: number | null
  分类依据: string[]
  evidence_version: number
  material_hash: string
}

export interface BasisItem {
  prediction_id?: number
  预测编号: string
  side?: 'a' | 'b'
  basis: string
  basis_hash?: string
  side_material_hash?: string
}

export interface GatewayStatus {
  ok: boolean
  channel: string
  connected: boolean
  message: string
}

export interface StalePrediction {
  side: 'a' | 'b'
  prediction_id: number
  预测编号: string
  设备编号: string
  frozen_bases: string[]
  current_bases: string[]
  added_bases: string[]
  removed_bases: string[]
  evidence_version: number
}

export interface Handlability {
  ok: boolean
  original_submission_no: string
  submission_status: string
  processable_now: boolean
  can_process_now: boolean
  stale: StalePrediction[]
  stale_predictions: StalePrediction[]
  recheck_from: string[]
  verdict: string
  signable_evidence: { 预测编号: string; basis: string; side?: string }[]
  signable_pair_text: string
}

export interface ReplyInfo {
  type: string
  accepted: boolean
  reply_no: string
  at: string
  message: string
}

export interface Attempt {
  at: string
  kind: string
  by?: string
  channel_connected: boolean
  ok: boolean
  result: string
}

export interface Submission {
  送审号: string
  seq: number
  created_at: string
  by: string
  check_no: number
  package: { items: BasisItem[]; pair_text: string }
  status: string
  reply: ReplyInfo | null
  attempts: Attempt[]
}

export interface SignRecord {
  conclusion: string
  citations: { 预测编号: string; basis: string; basis_hash: string }[]
  engineer: string
  signed_at: string
  submission_no: string
  check_no: number
  materials_at_sign: { a: PredictionBrief; b: PredictionBrief }
  freshness: { processable_now: boolean; stale_codes: string[]; stale: StalePrediction[] }
}

export interface TicketEvent {
  at: string
  type: string
  message: string
}

export interface DiffTicket {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  差异复核单号: string
  设备编号: string
  预测A编号: string
  预测B编号: string
  prediction_ids: number[]
  当前送审号: string
  单据状态: string
  负责人: string
  附注: string
  pair: { a: PredictionBrief; b: PredictionBrief }
  materials: { a: PredictionBrief; b: PredictionBrief }
  checked_basis: BasisItem[]
  check_no: number
  check_versions: {
    no: number
    at: string
    by: string
    items: BasisItem[]
    side_snapshots: { a: PredictionBrief; b: PredictionBrief }
  }[]
  submissions: Submission[]
  active_submission_no: string
  claim: { engineer: string; claimed_at: string } | null
  sign: SignRecord | null
  events: TicketEvent[]
}

export interface FlowResult {
  ok: boolean
  message: string
  code?: string
  ticket?: DiffTicket
  submission?: Submission
  handlability?: Handlability
  checked_basis?: BasisItem[]
  sign?: SignRecord
  recheck_from?: string[]
  gateway?: GatewayStatus
  idempotent?: boolean
}

export interface CompareResponse {
  ok: boolean
  message?: string
  comparison?: {
    device: string
    a: PredictionBrief
    b: PredictionBrief
    basis_diff: { common: string[]; only_a: string[]; only_b: string[] }
    confidence_compare: { a: number | null; b: number | null }
  }
}

export interface OptionsResponse {
  ok: boolean
  devices: string[]
  predictions: PredictionBrief[]
}

async function send<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const data = (await response.json().catch(() => null)) as unknown
  if (!response.ok) {
    const record = data as { detail?: unknown; message?: string } | null
    const detail = record?.detail ?? record?.message ?? `接口返回 ${response.status}`
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
  }
  return data as T
}

function post(body: Record<string, unknown>): RequestInit {
  return { method: 'POST', body: JSON.stringify(body) }
}

export const diffApi = {
  options(): Promise<OptionsResponse> {
    return send('/api/diff_review/options')
  },
  compare(a: string | number, b: string | number): Promise<CompareResponse> {
    return send(
      `/api/diff_review/compare?a=${encodeURIComponent(String(a))}&b=${encodeURIComponent(String(b))}`,
    )
  },
  createTicket(body: {
    a?: string | number
    b?: string | number
    prediction_ids?: (string | number)[]
    checked_basis: { 预测编号: string; basis: string }[]
    by?: string
  }): Promise<FlowResult> {
    return send('/api/diff_review/tickets', post(body as Record<string, unknown>))
  },
  ticket(id: number): Promise<{ ok: boolean; ticket: DiffTicket; handlability: Handlability }> {
    return send(`/api/diff_review/tickets/${id}`)
  },
  handlability(id: number): Promise<{ ok: boolean; handlability: Handlability }> {
    return send(`/api/diff_review/tickets/${id}/handlability`)
  },
  check(id: number, items: { 预测编号: string; basis: string }[], by = '运维员'): Promise<FlowResult> {
    return send(`/api/diff_review/tickets/${id}/check`, post({ items, by }))
  },
  submit(id: number, body: { submission_no?: string; by?: string } = {}): Promise<FlowResult> {
    return send(`/api/diff_review/tickets/${id}/submit`, post(body as Record<string, unknown>))
  },
  retry(id: number, submissionNo?: string): Promise<FlowResult> {
    return send(
      `/api/diff_review/tickets/${id}/retry`,
      post(submissionNo ? { submission_no: submissionNo } : {}),
    )
  },
  claim(id: number, engineer = '工程师'): Promise<FlowResult> {
    return send(`/api/diff_review/tickets/${id}/claim`, post({ engineer }))
  },
  sign(
    id: number,
    body: { conclusion: string; citations: { 预测编号: string; basis: string }[]; engineer?: string },
  ): Promise<FlowResult> {
    return send(`/api/diff_review/tickets/${id}/sign`, post(body as Record<string, unknown>))
  },
  gatewayStatus(): Promise<GatewayStatus> {
    return send('/api/diff_review/gateway')
  },
  connectGateway(): Promise<GatewayStatus> {
    return send('/api/diff_review/gateway/connect', post({}))
  },
  disconnectGateway(): Promise<GatewayStatus> {
    return send('/api/diff_review/gateway/disconnect', post({}))
  },
  reinferCode(code: string, body: Record<string, unknown>): Promise<{ ok: boolean; message: string; entry?: PredictionBrief }> {
    return send(`/api/prediction/reinfer-code/${encodeURIComponent(code)}`, post(body))
  },
}
