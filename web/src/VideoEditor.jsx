import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import './videoEditor.css'
import { getJSON } from './api.js'
import { REMOTION_LICENSE, compositionPlayerDocument, loadRemotion } from './compositionRuntime.js'
import { MOTION_RATIOS, loadThree } from './motionRuntime.js'
import { savedMotionVersions } from './MotionCode.jsx'
import { Check, Download, Film, Image, LoaderCircle, Pause, Play, Plus, Redo2, Scissors, Sparkles, Trash2, Type, Undo2, Upload, Volume2, Warning } from './icons.jsx'

const PX_PER_SECOND = 48
const json = body => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
const clock = value => `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, '0')}.${Math.floor((value % 1) * 10)}`
const uuid = () => crypto.randomUUID().replaceAll('-', '')

// Uploaded media stays in this browser (IndexedDB); the timeline only stores its id.
const db = () => new Promise((resolve, reject) => {
  const request = indexedDB.open('kaelia-editor', 1)
  request.onupgradeneeded = () => request.result.createObjectStore('assets', { keyPath: 'id' })
  request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error)
})
async function localAssets() {
  const store = (await db()).transaction('assets').objectStore('assets')
  return new Promise(resolve => { const request = store.getAll(); request.onsuccess = () => resolve(request.result || []); request.onerror = () => resolve([]) })
}
async function saveLocal(asset) {
  const tx = (await db()).transaction('assets', 'readwrite'); tx.objectStore('assets').put(asset)
  return new Promise((resolve, reject) => { tx.oncomplete = resolve; tx.onerror = () => reject(tx.error) })
}
const mediaDuration = (file, type) => type === 'image' ? Promise.resolve(4) : new Promise(resolve => {
  const element = document.createElement(type === 'audio' ? 'audio' : 'video'); element.preload = 'metadata'
  element.onloadedmetadata = () => { resolve(Number.isFinite(element.duration) ? Math.round(element.duration * 10) / 10 : 5); URL.revokeObjectURL(element.src) }
  element.onerror = () => resolve(5); element.src = URL.createObjectURL(file)
})

