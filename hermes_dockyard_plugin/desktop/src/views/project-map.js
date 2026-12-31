// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
//
// The project map (ROADMAP item 4, "See your project"): one of your projects,
// seen as parts, links and facts, read from its own folder. Two views -- simple
// (what leans on what, and what was touched lately) and technical (the drawings
// a builder asks for). Every fact carries the file and line it came from.
//
// Adapted from the approved Daily check shape: a trail of this tab's own screens
// for Back, its own endpoint, its own class names. Nothing here runs project
// code; it only reads what the map's backend read.
import { Fragment, useEffect, useRef, useState } from '../runtime/react.js'
import { api, emitToast } from '../runtime/context.js'
import { ErrorState, LoadingState } from '../lib/ui.js'
import { Back, TextLink, c, change, day, el, reason, short } from './project-map-bits.js'
import { AtlasView } from './project-map/atlas-view.js'

// The endpoint for the screen on top of the trail. Each drill is its own read.
function mapPath(here) {
  const pid = here.pid ? encodeURIComponent(here.pid) : ''
  if (here.screen === 'projects') return '/project-map/projects'
  if (here.screen === 'project') {
    return here.view === 'technical' ? `/project-map/projects/${pid}/technical` : `/project-map/projects/${pid}`
  }
  if (here.screen === 'part') return `/project-map/projects/${pid}/part?name=${encodeURIComponent(here.name)}`
  if (here.screen === 'file') return `/project-map/projects/${pid}/file?path=${encodeURIComponent(here.path)}`
  if (here.screen === 'change') return `/project-map/projects/${pid}/change?sha=${encodeURIComponent(here.sha)}`
  if (here.screen === 'line') {
    const sha = here.sha ? `&sha=${encodeURIComponent(here.sha)}` : ''
    return `/project-map/projects/${pid}/line?path=${encodeURIComponent(here.path)}&line=${here.line}${sha}`
  }
  return null
}

// What changes the read: the screen and whatever it names. Reload rides along.
function navKey(here) {
  return [here.screen, here.pid, here.view, here.name, here.path, here.sha, here.line].join('\u001f')
}

export function ProjectMapView() {
  const [trail, setTrail] = useState([{ screen: 'projects' }])
  const here = trail.at(-1)
  const go = (next) => setTrail((all) => [...all, next])
  const back = () => setTrail((all) => (all.length > 1 ? all.slice(0, -1) : all))
  const adjust = (patch) => setTrail((all) => [...all.slice(0, -1), { ...all.at(-1), ...patch }])

  const [state, setState] = useState({ page: null, error: null, loading: true })
  const [version, setVersion] = useState(0)
  const reload = () => setVersion((n) => n + 1)
  const key = navKey(here)
  const lastKey = useRef(key)

  useEffect(() => {
    let current = true
    const path = mapPath(here)
    if (!path) { setState({ page: null, error: null, loading: false }); return undefined }
    setState((s) => ({ ...s, loading: true }))
    api(path).then(
      (got) => { if (current) setState({ page: got, error: null, loading: false }) },
      (failure) => { if (current) setState({ page: null, error: failure, loading: false }) },
    )
    return () => { current = false }
  }, [key, version]) // eslint-disable-line react-hooks/exhaustive-deps -- here is read through key

  const { page, error, loading } = state
  const stale = page && error // a read that failed after content was up: keep it, say so
  const canWrite = Boolean(page?.can_write)

  // Making a task names the change or the place, on the map's board.
  const makeTask = async (what) => {
    const body = { sha: what.sha ?? null, path: what.path ?? null, line: what.line ?? null, part: what.part ?? null }
    const done = await change(`/projects/${encodeURIComponent(here.pid)}/task`, 'POST', body)
    if (done) { emitToast('success', 'A task is waiting on the map board, naming this.'); reload() }
  }

  let content
  if (here.screen === 'project') content = el(Fragment, null,
    el(Back, { onBack: back, label: 'Back to projects' }),
    el(AtlasView, { key: here.pid, pid: here.pid }))
  else if (loading && !page) content = el(LoadingState, {})
  else if (error && !page) content = el(ErrorState, { error, onRetry: reload })
  else if (!page) content = el(LoadingState, {})
  else if (here.screen === 'projects') content = el(Projects, { page, go })
  else if (here.screen === 'part') content = el(Part, {
    page, here, back, onPart: (name) => go({ screen: 'part', pid: here.pid, name }),
    onFile: (path) => go({ screen: 'file', pid: here.pid, path }),
  })
  else if (here.screen === 'file') content = el(FileView, { page, here, back, onLine: (path, line) => go({ screen: 'line', pid: here.pid, path, line, sha: here.sha }) })
  else if (here.screen === 'change') content = el(Change, {
    page, here, canWrite, back,
    onFile: (path) => go({ screen: 'file', pid: here.pid, path, sha: here.sha }),
    onTask: makeTask,
  })
  else if (here.screen === 'line') content = el(LineView, {
    page, here, canWrite, back,
    onTask: makeTask,
  })
  else content = el(LoadingState, {})

  return el(Fragment, null, el('div', { className: c('root'), 'data-project-map': here.screen, ref: undefined },
    stale ? el('p', { className: c('notice'), role: 'alert' },
      el('span', null, `This couldn't be read just now, so it may be out of date. ${reason(error)}`),
      el(TextLink, { action: 'map-reload', onClick: reload }, 'Try again')) : null,
    content))
}

