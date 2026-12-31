// GENERATED from the signed-off Option A Map screens (tech.js, draw.js, page.js) by tools/vendor-atlas.mjs.
// Runs the approved Map screens unchanged inside the plugin: the host hands it the data, the
// wrapper element, lookups and a code loader.
/* eslint-disable */
export function mountAtlas(HOST) {
const atlasMemory = { getItem: () => null, setItem: () => {} };
// The Technical view. The map is a picture; everything below it is for reading, on one steady screen:
// on the left where you are, beside it what you opened, always in the same place.
// Facts come from the project's files by plain code, with file and line. Loaded before page.js, which calls these.
const T = () => DATA.tech[P().id], num = (n) => n.toLocaleString('en-GB'), base = (path) => path.split('/').at(-1), mono = (text, cls = '') => el('code', { class: cls }, String(text).split(/(?<=[_/.])/).flatMap((bit, n) => n ? [el('wbr'), bit] : [bit]))
const tail = (path) => path.split('/').slice(-2).join('/'), sum = (list, of) => list.reduce((n, x) => n + of(x), 0)
const filesOf = (part) => Object.entries(T().files).filter(([, f]) => f.part === part).map(([path, f]) => ({ path, ...f }))
const fileChanges = (path) => { const ids = new Set(T().files[path]?.changes ?? []); return P().changes.filter((change) => inRange(change) && ids.has(change.id)) }
const places = (a, b) => filesOf(a).flatMap((f) => f.uses.filter(([u]) => T().files[u]?.part === b).map(([to, line, text]) => ({ file: f.path, to, line, text })))
const folderOf = (path) => path.split('/').slice(0, -1).join('/') || 'top folder'
function folders(part) { const n = {}; for (const f of filesOf(part)) n[folderOf(f.path)] = (n[folderOf(f.path)] ?? 0) + 1; return Object.keys(n).sort((a, b) => n[b] - n[a]) }
function rootOf(paths) { const all = paths.map((path) => path.split('/').slice(0, -1)); let n = 0; while (all[0]?.[n] !== undefined && all.every((bits) => bits[n] === all[0][n])) n++; return all[0]?.slice(0, n).join('/') ?? '' }
const under = (path, root) => root ? path.slice(root.length + 1) : path
// The shortest ending of a path that no other path in the list shares.
const shortest = (path, among) => { const bits = path.split('/'); for (let n = 1; n < bits.length; n++) { const end = bits.slice(-n).join('/'); if (!among.some((other) => other !== path && (other === end || other.endsWith(`/${end}`)))) return end } return path }
const between = () => { const mains = new Set(P().parts.filter((part) => part.main).map((part) => part.name)); return sum(Object.values(T().files), (f) => mains.has(f.part) ? f.uses.filter(([u]) => { const other = T().files[u]?.part; return mains.has(other) && other !== f.part }).length : 0) }
// Files a program writes for itself are listed but never counted as lines of code.
const linesOf = (part) => sum(filesOf(part).filter((f) => !f.built), (f) => f.lines)
const summary = () => {
  const files = T().files, built = Object.values(files).filter((f) => f.built).length, own = Object.values(files).filter((f) => !f.built), by = {}
  for (const f of own) { const word = String(f.language || 'other'); by[word] = (by[word] ?? 0) + 1 }
  const list = Object.keys(by).sort((a, b) => by[b] - by[a] || a.localeCompare(b))
  const named = list.length > 1 ? `${list.slice(0, -1).join(', ')} and ${list.at(-1)}` : (list[0] ?? 'the project')
  const cov = T().coverage || DATA.coverage || null
  let more = ''
  if (cov) {
    const left = Object.entries(cov.excluded || {}).filter(([, n]) => typeof n === 'number' && n > 0).map(([k, n]) => `${n} ${k.replaceAll('_', ' ')}`).join(', ')
    const leftCount = Object.values(cov.excluded || {}).filter((n) => typeof n === 'number').reduce((a, b) => a + b, 0)
    const bits = []
    if (leftCount) bits.push(`${num(leftCount)} left out (${left})`)
    if (cov.unread) bits.push(`${num(cov.unread)} readable not analysed (the ${cov.remaining_reason === 'bytes' ? 'byte' : 'file'} bound of the analysis)`)
    more = ` Of ${num(cov.tracked)} ${cov.source === 'git' ? 'tracked' : 'found'} files: ${num(cov.readable)} readable, ${num(cov.read)} analysed${bits.length ? `; ${bits.join('; ')}` : ''}.`
  }
  return `${num(own.length)} files and ${num(sum(own, (f) => f.lines))} lines of ${named}${built ? `, plus ${plural(built, 'generated file')} left out of the count` : ''}. Read from the code. Only the grouping into parts and their descriptions may be written for you.${more}`
}

const sheet = (heads, rows, cls = '') => el('div', { class: `sheet ${cls}` }, el('table', {}, el('thead', {}, el('tr', {}, heads.map((h) => el('th', { scope: 'col' }, h)))), el('tbody', {}, rows)))
const openFile = (path, line, tab) => go({ file: path, part: T().files[path].part, line: line ?? null, tab: tab ?? (line ? 'code' : null) })
const at = (file, line) => T().files[file] ? el('button', { type: 'button', class: 'textlink code', title: `${file}, line ${line}`, onclick: () => openFile(file, line) }, `${tail(file)}:${line}`) : mono(`${tail(file)}:${line}`)
const partChip = (name) => el('button', { type: 'button', class: 'chip', 'data-z': zoneOf(name), onclick: () => pick(name) }, icon(iconOf(name)), nameOf(name))
const source = (...text) => el('p', { class: 'source' }, ...text)
const reveal = (key) => { amend({ shown: [...state.shown, key] }); redraw() }
// A long list shows its first rows and the rest on request, in place. Nothing scrolls inside anything else.
const listing = (key, list, first, draw, word, cls = 'rowlist') => { const all = state.shown.includes(key) || list.length <= first + 2; return [el('ul', { class: cls }, (all ? list : list.slice(0, first)).map(draw)), all ? null : link(`Show all ${plural(list.length, word)}`, () => reveal(key))] }
// ---------- all connections at once: a grid, so nothing can cross
const mapOrder = () => [...P().zones.flatMap((zone) => zone.parts), ...P().base.parts]
function linksView() {
  // Count each import once. Only the selected cell needs file and line details.
  const names = mapOrder(), files = T().files
  const rows = new Map(names.map((name) => [name, new Map()]))
  for (const file of Object.values(files)) {
    const row = rows.get(file.part)
    if (!row) continue
    for (const [path] of file.uses) {
      const target = files[path]?.part
      if (rows.has(target)) row.set(target, (row.get(target) ?? 0) + 1)
    }
  }
  const count = (a, b) => rows.get(a).get(b) ?? 0
  const grid = names.map((a) => names.map((b) => count(a, b))), across = grid.map((row, r) => row.map((n, k) => r === k ? 0 : n)), max = Math.max(1, ...across.flat())
  const [i, j] = state.cell ?? (() => { let best = [0, 1]; across.forEach((row, r) => row.forEach((n, k) => { if (n > across[best[0]][best[1]]) best = [r, k] })); return best })(), lines = places(names[i], names[j]), inside = sum(grid.map((row, r) => row[r]), (n) => n), all = sum(Object.values(T().files), (f) => f.uses.length), total = sum(across.flat(), (n) => n)
  const pairs = names.flatMap((_, r) => names.map((_, k) => r < k && grid[r][k] && grid[k][r])).filter(Boolean).length, wrong = P().base.parts.flatMap((a) => names.filter((b) => !P().base.parts.includes(b)).map((b) => [a, b, count(a, b)])).filter(([, , n]) => n).sort((a, b) => b[2] - a[2])
  return [el('div', { class: 'pair' }, el('div', { class: 'matrix', style: `--n:${names.length}` }, el('span', { class: 'corner' }, 'Row imports column'), names.map((name, n) => el('span', { class: `col${n === j ? ' sel' : ''}`, 'data-z': zoneOf(name) }, el('span', {}, nameOf(name)))),
      names.map((a, r) => [el('span', { class: `rowname${r === i ? ' sel' : ''}`, 'data-z': zoneOf(a) }, icon(iconOf(a)), nameOf(a)), names.map((b, k) => { const n = grid[r][k]; return r === k ? el('i', { class: 'self', title: `${n} inside ${nameOf(a)}` }, n ? String(n) : '') : n ? el('button', { type: 'button', class: 'cell', style: `--v:${(.16 + .84 * n / max).toFixed(2)}`, 'aria-pressed': String(r === i && k === j), 'aria-label': `${nameOf(a)} imports from ${nameOf(b)} in ${plural(n, 'place')}`, title: `${nameOf(a)} imports from ${nameOf(b)}`, onclick: () => { amend({ cell: [r, k] }); redraw() } }, String(n)) : el('i', {}) })])),
    el('section', { class: 'detail' }, el('h3', {}, `${nameOf(names[i])} imports from ${nameOf(names[j])}`), el('p', {}, `${plural(lines.length, 'line')}. ${grid[j][i] ? `It also goes the other way, in ${plural(grid[j][i], 'place')}.` : 'It does not go the other way.'}`), listing('cell', lines, 12, (l) => el('li', {}, el('button', { type: 'button', class: 'rowlink stack', title: `${l.file}, line ${l.line}`, onclick: () => openFile(l.file, l.line) }, mono(`${tail(l.file)}:${l.line}`), mono(l.text, 'quote'))), 'line'),
      wrong.length || pairs ? el('div', { class: 'worth' }, el('h3', {}, 'Worth a look'), wrong.length ? el('p', {}, `${nameOf(wrong[0][0])} is the base, yet it imports from ${wrong.slice(0, 3).map(([, b, n]) => `${nameOf(b)} (${n})`).join(', ')}${wrong.length > 3 ? ` and ${wrong.length - 3} more` : ''}.`) : null, pairs ? el('p', {}, `${plural(pairs, 'pair')} of parts import${pairs === 1 ? 's' : ''} from each other.`) : null) : null)),
    source(`${num(total)} imports between these parts, ${num(inside)} inside them (the striped squares)${all - total - inside ? `, and ${num(all - total - inside)} in scripts and experiments` : ''}: ${num(all)} in all. Calls made while running, such as one program calling another, are not counted.`)]
}

// ---------- a recorded run
function flowsView() {
  const all = flowsOf(), flow = all.find((f) => f.title === state.sheet) ?? all[0], who = [...new Set(flow.steps.flatMap((s) => [s.from, s.to]))], col = (name) => who.indexOf(name) + 1
  const call = ([name, said, file, line], press) => { const route = T().routes.find((r) => r.name === name); return el('button', { type: 'button', class: 'textlink code', title: `${file}, line ${line}`, onclick: () => openFile(file, line) }, route && route.file === file && press ? `${route.method} …/${route.path.split('/').at(-1)}` : name, said ? el('small', {}, ` ${said}`) : null) }
  return [chooser('Recorded runs', all.map((f) => [f.title, f.title]), flow.title, (title) => go({ layer: 'flows', sheet: title })), el('div', { class: 'flow', style: `--n:${who.length}` }, el('div', { class: 'who' }, who.map((name) => name === 'You' ? el('span', {}, icon('users'), 'You') : el('button', { type: 'button', 'data-z': zoneOf(name), onclick: () => pick(name) }, icon(iconOf(name)), nameOf(name)))), el('ol', {}, flow.steps.map((s, n) => { const a = col(s.from), b = col(s.to), all = state.shown.includes(`step${n}`), show = all ? s.calls : s.calls.slice(0, 2); return el('li', { style: `grid-row:${n + 1};grid-column:${Math.min(a, b)} / ${Math.max(a, b)}`, class: a < b ? 'go' : 'back-to' }, el('div', {}, el('b', {}, String(n + 1)), show.map((c) => call(c, s.from === 'You')), s.calls.length > 2 && !all ? link(`${s.calls.length - 2} more`, () => reveal(`step${n}`)) : null)) }))),
    el('p', { class: 'ending' }, flow.end), source('Recorded from a real run of the project\'s own test ', mono(base(flow.test).split('::')[0]), '. Each arrow is one or more calls that really happened, in this order. Clock, settings and storage housekeeping calls are left out. The title and the last sentence come with the recorded run.')]
}

// ---------- lists that sit beside the drawings: endpoints, libraries, documents
function tableGroups() { const groups = new Map(); for (const x of thingsOf()) groups.set(x.name, T().tables.filter((t) => x.tables.includes(t.name))); return [...groups] }
function apiView() {
  const all = T().routes, find = state.find.toLowerCase(), hit = all.filter((r) => !find || `${r.method} ${r.path} ${r.name} ${r.file}`.toLowerCase().includes(find)), most = state.shown.includes('api') || find ? 250 : 60
  const input = el('input', { type: 'search', id: 'find', placeholder: 'Find an endpoint, such as roadmap or POST', 'aria-label': 'Find an endpoint', value: state.find, oninput: (event) => { amend({ find: event.target.value }); const spot = event.target.selectionStart; $('whole').replaceChildren(...view().flat()); $('find').focus(); $('find').setSelectionRange(spot, spot) } })
  return [el('div', { class: 'finder' }, input, el('p', {}, find ? `${plural(hit.length, 'endpoint')} of ${num(all.length)}, by path, handler or file` : `${plural(all.length, 'endpoint')} in ${plural(new Set(all.map((r) => r.file)).size, 'file')}`)),
    sheet(['Method', 'Path', 'Handler', 'Where'], hit.slice(0, most).map((r) => el('tr', {}, el('td', {}, el('b', { class: `verb ${r.method.toLowerCase()}` }, r.method)), el('td', {}, mono(r.path)), el('td', {}, mono(r.name), r.says ? el('small', { class: 'under-name' }, r.says) : null), el('td', {}, at(r.file, r.line)))), 'wide'), hit.length > most ? (most === 60 ? link(`Show ${hit.length > 250 ? 'the first 250' : `all ${hit.length}`}`, () => reveal('api')) : el('p', { class: 'source' }, 'Showing the first 250. Type to narrow it down.')) : null, source('Read from the code that declares each one. A server can add its own prefix in front.')]
}
const libsView = () => [sheet(['Library', 'Version asked for', 'Used for', 'Used by', 'Declared in'], T().libs.map((l) => el('tr', {}, el('td', {}, mono(l.name)), el('td', {}, l.want === '*' ? 'any' : l.want), el('td', {}, l.kind === 'runs' ? 'running it' : l.kind), el('td', {}, l.parts.length ? el('div', { class: 'chips' }, l.parts.slice(0, 3).map(partChip), l.parts.length > 3 ? el('span', {}, `and ${l.parts.length - 3} more`) : null) : el('span', { class: 'dim' }, l.kind === 'development' ? 'tools' : 'not imported directly')), el('td', {}, mono(l.file))))), source('Versions are what the project asks for, not what is installed.')]
const docsView = () => [sheet(['Kind', 'Document', 'Last changed', 'Code changes since'], T().docs.map((d) => el('tr', {}, el('td', {}, d.kind), el('td', {}, mono(d.path)), el('td', {}, d.at != null ? date(d.at * 1000) : 'not checked'), el('td', {}, d.since > 20 ? el('b', { class: 'stale' }, `${d.since}, may be out of date`) : d.since ? String(d.since) : 'none, up to date')))), source('Documents already in the project. In 0.9 bots draft the missing ones and you approve them.' + (() => { const b = T().docs_bounds; return b && b.looked_up < b.total ? ` Last changed was asked of git for ${num(b.looked_up)} of ${num(b.total)} documents; the rest show only their changes in the recent window.` : '' })())]

// ---------- the code itself, fetched once per project when it is first needed
window.codeArrived = async (id, packed) => {
  const bytes = Uint8Array.from(atob(packed), (c) => c.charCodeAt(0)); DATA.code[id] = await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).json()
  if (state.tech && P().id === id && reading()) { redraw(); aim() }
}
function codeOf() {
  const id = P().id; DATA.code ??= {}
  if (!(id in DATA.code)) { DATA.code[id] = null; Promise.resolve().then(() => HOST.loadCode(id)).then((got) => { DATA.code[id] = got ?? 'missing'; if (reading()) redraw() }, () => { DATA.code[id] = 'missing'; if (reading()) redraw() }) }
  return DATA.code[id] && DATA.code[id] !== 'missing' ? DATA.code[id] : null
}
const waiting = () => el('p', { class: 'wait', role: 'status' }, DATA.code[P().id] === 'missing' ? 'The code for this project could not be read.' : 'Reading the code…')
// The reading window has its own bound, apart from how many files were analysed: the first 24 MB of text.
const codeWindow = () => { const b = (codeOf() && codeOf().bounds) || {}; const mb = b.limit_bytes ? Math.round(b.limit_bytes / 1048576) : null; return mb ? `the reading window holds the first ${mb} MB of the project's text${b.left_out ? `, so ${num(b.left_out)} files are outside it` : ''}` : 'the project is larger than the reading window' }

// ---------- colours for code
const words = (list) => `\\b(${list.split(' ').join('|')})\\b`, NUMBER = '\\b(\\d[\\w.]*)\\b', CALL = '\\b([A-Za-z_]\\w*)(?=\\()', QUOTED = '"(?:\\\\.|[^"\\\\\\n])*"?|\'(?:\\\\.|[^\'\\\\\\n])*\'?'
const SCAN = {
  py: new RegExp(`("""[\\s\\S]*?(?:"""|$)|'''[\\s\\S]*?(?:'''|$)|${QUOTED})|(#.*)|${words('and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield None True False')}|${NUMBER}|${CALL}`, 'g'),
  js: new RegExp(`(\`(?:\\\\[\\s\\S]|[^\`\\\\])*(?:\`|$)|${QUOTED})|(\\/\\*[\\s\\S]*?(?:\\*\\/|$)|\\/\\/.*)|${words('async await break case catch class const continue default delete do else export extends finally for from function if import in instanceof let new of return static super switch this throw try typeof var void while yield null true false undefined interface type enum implements readonly')}|${NUMBER}|${CALL}`, 'g'),
  rs: new RegExp(`("(?:\\\\[\\s\\S]|[^"\\\\])*(?:"|$)|'(?:\\\\.[^']*|[^'\\\\])')|(\\/\\/.*|\\/\\*[\\s\\S]*?(?:\\*\\/|$))|${words('as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod move mut pub ref return self Self static struct super trait true type unsafe use where while')}|${NUMBER}|${CALL}`, 'g'),
  sh: new RegExp(`(${QUOTED})|((?:^|(?<=\\s))#.*)|((?!))|${NUMBER}|((?!))`, 'gm'), css: new RegExp(`(${QUOTED})|(\\/\\*[\\s\\S]*?(?:\\*\\/|$))|((?!))|${NUMBER}|((?!))`, 'g') }
const KIND = { py: 'py', rs: 'rs', js: 'js', mjs: 'js', cjs: 'js', jsx: 'js', ts: 'js', tsx: 'js', json: 'js', css: 'css', toml: 'sh', yml: 'sh', yaml: 'sh', sh: 'sh', cfg: 'sh', ini: 'sh' }
// Text in, one list of coloured pieces per line out. `start` says when the first line already sits inside a long text or comment.
function paint(text, path, start = '') {
  const scan = SCAN[KIND[path.split('.').at(-1)]], pieces = []; let at = 0
  if (!scan) return text.split('\n').map((line) => [['', line]])
  if (start) { const end = start === '/*' ? '*/' : start, i = text.indexOf(end); at = i < 0 ? text.length : i + end.length; pieces.push([start === '/*' ? 'c' : 's', text.slice(0, at)]) }
  scan.lastIndex = at
  for (let m; (m = scan.exec(text));) { if (m.index > at) pieces.push(['', text.slice(at, m.index)]); pieces.push([m[1] !== undefined ? 's' : m[2] !== undefined ? 'c' : m[3] !== undefined ? 'k' : m[4] !== undefined ? 'n' : 'f', m[0]]); at = m.index + m[0].length }
  pieces.push(['', text.slice(at)]); const lines = [[]]
  for (const [kind, bit] of pieces) bit.split('\n').forEach((row, i) => { if (i) lines.push([]); if (row) lines.at(-1).push([kind, row]) })
  return lines
}
const esc = (text) => text.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c])
// One line as HTML; `hit` marks the exact stretch that differs between before and after.
function ink(pieces, hit) {
  let at = 0, out = ''; const put = (kind, text, on) => { if (text) { const body = kind ? `<span class="${kind}">${esc(text)}</span>` : esc(text); out += on ? `<mark>${body}</mark>` : body } }
  for (const [kind, text] of pieces) { if (!hit) put(kind, text); else { const a = Math.min(text.length, Math.max(0, hit[0] - at)), b = Math.min(text.length, Math.max(a, hit[1] - at)); put(kind, text.slice(0, a)); put(kind, text.slice(a, b), true); put(kind, text.slice(b)) } at += text.length }
  return out
}
function differ(a, b) {
  const pad = a.length - a.trimStart().length; let i = 0, j = 0; while (i < a.length && i < b.length && a[i] === b[i]) i++
  while (j < Math.min(a.length, b.length) - i && a.at(-1 - j) === b.at(-1 - j)) j++
  if (i + j - pad < .35 * (Math.max(a.length, b.length) - pad)) return [null, null]
  while (i && /\w/.test(a[i - 1])) i--; while (j && /\w/.test(a[a.length - j])) j--
  return [[i, a.length - j], [i, b.length - j]]
}

