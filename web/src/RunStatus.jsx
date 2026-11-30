import { useEffect, useState } from 'react'
import { ArrowUpRight, Ban, Check, CircleAlert, LoaderCircle, Pause } from 'lucide-react'
import { getJSON } from './api.js'
import { describeRun } from './runFlow.js'
import './run.css'

// The task card for the selected run: state, what is happening, cost against
// the limit, and ONE primary next action. It reads GET /api/runs/{id} whenever
// the existing task polling reports a change; it adds no polling loop of its own.
export default function RunStatus({taskId, updatedAt, status, onOpen, onCancelled}) {
  const [run, setRun] = useState(null), [busy, setBusy] = useState(false), [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    getJSON(`/api/runs/${taskId}`, {signal: controller.signal}).then(value => { if (!controller.signal.aborted) setRun(value) }).catch(() => {})
    return () => controller.abort()
  }, [taskId, updatedAt, status])
  const view = describeRun(run)
  if (!view) return null
  async function cancel() {
    setBusy(true); setError('')
    try { setRun(await getJSON(`/api/runs/${taskId}/cancel`, {method: 'POST'})); onCancelled?.() }
    catch (cause) { setError(cause.message) } finally { setBusy(false) }
  }
  const Icon = view.busy ? LoaderCircle : view.tone === 'ok' ? Check : view.tone === 'error' ? CircleAlert : Pause
  return <section className={`run-status is-${view.tone}`} aria-label="Task status" data-state={view.state}>
    <div className="run-status-head">
      <span className="run-status-icon"><Icon size={15} className={view.busy ? 'spin' : ''} aria-hidden="true"/></span>
      <div className="run-status-title"><strong role="status">{view.label}</strong><span>{view.summary}</span></div>
      <span className="run-status-model">{run.model?.name}</span>
    </div>
    <dl className="run-status-cost">
      <div><dt>Limit</dt><dd>{view.limit} <em>estimate</em></dd></div>
      <div><dt>Cost</dt><dd>{view.measured}{view.unconfirmed && <> · {view.unconfirmed}</>}</dd></div>
      {view.workspace && <div><dt>Workspace</dt><dd>{view.workspace}</dd></div>}
    </dl>
    {view.note && <p className="run-status-note">{view.note}</p>}
    {error && <p className="run-status-note" role="alert">{error}</p>}
    <div className="run-status-actions">
      {view.next && <button type="button" className="run-status-primary" onClick={() => onOpen(taskId, view.next.tab)}>{view.next.label}<ArrowUpRight size={13} aria-hidden="true"/></button>}
      {view.canCancel && <button type="button" onClick={cancel} disabled={busy}><Ban size={13} aria-hidden="true"/>Cancel run</button>}
    </div>
  </section>
}