// ---- the project chooser ------------------------------------------------------------ //

function Projects({ page, go }) {
  const projects = Array.isArray(page?.projects) ? page.projects : []
  return el('section', { className: c('chooser') },
    el('h1', { className: c('title') }, 'See your project'),
    el('p', { className: c('lede') }, 'Pick a project to see its map. Only projects Hermes already knows on this computer are listed, and each view reads only its own folder.'),
    projects.length === 0
      ? el('p', { className: c('empty') }, 'Hermes doesn\u2019t know a project on this computer yet.')
      : el('ul', { className: c('project-list') }, projects.map((project) => el('li', { key: project.id },
        el('button', {
          type: 'button', className: c('project'), 'data-state': project.state,
          onClick: () => go({ screen: 'project', pid: project.id, view: 'simple' }),
        },
          el('strong', { className: c('project-name') }, project.name),
          project.state === 'ready'
            ? el('span', { className: c('badge', 'ok') }, 'ready')
            : el('span', { className: c('badge', 'off') }, project.why || 'unavailable'),
        )))),
  )
}

// ---- one project: simple or technical ------------------------------------------------ //

function Project({ page, here, canWrite, back, showBack, onToggle, onPart, onFile, onChange, onTask }) {
  const project = page?.project ?? {}
  const unavailable = page?.state === 'unavailable'
  const head = el('div', { className: c('head') },
    el('h1', { className: c('title') }, project.name || 'Project'),
    el('div', { className: c('viewswitch'), role: 'group', 'aria-label': 'Map view' },
      el('button', { type: 'button', className: c('switch', here.view === 'simple' && 'on'), 'aria-pressed': here.view === 'simple', onClick: () => onToggle() }, 'Simple'),
      el('button', { type: 'button', className: c('switch', here.view === 'technical' && 'on'), 'aria-pressed': here.view === 'technical', onClick: () => onToggle() }, 'Technical'),
    ),
  )
  const bounds = page?.bounds ?? {}
  const notes = el('div', { className: c('notes') },
    unavailable ? el('p', { className: c('notice', 'off'), role: 'status' }, page?.why || 'That folder couldn\u2019t be read.') : null,
    page?.grouping?.used_file
      ? el('p', { className: c('note') }, `Parts are named in the project (${page.grouping.reason || 'a grouping file'}).`)
      : el('p', { className: c('note') }, 'Parts are worked out from the folder, because the project doesn\u2019t name them.'),
    page?.history && !page.history.available ? el('p', { className: c('note') }, page.history.why) : null,
    bounds.truncated ? el('p', { className: c('note') }, 'The reader stopped after a large number of files, so some are not shown.') : null,
    bounds.left_alone ? el('p', { className: c('note') }, `${bounds.left_alone} file${bounds.left_alone === 1 ? '' : 's'} were left alone (not read).`) : null,
  )
  const body = here.view === 'technical'
    ? el(Technical, { page, onPart, onFile, onChange })
    : el(Simple, { page, canWrite, onPart, onFile, onChange, onTask })
  return el(Fragment, null, showBack ? el(Back, { onBack: back }) : null, head, notes, body)
}

