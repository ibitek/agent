// Presentation model for one run, built from GET /api/runs/{id}.
// Pure and testable: no fetch, no React. Estimated and measured money are
// never merged into one number.
const LABELS = {
  queued: 'Queued', running: 'Working', cancelling: 'Cancelling…', succeeded: 'Completed',
  failed: 'Finished with issues', cancelled: 'Cancelled', paused: 'Paused', budget_blocked: 'Stopped at your spending limit',
}
const TONE = {queued: 'busy', running: 'busy', cancelling: 'busy', succeeded: 'ok', failed: 'error', cancelled: 'warn', paused: 'warn', budget_blocked: 'warn'}
const money = value => value == null ? null : `$${Number(value).toFixed(4)}`
const SUMMARY = {
  queued: 'Waiting for the workspace to start.', running: 'Kaelia is working. Every step appears in Live.',
  cancelling: 'Stopping after the current step.', succeeded: 'The result is ready.',
  failed: 'The run stopped with an issue. Saved work is kept.', cancelled: 'You stopped this run. Saved work is kept.',
  paused: 'Paused. Saved work can be resumed.', budget_blocked: 'The spending limit was reached before the next model call.',
}

// The single most useful next step for this run, shown as the card's primary button.
export function nextAction(run) {
  if (!run) return null
  if (['queued', 'running', 'cancelling'].includes(run.state)) return {label: 'Watch in Live', tab: 'live'}
  const target = run.result?.open
  if (target === 'preview') return {label: 'Open Preview', tab: 'preview'}
  if (target === 'code') return {label: 'Open Code & files', tab: 'code'}
  return {label: run.state === 'succeeded' ? 'Review in Activity' : 'See what happened', tab: 'activity'}
}

export function describeRun(run) {
  if (!run) return null
  const measured = run.cost?.measured || {}, estimate = run.cost?.estimate || {}
  const pending = Number(measured.pending_usd || 0) > 0
  const cap = estimate.cap_usd ?? measured.cap_usd
  return {
    state: run.state,
    label: LABELS[run.state] || run.state,
    tone: TONE[run.state] || 'warn',
    busy: ['queued', 'running', 'cancelling'].includes(run.state),
    canCancel: ['queued', 'running'].includes(run.state),
    limit: cap == null ? 'No limit' : `${money(cap)} limit`,
    limitAmount: cap == null ? 'None' : money(cap),
    // Ceiling set before the work started: an estimate, not a charge.
    limitKind: 'estimate',
    measured: measured.status === 'none' ? 'No model calls yet' : `${money(measured.model_usd)} measured`,
    unconfirmed: pending ? `${money(measured.pending_usd)} unconfirmed` : null,
    workspace: Number(measured.compute_estimate_usd || 0) > 0 ? `${money(measured.compute_estimate_usd)} workspace (estimate)` : null,
    summary: SUMMARY[run.state] || '',
    next: nextAction(run),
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