// ---------- before and after
const canSplit = () => innerWidth >= 1180, roomy = () => innerWidth >= 1640, isSplit = () => canSplit() && (state.split ?? roomy()), dent = (text) => { const m = /^[ \t]*/.exec(text)[0]; return m.replaceAll('\t', '    ').length }
function diffView(file) {
  if (file.skip) return el('p', { class: 'note' }, { built: 'A generated file, so its changes are left out.', binary: 'A picture or other file with no text to compare.', data: `A data file, too long to read here: ${num(file.add)} lines added, ${num(file.del)} removed.` }[file.skip])
  if (!file.hunks?.length) return el('p', { class: 'note' }, file.was ? 'Moved, with nothing changed inside.' : 'No lines changed.')
  const split = isSplit() && !file.how && file.add && file.del, blank = '<i class="n"></i><code class="t none"></code>', side = (n, kind, html, text) => `<i class="n" data-n="${n}"></i><code class="t ${kind}" style="--i:${dent(text)}">${html || ' '}</code>`
  let html = split ? '<div class="r names"><b>Before</b><b>After</b></div>' : '', last = 1
  for (const [oldAt, newAt, where, start, text] of file.hunks) {
    const raw = text.split('\n'), olds = raw.filter((l) => l[0] !== '+').map((l) => l.slice(1)), news = raw.filter((l) => l[0] !== '-').map((l) => l.slice(1)), A = paint(olds.join('\n'), file.path, start), B = paint(news.join('\n'), file.path, start); let i = 0, j = 0
    if (newAt > last || where) html += `<div class="gap"><span>${newAt > last ? `${plural(newAt - last, 'line')} not changed` : ''}</span>${where ? `<span>in <code>${esc(/(?:def|class|fn|function\*?|const|struct|enum|trait|impl|interface|type)\s+([\w$]+)/.exec(where)?.[1] ?? where.replace(/^#+\s*/, '').slice(0, 70))}</code></span>` : ''}</div>`
    for (let k = 0; k < raw.length;) {
      if (raw[k][0] !== '-' && raw[k][0] !== '+') { const line = ink(B[j]); html += split ? `<div class="r">${side(oldAt + i, '', line, news[j])}${side(newAt + j, '', line, news[j])}</div>` : `<div class="r"><i class="n" data-n="${oldAt + i}"></i>${side(newAt + j, '', line, news[j])}</div>`; i++; j++; k++; continue }
      const gone = [], come = []; while (raw[k]?.[0] === '-') { gone.push(i++); k++ } while (raw[k]?.[0] === '+') { come.push(j++); k++ }
      let hits = gone.map((g, n) => gone.length === come.length ? differ(olds[g], news[come[n]]) : [null, null]); if (hits.some(([from]) => !from)) hits = gone.map(() => [null, null])
      const before = (n) => side(oldAt + gone[n], 'del', ink(A[gone[n]], hits[n][0]), olds[gone[n]]), after = (n) => side(newAt + come[n], 'add', ink(B[come[n]], hits[n]?.[1]), news[come[n]])
      if (split) for (let n = 0; n < Math.max(gone.length, come.length); n++) html += `<div class="r">${n < gone.length ? before(n) : blank}${n < come.length ? after(n) : blank}</div>`
      else html += gone.map((_, n) => `<div class="r"><i class="n" data-n="${oldAt + gone[n]}"></i>${side('', 'del', ink(A[gone[n]], hits[n][0]), olds[gone[n]])}</div>`).join('') + come.map((_, n) => `<div class="r"><i class="n"></i>${after(n)}</div>`).join('')
    }
    last = newAt + news.length
  }
  const node = el('div', { class: `diff ${split ? 'split' : 'one'}` }); node.replaceChildren(...[...new DOMParser().parseFromString(html, 'text/html').body.childNodes].map((child) => document.importNode(child, true)))
  return [node, file.cut ? el('p', { class: 'note' }, `${num(file.cut)} more changed lines are not shown here.`) : null]
}

// ---------- reading: one screen for a part, a file, a change or a table
const reading = () => state.tech && Boolean(state.part || state.file || state.change || state.table)
const plusMinus = (add, del) => el('span', { class: 'pm' }, el('b', { class: 'plus', title: `${add} lines added` }, `+${num(add)}`), el('b', { class: 'minus', title: `${del} lines removed` }, `−${num(del)}`))
const stamp = (change) => `${day(change.ts * 1000)} ${clock(change.ts * 1000)}`, changeById = (id) => P().changes.find((change) => change.id === id), filesIn = (id) => codeOf()?.changes[id]?.files
const chatLink = (change) => change.chat ? link('Open chat', () => openChat({ id: change.from, profile: change.chat_profile, title: change.chat })) : el('span', { class: 'dim' }, 'not linked to a chat')
function filesInOrder(id) {
  const order = [...mapOrder(), ...P().parts.map((part) => part.name), '~Tests', '~Documents', '~Other files'], rank = (f) => order.indexOf(partOfFile(f.path)), seen = new Map()
  return [...filesIn(id) ?? []].sort((a, b) => rank(a) - rank(b) || a.path.localeCompare(b.path)).map((f) => { const key = f.hunks?.length ? `${base(f.path)} ${JSON.stringify(f.hunks)}` : null, twin = key && seen.get(key); if (key && !twin) seen.set(key, f.path); return twin ? { ...f, twin } : f })
}
const partOfFile = (path) => T().files[path]?.part ?? (/(^|\/)(tests?|__tests__|e2e)\/|\.test\.|_test\.|(^|\/)test_|conftest/.test(path) ? '~Tests' : /\.(md|txt|rst|png|jpe?g|svg|gif|webp)$/i.test(path) ? '~Documents' : '~Other files')
const lead = (ico, zone, title, ...rest) => el('header', { class: 'lead', 'data-z': zone }, el('div', { class: 'top' }, icon(ico), el('h2', { tabindex: '-1' }, title)), ...rest)
const wordFor = () => state.days === 1 ? 'today' : `in ${state.days} days`
function changeRow(change) {
  const files = filesIn(change.id), mine = files?.filter((f) => partOfFile(f.path) === state.part) ?? [], names = [...new Set(mine.map((f) => base(f.path)))]
  return el('li', {}, el('button', { type: 'button', class: 'rowlink change', title: files ? `The whole change touches ${plural(files.length, 'file')}` : null, onclick: () => go({ change: change.id }) }, el('span', { class: 'when' }, stamp(change)), el('span', { class: 'what' }, el('strong', {}, cap(change.what)), names.length ? el('small', {}, mono(names.slice(0, 3).join(', ')), names.length > 3 ? ` and ${names.length - 3} more` : '') : null), mine.length ? plusMinus(sum(mine, (f) => f.add), sum(mine, (f) => f.del)) : el('span', {})))
}
// One change at a time, with a way to the next one.
const stepper = (n, total, word, act) => total > 1 || (n < 0 && total) ? el('div', { class: 'stepper', role: 'group', 'aria-label': `Move through the ${word}s` }, el('button', { type: 'button', disabled: n <= 0, 'aria-label': `Previous ${word}`, title: `Previous ${word}`, onclick: () => act(n - 1) }, icon('arrow-up')), el('span', {}, n < 0 ? plural(total, `changed ${word}`) : `${cap(word)} ${n + 1} of ${total}`), el('button', { type: 'button', disabled: n >= total - 1, 'aria-label': `Next ${word}`, title: `Next ${word}`, onclick: () => act(n + 1) }, icon('arrow-down'))) : null
const quiet = () => el('p', { class: 'note' }, `Nothing changed here ${span()}. `, state.days < 30 ? link('Look at the last 30 days', () => setDays(30)) : null)

function siblings() {
  const item = (on, act, label, note, more = {}) => el('li', {}, el('button', { type: 'button', 'aria-current': on ? 'true' : null, onclick: act, ...more }, el('span', {}, label), note ? el('small', { class: typeof note === 'number' ? 'fresh' : null, title: typeof note === 'number' ? `${plural(note, 'commit')} ${span()}` : null }, String(note)) : null)), group = (title, items) => el('li', {}, title ? el('p', {}, title) : null, el('ul', {}, items)), list = (label, title, ...kids) => el('nav', { class: 'sibs', 'aria-label': label }, el('h3', {}, title), ...kids)
  const dots = (some) => some ? el('p', { class: 'dots' }, el('i', { class: 'fresh' }), `commits ${span()}`) : null
  if (state.change) {
    const files = filesInOrder(state.change), all = files.map((f) => f.path), by = new Map(); for (const f of files) { const part = partOfFile(f.path); if (!by.has(part)) by.set(part, []); by.get(part).push(f) }
    return list('Files in this change', 'This change', el('ul', {}, group(null, [item(false, () => { pinned = null; scrollTo(0, Math.round($('stage').getBoundingClientRect().top + scrollY)) }, 'Message and notes', null, { 'data-to': '' })]), [...by].map(([part, some]) => group(nameOf(part), some.map((f) => item(false, () => { pinned = f.path; amend({ spot: f.path, shown: [...state.shown, f.path] }); redraw(); $('page').querySelector(`[data-file="${CSS.escape(f.path)}"]`)?.scrollIntoView({ block: 'start' }) }, mono(shortest(f.path, all)), f.twin ? 'copy' : `+${f.add} −${f.del}`, { title: f.path, 'data-to': f.path }))))))
  }
  if (state.table) return list('Tables', plural(T().tables.length, 'table'), el('ul', {}, tableGroups().map(([part, some]) => group(nameOf(part), [...some].sort((a, b) => a.name.localeCompare(b.name)).map((t) => item(t.name === state.table, () => go({ table: t.name }), mono(t.name)))))))
  if (state.file) {
    const files = filesOf(state.part).sort((a, b) => folderOf(a.path).localeCompare(folderOf(b.path)) || a.path.localeCompare(b.path)), root = rootOf(files.map((f) => f.path)), by = {}; for (const f of files) (by[under(folderOf(f.path), root)] ??= []).push(f)
    return list(`Files in ${nameOf(state.part)}`, 'Files in this part', el('ul', {}, Object.entries(by).map(([folder, some]) => group(folder ? mono(`${folder}/`) : null, some.map((f) => item(f.path === state.file, () => openFile(f.path, null, state.tab), mono(base(f.path)), fileChanges(f.path).length || null, { title: f.path }))))), dots(files.some((f) => fileChanges(f.path).length)))
  }
  const row = (name) => item(name === state.part, () => pick(name), [icon(iconOf(name)), nameOf(name)], changesIn(name).length || null, { 'data-z': zoneOf(name) }), rest = P().parts.filter((part) => !part.main && filesOf(part.name).length).map((part) => part.name)
  return list('Parts', 'Parts', el('ul', {}, P().zones.map((zone) => group(zone.name, zone.parts.map(row))), group('The base', P().base.parts.map(row)), rest.length ? group('Not on the map', rest.map(row)) : null), dots(changesIn(null).length))
}

function partPage() {
  const name = state.part, list = filesOf(name).sort((a, b) => fileChanges(b.path).length - fileChanges(a.path).length || (a.built ? 1 : 0) - (b.built ? 1 : 0) || b.lines - a.lines), root = rootOf(list.map((f) => f.path)), where = folders(name).map((folder) => under(folder, root)).filter(Boolean), mine = changesIn(name)
  const around = partHood(name)
  return [lead(iconOf(name), zoneOf(name), nameOf(name), el('p', {}, whatOf(name)), el('p', { class: 'facts-row' }, el('span', {}, `${plural(list.length, 'file')}, ${num(linesOf(name))} lines`), mono(`${root || where[0] || '.'}/`), where.length > 1 || (root && where.length) ? el('span', {}, `Folders: ${where.slice(0, 5).join(', ')}${where.length > 5 ? ` and ${where.length - 5} more` : ''}`) : null, link('Rename', () => rename(name)))),
    around ? el('section', { class: 'wide d-drawn' }, el('h3', {}, 'What uses it, and what it uses'), canvas(around, { legend: [], note: () => `Left uses right. ${around.two.length ? `${around.two.map(nameOf).join(', ').replace(/, ([^,]*)$/, ' and $1')} ${around.two.length === 1 ? 'goes' : 'go'} both ways; the stronger way is drawn. ` : ''}${around.more.some(Boolean) ? `${sum(around.more, (n) => n)} weaker links are not drawn. ` : ''}Click a line to see the code.` })) : null,
    el('section', { class: 'wide' }, el('div', { class: 'over' }, el('h3', {}, 'What changed'), range()), mine.length ? listing('changes', mine, 6, changeRow, 'commit') : quiet()),
    el('section', { class: 'wide' }, el('h3', {}, 'Files'), listing('files', list, 12, (f) => { const n = fileChanges(f.path).length; return el('li', {}, el('button', { type: 'button', class: 'rowlink file', title: f.path, onclick: () => openFile(f.path) }, mono(under(f.path, root)), el('span', { class: 'dim' }, n ? el('b', {}, plural(n, 'commit')) : null, f.built ? 'generated' : `${num(f.lines)} lines`))) }, 'file'))]
}

function filePage() {
  const path = state.file, f = T().files[path], changes = fileChanges(path), users = Object.entries(T().files).flatMap(([other, x]) => x.uses.filter(([u]) => u === path).map(([, line, text]) => [other, line, text])), tab = f.built ? 'links' : tabNow()
  const pageTab = (key, name, n) => el('button', { type: 'button', 'aria-pressed': String(tab === key), onclick: () => { if (tab !== key) go({ file: path, part: f.part, tab: key }) } }, name, n ? el('small', {}, n) : null)
  return [lead('file-text', zoneOf(f.part), [el('span', { class: 'folder' }, mono(`${folderOf(path)}/`)), mono(base(path))], el('p', { class: 'facts-row' }, f.says ? el('span', { class: 'says' }, f.says) : null, el('span', {}, f.built ? 'Generated from other files, so its code is left out' : `${num(f.lines)} lines`), link('Copy path', () => { const said = (ok) => toast(ok ? 'Path copied.' : 'This window cannot copy to the clipboard.'); if (!HOST.copyText) return said(false); Promise.resolve().then(() => HOST.copyText(path)).then(said, () => said(false)) }))),
    el('div', { class: 'tab-row' }, el('div', { class: 'page-tabs', role: 'group', 'aria-label': 'About this file' }, f.built ? null : pageTab('changes', 'What changed', String(changes.length)), f.built ? null : pageTab('code', 'Code'), pageTab('links', 'Links', String(users.length + f.uses.length))), tab === 'links' ? null : range()),
    tab === 'changes' ? changesTab(path, changes) : tab === 'code' ? codeTab(path) : linksTab(path, f, users)]
}
const tabNow = () => state.tab ?? (state.line ? 'code' : fileChanges(state.file).length ? 'changes' : 'code')
const splitChoice = () => canSplit() ? el('div', { class: 'seg', role: 'group', 'aria-label': 'Show before and after' }, [[true, 'Side by side'], [false, 'Together']].map(([on, text]) => el('button', { type: 'button', 'aria-pressed': String(isSplit() === on), onclick: () => { state.split = on; redraw() } }, text))) : null
function changesTab(path, changes) {
  if (!changes.length) return quiet()
  if (!codeOf()) return waiting()
  if (typeof codeOf().files?.[path] !== 'string') return el('p', { class: 'note' }, `The change text for this file was not loaded: ${codeWindow()}.`)
  const n = Math.max(0, changes.findIndex((change) => change.id === state.spot)), change = changes[n], file = filesIn(change.id)?.find((x) => x.path === path), others = (filesIn(change.id)?.length ?? 1) - 1
  return el('section', { class: 'delta filed', 'data-change': change.id }, el('header', {}, el('div', { class: 'says' }, el('h3', {}, cap(change.what)), stepper(n, changes.length, 'change', (to) => { amend({ spot: changes[to].id }); redraw() })), el('div', { class: 'facts-row' }, el('span', {}, stamp(change)), change.who ? el('span', {}, change.who) : null, file ? plusMinus(file.add, file.del) : null, link(others ? `Whole change, ${plural(others, 'other file')}` : 'Whole change', () => go({ change: change.id, spot: path })), chatLink(change), file?.add && file.del ? splitChoice() : null)),
    file ? diffView(file) : el('p', { class: 'note' }, 'This file was moved or merged here.'))
}
const OUTLINE = { py: /^( {4})?(?:async )?(?:def|class) (\w+)/, js: /^( {2})?(?:export )?(?:default )?(?:async )?(?:function\*? |class |const (?=\w+ = (?:async )?(?:\(|\w+ =>|function)))(\w+)/, rs: /^( {4})?(?:pub(?:\([^)]*\))? )?(?:async )?(?:unsafe )?(?:fn|struct|enum|trait|impl(?:<[^>]*>)?) (\w+)/ }
function codeTab(path) {
  const code = codeOf(); if (!code) return waiting()
  const text = code.files[path]
  if (typeof text !== 'string') return el('p', { class: 'note' }, `The code for this file was not loaded: ${codeWindow()}.`)
  const rows = text.split('\n'), painted = paint(text, path), uses = new Map(T().files[path].uses.map(([to, line]) => [line, to])), mark = new Map(), first = new Map(); let html = ''
  for (const [a, b, id] of code.lately[path] ?? []) { const change = changeById(id); if (change && inRange(change)) { first.set(a, change); for (let n = a; n <= b; n++) mark.set(n, id) } }
  for (let from = 0; from < rows.length; from += 150) {
    html += `<div class="chunk" style="contain-intrinsic-size:auto ${Math.min(150, rows.length - from) * 21}px">`
    for (let n = from + 1; n <= Math.min(rows.length, from + 150); n++) { const change = first.get(n), to = uses.get(n); html += `<div class="l${mark.has(n) ? ' now' : ''}${state.line === n ? ' aim' : ''}" id="L${n}"><i class="n" data-n="${n}"></i><code class="t" style="--i:${dent(rows[n - 1])}">${ink(painted[n - 1]) || ' '}</code>${to ? `<button type="button" class="by" data-to="${to}" title="Open ${to}">${esc(tail(to))}</button>` : ''}${change ? `<button type="button" class="by" data-c="${change.id}" title="${esc(cap(change.what)).replaceAll('"', '&quot;')}">${stamp(change)}</button>` : ''}</div>` }
    html += '</div>'
  }
  const node = el('div', { class: 'source-code', onclick: (event) => { const hit = event.target.closest('.by'); if (hit) hit.dataset.c ? go({ change: hit.dataset.c, spot: path }) : openFile(hit.dataset.to) } }); node.replaceChildren(...[...new DOMParser().parseFromString(html, 'text/html').body.childNodes].map((child) => document.importNode(child, true)))
  const outline = rows.flatMap((row, n) => { const m = OUTLINE[KIND[path.split('.').at(-1)]]?.exec(row); return m ? [[n + 1, `${m[1] ? '    ' : ''}${m[2]}`]] : [] })
  const spots = [...first].sort((a, b) => a[0] - b[0]), option = (n, name) => el('option', { value: n, selected: n === state.line }, name)
  const jump = (n) => { amend({ line: n }); redraw(); aim() }
  return el('div', { class: 'sourced' }, el('div', { class: 'bar-top' }, el('p', {}, mark.size ? [el('i', { class: 'swatch' }), `${plural(mark.size, 'line')} changed ${span()}`] : `No line changed ${span()}`), stepper(spots.findIndex(([n]) => n === state.line), spots.length, 'place', (to) => jump(spots[to][0])), outline.length > 1 ? el('select', { 'aria-label': 'Jump to a line', onchange: (event) => { if (event.target.value) jump(Number(event.target.value)) } }, el('option', { value: '' }, 'Jump to a function'), outline.map(([n, name]) => option(n, name))) : null), node)
}
function linksTab(path, f, users) {
  const row = (other, where, line, text) => el('li', {}, el('div', { class: 'tie' }, el('button', { type: 'button', class: 'textlink code', title: other, onclick: () => openFile(other, where === path ? null : line) }, tail(other)), partChip(T().files[other].part)), el('button', { type: 'button', class: 'rowlink stack', title: `${where}, line ${line}`, onclick: () => openFile(where, line) }, mono(`${base(where)}:${line}`), mono(text, 'quote')))
  return el('div', { class: 'two even' }, el('section', {}, el('h3', {}, 'Imported by', el('small', {}, plural(users.length, 'file'))), users.length ? listing('users', users, 12, ([other, line, text]) => row(other, other, line, text), 'file', 'tie-list') : el('p', { class: 'note' }, 'No other file imports it. It may be started directly, or loaded while running.')),
    el('section', {}, el('h3', {}, 'Imports', el('small', {}, plural(f.uses.length, 'file'))), f.uses.length ? listing('uses', f.uses, 12, ([other, line, text]) => row(other, path, line, text), 'file', 'tie-list') : el('p', { class: 'note' }, 'It imports no other file of this project.')))
}

function changePage() {
  const change = changeById(state.change), info = codeOf()?.changes[change.id], group = works(null).find((g) => g.list.includes(change)); let room = 450
  const files = filesInOrder(change.id), first = files.some((f) => f.path === state.spot) ? state.spot : null
  return [lead('git-commit-horizontal', 0, cap(change.what), el('p', { class: 'facts-row' }, el('span', {}, stamp(change)), change.who ? el('span', {}, `${change.who}${change.model ? `, ${change.model}` : ''}`) : null, mono(change.id), info ? [el('span', {}, plural(files.length, 'file')), plusMinus(sum(files, (f) => f.add), sum(files, (f) => f.del))] : null, chatLink(change)), group?.known ? el('p', { class: 'part-of' }, el('b', {}, 'Part of: '), saysOf(group)) : null,
      info?.why ? el('div', { class: 'why' }, el('h3', {}, 'Notes left with the change'), el('p', {}, state.shown.includes('why') || info.why.length < 560 ? info.why : `${info.why.slice(0, 480).replace(/\s+\S*$/, '')}…`), info.why.length >= 560 && !state.shown.includes('why') ? link('Read all of it', () => reveal('why')) : null) : null),
    info ? [el('div', { class: 'over' }, el('h3', {}, 'Before and after'), splitChoice()), files.map((file) => {
      const size = file.skip ? 0 : file.add + file.del, open = state.shown.includes(file.path) || file.path === first || (!file.twin && size <= room); if (open) room -= size
      return el('section', { class: 'delta filed', 'data-file': file.path }, el('header', {}, el('h4', {}, mono(file.path)), file.how ? el('span', { class: 'tag' }, { new: 'new file', deleted: 'deleted' }[file.how]) : file.was ? el('span', { class: 'tag' }, `moved from ${file.was}`) : null, plusMinus(file.add, file.del), T().files[file.path] ? link('Open file', () => openFile(file.path, null, 'code')) : null),
        open ? diffView(file) : el('p', { class: 'note' }, file.twin ? ['The same change as in ', mono(shortest(file.twin, files.map((f) => f.path))), '. '] : null, link(`Show before and after, ${plural(size, 'line')}`, () => reveal(file.path))))
    })] : codeOf() ? el('p', { class: 'note' }, 'None of the files in this change can be shown here.') : waiting()]
}

function tablePage() {
  const t = T().tables.find((x) => x.name === state.table)
  const primary = t.columns.filter((c) => c.key).map((c) => c.name), many = t.links.filter((k) => k.from.length > 1), inMany = new Set(many.flatMap((k) => k.from)), fact = (name, ...rest) => el('p', { class: 'spots' }, el('b', {}, name), ...rest)
  const rule = (c) => [c.key ? primary.length > 1 ? 'part of the primary key' : 'primary key' : null, c.to && !inMany.has(c.name) ? `foreign key to ${c.to}` : null, c.must ? 'NOT NULL' : null, c.default !== undefined ? `default ${c.default}` : null].filter(Boolean).join(', ') || 'NULL allowed'
  const around = tableHood(t.name), verbs = ['select', 'join', 'insert', 'update', 'delete', 'replace'].map((verb) => [verb, t.lines.filter((l) => l[3] === verb).length]).filter(([, n]) => n)
  return [lead('table', 0, mono(t.name), el('p', { class: 'facts-row' }, el('span', {}, plural(t.columns.length, 'column')), el('span', {}, 'made in ', at(t.file, t.line)), t.writes.length ? [el('span', {}, 'written by'), t.writes.map(partChip)] : null, t.reads.length ? [el('span', {}, 'read by'), t.reads.map(partChip)] : null)),
    around ? el('section', { class: 'wide d-drawn' }, el('h3', {}, 'What it is joined to'), canvas(around, { legend: ['one', 'maybe', 'many', ...(around.edges.some((e) => e.how !== 'declared') ? ['guess'] : [])], note: around.more.some(Boolean) ? () => `${sum(around.more, (n) => n)} more are not drawn here. The logical model has all of them.` : null })) : null,
    el('section', { class: 'wide' }, el('h3', {}, 'Columns'), sheet(['Column', 'Type', 'Rules'], t.columns.map((c) => el('tr', {}, el('td', {}, mono(c.name)), el('td', {}, c.type), el('td', {}, rule(c)))), 'columns'),
      primary.length > 1 ? fact('Primary key', mono(primary.join(' + '))) : null, many.map((k) => fact('Foreign key', mono(k.from.join(' + ')), 'to', mono(`${k.table} (${k.to.join(', ')})`))), t.links.some((k) => k.delete !== 'NO ACTION') ? fact('On delete', t.links.filter((k) => k.delete !== 'NO ACTION').map((k) => mono(`${k.table}: ${k.delete}`))) : null, t.indexes.length ? fact('Indexes', t.indexes.map((x) => mono(`${x.unique ? 'unique ' : ''}${x.on.join(' + ')}`))) : null,
      state.shown.includes('sql') ? el('pre', { class: 'd-sql' }, el('code', {}, t.sql)) : link('Show it as SQL', () => reveal('sql'))),
    el('section', { class: 'wide' }, el('h3', {}, 'Where the code uses it', el('small', {}, verbs.map(([verb, n]) => `${n} ${verb}`).join(', '))), t.lines.length ? listing('lines', t.lines, 14, ([file, line, , verb, fn]) => el('li', {}, el('button', { type: 'button', class: 'rowlink use', title: `${file}, line ${line}`, onclick: () => openFile(file, line) }, el('b', { class: `does ${verb}` }, verb), fn ? mono(fn) : el('span', {}), mono(`${tail(file)}:${line}`))), 'place') : el('p', { class: 'note' }, 'No statement in the code names it directly.'))]
}
const reader = () => [siblings(), el('article', { class: 'page', id: 'page' }, state.change ? changePage() : state.file ? filePage() : state.table ? tablePage() : partPage())]
// After opening a line, put that line in the middle of the window.
function aim() { if (state.file && state.line && tabNow() === 'code') $(`L${state.line}`)?.scrollIntoView({ block: 'center' }) }
// The list on the left always marks the file you are reading.
// A file you chose stays marked until you scroll yourself; at the very end of the page the last file counts as the one being read.
let pinned = null; const clearPinned = () => { pinned = null }, pinnedKinds = ['wheel', 'touchmove', 'keydown', 'pointerdown']; for (const kind of pinnedKinds) addEventListener(kind, clearPinned, { passive: true, capture: true }); HOST.onUnmount(() => { for (const kind of pinnedKinds) removeEventListener(kind, clearPinned, { capture: true }) })
function follow() { if (!state.change) return; const files = [...document.querySelectorAll('.filed')], end = scrollY > 0 && scrollY + innerHeight >= document.documentElement.scrollHeight - 4, now = files.find((node) => node.dataset.file === pinned) ?? files.findLast((node) => node.getBoundingClientRect().top < (end ? innerHeight - 40 : 150)); for (const node of document.querySelectorAll('.sibs [data-to]')) { const on = node.dataset.to === (now?.dataset.file ?? ''); if (on !== node.hasAttribute('aria-current')) { if (on) { node.setAttribute('aria-current', 'true'); node.scrollIntoView({ block: 'nearest' }) } else node.removeAttribute('aria-current') } } }
let following = 0; const followOnScroll = () => { cancelAnimationFrame(following); following = requestAnimationFrame(follow) }; addEventListener('scroll', followOnScroll, { passive: true }); HOST.onUnmount(() => removeEventListener('scroll', followOnScroll))

;
// The drawings of the Technical view. Every subject opens on a picture; clicking anything in it says what it is, what it is joined to and which lines of code prove it, and leads to the page for reading.
// Places and lines were worked out when the page was built (layout.mjs); this file only draws them. Loaded after tech.js and before page.js.
const D = () => DATA.drawn[P().id], drawing = (id) => D().graphs.find((g) => g.id === id), sheets = (kind) => D().graphs.filter((g) => g.id.startsWith(`${kind}:`)), flowsOf = () => DATA.flows[P().id] ?? [], sheetNow = (kind) => { const all = sheets(kind); return all.find((g) => g.id === `${kind}:${state.sheet}`) ?? (kind === 'physical' ? [...all].sort((a, b) => b.edges.length / (1 + Math.abs(b.w / b.h - 1.6)) - a.edges.length / (1 + Math.abs(a.w / a.h - 1.6)))[0] : all[0]) }
const thingsOf = () => drawing('concept')?.things ?? [], thingOf = (table) => thingsOf().find((x) => x.tables.includes(table)), count = (d, one, two) => d && `${plural(d.nodes.length, one)}, ${plural(d.edges.length, two)}`, keysIn = () => sum(Object.values(D().keys ?? {}), (n) => n)

// tab, the name an engineer would use, the same thing in plain words, one sentence, how much is in it, and the picture
const VIEWS = {
  context: { tab: 'Context', name: 'System context', title: 'Who uses it, and what it talks to', says: 'The project in the middle, people on the left, everything outside it on the right.', n: () => count(drawing('context'), 'box', 'link').replace('boxs', 'boxes'), pic: () => drawing('context'), draw: () => canvas(drawing('context'), { legend: [...users(), ...outer(), 'call'], source: SPEC }) },
  blocks: { tab: 'Containers', name: 'Containers', title: 'What it runs as, and how the pieces talk', says: 'Everything you could start, stop or open, and where it keeps its data.', n: () => { const of = (k) => drawing('blocks').nodes.filter((n) => n.kind === k).length; return `${plural(of('piece'), 'piece')}, ${plural(drawing('blocks').nodes.filter((n) => n.kind === 'store' && !n.theirs).length, 'store')}, ${of('system')} outside` }, pic: () => drawing('blocks'), draw: () => canvas(drawing('blocks'), { legend: [...users(), 'piece', ...stores('blocks'), ...outer(), 'call'], source: SPEC }) },
  parts: { tab: 'Components', name: 'Components', title: 'What makes up the application core', says: () => { const d = drawing('parts'); return d && d.how === 'lens' ? `Inside ${String(d.boundary || 'the boundary').replace(/ \/ Python$/, '')} · Select a component to see its responsibility and source.` : 'An arrow points at the part being used. The number is how many lines of code do it.' }, n: () => { const d = drawing('parts'); return d && d.how === 'lens' ? `${plural(d.nodes.length, 'component')}, ${plural(d.edges.length, 'link')}` : `${plural(drawing('parts').nodes.length, 'part')}, ${drawing('parts').edges.length} strongest links` }, pic: () => drawing('parts'), draw: () => componentsView() },
  links: { tab: 'Matrix', name: 'Communication matrix', title: 'Every link between the parts, at once', says: 'Read across: the part on the left uses the part at the top.', n: () => `${num(between())} imports`, pic: () => 'grid', draw: () => linksView() },
  concept: { tab: 'Conceptual', name: 'Conceptual data model', title: 'What it keeps track of, and how those things relate', says: 'One box for each thing the project knows about. Read a line from left to right, or from top to bottom.', n: () => thingsOf().length && plural(thingsOf().length, 'thing'), pic: () => drawing('concept'), draw: () => { const d = drawing('concept'); return canvas(d, { legend: d.edges.length ? ['one', 'maybe', 'many', ...(d.edges.some((e) => e.how !== 'declared') ? ['guess'] : [])] : [], source: 'Solid lines are keys the database itself declares. Each box has the colour of its group on the map of tables.' }) } },
  logical: { tab: 'Logical', name: 'Logical data model', title: 'Every table, and the keys that join them', says: 'Tables that belong together share a frame. Each shows its keys, then its main columns. Click one to light up what it is joined to.', n: () => drawing('logical') && `${plural(drawing('logical').nodes.length, 'table')}, ${plural(keysIn(), 'key')}`, pic: () => drawing('logical'), draw: () => logicalView() },
  physical: { tab: 'Physical', name: 'Physical data model', title: 'Every column, type and key', says: 'One group of tables at a time, with the tables next door it is tied to.', n: () => sheets('physical').length && plural(sum(T().tables, (t) => t.columns.length), 'column'), pic: () => sheetNow('physical'), draw: () => physicalView() },
  dataflow: { tab: 'Data flow', name: 'Data flow', title: 'Who puts data in, what is kept, and who takes it out', says: 'The thicker the line, the more places in the code do it.', n: () => drawing('dataflow') && count(drawing('dataflow'), 'box', 'flow').replace('boxs', 'boxes'), pic: () => drawing('dataflow'), draw: () => canvas(drawing('dataflow'), { heads: ['Outside', 'Puts data in', 'What is kept', 'Takes data out'], legend: ['puts', 'back', ...(drawing('dataflow').edges.some((e) => e.how === 'outside') ? ['outer'] : [])], note: () => { const d = drawing('dataflow'), only = d.nodes.filter((n) => n.kind === 'data' && !d.edges.some((e) => e.a === n.id) && !d.edges.some((e) => e.b === n.id && e.both)); return only.length ? `No code in another part was found reading ${only.map((n) => n.name).join(', ').replace(/, ([^,]*)$/, ' or $1')}.` : '' }, source: 'Each line is coloured by the part that writes or reads. Counted from the INSERT, UPDATE, DELETE and SELECT statements in the code. SQL put together while running can be missed.' }) },
  flows: { tab: 'Sequence', name: 'Sequence diagrams', title: 'What happens, step by step', says: 'Recorded while the project\'s own tests ran, so every arrow really happened.', n: () => flowsOf().length && plural(flowsOf().length, 'recorded run'), pic: () => 'flow', draw: () => flowsView() },
  states: { tab: 'States', name: 'State diagrams', title: 'The life of each thing, from start to finish', says: 'Every move seen while the project\'s own tests ran, named after the code that makes it.', n: () => sheets('states').length && plural(sheets('states').length, 'life cycle'), pic: () => sheetNow('states'), draw: () => statesView() },
  events: { tab: 'Events', name: 'Event contracts', title: 'The messages it sends, what they carry, and who listens', says: 'Senders on the left, the message in the middle, listeners on the right.', n: () => drawing('events') && plural(drawing('events').nodes.filter((n) => n.kind === 'event').length, 'event'), pic: () => drawing('events'), draw: () => canvas(drawing('events'), { legend: ['call', 'quiet'], source: 'Read from the calls in the code that send it, and the calls that listen for it.' }) },
  api: { tab: 'API and data', name: 'API contracts', title: 'What each group of calls does to the data', says: 'C creates, R reads, U updates, D deletes. Seen while the project\'s own tests ran.', n: () => D().api.seen > 0 && plural(D().api.groups.length, 'group'), pic: () => 'crud', draw: () => crudView() },
  calls: { tab: 'Endpoints', name: 'Endpoints', title: 'Every address it answers', says: 'Click where to open the code that answers.', n: () => T().routes.length && plural(T().routes.length, 'endpoint'), draw: () => apiView() },
  runs: { tab: 'Deployment', name: 'Deployment', title: 'What runs on the Docker host', says: () => { const d = drawing('runs'); if (!d) return 'Where everything runs, and how it is reached.'; if (d.how === 'layers') return `${d.host || 'Docker host'} · Compose configuration, not a live environment.${d.observed ? ' A recorded observation is shown beside it, not live status.' : ' No recorded run, so live status is unknown.'}`; return `Boxes inside boxes: a machine, the programs on it, and what lives in each. The words on a line say how one reaches the other${d.ports ? ', and on which port' : ''}.` }, n: () => { const d = drawing('runs'); return d && d.how === 'layers' ? plural(d.nodes.filter((n) => n.kind === 'service').length, 'service') : (d && plural(d.frames.length, 'place')) }, pic: () => drawing('runs'), draw: () => layersView() },
  build: { tab: 'Pipeline', name: 'Build pipeline', title: 'How a workflow builds and publishes', says: 'Each workflow: its jobs, their real needs edges, matrix branches and joins. Steps live inside their job. Publishing an image is not deploying it.', n: () => { const all = D().graphs.filter((g) => g.id.startsWith('build:') && !g.all_jobs); return all.length && plural(all.length, 'workflow') }, pic: () => D().graphs.find((g) => g.id.startsWith('build:') && g.primary) || D().graphs.find((g) => g.id.startsWith('build:')), draw: () => pipelineView() },
  libs: { tab: 'Libraries', name: 'Libraries', title: 'What it is built with, and which part needs what', says: 'Only what the running project needs. The list below has everything, development tools included.', n: () => T().libs.length && plural(T().libs.length, 'library').replace('librarys', 'libraries'), pic: () => drawing('libs'), draw: () => [drawing('libs') ? canvas(drawing('libs'), { heads: ['Part', 'Library and version'], legend: [] }) : null, libsView()].flat() },
  docs: { tab: 'Documents', name: 'Documents', title: 'What is already written down', says: 'And how much the code has changed since each one was last touched.', n: () => T().docs.length && plural(T().docs.length, 'document'), draw: () => docsView() } }
const SPEC = 'Drawn from lines of the project\'s own code. Every box and line keeps the file and line that prove it: click to see them.'
const GROUPS = [['Structure', ['context', 'blocks', 'parts', 'links']], ['Data', ['concept', 'logical', 'physical', 'dataflow']], ['Behaviour', ['flows', 'states', 'events']], ['APIs', ['api', 'calls']], ['Delivery', ['runs', 'build', 'libs']], ['Documents', ['docs']]]
const users = () => { const all = drawing('blocks').nodes.filter((n) => n.kind === 'person'); return [...(all.some((n) => !n.agent) ? ['person'] : []), ...(all.some((n) => n.agent) ? ['agent'] : [])] }
const stores = (id) => ['store', ...(drawing(id).nodes.some((n) => n.theirs) ? ['theirs'] : [])]
const outer = () => { const all = drawing('blocks').nodes.filter((n) => n.kind === 'system'); return [...(all.some((n) => n.local) ? ['local'] : []), ...(all.some((n) => !n.local) ? ['system'] : [])] }
const has = (key) => Boolean(VIEWS[key].n()), groupOf = (key) => GROUPS.find(([, keys]) => keys.includes(key))

// ---------- lines
const unitOf = ([x1, y1], [x2, y2]) => { const n = Math.hypot(x2 - x1, y2 - y1) || 1; return [(x2 - x1) / n, (y2 - y1) / n] }, at2 = (n) => Math.round(n * 10) / 10
function lineOf(e, round = 7) {
  const p = e.pts; if (e.curve) { const [[x1, y1], [x2, y2]] = p, m = (x2 - x1) * .48; return `M${x1},${y1} C${at2(x1 + m)},${y1} ${at2(x2 - m)},${y2} ${x2},${y2}` }
  let d = `M${p[0]}`, from = p[0]; const over = (to) => { if (from[1] !== to[1]) return ''; const way = Math.sign(to[0] - from[0]); return (e.hops ?? []).filter(([x, y]) => y === to[1] && x > Math.min(from[0], to[0]) + 7 && x < Math.max(from[0], to[0]) - 7).sort((a, b) => (a[0] - b[0]) * way).map(([x, y]) => ` L${at2(x - 5 * way)},${y} A5,5 0 0,${way > 0 ? 1 : 0} ${at2(x + 5 * way)},${y}`).join('') }
  for (let i = 1; i < p.length - 1; i++) { const a = unitOf(p[i], p[i - 1]), b = unitOf(p[i], p[i + 1]), k = Math.min(round, Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]) / 2, Math.hypot(p[i][0] - p[i + 1][0], p[i][1] - p[i + 1][1]) / 2), start = [at2(p[i][0] + a[0] * k), at2(p[i][1] + a[1] * k)], end = [at2(p[i][0] + b[0] * k), at2(p[i][1] + b[1] * k)]; d += `${over(start)} L${start} Q${p[i]} ${end}`; from = end }
  return `${d}${over(p.at(-1))} L${p.at(-1)}`
}
// What stands at the end of a line: an arrow head, or the marks a data model uses for one, none-or-one, and many.
function tipOf(kind, [x, y], [ux, uy]) {
  const on = (back, side) => `${at2(x - ux * back - uy * side)},${at2(y - uy * back + ux * side)}`
  if (kind === 'arrow') return `M${on(8, 5)} L${on(.5, 0)} L${on(8, -5)}`
  if (kind === 'many') return `M${on(0, 6)} L${on(10, 0)} L${on(0, -6)} M${on(10, 0)} a3.4,3.4 0 1,0 ${at2(-ux * 6.8)},${at2(-uy * 6.8)} a3.4,3.4 0 1,0 ${at2(ux * 6.8)},${at2(uy * 6.8)}`
  if (kind === 'one') return `M${on(6, 5)} L${on(6, -5)} M${on(10, 5)} L${on(10, -5)}`
  if (kind === 'maybe') return `M${on(6, 5)} L${on(6, -5)} M${on(9, 0)} a3.6,3.6 0 1,0 ${at2(-ux * 7.2)},${at2(-uy * 7.2)} a3.6,3.6 0 1,0 ${at2(ux * 7.2)},${at2(uy * 7.2)}`
  return ''
}
const tipsOf = (e) => { const p = e.pts, out = e.curve ? [[1, 0], [-1, 0]] : [unitOf(p.at(-2), p.at(-1)), unitOf(p[1], p[0])]; return e.ends ? [tipOf(e.ends[1], p.at(-1), out[0]), tipOf(e.ends[0], p[0], out[1])] : e.curve && !e.arrows ? [] : [tipOf('arrow', p.at(-1), out[0]), e.both ? tipOf('arrow', p[0], out[1]) : ''] }
const zoneOfEdge = (d, e) => { const n = d.nodes.find((x) => x.id === (e.how === 'reads' || e.how === 'hears' ? e.b : e.a)); return n?.zone ?? 0 }
const tableZone = (d, e) => { const n = d.nodes.find((x) => x.id === e.a); return n?.kind === 'table' && !e.trunk ? n.zone ?? d.frames.find((f) => f.id === n.in)?.zone ?? 0 : 0 }
function wire(d, e) {
  const g = svg('g', { class: `d-wire w-${(e.how ?? 'call').replace(/ .*|[^a-z ]/g, '') || 'call'}${e.soft ? ' w-soft' : ''}${e.trunk ? ' w-trunk' : ''}${e.curve ? ' w-curve' : ''}`, 'data-e': e.id, 'data-z': e.curve && !e.ends ? zoneOfEdge(d, e) : tableZone(d, e) }), line = lineOf(e)
  g.append(svg('path', { d: line, class: 'd-line', ...(e.weight ? { style: `--w:${e.weight}` } : {}) })); for (const tip of tipsOf(e)) if (tip) g.append(svg('path', { d: tip, class: 'd-end' })); g.append(svg('path', { d: line, class: 'd-hit' })); g.addEventListener('click', () => choose(`e:${e.id}`)); return g
}

// ---------- boxes
const KINDS = { person: 'user', system: 'globe', store: 'database', app: 'monitor', service: 'server', command: 'terminal', plugin: 'plug', worker: 'refresh-cw', piece: 'box', thing: 'box', data: 'database', table: 'table', trigger: 'zap', job: 'list-checks', gate: 'shield-check', lib: 'package', event: 'mail' }
const iconFor = (n) => n.agent ? 'bot' : n.kind === 'part' ? iconOf(n.name) : n.kind === 'piece' ? KINDS[n.sort] ?? 'box' : n.local ? 'app-window' : KINDS[n.kind], cut = (text, n) => text.length > n ? `${text.slice(0, n - 1)}…` : text
const commits = (name) => { const n = changesIn(name).length; return el('span', { class: 'mark' }, latest() === name ? el('span', { class: 'pill' }, 'Latest') : null, el('span', { class: 'count' }, n ? plural(n, 'commit') : 'No commits')) }
const can = (n) => { const r = 8, w = n.w - 1, h = n.h - 1, s = svg('svg', { class: 'd-can', width: n.w, height: n.h, 'aria-hidden': 'true' }); s.append(svg('path', { d: `M1,${r} V${h - r} A${(w - 1) / 2},${r} 0 0,0 ${w},${h - r} V${r}`, class: 'body' }), svg('ellipse', { cx: (w + 1) / 2, cy: r, rx: (w - 1) / 2, ry: r - 1, class: 'lid' })); return s }
function inside(n) {
  const head = (...rest) => [icon(iconFor(n)), el('span', { class: 'in' }, el('strong', {}, n.kind === 'part' ? nameOf(n.name) : (n.title ?? n.name)), ...rest)]
  if (n.kind === 'project') return [el('strong', {}, icon('layout-dashboard'), n.name), el('small', {}, P().story), el('small', { class: 'd-open' }, `Inside: ${plural(n.pieces.filter((p) => p.kind === 'piece').length, 'running piece')} and ${plural(n.pieces.filter((p) => p.kind === 'store').length, 'store')}`)]
  if (n.kind === 'part') return head(...(n.plain ? [] : [el('small', {}, `${plural(filesOf(n.name).length, 'file')}, ${num(linesOf(n.name))} lines`), commits(n.name)]))
  if (n.kind === 'thing') return head(el('small', {}, n.what))
  if (n.kind === 'data') return head(el('small', {}, plural(n.tables.length, 'table')))
  if (n.kind === 'table' && n.brief) return [n.tag ? el('b', { class: `d-tag is-${n.tag}`, title: n.tag === 'declared' ? 'Belongs to a project, by a declared key' : 'Carries the project\'s id, but no key is declared' }, 'P') : null, el('strong', {}, mono(n.name)), el('small', { class: 'd-keys' }, n.keys.map(([how, c]) => [el('span', { class: `d-key is-${how}` }, c), ' '])), n.attrs.length ? el('small', { class: 'd-attrs' }, `${n.attrs.join(', ')}${n.rest ? ` +${n.rest}` : ''}`) : null]
  if (n.kind === 'table') return [el('strong', {}, mono(n.name)), el('span', { class: 'd-cols' }, n.cols.map((c) => el('span', { class: `d-col${c.key ? ' is-key' : c.to.length ? c.loose ? ' is-loose' : ' is-fk' : ''}`, 'data-c': c.name }, el('i', { class: c.key || c.to.length ? `d-key is-${c.key ? 'key' : c.loose ? 'loose' : 'fk'}` : null }), el('span', {}, c.name), n.far ? null : el('small', {}, c.type))), n.more ? el('span', { class: 'd-col is-rest' }, el('i', {}), `and ${n.more} more`) : null)]
  if (n.kind === 'state') return [el('strong', {}, n.name)]
  if (n.kind === 'event') return head(n.carries.length ? el('small', {}, `carries ${n.carries.join(', ')}`) : null, n.quiet ? el('small', { class: 'd-warn' }, 'nothing here listens for it') : null)
  if (n.kind === 'job') return head(n.tech ? el('small', {}, n.tech) : null, el('span', { class: 'd-steps' }, n.steps.map((s) => el('span', {}, s))), n.only ? el('small', {}, `only if ${n.only}`) : null)
  if (n.kind === 'store') return [can(n), ...head(n.tech ? el('small', {}, n.tech) : null, n.what && !n.short ? el('small', { class: 'd-what' }, n.what) : null)]
  return head(n.tech ? el('small', {}, n.tech) : null, (n.via ?? []).map((v) => el('small', { class: 'd-via' }, v)), n.what && !n.short ? el('small', { class: 'd-what' }, n.what) : null)
}
function node(d, n) {
  const css = `left:${n.x}px;top:${n.y}px;width:${n.w}px;height:${n.h}px`; if (n.kind === 'start') return el('span', { class: 'd-node k-start', style: css, 'data-n': n.id, title: 'It begins here' })
  return el('button', { type: 'button', class: `d-node k-${n.kind}${['brief', 'far', 'quiet', 'mid', 'hub', 'main', 'tag', 'local', 'agent', 'idle', 'theirs'].filter((x) => n[x]).map((x) => ` is-${x}`).join('')}${n.end ? ' is-final' : ''}${n.kind === 'part' && !n.plain && latest() === n.name ? ' is-last' : ''}`, style: css, 'data-n': n.id, 'data-part': n.kind === 'part' && !n.plain ? n.name : null, 'data-z': n.kind === 'table' ? n.zone ?? d.frames.find((f) => f.id === n.in)?.zone ?? 0 : n.zone ?? 0, onclick: (event) => { event.stopPropagation(); choose(`n:${n.id}`) } }, ...inside(n))
}
const frameNode = (f) => { const move = { style: f.tx ? `margin-left:${f.tx + 4}px` : null }, act = { type: 'button', onclick: (event) => { event.stopPropagation(); choose(`f:${f.id}`) } }; return el('div', { class: `d-frame f-${f.kind}`, style: `left:${f.x}px;top:${f.y}px;width:${f.w}px;height:${f.h}px`, 'data-f': f.id, 'data-z': f.zone ?? 0 }, f.kind === 'thing' || f.kind === 'whole' ? el('button', { ...act, ...move }, f.label) : null) }
// Titles of places lie above the lines, so none can strike through one.
const titleNode = (f) => f.kind === 'thing' || f.kind === 'whole' ? null : el('span', { class: `d-title f-${f.kind}`, style: `left:${f.x + (f.tx ?? 0) + 1.5}px;top:${f.y + (f.ty ?? 0) + 1.5}px`, 'data-t': f.id }, f.label)
const sayNode = (e) => el('button', { type: 'button', class: `d-say w-${(e.how ?? '').replace(/[^a-z]/g, '')}`, style: `left:${e.lx}px;top:${e.ly}px;width:${e.label.w}px;height:${e.label.h}px`, 'data-e': e.id, onclick: (event) => { event.stopPropagation(); choose(`e:${e.id}`) } }, e.label.lines.flatMap((l, i) => i ? [el('br'), l] : [l]), e.label.how ? el('i', {}, `[${e.label.how}]`) : null)

// ---------- the canvas: always the whole drawing at reading size, with zoom on top. The page scrolls, never a box inside it.
const LEGEND = { call: ['arrow', 'points at what is used'], import: ['arrow', 'uses'], two: ['two', 'use each other'], one: ['one', 'exactly one'], maybe: ['maybe', 'none or one'], many: ['many', 'any number, or none'], guess: ['dash', 'joined in the code, no key declared'], trunk: ['trunk', 'the project owns tables in the frame'], tag: ['tag', 'belongs to a project, by a declared key'], tagloose: ['tagloose', 'carries the project\'s id, no key declared'], main: ['main', 'the main table of its group'], puts: ['arrow', 'the way the data goes'], back: ['two', 'puts it in and reads it back'], outer: ['dots', 'talks to something outside'], owns: ['faint', 'belongs to a project'], person: ['person', 'a person'], agent: ['agent', 'an AI agent'], piece: ['piece', 'part of the project'], store: ['store', 'where it keeps data'], theirs: ['theirs', 'a file of another program'], system: ['system', 'a service elsewhere'], local: ['local', 'another program on this machine'], place: ['place', 'where it runs'], writes: ['thick', 'puts in, coloured by part'], quiet: ['quiet', 'nothing in the code listens for it'], seen: ['arrow', 'the code can make this move'], against: ['against', 'seen, though the written rules forbid it'], allowed: ['dash', 'allowed by the written rules, never seen'], given: ['dash', 'put there by a test, not by the code'], final: ['final', 'no test moves it on from here'], start: ['start', 'begins here'],
  pk: ['pk', 'the table\'s own key'], fk: ['fk', 'key to another table'], loose: ['loose', 'looks like a key, none declared'], self: ['self', 'points to its own table'], hub: ['hub', 'the table most others belong to'], join: ['join', 'only joins two others'], idle: ['idle', 'no code was found that writes to it'] }
function key(names) {
  const line = (cls, tip) => { const s = svg('svg', { class: 'd-sample', viewBox: '0 0 44 16', 'aria-hidden': 'true' }), g = svg('g', { class: `d-wire ${cls}` }); g.append(svg('path', { d: 'M2,8 H42', class: 'd-line' })); if (tip) g.append(svg('path', { d: tipOf(tip, [42, 8], [1, 0]), class: 'd-end' })); if (cls === 'w-both') g.append(svg('path', { d: tipOf('arrow', [2, 8], [-1, 0]), class: 'd-end' })); s.append(g); return s }, box = (cls) => el('span', { class: `d-node d-swatch ${cls}`, 'data-z': 0 }), dot = (how) => el('i', { class: `d-key is-${how}` })
  const mark = { arrow: () => line('', 'arrow'), two: () => line('w-both', 'arrow'), dots: () => line('w-outside w-both', 'arrow'), faint: () => line('w-soft', 'many'), tag: () => el('b', { class: 'd-tag is-declared' }, 'P'), tagloose: () => el('b', { class: 'd-tag is-loose' }, 'P'), main: () => box('k-table is-main'), one: () => line('', 'one'), maybe: () => line('', 'maybe'), many: () => line('', 'many'), dash: () => line('w-by', ''), trunk: () => line('w-trunk', 'many'), thick: () => line('w-thick', ''), against: () => line('w-against', 'arrow'), person: () => icon('user'), agent: () => icon('bot'), piece: () => box('k-piece'), store: () => box('k-store'), theirs: () => box('k-store is-theirs'), system: () => box('k-system'), local: () => box('k-system is-local'), quiet: () => box('k-event is-quiet'), final: () => box('k-state is-final'), hub: () => box('k-table is-hub'), join: () => box('k-table is-join'), idle: () => box('k-table is-idle'), start: () => box('k-start'), place: () => el('span', { class: 'd-frame f-place d-swatch' }), pk: () => dot('key'), fk: () => dot('fk'), loose: () => dot('loose'), self: () => dot('self') }
  return names.length ? el('ul', { class: 'd-legend', 'aria-label': 'What the shapes mean' }, names.map((name) => el('li', {}, mark[LEGEND[name][0]](), LEGEND[name][1]))) : null
}
let shown = null
function canvas(d, { legend = [], more = [], note, source: from, heads, tools = [] } = {}) {
  shown = d; const wires = svg('svg', { class: 'd-wires', width: d.w, height: d.h, viewBox: `0 0 ${d.w} ${d.h}` }), world = el('div', { class: 'd-world', id: 'world', style: `width:${d.w}px;height:${d.h}px`, onclick: () => choose(null) }, d.frames.map(frameNode))
  wires.append(...[...d.edges].sort((a, b) => Boolean(b.soft || b.trunk) - Boolean(a.soft || a.trunk)).map((e) => wire(d, e))); world.append(wires, ...d.frames.map(titleNode).filter(Boolean), ...d.nodes.map((n) => node(d, n)), ...d.edges.filter((e) => e.label && e.lx !== undefined).map(sayNode))
  const zoom = el('div', { class: 'd-zoom', role: 'group', 'aria-label': 'Zoom' }, el('button', { type: 'button', 'aria-label': 'Zoom out', title: 'Zoom out', onclick: () => zoomTo(state.zoom / 1.25) }, icon('minus')), el('button', { type: 'button', id: 'scale', title: 'Back to reading size', onclick: () => zoomTo(1) }, '100%'), el('button', { type: 'button', 'aria-label': 'Zoom in', title: 'Zoom in', onclick: () => zoomTo(state.zoom * 1.25) }, icon('plus')), el('button', { type: 'button', title: 'See the whole drawing in one window', onclick: () => zoomTo('whole') }, 'Whole'))
  const rest = state.shown.includes('marks'), whole = d.h < 470 && d.w <= 1262
  return [el('div', { class: 'd-above' }, el('div', { class: 'd-keyed' }, key(rest ? [...legend, ...more] : legend), more.length ? link(rest ? 'Fewer marks' : `${more.length} more marks`, () => { amend({ shown: rest ? state.shown.filter((x) => x !== 'marks') : [...state.shown, 'marks'] }); redraw() }) : null), el('div', { class: 'acts' }, ...tools, whole ? null : zoom)), heads ? el('div', { class: 'd-heads', id: 'heads' }, [...new Set(d.nodes.map((n) => n.col))].sort((a, b) => a - b).map((c, i, all) => { const n = d.nodes.find((x) => x.col === c); return el('b', { style: `--x:${n.x / d.w};--y:${n.w / d.w}` }, heads[all.length === heads.length ? i : c]) })) : null,
    el('div', { class: 'd-wrap', id: 'wrap' }, el('aside', { class: 'd-about', id: 'about', 'aria-live': 'polite' }), el('div', { class: 'd-canvas', id: 'canvas', tabindex: '-1', onpointerdown: drag }, el('div', { class: 'd-room', id: 'room' }, world))), note || from ? source(note ? `${note()} ` : '', from ?? '') : null]
}
function isDetailSheet(about) { return getComputedStyle(about).position === 'fixed' }
// The part of the window a whole drawing can use without anything drawn over it: below any bar that
// sticks to the top of the window (the trail at desktop), above any fixed sheet at the bottom (the open
// detail at 420 px) and beside the floating detail card when there is room. One rectangle in window
// pixels; it does not depend on where the page is scrolled right now.
function freeArea() {
  const box = $('canvas'), cv = box.getBoundingClientRect(), gap = 8
  let top = 0, bottom = innerHeight, wide = box.clientWidth
  const cx = cv.left + cv.width / 2, about = $('about')
  for (const el of document.querySelectorAll('.hps-atlas *')) {
    if (el === about) continue // measure the detail once, in its current layout, below
    const style = getComputedStyle(el)
    if (style.position !== 'sticky' && style.position !== 'fixed') continue
    if (style.display === 'none' || style.visibility === 'hidden') continue
    const r = el.getBoundingClientRect()
    if (r.width < 8 || r.height < 8 || r.right <= cv.left || r.left >= cv.right) continue
    if (style.position === 'sticky' && parseFloat(style.top) <= gap) top = Math.max(top, parseFloat(style.top) + r.height) // a bar that sticks to the top
    else if (r.bottom >= innerHeight - gap && r.top >= innerHeight / 2) bottom = Math.min(bottom, r.top)
    else if (style.position === 'fixed' && r.top <= gap && r.bottom <= innerHeight / 2) top = Math.max(top, r.bottom)
  }
  const card = about?.querySelector('.d-told')
  if (card) {
    // A fixed sheet grows upwards past halfway. On desktop the sticky wrapper is zero-sized.
    const sheet = isDetailSheet(about)
    const r = (sheet ? about : card).getBoundingClientRect()
    if (r.width > 8 && r.height > 8 && r.right > 0 && r.left < innerWidth) {
      if (sheet) bottom = Math.min(bottom, r.top)
      else if (r.top < bottom && r.bottom > top) {
        const side = (r.left + r.right) / 2 > cx ? r.left - cx : cx - r.right
        if (side > 40) wide = Math.min(wide, Math.max(120, 2 * (side - gap)))
        else top = Math.max(top, Math.min(r.bottom + gap, innerHeight * .6))
      }
    }
  }
  const start = top ? top + gap : 0, end = bottom - gap
  return { top: start, bottom: Math.max(start, end), wide }
}
function fit() {
  if (!$('canvas') || !shown) return; const box = $('canvas'), full = box.clientWidth
  // Whole fits the drawing in the clear part of the window (freeArea), with the canvas top 8 px down:
  // the navigation bar and an open detail sheet are not drawn over it. Reading size and zoom are unchanged.
  const area = state.zoom === 'whole' ? freeArea() : null
  const wide = area ? area.wide : full, base = Math.max(Math.min(1, wide / shown.w), full < 760 ? .7 : .55)
  const at = 8
  const top = area ? Math.max(0, area.top - at) : 0
  const room = area ? Math.max(0, area.bottom - Math.max(area.top, at)) : 0
  const k = state.zoom === 'whole' ? Math.max(.05, Math.min(1, wide / shown.w, room / shown.h)) : base * state.zoom
  $('world').style.transform = `scale(${k})`; $('world').style.top = `${top}px`; if ($('scale')) $('scale').textContent = `${Math.round(k * 100)}%`
  Object.assign($('room').style, { width: `${Math.ceil(shown.w * k)}px`, height: `${Math.ceil(shown.h * k) + top}px` }); $('canvas').classList.toggle('roomy', shown.w * k > full + 1); shown.k = k
  if ($('heads')) Object.assign($('heads').style, { width: `${Math.ceil(shown.w * k)}px`, display: shown.w * k > full + 1 ? 'none' : '' })
}
// Whole: fit to the clear part of the window, put the canvas top 8 px down, and keep enough page below it
// that the window can stay scrolled there (the drawing shrinks, and the heads or notes around it change).
function fitWhole() {
  const box = $('canvas'), wrap = $('wrap')
  const place = () => {
    for (let round = 0; round < 3; round++) {
      fit()
      const page = Math.max(0, Math.round(box.getBoundingClientRect().top + scrollY - 8))
      const short = page + innerHeight - document.documentElement.scrollHeight
      if (short > 0) wrap.style.paddingBottom = `${(parseFloat(wrap.style.paddingBottom) || 0) + short}px`
      scrollTo(0, page)
    }
  }
  place()
}
function zoomTo(z, spot) {
  const box = $('canvas'), was = shown.k, x = spot ? spot[0] : box.clientWidth / 2, left = (box.scrollLeft + x) / was; state.zoom = z === 'whole' ? 'whole' : Math.min(3, Math.max(.3, typeof z === 'number' && !Number.isNaN(z) ? z : 1))
  // Whole brings the canvas to the top of the window first, so the drawing that fits the clear part of
  // the window is in it. Leaving Whole drops the room kept below the canvas.
  if (state.zoom === 'whole') fitWhole()
  else { $('wrap').style.paddingBottom = ''; fit() }
  box.scrollLeft = left * shown.k - x
}
function drag(event) {
  if (event.button || event.pointerType === 'touch' || event.target.closest('button, .d-hit') || !$('canvas').classList.contains('roomy')) return; const box = $('canvas'), x = event.clientX, y = event.clientY, left = box.scrollLeft, top = scrollY; box.setPointerCapture(event.pointerId); box.classList.add('held')
  const move = (e) => { box.scrollLeft = left - (e.clientX - x); scrollTo(0, top - (e.clientY - y)) }, done = () => { box.classList.remove('held'); box.removeEventListener('pointermove', move) }; box.addEventListener('pointermove', move); box.addEventListener('pointerup', done, { once: true }); box.addEventListener('pointercancel', done, { once: true })
}
const zoomWheel = (event) => { if (!event.ctrlKey || !event.target.closest?.('#canvas')) return; event.preventDefault(); const now = state.zoom === 'whole' ? 1 : state.zoom; zoomTo(now * (event.deltaY < 0 ? 1.12 : 1 / 1.12), [event.clientX - $('canvas').getBoundingClientRect().left]) }; addEventListener('wheel', zoomWheel, { passive: false }); HOST.onUnmount(() => removeEventListener('wheel', zoomWheel))

// ---------- choosing something: it and everything joined to it stay lit, and a card says what it is
const tableOf = (text) => text.split('.')[0]
function near(d, pick) {
  const nodes = new Set(), edges = new Set(), frames = new Set(); if (!pick) return { nodes, edges, frames }
  const kind = pick[0], id = pick.slice(2), add = (e) => { edges.add(e.id); nodes.add(e.a); if (e.b.startsWith('frame:')) { frames.add(e.b.slice(6)); for (const k of e.keys ?? []) nodes.add(tableOf(k)) } else nodes.add(e.b) }
  if (kind === 'e') { const e = d.edges.find((x) => x.id === id); if (e) add(e) }
  if (kind === 'n') { nodes.add(id); for (const e of d.edges) { if (e.trunk && e.a !== id) { if (e.keys.some((k) => tableOf(k) === id)) { edges.add(e.id); nodes.add(e.a) } } else if (e.a === id || e.b === id) add(e) } }
  if (kind === 'f') { frames.add(id); for (const n of d.nodes) if (n.in === id) nodes.add(n.id); for (const e of d.edges) if (nodes.has(e.a) && d.nodes.find((n) => n.id === e.a)?.in === id || d.nodes.find((n) => n.id === e.b)?.in === id) add(e) }
  return { nodes, edges, frames }
}
function glow(pick, faint) {
  const world = $('world'); if (!world || !shown) return; const { nodes, edges, frames } = near(shown, pick), id = pick?.slice(2); world.classList.toggle('lit', Boolean(pick)); world.classList.toggle('hover', Boolean(pick && faint))
  for (const n of world.querySelectorAll('.d-node')) { n.classList.toggle('on', nodes.has(n.dataset.n)); n.classList.toggle('chosen', pick?.[0] === 'n' && n.dataset.n === id && !faint) } for (const e of world.querySelectorAll('[data-e]')) e.classList.toggle('on', edges.has(e.dataset.e)); for (const f of world.querySelectorAll('.d-frame')) f.classList.toggle('on', frames.has(f.dataset.f) || [...nodes].some((x) => shown.nodes.find((n) => n.id === x)?.in === f.dataset.f))
}
function choose(pick) { if (pick === state.pick || (!pick && !state.pick)) pick = null; amend({ pick }); glow(pick); tell(); if (pick) $('about').querySelector('button')?.focus({ preventScroll: true }) }
const lightHover = (event) => { if (!state.tech || state.pick || !$('world') || event.pointerType === 'touch') return; const hit = event.target.closest?.('#world [data-n], #world [data-e]'); glow(hit ? hit.dataset.n ? `n:${hit.dataset.n}` : `e:${hit.dataset.e}` : null, true) }; addEventListener('pointerover', lightHover, { passive: true }); HOST.onUnmount(() => removeEventListener('pointerover', lightHover))
const proofLines = (proof, key = 'proof') => { const open = state.shown.includes(key), list = open ? proof.slice(0, 40) : proof.slice(0, 4); return proof.length ? [el('h4', {}, proof.length === 1 ? 'The line that shows it' : `The ${proof.length > 40 ? num(proof.length) : proof.length} lines that show it`), el('ul', { class: 'd-proof' }, list.map(([file, line, text]) => el('li', {}, at(file, line), mono(cut(text, 120), 'quote')))), proof.length > list.length ? link(open ? `and ${proof.length - list.length} more` : `Show ${Math.min(40, proof.length)}`, () => { amend({ shown: [...state.shown, key] }); tell() }) : null] : null }
const titleOf = (d, id) => { const n = d.nodes.find((x) => x.id === id); return n ? n.kind === 'part' ? nameOf(n.name) : n.name : id === 'project' ? P().label : id.replace(/^frame:/, '') }
function joinsOf(d, id) {
  const list = d.edges.filter((e) => e.a === id || e.b === id); if (!list.length) return null
  const say = (e) => { const out = e.a === id, other = titleOf(d, out ? e.b : e.a), me = titleOf(d, id); if (e.says) return out ? [`${cap(e.says)} `, el('b', {}, other), e.how ? el('small', {}, ` ${e.how}`) : null] : [el('b', {}, other), ` ${e.says} it`, e.how ? el('small', {}, ` ${e.how}`) : null]; if (e.ends) { const mine = e.ends[out ? 0 : 1], theirs = e.ends[out ? 1 : 0], w = { one: 'exactly one', maybe: 'none or one', many: 'any number of' }; return mine === 'many' ? [`Each `, el('b', {}, other), ` has ${w[mine]} ${me}`] : [`Each ${me} has ${w[theirs]} `, el('b', {}, other)] } const w = { writes: out ? 'Puts data in' : 'Filled by', reads: out ? 'Used by' : 'Takes data from', sends: out ? 'Sends' : 'Sent by', hears: out ? 'Heard by' : 'Listens to', uses: out ? 'Needs' : 'Needed by', outside: out ? 'Called by' : 'Calls', seen: out ? 'Can become' : 'Can come from', against: out ? 'Can become' : 'Can come from', allowed: out ? 'May become' : 'May come from', starts: 'Starts here from', given: 'Put here by', then: out ? 'Then' : 'After' }[e.how] ?? (out ? 'Uses' : 'Used by'); return [`${w} `, el('b', {}, other === '(new)' ? 'new' : other), e.n ? el('small', {}, ` ${plural(e.n, e.how === 'seen' || e.how === 'against' ? 'time' : 'line')}`) : null] }
  const open = state.shown.includes('joins'), some = open ? list : list.slice(0, 7); return [el('h4', {}, 'Joined to'), el('ul', { class: 'd-joined' }, some.map((e) => el('li', {}, el('button', { type: 'button', class: 'rowlink', onclick: () => choose(`e:${e.id}`) }, el('span', {}, say(e)))))), list.length > some.length ? link(`Show all ${list.length}`, () => { amend({ shown: [...state.shown, 'joins'] }); tell() }) : null]
}
const seeAll = (thing) => sheets('physical').some((g) => g.name === thing) ? button('See every column', () => go({ layer: 'physical', sheet: thing }), 'small') : null
function wordsFor(d, pick) {
  const kind = pick[0], id = pick.slice(2)
  if (kind === 'f' && d.id === 'concept') { const x = thingsOf().find((one) => one.name === id); return x ? ['Everything in here belongs to one', x.name, el('p', {}, `${x.what}.`), el('div', { class: 'acts' }, seeAll(x.name), button('Find it on the map of tables', () => go({ layer: 'logical', pick: `f:${x.name}` }), 'small')), el('h4', {}, plural(x.tables.length, 'table')), el('ul', { class: 'd-list' }, x.tables.map((one) => el('li', {}, link(one, () => go({ table: one }), { class: 'textlink code' }))))] : null }
  if (kind === 'f') { const f = d.frames.find((x) => x.id === id), inside = d.nodes.filter((n) => n.in === id); return [`${plural(inside.length, 'table')} in one group`, f.label, el('p', {}, f.what), el('div', { class: 'acts' }, seeAll(f.label)), el('h4', {}, 'Tables'), el('ul', { class: 'd-joined' }, inside.map((n) => el('li', {}, el('button', { type: 'button', class: 'rowlink', onclick: () => choose(`n:${n.id}`) }, mono(n.id)))))] }
  if (kind === 'e') {
    const e = d.edges.find((x) => x.id === id), a = titleOf(d, e.a), b = titleOf(d, e.b); if (!e) return null
    const how = { writes: 'puts data in', reads: 'gives data to', sends: 'sends', hears: 'is heard by', uses: 'needs', outside: 'is called by', seen: 'can become', against: 'can become', allowed: 'may become', starts: 'starts as', given: 'is put there by a test, not by the code, as', then: 'comes before' }[e.how], w = { one: 'exactly one', maybe: 'none or one', many: 'any number of' }
    const text = e.ends ? `${e.sentence ? `${e.sentence}. ` : ''}${e.ends[0] === 'many' ? `Any number of ${a} with any number of ${b}.` : `Each ${b} has ${w[e.ends[0]]} ${a}. Each ${a} has ${e.trunk ? 'rows in several tables of this group' : `${w[e.ends[1]]} ${b}`}.`}` : e.all ? null : e.says ? `${a} ${e.says} ${b}.` : how ? `${a} ${how} ${b}.` : `${a} uses ${b} in ${plural(e.n, 'place')}.${e.back ? ` ${b} uses it back in ${plural(e.back, 'place')}.` : ''}`
    return ['Link', `${a === '(new)' ? 'New' : a} to ${b}`, text ? el('p', {}, text) : null, e.all ? el('ul', { class: 'd-joined is-plain' }, e.all.map(([x, says, y, h]) => el('li', {}, el('b', {}, x), ` ${says} `, el('b', {}, y), el('small', {}, ` ${h}`)))) : e.how && e.says ? el('p', { class: 'dim' }, `How: ${e.how}`) : null, e.how === 'against' ? el('p', { class: 'd-warn' }, `${d.book.name} in ${base(d.book.file)} says this move is not allowed, but ${d.book.used.length ? 'it happened' : 'nothing in the code asks it'}.`) : null, e.how === 'by name' ? el('p', { class: 'dim' }, 'Matched by the column\'s name. The database does not enforce it.') : e.how === 'joined' ? el('p', { class: 'dim' }, 'The code joins these two. The database does not enforce it.') : null, e.keys ? [el('h4', {}, plural(e.keys.length, 'key')), el('ul', { class: 'd-list' }, e.keys.slice(0, 12).map((k) => el('li', {}, mono(k))))] : null, e.how === 'by name' ? null : proofLines(e.proof ?? [])]
  }
  const n = d.nodes.find((x) => x.id === id); if (!n) return null; const joined = d.id === 'hood' ? null : joinsOf(d, id), what = { person: n.agent ? 'An AI agent that uses it' : 'A person who uses it', system: n.local ? 'Another program on this machine' : 'A service elsewhere', store: n.theirs ? 'A file that belongs to another program' : 'Where it keeps data', piece: { app: 'A screen', service: 'A service', command: 'A command', plugin: 'A plugin', worker: 'Works in the background' }[n.sort] ?? 'A running piece', project: 'The project', part: 'A part of the code', thing: 'A thing it keeps track of', data: 'A thing it keeps track of', table: 'A table', state: 'A state', event: 'An event', trigger: 'What starts it', job: 'A job', gate: 'The gate', lib: 'A library' }[n.kind]
  if (n.kind === 'project') return [what, n.name, el('p', {}, P().story), el('div', { class: 'acts' }, button('See what it runs as', () => go({ layer: 'blocks' }), 'small')), joined]
  if (n.kind === 'part') return [what, nameOf(n.name), el('p', {}, whatOf(n.name)), el('p', { class: 'dim' }, `${plural(filesOf(n.name).length, 'file')}, ${num(linesOf(n.name))} lines. ${touchedWhen(n.name)}`), el('div', { class: 'acts' }, button('Open this part', () => go({ part: n.name }), 'small primary')), joined]
  if (n.kind === 'thing' || n.kind === 'data') { const t = thingsOf().find((x) => x.name === n.name); return [what, n.name, el('p', {}, t.what), el('div', { class: 'acts' }, seeAll(n.name), button('Find it on the map of tables', () => go({ layer: 'logical', pick: `f:${n.name}` }), 'small')), el('h4', {}, plural(t.tables.length, 'table')), el('ul', { class: 'd-list' }, t.tables.map((x) => el('li', {}, link(x, () => go({ table: x }), { class: 'textlink code' })))), n.kind === 'data' ? joined : null] }
  if (n.kind === 'table') { const t = T().tables.find((x) => x.name === n.id), thing = thingOf(n.id); return [`${what} of ${thing?.name ?? 'the project'}`, n.name, el('p', { class: 'dim' }, `${plural(t.columns.length, 'column')}. ${t.writes.length ? `Written by ${t.writes.map(nameOf).join(', ')}.` : n.idle ? 'No code was found that writes to it, and no test did. It may be left over from an older version.' : ''}`), el('div', { class: 'acts' }, button('Open this table', () => go({ table: n.id }), 'small primary'), d.id === 'logical' ? seeAll(thing?.name) : null), joined] }
  if (n.kind === 'state') return [what, cap(n.name), n.end ? el('p', {}, 'No test moves it on from here.') : null, joined]
  if (n.kind === 'event') return [what, n.name, n.carries.length ? el('p', {}, 'Carries ', n.carries.map((c, i) => [i ? ', ' : '', mono(c)]), '.') : el('p', {}, 'Carries nothing beyond who sent it and when.'), n.quiet ? el('p', { class: 'd-warn' }, 'The code can send it, but nothing in the code listens for it.') : null, proofLines(d.edges.filter((e) => e.b === id).flatMap((e) => e.proof)), null]
  if (n.kind === 'job') return [what, n.name, n.tech ? el('p', {}, n.tech) : null, el('h4', {}, plural(n.steps.length, 'step')), el('ol', { class: 'd-numbered' }, n.steps.map((s) => el('li', {}, s))), joined]
  if (n.kind === 'lib') return [what, n.name, el('p', {}, `Asked for: ${n.tech}. Declared in ${n.file}.`), joined]
  return [what, n.title ?? n.name, n.what ? el('p', {}, n.what.replace(/([^.])$/, '$1.')) : null, n.tech ? el('p', { class: 'dim' }, n.tech) : null, n.parts?.length ? [el('h4', {}, 'Code that lives in it'), el('div', { class: 'chips' }, n.parts.map(partChip))] : null, joined, proofLines(n.proof ?? [])]
}
function tell() {
  const box = $('about'); if (!box) return
  const wasOpen = box.hasChildNodes()
  fillDetail(box)
  // A fixed sheet can open, grow or close without resizing the canvas.
  if (state.zoom === 'whole' && (wasOpen || box.hasChildNodes()) && isDetailSheet(box)) fitWhole()
}
function fillDetail(box) {
  const words = state.pick && shown ? wordsFor(shown, state.pick) : null
  box.replaceChildren()
  if (!words) { $('wrap').style.minHeight = ''; return }
  const [kind, title, ...rest] = words, n = shown.nodes.find((x) => x.id === state.pick.slice(2)), e = shown.edges.find((x) => x.id === state.pick.slice(2)), f = shown.frames.find((x) => x.id === state.pick.slice(2)), middle = n ? n.x + n.w / 2 : f ? f.x + f.w / 2 : e ? e.pts[Math.floor(e.pts.length / 2)][0] : 0
  box.classList.toggle('left', middle > shown.w * .56); box.append(el('div', { class: 'd-told' }, el('header', {}, el('p', {}, kind), el('button', { type: 'button', class: 'd-shut', 'aria-label': 'Close', onclick: () => choose(null) }, icon('x'))), el('h3', { class: n?.kind === 'table' || n?.kind === 'event' ? 'code' : '' }, title), ...rest.flat(4).filter(Boolean)))
  $('wrap').style.minHeight = innerWidth > 860 ? `${box.firstChild.offsetHeight + 16}px` : ''
}

// ---------- the drawings that need more than a canvas
const chooser = (label, list, now, act) => el('div', { class: 'd-chooser', role: 'group', 'aria-label': label }, list.map(([id, name, note]) => el('button', { type: 'button', 'aria-pressed': String(id === now), onclick: () => { if (id !== now) act(id) } }, name, note ? el('small', {}, note) : null)))
function logicalView() {
  const d = drawing('logical'), some = (test) => d.nodes.some(test), input = el('input', { type: 'search', id: 'find', placeholder: 'Find a table', 'aria-label': 'Find a table', value: state.find, oninput: (event) => { amend({ find: event.target.value }); seek() } }), trunk = d.edges.some((e) => e.trunk), on = state.shown.includes('trunk')
  const flip = trunk ? el('button', { type: 'button', class: 'dockyard-button', 'aria-pressed': String(on), onclick: () => { amend({ shown: on ? state.shown.filter((x) => x !== 'trunk') : [...state.shown, 'trunk'] }); redraw() } }, on ? 'Hide project lines' : 'Show project lines') : null
  const out = canvas(d, { legend: ['pk', 'fk', ...(d.edges.length ? ['one', 'maybe', 'many'] : []), ...(d.edges.some((e) => e.how !== 'declared') ? ['guess'] : []), 'main', ...(some((n) => n.tag === 'declared') ? ['tag'] : []), ...(some((n) => n.tag === 'loose') ? ['tagloose'] : []), ...(some((n) => n.idle) ? ['idle'] : []), ...(on ? ['trunk'] : [])], more: [...(some((n) => n.keys.some(([how]) => how === 'loose')) ? ['loose'] : []), ...(some((n) => n.keys.some(([how]) => how === 'self')) ? ['self'] : []), ...(d.hubs.length ? ['hub'] : [])], tools: [input, flip].filter(Boolean),
    note: () => { const hub = d.hubs[0]; return hub ? `${d.owned} tables have a declared key to ${hub}, so they carry a tag instead of ${d.owned} long lines. ${d.unowned ? `${d.unowned} more hold the project's id with no key declared, so the database does not check it.` : ''}` : '' }, source: 'Rebuilt by replaying the project\'s own database scripts into an empty database.' })
  if (trunk && !on) out[out.findIndex((x) => x?.id === 'wrap')].querySelector('.d-world').classList.add('no-trunk'); return out
}
function seek() { const word = state.find.trim().toLowerCase(), hits = word ? shown.nodes.filter((n) => n.id.toLowerCase().includes(word)) : []; $('world').classList.toggle('sought', Boolean(word)); for (const n of $('world').querySelectorAll('.d-node')) n.classList.toggle('hit', hits.some((h) => h.id === n.dataset.n)) }
function physicalView() {
  const all = sheets('physical'), d = sheetNow('physical'), hub = d.hub ?? []
  return [chooser('Groups of tables', all.map((g) => [g.name, g.name, String(thingsOf().find((x) => x.name === g.name).tables.length)]), d.name, (name) => go({ layer: 'physical', sheet: name })), ...canvas(d, { legend: ['pk', 'fk', ...(d.nodes.some((n) => n.cols.some((c) => c.loose)) ? ['loose'] : []), ...(d.edges.length ? ['one', 'maybe', 'many'] : []), ...(d.edges.some((e) => e.how !== 'declared') ? ['guess'] : [])], note: () => `${d.what}.${hub.length ? ` Several of these tables also have a key to ${hub.join(' and ')}, which is not drawn.` : ''}`, source: 'Tables with a dashed edge belong to another group.' })]
}
function statesView() {
  const all = sheets('states'), d = sheetNow('states'), against = d.edges.filter((e) => e.how === 'against')
  return [chooser('Life cycles', all.map((g) => [g.id.slice(7), g.name]), d.id.slice(7), (id) => go({ layer: 'states', sheet: id })), ...canvas(d, { legend: ['start', 'seen', ...(d.edges.some((e) => e.how === 'given') ? ['given'] : []), ...(against.length ? ['against'] : []), ...(d.edges.some((e) => e.how === 'allowed') ? ['allowed'] : []), ...(d.nodes.some((n) => n.end) ? ['final'] : [])] }), against.length ? el('div', { class: 'worth' }, el('h3', {}, 'Worth a look'), el('p', {}, `${plural(against.length, 'move')} happened that the written rules forbid: ${against.map((e) => `${titleOf(d, e.a)} to ${titleOf(d, e.b)}`).join(', ')}. The rules are in `, at(d.book.file, d.book.line), d.book.used.length ? '.' : ', and nothing in the code asks them.')) : null,
    source('From ', mono(`${d.table}.${d.column}`), `, the values its own declaration allows and the moves the code makes between them.`)]
}
function crudView() {
  const { groups, things } = D().api, open = state.shown.includes('api'), list = open ? groups : groups.slice(0, 18), rest = groups.slice(list.length), letters = { C: 'creates', R: 'reads', U: 'updates', D: 'deletes' }
  return [el('div', { class: 'd-crud', style: `--n:${things.length}` }, el('span', { class: 'd-corner' }, 'Calls'), things.map((t) => el('span', { class: 'd-top' }, el('button', { type: 'button', onclick: () => go({ layer: 'logical', pick: `f:${t}` }) }, t))),
      list.map((g) => [el('button', { type: 'button', class: 'd-who', onclick: () => go({ layer: 'calls', find: `/${g.name}` }) }, el('b', {}, g.name), el('small', {}, plural(g.n, 'call'))), things.map((t) => { const has = g.data[t] ?? ''; return el('span', { class: `d-cell${/[CUD]/.test(has) ? ' is-changes' : has ? ' is-looks' : ''}`, title: has ? `${g.name} ${[...has].map((x) => letters[x]).join(', ')} ${t}` : null }, has) })])),
    rest.length ? link(`Show ${rest.length} smaller groups`, () => reveal('api')) : null, el('ul', { class: 'd-legend' }, el('li', {}, el('span', { class: 'd-cell is-changes d-chip' }, 'CU'), 'changes the data'), el('li', {}, el('span', { class: 'd-cell is-looks d-chip' }, 'R'), 'only reads it')), source(`${num(D().api.seen)} of ${num(sum(groups, (g) => g.n))} routes reach a table in their handler or a function it calls. An empty square means this route's code names no table directly.`)]
}

// ---------- the first page: of every drawing one small piece, whole and readable
const LETTER = { tn: 8.4, ts: 7.2, tf: 8.8 }, SAID = { sends: 'sends', hears: 'is heard by', writes: 'puts data in', reads: 'is read by', outside: 'talks with', starts: 'starts as', seen: 'can become', allowed: 'may become' }
let shownFor = null
const zoneOfNode = (n, d = shownFor) => n.zone ?? d?.frames?.find((f) => f.id === n.in)?.zone ?? 0
// A text that does not fit loses its tail at a natural break, or is left out: no word is ever cut in half.
const clause = (text, px) => { const all = String(text ?? ''), room = Math.floor(px / LETTER.ts); if (all.length <= room) return all; const part = all.split(/, | and | with | that | for | from /)[0]; return part.length > 5 && part.length <= room ? part : '' }
// A name too long for one line of a card is broken at the space nearest its middle.
const halves = (name, px, per = LETTER.ts) => { const all = String(name); if (all.length * per <= px || !all.includes(' ')) return [all]; const cuts = [...all].flatMap((c, i) => c === ' ' ? [i] : []), at = cuts.sort((a, b) => Math.abs(a - all.length / 2) - Math.abs(b - all.length / 2))[0]; return [all.slice(0, at), all.slice(at + 1)] }
function pen() {
  const out = svg('svg', { viewBox: '0 0 300 196', preserveAspectRatio: 'xMidYMid meet', 'aria-hidden': 'true' })
  const text = (x, y, said, cls, px, more = {}) => { const node = svg('text', { x, y, class: cls, ...more }); node.textContent = cut(String(said), Math.max(2, Math.floor(px / LETTER[cls.slice(0, 2)]))); out.append(node) }
  const box = (x, y, w, h, n, name, small) => {
    const css = `nb k-${n.kind}${n.local ? ' is-local' : ''}`, zone = zoneOfNode(n), pic = n.kind === 'state' || w < 150 ? null : iconFor(n)
    if (n.kind === 'store' || n.kind === 'data') out.append(svg('path', { d: `M${x},${y + 7} V${y + h - 7} A${w / 2},7 0 0,0 ${x + w},${y + h - 7} V${y + 7}`, class: css, 'data-z': zone }), svg('ellipse', { cx: x + w / 2, cy: y + 7, rx: w / 2, ry: 7, class: css, 'data-z': zone }))
    else out.append(svg('rect', { x, y, width: w, height: h, rx: n.kind === 'state' ? h / 2 : n.kind === 'person' ? 17 : n.kind === 'table' || n.kind === 'system' ? 5 : 10, class: css, 'data-z': zone }))
    if (pic) { const i = icon(pic); for (const [k, v] of Object.entries({ x: x + 11, y: y + h / 2 - 8 + (n.kind === 'store' || n.kind === 'data' ? 4 : 0), width: 16, height: 16 })) i.setAttribute(k, v); out.append(i) }
    const left = pic ? x + 36 : x + 12, room = x + w - 8 - left, mid = y + h / 2 + (n.kind === 'store' || n.kind === 'data' ? 4 : 0), under = small && !(h < 50 && (n.kind === 'store' || n.kind === 'data')) ? clause(small, room) : ''
    if (pic || under) { text(left, under ? mid - 3 : mid + 5, name, 'tn', room); if (under) text(left, mid + 14, under, 'ts', room) } else text(x + w / 2, mid + 5, name, 'tn', w - 12, { 'text-anchor': 'middle' })
  }
  const line = (pts, given = {}, zone = 0) => { const e = { ...given, both: given.how === 'outside' }; for (const [d, cls] of [[`M${pts.map((p) => p.join(',')).join(' L')}`, 'ln'], ...tipsOf({ ...e, curve: false, pts }).filter(Boolean).map((d) => [d, 'ln'])]) out.append(svg('path', { d, class: cls, 'data-z': zone })) }
  return { out, text, box, line }
}
const smallOf = (n) => n.kind === 'table' ? (n.keys ?? n.cols?.filter((c) => c.key || c.to.length).map((c) => ['', c.name]) ?? []).map(([, c]) => c).slice(0, 2).join(', ') : n.kind === 'thing' ? n.what : n.kind === 'data' ? plural(n.tables.length, 'table') : n.kind === 'part' && !n.plain ? plural(filesOf(n.name).length, 'file') : n.kind === 'event' ? n.carries?.length ? `carries ${n.carries.slice(0, 2).join(', ')}` : '' : n.kind === 'job' ? plural(n.steps.length, 'step') : n.tech || n.what
const sayOf = (e) => e.words ? e.words[0] : SAID[e.how] ?? (e.says ? e.says : e.label?.lines && !/^\d/.test(e.label.lines[0]) ? e.label.lines.join(' ') : e.keys?.length ? e.keys[0].split(' → ')[0].split('.')[1] : e.n ? plural(e.n, 'import line') : '')
// Three linked boxes, one under the other. Only two where the ends of a line carry marks, so there is room to see them.
function chainCard(d) {
  shownFor = d; const p = pen(), node = new Map(d.nodes.map((n) => [n.id, n])), name = (id) => titleOf(d, id), marked = d.edges.some((e) => e.ends), fits = (id) => name(id).length * LETTER.tn <= 222, ok = (e) => !e.trunk && !e.soft && node.has(e.a) && node.has(e.b) && e.a !== e.b && node.get(e.a).kind !== 'start', real = d.edges.filter((e) => ok(e) && fits(e.a) && fits(e.b)), deg = new Map(); for (const e of real) for (const x of [e.a, e.b]) deg.set(x, (deg.get(x) ?? 0) + 1)
  const worth = (e) => (sayOf(e) ? sayOf(e).length <= 19 ? 4 : -12 : 0) + (e.how === 'declared' || e.how === 'seen' ? 1.5 : 0) + Math.log2(1 + (e.n ?? 0)) * .3, of = (ids) => new Set(ids.map((x) => node.get(x).kind)).size * 1.5 + ids.reduce((n, x) => n + deg.get(x) * .15 + (node.get(x).main ? 2 : 0) + (clause(smallOf(node.get(x)), 222) ? .8 : 0), 0); let best = null
  for (const e of real) { const v = worth(e) + of([e.a, e.b]) - (marked ? 0 : 5); if (!best || v > best.v) best = { v, steps: [e] }; if (!marked) for (const f of real) if (f !== e && f.a === e.b && f.b !== e.a) { const w = worth(e) + worth(f) + of([e.a, e.b, f.b]); if (w > best.v) best = { v: w, steps: [e, f] } } }
  if (!best) { d.nodes.slice(0, 3).forEach((n, i, all) => p.box(15, 98 - all.length * 32 + i * 64 + 8, 270, 48, n, name(n.id), smallOf(n))); return p.out }
  const list = [best.steps[0].a, ...best.steps.map((e) => e.b)], three = list.length === 3, h = three ? 44 : 54, step = three ? 76 : 134, top = three ? 0 : 4; list.forEach((id, i) => p.box(15, top + i * step, 270, h, node.get(id), name(id), node.get(id).kind === 'state' ? '' : smallOf(node.get(id))))
  best.steps.forEach((e, i) => { const y = top + i * step + h, end = top + (i + 1) * step; p.line([[150, y], [150, end]], e, node.get(e.a).kind === 'table' ? zoneOfNode(node.get(e.a)) : e.curve ? zoneOfEdge(d, e) : 0); p.text(160, (y + end) / 2 + 4, sayOf(e), 'ts', 140) }); return p.out
}
// One part, and two libraries it leans on.
function fanCard(d) {
  shownFor = d; const p = pen(), node = new Map(d.nodes.map((n) => [n.id, n])), size = (id) => titleOf(d, id).length * LETTER.tn, of = (id) => d.edges.filter((e) => e.a === id && size(e.b) <= 118), from = [...new Set(d.edges.map((e) => e.a))].filter((id) => size(id) <= 222).sort((a, b) => of(b).length - of(a).length)[0], list = of(from).slice(0, 2)
  p.box(15, 2, 270, 54, node.get(from), titleOf(d, from), smallOf(node.get(from))); list.forEach((e, i) => { const x = list.length === 1 ? 150 : 80 + i * 140; p.line([[150, 56], [150, 92], [x, 92], [x, 128]], e); p.box(x - 66, 128, 132, 56, { ...node.get(e.b), tech: '' }, titleOf(d, e.b), node.get(e.b).tech) }); p.text(158, 80, 'needs', 'ts', 60); return p.out
}
function sheetCard(d) {
  shownFor = d; const p = pen(), t = [...d.nodes].filter((n) => !n.far).sort((a, b) => (a.name.length > 29) - (b.name.length > 29) || Math.abs(a.cols.length - 7) - Math.abs(b.cols.length - 7) || b.cols.filter((c) => c.to.length).length - a.cols.filter((c) => c.to.length).length)[0], rows = t.cols.slice(0, 7), h = 32 + rows.length * 21 + 6, y = Math.max(3, (196 - h) / 2)
  p.out.append(svg('rect', { x: 15, y, width: 270, height: h, rx: 7, class: 'nb k-table', 'data-z': t.zone }), svg('rect', { x: 15, y, width: 270, height: 29, rx: 7, class: 'nb k-table is-main', 'data-z': t.zone })); p.text(26, y + 20, t.name, 'tn', 252)
  rows.forEach((c, i) => { const at = y + 48 + i * 21; if (c.key || c.to.length) p.out.append(svg('path', { d: c.key ? `M31,${at - 9} l5,5 -5,5 -5,-5 z` : `M27,${at - 9} l8,5 -8,5 z`, class: 'mk', 'data-z': t.zone })); p.text(43, at, c.name, c.key ? 'ts tb7' : 'ts', 158); p.text(274, at, c.type, 'ts', 72, { 'text-anchor': 'end' }) }); return p.out
}
function placeCard(d) {
  shownFor = d; const p = pen(), up = (id) => { const f = d.frames.find((x) => x.id === id); return f ? [f.id, ...up(f.in)] : [] }, node = new Map(d.nodes.map((n) => [n.id, n])), outer = (n) => up(n.in).at(-1), both = d.edges.filter((e) => node.get(e.a).in && node.get(e.b).in && outer(node.get(e.a)) === outer(node.get(e.b)) && [e.a, e.b].every((id) => node.get(id).name.length * LETTER.tn <= 206)), pair = both.find((e) => node.get(e.a).in !== node.get(e.b).in && node.get(e.a).kind === 'piece' && node.get(e.b).kind === 'piece') ?? both.find((e) => node.get(e.a).in !== node.get(e.b).in) ?? both[0], some = pair ? [node.get(pair.a), node.get(pair.b)] : d.nodes.filter((n) => n.in).slice(0, 2), frame = d.frames.find((f) => f.id === outer(some[0]))
  p.out.append(svg('rect', { x: 3, y: 3, width: 294, height: 190, rx: 6, class: 'fr f-place' })); p.text(13, 21, frame.label, 'tf', 270); const end = []
  some.forEach((n, i) => { const inner = d.frames.find((f) => f.id === n.in), y = i ? 124 : 30; if (inner && inner !== frame) { p.out.append(svg('rect', { x: 13, y, width: 274, height: 62, rx: 5, class: 'fr f-place' })); p.text(22, y + 15, inner.label, 'ts', 250); p.box(21, y + 21, 258, 34, n, n.name); end.push(i ? y + 21 : y + 55) } else { p.box(21, y + 9, 258, 44, n, n.name, n.tech); end.push(i ? y + 9 : y + 53) } })
  if (pair) { p.line([[250, end[0]], [250, end[1]]], pair); p.text(238, (end[0] + end[1]) / 2 + 4, pair.how, 'ts', 210, { 'text-anchor': 'end' }) } return p.out
}
function gridCard(rows, cols, label, head, cell, left) {
  const p = pen(), w = (298 - left) / cols.length, heads = cols.map((c, k) => halves(head(c, k), w - 3)), top = heads.some((x) => x.length > 1) ? 34 : 22, h = Math.min(34, (194 - top) / rows.length); heads.forEach((x, k) => x.forEach((t, i) => p.text(left + k * w + w / 2, top - 8 - (x.length - 1 - i) * 13, t, 'ts tb7', w + 6, { 'text-anchor': 'middle' })))
  rows.forEach((r, i) => { p.text(2, top + i * h + h / 2 + 4, label(r, i), 'ts tb7', left - 6); cols.forEach((c, k) => { const [said, cls, v] = cell(r, c); p.out.append(svg('rect', { x: left + k * w + 2, y: top + 2 + i * h, width: w - 4, height: h - 4, rx: 5, class: cls, style: `--v:${v}` })); if (said) p.text(left + k * w + w / 2, top + i * h + h / 2 + 5, said, 'tn', w, { 'text-anchor': 'middle' }) }) }); return p.out
}
// Rows and columns carry the same numbers, so a cell can be read without room for five headings.
function matrixCard() {
  const names = mapOrder().filter((n) => nameOf(n).length <= 17), all = names.length >= 5 ? names : mapOrder(), n2 = (a, b) => a === b ? 0 : places(a, b).length, tie = (a, b) => (n2(a, b) > 0) + (n2(b, a) > 0) + (n2(a, b) + n2(b, a)) / 400, pairs = all.flatMap((a) => all.map((b) => [a, b])).sort((p, q) => tie(...q) - tie(...p)), top = [...pairs[0]]
  while (top.length < Math.min(5, all.length)) top.push(all.filter((x) => !top.includes(x)).sort((x, y) => sum(top, (t) => tie(t, y)) - sum(top, (t) => tie(t, x)))[0])
  const max = Math.max(1, ...top.flatMap((a) => top.map((b) => n2(a, b)))), out = gridCard(top, top, (n, i) => `${i + 1} ${nameOf(n)}`, (n, i) => i + 1, (a, b) => { const n = n2(a, b); return a === b ? ['–', 'self', 0] : [n || '', 'sq', n ? (.2 + .7 * n / max).toFixed(2) : .04] }, 146)
  const note = svg('text', { x: 2, y: 14, class: 'ts' }); note.textContent = 'This part uses →'; out.append(note); return out
}
function crudCard() {
  const { groups, things } = D().api, list = groups.filter((g) => Object.keys(g.data).length && g.name.length <= 13).slice(0, 5), busy = (t) => list.filter((g) => g.data[t]).length, used = [...things].filter(busy).sort((a, b) => Math.max(...a.split(' ').map((w) => w.length > 8)) - Math.max(...b.split(' ').map((w) => w.length > 8)) || busy(b) - busy(a)).slice(0, 3)
  return gridCard(list, used, (g) => g.name, (t) => t, (g, t) => { const has = g.data[t] ?? ''; return [has, /[CUD]/.test(has) ? 'sq hot' : 'sq', /[CUD]/.test(has) ? .5 : has ? .3 : .04] }, 98)
}
// Two that take part and what passes between them, from the recorded run where they say the most to each other.
function runCard() {
  const p = pen(), said = (x) => x === 'You' ? 'You' : nameOf(x), tries = flowsOf().flatMap((f) => { const who = [...new Set(f.steps.flatMap((x) => [x.from, x.to]))]; return who.flatMap((a, i) => who.slice(i + 1).map((b) => ({ who: [a, b], steps: f.steps.filter((x) => (x.from === a && x.to === b) || (x.from === b && x.to === a)).slice(0, 4) }))) }), worth = (t) => t.steps.length * 9 + (t.who.every((w) => halves(said(w), 134).every((x) => x.length <= 18)) ? 20 : 0) + (t.steps.every((x) => x.calls[0][0].length <= 20) ? 2 : 0) + (new Set(t.steps.map((x) => x.from)).size > 1 ? 1 : 0), { who, steps } = tries.sort((a, b) => worth(b) - worth(a))[0], at = (name) => name === who[0] ? 75 : 225, end = 64 + (steps.length - 1) * 36 + 16, down = Math.max(0, (194 - end) / 2)
  who.forEach((name) => { p.out.append(svg('path', { d: `M${at(name)},${down + 34} V${down + end}`, class: 'life' })); p.box(at(name) - 74, down, 148, 36, { kind: 'part', zone: name === 'You' ? 0 : zoneOf(name) }, ''); const two = halves(said(name), 134); two.forEach((t, i) => p.text(at(name), down + (two.length > 1 ? 15 + i * 14 : 23), t, 'ts tb7', 146, { 'text-anchor': 'middle' })) })
  steps.forEach((x, i) => { const y = down + 66 + i * 36, a = at(x.from), b = at(x.to); p.line([[a, y], [b, y]]); p.text(150, y - 6, x.calls[0][0], 'ts', 152, { 'text-anchor': 'middle' }) }); return p.out
}
const tiny = (d) => d === 'grid' ? matrixCard() : d === 'crud' ? crudCard() : d === 'flow' ? runCard() : d.id === 'runs' ? placeCard(d) : d.id === 'libs' ? fanCard(d) : d.id.startsWith('physical:') ? sheetCard(d) : chainCard(d)
// ---------- R8 Project map screens: C Lens, B Layers, A Trail, Favourites ----------
const R8_COLOURS = ['#367bd5', '#118a86', '#7556ce', '#ba641d', '#b34478', '#138278', '#456dce', '#536fc2', '#168260', '#a45226', '#7654c8']
const r8Colour = (seed) => { let h = 7; for (const ch of String(seed)) h = (h * 31 + ch.charCodeAt(0)) >>> 0; return R8_COLOURS[h % R8_COLOURS.length] }
const r8Zoom = () => (typeof state.zoom === 'number' && Number.isFinite(state.zoom) ? state.zoom : 1)
const r8Style = (d) => { const z = r8Zoom(); return `width:${Math.round(z * 100)}%;max-width:${Math.round(z * Math.max(1160, d.w || 1080))}px;min-width:${Math.round(z * 760)}px;` }
const r8Icon = (name, size, colour, x = -size / 2, y = -size / 2) => {
  const node = svg('svg', { class: 'i r8-ic', x, y, width: size, height: size, viewBox: '0 0 24 24', 'aria-hidden': 'true' })
  node.style.width = `${size}px`; node.style.height = `${size}px`; node.style.stroke = colour; node.style.color = colour
  node.append(svg('use', { href: `#i-${name}` }))
  return node
}
const r8KnownIcon = (name) => ['play', 'box', 'folder', 'file-text', 'flask', 'layout-dashboard', 'app-window', 'bot', 'table', 'users', 'user', 'globe', 'database', 'monitor', 'server', 'terminal', 'plug', 'refresh-cw', 'zap', 'list-checks', 'shield-check', 'package', 'mail', 'file-code', 'file-cog', 'file-json', 'file-type', 'book-open'].includes(name) ? name : 'box'
const r8Btn = (text, onclick, cls = '') => el('button', { type: 'button', class: `r8-btn ${cls}`.trim(), onclick }, text)
const r8Tools = (legend, buttons) => el('div', { class: 'r8-tools row' }, el('small', { class: 'r8-legend' }, legend), el('span', { class: 'push' }), ...buttons)
const r8ZoomButtons = () => [r8Btn('−', () => r8SetZoom(-0.25)), el('small', { 'data-zoom': 'pct' }, `${Math.round(r8Zoom() * 100)}%`), r8Btn('+', () => r8SetZoom(0.25)), r8Btn('Whole', () => r8SetZoom(0))]
function r8SetZoom(delta) {
  const now = r8Zoom()
  state.zoom = delta === 0 ? 1 : Math.min(2.5, Math.max(0.65, now + delta))
  amend({ zoom: state.zoom, lensPan: delta ? state.lensPan : null }); redraw()
}
const r8Proof = (proof, key) => {
  const list = proof ?? []
  if (!list.length) return null
  const shown = state.shown.includes(key)
  const rows = (shown ? list : list.slice(0, 4)).map(([file, line, text]) => el('div', { class: 'r8-code' }, at(file, line), ' ', mono(cut(text, 120), 'quote')))
  return el('details', { onclick: (event) => { if (event.target.closest('summary') && list.length > 4) { event.preventDefault(); amend({ shown: shown ? state.shown.filter((x) => x !== key) : [...state.shown, key] }); redraw() } } },
    el('summary', {}, list.length === 1 ? 'View source · 1 line' : `View source · ${list.length} lines`), ...rows)
}
const r8TextFit = (node, max) => { if (String(node.textContent).length > max) { node.setAttribute('textLength', String(Math.round(max * 7.2))); node.setAttribute('lengthAdjust', 'spacingAndGlyphs') } return node }
function r8NodeIcon(n, kind) {
  if (kind === 'simple') return r8KnownIcon(n.icon || iconOf(n.name))
  if (kind === 'components') return n.role === 'hub' ? 'box' : n.tech === 'mixin' ? 'package' : n.role === 'importer' ? 'plug' : 'file-code'
  if (kind === 'layers') return r8KnownIcon(n.icon || (n.kind === 'store' ? 'database' : 'server'))
  if (kind === 'trail') { const id = String(n.job || n.tech || ''); return id === 'mode' ? 'zap' : /build|test/.test(id) ? 'package' : /publish/.test(id) ? 'list-checks' : /merge|manifest/.test(id) ? 'box' : 'list-checks' }
  return 'box'
}
function r8Curve(pts) {
  if (pts.length > 2) return `M${pts.map((p) => `${p[0]},${p[1]}`).join(' L')}`
  const [[x1, y1], [x2, y2]] = pts, mx = (x1 + x2) / 2
  return `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`
}
function r8Marker(defs, id) {
  const marker = svg('marker', { id, viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: 'auto-start-reverse' })
  marker.append(svg('path', { d: 'M0 0L10 5 0 10Z', fill: '#758298' }))
  defs.append(marker)
}
// The C Lens: a circle and a pill for each part or component, with the selected node and its neighbours lit.
// A lens is one neighbourhood, not the entire dependency graph.
function simpleLayout(d, selected, focus, extra) {
  const links = new Map()
  for (const edge of d.edges) {
    if (edge.a !== selected && edge.b !== selected) continue
    const other = edge.a === selected ? edge.b : edge.a
    if (!links.has(other)) links.set(other, [])
    links.get(other).push(edge)
  }
  const hub = d.nodes.find(n => n.id === selected)
  const peers = d.nodes.filter(n => n !== hub && (extra || !(n.hidden || n.optional)) &&
    (!focus || links.has(n.id) || (extra && n.optional) || !links.size))
  const rows = Math.ceil(peers.length / 2), h = Math.max(380, rows * 126 + 24), w = 864
  const place = (n, x, y) => ({ ...n, title: nameOf(n.name), x, y, w: 0, h: 0, optional: false, hidden: false })
  const nodes = [place(hub, w / 2, h / 2)], edges = []
  peers.forEach((n, i) => {
    const side = i % 2 ? 1 : -1, count = side < 0 ? rows : peers.length - rows
    const rank = Math.floor(i / 2) - (count - 1) / 2
    const x = w / 2 + side * 308, y = h / 2 + rank * 126
    nodes.push(place(n, x, y))
    const pair = links.get(n.id)
    if (!pair) return
    const pts = [[w / 2 + side * 90, h / 2 + 26 + rank * 10], [x - side * 90, y + 26]]
    if (pair[0].b === selected) pts.reverse()
    edges.push({ ...pair[0], pts, mutual: pair.some(e => e.a !== pair[0].a), says: '' })
  })
  return { nodes, edges, w, h }
}
function lensCamera(out, w, h) {
  const z = r8Zoom(), width = w / z, height = h / z
  out.setAttribute('preserveAspectRatio', 'xMidYMid meet')
  let [x, y] = state.lensPan || [0, 0], drag
  const clamp = (v, size, span) => Math.sign(v) * Math.min(Math.abs(v), size / 2 + span * .2)
  function move(dx, dy) {
    x = clamp(x + dx, w, width); y = clamp(y + dy, h, height)
    out.setAttribute('viewBox', `${(w-width)/2+x} ${(h-height)/2+y} ${width} ${height}`)
  }
  move(0, 0)
  const save = () => amend({ lensPan: [x, y] })
  out.style.cssText = `width:100%;min-width:0;max-width:1100px;height:clamp(320px,52vh,650px);touch-action:none;cursor:grab;user-select:none`
  out.setAttribute('tabindex', '0')
  out.addEventListener('pointerdown', e => {
    if (!e.isPrimary || e.button !== 0 || e.target.closest('.lens-node')) return
    e.preventDefault(); out.focus({ preventScroll: true }); out.setPointerCapture(e.pointerId)
    drag = e; out.style.cursor = 'grabbing'
  })
  out.addEventListener('pointermove', e => {
    if (drag?.pointerId !== e.pointerId) return
    const scale = out.getScreenCTM().a
    move((drag.clientX - e.clientX) / scale, (drag.clientY - e.clientY) / scale); drag = e
  })
  out.addEventListener('lostpointercapture', e => {
    if (drag?.pointerId !== e.pointerId) return
    drag = null; out.style.cursor = 'grab'; save()
  })
  out.addEventListener('keydown', e => {
    const delta = { ArrowLeft: [-1,0], ArrowRight: [1,0], ArrowUp: [0,-1], ArrowDown: [0,1] }[e.key]
    if (!delta) return
    e.preventDefault(); e.stopPropagation()
    const step = 44 / out.getScreenCTM().a
    move(delta[0]*step, delta[1]*step); save()
  })
}
function lensSvg(d, { selected, focus, showOptional, kind }) {
  if (kind === 'simple') d = simpleLayout(d, selected, focus, showOptional)
  const visible = d.nodes.filter((n) => !(n.hidden && !showOptional) && !(n.optional && !showOptional))
  const vis = new Set(visible.map((n) => n.id))
  const height = showOptional && d.h ? d.h : (d.h_main || d.h || 480)
  const out = svg('svg', { class: 'r8-svg r8-lens', viewBox: `0 0 ${d.w || 1080} ${height}`, 'aria-label': kind === 'simple' ? 'Simple diagram' : 'Components diagram' })
  out.setAttribute('style', r8Style(d))
  const defs = svg('defs', {}); r8Marker(defs, `r8-arr-${kind === 'simple' ? 's' : 'c'}`); out.append(defs)
  if (kind === 'simple') lensCamera(out, d.w, height)
  for (const f of d.frames ?? []) {
    out.append(svg('rect', { x: f.x, y: f.y, width: f.w, height: f.h, rx: 23, fill: 'var(--dy-accent-soft)', 'fill-opacity': '.25', stroke: '#758298', 'stroke-dasharray': '5 5' }))
    const label = svg('text', { x: f.x + 15, y: f.y + 20, class: 'note' }); label.textContent = String(f.label || '').toUpperCase(); out.append(label)
  }
  const neighbours = new Set()
  for (const e of d.edges) if (e.a === selected || e.b === selected) { neighbours.add(e.a); neighbours.add(e.b) }
  for (const e of d.edges) {
    if (!vis.has(e.a) || !vis.has(e.b) || !e.pts) continue
    const lit = e.a === selected || e.b === selected
    const path = svg('path', { d: r8Curve(e.pts), class: `r8-road${lit ? ' lit' : ''}`, 'marker-end': `url(#r8-arr-${kind === 'simple' ? 's' : 'c'})`, opacity: String(focus && selected && !lit ? .15 : 1), 'data-e': e.id })
    if (kind === 'simple' && e.mutual) path.setAttribute('marker-start', 'url(#r8-arr-s)')
    out.append(path)
    if (e.says) {
      const mid = e.pts.length > 2 ? e.pts[1] : [(e.pts[0][0] + e.pts[1][0]) / 2, (e.pts[0][1] + e.pts[1][1]) / 2]
      const text = svg('text', { x: mid[0], y: mid[1] - 8, 'text-anchor': 'middle', class: 'note r8-edge-label' }); text.textContent = e.says; out.append(text)
    }
  }
  for (const n of visible) {
    const cx = n.x + n.w / 2, cy = n.y + n.h / 2, colour = r8Colour(n.name)
    const near = n.id === selected || neighbours.has(n.id)
    const op = focus && selected && !near ? .28 : 1
    const group = svg('g', { class: `r8-node lens-node${n.id === selected ? ' chosen' : ''}`, transform: `translate(${Math.round(cx)} ${Math.round(cy)})`, opacity: String(op), 'data-node': n.id, 'aria-label': n.title || n.name, role: 'button', tabindex: '0' })
    if (kind === 'simple' && n.kind === 'part') group.setAttribute('data-part', n.name)
    group.append(svg('circle', { cx: 0, cy: -10, r: 46, fill: 'var(--dy-surface)', stroke: colour, 'stroke-width': 2.5, class: 'face' }))
    group.append(svg('circle', { cx: 0, cy: -10, r: 39, fill: colour, opacity: '.13' }))
    const art = svg('g', { class: 'art' })
    const ic = r8Icon(r8NodeIcon(n, kind === 'simple' ? 'simple' : 'components'), 42, colour, -21, -31)
    ic.setAttribute('y', '-31')
    art.append(ic); group.append(art)
    group.append(svg('rect', { x: -84, y: 8, width: 168, height: 36, rx: 18, fill: 'var(--dy-surface)', stroke: n.id === selected ? 'var(--dy-accent-text)' : 'var(--dy-border)', 'stroke-width': n.id === selected ? 3 : 1.5, class: 'face' }))
    const title = svg('text', { x: 0, y: 32, 'text-anchor': 'middle', style: `font-size:${String(n.title || n.name).length > 20 ? 12 : 15}px` }); title.textContent = n.title || n.name; r8TextFit(title, 20); group.append(title)
    const pickNode = () => { if (kind === 'simple') { if (state.part === n.name) go({ tech: false, zoom: state.zoom, focus: state.focus, extra: state.extra }); else pick(n.name) } else selectComponent(n.id) }
    group.addEventListener('click', (event) => { event.stopPropagation(); pickNode() })
    group.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); pickNode() } })
    out.append(group)
  }
  return out
}
function lensMini(d) {
  try {
    const p = pen(), by = new Map((d.nodes || []).filter((n) => !n.hidden).map((n) => [n.id, n]))
    const hub = by.get(d.hub) || by.get('part:' + d.centre) || [...by.values()][0]
    if (!hub) return p.out
    const links = (d.edges || []).filter((e) => (e.a === hub.id || e.b === hub.id) && by.has(e.a) && by.has(e.b)).slice(0, 2)
    p.box(15, 6, 270, 54, hub, hub.title || hub.name, hub.tech || '')
    const others = links.map((e) => by.get(e.a === hub.id ? e.b : e.a))
    others.forEach((other, i) => {
      const x = others.length === 1 ? 150 : 82 + i * 136, edge = links[i]
      p.line([[150, 60], [150, 90], [x, 90], [x, 112]], edge)
      p.box(x - 64, 112, 128, 64, other, other.title || other.name, other.tech || '')
    })
    return p.out
  } catch { return null }
}
function layersMini(d) {
  try {
    const p = pen(), list = (d.nodes || []).filter((n) => !n.hidden).slice(0, 3)
    list.forEach((n, i) => { const x = list.length === 1 ? 150 : 56 + i * 94; p.box(x - 44, i === 0 ? 22 : 108, 88, 52, { ...n, kind: n.kind === 'store' ? 'store' : 'piece', sort: n.kind === 'store' ? 'store' : 'service' }, cut(n.title || n.name, 13), cut(n.tech || '', 14)) })
    if (list.length > 1) p.line([[150, 74], [150, 108]], {})
    if (list.length > 2) p.line([[150, 74], [56 + 2 * 94, 108]], {})
    return p.out
  } catch { return null }
}
function previewOf(id) {
  try {
    if (id === 'simple') return lensMini(P().lens || { nodes: [], edges: [] }) || genericPreview('box')
    if (id === 'parts') return lensMini(drawing('parts')) || genericPreview('box')
    if (id === 'runs') return layersMini(drawing('runs')) || genericPreview('database')
    const view = VIEWS[id]
    if (!view) return genericPreview('box')
    const pic = view.pic ? view.pic() : null
    if (!pic) return genericPreview('file-text')
    return tiny(pic)
  } catch { return genericPreview('box') }
}
function genericPreview(iconName) {
  const out = svg('svg', { viewBox: '0 0 300 196', preserveAspectRatio: 'xMidYMid meet', 'aria-hidden': 'true' })
  out.append(svg('rect', { x: 40, y: 46, width: 220, height: 104, rx: 14, fill: 'var(--dy-surface-strong)', stroke: 'var(--dy-border)' }))
  const wrap = svg('g', { transform: 'translate(150 98)' }); wrap.append(r8Icon(r8KnownIcon(iconName), 42, '#758298')); out.append(wrap)
  return out
}
// ---------- Favourites: the starred drawings, saved as an app preference per person and project
const pendingStars = new Map()
let favouriteVersion = 0
async function loadFavourites() {
  if (!HOST.loadFavourites) { state.favouritesReady = true; render(); return }
  const version = favouriteVersion
  state.favouritesError = null
  try {
    const list = await HOST.loadFavourites()
    // A successful save supplies a newer, complete list than an outstanding read.
    if (version === favouriteVersion) state.favourites = Array.isArray(list) ? list.filter((x) => typeof x === 'string') : []
  } catch (error) {
    if (version === favouriteVersion) state.favouritesError = error?.message || 'Favourites could not be read just now.'
  }
  state.favouritesReady = true
  render()
}
const STAR_WORDS = { simple: ['Simple', 'Project lens', 'The project at a glance: one part and its neighbours.'] }
function starMeta(id) {
  if (id === 'simple') return { group: 'Simple', title: 'Project lens', says: `${plural(P().parts.length, 'part')} · ${plural((P().lens?.edges || []).length, 'link')}` }
  if (id in VIEWS) return { group: groupOf(id)?.[0] || 'Drawing', title: VIEWS[id].name, says: VIEWS[id].title }
  return { group: 'Drawing', title: id, says: '' }
}
function paintStar(button, id, remove = false) {
  const on = state.favourites.includes(id), busy = pendingStars.has(id)
  button.disabled = busy
  button.setAttribute('aria-busy', String(busy))
  if (!remove) {
    button.classList.toggle('gold', on)
    button.setAttribute('aria-pressed', String(on))
  }
  if (busy) button.textContent = pendingStars.get(id) ? '★ Saving…' : '☆ Saving…'
  else button.textContent = remove ? '★ Remove' : on ? '★ Starred' : '☆ Add to favourites'
  return button
}
function starButton(id, remove = false) {
  const button = el('button', { type: 'button', class: remove ? 'r8-btn gold' : 'r8-btn border', onclick: () => toggleStar(id) })
  if (!remove) button.dataset.star = id
  return paintStar(button, id, remove)
}
async function toggleStar(id) {
  if (pendingStars.has(id)) return
  if (!HOST.setFavourite) { state.starError = 'Stars cannot be saved in this window right now.'; toast('Stars cannot be saved in this window right now.'); redraw(); return }
  const on = !state.favourites.includes(id), version = favouriteVersion
  pendingStars.set(id, on)
  state.starError = null
  redraw()
  try {
    const saved = await HOST.setFavourite(id, on)
    const list = Array.isArray(saved) ? saved : saved?.favourites
    if (!Array.isArray(list) || list.includes(id) !== on) throw new Error('That star could not be saved just now.')
    // Only one write per drawing can be pending. If another save already
    // showed this change, its snapshot includes ours and must not be rolled back.
    if (version === favouriteVersion || state.favourites.includes(id) !== on) {
      state.favourites = list.filter((x) => typeof x === 'string')
    }
    favouriteVersion++
    state.favouritesReady = true
    state.favouritesError = null
  } catch (error) {
    state.starError = error?.message || 'That star could not be saved just now.'
    toast('That star could not be saved just now.')
  } finally {
    pendingStars.delete(id)
    redraw()
  }
}
function openDrawing(id) {
  if (id === 'simple') go({ tech: false, zoom: state.zoom, focus: state.focus, extra: state.extra })
  else if (id in VIEWS) go({ tech: true, layer: id })
}
function galleryView() {
  if (state.favouritesError) {
    return el('div', { class: 'r8-board' }, el('div', { class: 'r8-empty' }, el('h3', {}, 'Favourites could not be read'), el('p', { class: 'r8-warn' }, state.favouritesError), r8Btn('Try again', loadFavourites, 'border')))
  }
  if (!state.favouritesReady) return el('div', { class: 'r8-board' }, el('div', { class: 'r8-empty' }, el('p', {}, 'Reading your favourites…')))
  const ids = state.favourites.slice()
  if (!ids.length) {
    return el('div', { class: 'r8-board' }, el('div', { class: 'r8-empty' }, el('h3', {}, 'Keep a drawing close'), el('p', {}, 'Open any drawing and choose ☆ Add to favourites.'), r8Btn('Browse Simple →', () => go({ tech: false, zoom: state.zoom, focus: state.focus, extra: state.extra }), 'on')))
  }
  const tiles = ids.map((id) => {
    const meta = starMeta(id), available = id === 'simple' ? Boolean(P().lens) : (id in VIEWS && Boolean(has(id)))
    return el('div', { class: `r8-tile${available ? '' : ' unavailable'}`, 'data-fav': id },
      el('button', { type: 'button', class: 'r8-tile-open', title: available ? `Open ${meta.title}` : 'Not drawn for this project', onclick: () => openDrawing(id) },
        el('span', { class: 'r8-tile-pic d-pic' }, previewOf(id)), el('small', {}, meta.group), el('strong', {}, meta.title), el('span', { class: 'r8-tile-says' }, available ? meta.says : 'Not drawn for this project: its code shows nothing to draw.')),
      el('div', { class: 'r8-acts' }, starButton(id, true)))
  })
  return el('div', { class: 'r8-board' }, (state.starError ? el('div', { class: 'r8-empty' }, el('p', { class: 'r8-warn' }, state.starError)) : null), el('div', { class: 'r8-shelf' }, ...tiles))
}
// ---------- Simple: C Lens around the project's own parts
function lensMapView() {
  const d = P().lens
  if (!d || !d.nodes || !d.nodes.length) return mapView()
  const wanted = state.walk !== null ? P().path[state.walk] : (state.part || d.centre)
  const node = d.nodes.find((n) => n.name === wanted) || d.nodes.find((n) => n.name === d.centre) || d.nodes[0]
  const selectedId = node.id
  const focus = state.focus !== false
  const showOptional = Boolean(state.extra)
  const relationships = d.edges.filter(e => !focus || e.a === selectedId || e.b === selectedId)
  const edges = relationships.length
  const legend = state.part ? `Focused on ${nameOf(node.name)} · ${plural(edges, 'link')}` : `Arrows point to the part used · Drag to move or use arrow keys`
  const tools = r8Tools(legend, [
    r8Btn(focus ? 'Show all' : 'Focus links', () => { amend({ focus: !focus }); redraw() }, focus ? 'on' : ''),
    r8Btn(state.extra ? 'Hide behind the scenes' : 'Show behind the scenes', () => { amend({ extra: !state.extra }); redraw() }, state.extra ? 'on' : ''),
    ...r8ZoomButtons(),
  ])
  const detail = el('div', { class: 'r8-detail' },
    el('div', { class: 'r8-about' },
      el('small', { class: 'r8-kind' }, `Part · ${plural(node.files ?? partOf(node.name)?.files ?? 0, 'file')}`),
      el('h3', {}, nameOf(node.name)),
      el('p', {}, node.what || whatOf(node.name) || ''),
      el('div', { class: 'r8-acts' },
        partOf(node.name) ? el('button', { type: 'button', class: 'r8-btn border', onclick: () => rename(node.name) }, 'Rename') : null,
        el('button', { type: 'button', class: 'r8-btn border', onclick: () => go({ tech: true, layer: 'parts' }) }, 'See components →'),
        el('button', { type: 'button', class: 'r8-btn on', onclick: () => { const at = Math.max(0, d.main.indexOf(node.name)); pick(d.main[(at + 1) % d.main.length]) } }, 'Next part →'))),
    el('div', {}, el('p', { class: 'r8-note' }, `${plural(node.files ?? 0, 'file')} · ${plural(d.edges.length, 'link')} between the main parts. Every line is read from the project's own files.`)))
  detail.lastElementChild.append(el('details', {}, el('summary', {}, focus ? 'Connections for this part' : 'All connections'),
    relationships.map(e => {
      const label = id => nameOf(d.nodes.find(n => n.id === id)?.name || id)
      return el('div', { class: 'r8-note' }, `${label(e.a)} uses ${label(e.b)}`, r8Proof(e.proof, e.id))
    })))
  const extra = state.extra && d.optional?.length
    ? el('div', { class: 'r8-extra' }, el('small', { class: 'r8-legend' }, 'Optional branches · behind the scenes'), el('div', { class: 'r8-chips' }, d.optional.map((name) => el('button', { type: 'button', class: 'r8-chip', onclick: () => pick(name) }, nameOf(name)))))
    : null
  return el('div', { class: 'r8-board r8-simple-board' }, tools, el('div', { class: 'r8-stage lens' }, lensSvg(d, { selected: selectedId, focus, showOptional, kind: 'simple' })), detail, extra)
}
// ---------- Components: C Lens inside the selected application/container boundary
function selectComponent(id) {
  amend({ pick: `n:${id}`, focus: state.focus }); redraw()
}
function componentsView() {
  const def = drawing('parts')
  if (!def) return el('div', { class: 'r8-board' }, el('div', { class: 'r8-empty' }, el('p', {}, 'No components were drawn for this project.')))
  if (def.how !== 'lens') return canvas(def, { legend: ['import'], source: 'Read from the import lines. The grouping into parts is chosen for you.' })
  if (!def.nodes || !def.nodes.length) return el('div', { class: 'r8-board' }, el('div', { class: 'r8-empty' }, el('p', {}, 'No components were drawn for this project.')))
  const showAll = state.focus === false
  const d = showAll && drawing('parts:all') ? drawing('parts:all') : def
  let selected = d.nodes.find((n) => n.id === (state.pick ? state.pick.slice(2) : d.hub)) || d.nodes.find((n) => n.id === d.hub) || d.nodes[0]
  const hub = d.nodes.find((n) => n.id === d.hub) || d.nodes[0]
  const importer = d.nodes.find((n) => n.role === 'importer')
  const extra = d.extra_count || d.hidden_count || 0
  const bits = [`Inside ${d.boundary || 'this boundary'}`]
  if (importer && hub) bits.push(`${importer.name} imports ${hub.name}`)
  if (hub && hub.bases_count) bits.push(`${plural(hub.bases_count, 'capability')}`)
  if (d.observed) bits.push('calls from a recorded run')
  const tools = r8Tools(bits.join(' · '), [
    r8Btn(showAll ? 'Focus links' : 'Show all', () => { amend({ focus: showAll }); redraw() }, showAll ? '' : 'on'),
    ...(extra && !showAll ? [el('small', {}, `${extra} more behind Show all`)] : []),
    ...r8ZoomButtons(),
  ])
  const visible = d.nodes
  const testPart = (P().parts || []).find((one) => String(one.name).toLowerCase() === 'tests')
    || (P().parts || []).find((one) => /^tests?(-js)?$/.test(String(one.name).toLowerCase()))
  const atIndex = Math.max(0, visible.findIndex((n) => n.id === selected.id))
  const kindWord = selected.role === 'importer' ? `Module · imports ${hub.name}` : selected.role === 'hub' ? 'Component · coordinator' : selected.tech === 'mixin' ? 'Component · mixin' : 'Component'
  const detail = el('div', { class: 'r8-detail' },
    el('div', { class: 'r8-about' },
      el('small', { class: 'r8-kind' }, kindWord),
      el('h3', {}, selected.title || selected.name),
      el('p', {}, selected.what || ''),
      selected.path ? el('p', { class: 'r8-note' }, mono(`${selected.path}:${selected.line ?? 1}`)) : null,
      r8Proof(selected.proof, `r8-proof-${selected.id}`),
      el('div', { class: 'r8-acts' },
        selected.part ? el('button', { type: 'button', class: 'r8-btn border', onclick: () => go({ part: selected.part }) }, 'Open this part') : null,
        selected.path ? el('button', { type: 'button', class: 'r8-btn border', onclick: () => openFile(selected.path, selected.line ?? null, 'code') }, 'Open file') : null,
        testPart ? el('button', { type: 'button', class: 'r8-btn border', onclick: () => go({ tech: true, layer: 'parts', part: testPart.name }) }, 'See tests →') : null,
        el('button', { type: 'button', class: 'r8-btn on', onclick: () => { const next = visible[(atIndex + 1) % visible.length]; if (next) selectComponent(next.id) } }, 'Next component →'))),
    el('div', {}, el('p', { class: 'r8-note' }, `${plural(d.nodes.length, 'component')}, ${plural(d.edges.length, 'link')}. Containment is the boundary frame; imports, includes and calls are labelled. ${d.observed ? 'Calls were observed in a recorded run.' : 'No run recorded: calls made while running are not drawn.'}`),
      d.importer_count > 1 ? el('p', { class: 'r8-note' }, `${d.importer_count} outside parts import this core; the nearest is drawn.`) : null,
      el('p', { class: 'r8-note' }, `Tests are not components. ${plural(d.nodes.length, 'component')} drawn; the boundary is ${d.boundary || 'the core'}.`)))
  return el('div', { class: 'r8-board' }, tools, el('div', { class: 'r8-stage lens' }, lensSvg(d, { selected: selected.id, focus: !showAll, showOptional: showAll, kind: 'components' })), detail)
}
// ---------- Deployment: B Layers, isometric cards on the declared host
function layersSvg(d, { selected, focus }) {
  const out = svg('svg', { class: 'r8-svg r8-layers', viewBox: `0 0 ${d.w || 1080} ${d.h || 480}`, 'aria-label': 'Deployment diagram' })
  out.setAttribute('style', r8Style(d))
  const defs = svg('defs', {}); r8Marker(defs, 'r8-arr-l'); out.append(defs)
  for (const f of d.frames ?? []) {
    out.append(svg('rect', { x: f.x, y: f.y, width: f.w, height: f.h, rx: 23, fill: 'var(--dy-accent-soft)', 'fill-opacity': '.25', stroke: '#758298', 'stroke-dasharray': '5 5' }))
    const label = svg('text', { x: f.x + 15, y: f.y + 20, class: 'note' }); label.textContent = String(f.label || 'Docker host').toUpperCase(); out.append(label)
  }
  const near = new Set()
  for (const e of d.edges) if (e.a === selected || e.b === selected) { near.add(e.a); near.add(e.b) }
  for (const e of d.edges) {
    if (!e.pts) continue
    const lit = e.a === selected || e.b === selected
    out.append(svg('path', { d: r8Curve(e.pts), class: `r8-road${lit ? ' lit' : ''}`, 'marker-end': 'url(#r8-arr-l)', opacity: String(focus && selected && !lit ? .15 : 1), 'data-e': e.id }))
    const [[x1, y1], [x2, y2]] = e.pts
    if (e.says && Math.abs(y1 - y2) < 12 && Math.abs(x2 - x1) > 70) {
      const text = svg('text', { x: (x1 + x2) / 2, y: (y1 + y2) / 2 - 10, 'text-anchor': 'middle', class: 'note r8-edge-label' }); text.textContent = e.says; out.append(text)
    }
  }
  for (const n of d.nodes) {
    const cx = n.x + n.w / 2, cy = n.y + 36, colour = r8Colour(n.name), chosen = n.id === selected
    const op = focus && selected && n.id !== selected && !near.has(n.id) ? .3 : 1
    const g = svg('g', { class: `r8-node layer-node${chosen ? ' chosen' : ''}`, transform: `translate(${Math.round(cx)} ${Math.round(cy)})`, opacity: String(op), 'data-node': n.id, 'aria-label': n.title || n.name, role: 'button', tabindex: '0' })
    g.append(svg('path', { d: 'M-96 -2L0 32 96 -2V15L0 50 -96 15Z', fill: colour }))
    g.append(svg('path', { d: 'M0 32L96 -2V15L0 50Z', fill: '#161235', opacity: '.23' }))
    g.append(svg('path', { d: 'M-96 -2L0 -36 96 -2 0 32Z', fill: 'var(--dy-surface)', stroke: chosen ? 'var(--dy-accent-text)' : 'var(--dy-border)', 'stroke-width': chosen ? 3 : 1.5, class: 'face' }))
    g.append(svg('path', { d: 'M-96 -2L0 -36 96 -2 0 32Z', fill: colour, opacity: '.12' }))
    const art = svg('g', { class: 'art' }); art.append(r8Icon(r8NodeIcon(n, 'layers'), 50, colour, -27, -53)); g.append(art)
    g.append(svg('rect', { x: -87, y: 19, width: 174, height: 39, rx: 9, fill: 'var(--dy-surface)', stroke: 'var(--dy-border)' }))
    const title = svg('text', { x: 0, y: 34, 'text-anchor': 'middle', style: `font-size:${String(n.title || n.name).length > 19 ? 11 : 14}px` }); title.textContent = n.title || n.name; r8TextFit(title, 19); g.append(title)
    const sub = svg('text', { x: 0, y: 49, 'text-anchor': 'middle', class: 'note tiny' }); sub.textContent = cut(String(n.tech || ''), 26); g.append(sub)
    const selectThis = () => { amend({ pick: state.pick === `n:${n.id}` ? null : `n:${n.id}`, focus: state.focus }); redraw() }
    g.addEventListener('click', (event) => { event.stopPropagation(); selectThis() })
    g.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectThis() } })
    out.append(g)
  }
  return out
}
function layersView() {
  const d = drawing('runs')
  if (!d) return el('div', { class: 'r8-board' }, el('div', { class: 'r8-empty' }, el('h3', {}, 'Nothing declared to run'), el('p', {}, 'This project has no Dockerfile, Compose file or systemd unit to draw.')))
  if (d.how !== 'layers') return canvas(d, { legend: [...users(), 'piece', ...stores('runs'), ...outer(), 'call'], source: `${SPEC} Live servers are not contacted.` })
  const focus = state.focus === true
  const selectedId = state.pick ? state.pick.slice(2) : (d.nodes[0] && d.nodes[0].id)
  const selected = d.nodes.find((n) => n.id === selectedId) || d.nodes[0]
  const deps = d.edges.filter((e) => e.how === 'needs'), shared = d.nodes.filter((n) => n.kind === 'store' && n.shared)
  let legend = d.host || 'Docker host'
  if (deps.length) legend = `${deps.map((e) => d.nodes.find((n) => n.id === e.a)?.name || '').filter(Boolean).join(', ')} starts first`
  if (shared.length) legend += ` · ${shared[0].name} is shared`
  const tools = r8Tools(legend, [
    r8Btn(focus ? 'Show all' : 'Focus links', () => { amend({ focus: !focus }); redraw() }, focus ? 'on' : ''),
    ...r8ZoomButtons(),
  ])
  const bindings = selected.binding && selected.binding.length ? el('ul', { class: 'r8-list' }, selected.binding.map((b) => el('li', {}, b))) : null
  const detail = el('div', { class: 'r8-detail' },
    el('div', { class: 'r8-about' },
      el('small', { class: 'r8-kind' }, `${selected.kind === 'store' ? 'Storage' : 'Service'} · declared in Compose`),
      el('h3', {}, selected.title || selected.name),
      selected.tech ? el('p', {}, mono(selected.tech)) : null,
      selected.what ? el('p', {}, selected.what) : null,
      bindings,
      selected.observed && selected.observed_state ? el('p', { class: 'r8-note' }, `Recorded observation: ${[selected.observed_state.state, selected.observed_state.health].filter(Boolean).join(', ')}. This is a recorded fact, not a live status.`) : null,
      r8Proof(selected.proof, `r8-proof-${selected.id}`),
      el('div', { class: 'r8-acts' },
        d.compose ? el('button', { type: 'button', class: 'r8-btn border', onclick: () => openFile(d.compose, 1) }, 'Open Compose file') : null,
        el('button', { type: 'button', class: 'r8-btn on', onclick: () => { const at = Math.max(0, d.nodes.findIndex((n) => n.id === selected.id)); const next = d.nodes[(at + 1) % d.nodes.length]; amend({ pick: `n:${next.id}`, focus: state.focus }); redraw() } }, 'Next node →'))),
    el('div', {}, el('p', { class: 'r8-note' }, `Declared in ${d.compose || 'Dockerfile or systemd units'}. ${d.observed ? 'A recorded observation is shown beside it, never live status.' : 'No recorded run, so live status is unknown.'}`),
      el('p', { class: 'r8-note' }, 'Startup dependencies (depends_on) are not network traffic. No server is contacted.')))
  return el('div', { class: 'r8-board' }, tools, el('div', { class: 'r8-stage layers' }, layersSvg(d, { selected: selectedId, focus })), detail)
}
// ---------- Pipeline: A Trail, each workflow's jobs and their real needs edges
function trailSvg(d, { selected, focus }) {
  const out = svg('svg', { class: 'r8-svg r8-trail', viewBox: `0 0 ${d.w || 1080} ${d.h || 480}`, 'aria-label': 'Pipeline diagram' })
  out.setAttribute('style', r8Style(d))
  const defs = svg('defs', {}); r8Marker(defs, 'r8-arr-t'); out.append(defs)
  const near = new Set()
  for (const e of d.edges) if (e.a === selected || e.b === selected) { near.add(e.a); near.add(e.b) }
  for (const e of d.edges) {
    if (!e.pts) continue
    const lit = e.a === selected || e.b === selected
    out.append(svg('path', { d: r8Curve(e.pts), class: `r8-road${lit ? ' lit' : ''}`, 'marker-end': 'url(#r8-arr-t)', opacity: String(focus && selected && !lit ? .15 : 1), 'data-e': e.id }))
    if (e.says) { const mid = e.pts[Math.floor(e.pts.length / 2)]; const text = svg('text', { x: mid[0], y: mid[1] - 10, 'text-anchor': 'middle', class: 'note r8-edge-label' }); text.textContent = e.says; out.append(text) }
  }
  for (const n of d.nodes) {
    const cx = n.x + n.w / 2, cy = n.y + n.h / 2, colour = r8Colour(n.name), chosen = n.id === selected
    const op = focus && selected && n.id !== selected && !near.has(n.id) ? .28 : 1
    const g = svg('g', { class: `r8-node trail-node${chosen ? ' chosen' : ''}`, transform: `translate(${Math.round(cx)} ${Math.round(cy)})`, opacity: String(op), 'data-node': n.id, 'aria-label': n.title || n.name, role: 'button', tabindex: '0' })
    g.append(svg('rect', { x: -96, y: -40, width: 192, height: 88, rx: 18, fill: colour, opacity: '.12' }))
    g.append(svg('rect', { x: -96, y: -44, width: 192, height: 88, rx: 18, fill: 'var(--dy-surface)', stroke: chosen ? 'var(--dy-accent-text)' : 'var(--dy-border)', 'stroke-width': chosen ? 3 : 1.5, class: 'face' }))
    g.append(svg('circle', { cx: -64, cy: 0, r: 25, fill: colour, opacity: '.1' }))
    const art = svg('g', { class: 'art' }); art.append(r8Icon(r8NodeIcon(n, 'trail'), 40, colour, -83, -19)); g.append(art)
    const title = svg('text', { x: -32, y: -2, style: `font-size:${String(n.title || n.name).length > 12 ? 12 : 15}px` }); title.textContent = n.title || n.name; r8TextFit(title, 13); g.append(title)
    const sub = svg('text', { x: -32, y: 17, class: 'note tiny' }); sub.textContent = cut(String(n.tech || (n.kind === 'job' ? 'job' : '')), 22); g.append(sub)
    const selectThis = () => { amend({ pick: state.pick === `n:${n.id}` ? null : `n:${n.id}`, focus: state.focus }); redraw() }
    g.addEventListener('click', (event) => { event.stopPropagation(); selectThis() })
    g.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectThis() } })
    out.append(g)
  }
  return out
}
function pipelineView() {
  const all = D().graphs.filter((g) => g.id.startsWith('build:'))
  if (!all.length) return el('div', { class: 'r8-board' }, el('div', { class: 'r8-empty' }, el('h3', {}, 'No workflow files found'), el('p', {}, 'This project has no GitHub Actions workflow under .github/workflows, so there is no pipeline to draw.')))
  const mains = all.filter((g) => !g.all_jobs)
  const current = all.find((g) => g.id === state.sheet) || mains.find((g) => g.primary) || mains[0] || all[0]
  const choose = el('select', { class: 'r8-select', 'aria-label': 'Workflow', onchange: (event) => { amend({ sheet: event.target.value, pick: null }); redraw() } }, mains.map((g) => el('option', { value: g.id, selected: g.id === (current.all_jobs ? current.id.replace(/:all$/, '') : current.id) }, `${g.name}`)))
  const focus = state.focus === true
  const selectedId = state.pick ? state.pick.slice(2) : (current.nodes[0] && current.nodes[0].id)
  const selected = current.nodes.find((n) => n.id === selectedId) || current.nodes[0]
  const buttons = [choose]
  if (current.release_count || current.all_jobs) {
    const base = current.id.replace(/:all$/, ''), allId = `${base}:all`
    const showingAll = Boolean(current.all_jobs)
    if (all.find((g) => g.id === allId)) buttons.push(r8Btn(showingAll ? 'Hide release jobs' : 'Show release jobs', () => { amend({ sheet: showingAll ? base : allId, pick: null }); redraw() }, showingAll ? 'on' : ''))
  }
  buttons.push(r8Btn(focus ? 'Show all' : 'Focus links', () => { amend({ focus: !focus }); redraw() }, focus ? 'on' : ''), ...r8ZoomButtons())
  const legend = current.starts && current.starts.length ? `Starts: ${current.starts.join('; ')}` : (current.name || 'Workflow')
  const steps = selected.steps || [], needs = selected.needs || []
  const matrixAxes = Object.entries(selected.matrix || {}).filter(([, v]) => Array.isArray(v)).map(([k, v]) => `${k}: ${v.join(', ')}`)
  const branch = selected.branch || {}, branchWords = Object.entries(branch).map(([k, v]) => `${k}: ${v}`).join(' · ')
  const legsKnown = typeof selected.legs === 'number' && selected.legs > 1, legsUnknown = selected.legs === null || selected.legs === undefined
  const legsWords = legsKnown ? ` · ${plural(selected.legs, 'combination')}` : legsUnknown ? ' · combinations not counted here' : ''
  const matrixNote = matrixAxes.length ? el('p', { class: 'r8-note' }, `Matrix: ${matrixAxes.join(' · ')}${legsWords}`)
    : (legsKnown || legsUnknown) && !String(selected.id).includes('::') ? el('p', { class: 'r8-note' }, legsKnown ? `Matrix: ${plural(selected.legs, 'combination')} from its include list` : 'Matrix: combinations not counted here') : null
  const detail = el('div', { class: 'r8-detail' },
    el('div', { class: 'r8-about' },
      el('small', { class: 'r8-kind' }, selected.job && selected.id.includes('::') ? `Matrix branch · ${selected.title || selected.name}` : 'Job'),
      el('h3', {}, selected.title || selected.name),
      branchWords ? el('p', { class: 'r8-note' }, `This branch: ${branchWords}`) : null,
      el('p', {}, `${selected.path_words || ''}${selected.only ? ` · condition: ${selected.only}` : ''}`),
      steps.length ? el('div', {}, el('h4', {}, plural(steps.length, 'step')), el('ol', { class: 'r8-list' }, steps.map((s) => el('li', {}, s)))) : null,
      needs.length ? el('p', { class: 'r8-note' }, `Needs: ${needs.join(', ')}`) : el('p', { class: 'r8-note' }, 'Needs: nothing; this job starts on its own.'),
      matrixNote,
      current.starts && current.starts.length ? el('p', { class: 'r8-note' }, `Starts: ${current.starts.join('; ')}`) : null,
      current.note ? el('p', { class: 'r8-note' }, current.note) : null,
      r8Proof(selected.proof, `r8-proof-${selected.id}`),
      el('div', { class: 'r8-acts' },
        el('button', { type: 'button', class: 'r8-btn border', onclick: () => openFile(current.workflow, selected.line ?? 1) }, 'Open workflow file'),
        el('button', { type: 'button', class: 'r8-btn on', onclick: () => { const at = Math.max(0, current.nodes.findIndex((n) => n.id === selected.id)); const next = current.nodes[(at + 1) % current.nodes.length]; amend({ pick: `n:${next.id}`, focus: state.focus }); redraw() } }, 'Next job →'))),
    el('div', {}, el('p', { class: 'r8-note' }, `${plural(current.job_count ?? current.nodes.length, 'job')}${current.expanded ? ` · ${current.expanded} drawn as its matrix branches` : ''}. ${current.all_jobs ? 'All jobs, release-only included.' : 'Main path; release-only jobs are hidden.'}`),
      el('p', { class: 'r8-note' }, 'Publishing an image is not deploying it. Steps live inside each job.')))
  return el('div', { class: 'r8-board' }, r8Tools(legend, buttons), el('div', { class: 'r8-stage trail' }, trailSvg(current, { selected: selectedId, focus })), detail)
}


