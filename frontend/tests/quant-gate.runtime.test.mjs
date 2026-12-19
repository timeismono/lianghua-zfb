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
console.log('quant-gate runtime tests: PASS')
