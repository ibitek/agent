import { useEffect, useState } from 'react'
import { Check, LoaderCircle } from './icons.jsx'
import { getJSON } from './api.js'

const LIMIT = 6000

// Durable notes Kaelia Agent reads on every run of a project; the agent may append lines starting with "- ".
export default function ProjectMemory() {
  const [projects, setProjects] = useState(null), [selected, setSelected] = useState(''), [text, setText] = useState(''), [saved, setSaved] = useState('')
  const [meta, setMeta] = useState(null), [state, setState] = useState('idle'), [error, setError] = useState('')
  useEffect(() => { getJSON('/api/projects').then(value => { setProjects(value.items); if (value.items[0]) setSelected(value.items[0].id) }).catch(cause => setError(cause.message)) }, [])
  useEffect(() => {
    if (!selected) return
    setState('loading'); setError('')
    getJSON(`/api/projects/${selected}/memory`).then(value => { setText(value.text); setSaved(value.text); setMeta(value); setState('idle') })
      .catch(cause => { setError(cause.message); setState('idle') })
  }, [selected])
  async function save() {
    setState('saving'); setError('')
    try {
      const value = await getJSON(`/api/projects/${selected}/memory`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) })
      setSaved(value.text); setMeta(value); setState('saved'); setTimeout(() => setState('idle'), 1500)
    } catch (cause) { setError(cause.message); setState('idle') }
  }
  if (projects && !projects.length) return <p className="routing-note">Project memory appears once you have a saved project.</p>
  return <div className="project-memory">
    <div className="memory-head">
      <select aria-label="Project" value={selected} onChange={event => setSelected(event.target.value)} disabled={!projects}>
        {(projects || []).map(project => <option key={project.id} value={project.id}>{project.title || project.id.slice(0, 8)}</option>)}
      </select>
      <small>{meta?.updated_at ? `Updated ${new Date(meta.updated_at * 1000).toLocaleString()} by ${meta.updated_by === 'agent' ? 'Kaelia' : 'you'}` : 'Nothing saved yet'}</small>
    </div>
    <textarea value={text} maxLength={LIMIT} disabled={state === 'loading'} spellCheck={false} onChange={event => setText(event.target.value)}
      placeholder={'Stack: React 19 + Vite, Tailwind\nConventions: components in src/components, named exports\nDecisions: dark theme first, no external APIs'}/>
    <div className="memory-actions">
      <small>{text.length.toLocaleString()} / {LIMIT.toLocaleString()} · Kaelia Agent reads this on every run and may add lines that start with “- ”.</small>
      <button type="button" disabled={text === saved || state === 'saving'} onClick={save}>{state === 'saving' ? <><LoaderCircle className="spin" size={13}/>Saving</> : state === 'saved' ? <><Check size={13}/>Saved</> : 'Save memory'}</button>
    </div>
    {error && <p className="field-error" role="alert">{error}</p>}
  </div>
}
