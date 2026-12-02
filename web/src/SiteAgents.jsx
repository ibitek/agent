import { useEffect, useState } from 'react'
import './agentSettings.css'
import './siteAgents.css'
import { getJSON } from './api.js'
import { ArrowUpRight, Check, Copy, MessageSquare, Plus, RefreshCw, ShieldCheck, Trash2, Warning, X } from './icons.jsx'

const JSON_HEADERS = { 'Content-Type': 'application/json' }
const send = (url, method, body) => getJSON(url, { method, headers: JSON_HEADERS, body: body === undefined ? undefined : JSON.stringify(body) })
const lines = value => value.split(/[\n,]/).map(item => item.trim()).filter(Boolean)
const POLICY = { auto: 'Runs by itself', confirm: 'Visitor confirms', approve: 'Team approves', never: 'Off' }

function toForm(spec) {
  return { ...spec, origins: spec.allowed_origins.join('\n'), actionsText: JSON.stringify(spec.actions, null, 2) }
}

function fromForm(form) {
  const { origins, actionsText, ...spec } = form
  return { ...spec, allowed_origins: lines(origins), actions: JSON.parse(actionsText || '[]') }
}

// Settings > Site agents: Kaelia on other websites and panels, with actions the server checks.
export default function SiteAgents() {
  const [agents, setAgents] = useState(null), [selected, setSelected] = useState(null), [form, setForm] = useState(null)
  const [error, setError] = useState(''), [saved, setSaved] = useState(false), [keys, setKeys] = useState(null), [approvals, setApprovals] = useState([])
  const [secretDraft, setSecretDraft] = useState({}), [conversations, setConversations] = useState([]), [open, setOpen] = useState(null), [reply, setReply] = useState('')

  const load = async (keep) => {
    try {
      const value = await getJSON('/api/site-agents')
      setAgents(value.agents)
      const pick = value.agents.find(agent => agent.id === (keep || selected?.id)) || value.agents[0] || null
      choose(pick)
    } catch (cause) { setError(cause.message) }
    getJSON('/api/site-agents/approvals/pending').then(value => setApprovals(value.approvals)).catch(() => setApprovals([]))
  }
  const choose = agent => {
    setSelected(agent); setForm(agent ? toForm(agent.spec) : null); setSaved(false); setOpen(null)
    if (agent) getJSON(`/api/site-agents/${agent.id}/conversations`).then(value => setConversations(value.conversations)).catch(() => setConversations([]))
  }
  useEffect(() => { load() }, [])

  async function create() {
    setError('')
    try {
      const { spec } = await getJSON('/api/site-agents/template')
      const agent = await send('/api/site-agents', 'POST', { spec: { ...spec, name: 'New agent', allowed_origins: [] } })
      await load(agent.id)
    } catch (cause) { setError(cause.message) }
  }
  async function save() {
    setError(''); setSaved(false)
    let spec
    try { spec = fromForm(form) } catch { setError('Actions are not valid JSON.'); return }
    try { const agent = await send(`/api/site-agents/${selected.id}`, 'PUT', { spec }); setSaved(true); await load(agent.id) } catch (cause) { setError(cause.message) }
  }
  async function remove() {
    if (!window.confirm(`Delete ${selected.spec.name}? The widget stops working on every site.`)) return
    try { await send(`/api/site-agents/${selected.id}`, 'DELETE'); setSelected(null); await load() } catch (cause) { setError(cause.message) }
  }
  async function rotate() {
    if (selected.has_server_key && !window.confirm('Create new keys? The current server key, identity secret and webhook secret stop working now.')) return
    try { setKeys(await send(`/api/site-agents/${selected.id}/keys`, 'POST')); await load(selected.id) } catch (cause) { setError(cause.message) }
  }
  async function saveSecret(name) {
    const value = secretDraft[name]
    if (!value) return
    try { await send(`/api/site-agents/${selected.id}/secrets/${name}`, 'PUT', { value }); setSecretDraft(draft => ({ ...draft, [name]: '' })); await load(selected.id) } catch (cause) { setError(cause.message) }
  }
  async function decide(item, approve) {
    try { await send(`/api/site-agents/${item.agent_id}/conversations/${item.conversation_id}/decide`, 'POST', { pending_id: item.pending.id, approve }) } catch (cause) { setError(cause.message) }
    load(selected?.id)
  }
  async function showConversation(id) {
    try { setOpen(await getJSON(`/api/site-agents/${selected.id}/conversations/${id}`)) } catch (cause) { setError(cause.message) }
  }
  async function sendReply(resume) {
    if (!reply.trim()) return
    try {
      await send(`/api/site-agents/${selected.id}/conversations/${open.id}/messages`, 'POST', { text: reply, author: 'Team', resume_agent: resume })
      setReply(''); await showConversation(open.id)
    } catch (cause) { setError(cause.message) }
  }
  const copy = text => navigator.clipboard?.writeText(text)
  const set = key => event => setForm(value => ({ ...value, [key]: event.target.type === 'checkbox' ? event.target.checked : event.target.value }))
  const setNested = (group, key) => event => setForm(value => ({ ...value, [group]: { ...value[group], [key]: event.target.type === 'checkbox' ? event.target.checked : event.target.value } }))

  if (!agents) return <section className="agent-settings"><p className="agent-muted">{error || 'Loading site agents…'}</p></section>
  let actions = []
  try { actions = JSON.parse(form?.actionsText || '[]') } catch { actions = null }

  return <section className="agent-settings site-agents">
    <div className="agent-intro">
      <span className="settings-eyebrow">Site agents</span>
      <h3>Kaelia on your website or panel.</h3>
      <p>Add one script tag. Kaelia talks with visitors, sees their photos and runs the actions you allow: the server checks every call, asks the visitor to confirm or your team to approve, and logs it. Billed per use at the published commission.</p>
    </div>
    {error && <p className="agent-error" role="alert"><Warning size={15}/>{error}</p>}

    {approvals.length > 0 && <fieldset className="agent-block"><legend>Waiting for your approval</legend>
      {approvals.map(item => <div className="site-approval" key={item.pending.id}>
        <div><strong>{item.pending.preview}</strong><small>{item.identity?.email || item.identity?.sub || 'anonymous'} · “{item.last_message}”</small></div>
        <button className="agent-deny" onClick={() => decide(item, false)}><X size={14}/>Decline</button>
        <button className="agent-allow" onClick={() => decide(item, true)}><Check size={14}/>Approve</button>
      </div>)}
    </fieldset>}

    <div className="site-agent-list" role="list">
      {agents.map(agent => <button role="listitem" key={agent.id} className={`site-agent-chip ${selected?.id === agent.id ? 'is-on' : ''}`} onClick={() => choose(agent)}>
        <strong>{agent.spec.name}</strong><small>{agent.spec.enabled ? `${agent.spec.allowed_origins.length} site${agent.spec.allowed_origins.length === 1 ? '' : 's'}` : 'Off'} · ${agent.spent_today_usd} today</small>
      </button>)}
      <button className="site-agent-chip add" onClick={create}><Plus size={15}/>New agent</button>
    </div>

    {selected && form && <>
      <fieldset className="agent-block"><legend>Agent</legend>
        <div className="site-grid">
          <label>Name<input value={form.name} onChange={set('name')} maxLength={80}/></label>
          <label>Model<input value={form.model} onChange={set('model')} placeholder="auto"/><small>auto = the Site agents role of your routing mode</small></label>
          <label>Budget per conversation (USD)<input type="number" step="0.01" min="0.01" value={form.budget_per_conversation_usd} onChange={set('budget_per_conversation_usd')}/></label>
          <label>Daily budget (USD)<input type="number" step="1" min="1" value={form.daily_budget_usd} onChange={set('daily_budget_usd')}/></label>
        </div>
        <label className="site-wide">Greeting<input value={form.greeting} onChange={set('greeting')} maxLength={300}/></label>
        <label className="site-wide">Instructions<textarea rows={6} value={form.instructions} onChange={set('instructions')} placeholder="Who you are, what you help with, the business's rules."/></label>
        <div className="site-grid">
          <label>Allowed sites<textarea rows={3} value={form.origins} onChange={set('origins')} placeholder="https://shop.example.com"/><small>One origin per line. Other sites cannot use this agent.</small></label>
          <label>Title<input value={form.appearance.title} onChange={setNested('appearance', 'title')}/><small>Colour <input type="color" value={form.appearance.color} onChange={setNested('appearance', 'color')}/></small></label>
        </div>
        <div className="site-checks">
          <label><input type="checkbox" checked={form.enabled} onChange={set('enabled')}/>Agent is on</label>
          <label><input type="checkbox" checked={form.accept_images} onChange={set('accept_images')}/>Visitors can send photos</label>
          <label><input type="checkbox" checked={form.identity.required} onChange={setNested('identity', 'required')}/>Only signed-in visitors</label>
          <label><input type="checkbox" checked={form.handoff.enabled} onChange={setNested('handoff', 'enabled')}/>Hand over to a person</label>
        </div>
        <label className="site-wide">Webhook for handoffs and approvals<input value={form.handoff.webhook_url || ''} onChange={event => setForm(value => ({ ...value, handoff: { ...value.handoff, webhook_url: event.target.value || null } }))} placeholder="https://your-helpdesk.example.com/kaelia"/></label>
      </fieldset>

      <fieldset className="agent-block"><legend>Actions</legend>
        {actions === null ? <p className="agent-error"><Warning size={15}/>Actions are not valid JSON yet.</p> :
          <div className="site-actions">{actions.map(action => <div key={action.name} className="site-action">
            <strong>{action.name}</strong><span className={`site-policy ${action.policy}`}>{POLICY[action.policy] || action.policy}</span>
            <small>{action.effect === 'write' ? 'Changes data' : 'Read only'}{action.limit ? ` · auto up to ${action.limit.auto_max ?? '—'}, max ${action.limit.max ?? '—'}` : ''}</small>
          </div>)}{actions.length === 0 && <p className="agent-muted small">No actions: the agent only answers questions.</p>}</div>}
        <details><summary>Edit actions (JSON)</summary>
          <textarea className="site-json" rows={16} spellCheck={false} value={form.actionsText} onChange={set('actionsText')}/>
          <p className="agent-muted small">Each action is an HTTPS request to your API. Use {'{input.x}'} for values the model fills in, {'{secret.NAME}'} in headers, and <code>bind</code> for values that always come from the signed-in visitor (the model cannot change them). Policies: auto, confirm, approve, never.</p>
        </details>
      </fieldset>

      <fieldset className="agent-block"><legend>Secrets</legend>
        {Object.keys(selected.secrets).length === 0 ? <p className="agent-muted small">No action uses a secret.</p> :
          Object.entries(selected.secrets).map(([name, set_]) => <div className="site-secret" key={name}>
            <code>{name}</code><span className={set_ ? 'ok' : 'missing'}>{set_ ? 'Saved' : 'Missing'}</span>
            <input type="password" autoComplete="off" placeholder={set_ ? 'Replace value' : 'Value'} value={secretDraft[name] || ''} onChange={event => setSecretDraft(draft => ({ ...draft, [name]: event.target.value }))}/>
            <button className="agent-deny" onClick={() => saveSecret(name)}>Save</button>
          </div>)}
        <p className="agent-muted small">Stored encrypted. Kaelia never shows them again or sends them to the model.</p>
      </fieldset>

      <fieldset className="agent-block"><legend>Add to your site</legend>
        <div className="site-snippet"><code>{selected.embed}</code><button className="icon-button" aria-label="Copy embed code" onClick={() => copy(selected.embed)}><Copy size={15}/></button></div>
        <div className="agent-actions">
          <a className="agent-deny" href={`/embed/try.html?agent=${selected.public_key}`} target="_blank" rel="noopener"><MessageSquare size={14}/>Try it <ArrowUpRight size={12}/></a>
          <button className="agent-deny" onClick={rotate}><ShieldCheck size={14}/>{selected.has_server_key ? 'Rotate keys' : 'Create keys'}</button>
        </div>
        <p className="agent-muted small">Keys let your server sign visitors in (identity token), approve actions and reply after a handoff. See docs/SITE_AGENTS.md.</p>
      </fieldset>

      <fieldset className="agent-block"><legend>Conversations</legend>
        {conversations.length === 0 ? <p className="agent-muted small">No conversations yet.</p> :
          <div className="site-conversations">{conversations.map(item => <button key={item.id} onClick={() => showConversation(item.id)} className={open?.id === item.id ? 'is-on' : ''}>
            <span>{item.first_message || '(no message)'}</span><small>{item.status}{item.pending ? ' · waiting' : ''} · {item.identity?.email || 'anonymous'} · ${item.cost_usd}</small>
          </button>)}</div>}
        {open && <div className="site-transcript">
          {open.events.map(event => event.type === 'message'
            ? <p key={event.index} className={`site-line ${event.role}`}><b>{event.role === 'staff' ? event.author : event.role === 'user' ? 'Visitor' : 'Kaelia'}</b>{event.text}</p>
            : <p key={event.index} className="site-line note">{event.type.replace(/_/g, ' ')}{event.action ? `: ${event.action}` : ''}{event.status ? ` (${event.status})` : ''}{event.preview ? ` · ${event.preview}` : ''}</p>)}
          <div className="site-reply"><input value={reply} onChange={event => setReply(event.target.value)} placeholder="Reply as the team…"/>
            <button className="agent-deny" onClick={() => sendReply(false)}>Send</button>
            <button className="agent-deny" onClick={() => sendReply(true)}>Send &amp; give back to Kaelia</button></div>
        </div>}
      </fieldset>

      <div className="agent-actions">
        <button className="agent-save" onClick={save}><Check size={15}/>Save agent</button>
        <button className="agent-deny" onClick={() => load(selected.id)}><RefreshCw size={14}/>Reload</button>
        <button className="agent-deny" onClick={remove}><Trash2 size={14}/>Delete</button>
        {saved && <span>Saved</span>}
      </div>
    </>}

    {keys && <div className="site-keys" role="dialog" aria-label="New keys">
      <h4><ShieldCheck size={16}/>Copy these now</h4>
      <p className="agent-muted small">{keys.note}</p>
      {[['Server key', keys.server_key], ['Identity secret', keys.identity_secret], ['Webhook secret', keys.webhook_secret]].map(([label, value]) =>
        <div className="site-snippet" key={label}><small>{label}</small><code>{value}</code><button className="icon-button" aria-label={`Copy ${label}`} onClick={() => copy(value)}><Copy size={15}/></button></div>)}
      <button className="agent-save" onClick={() => setKeys(null)}>I saved them</button>
    </div>}
  </section>
}

