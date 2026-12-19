// Frontend runtime test (node, no build-only acceptance): compiles the
// pure gate module with esbuild and exercises its behaviour directly.
import assert from 'node:assert'
import { execFileSync } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const out = join(mkdtempSync(join(tmpdir(), 'quant-gate-')), 'gate.mjs')
execFileSync(join(here, '..', 'node_modules', '.bin', 'esbuild'),
  [join(here, '..', 'src', 'modules', 'quant', 'gate.ts'),
   '--bundle', '--format=esm', `--outfile=${out}`], { stdio: 'inherit' })
const gate = await import(pathToFileURL(out).href)

const blocked = { gate_status: 'BLOCKED', formal_research_eligible: false }
assert.equal(gate.isFormalBlocked(blocked, true), true)
assert.equal(gate.isFormalBlocked(null, true), true)        // unknown: fail closed
assert.equal(gate.isFormalBlocked(blocked, false), true)    // quant disabled
assert.equal(gate.isFormalBlocked({ gate_status: 'ALLOWED', formal_research_eligible: true }, true), false)
// Demo/legacy forecast rows never fill a real fund while blocked.
assert.deepEqual(gate.gatedForecastRows(true, [{ q50: 1.25 }]), [])
assert.deepEqual(gate.gatedForecastRows(false, [{ q50: 1.25 }]), [{ q50: 1.25 }])
// Old MAE/trend/drawdown never render as current evaluation while blocked.
assert.equal(gate.gatedMetric(true, -0.44), null)
assert.equal(gate.gatedMetric(true, 0.0286), null)
assert.equal(gate.gatedMetric(false, -0.44), -0.44)
// Legacy success is archive, not current availability.
assert.deepEqual(gate.archiveRunState('succeeded'),
  ['归档 · LEGACY_UNVERIFIED', 'tag-warn'])
// R1-P1 P0-03: BLOCKED while the client still holds a non-empty
// historical forecast response. Every forecast chart path must be
// blocked and forecast values must not enter the coordinate range,
// while historical NAV is retained.
const historicalForecasts = [
  { step: 1, q10: 0.50, q50: 1.04, q90: 2.50 },
  { step: 2, q10: 0.40, q50: 1.05, q90: 3.50 },
  { step: 3, q10: 0.30, q50: 1.06, q90: 4.50 },
]
const history = [1.00, 1.01, 1.02, 1.03]
const blockedNums = gate.gatedForecastNums(true, historicalForecasts, 20)
assert.deepEqual(blockedNums, [])
const blockedSeries = gate.forecastChartSeries(true, 1.03, blockedNums)
// Even if nums were somehow non-empty, blocked series stays empty.
const forcedSeries = gate.forecastChartSeries(
  true, 1.03, gate.gatedForecastNums(false, historicalForecasts, 20))
for (const s of [blockedSeries, forcedSeries]) {
  assert.deepEqual(s.median, [])    // no median line
  assert.deepEqual(s.low, [])       // no lower bound
  assert.deepEqual(s.high, [])      // no upper bound
  assert.deepEqual(s.bandUp, [])    // no confidence band
  assert.deepEqual(s.bandDown, [])
}
assert.deepEqual(gate.chartScaleValues(history, blockedNums), history)
// Unknown gate (fresh response without gate) is blocked too, and a
// previous ALLOWED is never retained: captureGate has no prev input.
assert.equal(gate.captureGate(undefined), null)
assert.equal(gate.captureGate(null), null)
assert.equal(gate.isFormalBlocked(gate.captureGate(undefined), true), true)
assert.deepEqual(
  gate.gatedForecastNums(gate.isFormalBlocked(null, true),
    historicalForecasts, 20), [])
// Explicitly allowed path still works (not exercised in production
// while FORMAL_RESEARCH=BLOCKED; pure-function contract only).
const allowedNums = gate.gatedForecastNums(false, historicalForecasts, 2)
assert.equal(allowedNums.length, 2)
assert.equal(gate.forecastChartSeries(false, 1.03, allowedNums)
  .median.length, 3)
// ---- R1-P2: gate-state matrix. Only the exact pair
// ALLOWED + formal_research_eligible=true (quant enabled) allows;
// UNKNOWN/PENDING/missing/contradictory are all BLOCKED.
for (const badGate of [
  null, undefined, {}, { formal_research_eligible: true },
  { gate_status: 'UNKNOWN', formal_research_eligible: true },
  { gate_status: 'PENDING', formal_research_eligible: true },
  { gate_status: 'ALLOWED_NON_FORMAL', formal_research_eligible: true },
  { gate_status: 'BLOCKED', formal_research_eligible: true },
  { gate_status: 'ALLOWED', formal_research_eligible: false },
  { gate_status: 'ALLOWED' },
  { gate_status: 'allowed', formal_research_eligible: true },
  'ALLOWED', 42,
]) {
  assert.equal(gate.isFormalBlocked(badGate, true), true,
    `gate must block: ${JSON.stringify(badGate)}`)
}
assert.equal(gate.isFormalBlocked(
  { gate_status: 'ALLOWED', formal_research_eligible: true }, false), true)
assert.equal(gate.isFormalBlocked(
  { gate_status: 'ALLOWED', formal_research_eligible: true }, null), true)
assert.equal(gate.isFormalBlocked(
  { gate_status: 'ALLOWED', formal_research_eligible: true }, true), false)