// ---------- a small drawing for the page of one table or one part: what is joined to it, left and right
function hood(left, mid, right, edges) {
  const W = 236, gap = 118, most = 8, rows = (list) => list.slice(0, most), tall = (list) => rows(list).reduce((h, n) => h + n.h + 12, -12), h = Math.max(mid.h, tall(left), tall(right)), nodes = [], put = (list, x) => { let y = (h - tall(list)) / 2; for (const n of rows(list)) { nodes.push({ ...n, x, y: Math.round(y), w: W }); y += n.h + 12 } }
  const x0 = left.length ? W + gap : 0; put(left, 0); nodes.push({ ...mid, x: x0, y: Math.round((h - mid.h) / 2), w: W, mid: true }); put(right, x0 + W + gap); const at = new Map(nodes.map((n) => [n.id, n])), m = at.get(mid.id), fan = (list, i) => m.y + m.h / 2 + (i - (rows(list).length - 1) / 2) * Math.min(11, (m.h - 16) / Math.max(1, rows(list).length - 1))
  const out = edges.filter((e) => at.has(e.a) && at.has(e.b)).map((e) => { const l = rows(left).findIndex((n) => n.id === e.a), r = rows(right).findIndex((n) => n.id === e.b), o = at.get(l >= 0 ? e.a : e.b), y = o.y + o.h / 2; return { ...e, curve: true, pts: l >= 0 ? [[W, y], [m.x, fan(left, l)]] : [[m.x + W, fan(right, r)], [o.x, y]] } })
  return { id: 'hood', w: x0 + W + (right.length ? gap + W : 0), h: Math.ceil(h) + 4, nodes, edges: out, frames: [], more: [left.length - most, right.length - most].map((n) => Math.max(0, n)) }
}
function tableHood(name) {
  const d = drawing('logical'); if (!d) return null; const get = (id) => { const { in: _, ...n } = d.nodes.find((x) => x.id === id); return { ...n, zone: d.frames.find((f) => f.id === d.nodes.find((x) => x.id === id).in)?.zone ?? 0 } }, pairs = new Map()
  for (const e of d.edges) for (const k of e.keys) { const child = tableOf(k), parent = e.a; if (child !== name && parent !== name || child === parent) continue; const id = `${parent}|${child}`; if (!pairs.has(id)) pairs.set(id, { ...e, id, a: parent, b: child, keys: [], trunk: undefined }); pairs.get(id).keys.push(k) }
  const edges = [...pairs.values()], left = [...new Set(edges.filter((e) => e.b === name).map((e) => e.a))].map(get), right = [...new Set(edges.filter((e) => e.a === name).map((e) => e.b))].filter((x) => !left.some((l) => l.id === x)).map(get); return left.length + right.length ? hood(left, get(name), right, edges) : null
}
function partHood(name) {
  const all = P().parts.map((p) => p.name).filter((x) => x !== name && filesOf(x).length), n = (a, b) => places(a, b).length, box = (x) => ({ id: x, kind: 'part', name: x, plain: true, zone: zoneOf(x), h: x.length > 21 ? 61 : 42 }), max = Math.max(1, ...all.flatMap((x) => [n(x, name), n(name, x)])), edge = (a, b) => ({ id: `${a}|${b}`, a, b, n: n(a, b), weight: 1.5 + 4 * Math.sqrt(n(a, b) / max), how: 'uses', proof: places(a, b).map((p) => [p.file, p.line, p.text]) })
  const users = all.filter((x) => n(x, name)).sort((a, b) => n(b, name) - n(a, name)), used = all.filter((x) => n(name, x) && !users.includes(x)).sort((a, b) => n(name, b) - n(name, a)), two = users.filter((x) => n(name, x) > n(x, name)), left = users.filter((x) => !two.includes(x)), right = [...two, ...used]; if (!left.length && !right.length) return null
  return { ...hood(left.map(box), box(name), right.map(box), [...left.map((x) => edge(x, name)), ...right.map((x) => edge(name, x))]), two: [...left.filter((x) => n(name, x)), ...two] }
}

