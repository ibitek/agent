import test from 'node:test'
import assert from 'node:assert/strict'
import { describeRun, mergeRunEvents, cursorOf } from './runFlow.js'

const run = (state, extra = {}) => ({state, result: {open: null}, cost: {estimate: {cap_usd: '0.200000000'}, measured: {status: 'none', model_usd: '0', pending_usd: '0', compute_estimate_usd: '0'}}, ...extra})

test('limit is labelled as a ceiling and measured cost is separate', () => {
  const view = describeRun(run('running'))
  assert.equal(view.limit, '$0.2000 limit')
  assert.equal(view.measured, 'No model calls yet')
  assert.equal(view.canCancel, true)
  const done = describeRun(run('succeeded', {result: {open: 'preview'}, cost: {estimate: {cap_usd: '0.2'}, measured: {status: 'recorded', model_usd: '0.000273', pending_usd: '0', compute_estimate_usd: '0.0012'}}}))
  assert.equal(done.measured, '$0.0003 measured')
  assert.equal(done.workspace, '$0.0012 workspace (estimate)')
  assert.equal(done.next.label, 'Open Preview')
  assert.equal(done.next.tab, 'preview')
})

test('unlimited and unconfirmed cost are explicit', () => {
  const view = describeRun(run('failed', {cost: {estimate: {cap_usd: null}, measured: {status: 'pending', model_usd: '0.01', pending_usd: '0.02', compute_estimate_usd: '0'}}}))
  assert.equal(view.limit, 'No limit')
  assert.equal(view.unconfirmed, '$0.0200 unconfirmed')
})

test('code runs open in Code & files; terminal states cannot be cancelled', () => {
  assert.equal(describeRun(run('succeeded', {result: {open: 'code'}})).next.tab, 'code')
  for (const state of ['succeeded', 'failed', 'cancelled', 'paused', 'budget_blocked', 'cancelling']) assert.equal(describeRun(run(state)).canCancel, false)
  assert.match(describeRun(run('budget_blocked')).note, /No further model call/)
  assert.equal(describeRun(null), null)
})

test('every state has one clear next action', () => {
  assert.deepEqual(describeRun(run('running')).next, {label: 'Watch in Live', tab: 'live'})
  assert.deepEqual(describeRun(run('queued')).next.tab, 'live')
  assert.deepEqual(describeRun(run('succeeded', {result: {open: 'preview'}})).next, {label: 'Open Preview', tab: 'preview'})
  assert.deepEqual(describeRun(run('succeeded', {result: {open: 'code'}})).next, {label: 'Open Code & files', tab: 'code'})
  assert.deepEqual(describeRun(run('succeeded')).next, {label: 'Review in Activity', tab: 'activity'})
  for (const state of ['failed', 'paused', 'cancelled', 'budget_blocked']) {
    assert.equal(describeRun(run(state)).next.tab, 'activity')
    assert.ok(describeRun(run(state)).summary.length > 0)
  }
})

test('event pages merge by stable id without duplicates or gaps after a reconnect', () => {
  const page = (...seqs) => ({items: seqs.map(seq => ({event_id: `r:${seq}`, seq}))})
  const first = mergeRunEvents([], page(1, 2, 3))
  assert.equal(cursorOf(first), 3)
  const again = mergeRunEvents(first, page(2, 3, 4)) // overlapping refetch
  assert.deepEqual(again.map(event => event.seq), [1, 2, 3, 4])
  assert.deepEqual(mergeRunEvents(again, page(5, 4)).map(event => event.seq), [1, 2, 3, 4, 5])
})
