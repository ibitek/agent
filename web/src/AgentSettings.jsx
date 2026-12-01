import { useEffect, useState } from 'react'
import './agentSettings.css'
import { getJSON } from './api.js'
import { Check, Eye, Globe2, Pencil, ShieldCheck, Warning, X } from './icons.jsx'

const LEVEL_LOOK = { read: ['Look only', Eye], navigate: ['Browse', Globe2], forms: ['Fill forms', Pencil], irreversible: ['Act, with approval', ShieldCheck] }
const lines = value => value.split(/[\n,]/).map(item => item.trim()).filter(Boolean)

// Settings > Agent: how far Kaelia's agents may go in the browser, run limits that stop loops, and context.
export default function AgentSettings() {
  const [data, setData] = useState(null), [form, setForm] = useState(null), [error, setError] = useState(''), [saved, setSaved] = useState(false)
  const [approvals, setApprovals] = useState([])
  const load = () => getJSON('/api/agent/settings').then(value => { setData(value); setForm({ ...value, allowed: value.browser.allowed_domains.join('\n'), blocked: value.browser.blocked_domains.join('\n') }) }).catch(cause => setError(cause.message))
  const loadApprovals = () => getJSON('/api/agent/approvals').then(value => setApprovals(value.items)).catch(() => setApprovals([]))
  useEffect(() => { load(); loadApprovals() }, [])

  async function save() {
    setError(''); setSaved(false)
    try {
      const body = { browser: { level: form.browser.level, allowed_domains: lines(form.allowed), blocked_domains: lines(form.blocked) }, run: form.run, context: form.context }
      const value = await getJSON('/api/agent/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      setData({ ...data, ...value }); setForm({ ...form, ...value, allowed: value.browser.allowed_domains.join('\n'), blocked: value.browser.blocked_domains.join('\n') }); setSaved(true)
    } catch (cause) { setError(cause.message) }
  }
  async function decide(id, allow) {
    try { await getJSON(`/api/agent/approvals/${id}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ allow }) }) } catch (cause) { setError(cause.message) }
    loadApprovals()
  }
  if (!form) return <section className="agent-settings"><p className="agent-muted">{error || 'Loading agent settings…'}</p></section>
  const setRun = key => event => setForm(value => ({ ...value, run: { ...value.run, [key]: Number(event.target.value) } }))
  const range = key => data.limits[key]

  return <section className="agent-settings" aria-label="Agent settings">
    <div className="agent-intro"><span className="settings-eyebrow">Agent</span><h3>Decide how far Kaelia may go.</h3>
      <p>These rules apply to every agent and subagent in this workspace. Text on web pages can never change them.</p></div>
    {error && <p className="agent-error" role="alert"><Warning size={14}/>{error}</p>}

    {approvals.length > 0 && <div className="agent-approvals" role="region" aria-label="Waiting for your approval">
      <h4><ShieldCheck size={16}/>Waiting for your approval</h4>
      {approvals.map(item => <div key={item.id} className="agent-approval"><div><strong>{item.reason}</strong><small>{item.page}</small></div>
        <button type="button" className="agent-allow" onClick={() => decide(item.id, true)}><Check size={14}/>Allow once</button>
        <button type="button" className="agent-deny" onClick={() => decide(item.id, false)}><X size={14}/>Deny</button></div>)}
    </div>}

    <fieldset className="agent-block"><legend>Browser</legend>
      <div className="agent-levels" role="radiogroup" aria-label="Browser access">{data.levels.map(level => { const [title, Icon] = LEVEL_LOOK[level.id]
        return <label key={level.id} className={`agent-level ${form.browser.level === level.id ? 'is-on' : ''}`}>
          <input type="radio" name="agent-level" value={level.id} checked={form.browser.level === level.id} onChange={() => setForm(value => ({ ...value, browser: { ...value.browser, level: level.id } }))}/>
          <span className="agent-level-icon"><Icon size={18}/></span><strong>{title}</strong><small>{level.text}</small></label> })}</div>
      <p className="agent-muted small">Always, at every level: Kaelia never types passwords, card or bank numbers, never solves CAPTCHAs, and asks before anything that sends, buys or deletes.</p>
      <div className="agent-domains">
        <label>Only these sites <small>(one per line, empty = any public site)</small><textarea rows={4} value={form.allowed} onChange={event => setForm(value => ({ ...value, allowed: event.target.value }))} placeholder="docs.example.com&#10;*.github.com"/></label>
        <label>Never these sites<textarea rows={4} value={form.blocked} onChange={event => setForm(value => ({ ...value, blocked: event.target.value }))} placeholder="mybank.com"/></label>
      </div>
    </fieldset>

    <fieldset className="agent-block"><legend>Run limits</legend>
      <div className="agent-limits">
        <label>Steps per run<input type="number" min={range('max_steps')[0]} max={range('max_steps')[1]} value={form.run.max_steps} onChange={setRun('max_steps')}/><small>The run pauses here; saved work is kept.</small></label>
        <label>Minutes per run<input type="number" min={range('max_minutes')[0]} max={range('max_minutes')[1]} value={form.run.max_minutes} onChange={setRun('max_minutes')}/><small>Wall-clock time before it pauses.</small></label>
        <label>Subagents per run<input type="number" min={range('max_delegations')[0]} max={range('max_delegations')[1]} value={form.run.max_delegations} onChange={setRun('max_delegations')}/><small>Reviewer, vision and researcher helpers.</small></label>
        <label>Same action before a new approach<input type="number" min={range('repeat_limit')[0]} max={range('repeat_limit')[1]} value={form.run.repeat_limit} onChange={setRun('repeat_limit')}/><small>At twice this number the run stops.</small></label>
      </div>
    </fieldset>

    <fieldset className="agent-block"><legend>Context window</legend>
      <label className="agent-slider">Summarise older steps at {form.context.compact_at}% of the model's context
        <input type="range" min={40} max={90} step={5} value={form.context.compact_at} onChange={event => setForm(value => ({ ...value, context: { compact_at: Number(event.target.value) } }))}/></label>
      <p className="agent-muted small">Live shows how full the context is. Decisions, file state and open problems are kept in the summary; details stay available to the agent through recall.</p>
    </fieldset>

    <div className="agent-actions"><button type="button" className="agent-save" onClick={save}><Check size={15}/>Save agent settings</button>{saved && <span role="status">Saved.</span>}</div>
  </section>
}