// ---------- the row of groups, and the head of a drawing
function tabs() {
  const now = state.layer === 'code' ? null : groupOf(state.layer)[0], tab = (name, on, act) => el('button', { type: 'button', 'aria-pressed': String(on), onclick: act }, name)
  return el('div', { class: 'layers', role: 'group', 'aria-label': 'Kinds of drawings' }, tab(`★ Favourites${state.favourites.length ? ` · ${state.favourites.length}` : ''}`, !now, () => { if (now) go({}) }), GROUPS.map(([name, keys]) => { const first = keys.find(has); return first ? tab(name, now === name, () => { if (now !== name) go({ layer: first }) }) : null }))
}
function viewHead() {
  if (state.layer === 'code') return el('header', { class: 'd-head' }, el('div', {}, el('h2', { tabindex: '-1' }, 'Your starred maps'), el('p', {}, `Saved for ${P().label} in this app. Select a drawing to return to it.`)))
  const v = VIEWS[state.layer], keys = groupOf(state.layer)[1].filter(has)
  return el('header', { class: 'd-head' }, el('div', {}, el('h2', { tabindex: '-1' }, v.title), el('p', {}, typeof v.says === 'function' ? v.says() : v.says)),
    el('div', { class: 'r8-acts' }, starButton(state.layer), keys.length > 1 ? el('div', { class: 'seg d-views', role: 'group', 'aria-label': `Drawings of ${groupOf(state.layer)[0].toLowerCase()}` }, keys.map((k) => el('button', { type: 'button', 'aria-pressed': String(k === state.layer), onclick: () => { if (k !== state.layer) go({ layer: k }) } }, VIEWS[k].tab))) : null))
}
const view = () => state.layer === 'code' ? galleryView() : VIEWS[state.layer].draw()
// After every drawing is on the page: size it, light what is chosen, and say what it is.
function settleView() { if (!$('world')) { shown = null; return } fit(); if (state.pick && !wordsFor(shown, state.pick)) state.pick = null; glow(state.pick); tell(); if (state.layer === 'logical' && state.find) seek() }
function showPicked() { const n = state.pick && $('world')?.querySelector(`[data-n="${CSS.escape(state.pick.slice(2))}"], [data-f="${CSS.escape(state.pick.slice(2))}"]`); if (n) { const r = n.getBoundingClientRect(); if (r.top < 120 || r.bottom > innerHeight - 40) scrollBy(0, r.top - Math.min(200, innerHeight / 3)) } }