// The simple view: parts and what leans on them, and what was touched lately.
function Simple({ page, canWrite, onPart, onFile, onChange, onTask }) {
  const parts = Array.isArray(page?.parts) ? page.parts : []
  const touched = Array.isArray(page?.touched) ? page.touched : []
  return el(Fragment, null,
    el('h2', { className: c('section') }, 'Parts'),
    parts.length === 0
      ? el('p', { className: c('empty') }, 'No parts were worked out from this folder.')
      : el('ul', { className: c('part-list') }, parts.map((part) => el('li', { key: part.name },
        el('button', { type: 'button', className: c('part'), onClick: () => onPart(part.name) },
          el('strong', { className: c('part-name') }, part.name),
          el('span', { className: c('part-count') }, `${part.files} file${part.files === 1 ? '' : 's'}`),
          el('span', { className: c('part-edges') },
            el('span', { className: c('edge', 'in'), title: 'What leans on this part' }, `\u2192 in ${part.inbound}`),
            el('span', { className: c('edge', 'out'), title: 'What this part leans on' }, `\u2192 out ${part.outbound}`),
            part.mutual ? el('span', { className: c('edge', 'mutual'), title: 'They lean on each other' }, 'mutual') : null,
          ),
        )))),
    el('h2', { className: c('section') }, 'Touched lately'),
    touched.length === 0
      ? el('p', { className: c('empty') }, 'Nothing was touched lately, or there is no change history to read.')
      : el('ul', { className: c('touched-list') }, touched.map((item, index) => el('li', {
        key: item.sha + item.path, className: c('touched'), style: { opacity: String(Math.max(0.45, 1 - index * 0.04)) },
      },
        el('button', { type: 'button', className: c('touched-path'), onClick: () => onChange(item.sha) },
          el('span', { className: c('touched-file') }, item.path),
          item.part ? el('span', { className: c('touched-part') }, item.part) : null,
          el('span', { className: c('touched-when') }, day(item.when)),
        ),
        el(Source, { source: item.source, canWrite, onFile: () => onFile(item.path), onTask: () => onTask({ sha: item.sha, path: item.path, part: item.part }) }),
      ))),
  )
}

// The source of a touched thing: the task that names it, a chat, or unknown with a way to make one.
function Source({ source, canWrite, onFile, onTask }) {
  if (source?.kind === 'task') {
    return el('span', { className: c('source', 'task'), title: 'A task on the map board names this change' },
      el(TextLink, { action: 'map-source-task', onClick: onFile }, source.title || `task ${short(source.id)}`))
  }
  if (source?.kind === 'chat') {
    return el('span', { className: c('source', 'chat'), title: 'A chat is recorded for this change' }, source.title || 'chat')
  }
  return canWrite
    ? el('span', { className: c('source', 'unknown') },
      el('span', { className: c('source-unknown') }, 'no task names this'),
      el(TextLink, { action: 'map-make-task', onClick: onTask }, 'Make a task'))
    : el('span', { className: c('source', 'unknown') }, 'unknown')
}

