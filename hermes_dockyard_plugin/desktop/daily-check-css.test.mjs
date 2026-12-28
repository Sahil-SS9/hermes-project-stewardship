// The Daily check's stylesheet: only the shell's colour tokens, in both themes, with no fallback colours
// (var(--dy-x, #abc) hides a missing token in dark mode), and only classes of its own.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { DAILY_CHECK_CSS } from './src/styles/daily-check-css.js'

const shell = readFileSync(fileURLToPath(new URL('./src/styles/dockyard-css.js', import.meta.url)), 'utf8')
const tokensOf = (selector) => {
  const start = shell.indexOf(`${selector} {`)
  assert.ok(start >= 0, `${selector} block exists`)
  return new Set([...shell.slice(start, shell.indexOf('\n}', start)).matchAll(/(--dy-[a-z0-9-]+)\s*:/g)].map((match) => match[1]))
}

test('every colour is a token that both themes define', () => {
  const used = [...new Set([...DAILY_CHECK_CSS.matchAll(/var\(\s*(--dy-[a-z0-9-]+)/g)].map((match) => match[1]))]
  assert.ok(used.length >= 6)
  for (const selector of ['.dockyard-root', '.dockyard-root[data-theme="dark"]']) assert.deepEqual(used.filter((token) => !tokensOf(selector).has(token)), [], selector)
  assert.doesNotMatch(DAILY_CHECK_CSS, /var\(--dy-[a-z0-9-]+\s*,/)
  assert.doesNotMatch(DAILY_CHECK_CSS, /#[0-9a-f]{3,8}\b|\brgba?\(|\bhsla?\(/i)
})

test('nothing needs --dy-bg to be a colour: it is transparent when the app matches Hermes', () => {
  assert.doesNotMatch(DAILY_CHECK_CSS, /:\s*var\(--dy-bg\)/)
})

test('every rule stays inside this tab', () => {
  const rules = DAILY_CHECK_CSS.replace(/\/\*.*?\*\//gs, '').replace(/@keyframes[^{]+\{[^}]*\}\s*\}/g, '')
  const selectors = [...rules.matchAll(/(?:^|[{}])\s*([^{}@]+?)\s*\{/g)].map((match) => match[1].trim())
  assert.ok(selectors.length > 80)
  assert.deepEqual(selectors.filter((selector) => !selector.split(/,(?![^(]*\))/).every((part) => part.trim().startsWith('.dockyard-root .dy-dc'))), [])
})
