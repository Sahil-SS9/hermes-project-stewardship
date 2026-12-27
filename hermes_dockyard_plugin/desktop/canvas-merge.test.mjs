// Two people edit one planning board (27/12/2026). A refused save used to put
// the other person's version on screen and drop yours. mergeBoards puts both
// sets of changes together; only a card both of you rewrote needs a choice.
import { test } from 'node:test'
import assert from 'node:assert/strict'

const { mergeBoards, sameBoard } = await import('./src/project/canvas-merge.js')

const card = (id, text, more = {}) => ({ id, kind: 'note', content: { text }, x: 0, y: 0, width: 240, height: 140, tags: [], evidence_ref: null, work_ref: null, colour: null, ...more })
const link = (id, source, target, meaning = 'supports') => ({ id, source, target, meaning })
const board = (objects, connectors = []) => ({ objects, connectors })
const BASE = board([card('a', 'A'), card('b', 'B', { x: 300 }), card('c', 'C', { x: 600 })], [link('ab', 'a', 'b'), link('bc', 'b', 'c')])
const change = (edit) => { const copy = structuredClone(BASE); edit(copy, (id) => copy.objects.find((row) => row.id === id)); return copy }
const without = (copy, id) => { copy.objects = copy.objects.filter((row) => row.id !== id); copy.connectors = copy.connectors.filter((row) => row.source !== id && row.target !== id) }
let made = 0
const merge = (mine, theirs, base = BASE) => { made = 0; return mergeBoards(base, mine, theirs, (id) => { made += 1; return `${id}-mine-${made}` }) }
const texts = (result) => Object.fromEntries(result.objects.map((row) => [row.id, row.content.text]))
const linkIds = (result) => result.connectors.map((row) => row.id).sort()
const NO_CLASH = { twice: [], kept: [] }

test('what each side added, rewrote, moved or removed is all there, and nobody has to choose', () => {
  const mine = change((copy, of) => { copy.objects.push(card('m', 'Mine')); of('a').content.text = 'A by me'; of('b').x = 900; copy.connectors.push(link('ma', 'm', 'a')) })
  const theirs = change((copy, of) => { copy.objects.push(card('t', 'Theirs')); of('b').content.text = 'B by them'; without(copy, 'c'); copy.connectors.push(link('ta', 't', 'a')) })
  const result = merge(mine, theirs)
  assert.deepEqual(texts(result), { a: 'A by me', b: 'B by them', t: 'Theirs', m: 'Mine' })
  assert.equal(result.objects.find((row) => row.id === 'b').x, 900, 'moved by me, rewritten by them: both')
  assert.deepEqual(linkIds(result), ['ab', 'ma', 'ta'])
  assert.deepEqual(result.clash, NO_CLASH)
})

test('a card both rewrote is there twice: theirs keeps its id, place and links, mine stands next to it on a free spot', () => {
  const mine = change((_copy, of) => { of('a').content.text = 'A by me' })
  const theirs = change((_copy, of) => { of('a').content.text = 'A by them' })
  const result = merge(mine, theirs)
  assert.deepEqual(texts(result), { a: 'A by them', b: 'B', c: 'C', 'a-mine-1': 'A by me' })
  assert.deepEqual(result.clash, { twice: ['a'], kept: [] })
  assert.deepEqual(linkIds(result), ['ab', 'bc'])
  const at = (id) => result.objects.find((row) => row.id === id)
  assert.deepEqual([at('a').x, at('a').y], [0, 0])
  const copy = at('a-mine-1')
  for (const other of result.objects.filter((row) => row !== copy)) {
    assert.ok(copy.x >= other.x + other.width || other.x >= copy.x + copy.width || copy.y >= other.y + other.height || other.y >= copy.y + copy.height, `it covers ${other.id}`)
  }
})

test('the same change by both is one change, and two moves are not a clash', () => {
  const both = change((_copy, of) => { of('a').content.text = 'Agreed' })
  assert.deepEqual(merge(both, structuredClone(both)).clash, NO_CLASH)
  assert.equal(merge(both, structuredClone(both)).objects.length, 3)
  const moved = merge(change((_copy, of) => { of('a').x = 50 }), change((_copy, of) => { of('a').x = 70 }))
  assert.equal(moved.objects.find((row) => row.id === 'a').x, 50, 'where I put it')
  assert.deepEqual(moved.clash, NO_CLASH)
})

test('a card one side removed goes, unless the other rewrote it or linked something new to it', () => {
  const gone = (copy) => without(copy, 'c')
  const rewritten = (_copy, of) => { of('c').content.text = 'C, still needed' }
  const linked = (copy) => { copy.objects.push(card('n', 'New')); copy.connectors.push(link('nc', 'n', 'c')) }
  assert.deepEqual(Object.keys(texts(merge(change(gone), BASE))), ['a', 'b'])
  assert.deepEqual(Object.keys(texts(merge(BASE, change(gone)))), ['a', 'b'])
  for (const [mine, theirs] of [[gone, rewritten], [rewritten, gone]]) {
    const result = merge(change(mine), change(theirs))
    assert.equal(texts(result).c, 'C, still needed')
    assert.deepEqual(result.clash, { twice: [], kept: ['c'] })
    assert.ok(linkIds(result).includes('bc'), 'it keeps its links')
  }
  for (const [mine, theirs] of [[gone, linked], [linked, gone]]) {
    const result = merge(change(mine), change(theirs))
    assert.equal(texts(result).c, 'C')
    assert.deepEqual(result.clash, { twice: [], kept: ['c'] })
    assert.ok(linkIds(result).includes('nc'), 'the new link is not lost')
  }
})

test('links: removed by either side is gone, changed by one is changed, the same new link by both is there once', () => {
  const cut = (copy) => { copy.connectors = copy.connectors.filter((row) => row.id !== 'ab') }
  assert.deepEqual(linkIds(merge(change(cut), BASE)), ['bc'])
  assert.deepEqual(linkIds(merge(BASE, change(cut))), ['bc'])
  const meaning = (value) => (copy) => { copy.connectors.find((row) => row.id === 'ab').meaning = value }
  assert.equal(merge(change(meaning('contradicts')), BASE).connectors.find((row) => row.id === 'ab').meaning, 'contradicts')
  assert.equal(merge(BASE, change(meaning('contradicts'))).connectors.find((row) => row.id === 'ab').meaning, 'contradicts')
  const result = merge(change((copy) => copy.connectors.push(link('mine', 'a', 'c'))), change((copy) => copy.connectors.push(link('theirs', 'a', 'c'))))
  assert.deepEqual(linkIds(result), ['ab', 'bc', 'theirs'], 'the server refuses the same link twice')
})

test('field order and empty fields are not changes', () => {
  const mine = change((copy, of) => { of('a').content = { links: [], text: 'A', owner: '' }; of('a').tags = [] })
  const theirs = change((_copy, of) => { of('a').content.text = 'A by them'; delete of('a').colour })
  const result = merge(mine, theirs)
  assert.equal(texts(result).a, 'A by them')
  assert.deepEqual(result.clash, NO_CLASH)
  assert.ok(sameBoard(mine, BASE))
  assert.ok(!sameBoard(theirs, BASE))
  assert.ok(!sameBoard(change((copy) => copy.connectors.pop()), BASE))
})

test('the boards it reads are left as they were', () => {
  const mine = change((_copy, of) => { of('a').content.text = 'A by me' }); const theirs = change((_copy, of) => { of('a').content.text = 'A by them' })
  const before = JSON.stringify([BASE, mine, theirs])
  merge(mine, theirs)
  assert.equal(JSON.stringify([BASE, mine, theirs]), before)
})