;
// The Map tab.
// At rest: one bold path across the top, every other part under its group, a base below, then time and work.
// Click a part and the map rearranges itself around it: what uses it on the left, what it uses on the right.
// Tasks and new names live only until the page is reloaded.
const NS = 'http://www.w3.org/2000/svg', DATA = HOST.data, NOW = DATA.made * 1000, DAY = 864e5
const root = HOST.root, $ = HOST.byId, calm = matchMedia('(prefers-reduced-motion: reduce)')
const el = (tag, props = {}, ...kids) => {
  const node = document.createElement(tag)
  for (const [key, value] of Object.entries(props)) {
    if (key === 'class') node.className = value
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value)
    else if (value !== undefined && value !== null && value !== false) node.setAttribute(key, value === true ? '' : value)
  }
  node.append(...kids.flat(3).filter((kid) => kid !== null && kid !== undefined && kid !== false)); return node
}
const svg = (tag, props) => { const node = document.createElementNS(NS, tag); for (const [key, value] of Object.entries(props)) node.setAttribute(key, value); return node }
const icon = (name) => { const node = svg('svg', { class: 'i', 'aria-hidden': 'true' }); node.append(svg('use', { href: `#i-${name}` })); return node }
const button = (text, onclick, cls = '') => el('button', { type: 'button', class: `dockyard-button ${cls}`, onclick }, text)
const link = (text, onclick, more = {}) => el('button', { type: 'button', class: 'textlink', onclick, ...more }, text)
const state = { project: 0, days: 7, tech: false, layer: 'code', part: null, file: null, tab: null, line: null, change: null, spot: null, table: null, cell: null, find: '', walk: null, shown: [], split: null, work: null, hoverWork: null, open: null, minor: false, form: null, replay: null, extra: false, pick: null, sheet: null, zoom: 1, focus: undefined, favourites: [], favouritesReady: false, favouritesError: null, starError: null, names: {}, tasks: { ...(HOST.tasks ?? {}) } }

