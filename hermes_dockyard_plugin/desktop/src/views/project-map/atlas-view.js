// The approved Project map screens (Option A), mounted inside the Desktop plugin.
// The drawing, layout and interaction code is the signed-off screen code (atlas-body.js); this file
// only feeds it the project's real Atlas data from the backend and hands back its listeners on exit.
// A verified chat opens through Hermes Desktop's own session door (host.openSession); a task opens on
// the map's own task screen, read from the map's board through the backend.
import { Fragment, useEffect, useRef, useState } from '../../runtime/react.js'
import { jsx, jsxs } from '../../runtime/react.js'
import { host } from '@hermes/plugin-sdk'
import { api, _os } from '../../runtime/context.js'
import { Back, c, el, reason } from '../project-map-bits.js'
import { ATLAS_SPRITE } from './atlas-icons.js'
import { mountAtlas } from './atlas-body.js'

const SHELL = `
<div class="strip"><div><h1 id="title"></h1><p id="story"></p></div><div class="acts">
<div class="seg mode" role="group" aria-label="View"><button type="button" data-mode="simple">Simple</button><button type="button" data-mode="technical">Technical</button></div>
<button type="button" class="dockyard-button" id="star">☆ Add to favourites</button>
<button type="button" class="dockyard-button" id="walk"><svg class="i" aria-hidden="true"><use href="#i-play"/></svg><span>Walk me through it</span></button>
<button type="button" class="dockyard-button" id="big"><svg class="i" aria-hidden="true"><use href="#i-maximize-2"/></svg><span>Full screen</span></button>
</div></div>
<div id="map" class="map"></div>
<select id="project" hidden></select><select id="theme" hidden></select><select id="font" hidden></select>
<dialog id="dialog"></dialog><p class="toast-map" id="toast" role="status" hidden></p>`

// A verified chat opens in Hermes Desktop's own chat, on the profile that opened it when that is known.
// Every way it cannot open says so plainly; nothing here pretends to have navigated.
async function openChat(target) {
  const id = String(target?.id ?? '').trim()
  if (!id) return { opened: false, why: 'This change is not linked to a chat.' }
  if (typeof host?.openSession !== 'function') {
    return { opened: false, why: 'This version of Hermes Desktop cannot open a chat from the project map. Update Hermes Desktop.' }
  }
  try {
    const options = target?.profile ? { profile: String(target.profile) } : {}
    await host.openSession(id, options)
    return { opened: true }
  } catch (error) {
    return { opened: false, why: 'That chat could not be opened here. It may belong to another profile, or have been deleted.' }
  }
}

const STATE_WORDS = { waiting: 'waiting for a person to hand it on', queued: 'queued', working: 'being worked on',
  stuck: 'stuck', review: 'in review', done: 'done' }

// The task a change names, read from the map's own board. One level down from the map; Back returns to it.
function TaskPanel({ pid, task, onBack }) {
  const [state, setState] = useState({ task: null, error: null })
  const id = task?.id ?? null
  const change = task?.change ?? null
  useEffect(() => {
    let live = true
    if (!id) { setState({ task: null, error: null }); return undefined }
    setState({ task: null, error: null })
    const query = new URLSearchParams({ task: id })
    if (change) query.set('change', change)
    api(`/project-map/projects/${encodeURIComponent(pid)}/task?${query.toString()}`).then(
      (got) => { if (live) setState({ task: got?.task ?? null, error: null }) },
      (error) => { if (live) setState({ task: null, error }) },
    )
    return () => { live = false }
  }, [pid, id, change])

  const back = el(Back, { onBack, label: 'Back to the map' })
  const head = el('div', { className: c('head') }, el('h1', { className: c('title') }, state.task?.title || task?.title || 'Task'))
  if (!id) {
    return el('div', { className: c('root'), 'data-map-task': 'missing' }, back, head,
      el('p', { className: c('notice'), role: 'alert' }, 'This change names no task here, so there is nothing to open.'))
  }
  if (state.error) {
    return el('div', { className: c('root'), 'data-map-task': 'error' }, back, head,
      el('p', { className: c('notice'), role: 'alert' }, reason(state.error)),
      el('p', { className: c('note') }, 'The task was not opened.'))
  }
  if (!state.task) {
    return el('div', { className: c('root'), 'data-map-task': 'loading' }, back, head,
      el('p', { className: c('note') }, 'Reading the task\u2026'))
  }
  const found = state.task
  const words = STATE_WORDS[found.state] || String(found.state || 'on the board')
  const withBot = found.bot ? `, with ${found.bot}` : ''
  return el('div', { className: c('root'), 'data-map-task': found.id }, back, head,
    el('p', { className: c('note') }, `On Hermes\u2019s board \u201cProject map\u201d: ${words}${withBot}.`),
    el('p', { className: c('note') }, 'The map reads this task as it stands; nothing is started from here.'))
}

