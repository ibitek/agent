export const motionFormats = { '16:9': [960, 540], '9:16': [540, 960], '1:1': [720, 720] }

export const motionPresets = {
  banner: {
    label: 'Animated banner', headline: 'Make something move.', caption: 'A short motion graphic',
    background: '#18171e', accent: '#edab86', effect: 'reveal',
  },
  photo: {
    label: 'Living image', headline: '', caption: '',
    background: '#1a1920', accent: '#b9a6ee', effect: 'drift',
  },
  loop: {
    label: 'Ambient loop', headline: '', caption: '',
    background: '#141823', accent: '#c4b0ff', effect: 'orbit',
  },
  title: {
    label: 'Title card', headline: 'A new perspective', caption: '',
    background: '#1b1716', accent: '#f4a985', effect: 'reveal',
  },
}

const effects = ['reveal', 'drift', 'orbit']
const layerTypes = ['text', 'circle', 'rect', 'image']
const hex = /^#[a-f0-9]{6}$/i

export const motionLayerExample = {
  type: 'text', text: 'Made with Kaelia', color: '#fff9f3', size: 0.075,
  x: 0.5, y: 0.32,
  keyframes: [
    { at: 0, y: 0.37, opacity: 0 },
    { at: 0.24, y: 0.32, opacity: 1 },
    { at: 0.76, y: 0.32, opacity: 1 },
    { at: 1, y: 0.37, opacity: 0 },
  ],
}

function within(value, min, max) {
  return Number.isFinite(value) && value >= min && value <= max
}