// ---------- words and numbers
const P = () => DATA.projects[state.project]
const dayStart = (ms) => { const d = new Date(ms); d.setHours(0, 0, 0, 0); return d.getTime() }
const daysAgo = (ms) => Math.round((dayStart(NOW) - dayStart(ms)) / DAY)
const clock = (ms) => new Date(ms).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
const date = (ms) => new Date(ms).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' }).replace(',', '')
const day = (ms) => daysAgo(ms) === 0 ? 'Today' : daysAgo(ms) === 1 ? 'Yesterday' : date(ms)
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`
const cap = (text) => text.charAt(0).toUpperCase() + text.slice(1)
const span = () => state.days === 1 ? 'today' : `in the last ${state.days} days`
const nameOf = (part) => P().names?.[part] ?? part.replace(/^~/, '')
const partOf = (name) => P().parts.find((part) => part.name === name)
const isMain = (name) => Boolean(partOf(name)?.main)
const whatOf = (name) => partOf(name)?.what ?? { '~Tests': 'Checks that the project still works.', '~Documents': 'Guides, notes and pictures.', '~Other files': 'Settings and other files that belong to no part.' }[name]
const iconOf = (name) => P().icons[name] ?? { '~Tests': 'flask', '~Documents': 'file-text', '~Other files': 'folder' }[name] ?? 'box'
const zoneOf = (name) => P().zones.findIndex((zone) => zone.parts.includes(name)) + 1
const inRange = (change) => daysAgo(change.ts * 1000) < state.days
const changesIn = (part) => P().changes.filter((change) => inRange(change) && (!part || change.parts[part]))
const lastOf = (part) => P().changes.find((change) => change.parts[part])
// Orange means one thing on this page: the part touched last. Everything else that changed carries a plain count.
const latest = () => { const change = changesIn(null).find((item) => Object.keys(item.parts).some(isMain)); return change ? Object.keys(change.parts).filter(isMain).sort((a, b) => change.parts[b] - change.parts[a])[0] : null }
const unit = () => state.tech ? 'commit' : 'change'
function mark(part) {
  if (state.tech) return commits(part)
  const n = changesIn(part).length
  return el('span', { class: 'mark' }, latest() === part ? el('span', { class: 'pill' }, 'Touched last') : null, el('span', { class: 'count' }, n ? `${plural(n, unit())} ${state.days === 1 ? 'today' : `in ${state.days} days`}` : 'No changes'))
}
function touchedWhen(part) {
  const list = changesIn(part), last = lastOf(part), at = last && last.ts * 1000, n = last && daysAgo(at)
  return list.length ? `Changed ${list.length === 1 ? 'once' : list.length === 2 ? 'twice' : `${list.length} times`} ${span()}, last ${n > 1 ? date(at) : `${day(at).toLowerCase()} at ${clock(at)}`}.` : last ? `Not changed ${span()}. Last touched ${n} days ago.` : 'Not changed in the last 30 days.'
}
// One piece of work is one chat, or the task made from it. Changes with no known chat stay together.
function works(part) {
  const groups = new Map()
  for (const change of changesIn(part)) { const key = `${P().id}/${change.from ?? 'other'}`; if (!groups.has(key)) groups.set(key, { key, known: Boolean(change.chat), chat: change.chat, who: change.who, model: change.model, list: [] }); groups.get(key).list.push(change) }
  return [...groups.values()].map((group) => ({ ...group, parts: [...new Set(group.list.flatMap((change) => Object.keys(change.parts)))] }))
}
const saysOf = (group) => P().says[group.list[0].from ?? 'other'] ?? group.chat ?? cap(group.list[0].what)
const when = (group) => { const at = group.list[0].ts * 1000; return `${day(at)} ${daysAgo(at) < 2 ? clock(at) : ''}`.trim() }

// ---------- the map at rest
const card = (name, cls, ...kids) => el('button', { type: 'button', class: `card ${cls}${latest() === name ? ' last' : changesIn(name).length ? '' : ' still'}`, 'data-part': name, 'data-z': zoneOf(name), onclick: () => pick(name) }, ...kids)
const helper = (name, bare) => { const node = card(name, 'helper', icon(iconOf(name)), el('span', { class: 'in' }, el('strong', {}, nameOf(name)), bare === true ? null : mark(name))); if (bare === true) node.classList.remove('still', 'last'); return node }
const tie = (a, b) => P().links.reduce((n, l) => n + ((l.a === a && l.b === b) || (l.a === b && l.b === a) ? l.n : 0), 0)
const stems = (name) => new Set(`${name} ${whatOf(name)}`.toLowerCase().match(/[a-z]{4,}/g).map((word) => word.slice(0, 4)))
const kin = (a, b) => { const other = stems(b); return [...stems(a)].filter((stem) => other.has(stem)).length }
function mapView() {
  const p = P(), step = (name) => card(name, 'step', el('span', { class: 'no' }, String(p.path.indexOf(name) + 1)), icon(iconOf(name)), el('strong', {}, nameOf(name)), el('span', { class: 'short' }, p.short[name] ?? whatOf(name)), mark(name))
  const extra = [...p.parts.filter((part) => !part.main).map((part) => part.name), ...['~Tests', '~Documents', '~Other files'].filter((name) => p.changes.some((change) => change.parts[name]))]
  return el('div', { class: 'whole', id: 'whole' }, lines(),
    el('div', { class: 'groups', style: `--n:${p.path.length}` }, p.zones.map((zone, i) => {
      const steps = p.path.filter((name) => zone.parts.includes(name)), under = steps.map(() => []), others = zone.parts.filter((name) => !steps.includes(name)), most = Math.ceil(others.length / steps.length)
      for (const name of others) under[steps.map((other, n) => [tie(name, other) + kin(name, other) * 4, n]).filter(([, n]) => under[n].length < most).sort((a, b) => b[0] - a[0])[0][1]].push(name)
      return el('section', { class: 'group', 'data-z': i + 1, style: `--k:${steps.length}` }, el('h3', {}, zone.name), steps.map(step), under.map((names) => el('div', { class: 'under' }, names.map((name) => helper(name)))))
    })),
    el('section', { class: 'base', 'data-z': 0 }, el('h3', {}, 'Everything above stands on this', extra.length ? link(state.extra ? 'Hide behind the scenes' : 'Show behind the scenes', () => { state.extra = !state.extra; render() }, { 'aria-expanded': String(Boolean(state.extra)) }) : null), el('div', { class: 'slabs' }, p.base.parts.map((name) => card(name, 'slab', icon(iconOf(name)), el('span', { class: 'in' }, el('strong', {}, nameOf(name)), el('span', { class: 'short' }, p.short[name] ?? whatOf(name))), mark(name))))),
    state.extra ? el('div', { class: 'extra' }, extra.map((name) => helper(name))) : null)
}
function lines() {
  const node = svg('svg', { id: 'lines', class: 'lines', 'aria-hidden': 'true' }), defs = svg('defs', {})
  for (const tip of ['step', 'soft', 'on']) { const marker = svg('marker', { id: `tip-${tip}`, viewBox: '0 0 10 10', refX: 8.6, refY: 5, markerWidth: 13, markerHeight: 13, markerUnits: 'userSpaceOnUse', orient: 'auto' }); marker.append(svg('path', { d: 'M1.4,0.8 L9,5 L1.4,9.2', class: `tip ${tip}` })); defs.append(marker) }
  node.append(defs); return node
}
// Offsets, not screen positions, so a card that is still moving measures at its resting place.
function place(node, box) { let x = 0, y = 0; for (let n = node; n && n !== box; n = n.offsetParent) { x += n.offsetLeft; y += n.offsetTop; if (n !== node) { x += n.clientLeft; y += n.clientTop } } return { x, y, w: node.offsetWidth, h: node.offsetHeight } }
function drawSpine() {
  const box = $('whole'), out = []; if (!$('lines') || state.tech || getComputedStyle($('lines')).display === 'none') return
  P().path.slice(1).forEach((name, i) => { const a = place(cards[P().path[i]], box), b = place(cards[name], box), y = Math.round(a.y + a.h / 2), how = state.walk === null ? state.replay || state.hoverWork || state.work ? 'soft' : 'step' : state.walk === i + 1 ? 'on' : 'soft'; out.push(svg('path', { d: `M${a.x + a.w + 6},${y} H${b.x - 7}`, class: `run ${how}`, 'marker-end': `url(#tip-${how})` })) })
  $('lines').querySelectorAll('.run').forEach((node) => node.remove()); $('lines').append(...out)
}

