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
console.log('quant-gate runtime tests: PASS')
