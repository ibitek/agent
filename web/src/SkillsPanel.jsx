import { useEffect, useMemo, useState } from 'react'
import './skills.css'
import { getJSON } from './api.js'
import { Braces, Check, Clock3, Copy, Eye, Film, Hammer, MessageSquare, Pencil, Plus, Search, ShieldCheck, Sparkles, Trash2, X } from './icons.jsx'

const CATEGORY = {
  motion: ['Motion design', Sparkles], design: ['Design', Eye], build: ['Building', Hammer], video: ['Video', Film],
  writing: ['Writing', Pencil], support: ['Support', ShieldCheck], other: ['Other', Braces],
}
const EMPTY = { name: '', title: '', description: '', category: 'other', body: '' }
const json = body => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

// Settings > Skills: System skills (read-only, can be turned off or duplicated) and this workspace's own skills.
export default function SkillsPanel({ draft, onDraftUsed }) {
  const [list, setList] = useState(null), [error, setError] = useState(''), [query, setQuery] = useState(''), [category, setCategory] = useState('all')
  const [open, setOpen] = useState(null) // { source, item } | { source: 'new', item }
  const refresh = () => getJSON('/api/skills').then(setList).catch(cause => setError(cause.message))
  useEffect(() => { refresh() }, [])
  // Kaelia's save_skill tool opens a prefilled draft; nothing is saved until the owner presses Save.
  useEffect(() => { if (draft) { setOpen({ source: 'new', item: { ...EMPTY, ...draft } }); onDraftUsed?.() } }, [draft]) // eslint-disable-line react-hooks/exhaustive-deps

  async function show(source, name) {
    setError('')
    try { setOpen({ source, item: await getJSON(`/api/skills/${source}/${name}`) }) } catch (cause) { setError(cause.message) }
  }
  async function toggle(source, item) {
    try { await getJSON(`/api/skills/${source}/${item.name}/toggle`, json({ enabled: !item.enabled })); refresh() } catch (cause) { setError(cause.message) }
  }
  const filter = items => (items || []).filter(item => (category === 'all' || item.category === category)
    && (!query || `${item.title} ${item.name} ${item.description}`.toLowerCase().includes(query.toLowerCase())))
  const counts = useMemo(() => ({ system: list?.system.filter(item => item.enabled).length || 0, mine: list?.mine.length || 0 }), [list])

  if (open) return <SkillEditor key={open.item.name + open.source} open={open} onClose={() => setOpen(null)} onChanged={next => { refresh(); next ? setOpen(next) : setOpen(null) }}/>
  return <section className="skills-panel" aria-label="Skills">
    <div className="skills-intro">
      <div><span className="settings-eyebrow">Skills library</span><h3>Teach Kaelia how you work.</h3>
        <p>Kaelia reads only the names and descriptions, and opens a skill when it fits the request. System skills ship with Kaelia; your own skills stay in this workspace.</p></div>
      <button type="button" className="skills-new" onClick={() => setOpen({ source: 'new', item: EMPTY })}><Plus size={15}/>New skill</button>
    </div>
    {error && <p className="skills-error" role="alert">{error}</p>}
    <div className="skills-tools">
      <label className="skills-search"><Search size={15}/><input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search skills" aria-label="Search skills"/></label>
      <div className="skills-chips" role="group" aria-label="Category">
        <button type="button" aria-pressed={category === 'all'} onClick={() => setCategory('all')}>All</button>
        {Object.entries(CATEGORY).map(([id, [label, Icon]]) => <button key={id} type="button" aria-pressed={category === id} onClick={() => setCategory(id)}><Icon size={14}/>{label}</button>)}
      </div>
    </div>
    {!list ? <p className="skills-muted">Loading skills…</p> : <>
      <SkillGroup title="My skills" note={`${counts.mine} in this workspace`} items={filter(list.mine)} source="mine" onOpen={show} onToggle={toggle}
        empty="No skills of your own yet. Create one, duplicate a system skill, or ask Kaelia to save a way of working as a skill."/>
      <SkillGroup title="System skills" note={`${counts.system} of ${list.system.length} on`} items={filter(list.system)} source="system" onOpen={show} onToggle={toggle} empty="No system skill matches."/>
    </>}
  </section>
}

