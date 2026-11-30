import test from 'node:test'
import assert from 'node:assert/strict'
import { bestVideoModel } from './videoModel.js'
import { videoStudioAction } from './videoIntent.js'
import { createMotionProject, motionPresetFor, parseMotionProject } from './motionProject.js'

const models = [
  { id: 'single', rates: { '480p': '.02' }, ratios: ['16:9'], durations: [5], image_input_rate_usd: '.015' },
  { id: 'multiple', rates: { '480p': '.023', '720p': '.04' }, ratios: ['16:9', '9:16'], durations: [5, 8], supports_multiple_images: true },
]
const settings = { ratio: '16:9', duration: 5, imageCount: 0, resolution: '480p' }

test('selects the lowest compatible quote, including image charges', () => {
  assert.equal(bestVideoModel(models, settings).model.id, 'single')
  assert.equal(bestVideoModel(models, { ...settings, imageCount: 1 }).model.id, 'multiple')
  assert.equal(bestVideoModel(models, { ...settings, imageCount: 2 }).model.id, 'multiple')
  assert.equal(bestVideoModel(models, { ...settings, duration: 2 }), null)
  assert.equal(bestVideoModel(models, { ...settings, resolution: '1080p' }), null)
  assert.equal(bestVideoModel(models, { ...settings, resolution: '1080p' }, true).resolution, '480p')
})

test('routes direct creation and editor actions without taking ordinary questions', () => {
  assert.deepEqual(videoStudioAction('Dobierz najtańszy model do tej sceny w 720p', true), { type: 'model', resolution: '720p' })
  assert.equal(videoStudioAction('Jaki model najlepiej ożywi obraz?', true), null)
  assert.equal(videoStudioAction('Create an animation component for this app', true), null)
  assert.equal(videoStudioAction('Zrób film z kodu o kawiarni', false).type, 'motion')
  assert.equal(videoStudioAction('Ożyw ten obraz', false).type, 'motion')
  assert.equal(videoStudioAction('Wygeneruj film o kawiarni', false).type, 'scene')
  assert.deepEqual(videoStudioAction('Dodaj scenę: kamera nad stołem.', true), { type: 'scene', text: 'kamera nad stołem.' })
  assert.deepEqual(videoStudioAction('Zmień opis sceny na: kamera zbliża się.', true), { type: 'edit-scene', text: 'kamera zbliża się.' })
})

test('accepts motion settings and rejects arbitrary executable or unsupported input', () => {
  const brief = 'Zrób baner „Północ” 9:16 na 8 sekund'
  const project = createMotionProject(motionPresetFor(brief, false), brief)
  assert.equal(project.headline, 'Północ')
  assert.equal(project.duration, 8)
  assert.equal(project.ratio, '9:16')
  assert.deepEqual(parseMotionProject(JSON.stringify(project)), project)
  assert.throws(() => parseMotionProject('alert("hi")'))
  assert.throws(() => parseMotionProject(JSON.stringify({ ...project, effect: 'custom-script' })))
  assert.throws(() => parseMotionProject(JSON.stringify({ ...project, duration: 90 })))
  const layers = [{ type: 'circle', size: .1, keyframes: [{ at: 0, x: .2 }, { at: 1, x: .8 }] }]
  assert.deepEqual(parseMotionProject(JSON.stringify({ ...project, layers })).layers, layers)
  assert.throws(() => parseMotionProject(JSON.stringify({ ...project, layers: [{ ...layers[0], keyframes: layers[0].keyframes.toReversed() }] })))
})
