// "workspace" = use the owner's budgets from Settings → Modes & limits (chat vs agent task).
export const SPEND_CAP_KEY = 'synvio-spend-cap-v3'
export const WORKSPACE = 'workspace'
export const DEFAULT_SPEND_CAP = WORKSPACE
export function validSpendCap(value) {
  return value === 'unlimited' || value === WORKSPACE || (String(value).trim() !== '' && Number.isFinite(Number(value)) && Number(value) > 0)
}
export function readSpendCap() {
  try { const saved = localStorage.getItem(SPEND_CAP_KEY); return validSpendCap(saved) ? saved : DEFAULT_SPEND_CAP } catch { return DEFAULT_SPEND_CAP }
}
export function saveSpendCap(value) {
  if (!validSpendCap(value)) return false
  try { localStorage.setItem(SPEND_CAP_KEY, value) } catch { /* Keep the in-memory setting when storage is unavailable. */ }
  return true
}
// Provider-cost cap for one request. With workspace budgets the server picks chat vs agent;
// callers that need a number (resume) pass the kind. Without loaded settings, $5 is the safe default.
export function providerBudget(value, settings = null, kind = 'agent') {
  if (value === 'unlimited') return null
  if (value === WORKSPACE) {
    if (!settings) return 5 / 1.3
    const amount = settings.budgets?.[kind]
    return amount == null ? null : Number(amount) / 1.3
  }
  return Number(value) / 1.3
}
export const budgetFields = (value, settings) => value === WORKSPACE
  ? { budget_profile: 'workspace', model_budget_usd: null }
  : { budget_profile: 'custom', model_budget_usd: providerBudget(value, settings) }
const budgetLabel = amount => amount == null ? '∞' : `$${Number(amount) % 1 ? Number(amount).toFixed(2) : Number(amount)}`
export const formatSpendCap = (value, settings = null) => value === 'unlimited' ? 'Unlimited' : value === WORKSPACE
  ? (settings ? `Defaults · ${budgetLabel(settings.budgets.chat)} / ${budgetLabel(settings.budgets.agent)}` : 'Defaults')
  : `$${Number(value).toFixed(2)}`
