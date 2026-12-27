// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
//
// Two versions of one planning board put together (27/12/2026).
//
// A save is refused when the board was saved by somebody else meanwhile. The
// screen used to answer that by showing their version, and what you had added
// was gone. Now both sets of changes end up on one board. `base` is the saved
// board your edits started from, `mine` what is on your screen, `theirs` the
// board as it is saved now.
//
//   - What only one side added, rewrote, moved or removed is taken over.
//   - A card both sides rewrote is there twice (`clash.twice`): theirs keeps
//     its place, its id and so its links; yours stands next to it.
//   - A card one side removed and the other rewrote, or linked something new
//     to, stays (`clash.kept`).
//
// Without a clash nobody has to choose, so the result can be saved as it is.
const PLACE = ['x', 'y', 'width', 'height']
const SAID = ['kind', 'content', 'tags', 'evidence_ref', 'work_ref', 'colour']
const LINK = ['source', 'target', 'meaning']

// Neither the order of a card's fields nor an empty one is a change: the
// server and the details panel write them differently.
const empty = (value) => value === null || value === undefined || value === '' || (Array.isArray(value) && !value.length)
const plain = (value) => {
  if (Array.isArray(value)) return value.map(plain)
  if (!value || typeof value !== 'object') return value
  return Object.fromEntries(Object.keys(value).sort().filter((key) => !empty(value[key])).map((key) => [key, plain(value[key])]))
}
const pick = (row, keys) => Object.fromEntries(keys.map((key) => [key, row[key]]))
const same = (a, b, keys) => JSON.stringify(plain(pick(a, keys))) === JSON.stringify(plain(pick(b, keys)))
const byId = (rows) => new Map((rows ?? []).map((row) => [row.id, row]))
const covers = (a, b) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height

// The nearest free spot around a card, to its right first.
function beside(card, others) {
  for (let ring = 1; ring <= 8; ring += 1) {
    for (const [right, down] of [[1, 0], [0, 1], [-1, 0], [0, -1]]) {
      const spot = { ...card, x: card.x + right * ring * (card.width + 24), y: card.y + down * ring * (card.height + 24) }
      if (spot.x >= 0 && spot.y >= 0 && !others.some((other) => covers(spot, other))) return spot
    }
  }
  return { ...card, x: card.x + 28, y: card.y + 28 }
}

/** Whether two boards hold the same cards, in the same places, with the same links. */
export function sameBoard(a, b) {
  const rows = (one, two, keys) => {
    const other = byId(two)
    return (one ?? []).length === (two ?? []).length && (one ?? []).every((row) => other.has(row.id) && same(row, other.get(row.id), keys))
  }
  return rows(a.objects, b.objects, [...PLACE, ...SAID]) && rows(a.connectors, b.connectors, LINK)
}

/** Put my changes and theirs together. `newId` names the second version of a card. */
export function mergeBoards(base, mine, theirs, newId) {
  const was = byId(base.objects); const have = byId(mine.objects); const now = byId(theirs.objects)
  const wasLink = byId(base.connectors); const haveLink = byId(mine.connectors); const nowLink = byId(theirs.connectors)
  const newEnds = (links) => new Set((links ?? []).filter((link) => !wasLink.has(link.id)).flatMap((link) => [link.source, link.target]))
  const linkedByMe = newEnds(mine.connectors); const linkedByThem = newEnds(theirs.connectors)
  const clash = { twice: [], kept: [] }
  const objects = []
  const second = []
  for (const their of theirs.objects ?? []) {
    const before = was.get(their.id); const my = have.get(their.id)
    if (!my) {
      if (before) {
        // I removed it, so it goes, unless they did something with it meanwhile.
        if (same(their, before, SAID) && !linkedByThem.has(their.id)) continue
        clash.kept.push(their.id)
      }
      objects.push(their)
      continue
    }
    const place = pick(before && same(my, before, PLACE) ? their : my, PLACE)
    const mineSaid = !before || !same(my, before, SAID)
    const theySaid = !before || !same(their, before, SAID)
    if (mineSaid && theySaid && !same(my, their, SAID)) {
      objects.push({ ...their, ...place })
      second.push({ ...my, ...place, id: newId(my.id) })
      clash.twice.push(their.id)
    } else objects.push({ ...(mineSaid ? my : their), ...place })
  }
  for (const my of mine.objects ?? []) {
    if (now.has(my.id)) continue
    const before = was.get(my.id)
    if (before) {
      // They removed it, so it goes, unless I did something with it meanwhile.
      if (same(my, before, SAID) && !linkedByMe.has(my.id)) continue
      clash.kept.push(my.id)
    }
    objects.push(my)
  }
  for (const card of second) objects.push(beside(card, objects))

  const links = []
  for (const their of theirs.connectors ?? []) {
    const before = wasLink.get(their.id); const my = haveLink.get(their.id)
    // I removed the link itself; one that went with a card comes back with it.
    if (before && !my && have.has(their.source) && have.has(their.target) && same(their, before, LINK)) continue
    links.push(my && before && !same(my, before, LINK) ? my : their)
  }
  for (const my of mine.connectors ?? []) {
    if (nowLink.has(my.id)) continue
    const before = wasLink.get(my.id)
    if (before && now.has(my.source) && now.has(my.target) && same(my, before, LINK)) continue
    links.push(my)
  }
  // The server takes a link once, and only between cards that are there.
  const ids = new Set(objects.map((row) => row.id)); const seen = new Set()
  const connectors = links.filter((link) => {
    const key = JSON.stringify(LINK.map((name) => link[name]))
    if (seen.has(key) || !ids.has(link.source) || !ids.has(link.target)) return false
    seen.add(key)
    return true
  })
  return { objects, connectors, clash }
}
