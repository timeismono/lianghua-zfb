// D02-B-C01-R1 frontend research-gate consumption (pure, runtime-tested).
// The server gate is authoritative: when FORMAL_RESEARCH=BLOCKED (or the
// gate is unknown/disabled) legacy jobs, evaluations, demo numbers and
// archived metrics must never render as current formal research.
export interface ResearchGate {
  gate_status?: string
  eligible?: boolean
  formal_research_eligible?: boolean
  reason_codes?: string[]
}

export function isFormalBlocked(gate: ResearchGate | null | undefined,
                                quantEnabled: boolean | null): boolean {
  if (quantEnabled !== true) return true
  if (!gate) return true // unknown gate: fail closed
  return gate.gate_status === 'BLOCKED' || gate.formal_research_eligible !== true
}

/** Forecast rows/curves are formal output: empty while blocked. */
export function gatedForecastRows<T>(blocked: boolean, rows: T[]): T[] {
  return blocked ? [] : rows
}

/** Formal metrics (trend/drawdown/MAE/width) are null while blocked. */
export function gatedMetric<T>(blocked: boolean, value: T | null | undefined): T | null {
  return blocked ? null : (value ?? null)
}

/** A legacy succeeded job is an archive record, never current availability. */
export function archiveRunState(status: string): [string, string] {
  if (status === 'succeeded') return ['归档 · LEGACY_UNVERIFIED', 'tag-warn']
  if (status === 'failed') return ['归档 · 失败', 'tag-danger']
  return ['归档 · LEGACY_UNVERIFIED', 'tag-warn']
}

export const BLOCKED_LABEL = 'FORMAL_RESEARCH BLOCKED'
export const BLOCKED_EMPTY = '正式研究已阻断 · 无正式预测（LEGACY_UNVERIFIED 归档不作当前评价）'
