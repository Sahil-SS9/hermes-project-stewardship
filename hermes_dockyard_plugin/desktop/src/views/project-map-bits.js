// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
//
// Small pieces the project map's screens share. Self-contained on purpose: the
// map reads only its own endpoint and carries its own class names (dy-map-*),
// so the feature stays isolated from the other tabs and can be read or changed
// without touching them.
import { jsx, jsxs } from '../runtime/react.js'
import { api, emitToast } from '../runtime/context.js'

/** el('p', { className: 'x' }, 'text', child): an element with its children in reading order. */
export function el(tag, props, ...children) {
  const { key, ...rest } = props ?? {}
  if (!children.length) return jsx(tag, rest, key)
  return children.length === 1 ? jsx(tag, { ...rest, children: children[0] }, key) : jsxs(tag, { ...rest, children }, key)
}

/** The class names of this tab: c('row', sub && 'sub') is "dy-map-row dy-map-sub". */
export const c = (...names) => names.filter(Boolean).map((name) => `dy-map-${name}`).join(' ')

/** What went wrong, without the number the server puts before it. */
export const reason = (error) => {
  const text = String(error?.message ?? error).replace(/^\d{3}:\s*/, '')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export const TextLink = ({ onClick, action, children, disabled = false }) =>
  el('button', { type: 'button', className: c('textlink'), 'data-action': action, disabled, onClick }, children)

export const Back = ({ onBack, label = 'Back' }) =>
  el('div', { className: c('back') }, el(TextLink, { action: 'map-back', onClick: onBack }, label))

/** Ask the map's backend to change something. Says so when it did not work. */
export async function change(path, method, body) {
  try {
    await api(`/project-map${path}`, { method, body, quiet: true })
    return true
  } catch (error) {
    emitToast('danger', reason(error))
    return false
  }
}

/** A day, as the map shows a change's time: the date part of what git recorded. */
export const day = (iso) => {
  const text = String(iso ?? '')
  return text.length >= 10 ? text.slice(0, 10) : text
}

/** A short form of a commit sha, for labels. */
export const short = (sha) => String(sha ?? '').slice(0, 12)
