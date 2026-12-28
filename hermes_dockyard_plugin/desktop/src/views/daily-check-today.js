// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
//
// The Daily check's main screen: one day, what is wrong on the left, the one you opened on the right.
// Every sentence about a problem comes from the server (daily/words.py), so the app, the terminal and Discord agree.
import { Fragment } from '../runtime/react.js'
import { useState } from '../runtime/react.js'
import { emitToast } from '../runtime/context.js'
import { Button } from '../lib/ui.js'
import { c, change, count, el, icon, newsOf, Out, TextLink } from './daily-check-bits.js'

const ICONS = { build: 'hammer', reply: 'message-circle', account: 'credit-card', own: 'square-check-big', untested: 'circle-help' }
export const keyOf = (item) => String(item.id ?? item.key)
const homeOf = (item) => item.repo ?? item.project

/** Problems of the same project stand together under its name. */
const together = (items) => [...items.reduce((all, item) => all.set(homeOf(item), [...(all.get(homeOf(item)) ?? []), item]), new Map()).values()]

const tagOf = (item) => item.tag ?? (item.task ? (item.task.state === 'done' ? 'Task done' : item.task.bot ? `Task: ${item.task.bot_name}` : 'Task made') : null)
const shortOf = (item) => (item.task?.wrong ? (item.kind === 'reply' ? 'The draft isn’t posted yet' : 'The task is done, but it still fails') : item.short)

function Strip({ page, onDay, draw }) {
  const [over, setOver] = useState(null)
  const days = page.strip, chosen = days.findIndex((day) => day.day === page.day)
  const says = (day) => `${day.name}: ${newsOf(day) || (day.looked ? 'nothing new' : 'not checked')}${day.state ? `, ${day.open} open` : ''}`
  const there = (day) => Boolean(day.state) || day.day === page.today
  const move = (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, Home: 1, End: -1 }[event.key]
    if (!step) return
    event.preventDefault()
    let to = { Home: 0, End: days.length - 1 }[event.key] ?? chosen + step
    while (days[to] && !there(days[to])) to += step
    if (!days[to] || to === chosen) return
    onDay(days[to].day)
    event.currentTarget.children[to].focus()
  }
  const news = days.filter(newsOf).length, calm = days.filter((day) => day.looked && !newsOf(day)).length
  const missed = days.filter((day) => !day.looked && !newsOf(day) && day.day !== page.today).length, shown = over ?? (page.day === page.today ? null : days[chosen])
  return el('section', { className: c('past'), 'aria-label': 'The last 60 days' },
    el('div', { className: c('bars', draw && 'draw'), role: 'radiogroup', 'aria-label': 'Go back to a day', onKeyDown: move, onMouseLeave: () => setOver(null) },
      days.map((day, index) => el('button', {
        key: day.day, type: 'button', role: 'radio', 'aria-checked': index === chosen, 'aria-label': says(day), tabIndex: index === chosen ? 0 : -1, disabled: !there(day), 'data-day': day.day,
        className: newsOf(day) ? c('new') : day.looked ? undefined : c('missed'), style: { '--dc-at': index }, onClick: () => onDay(day.day), onMouseEnter: () => setOver(day), onFocus: () => setOver(day), onBlur: () => setOver(null) }))),
    el('div', { className: c('ends'), 'aria-hidden': true },
      days.map((day, index) => (day.day.endsWith('-01') && index < days.length - 6 ? el('span', { key: day.day, style: { left: `${index / days.length * 100}%` } }, day.name.split(' ').at(-1).slice(0, 3)) : null)),
      el('span', { style: { right: 0 } }, 'today')),
    el('p', null, shown ? says(shown) : el(Fragment, null, 'The last 60 days: ', el('span', { className: c('key', 'new') }, `${news} with something new`), ' ', el('span', { className: c('key') }, `${calm} quiet`), missed ? ` ${missed} not checked` : null)))
}

function Row({ item, chosen, onPick, at, sub = false }) {
  const tag = tagOf(item)
  return el('li', { className: c('enter'), style: { '--dc-at': at } },
    el('button', { type: 'button', className: c('row', sub && 'sub'), 'aria-current': chosen, 'data-problem': keyOf(item), onClick: () => onPick(item) },
      sub ? null : icon(item.fixed ? 'check' : ICONS[item.kind]),
      sub ? null : el('strong', null, item.project),
      el('span', { className: c('age') }, item.fixed ? '' : item.since),
      el('span', { className: c('is') }, tag ? el('span', { className: c('tag', tag === 'New' && 'new') }, tag) : null, shortOf(item))))
}