// ---------- the map around one part
function focusView(name) {
  const p = P(), strong = (names) => [...names].sort((a, b) => tie(name, b) - tie(name, a)), uses = new Set(p.links.filter((l) => l.a === name).map((l) => l.b)), users = new Set(p.links.filter((l) => l.b === name).map((l) => l.a)), both = strong([...uses].filter((other) => users.has(other))), left = strong([...users].filter((other) => !uses.has(other))), right = strong([...uses].filter((other) => !users.has(other)))
  const side = (cls, title, names) => names.length ? el('section', { class: `side ${cls}`, style: `--m:${Math.min(4, names.length)}` }, el('h3', {}, title), el('div', { class: 'nodes' }, names.map((other) => helper(other, true)))) : null
  return el('div', { class: 'around', id: 'around', style: `--cols:${left.length ? 'minmax(0,370px) 110px ' : ''}minmax(340px,460px)${right.length ? ' 110px minmax(0,370px)' : ''}` }, joins(),
    side('left', left.length === 1 ? 'This part relies on it' : 'These parts rely on it', left), left.length ? el('span') : null,
    el('div', { class: 'core', 'data-z': zoneOf(name), 'data-core': name }, el('div', { class: 'top' }, icon(iconOf(name)), el('h2', { tabindex: '-1' }, nameOf(name)), partOf(name) ? link('Rename', () => rename(name)) : null), el('p', {}, whatOf(name)), el('p', { class: 'when' }, touchedWhen(name))),
    right.length ? el('span') : null, side('right', `It relies on ${right.length === 1 ? 'this part' : 'these parts'}`, right),
    side('both', both.length === 1 ? 'This one works both ways' : 'These work both ways', both))
}
function joins() { const node = svg('svg', { id: 'joins', class: 'lines', 'aria-hidden': 'true' }), marker = svg('marker', { id: 'tip-join', viewBox: '0 0 10 10', refX: 8.6, refY: 5, markerWidth: 13, markerHeight: 13, markerUnits: 'userSpaceOnUse', orient: 'auto-start-reverse' }), defs = svg('defs', {}); marker.append(svg('path', { d: 'M1.4,0.8 L9,5 L1.4,9.2', class: 'tip step' })); defs.append(marker); node.append(defs); return node }
function drawJoins() {
  const box = $('around'); if (!box || getComputedStyle($('joins')).display === 'none') return
  const core = place(box.querySelector('.core'), box), low = box.querySelector('.side.both')
  // The lower group sits centred under the chosen part, kept inside the map.
  if (low) { low.style.marginLeft = '0px'; const w = low.offsetWidth, x = place(low, box).x; low.style.marginLeft = `${Math.round(Math.max(30, Math.min(core.x + core.w / 2 - w / 2, box.clientWidth - 30 - w)) - x)}px` }
  const at = (cls) => { const node = box.querySelector(`.${cls} .nodes`); return node && place(node, box) }, left = at('left'), right = at('right'), both = at('both'), mid = Math.round(core.y + core.h / 2), out = []
  const run = (d, two) => out.push(svg('path', { d, class: 'run join', 'marker-end': 'url(#tip-join)', ...(two ? { 'marker-start': 'url(#tip-join)' } : {}) }))
  const say = (x, word) => { const text = svg('text', { x: Math.round(x), y: mid - 11, class: 'run word', 'text-anchor': 'middle' }); text.textContent = word; out.push(text) }
  if (left) { run(`M${left.x + left.w},${mid} H${core.x - 3}`); say((left.x + left.w + core.x) / 2 - 3, box.querySelectorAll('.left .card').length === 1 ? 'relies on' : 'rely on') }
  if (right) { run(`M${core.x + core.w},${mid} H${right.x - 3}`); say((core.x + core.w + right.x) / 2 - 3, 'relies on') }
  if (both) { const x = Math.round((Math.max(core.x, both.x) + Math.min(core.x + core.w, both.x + both.w)) / 2); low.querySelector('h3').style.left = `${x - both.x + 20}px`; run(`M${x},${core.y + core.h + 3} V${both.y - 3}`, true) }
  $('joins').querySelectorAll('.run').forEach((node) => node.remove()); $('joins').append(...out)
}
// Every card glides from where it was to where it now belongs.
const spots = () => new Map([...$('stage').querySelectorAll('.card, .core')].filter((node) => node.getClientRects().length && getComputedStyle(node).visibility !== 'hidden').map((node) => [node.dataset.part ?? node.dataset.core, node.getBoundingClientRect()]))
function glide(from) {
  if (calm.matches || state.tech) return
  const box = state.part ? $('around') : $('whole')
  if (!box) return
  for (const node of box.querySelectorAll('.card, .core')) {
    const was = from.get(node.dataset.part ?? node.dataset.core), is = node.getBoundingClientRect()
    const dx = was ? was.left + was.width / 2 - is.left - is.width / 2 : 0, dy = was ? was.top + was.height / 2 - is.top - is.height / 2 : 0
    node.animate([{ transform: `translate(${dx}px, ${dy}px)`, opacity: was ? .55 : 0 }, { transform: 'none', opacity: 1 }], { duration: was ? 460 : 300, easing: 'cubic-bezier(.22,.9,.25,1)' })
  }
}
let cards = {}
function showFocus() { const around = focusView(state.part); $('board').append(around); $('board').style.minHeight = `${Math.ceil(around.scrollHeight)}px`; drawJoins() }

