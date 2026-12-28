// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
//
// The Daily check tab (approved by Sahil 27/12/2026): which screen is open, and the data it shows.
import { Fragment } from '../runtime/react.js'
import { useEffect } from '../runtime/react.js'
import { useRef } from '../runtime/react.js'
import { useState } from '../runtime/react.js'
import { api, emitToast } from '../runtime/context.js'
import { ErrorState, LoadingState } from '../lib/ui.js'
import { c, el, reason, TextLink } from './daily-check-bits.js'
import { Going, Today } from './daily-check-today.js'
import { OwnDialog, Project, Projects, Settings, Start } from './daily-check-setup.js'

const NARROW = 1000 // the width at which the list and the opened problem become two steps (daily-check-css.js)

export function DailyCheckView({ problem: wanted = null, onOpenSettings, onLeave }) {
  const problem = /^\d+$/.test(wanted ?? '') ? String(wanted) : null
  // Hermes owns the window's own history, so Back goes along a trail of this tab's.
  const [trail, setTrail] = useState([{ screen: 'today', problem, ask: problem, opened: Boolean(problem) }])
  const here = trail.at(-1)
  const go = (next) => setTrail((all) => [...all, next])
  const back = () => setTrail((all) => (all.length > 1 ? all.slice(0, -1) : [{ screen: 'today' }]))
  const adjust = (patch) => setTrail((all) => [...all.slice(0, -1), { ...all.at(-1), ...patch }])

  const [page, setPage] = useState(null)
  const [error, setError] = useState(null)
  const [adding, setAdding] = useState(null) // the project that gets a check of its own
  const [version, setVersion] = useState(0)
  const reload = () => setVersion((n) => n + 1)
  // `ask` is a problem somebody came for: the server says what became of it when it is not in the list any more.
  const asked = [here.day && `day=${here.day}`, here.first && 'first=true', here.ask && `problem=${here.ask}`].filter(Boolean).join('&')
  useEffect(() => {
    let current = true
    api(`/daily-check${asked ? `?${asked}` : ''}`).then((got) => { if (current) { setPage(got); setError(null) } }, (failure) => { if (current) setError(failure) })
    return () => { current = false }
  }, [asked, version, here.screen]) // coming back from another screen, something may have changed there

  // While a check runs, look again until it is done, then say how it went. The same while a bot has a task: its answer shows by itself.
  const running = Boolean(page?.running), ran = useRef(false)
  const atWork = page?.sections.some(({ items }) => items.some(({ task }) => ['queued', 'working'].includes(task?.state)))
  useEffect(() => {
    if (ran.current && !running && page?.looked && !here.first) emitToast(page.error ? 'danger' : 'success', page.error ? 'The check didn’t work.' : `Checked. ${page.headline}.`)
    ran.current = running
    if (!running && !atWork) return undefined
    const timer = window.setTimeout(reload, running ? 1500 : 10000)
    return () => window.clearTimeout(timer)
  }, [page, error])

  // A new screen starts at its top. So does a problem opened on a narrow panel, where it covers the list.
  const root = useRef(null), seen = useRef(null)
  useEffect(() => {
    const narrow = (root.current?.clientWidth ?? 0) <= NARROW, spot = `${trail.length}:${narrow && Boolean(here.opened)}`
    if (seen.current !== null && seen.current !== spot) root.current?.scrollIntoView({ block: 'start' })
    seen.current = spot
  }, [trail])

  const begun = () => { setTrail([{ screen: 'today', first: !page.looked }]); setPage({ ...page, on: true, running: page.running ?? { done: 0, total: 0, label: '' } }); reload() }
  const content = !page ? (error ? el(ErrorState, { error, onRetry: reload }) : el(LoadingState, {}))
    : here.screen === 'projects' ? el(Projects, { onBack: back, go })
      : here.screen === 'project' ? el(Project, { key: here.repo, repo: here.repo, time: page.settings.time, onBack: back, onAddOwn: setAdding, onProblem: (id) => go({ screen: 'today', problem: id, ask: id, opened: true }) })
        : here.screen === 'settings' ? el(Settings, { page, reload, onBack: back, go, onOpenSettings })
          : here.screen === 'start' || (!page.on && !page.looked) ? el(Start, { page, onBack: back, onBegun: begun, onLeave })
            : !page.looked ? el(Going, { page, reload })
              : el(Today, { page, here, adjust, go, reload })
  // What is on screen stays, but nobody should take it for the newest.
  const stale = page && error ? el('p', { className: c('notice'), role: 'alert' }, el('span', null, `This couldn’t be read just now, so it may be out of date. ${reason(error)}`), el(TextLink, { action: 'daily-reload', onClick: reload }, 'Try again')) : null
  // The dialog stands beside the tab: inside, it would be placed against the tab's own box and not the window.
  return el(Fragment, null, el('div', { className: 'dy-dc', ref: root, 'data-daily-check': here.screen }, stale, content),
    adding ? el(OwnDialog, { project: adding.project, time: page.settings.time, onClose: () => setAdding(null), onAdded: () => { setAdding(null); adding.done(); reload() } }) : null)
}