export function AtlasView({ pid }) {
  const [state, setState] = useState({ data: null, error: null })
  const [task, setTask] = useState(null)
  const holder = useRef(null)
  const taskIds = useRef({})
  const taskTitles = useRef({})
  const returnTo = useRef({ scroll: 0, focus: null })

  useEffect(() => {
    let live = true
    setState({ data: null, error: null })
    api(`/project-map/projects/${encodeURIComponent(pid)}/atlas`).then(
      (data) => { if (live) setState({ data, error: null }) },
      (error) => { if (live) setState({ data: null, error }) },
    )
    return () => { live = false }
  }, [pid])

  useEffect(() => {
    const box = holder.current
    if (!state.data || !box) return undefined
    const cleanups = []
    const spriteDoc = new DOMParser().parseFromString(`<svg xmlns="http://www.w3.org/2000/svg" style="display:none" aria-hidden="true">${ATLAS_SPRITE}</svg>`, 'image/svg+xml')
    box.replaceChildren(document.importNode(spriteDoc.documentElement, true))
    const root = document.createElement('div')
    root.className = 'dockyard-root'
    const outer = box.closest('.dockyard-root')
    const light = outer?.getAttribute('data-theme') === 'light'
    root.setAttribute('data-theme', light ? 'light' : 'dark')
    root.setAttribute('data-dy-theme', light ? 'caffeine' : 'ember')
    root.setAttribute('data-dy-art', 'true')
    root.setAttribute('data-dy-font', outer?.getAttribute('data-dy-font') || 'jetbrains-mono')
    const shellDoc = new DOMParser().parseFromString(SHELL, 'text/html')
    root.replaceChildren(...[...shellDoc.body.childNodes].map((child) => document.importNode(child, true)))
    box.append(root)
    // The tasks that already name a change, as the board reads them: the rail shows the task, or offers one.
    const project = state.data.projects?.[0] ?? { id: pid, changes: [] }
    const tasks = {}
    const ids = {}
    for (const one of project.changes ?? []) {
      if (one.task) {
        const key = `${project.id}/${one.from ?? 'other'}`
        tasks[key] = one.task.title || one.task.id
        ids[key] = one.task.id
      }
    }
    taskIds.current = ids
    taskTitles.current = tasks
    try {
      mountAtlas({
        data: state.data,
        root,
        byId: (id) => root.querySelector(`#${id}`),
        loadCode: (id) => api(`/project-map/projects/${encodeURIComponent(id)}/atlas/code`),
        onUnmount: (fn) => cleanups.push(fn),
        tasks,
        openChat,
        // The Desktop's own clipboard; a window without one is told so instead of a false "copied".
        copyText: async (text) => {
          if (typeof _os?.writeClipboard !== 'function') return false
          try {
            await _os.writeClipboard(String(text))
            return true
          } catch {
            return false
          }
        },
        // The task the change names, on the map's own task screen. The map stays mounted behind it, so
        // Back returns to the very same part, opened change, task and navigation state.
        openTask: (group) => {
          returnTo.current = {
            scroll: typeof window !== 'undefined' ? window.scrollY : 0,
            focus: typeof document !== 'undefined' ? document.activeElement : null,
          }
          const key = group?.key
          setTask({ id: taskIds.current[key] ?? null, change: group?.list?.[0]?.id ?? null,
            title: taskTitles.current[key] ?? null })
        },
        // The task made from the map is associated with the group straight away, so Make a task is not
        // offered again even after Back from its screen.
        makeTask: async (group, title) => {
          const sha = group?.list?.[0]?.id
          if (!sha) return null
          const body = title ? { sha, title } : { sha }
          const made = await api(`/project-map/projects/${encodeURIComponent(pid)}/task`,
            { method: 'POST', body, quiet: true })
          const key = `${project.id}/${group?.list?.[0]?.from ?? 'other'}`
          if (made?.task_id) {
            taskIds.current[key] = made.task_id
            taskTitles.current[key] = `waiting on the project map board (${made.task_id})`
          }
          return { id: made?.task_id, title: `waiting on the project map board (${made?.task_id ?? 'new'})` }
        },
        // A part's display name is saved in the app's own store, never written into the project.
        renamePart: async (part, name) => {
          const saved = await api(`/project-map/projects/${encodeURIComponent(pid)}/name`,
            { method: 'PUT', body: { part, name }, quiet: true })
          if (saved?.names && state.data.projects?.[0]) state.data.projects[0].names = saved.names
          return saved
        },
        // Starred drawings are the signed-in person's own preference in the app's store, not browser storage.
        loadFavourites: async () => {
          const got = await api(`/project-map/projects/${encodeURIComponent(pid)}/favourites`, { quiet: true })
          return Array.isArray(got?.favourites) ? got.favourites : []
        },
        setFavourite: async (drawing, starred) => {
          const got = await api(`/project-map/projects/${encodeURIComponent(pid)}/favourites`,
            { method: 'PUT', body: { drawing, starred }, quiet: true })
          return Array.isArray(got?.favourites) ? got.favourites : []
        },
      })
    } catch (failure) {
      box.replaceChildren()
      setState({ data: null, error: failure })
    }
    return () => {
      for (const fn of cleanups.reverse()) {
        try { fn() } catch { /* leaving the tab: a listener that is already gone is fine */ }
      }
      box.replaceChildren()
    }
  }, [state.data]) // eslint-disable-line react-hooks/exhaustive-deps -- the data is the whole input

  if (state.error) {
    return jsx('p', { className: 'hps-atlas-error', role: 'alert',
      children: 'The project map could not be read just now. Try again in a moment.' })
  }
  const backToMap = () => {
    setTask(null)
    const restore = () => {
      const here = returnTo.current
      if (typeof window !== 'undefined') window.scrollTo(0, here.scroll)
      if (here.focus && here.focus.isConnected && typeof here.focus.focus === 'function') {
        here.focus.focus({ preventScroll: true })
      }
    }
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(restore)
    else setTimeout(restore, 0)
  }
  return jsxs(Fragment, { children: [
    jsx('div', { className: 'hps-atlas', 'data-atlas-project': pid, ref: holder,
      hidden: task ? true : undefined, style: task ? { display: 'none' } : undefined }),
    task ? jsx(TaskPanel, { pid: pid, task: task, onBack: backToMap }) : null,
  ] })
}
