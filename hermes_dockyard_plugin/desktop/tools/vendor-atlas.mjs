// One-off generator: turns the signed-off Option A Map screens (handoff mockup2) into plugin source.
// Run from the desktop folder: node tools/vendor-atlas.mjs <mockup2 dir>
// (or set HPS_ATLAS_PROTO to the approved mock-up folder). No path is stored in this file or in what it writes.
// It writes src/views/project-map/atlas-body.js, atlas-icons.js and src/styles/atlas-css.js.
import { readFileSync, writeFileSync } from 'node:fs'

const SRC = process.argv[2] || process.env.HPS_ATLAS_PROTO || ''
if (!SRC) {
  console.error('usage: node tools/vendor-atlas.mjs <approved mock-up folder>   (or set HPS_ATLAS_PROTO)')
  process.exit(2)
}
const HERE = new URL('../', import.meta.url).pathname
const OUT = `${HERE}src/views/project-map/`
const STYLES = `${HERE}src/styles/`

// ---- styles, scoped to the atlas wrapper so they never touch the rest of the plugin
const files = ['app.css', 'theme.css', 'page.css', 'tech.css', 'read.css', 'draw.css']
// A drawing that is not chosen is set back, but never so far that its words stop being readable: the
// approved 4.5 to 1 still holds for every word while a box is chosen or searched for.
const CSS_EXTRA = `
.dockyard-root .d-world.lit .d-title { opacity: .85; }
.dockyard-root .d-world.lit :is(.d-node, .d-wire, .d-say):not(.on) { opacity: .8; }
.dockyard-root .d-world.lit .d-frame:not(.on) { opacity: .85; }
.dockyard-root .d-world.lit.hover :is(.d-node, .d-wire, .d-say):not(.on) { opacity: .85; }
.dockyard-root .d-world.sought .d-node:not(.hit) { opacity: .8; }
.dockyard-root .d-world.sought .d-wire { opacity: .7; }
`
const css = files.map((f) => readFileSync(`${SRC}/${f}`, 'utf8')).join('\n') + '\n' + CSS_EXTRA
writeFileSync(`${STYLES}atlas-css.js`,
  '// GENERATED from the signed-off Option A Map screens. Scoped to .hps-atlas.\n' +
  `export const ATLAS_CSS = ${JSON.stringify('@scope (.hps-atlas) {\n' + css + '\n}')}\n`)

// ---- the three prototype scripts, in the same order the approved page loads them
let js = ['tech.js', 'draw.js', 'page.js'].map((f) => readFileSync(`${SRC}/${f}`, 'utf8')).join('\n;\n')

function swap(from, to) {
  if (!js.includes(from)) throw new Error(`expected text not found: ${from.slice(0, 70)}`)
  js = js.replace(from, to)
}

swap(
  "const NS = 'http://www.w3.org/2000/svg', DATA = JSON.parse(document.getElementById('data').textContent), NOW = DATA.made * 1000, DAY = 864e5",
  "const NS = 'http://www.w3.org/2000/svg', DATA = HOST.data, NOW = DATA.made * 1000, DAY = 864e5",
)
swap(
  "const root = document.querySelector('.dockyard-root'), $ = (id) => document.getElementById(id), calm = matchMedia('(prefers-reduced-motion: reduce)')",
  "const root = HOST.root, $ = HOST.byId, calm = matchMedia('(prefers-reduced-motion: reduce)')",
)
swap(
  "if (!(id in DATA.code)) { DATA.code[id] = null; const script = document.createElement('script'); script.src = `code/${id}.js`; script.onerror = () => { DATA.code[id] = 'missing'; if (reading()) redraw() }; document.head.append(script) }",
  "if (!(id in DATA.code)) { DATA.code[id] = null; Promise.resolve().then(() => HOST.loadCode(id)).then((got) => { DATA.code[id] = got ?? 'missing'; if (reading()) redraw() }, () => { DATA.code[id] = 'missing'; if (reading()) redraw() }) }",
)
// Listeners added to document and window are handed back so leaving the tab removes them.
const keyOpen = "document.addEventListener('keydown', (event) => {"
const keyClose = "\n})\nlet settle;"
if (!js.includes(keyOpen) || !js.includes(keyClose)) throw new Error('keydown handler bounds not found')
js = js.replace(keyOpen, 'const atlasKeys = (event) => {')
js = js.replace(keyClose, "\n}\ndocument.addEventListener('keydown', atlasKeys); HOST.onUnmount(() => document.removeEventListener('keydown', atlasKeys));\nlet settle;")
swap('new ResizeObserver(() => {', 'const atlasRo = new ResizeObserver(() => {')
swap(".observe($('map'))", ".observe($('map')); HOST.onUnmount(() => atlasRo.disconnect())")
swap(
  "let wide = `${innerWidth >= 1180}${innerWidth >= 1640}`; addEventListener('resize', () => {",
  "const atlasResize = () => {",
)
const resizeEnd = "if (reading() && wide !== now) { wide = now; redraw() } })"
if (!js.trimEnd().endsWith(resizeEnd)) throw new Error('resize handler end not found')
js = js.trimEnd().slice(0, -resizeEnd.length) +
  "if (reading() && wide !== now) { wide = now; redraw() } };\naddEventListener('resize', atlasResize); HOST.onUnmount(() => removeEventListener('resize', atlasResize));\n"