// ---------- moving around. Every screen is a step, and Back and Forward are the browser's own, so its buttons, Alt with the arrows and the mouse side buttons all agree.
const PLACE = ['project', 'tech', 'layer', 'part', 'file', 'tab', 'line', 'change', 'spot', 'table', 'cell', 'find', 'walk', 'shown', 'pick', 'sheet', 'zoom', 'focus', 'extra', 'lensPan']
const blank = () => ({ layer: 'code', part: null, file: null, tab: null, line: null, change: null, spot: null, table: null, cell: null, find: '', walk: null, shown: [], pick: null, sheet: null, zoom: 1, lensPan: null, focus: undefined, extra: false, work: null, hoverWork: null, open: null, minor: false, form: null })
const here = () => Object.fromEntries(PLACE.map((key) => [key, state[key]])), historyState = () => ({ stepNo, place: here(), mapId: P().id }), saved = (() => { try { return JSON.parse(atlasMemory.getItem('map-steps')) } catch { return null } })()
let stepNo = 0, visited = [], tall = []
const deep = () => Boolean(state.part || state.file || state.change || state.table)
const nameHere = () => state.change ? `the change "${changeById(state.change).what.slice(0, 40)}"` : state.file ? base(state.file) : state.table ?? (state.part ? nameOf(state.part) : state.walk !== null ? 'the walk-through' : !state.tech ? 'the map' : state.layer === 'code' ? 'all drawings' : `${VIEWS[state.layer].name}${state.sheet ? `: ${state.layer === 'states' ? sheetNow('states').name : state.sheet}` : ''}`)
function address() {
  const spot = state.change ? ['change', state.change] : state.file ? ['file', `${state.file}${state.tab ? `@${state.tab}` : ''}${state.line ? `:${state.line}` : ''}`] : state.table ? ['table', state.table] : state.part ? ['part', state.part] : state.layer !== 'code' ? ['view', `${state.layer}${state.sheet ? `:${state.sheet}` : ''}`] : []
  return `#${encodeURI([state.tech ? 'technical' : 'simple', ...(state.project || spot.length ? [P().id] : []), ...spot].join('/'))}`
}
function placeFrom(hash) {
  const [mode, id, kind, ...rest] = decodeURI(hash.slice(1)).split('/'), project = Math.max(0, DATA.projects.findIndex((p) => p.id === id)), out = { ...blank(), tech: mode === 'technical', project }, value = rest.join('/'), tech = DATA.tech[DATA.projects[project].id]
  if (kind === 'part' && DATA.projects[project].parts.some((part) => part.name === value)) out.part = value
  if (kind === 'view') { const [layer, ...rest] = value.split(':'); if (layer in VIEWS) Object.assign(out, { layer, sheet: rest.join(':') || null }) }
  if (kind === 'table' && tech.tables.some((t) => t.name === value)) out.table = value
  if (kind === 'change' && DATA.projects[project].changes.some((change) => change.id === value)) out.change = value
  if (kind === 'file') { const [, path, tab, line] = value.match(/^(.*?)(?:@(changes|code|links))?(?::(\d+))?$/); if (tech.files[path]) Object.assign(out, { file: path, part: tech.files[path].part, tab: tab ?? null, line: line ? Number(line) : null }) }
  return out
}
function remember() { try { atlasMemory.setItem('map-steps', JSON.stringify({ visited, tall })) } catch { /* private window: the steps still work until the page is reloaded */ } document.title = `${nameHere().replace(/^the /, '').replace(/^./, (c) => c.toUpperCase())} · ${P().label}` }
// A new screen.
function go(next) {
  stopReplay(); tall[stepNo] = scrollY; const from = spots(); Object.assign(state, blank(), next)
  stepNo += 1; visited.length = stepNo; tall.length = stepNo; visited[stepNo] = nameHere(); history.pushState(historyState(), '', address()); remember()
  render(); glide(from); const start = Math.round($('stage').getBoundingClientRect().top + scrollY); scrollTo(0, reading() || (state.tech && state.layer !== 'code') ? start : Math.min(scrollY, start)); aim(); showPicked(); $('map').querySelector('h2[tabindex]')?.focus({ preventScroll: true })
}
// The same screen with something in it changed: no extra step.
function amend(next) { Object.assign(state, next); history.replaceState(historyState(), '', address()) }
function redraw() { const y = scrollY; render(); scrollTo(0, y) }
history.scrollRestoration = 'manual'
const onPopState = (event) => {
  stopReplay(); if ($('dialog').open) $('dialog').close()
  tall[stepNo] = scrollY; const from = spots(), before = state.part
  if (event.state?.place && event.state.mapId === P().id) { stepNo = event.state.stepNo; Object.assign(state, blank(), event.state.place) } else { stepNo = 0; visited = []; tall = []; Object.assign(state, placeFrom(location.hash)); visited[0] = nameHere(); history.replaceState(historyState(), '') }
  remember(); render(); glide(from); scrollTo(0, tall[stepNo] ?? 0); if (deep()) $('map').querySelector('h2[tabindex]')?.focus({ preventScroll: true }); else cards[before]?.focus({ preventScroll: true })
}
addEventListener('popstate', onPopState); HOST.onUnmount(() => removeEventListener('popstate', onPopState))
const pick = (name) => go({ part: name, zoom: state.zoom, focus: state.focus, extra: state.extra })
function crumbs() {
  const way = state.tech ? [link('Favourites', () => go({}))] : [link('Map', () => go({}))]
  if (state.table) way.push(link('Logical', () => go({ layer: 'logical', pick: `n:${state.table}` }))); else if (state.tech && state.part) way.push(link('Components', () => go({ layer: 'parts', pick: partOf(state.part)?.main ? `n:${state.part}` : null })))
  if (state.file) way.push(link(nameOf(state.part), () => pick(state.part)))
  const now = state.change ? cap(changeById(state.change).what) : state.file ? tail(state.file) : state.table ?? nameOf(state.part); way.push(el('span', { 'aria-current': 'page', class: state.file || state.table ? 'code' : '' }, now))
  return el('ol', { class: 'crumbs' }, way.map((one) => el('li', {}, one)))
}
function trail() {
  if (!state.tech && !deep() && visited.length < 2) return null
  const arrow = (by, word, name) => { const to = visited[stepNo + by]; return el('button', { type: 'button', disabled: to === undefined, title: to === undefined ? `Nothing to go ${word.toLowerCase()} to` : `${word} to ${to}`, onclick: () => history.go(by) }, icon(name), word) }
  return el('nav', { class: `trail${deep() ? ' deep' : ''}`, id: 'trail', 'aria-label': 'Moving around' }, el('div', { class: 'arrows' }, arrow(-1, 'Back', 'arrow-left'), arrow(1, 'Forward', 'arrow-right')), deep() ? crumbs() : state.tech ? tabs() : null)
}
// Which parts are lit: by the walk-through, or by the piece of work under the pointer.
function light() {
  const key = state.hoverWork ?? state.work, group = key && works(null).find((item) => item.key === key), lit = new Set(state.walk !== null ? [P().path[state.walk]] : group ? group.parts : [])
  root.dataset.lit = state.walk !== null ? 'walk' : lit.size ? 'work' : ''
  for (const [name, node] of Object.entries(cards)) node.classList.toggle('lit', lit.has(name)); drawSpine()
  const hint = $('hint'), mains = Object.keys(cards), n = mains.filter((name) => lit.has(name)).length; if (hint && mains.length) hint.textContent = group ? `This work touched ${n} of ${mains.length} parts, lit on the map.` : 'Point at a piece of work to see where.'
  for (const node of document.querySelectorAll('[data-work]')) node.classList.toggle('on', Boolean(group) && node.dataset.work === group.key)
}

// ---------- actions
function dialog(title, ...kids) { const box = $('dialog'); box.replaceChildren(el('h2', {}, title), ...kids, button('Close', () => box.close())); box.showModal() }
const openChat = (target) => { const said = (result) => { if (result && result.opened) return; dialog((target && target.title) || 'Open chat', el('p', {}, (result && result.why) || 'That chat could not be opened from here.')) }; if (!HOST.openChat) return said({ opened: false, why: 'This version of Hermes Desktop cannot open a chat from the project map. Update Hermes Desktop.' }); Promise.resolve().then(() => HOST.openChat(target)).then(said, () => said({ opened: false, why: 'That chat could not be opened from here.' })) }
const showChat = (group) => openChat({ id: group.list[0] && group.list[0].from, profile: group.list[0] && group.list[0].chat_profile, title: group.chat })
const showTask = (group) => { if (!HOST.openTask) { dialog(state.tasks[group.key] ?? 'The task', el('p', {}, 'This version of Hermes Desktop cannot open a task from the project map.')); return } HOST.openTask(group) }
const form = (name, value, max, done, save, cancel) => { const input = el('input', { type: 'text', value, maxlength: max }); return el('form', { class: 'task-form', onsubmit: (event) => { event.preventDefault(); const text = input.value.trim(); if (text) save(text); else input.focus() } }, el('label', {}, name, input), el('div', {}, el('button', { type: 'submit', class: 'dockyard-button small primary' }, done), button('Cancel', cancel, 'small'))) }
function rename(part) { const box = $('dialog'); box.replaceChildren(el('h2', {}, 'Rename this part'), form('New name', nameOf(part), 40, 'Save name', (text) => { box.close(); if (!HOST.renamePart) { toast('This window cannot save a new name for this part.'); return } Promise.resolve().then(() => HOST.renamePart(part, text)).then((saved) => { if (saved && saved.names) P().names = saved.names; render(); toast('Renamed. Your name is kept, even when the map updates.') }, (failure) => { dialog('Rename this part', el('p', {}, (failure && failure.message) || 'The new name could not be saved just now.')) }) }, () => box.close())); box.showModal(); box.querySelector('input').select() }
let hide; const toast = (text) => { const node = $('toast'); node.textContent = text; node.hidden = false; clearTimeout(hide); hide = setTimeout(() => { node.hidden = true }, 4200) }

// ---------- walk through, and replay
function walk(n) { const on = n !== null && n >= 0 && n < P().path.length; if (state.walk === null) { if (on) go({ walk: n }) } else if (on) { amend({ walk: n }); drawRail(); light() } else history.back() }
let beat = 0
const slot = (node) => node.classList.contains('helper') || node.classList.contains('d-node') ? node.querySelector('.in') : node
// The replay goes moment by moment. A moment is a few changes in a row that touch at most four parts, so what glows can be named.
function moments(list) {
  const out = []
  for (const change of list) { const parts = Object.keys(change.parts).filter(isMain), now = out.at(-1), joined = new Set([...(now?.parts ?? []), ...parts]); if (now && now.list.length < 8 && joined.size <= 4) { now.list.push(change); now.parts = joined } else out.push({ list: [change], parts: new Set(parts) }) }
  return out.filter((moment) => moment.parts.size)
}
function startReplay() {
  const steps = moments(changesIn(null).slice().reverse()); if (!steps.length) return
  Object.assign(state, { walk: null, work: null, open: null, form: null, replay: { n: 0 } }); light(); drawRail(); $('stage').classList.add('replaying')
  const pace = Math.max(300, Math.min(900, 10000 / steps.length)), count = {}
  const tick = () => {
    if (!state.replay) return
    const now = steps[state.replay.n]; if (!now) { beat = setTimeout(() => { stopReplay(); drawRail() }, 900); return }
    for (const [name, node] of Object.entries(cards)) {
      const n = now.list.filter((change) => change.parts[name]).length; node.classList.toggle('hot', n > 0); if (!n) continue
      count[name] = (count[name] ?? 0) + n
      if (typeof SVGElement !== 'undefined' && node instanceof SVGElement) {
        let badge = node.querySelector('.r8-count')
        if (!badge) { badge = svg('text', { class: 'r8-count note', x: 0, y: -64, 'text-anchor': 'middle' }); node.append(badge) }
        badge.textContent = `${count[name]} so far`
      } else { node.querySelector('.mark')?.remove(); slot(node).append(el('span', { class: 'mark' }, el('span', { class: 'count' }, `${count[name]} so far`))) }
    }
    const at = now.list.at(-1).ts * 1000, names = [...now.parts].map(nameOf)
    $('caption').replaceChildren(el('b', {}, `${day(at)} ${clock(at)}`), ` ${names.join(', ').replace(/, ([^,]*)$/, ' and $1')}`); $('head').style.width = `${(state.replay.n + 1) / steps.length * 100}%`
    state.replay.n += 1; beat = setTimeout(tick, pace)
  }
  for (const node of Object.values(cards)) node.querySelector('.mark')?.remove()
  beat = setTimeout(tick, 450)
}
function stopReplay() {
  if (!state.replay) return
  clearTimeout(beat); state.replay = null; $('stage').classList.remove('replaying')
  for (const [name, node] of Object.entries(cards)) {
    node.classList.remove('hot'); node.querySelector('.mark')?.remove(); node.querySelector('.r8-count')?.remove()
    if (!(typeof SVGElement !== 'undefined' && node instanceof SVGElement)) slot(node).append(mark(name))
  }
  drawSpine()
}

// ---------- the head of the work list: what changed, the walk-through, or the replay
const range = () => el('div', { class: 'seg', role: 'group', 'aria-label': 'Show changes from' }, [[1, 'Today'], [7, '7 days'], [30, '30 days']].map(([days, text]) => el('button', { type: 'button', 'aria-pressed': String(days === state.days), onclick: () => setDays(days) }, text)))
function head(list, minor) {
  const p = P(), all = changesIn(null), mains = p.parts.filter((part) => part.main), touched = mains.filter((part) => changesIn(part.name).length).length, name = state.part
  if (state.walk !== null) { const step = p.path[state.walk], end = state.walk === p.path.length - 1; return el('header', { class: 'walking' }, el('p', { class: 'caption', 'aria-live': 'polite' }, el('b', {}, `${state.walk + 1} of ${p.path.length}. ${nameOf(step)}. `), whatOf(step)),
    el('div', { class: 'acts' }, el('button', { type: 'button', class: 'dockyard-button', disabled: state.walk === 0, onclick: () => walk(state.walk - 1) }, 'Back'), button(end ? 'Finish' : 'Next', () => walk(end ? null : state.walk + 1), 'primary'), end ? null : button('Stop', () => walk(null)))) }
  if (state.replay) return el('header', { class: 'replay' }, el('div', {}, el('h2', {}, `Replaying ${{ 1: 'today', 7: 'the last 7 days', 30: 'the last 30 days' }[state.days]}`), el('p', { class: 'caption', id: 'caption' }, 'Starting')), el('div', { class: 'acts' }, button([icon('square'), 'Stop'], () => { stopReplay(); drawRail() })), el('div', { class: 'track', 'aria-hidden': 'true' }, el('i', { id: 'head' })))
  return el('header', {}, el('div', {}, el('h2', {}, name ? `Work that touched ${nameOf(name)}` : 'Latest work'),
      el('p', {}, name ? list.length ? '' : `Nothing ${span()}. ` : all.length ? [`${touched} of ${mains.length} parts changed ${span()}. `, minor && !state.minor ? link(`${plural(minor, 'more piece')} of work changed only tests and documents`, () => { state.minor = true; drawRail() }) : el('span', { id: 'hint' }, 'Point at a piece of work to see where.')] : `Nothing changed ${span()}. `, !list.length && state.days < 30 ? link('Look at the last 30 days', () => setDays(30)) : null)),
    el('div', { class: 'acts' }, name || !all.length ? null : button([icon('play'), `Replay ${{ 1: 'today', 7: 'the week', 30: 'the month' }[state.days]}`], startReplay), range()))
}
function setDays(days) { stopReplay(); Object.assign(state, { days, open: null, work: null, minor: false, form: null }); redraw() }

// ---------- the work underneath
function drawRail() { if (!$('rail')) return; const x = $('rail').querySelector('.works')?.scrollLeft ?? 0; $('rail').replaceWith(rail()); const list = $('rail').querySelector('.works'); if (list) list.scrollLeft = x }
function rail() {
  const all = works(state.part), name = state.part, major = name ? all : all.filter((group) => group.parts.some(isMain)), minor = all.length - major.length, list = state.minor ? all : major
  const last = latest(), newest = last && lastOf(last), open = (group) => state.open === group.key, isNewest = (group) => Boolean(newest) && group.list.includes(newest)
  const chips = (group) => { const all = group.parts.filter((other) => isMain(other) && other !== name).sort((a, b) => isNewest(group) ? (b === last) - (a === last) : 0), show = open(group) || state.more === group.key ? all : all.slice(0, 3); return all.length ? el('div', { class: 'chips' }, show.map((other) => el('button', { type: 'button', class: `chip${other === last && isNewest(group) ? ' last' : ''}`, 'data-z': zoneOf(other), onclick: () => pick(other) }, icon(iconOf(other)), nameOf(other), other === last && isNewest(group) ? ', touched last' : '')), all.length > show.length ? link(`${all.length - show.length} more`, () => { state.more = group.key; drawRail() }) : null) : null }
  const item = (group) => { const n = group.parts.filter(isMain).length, over = (on) => () => { state.hoverWork = on ? group.key : null; if (!state.part && !state.replay && state.walk === null) light() }
    return el('li', { class: `work${open(group) ? ' open' : ''}${isNewest(group) && !name ? ' newest' : ''}`, 'data-work': group.key, onmouseenter: over(true), onmouseleave: over(false) }, el('h3', {}, saysOf(group)), el('p', { class: 'meta' }, el('span', {}, `${when(group)} · ${group.known ? group.who : state.tech ? 'not linked to a chat' : 'no chat'}`), link(open(group) ? 'Hide changes' : plural(group.list.length, unit()), () => { const was = open(group); state.open = was ? null : group.key; state.work = was || state.part ? null : group.key; drawRail(); light() }, { 'aria-expanded': String(open(group)) })), n ? chips(group) : el('p', { class: 'chips' }, el('span', {}, 'Only tests and documents')),
      state.tasks[group.key] ? el('p', { class: 'is' }, el('em', {}, 'Task'), state.tasks[group.key]) : null,
      state.form === group.key ? form('Task name', saysOf(group), 140, 'Make task', (text) => { state.form = null; const made = HOST.makeTask ? HOST.makeTask(group, text) : null; Promise.resolve(made).then((task) => { if (task && task.id) { state.tasks[group.key] = task.title || task.id; drawRail(); toast('A task is waiting on the board, for a person to pick up.') } else { drawRail(); toast('The task could not be made just now.') } }, () => { drawRail(); toast('The task could not be made just now.') }) }, () => { state.form = null; drawRail() })
        : [open(group) ? [el('p', { class: 'is' }, group.known ? `From the chat "${group.chat ?? 'Untitled'}"` : 'Not linked to a chat.'), el('ul', { class: 'did', tabindex: '0', 'aria-label': 'Changes' }, group.list.map((change) => el('li', { 'data-change': change.id }, state.tech ? link(cap(change.what), () => go({ change: change.id }), { title: 'See before and after' }) : cap(change.what))))] : null,
          el('div', { class: 'acts' }, group.known ? button('Open chat', () => showChat(group), 'small') : null, state.tasks[group.key] ? button('Open task', () => showTask(group), 'small') : button('Make a task', () => { state.form = group.key; drawRail(); document.querySelector('.rail .task-form input').select() }, 'small'))]) }
  return el('section', { class: `rail${state.replay ? ' waiting' : ''}`, id: 'rail', 'aria-label': 'Work' }, head(list, minor),
    list.length ? el('ul', { class: 'works', tabindex: list.length > 4 ? '0' : null, 'aria-label': 'Pieces of work', style: `--c:${Math.min(4, Math.max(3, list.length))}` }, list.map(item)) : null)
}

// ---------- the page
function render({ intro = false } = {}) {
  stopReplay(); if (state.tech && state.layer !== 'code' && !has(state.layer)) state.layer = 'code'
  const p = P(), map = $('map'), read = reading(), layer = state.tech && !read, alone = read || (layer && state.layer !== 'parts')
  if (state.tech) codeOf()
  map.replaceChildren(el('div', { class: `stage${read ? ' reading' : ''}${alone ? ' alone' : ''}`, id: 'stage' }, trail(), read ? el('div', { class: 'reader' }, reader()) : el('div', { class: 'board', id: 'board' }, layer ? [viewHead(), el('div', { class: `whole layer v-${state.layer}`, id: 'whole' }, view())] : lensMapView())), ...(alone ? [] : [rail()]))
  cards = Object.fromEntries([...document.querySelectorAll('#whole .card, #whole .d-node[data-part], #whole .lens-node[data-part]')].map((node) => [node.dataset.part, node])); if (state.tech) settleView()
  $('title').textContent = p.label; $('story').textContent = state.tech ? summary() : p.story; $('project').value = state.project; root.dataset.view = state.tech ? 'technical' : 'simple'; $('walk').hidden = state.tech
  for (const node of document.querySelectorAll('[data-mode]')) node.setAttribute('aria-pressed', String((node.dataset.mode === 'technical') === state.tech))
  const sb = $('star')
  if (sb) {
    sb.hidden = state.tech
    paintStar(sb, 'simple')
  }
  document.querySelector('.sibs [aria-current]')?.scrollIntoView({ block: 'nearest' }); light(); if (read) follow()
  if (intro && !calm.matches) { map.classList.add('enter'); [...p.path, ...Object.keys(cards).filter((name) => !p.path.includes(name))].forEach((name, n) => cards[name]?.style.setProperty('--i', n)); setTimeout(() => map.classList.remove('enter'), 1500) }
}
$('project').append(...DATA.projects.map((project, n) => el('option', { value: n }, project.label)))
$('project').addEventListener('change', (event) => { const project = Number(event.target.value), layer = state.tech ? state.layer : 'code'; state.project = project; go({ project, layer: layer !== 'code' && has(layer) ? layer : 'code' }) })
for (const node of document.querySelectorAll('[data-mode]')) node.addEventListener('click', () => { const tech = node.dataset.mode === 'technical', part = partOf(state.part)?.main ? state.part : null; if (tech !== state.tech) go({ tech, part }) })
$('theme').addEventListener('change', (event) => { const [id, mode, art] = event.target.value.split('|'); root.dataset.dyTheme = id; root.dataset.theme = mode; if (art) root.dataset.dyArt = 'true'; else delete root.dataset.dyArt })
$('font').addEventListener('change', (event) => { if (event.target.value) root.dataset.dyFont = event.target.value; else delete root.dataset.dyFont; redraw() })
$('walk').addEventListener('click', () => walk(0))
$('big').addEventListener('click', () => { const on = !root.classList.contains('big'); root.classList.toggle('big', on); $('big').lastChild.textContent = on ? 'Back to the app' : 'Full screen'; redraw() })
$('star').addEventListener('click', () => toggleStar('simple'))
const atlasKeys = (event) => {
  if ($('dialog').open || event.target.matches('input, select')) return
  if (state.walk !== null && event.key === 'ArrowRight') walk(state.walk + 1)
  else if (state.walk !== null && event.key === 'ArrowLeft') walk(Math.max(0, state.walk - 1))
  else if (event.key === 'Escape') { if (state.pick) choose(null); else if (state.replay) { stopReplay(); drawRail() } else if (state.walk !== null) walk(null); else if (deep() || (state.tech && state.layer !== 'code')) stepNo ? history.back() : go({}); else if (state.open) { Object.assign(state, { open: null, work: null }); drawRail(); light() } else if (root.classList.contains('big')) $('big').click() }
}
document.addEventListener('keydown', atlasKeys); HOST.onUnmount(() => document.removeEventListener('keydown', atlasKeys));
let settle; const atlasRo = new ResizeObserver(() => { clearTimeout(settle); settle = setTimeout(() => { drawSpine(); fit(); if ($('around')) { $('board').style.minHeight = ''; $('board').style.minHeight = `${Math.ceil($('around').scrollHeight)}px`; drawJoins() } }, 80) }); atlasRo.observe($('map')); HOST.onUnmount(() => { atlasRo.disconnect(); clearTimeout(settle) })
document.fonts.ready.then(() => {
  if (history.state?.place && history.state.mapId === P().id) { stepNo = history.state.stepNo; Object.assign(state, blank(), history.state.place); visited = saved?.visited ?? []; tall = saved?.tall ?? [] } else Object.assign(state, placeFrom(location.hash))
  visited[stepNo] = nameHere(); history.replaceState(historyState(), '', address()); remember(); render({ intro: !deep() }); scrollTo(0, tall[stepNo] ?? 0); aim()
})
const atlasResize = () => { const now = `${canSplit()}${roomy()}`; if (reading() && wide !== now) { wide = now; redraw() } };
addEventListener('resize', atlasResize); HOST.onUnmount(() => removeEventListener('resize', atlasResize));
loadFavourites()

}
