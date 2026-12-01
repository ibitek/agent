import './motionCode.css'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Braces, Check, Download, ImagePlus, LoaderCircle, Pause, Play, RotateCw, Sparkles, Warning, X } from './icons.jsx'
import { getJSON } from './api.js'
import { imageTypes, readReferenceImage } from './imageAssets.js'
import KaeliaMark from './KaeliaMark.jsx'
import { MOTION_RATIOS, loadThree, motionPlayerDocument } from './motionRuntime.js'
import { REMOTION_LICENSE, compositionPlayerDocument, loadRemotion } from './compositionRuntime.js'

const IDEAS = [
  { label: '3D logo spin', text: 'A glossy 3D logo mark extruded with bevels, rotating smoothly 360° around its vertical axis on a dark studio background with soft rim light. Seamless loop.' },
  { label: 'Kinetic type', text: 'Kinetic typography: the words "Make it move" appear word by word with springy scale and slide, then settle with a subtle glow.' },
  { label: 'Product reveal', text: 'A cinematic product reveal: camera slowly orbits a floating rounded card while light sweeps across it, then the title fades in.' },
  { label: 'Particles loop', text: 'Thousands of small glowing particles flowing in a calm swirl, colour shifting from teal to violet. Seamless loop.' },
]
const uuid = () => crypto.randomUUID().replaceAll('-', '')
// The Kaelia mark as a PNG reference, so vision models can trace the real logo instead of guessing.
// An SVG reference keeps its exact vector (the model extrudes it with THREE.SVGLoader) plus a PNG the model can see.
async function svgReference(svg) {
  if (svg.length > 20000) throw new Error('Use an SVG up to 20 KB.')
  const picture = new Image()
  picture.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg)
  await picture.decode()
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 768
  canvas.getContext('2d').drawImage(picture, 0, 0, 768, 768)
  return { url: canvas.toDataURL('image/png'), svg }
}
async function kaeliaLogoReference() {
  const response = await fetch('/kaelia.svg')
  if (!response.ok) throw new Error('The Kaelia logo could not be loaded.')
  return svgReference(await response.text())
}
// Motion versions saved in the chat conversation (newest last).
export function savedMotionVersions(messages) {
  return (messages || []).filter(item => item.role === 'assistant' && item.motion?.code)
    .map(item => ({ ...item.motion, id: item.id, image: null })).slice(-12)
}
const ENGINES = { auto: 'Auto (Kaelia picks)', canvas: 'Canvas & 3D', remotion: 'Composition (Remotion)' }
const engineOf = item => item?.engine === 'remotion' ? 'remotion' : 'canvas'
const clock = value => `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, '0')}.${Math.floor((value % 1) * 10)}`

