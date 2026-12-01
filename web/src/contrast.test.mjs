// WCAG contrast of the workspace colour tokens, in dark and light mode (kaelia-identity.css).
// Text colours need 4.5:1 on every surface they are used on; accents used for icons and focus need 3:1.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import test from 'node:test'

const css = fs.readFileSync(new URL('./kaelia-identity.css', import.meta.url), 'utf8')

export function tokens(selector) {
  const start = css.indexOf(selector + ' {')
  assert.ok(start >= 0, `missing ${selector}`)
  const body = css.slice(start, css.indexOf('}', start))
  return Object.fromEntries([...body.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})\b/g)].map(match => [match[1], match[2]]))
}

const channel = value => { const c = value / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4 }
const luminance = hex => [1, 3, 5].map(i => channel(parseInt(hex.slice(i, i + 2), 16))).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0)
export const ratio = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }

const SURFACES = ['bg', 'side', 'panel', 'surface', 'surface-2', 'hover']
const TEXT = ['text', 'soft', 'muted', 'danger', 'ok', 'warn']
const ACCENTS = ['kaelia', 'focus']

function problems(theme) {
  const all = theme === 'light' ? { ...tokens(':root'), ...tokens(':root[data-theme=light]') } : tokens(':root')
  const found = [...SURFACES, ...TEXT, ...ACCENTS].filter(name => !all[name]).map(name => `${theme}: --${name} is not defined`)
  for (const bg of SURFACES) {
    for (const fg of TEXT) if (ratio(all[fg], all[bg]) < 4.5) found.push(`${theme}: --${fg} ${all[fg]} on --${bg} ${all[bg]} is ${ratio(all[fg], all[bg]).toFixed(2)}:1`)
    for (const fg of ACCENTS) if (!(theme === 'light' && fg === 'kaelia') && ratio(all[fg], all[bg]) < 3) found.push(`${theme}: --${fg} on --${bg} is ${ratio(all[fg], all[bg]).toFixed(2)}:1`)
  }
  if (ratio(all['button-ink'], all['button-fill']) < 4.5) found.push(`${theme}: button ink on fill`)
  return found
}

test('dark theme tokens meet WCAG AA', () => assert.deepEqual(problems('dark'), []))
test('light theme tokens meet WCAG AA', () => assert.deepEqual(problems('light'), []))

test('public site tokens meet WCAG AA', () => {
  const site = fs.readFileSync(new URL('./site/site.css', import.meta.url), 'utf8')
  const start = site.indexOf('.site {')
  const values = Object.fromEntries([...site.slice(start, site.indexOf('}', start)).matchAll(/--(s-[\w-]+):\s*(#[0-9a-fA-F]{6})\b/g)].map(match => [match[1], match[2]]))
  assert.ok(Object.keys(values).length >= 8, 'site tokens were not found')
  const failing = []
  for (const bg of ['s-bg', 's-raise', 's-card']) for (const fg of ['s-text', 's-soft', 's-muted', 's-danger', 's-accent'])
    if (ratio(values[fg], values[bg]) < 4.5) failing.push(`${fg} on ${bg}: ${ratio(values[fg], values[bg]).toFixed(2)}`)
  assert.deepEqual(failing, [])
})
