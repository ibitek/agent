import './motionCode.css'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Braces, Check, Download, ImagePlus, LoaderCircle, Pause, Play, RotateCw, Sparkles, Warning, X } from './icons.jsx'
import { getJSON } from './api.js'
import { imageTypes, readReferenceImage } from './imageAssets.js'
import { MOTION_RATIOS, loadThree, motionPlayerDocument } from './motionRuntime.js'

const IDEAS = [
  { label: '3D logo spin', text: 'A glossy 3D logo mark extruded with bevels, rotating smoothly 360° around its vertical axis on a dark studio background with soft rim light. Seamless loop.' },
  { label: 'Kinetic type', text: 'Kinetic typography: the words "Make it move" appear word by word with springy scale and slide, then settle with a subtle glow.' },
  { label: 'Product reveal', text: 'A cinematic product reveal: camera slowly orbits a floating rounded card while light sweeps across it, then the title fades in.' },
  { label: 'Particles loop', text: 'Thousands of small glowing particles flowing in a calm swirl, colour shifting from teal to violet. Seamless loop.' },
]
const uuid = () => crypto.randomUUID().replaceAll('-', '')
const clock = value => `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, '0')}.${Math.floor((value % 1) * 10)}`

export default function MotionCode({ transfer, onTransfer }) {
  const [prompt, setPrompt] = useState(''), [ratio, setRatio] = useState('16:9'), [reference, setReference] = useState(null)
  const [versions, setVersions] = useState([]), [current, setCurrent] = useState(-1)
  const [status, setStatus] = useState('idle'), [error, setError] = useState(''), [runtimeError, setRuntimeError] = useState('')
  const [player, setPlayer] = useState({ ready: false, playing: false, t: 0, duration: 5, loop: false })
  const [recording, setRecording] = useState(false), [download, setDownload] = useState(null)
  const [showCode, setShowCode] = useState(false), [codeDraft, setCodeDraft] = useState('')
  const frame = useRef(null), booted = useRef(false), pending = useRef(null), repairs = useRef(new Map()), transferSeen = useRef(null)
  const version = versions[current]
  const srcDoc = useMemo(() => motionPlayerDocument(), [])
  const [width, height] = MOTION_RATIOS[version?.ratio || ratio]

  const send = useCallback(message => frame.current?.contentWindow?.postMessage({ target: 'kaelia-motion', ...message }, '*'), [])
  const load = useCallback(async item => {
    setRuntimeError(''); setPlayer(value => ({ ...value, ready: false, playing: false, t: 0 }))
    const [w, h] = MOTION_RATIOS[item.ratio]
    let three = null
    // Only modules that use THREE need the 3D engine (about 750 KB, fetched once).
    if (/\bTHREE\b/.test(item.code)) {
      try { three = await loadThree() } catch (cause) { setRuntimeError(cause.message); return }
    }
    const message = { type: 'load', code: item.code, width: w, height: h, image: item.image || null, three }
    if (booted.current) send(message); else pending.current = message
  }, [send])

  useEffect(() => () => { if (download) URL.revokeObjectURL(download.url) }, [download])

  async function draft({ text, base, fixError }) {
    setStatus(fixError ? 'fixing' : 'drafting'); setError('')
    try {
      const reply = await getJSON('/api/motion/draft', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
        request_id: uuid(), prompt: text, ratio, has_image: Boolean(reference),
        previous_code: base?.code || null, error: fixError || null }) })
      const item = { ...reply, id: uuid(), prompt: text, image: reference, parent: base?.id || null, fixed: Boolean(fixError) }
      setVersions(previous => { const next = [...previous, item].slice(-12); setCurrent(next.length - 1); return next })
      setCodeDraft(item.code); setDownload(null); load(item); setStatus('ready')
    } catch (cause) { setError(cause.message); setStatus(version ? 'ready' : 'idle') }
  }

  // Messages from the sandboxed player.
  useEffect(() => {
    function receive(event) {
      if (event.source !== frame.current?.contentWindow || event.data?.source !== 'kaelia-motion') return
      const data = event.data
      if (data.type === 'booted') { booted.current = true; if (pending.current) { send(pending.current); pending.current = null } }
      else if (data.type === 'ready') { setPlayer({ ready: true, playing: true, t: 0, duration: data.duration, loop: data.loop }); send({ type: 'play', from: 0 }) }
      else if (data.type === 'time') setPlayer(value => ({ ...value, t: data.t, playing: data.playing }))
      else if (data.type === 'recorded') { setRecording(false); setDownload({ url: URL.createObjectURL(data.blob), extension: data.extension }) }
      else if (data.type === 'error') {
        setRecording(false); setRuntimeError(data.message)
        setPlayer(value => ({ ...value, playing: false }))
      }
    }
    addEventListener('message', receive)
    return () => removeEventListener('message', receive)
  }, [send])

  // One automatic repair per version when the code fails in the player.
  useEffect(() => {
    // Only the first draft is repaired automatically; later errors wait for the owner's click.
    if (!runtimeError || !version || status !== 'ready' || version.manual || version.fixed || repairs.current.has(version.id)) return
    repairs.current.set(version.id, 1)
    draft({ text: version.prompt, base: version, fixError: runtimeError })
  }, [runtimeError]) // eslint-disable-line react-hooks/exhaustive-deps

  // Requests sent from the chat composer while the Motion tab is open.
  useEffect(() => {
    if (!transfer?.text || transferSeen.current === transfer.id) return
    transferSeen.current = transfer.id
    setPrompt(transfer.text)
    if (transfer.frame) setReference(transfer.frame)
    onTransfer?.(transfer)
    if (status !== 'drafting' && status !== 'fixing') draft({ text: transfer.text, base: version && transfer.revise ? version : null })
  }, [transfer]) // eslint-disable-line react-hooks/exhaustive-deps

  async function attach(event) {
    const file = event.target.files?.[0]; event.target.value = ''
    if (!file) return
    try { setReference(await readReferenceImage(file)) } catch (cause) { setError(cause.message) }
  }
  function applyCode() {
    const item = { ...version, id: uuid(), code: codeDraft, manual: true, title: version.title + ' (edited)' }
    setVersions(previous => { const next = [...previous, item].slice(-12); setCurrent(next.length - 1); return next })
    load(item)
  }
  const busy = status === 'drafting' || status === 'fixing'
  const canRevise = Boolean(version) && prompt.trim().length > 2

  return <section className="motion-code" aria-label="AI motion">
    <div className="motion-code-side">
      <label className="motion-prompt">
        <span>Describe the animation</span>
        <textarea rows={5} maxLength={3500} value={prompt} disabled={busy} placeholder="e.g. A 3D logo rotating smoothly around its own axis, studio lighting, seamless loop"
          onChange={event => setPrompt(event.target.value)}
          onKeyDown={event => { if (event.key === 'Enter' && (event.metaKey || event.ctrlKey) && prompt.trim().length > 2) draft({ text: prompt.trim() }) }}/>
      </label>
      <div className="motion-ideas">{IDEAS.map(idea => <button key={idea.label} type="button" disabled={busy} onClick={() => setPrompt(idea.text)}>{idea.label}</button>)}</div>
      <div className="motion-options">
        <label>Format<select value={ratio} disabled={busy} onChange={event => setRatio(event.target.value)}>{Object.keys(MOTION_RATIOS).map(item => <option key={item}>{item}</option>)}</select></label>
        <label className="motion-ref">{reference ? <><img src={reference} alt="Reference"/><button type="button" aria-label="Remove reference" onClick={() => setReference(null)}><X size={12}/></button></> : <><ImagePlus size={15}/>Reference image</>}
          {!reference && <input type="file" accept={imageTypes.join(',')} hidden onChange={attach}/>}</label>
      </div>
      <div className="motion-actions">
        <button type="button" className="motion-primary" disabled={busy || prompt.trim().length < 3} onClick={() => draft({ text: prompt.trim() })}>
          {busy ? <><LoaderCircle className="spin" size={15}/>{status === 'fixing' ? 'Fixing an error…' : 'Writing motion code…'}</> : <><Sparkles size={15}/>{version ? 'New animation' : 'Generate'}</>}
        </button>
        {version && <button type="button" disabled={busy || !canRevise} onClick={() => draft({ text: prompt.trim(), base: version })}><RotateCw size={14}/>Revise this one</button>}
      </div>
      {error && <p className="motion-error" role="alert"><Warning size={13}/>{error}</p>}
      {versions.length > 0 && <div className="motion-versions">
        <span>Versions</span>
        <ol>{versions.map((item, index) => <li key={item.id}><button type="button" aria-current={index === current} disabled={busy} onClick={() => { setCurrent(index); setCodeDraft(item.code); setDownload(null); load(item) }}>
          <b>{item.title}</b><small>{item.manual ? 'Edited by you' : item.fixed ? 'Auto-fixed' : item.model}{item.cost_usd ? ` · $${Number(item.cost_usd).toFixed(4)}` : ''}</small>
        </button></li>).reverse()}</ol>
      </div>}
      <p className="motion-note">Kaelia writes the animation as code and your browser renders it, so previews and video exports cost nothing beyond the drafting call.</p>
    </div>

    <div className="motion-code-main">
      <div className="motion-stage" style={{ aspectRatio: `${width} / ${height}` }}>
        <iframe ref={frame} title="Motion preview" sandbox="allow-scripts" srcDoc={srcDoc}/>
        {!version && !busy && <div className="motion-empty"><Sparkles size={22}/><strong>Describe a motion and press Generate</strong><span>2D or real 3D, loops, typography, product shots.</span></div>}
        {busy && <div className="motion-busy"><LoaderCircle className="spin" size={20}/>{status === 'fixing' ? 'The first version hit an error. Kaelia is fixing it…' : 'Kaelia is writing your animation…'}</div>}
      </div>
      {version && <div className="motion-transport">
        <button type="button" aria-label={player.playing ? 'Pause' : 'Play'} disabled={!player.ready || recording}
          onClick={() => send(player.playing ? { type: 'pause' } : { type: 'play', from: player.t >= player.duration ? 0 : undefined })}>{player.playing ? <Pause size={15}/> : <Play size={15}/>}</button>
        <input type="range" aria-label="Timeline" min={0} max={player.duration} step={0.01} value={Math.min(player.t, player.duration)} disabled={!player.ready || recording}
          onChange={event => send({ type: 'seek', t: Number(event.target.value) })}/>
        <output>{clock(player.t)} / {clock(player.duration)}{player.loop ? ' · loop' : ''}</output>
        <button type="button" className="motion-record" disabled={!player.ready || recording} onClick={() => { setDownload(null); setRecording(true); send({ type: 'record' }) }}>
          {recording ? <><LoaderCircle className="spin" size={14}/>Recording…</> : <><Download size={14}/>Export video</>}</button>
        {download && <a className="motion-download" href={download.url} download={`kaelia-motion.${download.extension}`}><Check size={14}/>Download .{download.extension}</a>}
      </div>}
      {runtimeError && <div className="motion-runtime-error" role="alert"><Warning size={14}/><div><b>The animation stopped with an error.</b><pre>{runtimeError}</pre>
        {version && !busy && <button type="button" onClick={() => draft({ text: version.prompt, base: version, fixError: runtimeError })}><RotateCw size={13}/>Ask Kaelia to fix it</button>}</div></div>}
      {version && <div className="motion-meta">
        <div><strong>{version.title}</strong><span>{version.summary}</span></div>
        <small>{version.model} · {version.route}{version.cost_usd ? ` · drafting $${Number(version.cost_usd).toFixed(4)}` : ''}</small>
      </div>}
      {version && <details className="motion-source" open={showCode} onToggle={event => setShowCode(event.currentTarget.open)}>
        <summary><Braces size={14}/>Animation code</summary>
        <textarea spellCheck={false} value={codeDraft} onChange={event => setCodeDraft(event.target.value)}/>
        <div><button type="button" disabled={codeDraft === version.code} onClick={applyCode}>Run edited code</button>
          <button type="button" onClick={() => { const url = URL.createObjectURL(new Blob([codeDraft], { type: 'text/javascript' })); const link = document.createElement('a'); link.href = url; link.download = 'kaelia-motion.js'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000) }}>Download code</button></div>
      </details>}
    </div>
  </section>
}
