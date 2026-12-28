// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
//
// The Daily check's other screens: the first time, every project, one project, and the settings.
import { Fragment } from '../runtime/react.js'
import { useEffect } from '../runtime/react.js'
import { useRef } from '../runtime/react.js'
import { useState } from '../runtime/react.js'
import { api } from '../runtime/context.js'
import { Button, ErrorState, LoadingState, useDialogFocusManager } from '../lib/ui.js'
import { Back, c, change, count, el, icon, Mini, newsOf, often, Out, reason, Switch, TextLink } from './daily-check-bits.js'

const FIRST = 8
const quiet = { fontSize: 14, color: 'var(--dc-quiet)' }

/** Read one address of the daily check, again while `again(answer)` says so. */
function useAnswer(path, again = () => false) {
  const [answer, setAnswer] = useState(null)
  const [error, setError] = useState(null)
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let current = true
    let timer = null
    api(`/daily-check${path}`).then((got) => {
      if (!current) return
      setAnswer(got); setError(null)
      if (again(got)) timer = window.setTimeout(() => setVersion((n) => n + 1), 900)
    }, (failure) => { if (current) setError(failure) })
    return () => { current = false; window.clearTimeout(timer) }
  }, [path, version])
  return [answer, error, () => setVersion((n) => n + 1), setAnswer]
}

