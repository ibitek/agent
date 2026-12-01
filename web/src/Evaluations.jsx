import { useCallback, useEffect, useRef, useState } from 'react'
import { Check, LoaderCircle, Play, Warning, X } from './icons.jsx'
import { getJSON } from './api.js'

const money = value => value == null ? '—' : `$${Number(value).toFixed(Number(value) < 1 ? 3 : 2)}`
const seconds = value => value == null ? '—' : value >= 60 ? `${Math.floor(value / 60)}m ${value % 60}s` : `${value}s`
const json = body => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

function Summary({ run }) {
  const s = run.summary
  return <div className="eval-summary">
    <div><span>Score</span><b>{s.score == null ? '—' : `${s.score}/10`}</b></div>
    <div><span>Succeeded</span><b>{s.success_rate == null ? '—' : `${Math.round(s.success_rate * 100)}%`}</b></div>
    <div><span>Avg cost</span><b>{money(s.avg_cost_usd)}</b></div>
    <div><span>Avg time</span><b>{seconds(s.avg_duration_s)}</b></div>
  </div>
}

// Same task suite for Codex and Kaelia Agent; scores also rate models in the Coding role.
export default function Evaluations() {
  const [data, setData] = useState(null), [builder, setBuilder] = useState('agent'), [cases, setCases] = useState('quick')
  const [budget, setBudget] = useState('1'), [pending, setPending] = useState(null), [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const timer = useRef(null)
  const load = useCallback(() => getJSON('/api/evals').then(setData).catch(cause => setError(cause.message)), [])
  useEffect(() => { load() }, [load])
  const running = data?.runs.find(run => run.status === 'running')
  // The open page drives a running evaluation forward, one case at a time.
  useEffect(() => {
    if (!running) return
    let stopped = false
    async function step() {
      try { const run = await getJSON(`/api/evals/${running.id}/advance`, json({})); setData(value => value && { ...value, runs: value.runs.map(item => item.id === run.id ? run : item) }) }
      catch (cause) { setError(cause.message) }
      if (!stopped) timer.current = setTimeout(step, 5000)
    }
    timer.current = setTimeout(step, 1500)
    return () => { stopped = true; clearTimeout(timer.current) }
  }, [running?.id])
  async function start(confirm) {
    setBusy(true); setError('')
    try {
      const reply = await getJSON('/api/evals', json({ builder, cases, budget_per_case_usd: Number(budget), confirm }))
      if (reply.confirm_required) setPending(reply)
      else { setPending(null); await load() }
    } catch (cause) { setError(cause.message) } finally { setBusy(false) }
  }
  async function stop(id) { try { await getJSON(`/api/evals/${id}/stop`, json({})); await load() } catch (cause) { setError(cause.message) } }
  if (!data) return <section className="routing-panel"><p className="routing-loading">{error || <><LoaderCircle className="spin" size={15}/> Loading evaluations…</>}</p></section>
  const quick = data.suite.filter(item => item.quick).length
  const latest = kind => data.runs.find(run => run.builder === kind && run.status !== 'running' && run.summary.cases_done)
  return <section className="routing-panel evaluations">
    <div className="routing-intro"><div><span className="settings-eyebrow">Evaluations</span><h3>Measure, then decide.</h3>
      <p>Run the same real tasks with Codex and Kaelia Agent. Each task is scored by automatic checks on the saved files, with its cost and time. Agent scores become the model's Coding rating on its card.</p></div></div>
    {error && <p className="routing-alert" role="alert"><Warning size={14}/>{error}</p>}
    {(latest('codex') || latest('agent')) && <div className="eval-compare">
      {['codex', 'agent'].map(kind => { const run = latest(kind)
        return <article key={kind}><strong>{kind === 'codex' ? 'Codex' : 'Kaelia Agent'}</strong>{run ? <><small>{run.model} · {new Date(run.created_at * 1000).toLocaleDateString()}</small><Summary run={run}/></> : <small>No finished run yet</small>}</article> })}
    </div>}
    <h4>New evaluation</h4>
    <div className="eval-form">
      <div className="motion-engine-switch" role="group" aria-label="Builder">
        <button type="button" aria-pressed={builder === 'agent'} onClick={() => setBuilder('agent')}>Kaelia Agent</button>
        <button type="button" aria-pressed={builder === 'codex'} onClick={() => setBuilder('codex')}>Codex</button>
      </div>
      <label>Tasks<select value={cases} onChange={event => setCases(event.target.value)}><option value="quick">Quick set ({quick})</option><option value="all">Full suite ({data.suite.length})</option></select></label>
      <label>Budget per task<span className="money-input"><b>$</b><input inputMode="decimal" value={budget} onChange={event => setBudget(event.target.value)}/></span></label>
      <button type="button" className="eval-start" disabled={busy || Boolean(running) || !(Number(budget) > 0)} onClick={() => start(false)}><Play size={14}/>Start</button>
    </div>
    {builder === 'agent' && <p className="routing-note">Kaelia Agent uses the Coding role model of your current mode. Change it in Modes &amp; limits to evaluate another model.</p>}
    {pending && <div className="eval-confirm" role="alertdialog" aria-label="Confirm evaluation cost">
      <p><b>{pending.cases} real tasks, at most ${Number(pending.max_total_usd).toFixed(2)}.</b> {pending.note} Keep this page open: it starts each task when the previous one ends.</p>
      <div><button type="button" onClick={() => start(true)} disabled={busy}><Check size={13}/>Run it</button><button type="button" onClick={() => setPending(null)}><X size={13}/>Cancel</button></div>
    </div>}
    <h4>Runs</h4>
    {!data.runs.length && <p className="routing-note">No evaluations yet.</p>}
    {data.runs.map(run => <details key={run.id} className="eval-run" open={run.status === 'running' || run === data.runs[0]}>
      <summary><span className={`eval-status is-${run.status}`}>{run.status === 'running' ? <LoaderCircle className="spin" size={12}/> : null}{run.status}</span>
        <strong>{run.builder === 'codex' ? 'Codex' : 'Kaelia Agent'}</strong><small>{run.model} · {run.summary.cases_done}/{run.summary.cases_total} · {money(run.summary.cost_usd)} of max {money(run.max_total_usd)}</small>
        {run.status === 'running' && <button type="button" onClick={event => { event.preventDefault(); stop(run.id) }}>Stop after current</button>}</summary>
      <Summary run={run}/>
      <table className="eval-table"><thead><tr><th>Task</th><th>Score</th><th>Cost</th><th>Time</th><th>Result</th></tr></thead><tbody>
        {run.cases.map(entry => <tr key={entry.case_id}>
          <td><b>{entry.title}</b><small>{entry.category}</small></td>
          <td>{entry.score == null ? (entry.status === 'running' ? <LoaderCircle className="spin" size={13}/> : '—') : `${entry.score}/10`}</td>
          <td>{money(entry.cost_usd)}</td><td>{seconds(entry.duration_s)}</td>
          <td>{entry.checks?.length ? <details className="eval-checks"><summary>{entry.checks.filter(item => item.passed).length}/{entry.checks.length} checks{entry.verification ? ` · ${entry.verification}` : ''}</summary>
            <ul>{entry.checks.map(item => <li key={item.name} className={item.passed ? 'ok' : 'no'}>{item.passed ? <Check size={13} aria-label="Passed"/> : <X size={13} aria-label="Failed"/>} {item.name}</li>)}</ul>{entry.reason && <small>{entry.reason}</small>}</details> : <small>{entry.status}</small>}</td>
        </tr>)}
      </tbody></table>
    </details>)}
  </section>
}
