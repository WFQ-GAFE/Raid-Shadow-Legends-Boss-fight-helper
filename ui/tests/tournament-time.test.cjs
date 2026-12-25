const test = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const ts = require('typescript')
const source = readFileSync(require('node:path').join(__dirname, '../src/tournamentTime.ts'), 'utf8')
const mod = {}
new Function('exports', ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText)(mod)
const { phaseOf, countdown, scheduleOrder } = mod

test('tournament clock changes from start to personal scoring to claiming, never at the public cutoff', () => {
  const event = { start: 1000, entryEnd: 2000, started: 1000, end: 86404000, claimEnd: 90000000 }
  assert.equal(phaseOf(event, 0), 'upcoming')
  assert.equal(phaseOf(event, 2000), 'active')
  assert.deepEqual(countdown(event, 2000), { days: 1, clock: '00:00:02' })
  assert.deepEqual(countdown(event, 86403999), { days: 0, clock: '00:00:01' })
  assert.equal(phaseOf(event, event.end), 'reward')
  assert.equal(phaseOf(event, event.claimEnd), 'closed')
  assert.equal(countdown(event, event.claimEnd), null)
})

test('unassigned events have no invented score deadline and urgent active tournaments come first', () => {
  const entry = { start: 1000, entryEnd: 2000 }
  assert.equal(phaseOf(entry, 1000), 'entry')
  assert.equal(phaseOf(entry, 3000), 'unknown')
  assert.equal(countdown(entry, 3000), null)
  const events = [{ start: 6000 }, { end: 4500 }, { end: 2500 }, { end: 4000 }]
  assert.deepEqual(events.sort((a,b) => scheduleOrder(a,b,3000)), [{end:4000},{end:4500},{start:6000},{end:2500}])
})
