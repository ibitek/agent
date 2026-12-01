// Sandboxed player for AI-written Remotion compositions (contract: COMPOSITION in src/synvio/cloud/motion_code.py).
// Same message protocol as the canvas player in motionRuntime.js: load, play, pause, seek, record.
// The iframe runs with sandbox="allow-scripts" and a CSP without network access: the composition can only
// draw, never call out. JSX is compiled inside the sandbox; imports resolve to an allowlist.

let remotionSource = null
// React + Remotion + player + in-browser renderer + JSX compiler as one module, fetched once from our origin.
export function loadRemotion() {
  remotionSource = remotionSource || fetch('/vendor/remotion/remotion.bundle.js?v=' + (typeof __BUILD_ID__ === 'undefined' ? 'dev' : __BUILD_ID__)).then(response => {
    if (!response.ok) throw new Error('The composition engine could not be loaded.')
    return response.text()
  }).catch(error => { remotionSource = null; throw error })
  return remotionSource
}

// Remotion is free for individuals and companies of up to three people; larger teams set their company key at build time.
export const REMOTION_LICENSE = import.meta.env?.VITE_REMOTION_LICENSE_KEY || 'free-license'

export function compositionPlayerDocument() {
  return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' blob:; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; font-src data:; connect-src data: blob:; worker-src blob:">
<style>html,body,#root{margin:0;height:100%;background:#0b0b0c;overflow:hidden}</style></head><body><div id="root"></div><script type="module">
// The sandbox has no storage; Remotion's renderer reads localStorage, so give it a memory-only one.
for (const name of ['localStorage', 'sessionStorage']) {
  const data = new Map()
  try { window[name].length } catch {
    Object.defineProperty(window, name, { configurable: true, value: { getItem: key => data.has(key) ? data.get(key) : null, setItem: (key, value) => data.set(key, String(value)),
      removeItem: key => data.delete(key), clear: () => data.clear(), key: index => [...data.keys()][index] ?? null, get length() { return data.size } } })
  }
}
let M = null, root = null, player = null, Video = null, meta = null, props = {}, lastPost = 0, size = { width: 1280, height: 720 }
const post = message => parent.postMessage({ source: 'kaelia-motion', ...message }, '*')
const describe = (error, where) => (where ? where + ': ' : '') + String(error && error.message || error) +
  (error && error.stack ? '\\n' + String(error.stack).split('\\n').slice(1, 4).join('\\n') : '')
addEventListener('error', event => post({ type: 'error', message: describe(event.error || event.message) }))
addEventListener('unhandledrejection', event => post({ type: 'error', message: describe(event.reason) }))
const importSource = async source => {
  const url = URL.createObjectURL(new Blob([source], { type: 'text/javascript' }))
  try { return await import(url) } finally { URL.revokeObjectURL(url) }
}
const esm = (value, extra = {}) => ({ ...value, ...extra, __esModule: true })
function compile(code) {
  const React = M.React.default || M.React
  const modules = {
    react: esm(M.React, { default: React }), remotion: esm(M.remotion), '@remotion/transitions': esm(M.transitions),
    '@remotion/transitions/fade': esm({ fade: M.fade }), '@remotion/transitions/slide': esm({ slide: M.slide }),
    '@remotion/transitions/wipe': esm({ wipe: M.wipe }), '@remotion/transitions/flip': esm({ flip: M.flip }),
    '@remotion/transitions/clock-wipe': esm({ clockWipe: M.clockWipe }), '@remotion/transitions/none': esm({ none: M.none }),
    '@remotion/shapes': esm(M.shapes), '@remotion/noise': esm(M.noise), '@remotion/paths': esm(M.paths),
  }
  const require = name => {
    if (Object.prototype.hasOwnProperty.call(modules, name)) return modules[name]
    throw new Error('Import "' + name + '" is not available in Kaelia\\'s player. Use only the listed imports.')
  }
  const js = M.transform(code, { transforms: ['jsx', 'imports'], jsxPragma: 'React.createElement', jsxFragmentPragma: 'React.Fragment', production: true }).code
  const module = { exports: {} }
  new Function('require', 'module', 'exports', 'React', js)(require, module, module.exports, React)
  const component = module.exports.default, settings = module.exports.composition || {}
  if (typeof component !== 'function') throw new Error('The module must export a default component: export default function Video() {...}')
  const fps = Math.min(60, Math.max(1, Math.round(Number(settings.fps) || 30)))
  const frames = Math.min(fps * 120, Math.max(fps, Math.round(Number(settings.durationInFrames) || fps * 10)))
  return { component, fps, frames }
}
function report(frame) {
  const now = performance.now()
  if (now - lastPost > 80) { lastPost = now; post({ type: 'time', t: frame / meta.fps, playing: player?.isPlaying() ?? false }) }
}

// ---- Editor timelines: a built-in composition that plays clips from Motion versions and local media.
let THREE = null
const TEXT_STYLES = {
  title: h => ({ justifyContent: 'center', alignItems: 'center', fontSize: h * 0.1, fontWeight: 800 }),
  subtitle: h => ({ justifyContent: 'flex-end', alignItems: 'flex-start', padding: '0 0 ' + h * 0.12 + 'px ' + h * 0.08 + 'px', fontSize: h * 0.055, fontWeight: 700 }),
  caption: h => ({ justifyContent: 'flex-end', alignItems: 'center', paddingBottom: h * 0.07, fontSize: h * 0.04, fontWeight: 600 }),
}
async function prepareAssets(assets, three) {
  const ready = {}
  for (const [key, asset] of Object.entries(assets || {})) {
    if (asset.engine === 'remotion') ready[key] = { kind: 'composition', ...compile(asset.code) }
    else if (asset.code) {
      if (!THREE && three && asset.code.includes('THREE')) { THREE = await importSource(three); globalThis.THREE = THREE }
      const mod = await importSource(asset.code)
      ready[key] = { kind: 'canvas', mod, length: Math.max(1, Number(mod.duration) || 5), loop: Boolean(mod.loop) }
    } else if (asset.blob) ready[key] = { kind: asset.type, url: URL.createObjectURL(asset.blob) }
  }
  return ready
}
function CanvasClip({ asset, offset }) {
  const R = M.React.default || M.React, rm = M.remotion
  const frame = rm.useCurrentFrame(), { fps, width, height } = rm.useVideoConfig()
  const canvas = R.useRef(null), state = R.useRef(null)
  R.useLayoutEffect(() => {
    let t = offset + frame / fps
    t = asset.loop ? t % asset.length : Math.min(t, asset.length)
    const draw = value => { try { asset.mod.render(value, t, { width, height }) } catch (error) { post({ type: 'error', message: describe(error, 'clip render') }) } }
    if (!state.current) {
      const made = asset.mod.setup({ canvas: canvas.current, width, height, THREE, image: null, svg: null })
      state.current = made && typeof made.then === 'function' ? made.then(value => (state.current = value)) : made
    }
    if (state.current && typeof state.current.then === 'function') state.current.then(draw); else draw(state.current)
  }, [frame])
  return R.createElement('canvas', { ref: canvas, width, height, style: { width: '100%', height: '100%', display: 'block' } })
}
function Entering({ transition, children }) {
  const R = M.React.default || M.React, rm = M.remotion
  const frame = rm.useCurrentFrame(), { fps } = rm.useVideoConfig()
  if (!transition) return R.createElement(rm.AbsoluteFill, null, children)
  const p = rm.interpolate(frame, [0, Math.max(1, transition.duration * fps)], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: rm.Easing.out(rm.Easing.cubic) })
  const style = transition.type === 'fade' ? { opacity: p } : transition.type === 'slide' ? { transform: 'translateX(' + (1 - p) * 100 + '%)' }
    : { clipPath: 'inset(0 ' + (1 - p) * 100 + '% 0 0)' }
  return R.createElement(rm.AbsoluteFill, { style }, children)
}
function clipContent(clip, asset, track) {
  const R = M.React.default || M.React, rm = M.remotion
  if (track.kind === 'text') {
    const Text = () => { const { height } = rm.useVideoConfig(); const look = TEXT_STYLES[clip.style] || TEXT_STYLES.title
      return R.createElement(rm.AbsoluteFill, { style: { display: 'flex', color: '#fff', fontFamily: 'system-ui, sans-serif', textShadow: '0 2px 18px rgba(0,0,0,.55)', textAlign: 'center', ...look(height) } },
        clip.style === 'caption' ? R.createElement('span', { style: { background: 'rgba(0,0,0,.6)', padding: '0.25em 0.6em', borderRadius: '0.4em' } }, clip.text) : clip.text) }
    return R.createElement(Text)
  }
  if (!asset) return null
  const from = Math.round((clip.in || 0) * 30)
  // @remotion/media plays in the preview and also renders in the in-browser export.
  if (asset.kind === 'audio') return R.createElement(M.MediaAudio, { src: asset.url, trimBefore: from, volume: Math.pow(10, (clip.gain || 0) / 20) })
  if (asset.kind === 'video') return R.createElement(M.MediaVideo, { src: asset.url, trimBefore: from, objectFit: 'cover', style: { width: '100%', height: '100%' } })
  if (asset.kind === 'image') return R.createElement(rm.Img, { src: asset.url, style: { width: '100%', height: '100%', objectFit: 'cover' } })
  if (asset.kind === 'canvas') return R.createElement(CanvasClip, { asset, offset: clip.in || 0 })
  // A composition clip starts at its in point: shift it back inside the clip's own sequence.
  return R.createElement(rm.Sequence, { from: -Math.round((clip.in || 0) * asset.fps), layout: 'none' }, R.createElement(asset.component, { image: null, svg: null }))
}
function TimelineVideo({ timeline, assets }) {
  const R = M.React.default || M.React, rm = M.remotion
  const fps = timeline.fps || 30
  const visual = timeline.tracks.filter(track => track.kind === 'video').concat(timeline.tracks.filter(track => track.kind === 'text'))
  const layers = []
  for (const track of [...visual, ...timeline.tracks.filter(track => track.kind === 'audio')]) {
    for (const clip of track.clips) {
      const content = clipContent(clip, assets[clip.source], track)
      layers.push(R.createElement(rm.Sequence, { key: clip.id, from: Math.round(clip.at * fps), durationInFrames: Math.max(1, Math.round(clip.duration * fps)) },
        track.kind === 'audio' ? content : R.createElement(Entering, { transition: clip.transition_in }, content)))
    }
  }
  return R.createElement(rm.AbsoluteFill, { style: { background: '#000' } }, layers)
}
async function loadTimeline({ timeline, assets, width, height, bundle, three }) {
  try {
    if (!M) M = await importSource(bundle)
    const React = M.React.default || M.React
    size = { width, height }
    const ready = await prepareAssets(assets, three)
    const fps = timeline.fps || 30
    const end = Math.max(1, ...timeline.tracks.flatMap(track => track.clips.map(clip => clip.at + clip.duration)))
    Video = TimelineVideo; props = { timeline, assets: ready }
    meta = { component: TimelineVideo, fps, frames: Math.round(end * fps) }
    await mount(React, false)
  } catch (error) { post({ type: 'error', message: describe(error, 'timeline') }) }
}
async function load({ code, width, height, image, svg, bundle }) {
  try {
    if (!M) M = await importSource(bundle)
    const React = M.React.default || M.React
    size = { width, height }; props = { image: image || null, svg: svg || null }
    const compiled = compile(code)
    Video = compiled.component; meta = compiled
    await mount(React, true)
  } catch (error) { post({ type: 'error', message: describe(error, 'setup') }) }
}
async function mount(React, loop) {
  {
    const compiled = meta
    const ref = React.createRef()
    const Fallback = ({ error }) => { post({ type: 'error', message: describe(error, 'render') }); return null }
    if (!root) root = M.createRoot(document.getElementById('root'))
    root.render(React.createElement(M.Player, {
      ref, component: Video, inputProps: props, durationInFrames: compiled.frames, fps: compiled.fps,
      compositionWidth: size.width, compositionHeight: size.height, style: { width: '100%', height: '100%' },
      controls: false, loop, clickToPlay: false, errorFallback: Fallback, acknowledgeRemotionLicense: true,
    }))
    await new Promise(resolve => setTimeout(resolve, 50))
    player = ref.current
    if (!player) throw new Error('The composition did not mount.')
    player.addEventListener('frameupdate', event => report(event.detail.frame))
    player.addEventListener('error', event => post({ type: 'error', message: describe(event.detail?.error || 'Composition error', 'render') }))
    post({ type: 'ready', duration: compiled.frames / compiled.fps, loop })
  }
}
async function record(licenseKey) {
  try {
    const options = { composition: { component: Video, id: 'kaelia-motion', width: size.width, height: size.height, fps: meta.fps, durationInFrames: meta.frames },
      inputProps: props, licenseKey, onProgress: ({ progress }) => post({ type: 'render-progress', progress }) }
    let container = 'mp4'
    const check = await M.canRenderMediaOnWeb({ container: 'mp4', width: size.width, height: size.height }).catch(() => null)
    if (check && check.canRender === false) container = 'webm'
    const result = await M.renderMediaOnWeb({ ...options, container })
    post({ type: 'recorded', blob: await result.getBlob(), extension: container })
  } catch (error) { post({ type: 'error', message: describe(error, 'export') }) }
}
addEventListener('message', event => {
  const data = event.data || {}
  if (data.target !== 'kaelia-motion') return
  if (data.type === 'load') data.timeline ? loadTimeline(data) : load(data)
  else if (!player || !meta) return
  else if (data.type === 'play') { if (data.from != null) player.seekTo(Math.round(data.from * meta.fps)); player.play() }
  else if (data.type === 'pause') { player.pause(); post({ type: 'time', t: player.getCurrentFrame() / meta.fps, playing: false }) }
  else if (data.type === 'seek') { player.pause(); player.seekTo(Math.round(data.t * meta.fps)); post({ type: 'time', t: data.t, playing: false }) }
  else if (data.type === 'record') { player.pause(); record(data.licenseKey) }
})
post({ type: 'booted' })
</script></body></html>`
}
