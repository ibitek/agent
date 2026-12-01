import test from 'node:test'
import assert from 'node:assert/strict'
import { requestsVideoRender } from './videoIntent.js'

test('only direct video requests open the storyboard', () => {
  assert.equal(requestsVideoRender('Zrób mi krótki film o kawiarni.'), true)
  assert.equal(requestsVideoRender('Generate a short video about a cafe.'), true)
  assert.equal(requestsVideoRender('Jak działa generator filmów?'), false)
  assert.equal(requestsVideoRender('Zaplanuj film o kawiarni.'), false)
  assert.equal(requestsVideoRender('Build a video player.'), false)
  assert.equal(requestsVideoRender('Create a video editor.'), false)
  assert.equal(requestsVideoRender('Zrób animację otwierania menu.'), false)
  assert.equal(requestsVideoRender('Create an animation for the sidebar.'), false)
  assert.equal(requestsVideoRender('Create a video about a sidebar animation.'), true)
  assert.equal(requestsVideoRender('Create an animation of a whale swimming.'), true)
  assert.equal(requestsVideoRender('Wygeneruj film. Nie generuj go jeszcze.'), false)
})

test('loose Polish and English motion requests open AI motion, app work does not', async () => {
  const { videoStudioAction } = await import('./videoIntent.js')
  for (const text of ['wygerujesz mi jakis film motion? o logo 3d obracające się płynnie wokół własnej osi',
    'czy możesz zrobić animację 3d kostki', 'can you make a 3D animation of a spinning coin'])
    assert.equal(videoStudioAction(text, false)?.type, 'motion', text)
  assert.equal(videoStudioAction('zrób animację przycisku w komponencie React', false), null)
})

test('a bare animated-logo brief opens AI motion, questions about it do not', async () => {
  const { videoStudioAction } = await import('./videoIntent.js')
  for (const text of ['Logo z referencji w 3D: małe, lekko przechylone, z zaokrąglonymi krawędziami. Ciemne tło. Powoli obraca się w lewo i prawo. Pętla.',
    'A 3D logo slowly spinning on a dark background, seamless loop'])
    assert.equal(videoStudioAction(text, false)?.type, 'motion', text)
  for (const text of ['Jak zrobić logo 3D, które się obraca?', 'How do I animate a logo in Blender?',
    'Animacja logo w komponencie React', 'Popraw logo na stronie'])
    assert.equal(videoStudioAction(text, false), null, text)
})