// ---- the work under the rail: a task is made on the map's own board, through the host
swap(
  "state.tasks[group.key] = text; state.form = null; drawRail(); toast('Task made in Backlog. It links to the chat, the changes and the parts they touched.')",
  "state.form = null; const made = HOST.makeTask ? HOST.makeTask(group) : null; " +
  "Promise.resolve(made).then((task) => { if (task && task.id) { state.tasks[group.key] = task.title || task.id; " +
  "drawRail(); toast('A task is waiting on the board, for a person to pick up.') } else { drawRail(); " +
  "toast('The task could not be made just now.') } }, () => { drawRail(); toast('The task could not be made just now.') })",
)
// No browser storage and no string-to-DOM assignment: the steps live in memory for this view, and the
// code/diff HTML is parsed as a document and its nodes are imported, never assigned as innerHTML.
js = js.replaceAll('sessionStorage', 'atlasMemory')
js = 'const atlasMemory = { getItem: () => null, setItem: () => {} };\n' + js
js = js.replaceAll(
  'node.innerHTML = html',
  "node.replaceChildren(...[...new DOMParser().parseFromString(html, 'text/html').body.childNodes].map((child) => document.importNode(child, true)))",
)

// Names kept for a part come from the project's own grouping or the map's optional, checked naming; the map
// never writes a name into the project, so there is no local rename to keep.
swap(
  "const nameOf = (part) => state.names[`${P().id}/${part}`] ?? part.replace(/^~/, '')",
  "const nameOf = (part) => P().names?.[part] ?? part.replace(/^~/, '')",
)
swap(
  "head = (...rest) => [icon(iconFor(n)), el('span', { class: 'in' }, el('strong', {}, n.kind === 'part' ? nameOf(n.name) : n.name), ...rest)]",
  "head = (...rest) => [icon(iconFor(n)), el('span', { class: 'in' }, el('strong', {}, n.kind === 'part' ? nameOf(n.name) : (n.title ?? n.name)), ...rest)]",
)
swap(
  "return [what, n.name, n.what ? el('p', {}, n.what.replace(/([^.])\$/, '\$1.')) : null",
  "return [what, n.title ?? n.name, n.what ? el('p', {}, n.what.replace(/([^.])\$/, '\$1.')) : null",
)
// A piece of work is known by its chat only when the backend verified one for the change.
swap("known: Boolean(change.from), chat: change.chat,", "known: Boolean(change.chat), chat: change.chat,")