export default function MotionCode({ transfer, onTransfer, conversationId, saved, onSaved }) {
  const [prompt, setPrompt] = useState(''), [ratio, setRatio] = useState('16:9'), [reference, setReference] = useState(null), [vector, setVector] = useState(null)
  const [versions, setVersions] = useState([]), [current, setCurrent] = useState(-1)
  const [status, setStatus] = useState('idle'), [error, setError] = useState(''), [runtimeError, setRuntimeError] = useState('')
  const [player, setPlayer] = useState({ ready: false, playing: false, t: 0, duration: 5, loop: false })
  const [recording, setRecording] = useState(false), [download, setDownload] = useState(null)
  const [showCode, setShowCode] = useState(false), [codeDraft, setCodeDraft] = useState('')
  const [engineChoice, setEngineChoice] = useState('auto'), [playerEngine, setPlayerEngine] = useState('canvas'), [exportProgress, setExportProgress] = useState(null)
  const playerEngineRef = useRef('canvas')
  const frame = useRef(null), booted = useRef(false), pending = useRef(null), repairs = useRef(new Map()), transferSeen = useRef(null), ownConversation = useRef(null)
  const version = versions[current]
  const srcDoc = useMemo(() => playerEngine === 'remotion' ? compositionPlayerDocument() : motionPlayerDocument(), [playerEngine])
  const [width, height] = MOTION_RATIOS[version?.ratio || ratio]

  const send = useCallback(message => frame.current?.contentWindow?.postMessage({ target: 'kaelia-motion', ...message }, '*'), [])
  const load = useCallback(async item => {
    setRuntimeError(''); setPlayer(value => ({ ...value, ready: false, playing: false, t: 0 }))
    const [w, h] = MOTION_RATIOS[item.ratio]
    const engine = engineOf(item)
    let three = null, bundle = null
    try {
      // Only modules that use THREE need the 3D engine (about 750 KB); compositions need Remotion (fetched once).
      if (engine === 'remotion') bundle = await loadRemotion()
      else if (/\bTHREE\b/.test(item.code)) three = await loadThree()
    } catch (cause) { setRuntimeError(cause.message); return }
    const message = { type: 'load', code: item.code, width: w, height: h, image: item.image || null, svg: item.svg || null, three, bundle }
    if (engine !== playerEngineRef.current) {
      // Another engine needs its own player document: the new iframe boots and then receives this load.
      playerEngineRef.current = engine; booted.current = false; pending.current = message; setPlayerEngine(engine)
      return
    }
    if (booted.current) send(message); else pending.current = message
  }, [send])

  useEffect(() => () => { if (download) URL.revokeObjectURL(download.url) }, [download])

  // Opening another conversation restores the versions saved in it; a conversation this studio just started keeps its state.
  useEffect(() => {
    if (conversationId && conversationId === ownConversation.current) return
    ownConversation.current = conversationId || null
    const restored = savedMotionVersions(saved)
    setVersions(restored); setCurrent(restored.length - 1); setRuntimeError(''); setError(''); setDownload(null)
    setCodeDraft(restored.at(-1)?.code || ''); setPrompt('')
    if (restored.length) load(restored.at(-1))
  }, [conversationId]) // eslint-disable-line react-hooks/exhaustive-deps

  async function draft({ text, base, fixError, image, svg, fromChat = false }) {
    const picture = image !== undefined ? image : reference
    const outline = svg !== undefined ? svg : image !== undefined ? null : vector || base?.svg || null
    setStatus(fixError ? 'fixing' : 'drafting'); setError('')
    try {
      const request_id = uuid()
      const reply = await getJSON('/api/motion/draft', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
        request_id, prompt: text, ratio: base?.ratio || ratio, has_image: Boolean(picture), images: picture ? [picture] : [], svg: outline, from_chat: fromChat,
        previous_code: base?.code || null, original_prompt: base?.prompt || null, error: fixError || null,
        engine: base ? engineOf(base) : engineChoice,
        conversation_id: ownConversation.current || conversationId || null }) })
      // A version remembers the request it started from, so later revisions keep that intent.
      const item = { ...reply, id: request_id + '-reply', prompt: base?.prompt || text, change: base ? text : null, image: picture, svg: outline,
        parent: base?.id || null, fixed: Boolean(fixError) }
      delete item.messages
      setVersions(previous => { const next = [...previous, item].slice(-12); setCurrent(next.length - 1); return next })
      setCodeDraft(item.code); setDownload(null); load(item); setStatus('ready')
      if (reply.conversation_id) ownConversation.current = reply.conversation_id
      onSaved?.(reply)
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
      else if (data.type === 'render-progress') setExportProgress(data.progress)
      else if (data.type === 'recorded') { setRecording(false); setExportProgress(null); setDownload({ url: URL.createObjectURL(data.blob), extension: data.extension }) }
      else if (data.type === 'error') {
        setRecording(false); setExportProgress(null); setRuntimeError(data.message)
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
    if (!transfer || transferSeen.current === transfer.id) return
    if (transfer.version) {
      // "Open in Motion" from a chat reply: show that saved version without a new model call.
      transferSeen.current = transfer.id
      onTransfer?.(transfer)
      const index = versions.findIndex(item => item.id === transfer.version.id)
      if (index >= 0) { setCurrent(index); setCodeDraft(versions[index].code); load(versions[index]) }
      else {
        const item = { ...transfer.version, image: null }
        setVersions(previous => { const next = [...previous, item].slice(-12); setCurrent(next.length - 1); return next })
        setCodeDraft(item.code); load(item)
      }
      setDownload(null)
      return
    }
    if (!transfer.text) return
    transferSeen.current = transfer.id
    setPrompt(transfer.text)
    if (transfer.frame) setReference(transfer.frame)
    onTransfer?.(transfer)
    // A plan from the chat only fills in the brief and the reference; the owner presses Generate.
    if (transfer.plan) {
      if (transfer.logo) kaeliaLogoReference().then(logo => { setReference(logo.url); setVector(logo.svg) }).catch(() => {})
      else if (transfer.frame) setVector(null)
      return
    }
    if (status === 'drafting' || status === 'fixing') return
    const start = (image, svg) => draft({ text: transfer.text, base: version && transfer.revise ? version : null, image, svg, fromChat: Boolean(transfer.fromChat) })
    // Kaelia's motion tool can ask for her own logo as the reference.
    if (transfer.logo) kaeliaLogoReference().then(logo => { setReference(logo.url); setVector(logo.svg); start(logo.url, logo.svg) }).catch(() => start(transfer.frame))
    else { if (transfer.frame) setVector(null); start(transfer.frame, transfer.frame ? null : undefined) }
  }, [transfer]) // eslint-disable-line react-hooks/exhaustive-deps

  async function attach(event) {
    const file = event.target.files?.[0]; event.target.value = ''
    if (!file) return
    try {
      if (file.type === 'image/svg+xml') { const logo = await svgReference(await file.text()); setReference(logo.url); setVector(logo.svg) }
      else { setReference((await readReferenceImage(file)).url); setVector(null) }
    } catch (cause) { setError(cause.message) }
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
        <label title="Canvas & 3D: real 3D, particles, generative art. Composition: React scenes, typography and transitions, rendered with Remotion.">Engine<select value={engineChoice} disabled={busy} onChange={event => setEngineChoice(event.target.value)}>{Object.entries(ENGINES).map(([id, text]) => <option key={id} value={id}>{text}</option>)}</select></label>
        <label className="motion-ref">{reference ? <><img src={reference} alt="Reference"/><button type="button" aria-label="Remove reference" onClick={() => { setReference(null); setVector(null) }}><X size={12}/></button></> : <><ImagePlus size={15}/>Reference image</>}
          {!reference && <input type="file" accept={[...imageTypes, 'image/svg+xml'].join(',')} hidden onChange={attach}/>}</label>
      </div>
      <div className="motion-actions">
        <button type="button" className="motion-primary" disabled={busy || prompt.trim().length < 3} title={busy ? 'Kaelia is working on a draft.' : prompt.trim().length < 3 ? 'Describe the animation first.' : undefined} onClick={() => draft({ text: prompt.trim() })}>
          {busy ? <><LoaderCircle className="spin" size={15}/>{status === 'fixing' ? 'Fixing an error…' : 'Writing motion code…'}</> : <><Sparkles size={15}/>{version ? 'New animation' : 'Generate'}</>}
        </button>
        {version && <button type="button" disabled={busy || !canRevise} title={busy ? 'Wait until Kaelia finishes the current draft.' : !canRevise ? 'Describe the change in the box above first.' : 'Change this version and keep everything else'} onClick={() => draft({ text: prompt.trim(), base: version })}><RotateCw size={14}/>Revise this one</button>}
      </div>
      {error && <p className="motion-error" role="alert"><Warning size={13}/>{error}</p>}
      {versions.length > 0 && <div className="motion-versions">
        <span>Versions</span>
        <ol>{versions.map((item, index) => <li key={item.id}><button type="button" aria-current={index === current} disabled={busy} onClick={() => { setCurrent(index); setCodeDraft(item.code); setDownload(null); load(item) }}>
          <b>{item.title}</b><small>{engineOf(item) === 'remotion' ? 'Composition · ' : ''}{item.manual ? 'Edited by you' : item.fixed ? 'Auto-fixed' : item.model}{item.cost_usd ? ` · $${Number(item.cost_usd).toFixed(4)}` : ''}</small>
        </button></li>).reverse()}</ol>
      </div>}
      <p className="motion-note">Kaelia writes the animation as code and your browser renders it, so previews and video exports cost nothing beyond the drafting call.</p>
    </div>

    <div className="motion-code-main">
      <div className="motion-stage" style={{ aspectRatio: `${width} / ${height}` }}>
        <iframe key={playerEngine} ref={frame} title="Motion preview" sandbox="allow-scripts" srcDoc={srcDoc}/>
        {!version && !busy && <div className="motion-empty"><Sparkles size={22}/><strong>Describe a motion and press Generate</strong><span>2D or real 3D, loops, typography, product shots.</span></div>}
        {busy && <div className="motion-busy"><LoaderCircle className="spin" size={20}/>{status === 'fixing' ? 'The first version hit an error. Kaelia is fixing it…' : 'Kaelia is writing your animation…'}</div>}
      </div>
      {version && <div className="motion-transport">
        <button type="button" aria-label={player.playing ? 'Pause' : 'Play'} disabled={!player.ready || recording}
          onClick={() => send(player.playing ? { type: 'pause' } : { type: 'play', from: player.t >= player.duration ? 0 : undefined })}>{player.playing ? <Pause size={15}/> : <Play size={15}/>}</button>
        <input type="range" aria-label="Timeline" min={0} max={player.duration} step={0.01} value={Math.min(player.t, player.duration)} disabled={!player.ready || recording}
          onChange={event => send({ type: 'seek', t: Number(event.target.value) })}/>
        <output>{clock(player.t)} / {clock(player.duration)}{player.loop ? ' · loop' : ''}</output>
        <button type="button" className="motion-record" disabled={!player.ready || recording} onClick={() => { setDownload(null); setRecording(true); setExportProgress(null); send({ type: 'record', licenseKey: REMOTION_LICENSE }) }}>
          {recording ? <><LoaderCircle className="spin" size={14}/>{exportProgress == null ? 'Recording…' : `Rendering ${Math.round(exportProgress * 100)}%`}</> : <><Download size={14}/>Export video</>}</button>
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
