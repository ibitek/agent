import { useEffect, useRef, useState } from 'react'
import { Gauge } from './icons.jsx'
import SpendControl from './SpendControl.jsx'
import { formatSpendCap } from './spendCap.js'
import { getJSON } from './api.js'
import './run.css'

// Spending limit for the next request, chosen next to the model. The estimate
// line comes from the server (no provider call) and says when a limit is too
// small for even one model call.
export default function ComposerSpend({cap, onChange, modelId, settings, onOpenSettings}) {
  const [open, setOpen] = useState(false), [estimate, setEstimate] = useState(null), box = useRef(null)
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    getJSON('/api/runs/estimate', {method: 'POST', headers: {'Content-Type': 'application/json'}, signal: controller.signal,
      body: JSON.stringify({model_id: modelId, max_cost_usd: cap === 'unlimited' ? null : cap === 'workspace' ? (settings?.budgets?.agent == null ? (settings ? null : 5) : Number(settings.budgets.agent)) : Number(cap)})})
      .then(value => { if (!controller.signal.aborted) setEstimate(value) }).catch(() => { if (!controller.signal.aborted) setEstimate(null) })
    return () => controller.abort()
  }, [open, cap, modelId, settings])
  useEffect(() => {
    if (!open) return
    const close = event => { if (event.key === 'Escape') { setOpen(false); box.current?.querySelector('.spend-launch')?.focus() } }
    const outside = event => { if (!box.current?.contains(event.target)) setOpen(false) }
    document.addEventListener('keydown', close); document.addEventListener('pointerdown', outside)
    return () => { document.removeEventListener('keydown', close); document.removeEventListener('pointerdown', outside) }
  }, [open])
  return <div className="composer-spend" ref={box}>
    <button type="button" className="spend-launch" aria-haspopup="dialog" aria-expanded={open} aria-label={`Spending limit: ${formatSpendCap(cap, settings)}. Change`} onClick={() => setOpen(value => !value)}><Gauge size={14} aria-hidden="true"/>{formatSpendCap(cap, settings)}</button>
    {open && <div className="spend-popover" role="dialog" aria-label="Spending limit for the next request">
      <SpendControl value={cap} onChange={onChange} settings={settings} onOpenSettings={onOpenSettings && (() => { setOpen(false); onOpenSettings() })}/>
      {estimate && <p className={`spend-estimate ${estimate.affordable ? '' : 'is-blocked'}`} role="status">
        {estimate.affordable ? <>Estimate: at least ${Number(estimate.minimum_call_usd).toFixed(4)} for one model call. The limit is a ceiling, and measured cost appears after the run.</> : <>This limit is below the ${Number(estimate.minimum_call_usd).toFixed(4)} minimum for one model call, so work cannot start. Raise it or choose a cheaper model.</>}
      </p>}
    </div>}
  </div>
}