function List({ page, item, onPick, onProjects }) {
  let at = 0
  const row = (one, sub) => el(Row, { key: keyOf(one), item: one, chosen: one === item, onPick, at: at++, sub })
  const { fine, total } = page.counts
  return el('div', { className: c('list') },
    page.sections.map((section) => el('section', { key: section.name, 'data-section': section.name },
      el('h2', null, el('span', null, section.name)),
      el('ul', null, together(section.items).map((same) => (same.length === 1 ? row(same[0], false)
        : el('li', { key: homeOf(same[0]), className: c('same', 'enter'), style: { '--dc-at': at } },
          el('div', { className: c('name') }, icon('folder'), el('span', null, same[0].project)),
          el('ul', null, same.map((one) => row(one, true))))))))),
    el('div', { className: c('fine') }, fine ? `${count(fine, 'project')} ${fine === 1 ? 'is' : 'are'} fine` : null, el(TextLink, { action: 'daily-projects', onClick: onProjects }, `See all ${total}`)))
}

/** What a build or a bot said, always as plain text. */
const Said = ({ title, lines, plain = false }) => el('div', { className: c('said') }, el('p', null, title), el('pre', { className: plain ? c('text') : undefined }, lines))

function Task({ item, bots, can, act }) {
  const { task } = item, path = `/problems/${item.id}/task`
  const give = (bot, done) => act(path, 'PUT', { bot }, done)
  const answer = task.result ? el(Said, { title: { stuck: `${task.bot_name} asks`, review: `${task.bot_name} says` }[task.state] ?? (item.kind === 'reply' ? 'The draft' : `${task.bot_name ?? 'The task'} says`), lines: task.result, plain: true }) : null
  if (task.wrong) {
    return el('div', { className: c('ready') }, icon('clipboard-list'),
      el('div', null, el('strong', null, task.text), item.fix ? ` ${item.fix.title} ${item.fix.text}` : ''),
      item.fix ? el(Out, { href: item.fix.url, button: true, primary: true }, 'Look at the fix') : null,
      el('div', { style: { gridColumn: '2 / -1' } }, answer,
        el('div', { className: c('acts'), style: { marginTop: 8, gap: '4px 22px' } },
          task.bot ? el(TextLink, { action: 'daily-task-again', disabled: !can, onClick: () => give(task.bot, `${task.bot_name} has it again.`) }, 'Open the task again') : null,
          el(Out, { href: item.url }, 'Open on GitHub'))))
  }
  const back = { queued: 'Take it back', working: 'Stop and take it back', stuck: 'Take it back' }[task.state]
  const rule = ['waiting', 'queued', 'working'].includes(task.state) ? (item.kind === 'reply' ? 'A bot can only draft the answer. You post it.' : `The problem stays in this list until ${item.closes}.`) : ''
  return el('div', { className: c('do') }, el('div', { className: c('task'), 'data-task': task.state }, icon('clipboard-list'), el('div', null,
    el('strong', null, task.title), el('p', null, [task.text, rule].filter(Boolean).join(' ')), answer,
    el('div', { className: c('acts') },
      task.state === 'waiting' ? el('select', { 'aria-label': 'Give this task to a bot', disabled: !can || !bots.length, value: '', onChange: (event) => give(event.target.value, `${bots.find((bot) => bot.id === event.target.value)?.name} has it.`) },
        el('option', { value: '' }, bots.length ? 'Give it to…' : 'No bots to give it to'), bots.map((bot) => el('option', { key: bot.id, value: bot.id }, bot.name))) : null,
      task.state === 'waiting' ? el(TextLink, { action: 'daily-task-undo', disabled: !can, onClick: () => act(path, 'DELETE', undefined, 'The task is gone.') }, 'Undo') : null,
      back ? el(TextLink, { action: 'daily-task-back', disabled: !can, onClick: () => give(null, 'Nobody has it now.') }, back) : null,
      el(Out, { href: item.url }, 'Open on GitHub')))))
}