// ---- words that must say what the map really read ----
// The map reads the project's own files; only the optional naming may be written for it.
swap(
  "const SPEC = 'Drawn from lines of the project\\'s own code. The names and short labels are by AI, and each one had to point at the lines that prove it: click to see them.'",
  "const SPEC = 'Drawn from lines of the project\\'s own code. Every box and line keeps the file and line that prove it: click to see them.'",
)
swap(
  "Read from the import lines. Only the grouping into parts is by AI.",
  "Read from the import lines. The grouping into parts is chosen for you.",
)
swap(
  "Solid lines are keys the database itself declares. Dashed ones are columns that match, or that the code joins. The names and the words are by AI, and a second reader checked each sentence against the code. Each box has the colour of its group on the map of tables.",
  "Solid lines are keys the database itself declares. Each box has the colour of its group on the map of tables.",
)
swap(
  "Read from the code. Only the grouping into parts and their descriptions are by AI.",
  "Read from the code. Only the grouping into parts and their descriptions may be written for you.",
)
swap(
  "The title and the last sentence are written by hand.",
  "The title and the last sentence come with the recorded run.",
)
swap(
  "watched while ${num(D().tests)} tests ran. A move no test makes is not here.",
  "the values its own declaration allows and the moves the code makes between them.",
)
swap(
  "source: `Read from the code and from ${num(D().tests)} tests while they ran.`",
  "source: 'Read from the calls in the code that send it, and the calls that listen for it.'",
)
swap(
  "An empty square means no test showed it, not that it never happens.",
  "An empty square means this route's code names no table directly.",
)
swap(
  "`${num(D().api.seen)} of ${num(sum(groups, (g) => g.n))} calls were seen working while ${num(D().tests)} tests ran.",
  "`${num(D().api.seen)} of ${num(sum(groups, (g) => g.n))} routes reach a table in their handler or a function it calls.",
)
swap("seen: ['arrow', 'seen in the tests']", "seen: ['arrow', 'the code can make this move']")
swap("quiet: ['quiet', 'never seen in any test']", "quiet: ['quiet', 'nothing in the code listens for it']")
swap("'never seen in any test'", "'nothing here listens for it'")
swap(
  "el('p', { class: 'd-warn' }, `The code can send it, but none of the ${num(D().tests)} tests ever does.`)",
  "el('p', { class: 'd-warn' }, 'The code can send it, but nothing in the code listens for it.')",
)
swap(
  "const LETTER = { tn: 8.4, ts: 7.2, tf: 8.8 }, SAID = { sends: 'sends', hears: 'is heard by', writes: 'puts data in', reads: 'is read by', outside: 'talks with' }",
  "const LETTER = { tn: 8.4, ts: 7.2, tf: 8.8 }, SAID = { sends: 'sends', hears: 'is heard by', writes: 'puts data in', reads: 'is read by', outside: 'talks with', starts: 'starts as', seen: 'can become', allowed: 'may become' }",
)
// ---- real destinations: a verified chat opens in Hermes' own chat, a task opens on the map's task screen.
// The prototype's explanatory dialogs are kept only for a destination that cannot be reached.
swap(
  "const chatLink = (change) => change.chat ? link('Open chat', () => dialog(change.chat, el('p', {}, `In the app, this opens the chat at this change. ${change.who} did the work${change.model ? `, using ${change.model}` : ''}.`))) : el('span', { class: 'dim' }, 'not linked to a chat')",
  "const chatLink = (change) => change.chat ? link('Open chat', () => openChat({ id: change.from, profile: change.chat_profile, title: change.chat })) : el('span', { class: 'dim' }, 'not linked to a chat')",
)
swap(
  "const showChat = (group) => dialog(group.chat ?? 'Untitled chat', el('p', {}, `In the app, this opens the chat at the first of its ${plural(group.list.length, 'change')}. ${group.who} did the work${group.model ? `, using ${group.model}` : ''}.`))",
  "const openChat = (target) => { const said = (result) => { if (result && result.opened) return; dialog((target && target.title) || 'Open chat', el('p', {}, (result && result.why) || 'That chat could not be opened from here.')) }; if (!HOST.openChat) return said({ opened: false, why: 'This version of Hermes Desktop cannot open a chat from the project map. Update Hermes Desktop.' }); Promise.resolve().then(() => HOST.openChat(target)).then(said, () => said({ opened: false, why: 'That chat could not be opened from here.' })) }\nconst showChat = (group) => openChat({ id: group.list[0] && group.list[0].from, profile: group.list[0] && group.list[0].chat_profile, title: group.chat })",
)
swap(
  "const showTask = (group) => dialog(state.tasks[group.key], el('p', {}, `In the app, this opens the task. It lists the parts it touched: ${group.parts.map(nameOf).join(', ')}.`))",
  "const showTask = (group) => { if (!HOST.openTask) { dialog(state.tasks[group.key] ?? 'The task', el('p', {}, 'This version of Hermes Desktop cannot open a task from the project map.')); return } HOST.openTask(group) }",
)
// A part's display name is a saved preference in the app's own store: it never writes into the project
// and it never changes a part key. Both approved Rename controls stay; saving goes through the host.
swap(
  "function rename(part) { const box = $('dialog'); box.replaceChildren(el('h2', {}, 'Rename this part'), form('New name', nameOf(part), 40, 'Save name', (text) => { state.names[`${P().id}/${part}`] = text; box.close(); render(); toast('Renamed. Your name is kept, even when the map updates.') }, () => box.close())); box.showModal(); box.querySelector('input').select() }",
  "function rename(part) { const box = $('dialog'); box.replaceChildren(el('h2', {}, 'Rename this part'), form('New name', nameOf(part), 40, 'Save name', (text) => { box.close(); if (!HOST.renamePart) { toast('This window cannot save a new name for this part.'); return } Promise.resolve().then(() => HOST.renamePart(part, text)).then((saved) => { if (saved && saved.names) P().names = saved.names; render(); toast('Renamed. Your name is kept, even when the map updates.') }, (failure) => { dialog('Rename this part', el('p', {}, (failure && failure.message) || 'The new name could not be saved just now.')) }) }, () => box.close())); box.showModal(); box.querySelector('input').select() }",
)
// The prototype's other tabs are not part of this plugin: no dead-tab hint.
swap(
  "for (const node of document.querySelectorAll('[data-dead]')) node.addEventListener('click', () => toast('Only the Map tab works in this mock-up.'))\n",
  "",
)
// Copy path goes through the Desktop's own clipboard, and says it copied only when it really did.
swap(
  "link('Copy path', () => { navigator.clipboard?.writeText(path); toast('Path copied.') })",
  "link('Copy path', () => { const said = (ok) => toast(ok ? 'Path copied.' : 'This window cannot copy to the clipboard.'); if (!HOST.copyText) return said(false); Promise.resolve().then(() => HOST.copyText(path)).then(said, () => said(false)) })",
)
// The tasks that already name a change come from the map's board, not from this page.
swap("names: {}, tasks: {}", "names: {}, tasks: { ...(HOST.tasks ?? {}) }")