export function Start({ page, onBack, onBegun, onLeave }) {
  const [listed, error, reload] = useAnswer('/projects', (got) => got.search.state === 'searching')
  const [picked, setPicked] = useState(null)
  const [all, setAll] = useState(false)
  const [typed, setTime] = useState(null)
  const time = typed ?? page.settings.time
  const [busy, setBusy] = useState(false)
  const state = listed?.search.state, again = page.on || page.looked
  const find = async () => { if (await change('/find', 'POST')) reload() }
  // Opening this page is the wish to see your projects, today's new one included; asking GitHub for the list is the only thing it does by itself.
  const asked = useRef(false)
  useEffect(() => {
    if (!listed || asked.current) return
    asked.current = true
    if (listed.can_write && state !== 'searching') find()
  }, [listed])
  if (error) return el(ErrorState, { error, onRetry: reload })
  const own = (listed?.projects ?? []).filter((project) => !project.fork), forks = (listed?.projects ?? []).filter((project) => project.fork)
  const chosen = picked ?? new Set((again ? [...own, ...forks].filter((project) => project.watched) : own).map((project) => project.repo))
  const flip = (repo) => { const next = new Set(chosen); if (!next.delete(repo)) next.add(repo); setPicked(next) }
  const ticked = own.filter((project) => chosen.has(project.repo)).length, without = own.filter((project) => !project.has_builds).length
  const begin = async () => { setBusy(true); if (await change('/start', 'POST', { projects: [...chosen], time })) onBegun(); else setBusy(false) }
  const pick = (project) => el('li', { key: project.repo }, el('label', null,
    el('input', { type: 'checkbox', checked: chosen.has(project.repo), onChange: () => flip(project.repo) }), el('strong', { title: project.repo }, project.name), el('small', null, project.worked_on)))
  const list = own.length || forks.length ? el(Fragment, null,
    el('div', { className: c('pick-head') }, el('h3', null, `${count(own.length, 'project')} you worked on lately`),
      el(TextLink, { action: 'daily-tick', onClick: () => setPicked(new Set([...(ticked < own.length ? own.map((project) => project.repo) : []), ...forks.map((project) => project.repo).filter((repo) => chosen.has(repo))])) }, ticked < own.length ? 'Tick all' : 'Untick all')),
    el('div', { className: c('cols'), 'aria-hidden': true }, el('span', null, 'Project'), el('span', null, 'Last worked on')),
    el('ul', { className: c('picks') }, (all ? own : own.slice(0, FIRST)).map(pick)),
    all || own.length <= FIRST ? null : el('p', { style: { marginTop: 10 } }, el(TextLink, { action: 'daily-show-all', onClick: () => setAll(true) }, `Show the other ${own.length - FIRST}`)),
    forks.length ? el('details', { style: { marginTop: 20 } }, el('summary', null, `${count(forks.length, 'copy', 'copies')} of other people’s projects (forks), left out`), el('ul', { className: c('picks'), style: { marginTop: 8 } }, forks.map(pick))) : null,
    state === 'searching' ? el('p', { role: 'status', style: { ...quiet, marginTop: 14 } }, 'Looking for new projects…')
      : state === 'failed' ? el('p', { role: 'alert', style: { ...quiet, marginTop: 14 } }, `New projects couldn’t be looked up. ${listed.search.message}`) : null)
    : state === 'failed' ? el(Fragment, null, el('h3', { style: { marginTop: 0 } }, 'Your projects can’t be read yet'), el('p', { role: 'alert' }, listed.search.message), el('div', { className: c('do') }, el(Button, { action: 'daily-find', onClick: find, children: 'Try again' })))
      : state === 'done' ? el(Fragment, null, el('h3', { style: { marginTop: 0 } }, 'No projects found'), el('p', null, 'You haven’t worked on a project on GitHub in the last 45 days.'))
        : el('p', { role: 'status', style: quiet }, 'Reading your projects from GitHub…')
  return el(Fragment, null, again ? el(Back, { onBack }) : null,
    el('header', { className: c('head') }, el('div', null, el('h1', null, again ? 'Which projects should I check?' : 'Shall I check on your projects every morning?'),
      el('p', null, again ? 'A new project of yours joins by itself. You can change that in the settings.'
        : 'You hear from me when something breaks, or when somebody is waiting for you: here in the app, and on Discord if you like. On quiet days you hear nothing.'))),
    el('div', { className: c('first') }, el('section', { className: c('page'), 'aria-label': 'Your projects' }, list),
      el('section', { className: c('page'), 'aria-label': 'What it does' }, el('h3', { style: { marginTop: 0 } }, 'What gets checked'),
        el('ul', { className: c('two-things') },
          el('li', null, icon('hammer'), el('span', null, el('b', null, 'Builds. '), 'GitHub tests your changes. Did the newest test on the main branch pass?')),
          el('li', null, icon('message-circle'), el('span', null, el('b', null, 'Replies. '), `Has somebody waited more than ${page.settings.wait_days} days for your answer?`))),
        without ? el('p', { style: { ...quiet, marginTop: 12 } }, `${without} of these projects ${without === 1 ? 'has' : 'have'} no builds, so there it only looks for replies.`) : null,
        el('h3', null, 'What it needs'),
        el('ul', { className: c('two-things') },
          el('li', null, icon('eye'), el('span', null, 'It only reads. It uses the GitHub sign-in this computer already has, and changes nothing there.')),
          el('li', null, icon('zap-off'), el('span', null, 'No AI, so it costs nothing to run.'))),
        el('label', { className: c('when') }, often(time) === 'every morning' ? 'Every morning at' : 'Every day at', el('input', { type: 'time', value: time, onChange: (event) => setTime(event.target.value || '07:00') })),
        el('p', { style: { ...quiet, margin: '-10px 0 20px' } }, 'If this computer is off then, it checks as soon as it is on again.'),
        el('div', { className: c('acts') },
          el(Button, { action: 'daily-start', variant: 'primary', disabled: busy || !chosen.size || !listed?.can_write, onClick: begin, children: `Check ${count(chosen.size, 'project')} ${often(time)}` }),
          again ? null : el(TextLink, { action: 'daily-not-now', onClick: onLeave }, 'Not now')),
        el('p', { style: { ...quiet, marginTop: 14 } }, again ? 'It checks them right away.' : 'The first check starts right away. It also shows you what happened in the last 60 days.'))))
}

export function Projects({ onBack, go }) {
  const [listed, error, reload] = useAnswer('/projects')
  const [find, setFind] = useState('')
  if (error) return el(ErrorState, { error, onRetry: reload })
  if (!listed) return el(LoadingState, {})
  const watched = listed.projects.filter((project) => project.watched), shown = watched.filter((project) => project.repo.toLowerCase().includes(find.trim().toLowerCase()))
  return el(Fragment, null, el(Back, { onBack }),
    el('header', { className: c('head') }, el('div', null, el('h1', null, count(watched.length, 'project')), el('p', null, 'Each strip is 60 days. The bright part shows when something was wrong.')),
      el('div', { className: c('acts') }, el(Button, { action: 'daily-pick', onClick: () => go({ screen: 'start' }), children: 'Add or remove projects' }))),
    el('div', { className: c('find') }, el('input', { type: 'search', placeholder: 'Find a project', 'aria-label': 'Find a project', value: find, onChange: (event) => setFind(event.target.value) })),
    shown.length ? el('ul', { className: c('all') }, shown.map((project) => el('li', { key: project.repo }, el('button', { type: 'button', className: c('line'), 'data-repo': project.repo, onClick: () => go({ screen: 'project', repo: project.repo }) },
      el('strong', { title: project.repo }, project.name), el(Mini, { days: project.strip }),
      el('span', { className: c('word', project.builds_bad && 'bad') }, project.builds), el('span', { className: c('word', project.waiting_bad && 'bad') }, project.waiting)))))
      : el('p', { style: quiet }, 'No project has that name.'))
}