// ---- R1-P2 async race, exercised through the same
// ForecastGateSession QuantLab.vue uses, with deferred responses:
// A sent first -> switch to B (old forecast immediately invisible)
// -> B returns BLOCKED -> A returns late ALLOWED + non-empty
// forecast -> final state stays B/BLOCKED with every formal
// output empty; historical NAV retained throughout.
const deferred = () => {
  let resolve, reject
  const promise = new Promise((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}
const allowedGate = { gate_status: 'ALLOWED', formal_research_eligible: true }
const forecastA = [{ step: 1, q10: 1.10, q50: 1.20, q90: 1.30 }]
const forecastB = [{ step: 1, q10: 2.10, q50: 2.20, q90: 2.30 }]
const navHistory = [1.00, 1.01, 1.02, 1.03] // real NAV, never gate-cleared
const session = new gate.ForecastGateSession()
// Establish a visible allowed forecast for fund A first.
const tA0 = session.begin('fund-A', 'chronos3_mini')
assert.equal(session.applyResponse(tA0,
  { gate: allowedGate, forecasts: forecastA, job: { id: 'job-A' } }, true), true)
assert.equal(session.blocked(true), false)
assert.deepEqual(session.state.forecasts, forecastA)
// Request A again (deferred), then switch to fund B before A returns.
const respA = deferred()
const tA = session.begin('fund-A', 'chronos3_mini')
assert.equal(session.state.gate, null)          // request start: unknown
assert.deepEqual(session.state.forecasts, [])   // old prediction cleared
assert.equal(session.blocked(true), true)
const respB = deferred()
const tB = session.begin('fund-B', 'chronos3_mini') // fund switch
assert.equal(tA.signal.aborted, true)           // AbortController fired
assert.deepEqual(session.state.forecasts, [])   // immediately invisible
assert.equal(session.state.job, null)
assert.equal(session.blocked(true), true)
assert.deepEqual(navHistory, [1.00, 1.01, 1.02, 1.03])
// B returns BLOCKED (payload still carries forecasts: discarded).
respB.resolve({ gate: blocked, forecasts: forecastB, job: { id: 'job-B' } })
assert.equal(session.applyResponse(tB, await respB.promise, true), true)
assert.equal(session.blocked(true), true)
assert.deepEqual(session.state.forecasts, [])
assert.equal(session.state.job, null)
// A returns late, ALLOWED with non-empty forecast: stale, ignored.
respA.resolve({ gate: allowedGate, forecasts: forecastA, job: { id: 'job-A' } })
assert.equal(session.applyResponse(tA, await respA.promise, true), false)
assert.equal(session.state.fundId, 'fund-B')
assert.deepEqual(session.state.gate, blocked)   // final: still BLOCKED
assert.equal(session.blocked(true), true)
assert.deepEqual(session.state.forecasts, [])
assert.equal(session.state.job, null)
// Curve / band / scale / rows / evaluation all empty; NAV retained.
const finalNums = gate.gatedForecastNums(
  session.blocked(true), session.state.forecasts, 20)
assert.deepEqual(finalNums, [])
const finalSeries = gate.forecastChartSeries(true, 1.03, finalNums)
for (const k of ['median', 'low', 'high', 'bandUp', 'bandDown']) {
  assert.deepEqual(finalSeries[k], [], k)
}
assert.deepEqual(gate.chartScaleValues(navHistory, finalNums), navHistory)
assert.deepEqual(gate.gatedForecastRows(true, forecastA), [])
assert.equal(gate.gatedMetric(true, 0.0286), null) // evaluation empty
// Model switch on the same fund also clears synchronously.
const tM1 = session.begin('fund-B', 'chronos3_mini')
session.applyResponse(tM1,
  { gate: allowedGate, forecasts: forecastB, job: { id: 'job-B' } }, true)
assert.deepEqual(session.state.forecasts, forecastB)
const tM2 = session.begin('fund-B', 'qlib_lgbm') // model switch
assert.deepEqual(session.state.forecasts, [])
assert.equal(session.blocked(true), true)
assert.equal(session.applyResponse(tM1,
  { gate: allowedGate, forecasts: forecastB, job: { id: 'job-B' } },
  true), false) // stale model response cannot overwrite
assert.equal(session.blocked(true), true)
// Missing/unknown/contradictory gate in the CURRENT response
// discards its forecast payload; a current error blocks too, and
// a stale error never clears a current allowed state.
for (const badGate of [undefined, null,
    { gate_status: 'UNKNOWN', formal_research_eligible: true },
    { gate_status: 'PENDING', formal_research_eligible: true },
    { gate_status: 'BLOCKED', formal_research_eligible: true },
    { gate_status: 'ALLOWED', formal_research_eligible: false }]) {
  const t = session.begin('fund-B', 'qlib_lgbm')
  assert.equal(session.applyResponse(t,
    { gate: badGate, forecasts: forecastB, job: { id: 'job-B' } },
    true), true)
  assert.equal(session.blocked(true), true,
    `current gate must block: ${JSON.stringify(badGate)}`)
  assert.deepEqual(session.state.forecasts, [])
  assert.equal(session.state.job, null)
}
const tErr = session.begin('fund-B', 'qlib_lgbm')
assert.equal(session.applyError(tErr), true)
assert.equal(session.blocked(true), true)
assert.deepEqual(session.state.forecasts, [])
const tOk = session.begin('fund-B', 'qlib_lgbm')
session.applyResponse(tOk,
  { gate: allowedGate, forecasts: forecastB, job: { id: 'job-B' } }, true)
assert.equal(session.applyError(tErr), false) // stale error ignored
assert.equal(session.blocked(true), false)
assert.deepEqual(session.state.forecasts, forecastB)
session.invalidate()
assert.equal(session.blocked(true), true)
assert.deepEqual(session.state.forecasts, [])
console.log('quant-gate runtime tests: PASS')
