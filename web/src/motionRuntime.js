// Sandboxed player for AI-written motion modules (see src/synvio/cloud/motion_code.py for the contract).
// The iframe runs with sandbox="allow-scripts" only: an opaque origin with no cookies and no API access.
export const MOTION_RATIOS = { '16:9': [1280, 720], '9:16': [720, 1280], '1:1': [1080, 1080], '4:5': [1080, 1350] }

let threeSource = null
// three.js as one ES module, fetched once from our origin and handed to the sandbox with each load.
export function loadThree() {
  threeSource = threeSource || fetch('/vendor/three/three.bundle.js?v=' + (typeof __BUILD_ID__ === 'undefined' ? 'dev' : __BUILD_ID__)).then(response => {
    if (!response.ok) throw new Error('The 3D engine could not be loaded.')
    return response.text()
  }).catch(error => { threeSource = null; throw error })
  return threeSource
}

export function motionPlayerDocument() {
  return `<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:#0b0b0c;overflow:hidden}canvas{width:100%;height:100%;object-fit:contain;display:block}
</style></head><body><canvas id="stage"></canvas><script type="module">
const canvas = document.getElementById('stage')
let THREE = null, mod = null, state = null, size = { width: 1280, height: 720 }, duration = 5, loop = false
let raf = 0, playing = false, startedAt = 0, offset = 0, lastPost = 0, recording = false
const post = message => parent.postMessage({ source: 'kaelia-motion', ...message }, '*')
const describe = (error, where) => (where ? where + ': ' : '') + String(error && error.message || error) +
  (error && error.stack ? '\\n' + String(error.stack).split('\\n').slice(1, 4).join('\\n') : '')
addEventListener('error', event => post({ type: 'error', message: describe(event.error || event.message) }))
addEventListener('unhandledrejection', event => post({ type: 'error', message: describe(event.reason) }))
function draw(t) {
  try { mod.render(state, t, size); return true } catch (error) { stop(); post({ type: 'error', message: describe(error, 'render at ' + t.toFixed(2) + 's') }); return false }
}
function stop() { playing = false; cancelAnimationFrame(raf) }
function tick(now) {
  if (!playing) return
  let t = offset + (now - startedAt) / 1000
  if (t >= duration) {
    if (loop && !recording) { offset = 0; startedAt = now; t = 0 } else { t = duration; draw(t); stop(); post({ type: 'time', t, playing: false }); finishRecording(); return }
  }
  if (!draw(t)) return
  if (now - lastPost > 80) { lastPost = now; post({ type: 'time', t, playing: true }) }
  raf = requestAnimationFrame(tick)
}
function play(from) { stop(); offset = from ?? offset; startedAt = performance.now(); playing = true; raf = requestAnimationFrame(tick) }
let recorder = null, chunks = []
function finishRecording() { if (recorder && recorder.state !== 'inactive') recorder.stop() }
function record() {
  const type = ['video/mp4;codecs=avc1', 'video/webm;codecs=vp9', 'video/webm'].find(item => window.MediaRecorder && MediaRecorder.isTypeSupported(item))
  if (!type || !canvas.captureStream) { post({ type: 'error', message: 'This browser cannot record video from the canvas.' }); return }
  chunks = []; recording = true
  recorder = new MediaRecorder(canvas.captureStream(30), { mimeType: type, videoBitsPerSecond: 8000000 })
  recorder.ondataavailable = event => event.data.size && chunks.push(event.data)
  recorder.onstop = () => { recording = false; post({ type: 'recorded', blob: new Blob(chunks, { type }), extension: type.startsWith('video/mp4') ? 'mp4' : 'webm' }) }
  recorder.start(250); draw(0); play(0)
}
const importSource = async source => {
  const url = URL.createObjectURL(new Blob([source], { type: 'text/javascript' }))
  try { return await import(url) } finally { URL.revokeObjectURL(url) }
}
async function load({ code, width, height, image, svg, three }) {
  stop(); mod = null; state = null; size = { width, height }
  canvas.width = width; canvas.height = height
  try {
    if (!THREE && three) THREE = await importSource(three)
    // Helpers outside setup() often use THREE directly; make it a global too.
    if (THREE) globalThis.THREE = THREE
    mod = await importSource(code)
    if (typeof mod.setup !== 'function' || typeof mod.render !== 'function') throw new Error('The module must export setup() and render().')
    let picture = null
    if (image) { picture = new Image(); picture.src = image; await picture.decode() }
    state = await mod.setup({ canvas, width, height, THREE, image: picture, svg: svg || null })
    duration = Math.min(90, Math.max(1, Number(mod.duration) || 5)); loop = Boolean(mod.loop); offset = 0
    if (draw(0)) post({ type: 'ready', duration, loop })
  } catch (error) { post({ type: 'error', message: describe(error, 'setup') }) }
}
addEventListener('message', event => {
  const data = event.data || {}
  if (data.target !== 'kaelia-motion') return
  if (data.type === 'load') load(data)
  else if (!mod) return
  else if (data.type === 'play') play(data.from)
  else if (data.type === 'pause') { const t = playing ? Math.min(duration, offset + (performance.now() - startedAt) / 1000) : offset; stop(); offset = t; post({ type: 'time', t, playing: false }) }
  else if (data.type === 'seek') { stop(); offset = data.t; draw(data.t); post({ type: 'time', t: data.t, playing: false }) }
  else if (data.type === 'record') record()
})
post({ type: 'booted' })
</script></body></html>`
}