/** Allow one command for one project. The words say what it means, because this is the one thing here that runs something. */
export function OwnDialog({ project, time, onClose, onAdded }) {
  const [owner, name] = project.repo.split('/').map(encodeURIComponent)
  const [folder, setFolder] = useState(project.own.folder)
  const [command, setCommand] = useState(project.own.command)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  useDialogFocusManager('[data-daily-own]')
  const sent = useRef(false) // Enter can come twice before the button is switched off, and every request runs the command
  const add = async (event) => {
    event.preventDefault()
    if (sent.current) return
    sent.current = true
    setBusy(true); setError(null)
    try { await api(`/daily-check/projects/${owner}/${name}/own`, { method: 'PUT', body: { folder, command }, quiet: true }); onAdded() } catch (failure) { sent.current = false; setError(reason(failure)); setBusy(false) }
  }
  // Two lines each: whoever allows this has to see the whole folder and the whole command.
  const field = (label, value, set, more) => el('label', null, label, el('textarea', { rows: 2, value, spellCheck: false, autoComplete: 'off', onChange: (event) => set(event.target.value.replace(/\n/g, '')),
    onKeyDown: (event) => { if (event.key === 'Enter') { event.preventDefault(); event.currentTarget.form.requestSubmit() } }, ...more }))
  return el('section', { className: 'dockyard-modal-layer', 'data-daily-own': true, onKeyDown: (event) => { if (event.key === 'Escape' && !busy) { event.stopPropagation(); onClose() } } },
    el('form', { className: `dockyard-modal ${c('dialog')}`, role: 'dialog', 'aria-modal': true, 'aria-labelledby': 'dy-dc-own-title', onSubmit: add },
      el('h2', { id: 'dy-dc-own-title' }, `Run the tests of ${project.name} ${often(time)}`),
      el('p', null, 'This command runs on your computer, in the project’s own folder, for 10 minutes at most.'),
      el('p', { className: c('warn') }, 'Only allow it for projects you trust. Tests can do whatever your account can.'),
      field('Folder on this computer', folder, setFolder, { placeholder: 'The full path of your copy' }), field('Command', command, setCommand, { placeholder: 'For example: npm test' }),
      error ? el('p', { role: 'alert', className: c('alert') }, error) : null,
      el('div', { className: 'dockyard-modal-actions' }, el(Button, { action: 'daily-own-cancel', disabled: busy, onClick: onClose, children: 'Cancel' }),
        el('button', { type: 'submit', className: 'dockyard-button primary', 'data-action': 'daily-own-allow', disabled: busy || !folder.trim() || !command.trim() }, busy ? 'Adding…' : 'Allow and add'))))
}

