import './routing.css'
import { useEffect, useMemo, useState } from 'react'
import { Check, Crown, Gauge, Leaf, LoaderCircle, Scales, ShieldCheck, Warning } from './icons.jsx'
import { getJSON } from './api.js'
import { PRIVACY_POLICIES } from './privacy.js'
import { PrivacyBadge, PrivacyWhy } from './ModelDetails.jsx'
import ProjectMemory from './ProjectMemory.jsx'

const MODE_ICONS = { balanced: Scales, cheap: Leaf, max: Crown }
const money = value => value == null ? 'No limit' : `$${Number(value).toFixed(Number(value) < 1 ? 2 : Number(value) % 1 ? 2 : 0)}`
const perMessage = value => value == null ? '' : Number(value) < 0.01 ? `~$${Number(value).toFixed(4)}` : `~$${Number(value).toFixed(3)}`

function MoneyField({ label, hint, value, nullable, nullLabel = 'No limit', fallback = '5', onSave, disabled }) {
  const [draft, setDraft] = useState(value ?? ''), [error, setError] = useState('')
  useEffect(() => { setDraft(value ?? '') }, [value])
  async function commit(next) {
    setError('')
    if (next === (value ?? '')) return
    const number = Number(next)
    if (next !== null && (String(next).trim() === '' || !Number.isFinite(number) || number <= 0)) { setError('Enter an amount above $0.'); return }
    try { await onSave(next === null ? null : String(number)) } catch (cause) { setError(cause.message); setDraft(value ?? '') }
  }
  const off = nullable && value == null
  return <div className={`money-field ${off ? 'is-off' : ''}`}>
    <div className="money-copy"><strong>{label}</strong><small>{hint}</small></div>
    <div className="money-controls">
      {nullable && <label className="toggle"><input type="checkbox" checked={off} disabled={disabled} onChange={event => commit(event.target.checked ? null : fallback)}/><span/>{nullLabel}</label>}
      {!off && <span className="money-input"><b>$</b><input inputMode="decimal" aria-label={label} value={draft} disabled={disabled}
        onChange={event => setDraft(event.target.value)} onBlur={() => commit(draft)} onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur() }}/></span>}
    </div>
    {error && <p className="field-error" role="alert">{error}</p>}
  </div>
}

function RoleRow({ row, models, onChange, disabled }) {
  const [editing, setEditing] = useState(false)
  const options = useMemo(() => models.filter(model => row.needs.every(need => model.caps.includes(need)) && (!row.min_context || (model.context || 0) >= row.min_context)), [models, row])
  const resolved = row.resolved
  return <li className={`role-row ${row.active ? 'is-active' : ''}`}>
    <div className="role-copy">
      <strong>{row.label}{row.active ? <em className="live">Active</em> : <em>Next</em>}</strong>
      <small>{row.hint}</small>
    </div>
    <div className="role-model">
      {resolved ? <>
        <span className="role-name">{resolved.name}{resolved.source === 'override' && <i className="pinned">Your pick</i>}</span>
        <small>{resolved.route_label} · {perMessage(resolved.nominal_cost)} per typical call</small>
        {resolved.warning && <small className="role-warning"><Warning size={12}/>{resolved.warning}</small>}
      </> : <span className="role-name muted">No connected model fits yet</span>}
      {editing ? <select autoFocus aria-label={`Model for ${row.label}`} disabled={disabled} defaultValue={resolved?.source === 'override' ? resolved.model : ''}
        onChange={async event => { await onChange(event.target.value); setEditing(false) }} onBlur={() => setEditing(false)}>
        <option value="">Mode default</option>
        {options.map(model => <option key={model.id} value={model.id}>{model.name} — ${Number(model.input_per_million).toFixed(2)} / ${Number(model.output_per_million).toFixed(2)}</option>)}
      </select> : <button type="button" className="link-button" disabled={disabled} onClick={() => setEditing(true)}>Change</button>}
    </div>
  </li>
}