export default function VideoEditor({ conversationId, saved, refreshKey }) {
  const key = conversationId || 'scratch'
  const [timeline, setTimeline] = useState(null), [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const [selected, setSelected] = useState(null), [uploads, setUploads] = useState([])
  const [player, setPlayer] = useState({ ready: false, playing: false, t: 0, duration: 0 })
  const [exporting, setExporting] = useState(null), [download, setDownload] = useState(null)
  const frame = useRef(null), booted = useRef(false), pending = useRef(null), resumeAt = useRef(0)
  const srcDoc = useMemo(() => compositionPlayerDocument(), [])
  const motions = useMemo(() => savedMotionVersions(saved), [saved])
  const [width, height] = MOTION_RATIOS[timeline?.ratio || '16:9']

  const send = useCallback(message => frame.current?.contentWindow?.postMessage({ target: 'kaelia-motion', ...message }, '*'), [])
  const reload = useCallback(() => getJSON(`/api/timeline/${key}`).then(setTimeline).catch(cause => setError(cause.message)), [key])
  useEffect(() => { reload() }, [reload, refreshKey])
  useEffect(() => { localAssets().then(setUploads).catch(() => setUploads([])) }, [])
  useEffect(() => () => { if (download) URL.revokeObjectURL(download.url) }, [download])

  async function run(ops) {
    setBusy(true); setError('')
    try { setTimeline(await getJSON(`/api/timeline/${key}/ops`, json({ ops, revision: timeline?.revision }))) }
    catch (cause) { setError(cause.message); if (/changed in the meantime/.test(cause.message)) reload() }
    finally { setBusy(false) }
  }
  async function step(kind) {
    setBusy(true); setError('')
    try { setTimeline(await getJSON(`/api/timeline/${key}/${kind}`, { method: 'POST' })) } catch (cause) { setError(cause.message) } finally { setBusy(false) }
  }

  // Send the timeline and the assets it uses to the sandboxed player whenever it changes.
  useEffect(() => {
    if (!timeline) return
    let cancelled = false
    ;(async () => {
      const assets = {}
      let needsThree = false
      for (const track of timeline.tracks) for (const clip of track.clips) {
        if (!clip.source || assets[clip.source]) continue
        const [kind, id] = clip.source.split(':')
        if (kind === 'motion') {
          const version = motions.find(item => item.id === id)
          if (version) { assets[clip.source] = { engine: version.engine === 'remotion' ? 'remotion' : 'canvas', code: version.code }; needsThree ||= version.engine !== 'remotion' && /\bTHREE\b/.test(version.code) }
        } else {
          const local = uploads.find(item => item.id === id)
          if (local) assets[clip.source] = { type: local.type, blob: local.blob }
        }
      }
      try {
        const [bundle, three] = await Promise.all([loadRemotion(), needsThree ? loadThree() : null])
        if (cancelled) return
        resumeAt.current = player.t
        const message = { type: 'load', timeline, assets, width, height, bundle, three }
        if (booted.current) send(message); else pending.current = message
      } catch (cause) { setError(cause.message) }
    })()
    return () => { cancelled = true }
  }, [timeline, motions, uploads]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    function receive(event) {
      if (event.source !== frame.current?.contentWindow || event.data?.source !== 'kaelia-motion') return
      const data = event.data
      if (data.type === 'booted') { booted.current = true; if (pending.current) { send(pending.current); pending.current = null } }
      else if (data.type === 'ready') { setPlayer({ ready: true, playing: false, t: 0, duration: data.duration }); if (resumeAt.current) send({ type: 'seek', t: Math.min(resumeAt.current, data.duration) }) }
      else if (data.type === 'time') setPlayer(value => ({ ...value, t: data.t, playing: data.playing }))
      else if (data.type === 'render-progress') setExporting(data.progress)
      else if (data.type === 'recorded') { setExporting(null); setDownload({ url: URL.createObjectURL(data.blob), extension: data.extension }) }
      else if (data.type === 'error') { setExporting(null); setError(data.message.split('\n')[0]) }
    }
    addEventListener('message', receive)
    return () => removeEventListener('message', receive)
  }, [send])

  async function upload(event) {
    const files = [...(event.target.files || [])]; event.target.value = ''
    for (const file of files) {
      const type = file.type.startsWith('video/') ? 'video' : file.type.startsWith('audio/') ? 'audio' : file.type.startsWith('image/') ? 'image' : null
      if (!type) { setError(`${file.name} is not a video, audio or image file.`); continue }
      if (file.size > 500 * 1024 * 1024) { setError(`${file.name} is larger than 500 MB.`); continue }
      const asset = { id: uuid().slice(0, 20), name: file.name, type, blob: file, duration: await mediaDuration(file, type), added_at: Date.now() }
      try { await saveLocal(asset) } catch { setError('This browser could not store the file. Try a smaller one.'); continue }
      setUploads(previous => [...previous, asset])
    }
  }

  const all = timeline ? timeline.tracks.flatMap(track => track.clips.map(clip => ({ ...clip, track }))) : []
  const current = all.find(clip => clip.id === selected)
  const end = Math.max(10, ...all.map(clip => clip.at + clip.duration)) + 4
  const labelFor = clip => clip.text || motions.find(item => 'motion:' + item.id === clip.source)?.title || uploads.find(item => 'local:' + item.id === clip.source)?.name || clip.label || clip.source

  // Drag a clip sideways to move it, or its right edge to change its length; one operation on release.
  function drag(event, clip, mode) {
    event.preventDefault(); event.stopPropagation(); setSelected(clip.id)
    const startX = event.clientX, element = event.currentTarget.closest('.ve-clip')
    const original = mode === 'move' ? clip.at : clip.duration
    const value = moveEvent => Math.max(mode === 'move' ? 0 : 0.2, Math.round((original + (moveEvent.clientX - startX) / PX_PER_SECOND) * 10) / 10)
    const onMove = moveEvent => { const next = value(moveEvent); if (mode === 'move') element.style.left = next * PX_PER_SECOND + 'px'; else element.style.width = next * PX_PER_SECOND + 'px' }
    const onUp = upEvent => {
      removeEventListener('pointermove', onMove); removeEventListener('pointerup', onUp)
      const next = value(upEvent)
      if (Math.abs(next - original) >= 0.1) run([mode === 'move' ? { op: 'move', clip: clip.id, at: next } : { op: 'trim', clip: clip.id, duration: next }])
    }
    addEventListener('pointermove', onMove); addEventListener('pointerup', onUp)
  }

  const addMotion = version => run([{ op: 'add_clip', source: 'motion:' + version.id, label: version.title, duration: 6 }])
  const addUpload = asset => run([{ op: 'add_clip', source: 'local:' + asset.id, label: asset.name, track: asset.type === 'audio' ? 'a1' : 'v1', duration: Math.min(asset.duration || 5, 60) }])
  const missing = all.filter(clip => clip.source && !(clip.source.startsWith('motion:') ? motions.some(item => 'motion:' + item.id === clip.source) : uploads.some(item => 'local:' + item.id === clip.source)))

  return <section className="video-editor" aria-labelledby="ve-title">
    <header className="ve-head">
      <div><h2 id="ve-title">Editor</h2><p>Put Motion clips, your videos, music and titles on one timeline. Ask Kaelia to cut, arrange or add new clips.</p></div>
      <div className="ve-head-actions">
        <label className="ve-select">Format<select value={timeline?.ratio || '16:9'} disabled={busy || !timeline} onChange={event => run([{ op: 'set_ratio', ratio: event.target.value }])}>{Object.keys(MOTION_RATIOS).map(ratio => <option key={ratio}>{ratio}</option>)}</select></label>
        <button type="button" className="ve-icon" aria-label="Undo" title="Undo" disabled={busy || !timeline?.can_undo} onClick={() => step('undo')}><Undo2 size={16}/></button>
        <button type="button" className="ve-icon" aria-label="Redo" title="Redo" disabled={busy || !timeline?.can_redo} onClick={() => step('redo')}><Redo2 size={16}/></button>
        <button type="button" className="ve-primary" disabled={!player.ready || exporting != null || !all.length} onClick={() => { setDownload(null); setExporting(0); send({ type: 'record', licenseKey: REMOTION_LICENSE }) }}>
          {exporting != null ? <><LoaderCircle className="spin" size={14}/>Rendering {Math.round(exporting * 100)}%</> : <><Download size={14}/>Export video</>}</button>
        {download && <a className="ve-download" href={download.url} download={`kaelia-edit.${download.extension}`}><Check size={14}/>Download .{download.extension}</a>}
      </div>
    </header>
    {error && <p className="ve-error" role="alert"><Warning size={14}/>{error}<button type="button" onClick={() => setError('')} aria-label="Dismiss">×</button></p>}
    {missing.length > 0 && <p className="ve-note" role="status">{missing.length} clip{missing.length > 1 ? 's use' : ' uses'} media that is not in this browser or conversation; {missing.length > 1 ? 'they show' : 'it shows'} as black.</p>}

    <div className="ve-body">
      <aside className="ve-assets" aria-label="Assets">
        <h3><Sparkles size={15}/>Motion</h3>
        {motions.length === 0 ? <p className="ve-muted">Clips you make in Motion appear here.</p> : <ul>{[...motions].reverse().map(version =>
          <li key={version.id}><span className="ve-asset-icon"><Sparkles size={14}/></span><span className="ve-asset-name"><b>{version.title}</b><small>{version.engine === 'remotion' ? 'Composition' : 'Canvas & 3D'}</small></span>
            <button type="button" className="ve-add" disabled={busy || !timeline} onClick={() => addMotion(version)} aria-label={`Add ${version.title} to the timeline`}><Plus size={14}/></button></li>)}</ul>}
        <h3><Upload size={15}/>Your media</h3>
        <label className="ve-upload"><Upload size={14}/>Upload video, audio or images<input type="file" multiple hidden accept="video/*,audio/*,image/*" onChange={upload}/></label>
        {uploads.length > 0 && <ul>{uploads.map(asset => { const Icon = asset.type === 'audio' ? Volume2 : asset.type === 'image' ? Image : Film
          return <li key={asset.id}><span className="ve-asset-icon"><Icon size={14}/></span><span className="ve-asset-name"><b>{asset.name}</b><small>{asset.type} · {asset.duration}s · this browser</small></span>
            <button type="button" className="ve-add" disabled={busy || !timeline} onClick={() => addUpload(asset)} aria-label={`Add ${asset.name} to the timeline`}><Plus size={14}/></button></li> })}</ul>}
        <h3><Type size={15}/>Text</h3>
        <div className="ve-text-buttons">{['title', 'subtitle', 'caption'].map(style =>
          <button type="button" key={style} disabled={busy || !timeline} onClick={() => run([{ op: 'add_text', text: style === 'title' ? 'Your title' : style === 'subtitle' ? 'A subtitle' : 'A caption', style, at: Math.round(player.t * 10) / 10, duration: 3 }])}><Plus size={13}/>{style}</button>)}</div>
      </aside>

      <div className="ve-center">
        <div className="ve-stage" style={{ aspectRatio: `${width} / ${height}` }}>
          <iframe ref={frame} title="Editor preview" sandbox="allow-scripts" srcDoc={srcDoc}/>
          {timeline && !all.length && <div className="ve-empty"><Film size={22}/><strong>An empty timeline</strong><span>Add a Motion clip, upload media or ask Kaelia to build the edit.</span></div>}
        </div>
        <div className="ve-transport">
          <button type="button" aria-label={player.playing ? 'Pause' : 'Play'} disabled={!player.ready} onClick={() => send(player.playing ? { type: 'pause' } : { type: 'play', from: player.t >= player.duration - 0.05 ? 0 : player.t })}>{player.playing ? <Pause size={15}/> : <Play size={15}/>}</button>
          <output>{clock(player.t)} / {clock(player.duration)}</output>
        </div>
        {current && <Inspector clip={current} busy={busy} playhead={player.t} label={labelFor(current)} run={run} onDone={() => setSelected(null)}/>}
      </div>
    </div>

    <div className="ve-timeline" aria-label="Timeline">
      <div className="ve-scroll">
        <div className="ve-ruler" style={{ width: end * PX_PER_SECOND }} onPointerDown={event => { const box = event.currentTarget.getBoundingClientRect(); send({ type: 'seek', t: Math.max(0, (event.clientX - box.left) / PX_PER_SECOND) }) }}>
          {Array.from({ length: Math.ceil(end) + 1 }, (_, second) => <span key={second} style={{ left: second * PX_PER_SECOND }}>{second % 5 === 0 ? `${second}s` : ''}</span>)}
          <i className="ve-playhead" style={{ left: player.t * PX_PER_SECOND }}/>
        </div>
        {timeline?.tracks.map(track => <div key={track.id} className={`ve-track is-${track.kind}`} style={{ width: end * PX_PER_SECOND }}>
          <span className="ve-track-name">{track.kind === 'audio' ? <Volume2 size={12}/> : track.kind === 'text' ? <Type size={12}/> : <Film size={12}/>}{track.name}</span>
          {track.clips.map(clip => <div key={clip.id} className={`ve-clip ${selected === clip.id ? 'is-selected' : ''}`} style={{ left: clip.at * PX_PER_SECOND, width: Math.max(6, clip.duration * PX_PER_SECOND) }}
            onPointerDown={event => drag(event, clip, 'move')} role="button" tabIndex={0} aria-label={`${labelFor(clip)}, ${clip.at}s to ${(clip.at + clip.duration).toFixed(1)}s`}
            onKeyDown={event => { if (event.key === 'Delete' || event.key === 'Backspace') run([{ op: 'delete', clip: clip.id }]); if (event.key === 'Enter') setSelected(clip.id) }}>
            {clip.transition_in && <span className="ve-transition" title={`${clip.transition_in.type} in`}/>}
            <span className="ve-clip-label">{labelFor(clip)}</span>
            <span className="ve-handle" onPointerDown={event => drag(event, clip, 'trim')} aria-hidden="true"/>
          </div>)}
          <i className="ve-playhead" style={{ left: player.t * PX_PER_SECOND }}/>
        </div>)}
      </div>
      <div className="ve-timeline-tools">
        <button type="button" disabled={busy || !timeline} onClick={() => run([{ op: 'add_track', kind: 'video' }])}><Plus size={13}/>Video track</button>
        <button type="button" disabled={busy || !timeline} onClick={() => run([{ op: 'add_track', kind: 'audio' }])}><Plus size={13}/>Audio track</button>
        <span className="ve-muted">Drag clips to move them, drag the right edge to trim. Select a clip to split it at the playhead.</span>
      </div>
    </div>
  </section>
}

