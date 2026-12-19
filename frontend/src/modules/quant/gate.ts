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
  if (!gate || typeof gate !== 'object') return true // unknown: fail closed
  // R1-P2: formal research is allowed ONLY by the exact pair
  // gate_status=ALLOWED AND formal_research_eligible=true in the
  // current response. UNKNOWN / PENDING / ALLOWED_NON_FORMAL /
  // missing status, and every contradictory pair (BLOCKED+true,
  // ALLOWED+false/missing) are BLOCKED.
  return !(gate.gate_status === 'ALLOWED'
    && gate.formal_research_eligible === true)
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

/**
 * Capture the gate from the CURRENT response only (R1-P1 P0-03).
 * A missing gate in a fresh response means unknown -> fail closed;
 * a previous ALLOWED must never be retained across responses,
 * fund/model switches, or request errors (callers assign null then).
 */
export function captureGate(incoming: ResearchGate | null | undefined): ResearchGate | null {
  return incoming ?? null
}

export interface ForecastRequestToken {
  seq: number
  fundId: string | null
  modelKey: string | null
  signal: AbortSignal
}

export interface ForecastGateState {
  gate: ResearchGate | null
  forecasts: any[]
  job: any
  pending: boolean
  fundId: string | null
  modelKey: string | null
}

/**
 * R1-P2 async gate session: the single owner of the formal gate +
 * forecast payload for the currently selected fund/model.
 *
 * - begin() (request start, fund switch, model switch, refresh)
 *   synchronously resets the gate to unknown (BLOCKED) and clears
 *   every held forecast/job, and aborts the previous request.
 * - Each request carries a monotonically increasing version token
 *   bound to fund+model; a stale response/error (older version,
 *   different fund/model, or aborted) can never overwrite the
 *   current gate, forecasts or job.
 * - applyResponse() consumes forecast data only when the CURRENT
 *   response explicitly allows formal research; a blocked /
 *   unknown / contradictory gate discards any forecast payload in
 *   that same response. Historical NAV lives outside this session
 *   and is never cleared by gate transitions.
 */
export class ForecastGateSession {
  state: ForecastGateState = {
    gate: null, forecasts: [], job: null, pending: false,
    fundId: null, modelKey: null,
  }
  private seq = 0
  private controller: AbortController | null = null

  begin(fundId: string | null, modelKey: string | null): ForecastRequestToken {
    this.controller?.abort()
    this.controller = new AbortController()
    this.seq += 1
    this.state = {
      gate: null, forecasts: [], job: null, pending: true,
      fundId, modelKey,
    }
    return { seq: this.seq, fundId, modelKey,
             signal: this.controller.signal }
  }

  /** Invalidate any in-flight request; gate unknown/BLOCKED, empty. */
  invalidate(): void {
    const token = this.begin(null, null)
    this.settle(token)
  }

  settle(token: ForecastRequestToken): boolean {
    if (!this.isCurrent(token)) return false
    this.state.pending = false
    return true
  }

  isCurrent(token: ForecastRequestToken): boolean {
    return token.seq === this.seq
      && token.fundId === this.state.fundId
      && token.modelKey === this.state.modelKey
      && !token.signal.aborted
  }

  blocked(quantEnabled: boolean | null): boolean {
    return isFormalBlocked(this.state.gate, quantEnabled)
  }

  applyResponse(token: ForecastRequestToken, response: any,
                quantEnabled: boolean | null,
                opts?: { acceptForecasts?: boolean }): boolean {
    if (!this.isCurrent(token)) return false // stale: never overwrite
    const gate = captureGate(response?.gate)
    this.state.gate = gate
    this.state.pending = false
    if (isFormalBlocked(gate, quantEnabled)
        || opts?.acceptForecasts === false) {
      this.state.forecasts = []
      this.state.job = null
    } else {
      this.state.forecasts = Array.isArray(response?.forecasts)
        ? response.forecasts : []
      this.state.job = response?.job ?? null
    }
    return true
  }

  applyError(token: ForecastRequestToken): boolean {
    if (!this.isCurrent(token)) return false // stale error: ignore
    this.state.gate = null
    this.state.forecasts = []
    this.state.job = null
    this.state.pending = false
    return true
  }
}

export interface ForecastNum { q10: number | null; q50: number; q90: number | null }

/**
 * Numeric forecast series for charting (R1-P1 P0-03). Unless formal
 * research is explicitly allowed the series is EMPTY, even when the
 * client still holds a non-empty historical forecast response: no
 * median/low/high line, no confidence band, and no forecast value
 * may enter the chart coordinate range while blocked.
 */
export function gatedForecastNums(blocked: boolean, rows: any[],
                                  horizon: number): ForecastNum[] {
  if (blocked) return []
  return rows.slice(0, horizon).map((r: any) => ({
    q10: r.q10 != null ? Number(r.q10) : null,
    q50: Number(r.q50 ?? r.point_value),
    q90: r.q90 != null ? Number(r.q90) : null,
  })).filter(r => Number.isFinite(r.q50))
}

/** Chart scale inputs: history always; forecast only via gated nums. */
export function chartScaleValues(historyValues: number[],
                                 nums: ForecastNum[]): number[] {
  return [...historyValues,
    ...nums.flatMap(r => [r.q10, r.q50, r.q90]
      .filter((v): v is number => v != null))]
}

export interface ForecastChartSeries {
  median: (number | null)[]; low: (number | null)[]
  high: (number | null)[]; bandUp: (number | null)[]
  bandDown: (number | null)[]
}

/** Every forecast chart path input; all empty while blocked. */
export function forecastChartSeries(blocked: boolean,
                                    lastActual: number | null,
                                    nums: ForecastNum[]): ForecastChartSeries {
  if (blocked || !nums.length) {
    return { median: [], low: [], high: [], bandUp: [], bandDown: [] }
  }
  return {
    median: [lastActual, ...nums.map(r => r.q50)],
    low: [lastActual, ...nums.map(r => r.q10)],
    high: [lastActual, ...nums.map(r => r.q90)],
    bandUp: [lastActual, ...nums.map(r => r.q90 ?? r.q50)],
    bandDown: [lastActual, ...nums.map(r => r.q10 ?? r.q50)],
  }
}

export const BLOCKED_LABEL = 'FORMAL_RESEARCH BLOCKED'
export const BLOCKED_EMPTY = '正式研究已阻断 · 无正式预测（LEGACY_UNVERIFIED 归档不作当前评价）'
