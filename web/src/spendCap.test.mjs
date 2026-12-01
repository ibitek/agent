import test from 'node:test'
import assert from 'node:assert/strict'
import { readSpendCap, providerBudget, formatSpendCap, saveSpendCap, budgetFields, SPEND_CAP_KEY } from './spendCap.js'

const settings = { budgets: { chat: '1', agent: '5', media: null } }

test('workspace defaults are the new default and older saved caps do not override them', () => {
  globalThis.localStorage = { getItem: key => key === 'synvio-spend-cap-v2' ? '0.20' : null }
  assert.equal(readSpendCap(), 'workspace')
  assert.deepEqual(budgetFields('workspace', settings), { budget_profile: 'workspace', model_budget_usd: null })
  assert.equal(formatSpendCap('workspace', settings), 'Defaults · $1 / $5')
  assert.equal(providerBudget('workspace', settings, 'agent') * 1.2, 5)
})
test('Unlimited survives storage and reaches the API as explicit null', () => {
  const saved = new Map()
  globalThis.localStorage = { getItem: key => saved.get(key), setItem: (key, value) => saved.set(key, value) }
  assert.ok(saveSpendCap('unlimited'))
  assert.equal(saved.get(SPEND_CAP_KEY), 'unlimited')
  assert.equal(readSpendCap(), 'unlimited')
  assert.equal(providerBudget(readSpendCap()), null)
  assert.deepEqual(budgetFields('unlimited'), { budget_profile: 'custom', model_budget_usd: null })
  assert.equal(formatSpendCap('unlimited'), 'Unlimited')
})
test('custom and preset amounts retain the service price conversion', () => {
  assert.equal(providerBudget('2.00') * 1.2, 2)
  assert.ok(saveSpendCap('12.50'))
  assert.equal(formatSpendCap('12.50'), '$12.50')
  for (const value of ['', '0', '-1', 'Infinity', 'NaN']) assert.equal(saveSpendCap(value), false)
})
test('an unlimited agent budget in settings stays unlimited on resume, unknown settings fall back to $5', () => {
  assert.equal(providerBudget('workspace', { budgets: { chat: '1', agent: null } }, 'agent'), null)
  assert.equal(providerBudget('workspace') * 1.2, 5)
})