export function Project({ repo, time, onBack, onProblem, onAddOwn }) {
  const path = `/projects/${repo.split('/').map(encodeURIComponent).join('/')}`
  const [project, error, reload] = useAnswer(path, (got) => got.own.running)
  if (error) return el(ErrorState, { error, onRetry: reload })
  if (!project) return el(LoadingState, {})
  const set = async (body, done) => { if (await change(path, 'PUT', body, done)) reload() }
  const checked = (name, key, text) => {
    const off = project.off[key], here = project.skip.includes(key)
    return el('li', { key }, el('strong', null, name), el('p', null, `${off ?? text} `,
      project.watched && (here || !off) ? el('span', { className: c('soft') }, el(TextLink, { action: `daily-${here ? 'check' : 'skip'}-${key}`, disabled: !project.can_write, onClick: () => set({ [key]: here }) }, here ? 'Check them again' : 'Stop checking them')) : null))
  }
  const own = project.own, may = project.can_write && project.watched
  const run = async () => { if (await change(`${path}/own/run`, 'POST')) reload() }
  const remove = async () => { if (await change(`${path}/own`, 'DELETE', undefined, 'It doesn’t run any more.')) reload() }
  const ownCheck = el('li', { key: 'own' }, el('strong', null, 'Your own check'), own.set
    ? el(Fragment, null, el('p', null, own.off ? `${own.off} ` : 'Runs ', el('code', null, own.command), own.off ? ' only runs when you start it here. ' : ` ${often(time)} in ${own.folder}. `, el('span', { role: 'status' }, own.running ? 'It is running now…' : own.text)),
      el('div', { className: c('acts'), style: { marginTop: 8, gap: '4px 22px' } }, el(TextLink, { action: 'daily-own-run', disabled: !may || own.running, onClick: run }, 'Run it now'), project.skip.includes('own') ? el(TextLink, { action: 'daily-check-own', disabled: !may, onClick: () => set({ own: true }) }, 'Switch it on again') : null, el(TextLink, { action: 'daily-own-remove', disabled: !may, onClick: remove }, 'Remove it')))
    : el(Fragment, null, el('p', null, `None yet. You can have its tests run ${often(time)}, on this computer.`),
      el('div', { className: c('acts'), style: { marginTop: 10 } }, el(Button, { action: 'daily-own-add', disabled: !may, onClick: () => onAddOwn({ project, done: reload }), children: 'Add a check' }))))
  return el(Fragment, null, el(Back, { onBack }),
    el('header', { className: c('head') }, el('div', null, el('h1', null, project.name), el('p', null, project.about ?? 'No description on GitHub.')), el('div', { className: c('acts') }, el(Out, { href: project.url, button: true }, 'Open on GitHub'))),
    el('section', { className: c('page') },
      el('h3', { style: { marginTop: 0 } }, project.problems.length ? 'What is wrong' : project.state.title),
      project.problems.length ? el('ul', { className: c('list') }, project.problems.map((problem) => el('li', { key: problem.id }, el('button', { type: 'button', className: c('row'), 'data-problem': problem.id, onClick: () => onProblem(String(problem.id)) },
        icon({ reply: 'message-circle', own: 'square-check-big' }[problem.kind] ?? 'hammer'), el('strong', null, problem.title), el('span', { className: c('age') }, problem.since), el('span', { className: c('is') }, problem.facts)))))
        : el('p', null, project.state.text),
      el('h3', null, 'What gets checked'),
      el('ul', { className: c('each') },
        checked('Builds', 'builds', project.builds_named.length ? `${count(project.builds_named.length, 'build')}: ${project.builds_named.join(', ')}.` : project.has_builds ? 'No build has run lately.' : 'This project has no builds on GitHub.'),
        checked('Replies', 'replies', `${project.waiting}.`), ownCheck),
      el('h3', null, 'The last 60 days'), el(Mini, { days: project.strip }),
      el('p', { style: { ...quiet, marginTop: 8, fontSize: 13.5 } }, el('span', { className: c('key', 'wrong') }, 'something was wrong'), ' ', el('span', { className: c('key', 'ok') }, 'nothing found')),
      el('div', { className: c('do') }, el(TextLink, { action: 'daily-watch', disabled: !project.can_write, onClick: () => set({ watched: !project.watched }, project.watched ? `${project.name} is not checked any more.` : `${project.name} is checked from the next daily check on.`) },
        project.watched ? 'Stop checking this project' : 'Check this project again'))))
}

/** The message somebody would have got on a day with news: the same words that go to Discord. */
function Example({ page }) {
  const news = page.strip.filter(newsOf), [picked, setPicked] = useState(null)
  const day = picked ?? news.at(-1)?.day, [told] = useAnswer(day ? `?day=${day}` : '')
  if (!news.length) return el('aside', { className: c('message') }, el('p', null, 'There was no news in the last 60 days, so there is no message to show.'))
  const items = told?.day === day ? told.message : []
  return el('aside', { className: c('message') },
    el('p', null, 'The message you would have got on ', el('select', { 'aria-label': 'Pick a day', value: day, onChange: (event) => setPicked(event.target.value) }, news.map((one) => el('option', { key: one.day, value: one.day }, one.name)))),
    items.length ? el('div', { className: c('bubble') }, el('b', null, `Project Stewardship: ${count(items.length, 'new problem')}`), el('ul', null, items.map((item, index) => el('li', { key: index }, `${item.project}: ${item.text}`)))) : null,
    el('p', { style: { marginTop: 14 } }, `That is one of ${count(news.length, 'message')} in 60 days.`))
}