function SkillGroup({ title, note, items, source, onOpen, onToggle, empty }) {
  return <div className="skills-group"><header><h4>{title}</h4><span>{note}</span></header>
    {items.length === 0 ? <p className="skills-muted">{empty}</p> : <ul className="skills-grid">{items.map(item => {
      const [label, Icon] = CATEGORY[item.category] || CATEGORY.other
      return <li key={item.name} className={`skill-card ${item.enabled ? '' : 'is-off'}`}>
        <button type="button" className="skill-open" onClick={() => onOpen(source, item.name)}>
          <span className="skill-icon"><Icon size={18}/></span>
          <span className="skill-text"><strong>{item.title}</strong><small>{item.description}</small><em>{label} · v{item.version}</em></span>
        </button>
        <label className="skill-switch" title={item.enabled ? 'Kaelia can use this skill' : 'Turned off'}>
          <input type="checkbox" checked={item.enabled} onChange={() => onToggle(source, item)} aria-label={`${item.enabled ? 'Turn off' : 'Turn on'} ${item.title}`}/><span aria-hidden="true"/>
        </label>
      </li>
    })}</ul>}
  </div>
}

function SkillEditor({ open, onClose, onChanged }) {
  const { source, item } = open
  const editable = source !== 'system'
  const [form, setForm] = useState({ name: item.name, title: item.title, description: item.description, category: item.category, body: item.body })
  const [preview, setPreview] = useState(!editable), [busy, setBusy] = useState(false), [error, setError] = useState('')
  const set = key => event => setForm(value => ({ ...value, [key]: event.target.value }))
  const dirty = editable && ['title', 'description', 'category', 'body', 'name'].some(key => form[key] !== item[key])
  const [label, Icon] = CATEGORY[form.category] || CATEGORY.other

  async function run(action) {
    setBusy(true); setError('')
    try { await action() } catch (cause) { setError(cause.message) } finally { setBusy(false) }
  }
  const save = () => run(async () => {
    const saved = source === 'new'
      ? await getJSON('/api/skills/mine', json(form))
      : await getJSON(`/api/skills/mine/${item.name}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(form) })
    onChanged({ source: 'mine', item: saved })
  })
  const duplicate = () => run(async () => onChanged({ source: 'mine', item: await getJSON(`/api/skills/system/${item.name}/duplicate`, { method: 'POST' }) }))
  const restore = version => run(async () => onChanged({ source: 'mine', item: await getJSON(`/api/skills/mine/${item.name}/restore/${version}`, { method: 'POST' }) }))
  const remove = () => { if (confirm(`Delete the skill “${item.title}”? Its version history is deleted too.`)) run(async () => { await getJSON(`/api/skills/mine/${item.name}`, { method: 'DELETE' }); onChanged(null) }) }

  return <section className="skills-panel skill-editor" aria-label={editable ? 'Edit skill' : 'System skill'}>
    <header className="skill-editor-head">
      <span className="skill-icon large"><Icon size={22}/></span>
      <div><span className="settings-eyebrow">{source === 'system' ? 'System skill · read-only' : source === 'new' ? 'New skill' : `My skill · version ${item.version}`}</span>
        <h3>{form.title || 'Untitled skill'}</h3><p className="skills-muted">{label}{item.name && ` · ${item.name}`}</p></div>
      <button type="button" className="icon-button" onClick={onClose} aria-label="Back to all skills"><X size={18}/></button>
    </header>
    {error && <p className="skills-error" role="alert">{error}</p>}
    {editable && <div className="skill-form">
      <label>Title<input value={form.title} maxLength={80} onChange={set('title')}/></label>
      <label>Name<input value={form.name} maxLength={48} onChange={set('name')} disabled={source !== 'new'} placeholder="brand-voice" pattern="[a-z0-9][a-z0-9-]{1,47}"/>
        <small>Lowercase letters, digits and hyphens. It cannot change later.</small></label>
      <label className="wide">When to use it<input value={form.description} maxLength={300} onChange={set('description')} placeholder="One sentence Kaelia reads to decide whether this skill fits"/></label>
      <label>Category<select value={form.category} onChange={set('category')}>{Object.entries(CATEGORY).map(([id, [text]]) => <option key={id} value={id}>{text}</option>)}</select></label>
    </div>}
    {!editable && <p className="skill-description">{item.description}</p>}
    <div className="skill-body-head"><span>Instructions</span>
      {editable && <div className="skills-chips" role="group" aria-label="View"><button type="button" aria-pressed={!preview} onClick={() => setPreview(false)}><Pencil size={14}/>Write</button><button type="button" aria-pressed={preview} onClick={() => setPreview(true)}><Eye size={14}/>Preview</button></div>}</div>
    {preview ? <div className="skill-preview"><SkillMarkdown text={form.body}/></div>
      : <textarea className="skill-body" value={form.body} onChange={set('body')} maxLength={12000} rows={16} spellCheck placeholder={'# Steps\n1. …\n\n## Rules\n- …'}/>}
    {editable && <p className="skills-muted small">{form.body.length.toLocaleString()} / 12,000 characters. Your skills guide style and steps; they cannot change Kaelia’s safety rules or limits.</p>}
    <div className="skill-actions">
      {source === 'system' && <button type="button" className="skills-new" disabled={busy} onClick={duplicate}><Copy size={15}/>Duplicate and edit</button>}
      {editable && <button type="button" className="skills-new" disabled={busy || !dirty || form.title.length < 2 || form.description.length < 10 || form.body.length < 20} onClick={save}><Check size={15}/>{source === 'new' ? 'Save skill' : 'Save new version'}</button>}
      {source === 'mine' && <button type="button" className="skills-danger" disabled={busy} onClick={remove}><Trash2 size={15}/>Delete</button>}
    </div>
    {source === 'mine' && item.history?.length > 0 && <div className="skill-history"><h4><Clock3 size={15}/>Earlier versions</h4><ul>{[...item.history].reverse().map(entry =>
      <li key={entry.version}><span>Version {entry.version}<small>{new Date(entry.saved_at * 1000).toLocaleString()}</small></span><button type="button" disabled={busy} onClick={() => restore(entry.version)}>Restore</button></li>)}</ul></div>}
    {source !== 'system' && <p className="skills-muted small"><MessageSquare size={13}/> Tip: ask Kaelia “save this as a skill” at the end of a conversation to get a draft here.</p>}
  </section>
}

// A small Markdown view for skills: headings, lists, tables, code blocks, **bold** and `code`. Built from
// React elements (no HTML injection), so a user's skill can never run markup in the page.
function inline(text, keyBase) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, index) => part.startsWith('**') && part.endsWith('**') && part.length > 4
    ? <strong key={keyBase + index}>{part.slice(2, -2)}</strong>
    : part.startsWith('`') && part.endsWith('`') && part.length > 2 ? <code key={keyBase + index}>{part.slice(1, -1)}</code> : part)
}

export function SkillMarkdown({ text = '' }) {
  const lines = text.replace(/\r\n/g, '\n').split('\n'), blocks = []
  for (let i = 0; i < lines.length;) {
    const line = lines[i]
    if (line.startsWith('```')) {
      const code = []; i++
      while (i < lines.length && !lines[i].startsWith('```')) code.push(lines[i++])
      i++; blocks.push(<pre key={i}><code>{code.join('\n')}</code></pre>)
    } else if (/^#{1,4} /.test(line)) {
      const level = line.match(/^#+/)[0].length, Tag = `h${Math.min(6, level + 2)}`
      blocks.push(<Tag key={i}>{inline(line.replace(/^#+ /, ''), i)}</Tag>); i++
    } else if (line.startsWith('|')) {
      const rows = []
      while (i < lines.length && lines[i].startsWith('|')) { if (!/^\|[\s:|-]+\|?$/.test(lines[i])) rows.push(lines[i].replace(/^\||\|$/g, '').split('|').map(cell => cell.trim())); i++ }
      const [head, ...body] = rows
      if (!head) continue
      blocks.push(<table key={i}><thead><tr>{head.map((cell, c) => <th key={c}>{inline(cell, c)}</th>)}</tr></thead>
        <tbody>{body.map((row, r) => <tr key={r}>{row.map((cell, c) => <td key={c}>{inline(cell, c)}</td>)}</tr>)}</tbody></table>)
    } else if (/^\s*([-*]|\d+\.) /.test(line)) {
      const ordered = /^\s*\d+\. /.test(line), items = []
      while (i < lines.length && /^\s*([-*]|\d+\.) /.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*]|\d+\.) /, ''))
      const List = ordered ? 'ol' : 'ul'
      blocks.push(<List key={i}>{items.map((item, n) => <li key={n}>{inline(item, n)}</li>)}</List>)
    } else if (line.trim()) {
      const para = []
      while (i < lines.length && lines[i].trim() && !/^(#{1,4} |```|\||\s*([-*]|\d+\.) )/.test(lines[i])) para.push(lines[i++])
      blocks.push(<p key={i}>{inline(para.join(' '), i)}</p>)
    } else i++
  }
  return <div className="skill-markdown">{blocks}</div>
}