function Inspector({ clip, busy, playhead, label, run, onDone }) {
  const [form, setForm] = useState({})
  useEffect(() => setForm({ at: clip.at, in: clip.in ?? 0, duration: clip.duration, text: clip.text || '', style: clip.style || 'title', gain: clip.gain ?? 0,
    transition: clip.transition_in?.type || 'none', transitionDuration: clip.transition_in?.duration ?? 0.5 }), [clip])
  const set = name => event => setForm(value => ({ ...value, [name]: event.target.value }))
  const kind = clip.track.kind
  function apply() {
    const ops = []
    if (Number(form.at) !== clip.at) ops.push({ op: 'move', clip: clip.id, at: Number(form.at) })
    if (kind !== 'text' && Number(form.in) !== (clip.in ?? 0)) ops.push({ op: 'trim', clip: clip.id, in: Number(form.in) })
    if (Number(form.duration) !== clip.duration) ops.push({ op: 'trim', clip: clip.id, duration: Number(form.duration) })
    if (kind === 'text' && (form.text !== clip.text || form.style !== clip.style)) ops.push({ op: 'set_text', clip: clip.id, text: form.text, style: form.style })
    if (kind === 'audio' && Number(form.gain) !== (clip.gain ?? 0)) ops.push({ op: 'set_gain', clip: clip.id, gain: Number(form.gain) })
    const transition = form.transition === 'none' ? null : { type: form.transition, duration: Number(form.transitionDuration) }
    if (kind !== 'audio' && JSON.stringify(transition) !== JSON.stringify(clip.transition_in || null)) ops.push({ op: 'set_transition', clip: clip.id, transition: transition || 'none' })
    if (ops.length) run(ops)
  }
  const inside = playhead > clip.at + 0.05 && playhead < clip.at + clip.duration - 0.05
  return <div className="ve-inspector" aria-label="Selected clip">
    <header><strong>{label}</strong><button type="button" onClick={onDone} aria-label="Close">×</button></header>
    <div className="ve-fields">
      <label>Start (s)<input type="number" step="0.1" min="0" value={form.at ?? ''} onChange={set('at')}/></label>
      {kind !== 'text' && <label>In point (s)<input type="number" step="0.1" min="0" value={form.in ?? ''} onChange={set('in')}/></label>}
      <label>Length (s)<input type="number" step="0.1" min="0.1" value={form.duration ?? ''} onChange={set('duration')}/></label>
      {kind === 'text' && <><label className="wide">Text<input value={form.text ?? ''} maxLength={300} onChange={set('text')}/></label>
        <label>Style<select value={form.style} onChange={set('style')}><option value="title">Title</option><option value="subtitle">Subtitle</option><option value="caption">Caption</option></select></label></>}
      {kind === 'audio' && <label>Volume (dB)<input type="number" step="1" min="-40" max="12" value={form.gain ?? 0} onChange={set('gain')}/></label>}
      {kind !== 'audio' && <><label>Transition in<select value={form.transition} onChange={set('transition')}><option value="none">None</option><option value="fade">Fade</option><option value="slide">Slide</option><option value="wipe">Wipe</option></select></label>
        {form.transition !== 'none' && <label>Transition (s)<input type="number" step="0.1" min="0.1" max="3" value={form.transitionDuration} onChange={set('transitionDuration')}/></label>}</>}
    </div>
    <div className="ve-inspector-actions">
      <button type="button" className="ve-primary" disabled={busy} onClick={apply}><Check size={14}/>Apply</button>
      <button type="button" disabled={busy || !inside} title={inside ? '' : 'Move the playhead inside this clip'} onClick={() => run([{ op: 'split', clip: clip.id, at: Math.round(playhead * 100) / 100 }])}><Scissors size={14}/>Split at playhead</button>
      <button type="button" className="ve-danger" disabled={busy} onClick={() => { run([{ op: 'delete', clip: clip.id }]); onDone() }}><Trash2 size={14}/>Delete</button>
    </div>
  </div>
}
