// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
//
// Small pieces the Daily check's screens share.
import { jsx, jsxs } from '../runtime/react.js'
import { api, emitToast } from '../runtime/context.js'
import { Icon } from '../lib/ui.js'

/** el('p', { className: 'x' }, 'text', child): an element with its children in reading order. */
export function el(tag, props, ...children) {
  const { key, ...rest } = props ?? {}
  if (!children.length) return jsx(tag, rest, key)
  return children.length === 1 ? jsx(tag, { ...rest, children: children[0] }, key) : jsxs(tag, { ...rest, children }, key)
}

/** The class names of this tab: c('row', sub && 'sub') is "dy-dc-row dy-dc-sub". */
export const c = (...names) => names.filter(Boolean).map((name) => `dy-dc-${name}`).join(' ')
export const count = (n, word, many = `${word}s`) => `${n} ${n === 1 ? word : many}`
/** What was told on a day of the strip; empty when that was nothing. */
export const newsOf = (day) => [day.new && count(day.new, 'new problem'), day.reminders && count(day.reminders, 'reminder')].filter(Boolean).join(' and ')
export const icon = (name) => el(Icon, { name })
/** "every morning" for a time before noon. */
export const often = (time) => (time < '12:00' ? 'every morning' : 'every day')

export const TextLink = ({ onClick, action, children, disabled = false }) => el('button', { type: 'button', className: c('textlink'), 'data-action': action, disabled, onClick }, children)

/** A link to GitHub. Without an address there is nothing to show. */
export const Out = ({ href, button = false, primary = false, children }) => (href
  ? el('a', { className: button ? `dockyard-button${primary ? ' primary' : ''}` : c('textlink'), href, target: '_blank', rel: 'noopener noreferrer' }, children)
  : null)

export const Back = ({ onBack }) => el('div', { className: c('back') }, el(TextLink, { action: 'daily-back', onClick: onBack }, 'Back'))

export const Switch = ({ name, on, onChange, disabled = false }) => el('button', {
  type: 'button', role: 'switch', className: c('switch-on'), 'aria-label': name, 'aria-checked': Boolean(on), disabled, onClick: () => onChange(!on) })

/** Sixty days as one strip, "0010…": bright where something was wrong. The gaps between the days are painted over it. */
export function Mini({ days }) {
  const runs = [...String(days ?? '').matchAll(/0+|1+/g)].map((run) => run[0])
  return el('span', { className: c('mini'), 'aria-hidden': true }, runs.map((run, index) => el('i', { key: index, className: run[0] === '1' ? c('bad') : undefined, style: { flexGrow: run.length } })))
}

/** What went wrong, without the number the server puts before it. */
export const reason = (error) => {
  const text = String(error?.message ?? error).replace(/^\d{3}:\s*/, '')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** Ask the server to change something. Says so when it did not work, and answers whether it did. */
export async function change(path, method, body, done) {
  try {
    await api(`/daily-check${path}`, { method, body, quiet: true })
  } catch (error) {
    emitToast('danger', reason(error))
    return false
  }
  if (done) emitToast('success', done)
  return true
}