function Actions({ item, bots, can, act, onAside }) {
  const [choosing, setChoosing] = useState(false)
  const path = `/problems/${item.id}`
  if (item.task) return el(Task, { item, bots, can, act })
  if (item.aside) {
    return el('div', { className: c('do') }, el('p', null, item.aside_text), el('div', { className: c('acts'), style: { marginTop: 12 } },
      el(Button, { action: 'daily-bring-back', disabled: !can, onClick: () => act(`${path}/aside`, 'DELETE', undefined, 'It is back in the list.'), children: 'Bring it back' })))
  }
  const aside = (how) => () => act(`${path}/aside`, 'PUT', { how }, 'Put aside.').then((worked) => { if (worked) onAside() })
  const stop = { build: 'Stop checking builds in this project', reply: 'Stop checking for replies in this project' }[item.kind]
  return el('div', { className: c('do') },
    el('div', { className: c('acts') },
      item.can_task ? el(Button, { action: 'daily-make-task', variant: item.fix?.ready ? '' : 'primary', disabled: !can, onClick: () => act(`${path}/task`, 'POST', undefined, 'Task made. It waits here until you give it to a bot.'), children: 'Make a task' }) : null,
      el(Button, { action: 'daily-aside', disabled: !can, data: { 'aria-expanded': choosing }, onClick: () => setChoosing(!choosing), children: 'Put aside…' }),
      item.kind === 'account' ? null : el(Out, { href: item.url }, 'Open on GitHub')),
    choosing ? el('div', { className: c('choices') },
      el('button', { type: 'button', onClick: aside('quiet') }, 'It’s fine like this', el('span', null, 'Quiet until it gets fixed and breaks again')),
      el('button', { type: 'button', onClick: aside('week') }, 'Ask me again in a week'),
      stop ? el('button', { type: 'button', onClick: aside('never') }, stop) : null)
      : item.can_task ? el('small', null, 'The task gets everything on this page. Nothing starts until you give it to a bot.') : null)
}

/** Everything for who wants to look deeper: where it stopped, what it said, and how it went. */
function More({ item, now, deep, onDeep }) {
  const { details, story } = item, wrong = details.filter((row) => row.text || row.lines.length)
  if (!wrong.length && !story.length && now) return null
  const said = (row) => (row.lines.length ? el(Said, { title: 'The last lines before it stopped', lines: row.lines.join('\n') }) : null)
  return el('details', { className: c('more'), open: deep, onToggle: (event) => onDeep(event.currentTarget.open) }, el('summary', null, 'Details'),
    wrong.length === 1 && details.length === 1 ? el(Fragment, null, el('h3', null, 'What goes wrong'), el('p', null, wrong[0].text), said(wrong[0])) : null,
    details.length > 1 ? el(Fragment, null, el('h3', null, 'What goes wrong'), el('ul', { className: c('each') }, details.map((row, index) => el('li', { key: index }, el('strong', null, row.name), el('p', null, row.text), said(row))))) : null,
    story.length ? el(Fragment, null, el('h3', null, 'How it went'), el('ol', { className: c('story') }, story.map((step, index) => el('li', { key: index, className: step.bad ? c('bad') : undefined }, el('time', null, step.when), el('span', null, step.text))))) : null,
    now ? null : el('p', { style: { marginTop: 22 } }, el(Out, { href: item.url }, 'Open on GitHub')))
}

function Detail({ item, page, now, deep, onDeep, onList, onProject, onAside, reload }) {
  const can = page.can_write
  const act = async (path, method, body, done) => { const worked = await change(path, method, body, done); reload(); return worked }
  const top = el(Fragment, null,
    el('div', { className: c('to-list') }, el(TextLink, { action: 'daily-to-list', onClick: onList }, 'Back to the list')),
    el('div', { className: c('of') }, icon(ICONS[item.kind]), item.repo ? el(TextLink, { action: 'daily-project', onClick: () => onProject(item.repo) }, item.project) : el('span', null, item.project)),
    el('h2', null, item.title), el('p', { className: c('facts') }, item.facts))
  if (item.kind === 'untested') return el('article', { className: c('page') }, top, el('div', { className: c('do') }, el('div', { className: c('acts') }, el(Out, { href: item.url, button: true }, 'Open on GitHub'))))
  if (item.fixed) {
    return el('article', { className: c('page') }, top, item.task && item.task.state !== 'done' ? el('div', { className: c('ready') }, icon('clipboard-list'),
      el('div', null, el('strong', null, 'Its task is still open.'), ' Close it if there is nothing left to do.'),
      el(Button, { action: 'daily-task-close', disabled: !can, onClick: () => act(`/problems/${item.id}/task/close`, 'POST', undefined, 'Task closed.'), children: 'Close the task' })) : null)
  }
  const [only] = item.about
  return el('article', { className: c('page') }, top,
    item.kind === 'account' ? el(Fragment, null, el('h3', null, 'Projects it hits'), el('p', null, item.projects),
      el('div', { className: c('ready') }, icon('credit-card'), el('div', null, el('strong', null, 'Only you can fix this.'), ' It is in your GitHub billing settings.'), el(Out, { href: item.url, button: true, primary: true }, 'Open GitHub billing'))) : null,
    item.fix && !item.task?.wrong ? el('div', { className: c('ready') }, icon(item.fix.ready ? 'git-pull-request' : 'git-branch'), el('div', null, el('strong', null, item.fix.title), ` ${item.fix.text}`),
      el(Out, { href: item.fix.url, button: true, primary: item.fix.ready }, item.fix.ready ? 'Look at the fix' : 'Open it')) : null,
    item.about.length === 1 ? el(Fragment, null, el('h3', null, 'What it is about'), el(Said, { title: `${only.by} wrote${only.files ? ` · ${count(only.files, 'file')} changed` : ''}`, lines: [only.title, only.text].filter(Boolean).join('\n\n'), plain: true })) : null,
    item.about.length > 1 ? el(Fragment, null, el('h3', null, 'What it is about'), el('ul', { className: c('each') }, item.about.map((row) => el('li', { key: row.number }, el('strong', null, `#${row.number} `), row.title)))) : null,
    now ? el(Actions, { item, bots: page.bots, can, act, onAside }) : null,
    el(More, { item, now, deep, onDeep }))
}

