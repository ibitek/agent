// Sandboxed player for AI-written Remotion compositions (contract: COMPOSITION in src/synvio/cloud/motion_code.py).
// Same message protocol as the canvas player in motionRuntime.js: load, play, pause, seek, record.
// The iframe runs with sandbox="allow-scripts" and a CSP without network access: the composition can only
// draw, never call out. JSX is compiled inside the sandbox; imports resolve to an allowlist.

let remotionSource = null
// React + Remotion + player + in-browser renderer + JSX compiler as one module, fetched once from our origin.
export function loadRemotion() {
  remotionSource = remotionSource || fetch('/vendor/remotion/remotion.bundle.js').then(response => {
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
async function load({ code, width, height, image, svg, bundle }) {
  try {
    if (!M) M = await importSource(bundle)
    const React = M.React.default || M.React
    size = { width, height }; props = { image: image || null, svg: svg || null }
    const compiled = compile(code)
    Video = compiled.component; meta = compiled
    const ref = React.createRef()
    const Fallback = ({ error }) => { post({ type: 'error', message: describe(error, 'render') }); return null }
    if (!root) root = M.createRoot(document.getElementById('root'))
    root.render(React.createElement(M.Player, {
      ref, component: Video, inputProps: props, durationInFrames: compiled.frames, fps: compiled.fps,
      compositionWidth: width, compositionHeight: height, style: { width: '100%', height: '100%' },
      controls: false, loop: true, clickToPlay: false, errorFallback: Fallback, acknowledgeRemotionLicense: true,
    }))
    await new Promise(resolve => setTimeout(resolve, 50))
    player = ref.current
    if (!player) throw new Error('The composition did not mount.')
    player.addEventListener('frameupdate', event => report(event.detail.frame))
    player.addEventListener('error', event => post({ type: 'error', message: describe(event.detail?.error || 'Composition error', 'render') }))
    post({ type: 'ready', duration: compiled.frames / compiled.fps, loop: true })
  } catch (error) { post({ type: 'error', message: describe(error, 'setup') }) }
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
  if (data.type === 'load') load(data)
  else if (!player || !meta) return
  else if (data.type === 'play') { if (data.from != null) player.seekTo(Math.round(data.from * meta.fps)); player.play() }
  else if (data.type === 'pause') { player.pause(); post({ type: 'time', t: player.getCurrentFrame() / meta.fps, playing: false }) }
  else if (data.type === 'seek') { player.pause(); player.seekTo(Math.round(data.t * meta.fps)); post({ type: 'time', t: data.t, playing: false }) }
  else if (data.type === 'record') { player.pause(); record(data.licenseKey) }
})
post({ type: 'booted' })
</script></body></html>`
}