export default function RoutingSettings({ onSaved }) {
  const [data, setData] = useState(null), [error, setError] = useState(''), [saving, setSaving] = useState(false), [saved, setSaved] = useState(false)
  useEffect(() => { getJSON('/api/routing').then(setData).catch(cause => setError(cause.message)) }, [])
  async function save(update) {
    setSaving(true); setError('')
    try {
      const next = await getJSON('/api/routing', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(update) })
      setData(next); setSaved(true); setTimeout(() => setSaved(false), 1600); onSaved?.(next.settings)
    } catch (cause) { setError(cause.message); throw cause } finally { setSaving(false) }
  }
  if (!data) return <section className="routing-panel"><p className="routing-loading">{error || <><LoaderCircle className="spin" size={15}/> Loading your setup…</>}</p></section>
  const { settings, today } = data
  const spent = Number(today.spent_usd || 0), limit = today.limit_usd == null ? null : Number(today.limit_usd)
  const usage = limit ? Math.min(100, spent / limit * 100) : 0
  const noRoute = !Object.values(data.connected).some(Boolean)
  return <section className="routing-panel">
    <div className="routing-intro">
      <div><span className="settings-eyebrow">Modes &amp; limits</span><h3>How Kaelia picks models.</h3>
        <p>Choose a mode, keep your spending in check and decide how private your requests stay. Changes save instantly.</p></div>
      <output className={`save-state ${saved ? 'is-visible' : ''}`} aria-live="polite">{saving ? <><LoaderCircle className="spin" size={13}/>Saving</> : <><Check size={13}/>Saved</>}</output>
    </div>
    <div className="route-pills">{Object.entries(data.connected).map(([route, on]) => <span key={route} className={on ? 'on' : ''}><i/>{route === 'vercel' ? 'Vercel AI Gateway' : 'OpenRouter'}<small>{on ? 'Connected' : 'Not connected'}</small></span>)}</div>
    {noRoute && <p className="routing-alert"><Warning size={14}/>No model gateway is connected, so Auto keeps using the built-in OpenAI model.</p>}
    {error && <p className="routing-alert" role="alert"><Warning size={14}/>{error}</p>}

    <h4>Mode</h4>
    <div className="mode-cards" role="radiogroup" aria-label="Routing mode">
      {data.modes.map(mode => { const Icon = MODE_ICONS[mode.id]; const active = settings.mode === mode.id
        return <button key={mode.id} type="button" role="radio" aria-checked={active} className={`mode-card ${active ? 'is-active' : ''}`} disabled={saving} onClick={() => !active && save({ mode: mode.id })}>
          <span className="mode-top"><span className="mode-icon"><Icon size={18}/></span><em className={mode.id === 'balanced' ? 'recommended' : ''}>{mode.badge}</em></span>
          <strong>{mode.label}</strong><small>{mode.summary}</small>
          <span className="mode-preview">{mode.chat_preview ? <>Chat: {mode.chat_preview.model}<b>{perMessage(mode.chat_preview.nominal_cost)}</b></> : 'Connect a gateway to preview'}</span>
          {active && <Check size={15} className="mode-check"/>}
        </button> })}
    </div>

    <h4>Roles <small>Which model does each job in this mode</small></h4>
    <ul className="role-list">{data.roles.map(row => <RoleRow key={row.role} row={row} models={data.models} disabled={saving}
      onChange={model => save({ roles: { ...settings.roles, [row.role]: model || undefined } })}/>)}</ul>
    <p className="routing-note">“Next” roles are ready for the agent features that are rolling out; today Auto uses the Conversation role. Order reviewed {data.profile_reviewed_at}; ratings will replace it after test runs.</p>

    <h4>Project builder <small>Who does coding and building work when the model is Auto</small></h4>
    <div className="privacy-options builder-options" role="radiogroup" aria-label="Project builder">
      {[{ id: 'codex', label: 'Codex', hint: 'OpenAI Codex CLI in a cloud workspace with a terminal. Proven, uses GPT-6.1 Sol.' },
        { id: 'agent', label: 'Kaelia Agent', badge: 'New', hint: `Kaelia's own agent on the Coding role model (${data.roles.find(row => row.role === 'coder')?.resolved?.name || 'not connected yet'}). Searches before reading, never re-reads unchanged code.` }]
        .map(option => { const active = (settings.builder || 'codex') === option.id
          return <button key={option.id} type="button" role="radio" aria-checked={active} disabled={saving} className={`privacy-option ${active ? 'is-active' : ''}`} onClick={() => !active && save({ builder: option.id })}>
            <strong>{option.label}{option.badge && <em>{option.badge}</em>}</strong><small>{option.hint}</small>
          </button> })}
    </div>

    <h4>Project memory <small>Stack, conventions and decisions Kaelia Agent should always remember</small></h4>
    <ProjectMemory/>

    <h4>Budgets <small>The most a single request may spend</small></h4>
    <div className="money-list">
      <MoneyField label="Conversation" hint="Questions, explanations, short answers." value={settings.budgets.chat} fallback="1" nullable nullLabel="Unlimited" disabled={saving} onSave={value => save({ budgets: { chat: value } })}/>
      <MoneyField label="Agent tasks" hint="Building, coding and multi-step work." value={settings.budgets.agent} nullable nullLabel="Unlimited" disabled={saving} onSave={value => save({ budgets: { agent: value } })}/>
      <MoneyField label="Images & video" hint="Priced per picture or second. You always see a quote first." value={settings.budgets.media} fallback="15" nullable nullLabel="No budget" disabled={saving} onSave={value => save({ budgets: { media: value } })}/>
    </div>

    <h4>Safety limits <small>Hard stops across everything</small></h4>
    <div className="daily-meter">
      <div><span><Gauge size={14}/> Spent today</span><b>${spent.toFixed(2)}</b><small>of {money(limit)}</small></div>
      <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(usage)} aria-label="Daily spending"><i style={{ width: `${usage}%` }} className={usage > 85 ? 'hot' : ''}/></div>
    </div>
    <div className="money-list">
      <MoneyField label="Daily limit" hint="Everything stops for the day when reached. Resets at midnight UTC." value={settings.limits.daily_usd} fallback="25" nullable disabled={saving} onSave={value => save({ limits: { daily_usd: value } })}/>
      <MoneyField label="One image or video job" hint="Largest single render or storyboard Kaelia will start." value={settings.limits.media_job_usd} fallback="15" nullable disabled={saving} onSave={value => save({ limits: { media_job_usd: value } })}/>
      <MoneyField label="Ask before a step over" hint="Maximum mode asks you first when one step could cost more." value={settings.limits.confirm_step_usd} fallback="0.50" nullable nullLabel="Never ask" disabled={saving} onSave={value => save({ limits: { confirm_step_usd: value } })}/>
    </div>
    <p className="routing-note">No single limit can exceed the server safety ceiling of ${data.ceiling_usd}. It protects against typos.</p>

    <h4>Privacy <small>Applied to every routed request</small></h4>
    <div className="privacy-options" role="radiogroup" aria-label="Privacy policy">
      {PRIVACY_POLICIES.map(policy => { const active = settings.privacy === policy.id
        return <button key={policy.id} type="button" role="radio" aria-checked={active} disabled={saving} className={`privacy-option ${active ? 'is-active' : ''} ${policy.id === 'any' ? 'is-risky' : ''}`} onClick={() => !active && save({ privacy: policy.id })}>
          <strong>{policy.id === 'any' ? <Warning size={14}/> : <ShieldCheck size={14}/>}{policy.label}{policy.badge && <em>{policy.badge}</em>}</strong>
          <small>{policy.hint}</small>
        </button> })}
    </div>
    {settings.privacy === 'any' && <p className="routing-alert danger"><Warning size={14}/>Some providers may now train on your prompts and code. Avoid sending anything confidential.</p>}
    <div className="privacy-legend">
      <PrivacyBadge privacy={{ level: 'ok' }}/><PrivacyBadge privacy={{ level: 'retention' }}/><PrivacyBadge privacy={{ level: 'training' }}/>
    </div>
    <PrivacyWhy/>
  </section>
}