function normalizeLayer(layer) {
  const { type, text = '', color = '#ffffff', size = .1, x = .5, y = .5, keyframes = [] } = layer || {}
  if (!layerTypes.includes(type) || typeof text !== 'string' || text.length > 100 ||
      typeof color !== 'string' || !hex.test(color) || !within(size, .01, 1) ||
      !within(x, -1, 2) || !within(y, -1, 2) || !Array.isArray(keyframes) || keyframes.length > 12) {
    throw new Error('A layer needs a supported type, a valid color, and bounded position and size.')
  }
  let previous = -1
  const frames = keyframes.map(frame => {
    const { at, x: left = x, y: top = y, opacity = 1, scale = 1, rotate = 0 } = frame || {}
    if (!within(at, 0, 1) || at <= previous || !within(left, -1, 2) || !within(top, -1, 2) ||
        !within(opacity, 0, 1) || !within(scale, 0, 4) || !within(rotate, -720, 720)) {
      throw new Error('Layer keyframes must be ordered from 0 to 1 with valid transforms and opacity.')
    }
    previous = at
    return { at, x: left, y: top, opacity, scale, rotate }
  })
  return { type, text, color, size, x, y, keyframes: frames }
}
export function createMotionProject(preset = 'banner', prompt = '') {
  const { headline, caption, background, accent, effect } = motionPresets[preset]
  const title = prompt.match(/["“„«]([^"”»]+)["”»]/)?.[1]?.trim()
  const ratio = prompt.match(/\b(16:9|9:16|1:1)\b/)?.[1] || '16:9'
  const duration = Number(prompt.match(/\b(\d{1,2})\s*(?:s|sek(?:und[ay]?)?|seconds?)\b/i)?.[1] || 5)
  return { headline: (title || headline).slice(0, 84), caption, background, accent,
    effect, ratio, duration: Math.max(2, Math.min(15, duration)), intensity: 0.6 }
}

export function parseMotionProject(code) {
  if (code.length > 4000) throw new Error('Keep the motion code under 4,000 characters.')
  let value
  try { value = JSON.parse(code) } catch { throw new Error('Use valid JSON for motion code.') }
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Use a JSON object.')
  const { headline, caption, background, accent, effect, ratio, duration, intensity, layers } = value
  if (typeof headline !== 'string' || headline.length > 84 || typeof caption !== 'string' || caption.length > 120) {
    throw new Error('Use up to 84 characters for headline and 120 for caption.')
  }
  if (![background, accent].every(color => typeof color === 'string' && hex.test(color))) {
    throw new Error('Use six-digit hex colors for background and accent.')
  }
  if (!effects.includes(effect) || !Object.hasOwn(motionFormats, ratio) ||
      !Number.isInteger(duration) || duration < 2 || duration > 15 ||
      !Number.isFinite(intensity) || intensity < 0 || intensity > 1) {
    throw new Error('Use a supported effect and aspect ratio, 2–15 seconds, and intensity between 0 and 1.')
  }
  if (layers !== undefined && (!Array.isArray(layers) || layers.length > 8)) {
    throw new Error('Motion supports up to eight layers.')
  }
  // Keep compact authoring code while rejecting unknown or out-of-bounds input.
  if (layers) layers.forEach(normalizeLayer)
  const project = { headline, caption, background, accent, effect, ratio, duration, intensity }
  return layers ? { ...project, layers } : project
}

function layerFrame(layer, progress) {
  const frames = layer.keyframes
  if (!frames.length) return { x: layer.x, y: layer.y, opacity: 1, scale: 1, rotate: 0 }
  const next = frames.findIndex(frame => frame.at >= progress)
  if (next === 0) return frames[0]
  if (next === -1) return frames.at(-1)
  const from = frames[next - 1]
  const to = frames[next]
  const t = (progress - from.at) / (to.at - from.at)
  const eased = t * t * (3 - 2 * t)
  const mix = key => from[key] + (to[key] - from[key]) * eased
  return { x: mix('x'), y: mix('y'), opacity: mix('opacity'), scale: mix('scale'), rotate: mix('rotate') }
}

function drawLayer(ctx, entry, image, progress) {
  const { width, height } = ctx.canvas
  const layer = normalizeLayer(entry)
  const frame = layerFrame(layer, progress)
  const size = Math.min(width, height) * layer.size
  ctx.save()
  ctx.globalAlpha = frame.opacity
  ctx.translate(frame.x * width, frame.y * height)
  ctx.rotate(frame.rotate * Math.PI / 180)
  ctx.scale(frame.scale, frame.scale)
  ctx.fillStyle = layer.color
  if (layer.type === 'text') {
    ctx.font = `750 ${Math.round(size)}px system-ui, sans-serif`
    ctx.textBaseline = 'middle'
    ctx.textAlign = 'center'
    ctx.fillText(layer.text, 0, 0, width * .92)
  } else if (layer.type === 'circle') {
    ctx.beginPath()
    ctx.arc(0, 0, size / 2, 0, 2 * Math.PI)
    ctx.fill()
  } else if (layer.type === 'rect') {
    ctx.beginPath()
    ctx.roundRect(-size / 2, -size / 4, size, size / 2, size * .08)
    ctx.fill()
  } else if (image) {
    const h = size * image.naturalHeight / image.naturalWidth
    ctx.drawImage(image, -size / 2, -h / 2, size, h)
  }
  ctx.restore()
}

function wrap(ctx, text, maxWidth) {
  const lines = []
  for (const word of text.split(/\s+/).filter(Boolean)) {
    const last = lines.at(-1)
    if (last && ctx.measureText(last + ' ' + word).width <= maxWidth) lines[lines.length - 1] += ' ' + word
    else lines.push(word)
  }
  return lines
}

export function drawMotionFrame(ctx, project, image, progress) {
  const { width, height } = ctx.canvas
  const size = Math.min(width, height)
  const phase = progress * 2 * Math.PI
  const { accent, intensity, effect } = project
  ctx.save()
  ctx.fillStyle = project.background
  ctx.fillRect(0, 0, width, height)
  if (image) {
    const drift = effect === 'drift' ? .08 * intensity : 0
    const scale = Math.max(width / image.naturalWidth, height / image.naturalHeight) *
      (1 + drift * (1.4 + Math.cos(phase)))
    const w = image.naturalWidth * scale
    const h = image.naturalHeight * scale
    ctx.drawImage(image, (width - w) / 2 + Math.sin(phase) * drift * width / 7, (height - h) / 2, w, h)
  } else {
    // Procedural shapes loop over exactly one cycle.
    for (let layer = 0; layer < 3; layer += 1) {
      const angle = phase + layer * Math.PI * 2 / 3
      const radius = size * (.4 + layer * .08)
      const x = width * (.55 + Math.cos(angle) * intensity * .16)
      const y = height * (.46 + Math.sin(angle) * intensity * .2)
      const glow = ctx.createRadialGradient(x, y, 0, x, y, radius)
      glow.addColorStop(0, accent + ['79', '59', '35'][layer])
      glow.addColorStop(1, accent + '00')
      ctx.fillStyle = glow
      ctx.fillRect(0, 0, width, height)
    }
    ctx.globalAlpha = .47
    ctx.strokeStyle = accent
    ctx.lineWidth = Math.max(1, size * .0025)
    for (let ring = 0; ring < 3; ring += 1) {
      ctx.beginPath()
      ctx.ellipse(width * .58, height * .49, size * (.27 + ring * .055),
        size * (.17 + ring * .048), -.38 + Math.sin(phase) * .25 * intensity, 0, 2 * Math.PI)
      ctx.stroke()
    }
    ctx.globalAlpha = 1
  }

  if (project.headline || project.caption) {
    const shade = ctx.createLinearGradient(0, height * .43, 0, height)
    shade.addColorStop(0, '#0000')
    shade.addColorStop(1, '#000b')
    ctx.fillStyle = shade
    ctx.fillRect(0, height * .43, width, height * .57)
    const reveal = effect === 'reveal' ? Math.sin(Math.PI * progress) : 1
    const inset = size * .11
    ctx.globalAlpha = .57 + .43 * reveal
    ctx.translate(0, (1 - reveal) * size * .045 * intensity)
    ctx.textBaseline = 'bottom'
    ctx.font = `600 ${Math.round(size * .04)}px system-ui, sans-serif`
    const captionLines = wrap(ctx, project.caption, width - inset * 2)
    ctx.fillStyle = '#f4e5dd'
    captionLines.forEach((line, index) => ctx.fillText(line, inset, height - inset - (captionLines.length - 1 - index) * size * .047, width - inset * 2))
    ctx.font = `750 ${Math.round(size * .087)}px system-ui, sans-serif`
    const titleLines = wrap(ctx, project.headline, width - inset * 2)
    ctx.fillStyle = '#fff9f3'
    const bottom = height - inset - (captionLines.length ? size * (.033 + .047 * captionLines.length) : 0)
    titleLines.forEach((line, index) => ctx.fillText(line, inset, bottom - (titleLines.length - 1 - index) * size * .094, width - inset * 2))
  }
  ctx.restore()
  project.layers?.forEach(layer => drawLayer(ctx, layer, image, progress))
}

export function motionPresetFor(text, hasImage) {
  const plain = text.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '')
  if (/\b(?:banner|baner|reklam)\w*/.test(plain)) return 'banner'
  if (/\b(?:title|tytu[łl]|plansz)\w*/.test(plain)) return 'title'
  return hasImage || /\b(?:photo|image|obraz|fot|zdjec|ozyw)\w*/.test(plain) ? 'photo' : 'loop'
}