writeFileSync(`${OUT}atlas-body.js`,
  '// GENERATED from the signed-off Option A Map screens (tech.js, draw.js, page.js) by tools/vendor-atlas.mjs.\n' +
  '// Runs the approved Map screens unchanged inside the plugin: the host hands it the data, the\n' +
  '// wrapper element, lookups and a code loader.\n' +
  '/* eslint-disable */\n' +
  'export function mountAtlas(HOST) {\n' + js + '\n}\n')

// ---- icons: the sprite the screens look up by #i-<name>
const LUCIDE = `${HERE}../dashboard/node_modules/lucide-static/icons`
const RENAMED = { message: 'message-square', 'bar-chart': 'chart-column', flask: 'flask-conical', sliders: 'sliders-horizontal' }
const icons = ['play', 'square', 'x', 'box', 'folder', 'file-text', 'flask', 'maximize-2', 'layout-dashboard', 'arrow-left', 'arrow-right',
  'arrow-up', 'arrow-down', 'git-commit-horizontal', 'app-window', 'bot', 'table', 'users', 'user', 'globe', 'database', 'monitor',
  'server', 'terminal', 'plug', 'refresh-cw', 'zap', 'list-checks', 'shield-check', 'package', 'mail', 'minus', 'plus',
  'message-square', 'chart-column', 'sliders-horizontal', 'file-code', 'file-cog', 'file-json', 'file-type', 'book-open', 'circle']
const strip = (svg) => svg.replace(/^[\s\S]*?<svg[^>]*>/, '').replace(/<\/svg>[\s\S]*$/, '').trim()
const sprite = icons.map((name) => {
  let raw
  try { raw = readFileSync(`${LUCIDE}/${RENAMED[name] || name}.svg`, 'utf8') } catch { return '' }
  return `<symbol id="i-${name}" viewBox="0 0 24 24">${strip(raw)}</symbol>`
}).join('')
writeFileSync(`${OUT}atlas-icons.js`, `// GENERATED icon sprite for the Map screens.\nexport const ATLAS_SPRITE = ${JSON.stringify(sprite)}\n`)
console.log('atlas-body.js', js.length, 'chars; css', css.length, 'chars; sprite', sprite.length)
