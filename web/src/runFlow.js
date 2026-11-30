// Presentation model for one run, built from GET /api/runs/{id}.
// Pure and testable: no fetch, no React. Estimated and measured money are
// never merged into one number.
const LABELS = {
  queued: 'Queued', running: 'Working', cancelling: 'Cancelling…', succeeded: 'Completed',
  failed: 'Finished with issues', cancelled: 'Cancelled', paused: 'Paused', budget_blocked: 'Stopped at your spending limit',
}
const TONE = {queued: 'busy', running: 'busy', cancelling: 'busy', succeeded: 'ok', failed: 'error', cancelled: 'warn', paused: 'warn', budget_blocked: 'warn'}
const money = value => value == null ? null : `$${Number(value).toFixed(4)}`

export function describeRun(run) {
  if (!run) return null
  const measured = run.cost?.measured || {}, estimate = run.cost?.estimate || {}
  const pending = Number(measured.pending_usd || 0) > 0
  const cap = estimate.cap_usd ?? measured.cap_usd
  const target = run.result?.open
  return {
    state: run.state,
    label: LABELS[run.state] || run.state,
    tone: TONE[run.state] || 'warn',
    busy: ['queued', 'running', 'cancelling'].includes(run.state),
    canCancel: ['queued', 'running'].includes(run.state),
    limit: cap == null ? 'No limit' : `${money(cap)} limit`,
    // Ceiling set before the work started: an estimate, not a charge.
    limitKind: 'estimate',
    measured: measured.status === 'none' ? 'No model calls yet' : `${money(measured.model_usd)} measured`,
    unconfirmed: pending ? `${money(measured.pending_usd)} unconfirmed` : null,
    workspace: Number(measured.compute_estimate_usd || 0) > 0 ? `${money(measured.compute_estimate_usd)} workspace (estimate)` : null,
    openLabel: run.state === 'succeeded' || target ? (target === 'preview' ? 'Open Preview' : target === 'code' ? 'Open Code & files' : null) : null,
    openTab: target === 'preview' ? 'preview' : target === 'code' ? 'code' : null,
    note: run.state === 'budget_blocked' ? 'No further model call was sent. Saved work is kept.' : run.state === 'cancelling' ? 'No new model call will be sent. A call already in progress may still be billed.' : null,
  }
}

// Merge event pages by stable id so a reconnect never duplicates or drops one.
export function mergeRunEvents(current, page) {
  const byId = new Map(current.map(event => [event.event_id, event]))
  for (const event of page.items) byId.set(event.event_id, event)
  return [...byId.values()].sort((a, b) => a.seq - b.seq)
}

export const cursorOf = events => events.reduce((max, event) => Math.max(max, event.seq), 0)