// The technical view: the drawings a builder asks for.
function Technical({ page, onPart, onFile, onChange }) {
  const parts = Array.isArray(page?.parts) ? page.parts : []
  const links = Array.isArray(page?.links) ? page.links : []
  const flows = page?.flows ?? { available: false, runs: [] }
  const database = page?.database ?? { tables: [] }
  const sequences = page?.sequences ?? { available: false, runs: [] }
  const changes = Array.isArray(page?.changes) ? page.changes : []
  const states = page?.states_events ?? { available: false }
  const apis = Array.isArray(page?.apis) ? page.apis : []
  const build = Array.isArray(page?.build) ? page.build : []
  const libraries = Array.isArray(page?.libraries) ? page.libraries : []
  const docs = Array.isArray(page?.docs) ? page.docs : []
  const outside = new Map()
  for (const link of links) {
    if (link.external) outside.set(link.to_name, (outside.get(link.to_name) || 0) + 1)
  }
  const outsideList = [...outside.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
  const inProject = links.filter((link) => !link.external)
  return el(Fragment, null,
    el('h2', { className: c('section') }, 'Context'),
    el('p', { className: c('note') }, 'What the project\u2019s own code and imports show of the world around it. Nothing here is a guess.'),
    el('ul', { className: c('context-list') },
      el('li', null, el('strong', null, 'Who uses it: '),
        apis.length ? `${apis.length} route${apis.length === 1 ? '' : 's'} in this project\u2019s own code, listed under APIs below.` : 'no routes the reader could see in this project\u2019s own code.'),
      el('li', null, el('strong', null, 'What it talks to: '),
        outsideList.length ? `${outsideList.length} outside librar${outsideList.length === 1 ? 'y' : 'ies'} imported: ${outsideList.slice(0, 8).map(([name, count]) => `${name} \u00d7${count}`).join(', ')}${outsideList.length > 8 ? ', and more' : ''}.` : 'nothing outside the project was imported.'),
    ),

    el('h2', { className: c('section') }, 'Containers, parts and links'),
    parts.length === 0 ? el('p', { className: c('empty') }, 'No parts were worked out from this folder.')
      : el('ul', { className: c('part-list') }, parts.map((part) => el('li', { key: part.name },
        el('button', { type: 'button', className: c('part'), onClick: () => onPart(part.name) },
          el('strong', { className: c('part-name') }, part.name),
          el('span', { className: c('part-count') }, `${part.files} file${part.files === 1 ? '' : 's'}`),
        )))),
    el('h3', { className: c('sub') }, 'Links \u2014 which file imports which'),
    el('p', { className: c('note') }, `${inProject.length} import${inProject.length === 1 ? '' : 's'} between files of this project, each at the line it was read from. An import is a link, not a live connection.`),
    inProject.length === 0 ? el('p', { className: c('empty') }, 'No imports between files in this project were seen.')
      : el('ul', { className: c('link-list') }, inProject.slice(0, 60).map((link) => el('li', { key: `${link.from.file}:${link.from.line}:${link.to_name}` },
        el('span', { className: c('link') },
          el('button', { type: 'button', className: c('link-file'), onClick: () => onFile(link.from.file) }, link.from.file),
          el('span', { className: c('where') }, `:${link.from.line}`),
          el('span', { 'aria-hidden': true }, ' \u2192 '),
          el('button', { type: 'button', className: c('link-file'), onClick: () => onFile(link.to) }, link.to),
        )))),

    el('h2', { className: c('section') }, 'Database'),
    el('p', { className: c('note') }, 'The tables the code declares, with the columns and keys each carries. Conceptual, logical and physical are this one reading seen three ways.'),
    (database.tables || []).length === 0 ? el('p', { className: c('empty') }, 'The code doesn\u2019t declare any tables the reader could see.')
      : el('ul', { className: c('table-list') }, (database.tables || []).map((table) => el('li', { key: `${table.file}:${table.line}:${table.name}` },
        el('button', { type: 'button', className: c('table'), onClick: () => onFile(table.file) },
          el('strong', { className: c('table-name') }, table.name),
          el('span', { className: c('where') }, `${table.file}:${table.line}`),
          (table.columns || []).length ? el('span', { className: c('table-columns') }, `columns: ${table.columns.join(', ')}`) : null,
          (table.keys || []).length ? el('span', { className: c('table-keys') }, `keys: ${table.keys.join(', ')}`) : null,
        )))),

    el('h2', { className: c('section') }, 'Data flows'),
    flows.available === true
      ? el('ol', { className: c('run-list') }, (flows.runs || []).map((run) => el('li', { key: run.id },
        el('strong', null, run.name || run.id))))
      : el('p', { className: c('empty') }, flows.why || 'No run of this project is recorded, so there is no data flow to show.'),

    el('h2', { className: c('section') }, 'Sequences'),
    sequences.available === true
      ? el('ol', { className: c('run-list') }, (sequences.runs || []).map((run) => el('li', { key: run.id },
        el('strong', null, run.name || run.id))))
      : el('p', { className: c('empty') }, sequences.why || 'No run of this project is recorded, so there is no sequence to show.'),

    el('h2', { className: c('section') }, 'Change history'),
    el('p', { className: c('note') }, 'The commits git records for this project. A commit is a change to files, not a recorded run.'),
    changes.length === 0 ? el('p', { className: c('empty') }, page?.history?.why || 'No changes were recorded yet.')
      : el('ol', { className: c('change-list') }, changes.map((commit) => el('li', { key: commit.sha },
        el('button', { type: 'button', className: c('sequence'), onClick: () => onChange(commit.sha) },
          el('span', { className: c('sequence-subject') }, commit.subject),
          el('span', { className: c('where') }, `${short(commit.sha)} \u00b7 ${day(commit.when)}`),
        )))),

    el('h2', { className: c('section') }, 'States and events'),
    el('p', { className: c('empty') }, states.why || 'The map doesn\u2019t read states and events out of a project yet.'),

    el('h2', { className: c('section') }, 'APIs'),
    apis.length === 0 ? el('p', { className: c('empty') }, 'The code doesn\u2019t declare any routes the reader could see.')
      : el('ul', { className: c('api-list') }, apis.map((api2) => el('li', { key: `${api2.file}:${api2.line}:${api2.method}:${api2.path}` },
        el('button', { type: 'button', className: c('api'), onClick: () => onFile(api2.file) },
          el('span', { className: c('api-method') }, api2.method),
          el('span', { className: c('api-path') }, api2.path),
          el('span', { className: c('where') }, `${api2.file}:${api2.line}`),
        )))),

    el('h2', { className: c('section') }, 'Build'),
    build.length === 0 ? el('p', { className: c('empty') }, 'The project doesn\u2019t declare build steps the reader could see.')
      : el('ul', { className: c('build-list') }, build.map((step) => el('li', { key: `${step.file}:${step.line}:${step.name}` },
        el('button', { type: 'button', className: c('build'), onClick: () => onFile(step.file) },
          el('strong', { className: c('build-name') }, step.name),
          step.command ? el('code', { className: c('build-command') }, step.command) : null,
          el('span', { className: c('where') }, step.line ? `${step.file}:${step.line}` : step.file),
        )))),

    el('h2', { className: c('section') }, 'Libraries'),
    libraries.length === 0 ? el('p', { className: c('empty') }, 'The project doesn\u2019t declare libraries the reader could see.')
      : el('ul', { className: c('library-list') }, libraries.map((library) => el('li', { key: `${library.file}:${library.line}:${library.name}` },
        el('button', { type: 'button', className: c('library'), onClick: () => onFile(library.file) },
          el('strong', { className: c('library-name') }, library.name),
          library.version ? el('span', { className: c('library-version') }, library.version) : null,
          library.section ? el('span', { className: c('library-section') }, library.section) : null,
          el('span', { className: c('where') }, library.line ? `${library.file}:${library.line}` : library.file),
        )))),

    el('h2', { className: c('section') }, 'Docs'),
    docs.length === 0 ? el('p', { className: c('empty') }, 'The project has no docs the reader could see.')
      : el('ul', { className: c('doc-list') }, docs.map((doc) => el('li', { key: doc.path },
        el('button', { type: 'button', className: c('doc'), onClick: () => onFile(doc.path) },
          el('strong', { className: c('doc-title') }, doc.title || doc.path),
          el('span', { className: c('where') }, doc.path),
        )))),
  )
}

// ---- drilling: part ----------------------------------------------------------------- //

function Part({ page, here, back, onPart, onFile }) {
  const part = page?.part ?? {}
  const edges = (list) => (Array.isArray(list) ? list : [])
  const edgeList = (title, list, tone) => el(Fragment, null,
    el('h3', { className: c('sub') }, title),
    edges(list).length === 0 ? el('p', { className: c('empty') }, 'None.')
      : el('ul', { className: c('edge-list') }, edges(list).map((edge) => el('li', { key: edge.name },
        el('button', { type: 'button', className: c('edge-item', tone), onClick: () => onPart(edge.name) },
          el('span', null, edge.name), el('span', { className: c('edge-count') }, `\u00d7${edge.count}`),
        )))),
  )
  return el(Fragment, null, el(Back, { onBack: back }),
    el('div', { className: c('head') }, el('h1', { className: c('title') }, part.name || 'Part')),
    el('p', { className: c('note') }, part.source ? `Named in the project (${part.source}).` : 'Worked out from the folder.'),
    (part.paths || []).length ? el('p', { className: c('note') }, `Paths: ${part.paths.join(', ')}`) : null,
    edgeList('Inbound \u2014 what leans on this part', page?.inbound, 'in'),
    edgeList('Outbound \u2014 what this part leans on', page?.outbound, 'out'),
    edgeList('Mutual \u2014 they lean on each other', page?.mutual, 'mutual'),
    el('h3', { className: c('sub') }, 'Files'),
    (part.files || []).length === 0 ? el('p', { className: c('empty') }, 'No files.')
      : el('ul', { className: c('file-list') }, part.files.map((path) => el('li', { key: path },
        el('button', { type: 'button', className: c('file'), onClick: () => onFile(path) }, path)))),
  )
}

// ---- drilling: file ------------------------------------------------------------------ //

function FileView({ page, here, back, onLine }) {
  const file = page?.file ?? {}
  const imports = Array.isArray(page?.imports) ? page.imports : []
  const routes = Array.isArray(page?.routes) ? page.routes : []
  const tables = Array.isArray(page?.tables) ? page.tables : []
  const steps = Array.isArray(page?.steps) ? page.steps : []
  const libraries = Array.isArray(page?.libraries) ? page.libraries : []
  return el(Fragment, null, el(Back, { onBack: back }),
    el('div', { className: c('head') }, el('h1', { className: c('title', 'path') }, file.path || 'File')),
    el('p', { className: c('note') },
      [file.language, file.kind, file.part && `part ${file.part}`, file.lines != null && `${file.lines} lines`]
        .filter(Boolean).join(' \u00b7 ') || 'A file in this project.'),
    el('h3', { className: c('sub') }, 'Imports'),
    imports.length === 0 ? el('p', { className: c('empty') }, 'None seen.')
      : el('ul', { className: c('import-list') }, imports.map((found) => el('li', { key: `${found.line}:${found.to}` },
        el('span', { className: c('import') },
          el('span', { className: c('where') }, `line ${found.line}`),
          el('code', null, found.to),
          found.resolved ? el('span', { className: c('import-resolved') }, `\u2192 ${found.resolved}`)
            : el('span', { className: c('import-external') }, 'outside the project'),
        )))),
    el('h3', { className: c('sub') }, 'Routes'),
    routes.length === 0 ? el('p', { className: c('empty') }, 'None seen.')
      : el('ul', { className: c('route-list') }, routes.map((route) => el('li', { key: `${route.line}:${route.method}:${route.path}` },
        el('button', { type: 'button', className: c('route'), onClick: () => onLine(file.path, route.line) },
          el('span', { className: c('api-method') }, route.method), el('span', null, route.path),
          el('span', { className: c('where') }, `line ${route.line}`))))),
    el('h3', { className: c('sub') }, 'Tables'),
    tables.length === 0 ? el('p', { className: c('empty') }, 'None seen.')
      : el('ul', { className: c('table-list') }, tables.map((table) => el('li', { key: `${table.line}:${table.name}` },
        el('button', { type: 'button', className: c('table'), onClick: () => onLine(file.path, table.line) },
          el('strong', null, table.name),
          (table.columns || []).length ? el('span', { className: c('table-columns') }, `columns: ${table.columns.join(', ')}`) : null,
          (table.keys || []).length ? el('span', { className: c('table-keys') }, `keys: ${table.keys.join(', ')}`) : null,
          el('span', { className: c('where') }, `line ${table.line}`))))),
    el('h3', { className: c('sub') }, 'Build steps'),
    steps.length === 0 ? el('p', { className: c('empty') }, 'None seen.')
      : el('ul', { className: c('build-list') }, steps.map((step) => el('li', { key: `${step.line}:${step.name}` },
        el('button', { type: 'button', className: c('build'), onClick: () => onLine(file.path, step.line || 1) },
          el('strong', null, step.name), step.command ? el('code', null, step.command) : null,
          el('span', { className: c('where') }, step.line ? `line ${step.line}` : ''))))),
    el('h3', { className: c('sub') }, 'Libraries'),
    libraries.length === 0 ? el('p', { className: c('empty') }, 'None seen.')
      : el('ul', { className: c('library-list') }, libraries.map((library) => el('li', { key: `${library.line}:${library.name}` },
        el('button', { type: 'button', className: c('library'), onClick: () => onLine(file.path, library.line || 1) },
          el('strong', null, library.name), library.version ? el('span', null, library.version) : null,
          el('span', { className: c('where') }, library.line ? `line ${library.line}` : ''))))),
  )
}

// ---- drilling: change ---------------------------------------------------------------- //

function Change({ page, here, canWrite, back, onFile, onTask }) {
  const commit = page?.change ?? {}
  const files = Array.isArray(commit.files) ? commit.files : []
  return el(Fragment, null, el(Back, { onBack: back }),
    el('div', { className: c('head') }, el('h1', { className: c('title') }, commit.subject || `change ${short(commit.sha)}`)),
    el('p', { className: c('note') }, [commit.author, day(commit.when), short(commit.sha)].filter(Boolean).join(' \u00b7 ')),
    el(Source, { source: page?.source ?? { kind: 'unknown' }, canWrite,
      onFile: () => { if (files[0]?.path) onFile(files[0].path) }, onTask: () => onTask({ sha: commit.sha }) }),
    el('h3', { className: c('sub') }, 'Files this change touched'),
    files.length === 0 ? el('p', { className: c('empty') }, 'None recorded.')
      : el('ul', { className: c('file-list') }, files.map((file) => el('li', { key: file.path },
        el('button', { type: 'button', className: c('file'), onClick: () => onFile(file.path) },
          file.status ? el('span', { className: c('file-status', String(file.status).toLowerCase()) }, file.status) : null,
          el('span', null, file.path))))),
  )
}

// ---- drilling: line (the deepest; before/after live only here) ----------------------- //

function LineView({ page, here, canWrite, back, onTask }) {
  const line = page?.line ?? {}
  const facts = Array.isArray(line.facts) ? line.facts : []
  const hasCompare = line.before != null || line.after != null
  return el(Fragment, null, el(Back, { onBack: back }),
    el('div', { className: c('head') }, el('h1', { className: c('title', 'path') }, `${line.path}:${line.line}`)),
    el('p', { className: c('linetext') }, el('code', null, line.text || '')),
    line.part ? el('p', { className: c('note') }, `Part: ${line.part}`) : null,
    el('h3', { className: c('sub') }, 'Facts on this line'),
    facts.length === 0 ? el('p', { className: c('empty') }, 'The reader saw no import, route or table on this line.')
      : el('ul', { className: c('fact-list') }, facts.map((fact) => el('li', { key: `${fact.kind}:${fact.detail}` },
        el('span', { className: c('fact') },
          el('span', { className: c('fact-kind', fact.kind) }, fact.kind),
          el('code', null, fact.detail),
          el('span', { className: c('where') }, `${fact.file}:${fact.line}`))))),
    el('h3', { className: c('sub') }, 'Before and after'),
    el('p', { className: c('note') }, line.selected
      ? 'Compared against the change you picked.'
      : 'The comparison is made only here, at the deepest drill.'),
    !hasCompare
      ? el('p', { className: c('empty') }, line.first_version
        ? 'This is the first version the project has, so there is no before.'
        : 'This file has no change history, so there is nothing to compare.')
      : el('div', { className: c('compare') },
        el('div', { className: c('compare-side', 'before') },
          el('span', { className: c('compare-label') }, 'before'),
          el('code', null, line.before == null ? '(none)' : line.before)),
        el('div', { className: c('compare-side', 'after') },
          el('span', { className: c('compare-label') }, 'after'),
          el('code', null, line.after == null ? '(none)' : line.after)),
        line.sha ? el('span', { className: c('compare-when') }, `${short(line.sha)} \u00b7 ${day(line.when)}`) : null),
    canWrite ? el('div', { className: c('actions') },
      el(TextLink, { action: 'map-make-task', onClick: () => onTask({ path: line.path, line: line.line, part: line.part }) },
        'Make a task for this line')) : null,
  )
}