export function Today({ page, here, adjust, go, reload }) {
  const [deep, setDeep] = useState(false)
  const items = page.sections.flatMap((section) => section.items), listed = items.find((one) => keyOf(one) === here.problem)
  // Somebody who came for one problem gets that one, or what became of it, and never another one instead.
  const came = !listed && here.ask && here.ask === here.problem, item = listed ?? (came ? page.asked : items[0])
  const now = page.day === page.today, can = page.can_write, busy = page.running, { off, fine, total } = page.counts, all = now && total > 0 && fine === total
  const day = (to) => adjust({ day: to === page.today ? null : to, problem: null, first: false })
  const run = async () => { if (await change('/run', 'POST')) reload() }
  const on = async () => { if (await change('/settings', 'PATCH', { on: true }, 'The daily check is on again.')) reload() }
  return el('div', { 'data-opened': Boolean(here.opened) },
    el('header', { className: c('head', 'with-past') }, el('h1', null, page.headline),
      el('div', { className: c('acts') },
        now ? el(Button, { action: 'daily-run', disabled: !can || !page.on || Boolean(busy), onClick: run, children: busy ? (busy.total ? `Checking ${busy.done} of ${busy.total}…` : 'Checking…') : 'Check now' })
          : el(Button, { action: 'daily-today', variant: 'primary', onClick: () => day(page.today), children: 'Back to today' }),
        el(Button, { action: 'daily-settings', onClick: () => go({ screen: 'settings' }), children: 'Settings' })),
      el('p', null, page.summary), el(Strip, { page, onDay: day, draw: here.first })),
    page.error ? el('p', { className: c('notice'), role: 'status' }, el('span', null, `Couldn’t check today. ${page.error.message}`), el(TextLink, { action: 'daily-retry', disabled: !can, onClick: run }, 'Try again')) : null,
    page.on ? null : el('p', { className: c('notice'), role: 'status' }, el('span', null, 'The daily check is switched off, so this is what it said last.'), el(TextLink, { action: 'daily-on', disabled: !can, onClick: on }, 'Switch it on')),
    el('div', { className: c('split', here.opened && 'opened') },
      el(List, { page, item, onPick: (one) => adjust({ problem: keyOf(one), opened: true }), onProjects: () => go({ screen: 'projects' }) }),
      item ? el(Detail, { key: `${page.day}:${keyOf(item)}`, item, page, now, deep, onDeep: setDeep, reload, onList: () => adjust({ opened: false }), onProject: (repo) => go({ screen: 'project', repo }), onAside: () => adjust({ problem: null, opened: false }) })
        : came ? el('article', { className: c('page') }, el('p', { role: 'status' }, 'Looking for it…'))
          : el('article', { className: c('page') }, el('h2', null, all ? 'Every project is fine' : 'Nothing to look at here'), el('p', { className: c('facts') }, all ? 'There is nothing to look at here.' : off ? 'Some checks are switched off, in the settings or on a project’s page.' : null))))
}

/** The first check, while it runs or when it did not work. */
export function Going({ page, reload }) {
  const { done = 0, total = 0, label = '' } = page.running ?? {}
  if (!page.running && page.error) {
    return el('section', { className: c('page', 'going'), style: { marginTop: 26 } }, el('h2', null, 'The first check didn’t work'), el('p', { className: c('facts') }, page.error.message),
      el('div', { className: c('do') }, el(Button, { action: 'daily-retry', variant: 'primary', disabled: !page.can_write, onClick: async () => { if (await change('/run', 'POST')) reload(); else emitToast('danger', 'Try again in a moment.') }, children: 'Try again' })))
  }
  return el('section', { className: c('page', 'going'), style: { marginTop: 26 } }, el('h2', null, 'Checking your projects'),
    el('div', { className: c('meter'), role: 'progressbar', 'aria-label': 'Checking your projects', 'aria-valuemin': 0, 'aria-valuemax': total || 1, 'aria-valuenow': done }, el('i', { style: { width: `${total ? done / total * 100 : 0}%` } })),
    el('output', null, label || 'Asking GitHub…'))
}