export function Settings({ page, reload, onBack, go, onOpenSettings }) {
  const [settings, setSettings] = useState(page.settings)
  const line = useRef(Promise.resolve()), pending = useRef(0), waitDays = useRef(null)
  // What is really set, also when it was changed somewhere else. Not while a click from here is on its way: that is newer.
  useEffect(() => {
    if (pending.current) return
    setSettings(page.settings)
    if (waitDays.current && !waitDays.current.matches(':focus')) waitDays.current.value = page.settings.wait_days
  }, [page])
  // One after another, so that the last click is also the last to arrive.
  const save = (patch) => {
    setSettings((now) => ({ ...now, ...patch, checks: { ...now.checks, ...patch.checks }, tell: { ...now.tell, ...patch.tell } }))
    pending.current += 1
    line.current = line.current.then(async () => {
      await change('/settings', 'PATCH', patch)
      pending.current -= 1
      if (!pending.current) reload()
    })
  }
  const can = page.can_write
  const item = (name, text, control) => el('li', null, el('div', null, el('strong', null, name), el('p', null, text)), control)
  const flip = (name, on, patch) => el(Switch, { name, on, disabled: !can, onChange: (value) => save(patch(value)) })
  return el(Fragment, null, el(Back, { onBack }),
    el('header', { className: c('head') }, el('div', null, el('h1', null, 'What gets checked'), el('p', null, `${count(page.counts?.total ?? 0, 'project')}, ${often(settings.time)}. Changes are saved right away.`)),
      el('div', { className: c('acts') }, el(Button, { action: 'daily-pick', onClick: () => go({ screen: 'start' }), children: 'Add or remove projects' }))),
    el('div', { className: c('settings') }, el('div', null,
      el('h3', null, 'Checks'), el('ul', { className: c('set') },
        item('Builds', 'The newest build on the main branch passes. A build that GitHub never started doesn’t count.', flip('Builds', settings.checks.builds, (builds) => ({ checks: { builds } }))),
        item('Replies', el(Fragment, null, 'Nobody has waited longer than ', el('input', { ref: waitDays, type: 'number', min: 1, max: 60, defaultValue: settings.wait_days, 'aria-label': 'Days', disabled: !can, style: { width: 66, minHeight: 32 },
          onChange: (event) => { const days = Number(event.target.value); if (Number.isInteger(days) && days >= 1 && days <= 60) save({ wait_days: days }) },
          onBlur: (event) => { event.target.value = settings.wait_days } }), ' days for your answer.'), flip('Replies', settings.checks.replies, (replies) => ({ checks: { replies } }))),
        item('Your own checks', 'Tests you set for a project. You add them on that project’s page.', flip('Your own checks', settings.checks.own, (own) => ({ checks: { own } }))),
        item('New projects', 'A new project of yours joins by itself. Copies of other people’s projects don’t.', flip('New projects', settings.follow_new, (follow) => ({ follow_new: follow })))),
      el('h3', null, 'When'), el('ul', { className: c('set') },
        item(often(settings.time) === 'every morning' ? 'Every morning' : 'Every day', 'If this computer is off then, it checks as soon as it is on again.', el('input', { type: 'time', value: settings.time, 'aria-label': 'Time', disabled: !can, onChange: (event) => { if (event.target.value) save({ time: event.target.value }) } }))),
      el('h3', null, 'How you hear about it'), el('ul', { className: c('set') },
        item('In the app', 'On this tab and in Notifications.', el('span', { style: quiet }, 'Always on')),
        item('Pop-up on this computer', 'Only when something is new.', flip('Pop-up', settings.tell.popup, (popup) => ({ tell: { popup } }))),
        item('Discord', el(Fragment, null, 'Only when something is new, in the channel your other alerts use. ', el(TextLink, { action: 'daily-discord', onClick: onOpenSettings }, 'How to set that up')), flip('Discord', settings.tell.discord, (discord) => ({ tell: { discord } })))),
      el('p', { style: { marginTop: 20 } }, el(TextLink, { action: settings.on ? 'daily-off' : 'daily-on', disabled: !can, onClick: () => save({ on: !settings.on }) }, settings.on ? 'Switch the daily check off' : 'Switch the daily check on'))),
    el('div', null, el('h3', null, 'Example'), el(Example, { page }))))
}
