import { useEffect, useRef, useState } from 'react'
import { Braces, Download, ImagePlus, Pause, Play, Sparkles } from 'lucide-react'
import { imageTypes, readReferenceImage } from './imageAssets.js'
import { createMotionProject, drawMotionFrame, motionFormats, motionLayerExample, motionPresetFor, motionPresets, parseMotionProject } from './motionProject.js'

const toCode = value => JSON.stringify(value, null, 2)
const videoTypes = ['video/mp4', 'video/webm;codecs=vp9', 'video/webm']

export function MotionReplyAction({ content, onUse }) {
  if (typeof content !== 'string' || content.length > 5000 || !content.includes('"effect"')) return null
  const code = content.trim().match(/^\x60{3}(?:json)?\s*([\s\S]+?)\s*\x60{3}$/i)?.[1] || content.trim()
  try {
    const project = parseMotionProject(code)
    return <button className="motion-reply-action" type="button" onClick={() => onUse(project)}>
      <Braces size={15}/>Open in Motion
    </button>
  } catch {
    return null
  }
}

export default function MotionStudio({ active, transfer, onTransfer, onAsk }) {
  const [preset, setPreset] = useState('banner')
  const [project, setProject] = useState(() => createMotionProject())
  const [code, setCode] = useState(() => toCode(createMotionProject()))
  const [reference, setReference] = useState(null)
  const [image, setImage] = useState(null)
  const [playing, setPlaying] = useState(false)
  const [recording, setRecording] = useState(false)
  const [position, setPosition] = useState(0)
  const [download, setDownload] = useState(null)
  const [error, setError] = useState('')
  const canvas = useRef(null)
  const time = useRef(0)
  const cancelRender = useRef(null)
  const transferSeen = useRef(null)
  const [width, height] = motionFormats[project.ratio]

  useEffect(() => () => cancelRender.current?.(), [])
  useEffect(() => () => { if (download) URL.revokeObjectURL(download.url) }, [download])

  useEffect(() => {
    setImage(null)
    if (!reference) return
    let cancelled = false
    const bitmap = new Image()
    bitmap.src = reference
    bitmap.decode().then(() => { if (!cancelled) setImage(bitmap) })
      .catch(() => { if (!cancelled) setError('The reference image could not be opened.') })
    return () => { cancelled = true }
  }, [reference])

  function apply(next) {
    setPlaying(false)
    setPosition(0)
    time.current = 0
    setDownload(null)
    setProject(next)
    setCode(toCode(next))
    setError('')
  }

  useEffect(() => {
    if (!transfer || transferSeen.current === transfer.id || recording) return
    transferSeen.current = transfer.id
    const mode = motionPresetFor(transfer.text, Boolean(transfer.frame))
    setPreset(mode)
    apply(transfer.project || createMotionProject(mode, transfer.text))
    if (transfer.frame) setReference(transfer.frame)
    onTransfer(transfer)
  }, [onTransfer, recording, transfer])

  useEffect(() => {
    if (!active || recording) return
    const ctx = canvas.current.getContext('2d')
    if (!ctx) return
    drawMotionFrame(ctx, project, image, time.current)
    if (!playing) return
    let frame
    let lastPaint = -1
    const start = performance.now() - time.current * project.duration * 1000
    function tick(now) {
      time.current = ((now - start) / (project.duration * 1000)) % 1
      drawMotionFrame(ctx, project, image, time.current)
      if (now - lastPaint > 75) {
        setPosition(time.current)
        lastPaint = now
      }
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [active, image, playing, project, recording])

  function seek(value) {
    time.current = value
    setPosition(value)
    setPlaying(false)
    const ctx = canvas.current.getContext('2d')
    if (ctx) drawMotionFrame(ctx, project, image, value)
  }

  async function addReference(event) {
    const file = event.target.files[0]
    event.target.value = ''
    if (!file) return
    setError('')
    try {
      setReference((await readReferenceImage(file)).url)
      setDownload(null)
    } catch (cause) {
      setError(cause.message)
    }
  }

  function renderVideo() {
    const target = canvas.current
    const ctx = target.getContext('2d')
    if (!ctx || !target.captureStream || !window.MediaRecorder) {
      setError('This browser cannot export a local video.')
      return
    }
    const mimeType = videoTypes.find(type => MediaRecorder.isTypeSupported(type))
    if (!mimeType) {
      setError('This browser has no compatible video encoder.')
      return
    }
    let stream
    let recorder
    try {
      stream = target.captureStream(30)
      recorder = new MediaRecorder(stream, { mimeType, videoBitsPerSecond: 3_000_000 })
      recorder.start()
    } catch {
      stream?.getTracks().forEach(track => track.stop())
      setError('The browser could not start the video encoder.')
      return
    }
    setPlaying(false)
    setRecording(true)
    setDownload(null)
    setError('')
    const chunks = []
    let timer
    function stopStream() {
      clearInterval(timer)
      stream.getTracks().forEach(track => track.stop())
      cancelRender.current = null
    }
    cancelRender.current = () => {
      recorder.onstop = null
      recorder.onerror = null
      if (recorder.state !== 'inactive') recorder.stop()
      stopStream()
    }
    recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data) }
    recorder.onerror = () => {
      cancelRender.current?.()
      setRecording(false)
      setError('The browser video encoder stopped.')
    }
    recorder.onstop = () => {
      stopStream()
      setRecording(false)
      if (!chunks.length) { setError('The recording produced no video.'); return }
      const extension = mimeType.startsWith('video/mp4') ? 'mp4' : 'webm'
      setDownload({ url: URL.createObjectURL(new Blob(chunks, { type: mimeType })), extension })
    }
    const start = performance.now()
    drawMotionFrame(ctx, project, image, 0)
    timer = setInterval(() => {
      const progress = Math.min(1, (performance.now() - start) / (project.duration * 1000))
      drawMotionFrame(ctx, project, image, progress)
      setPosition(progress)
      time.current = progress
      if (progress === 1) {
        clearInterval(timer)
        if (recorder.state !== 'inactive') recorder.stop()
      }
    }, 1000 / 30)
  }

  return <section className="video-studio motion-studio" aria-labelledby="motion-title">
    <header className="video-heading">
      <div><h2 id="motion-title">Motion</h2><p>Animate an image, make a banner or design a loop.</p></div>
      <button type="button" className="video-button" disabled={recording}
        onClick={() => onAsk(toCode({ ...project, layers: project.layers || [motionLayerExample] }))}><Sparkles size={15}/>Ask Kaelia to draft motion</button>
    </header>
    <div className="motion-layout">
      <div className="video-card motion-settings">
        <label className="video-field">Preset
          <select value={preset} disabled={recording} onChange={event => {
            setPreset(event.target.value)
            apply(createMotionProject(event.target.value))
          }}>
            {Object.entries(motionPresets).map(([id, item]) => <option key={id} value={id}>{item.label}</option>)}
          </select>
        </label>
        <label className="video-field">Headline
          <input maxLength={84} value={project.headline} disabled={recording}
            onChange={event => apply({ ...project, headline: event.target.value })}/>
        </label>
        <label className="video-field">Caption
          <input maxLength={120} value={project.caption} disabled={recording}
            onChange={event => apply({ ...project, caption: event.target.value })}/>
        </label>
        <div className="motion-field-row">
          <label className="video-field">Format
            <select value={project.ratio} disabled={recording} onChange={event => apply({ ...project, ratio: event.target.value })}>
              {Object.keys(motionFormats).map(ratio => <option key={ratio}>{ratio}</option>)}
            </select>
          </label>
          <label className="video-field">Duration
            <select value={project.duration} disabled={recording} onChange={event => apply({ ...project, duration: Number(event.target.value) })}>
              {Array.from({ length: 14 }, (_, index) => index + 2).map(seconds =>
                <option key={seconds} value={seconds}>{seconds} sec</option>)}
            </select>
          </label>
        </div>
        <div className="video-inline motion-attach">
          <label className="video-button">
            <ImagePlus size={15}/>{reference ? 'Replace image' : 'Add image'}
            <input type="file" aria-label="Motion image" accept={imageTypes.join(',')} onChange={addReference} disabled={recording}/>
          </label>
          {reference && <button type="button" className="video-button" disabled={recording}
            onClick={() => {setReference(null); setDownload(null)}}>Remove image</button>}
        </div>
        <details className="motion-code"><summary><Braces size={15}/>Motion code</summary>
          <label className="video-field">Animation settings (JSON)
            <textarea spellCheck={false} rows={11} maxLength={4000} value={code} disabled={recording}
              onChange={event => setCode(event.target.value)}/>
          </label>
          <p>Layer types: text, circle, rect and image. Set each keyframe's time from 0 to 1.</p>
          <div className="video-inline motion-attach">
            <button className="video-button" type="button" disabled={recording} onClick={() => {
              try { apply(parseMotionProject(code)) } catch (cause) { setError(cause.message) }
            }}>Apply code</button>
            <button className="video-button" type="button" disabled={recording} onClick={() => {
              try {
                const draft = parseMotionProject(code)
                const next = toCode({ ...draft, layers: [...(draft.layers || []), motionLayerExample] })
                parseMotionProject(next)
                setCode(next)
                setError('')
              } catch (cause) { setError(cause.message) }
            }}>Add example layer</button>
            <a className="video-button" download="kaelia-motion.json"
              href={'data:application/json;charset=utf-8,' + encodeURIComponent(toCode(project))}>Download code</a>
          </div>
        </details>
      </div>
      <section className="video-stage motion-preview" aria-label="Motion preview">
        <div className="motion-canvas-area"><canvas ref={canvas} width={width} height={height} aria-label="Animation frame"/></div>
        <div className="motion-playback">
          <button type="button" className="video-button" aria-label={playing ? 'Pause animation' : 'Play animation'}
            disabled={recording} onClick={() => setPlaying(!playing)}>{playing ? <Pause size={16}/> : <Play size={16}/>}</button>
          <input type="range" aria-label="Animation timeline" min="0" max="1" step=".01" value={position}
            disabled={recording} onChange={event => seek(Number(event.target.value))}/>
          <span>{(position * project.duration).toFixed(1)} / {project.duration}s</span>
        </div>
        <div className="video-inline motion-export">
          <button type="button" className="video-button primary" disabled={recording || Boolean(reference && !image)}
            onClick={renderVideo}><Download size={15}/>{recording ? 'Rendering…' : 'Render video'}</button>
          {download && <a className="video-button" download={'kaelia-motion.' + download.extension} href={download.url}>
            Download {download.extension.toUpperCase()}
          </a>}
          <span className="motion-render-note">Local render · no video-model charge</span>
        </div>
        {error && <p role="alert">{error}</p>}
      </section>
    </div>
  </section>
}
