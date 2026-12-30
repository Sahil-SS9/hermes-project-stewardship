// Round 8 parity inside the plugin: classic canvas drawings and the new C Lens, B Layers and A Trail
// screens all draw everything from the backend, nothing overlaps or leaves its frame, every proof stands
// in the project's own file at the line it names, every box answers a click or Enter, previews are whole,
// the words reach 4.5 to 1 in both themes, no window scrolls sideways, and Back returns exactly.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { buildDesktopBundle, chromium } from './planning-canvas-test-bundle.mjs';
import { pickProject } from './test-support/project-scope.mjs';
import { buildFixture, startAtlasHost } from './test-support/atlas-fixture.mjs';

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const attr = (v) => String(v).replace(/\\/g, '\\\\').replace(/"/g, '\\"');
const TABS = { context: 'Context', blocks: 'Containers', parts: 'Components', links: 'Matrix',
  concept: 'Conceptual', logical: 'Logical', physical: 'Physical', dataflow: 'Data flow', flows: 'Sequence',
  states: 'States', events: 'Events', api: 'API and data', calls: 'Endpoints', runs: 'Deployment',
  build: 'Pipeline', libs: 'Libraries', docs: 'Documents' };
const GROUP = { context: 'Structure', blocks: 'Structure', parts: 'Structure', links: 'Structure',
  concept: 'Data', logical: 'Data', physical: 'Data', dataflow: 'Data', flows: 'Behaviour', states: 'Behaviour',
  events: 'Behaviour', api: 'APIs', calls: 'APIs', runs: 'Delivery', build: 'Delivery', libs: 'Delivery', docs: 'Documents' };

// Classic canvas: every box and word inside its box, nothing covered, lines joined and clear of boxes/titles.
const faultsOf = (page, graph) => page.evaluate((d) => {
  const out = [];
  const world = document.querySelector('#world');
  if (!world) return ['nothing is drawn'];
  if (!d) return ['no drawing to compare'];
  const o = world.getBoundingClientRect(), k = o.width / d.w;
  const at = (n) => { const r = n.getBoundingClientRect(); return { l: (r.left - o.left) / k, t: (r.top - o.top) / k, r: (r.right - o.left) / k, b: (r.bottom - o.top) / k }; };
  const hits = (a, b, m = 1) => a.l < b.r - m && b.l < a.r - m && a.t < b.b - m && b.t < a.b - m;
  const nodes = [...world.querySelectorAll('.d-node')], says = [...world.querySelectorAll('.d-say')];
  const titles = [...world.querySelectorAll('.d-title, .d-frame > button')];
  const name = (n) => n.textContent.trim().replace(/\s+/g, ' ').slice(0, 34);
  if (nodes.length !== d.nodes.length) out.push(`${nodes.length} of ${d.nodes.length} boxes drawn`);
  if (world.querySelectorAll('.d-wire').length !== d.edges.length) out.push(`${world.querySelectorAll('.d-wire').length} of ${d.edges.length} lines drawn`);
  for (const n of [...nodes, ...says]) {
    if (n.classList.contains('k-start')) continue;
    const r = at(n);
    for (const child of n.querySelectorAll('strong, small, i, .d-key, .d-col > span, .d-steps > span')) {
      if (!child.getClientRects().length || !child.textContent.trim()) continue;
      const q = at(child);
      if (q.r > r.r + 1 || q.b > r.b + 1 || q.l < r.l - 1 || q.t < r.t - 1) { out.push(`"${name(child)}" leaves its box "${name(n)}"`); break; }
    }
    if (n.scrollWidth > n.clientWidth + 2) out.push(`"${name(n)}" is ${n.scrollWidth - n.clientWidth} too wide`);
  }
  const boxes = nodes.map((n) => [n, at(n)]), words = says.map((n) => [n, at(n)]), heads = titles.map((n) => [n, at(n)]);
  boxes.forEach(([a, r], i) => boxes.slice(i + 1).forEach(([b, q]) => hits(r, q) && out.push(`box "${name(a)}" covers box "${name(b)}"`)));
  words.forEach(([a, r], i) => {
    words.slice(i + 1).forEach(([b, q]) => hits(r, q) && out.push(`words "${name(a)}" cover "${name(b)}"`));
    boxes.forEach(([b, q]) => hits(r, q, 2) && out.push(`words "${name(a)}" cover box "${name(b)}"`));
    heads.forEach(([b, q]) => hits(r, q, 2) && out.push(`words "${name(a)}" cover title "${name(b)}"`));
  });
  heads.forEach(([a, r]) => boxes.forEach(([b, q]) => hits(r, q, 2) && out.push(`title "${name(a)}" covers box "${name(b)}"`)));
  const rect = new Map(d.nodes.map((n) => [n.id, { l: n.x, t: n.y, r: n.x + n.w, b: n.y + n.h }]));
  for (const f of d.frames) rect.set(`frame:${f.id}`, { l: f.x, t: f.y, r: f.x + f.w, b: f.y + f.h });
  const touches = (p, r) => r && p[0] > r.l - 4 && p[0] < r.r + 4 && p[1] > r.t - 4 && p[1] < r.b + 4 && Math.min(Math.abs(p[0] - r.l), Math.abs(p[0] - r.r), Math.abs(p[1] - r.t), Math.abs(p[1] - r.b)) < 5;
  for (const e of d.edges) {
    if (e.trunk) continue;
    if (!touches(e.pts[0], rect.get(e.a)) || !touches(e.pts.at(-1), rect.get(e.b))) out.push(`the line ${e.a} to ${e.b} hangs loose`);
    if (e.curve) continue;
    e.pts.slice(1).forEach((q, i) => {
      const p = e.pts[i], s = { l: Math.min(p[0], q[0]), r: Math.max(p[0], q[0]), t: Math.min(p[1], q[1]), b: Math.max(p[1], q[1]) };
      for (const n of d.nodes) if (n.id !== e.a && n.id !== e.b && s.l < n.x + n.w - 2 && s.r > n.x + 2 && s.t < n.y + n.h - 2 && s.b > n.y + 2) out.push(`the line ${e.a} to ${e.b} goes through ${n.id}`);
      for (const [h, r] of heads) if (h.classList.contains('d-title') && s.l < r.r - 2 && s.r > r.l + 2 && s.t < r.b - 2 && s.b > r.t + 2) out.push(`the line ${e.a} to ${e.b} runs under "${name(h)}"`);
    });
  }
  const sideways = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  if (sideways) out.push(`the page scrolls sideways by ${sideways}`);
  return [...new Set(out)].slice(0, 7);
}, graph);

// C Lens: every visible component drawn once, each card inside the drawing, titles inside their pill,
// no two cards overlap, every visible link drawn.
const lensFaults = (page, graph, shown) => page.evaluate(({ d, shown }) => {
  const out = [];
  const svgEl = document.querySelector('.r8-stage.lens svg.r8-lens');
  if (!svgEl) return ['no lens drawing'];
  const expected = d.nodes.filter((n) => (shown === null ? !n.hidden : shown));
  const inv = svgEl.getScreenCTM().inverse(), vb = svgEl.viewBox.baseVal;
  const box = (el) => { const r = el.getBoundingClientRect(), a = new DOMPoint(r.left, r.top).matrixTransform(inv), b = new DOMPoint(r.right, r.bottom).matrixTransform(inv); return { l: a.x, t: a.y, r: b.x, b: b.y }; };
  const nodes = [...svgEl.querySelectorAll('.lens-node')];
  if (nodes.length !== expected.length) out.push(`${nodes.length} of ${expected.length} components drawn`);
  const rects = [];
  for (const g of nodes) {
    const r = box(g); rects.push([g.dataset.node, r]);
    if (r.l < -2 || r.t < -2 || r.r > vb.width + 2 || r.b > vb.height + 2) out.push(`${g.dataset.node} leaves the drawing`);
    for (const t of g.querySelectorAll('text')) {
      const b = box(t);
      if (b.l < -2 || b.t < -2 || b.r > vb.width + 2 || b.b > vb.height + 2) out.push(`text in ${g.dataset.node} leaves the drawing`);
      if (t.getBBox().width > 172) out.push(`title "${t.textContent}" in ${g.dataset.node} is too wide`);
    }
  }
  rects.forEach(([a, r], i) => rects.slice(i + 1).forEach(([b, q]) => {
    if (r.l < q.r - 4 && q.l < r.r - 4 && r.t < q.b - 4 && q.t < r.b - 4) out.push(`component ${a} overlaps ${b}`);
  }));
  const vis = new Set(expected.map((n) => n.id));
  const wantEdges = d.edges.filter((e) => vis.has(e.a) && vis.has(e.b));
  if (svgEl.querySelectorAll('.r8-road').length !== wantEdges.length) out.push(`${svgEl.querySelectorAll('.r8-road').length} of ${wantEdges.length} links drawn`);
  for (const e of wantEdges) {
    const path = svgEl.querySelector(`.r8-road[data-e="${CSS.escape(e.id)}"]`);
    if (!path || !path.getAttribute('d')) out.push(`link ${e.id} missing`);
  }
  const sideways = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  if (sideways) out.push(`the page scrolls sideways by ${sideways}`);
  return [...new Set(out)].slice(0, 8);
}, { d: graph, shown });

// B Layers: every service and storage card inside the drawing, no overlaps, every arrow drawn, labels fit.
const layersFaults = (page, graph) => page.evaluate((d) => {
  const out = [];
  const svgEl = document.querySelector('.r8-stage.layers svg.r8-layers');
  if (!svgEl) return ['no layers drawing'];
  const inv = svgEl.getScreenCTM().inverse(), vb = svgEl.viewBox.baseVal;
  const box = (el) => { const r = el.getBoundingClientRect(), a = new DOMPoint(r.left, r.top).matrixTransform(inv), b = new DOMPoint(r.right, r.bottom).matrixTransform(inv); return { l: a.x, t: a.y, r: b.x, b: b.y }; };
  const nodes = [...svgEl.querySelectorAll('.layer-node')];
  if (nodes.length !== d.nodes.length) out.push(`${nodes.length} of ${d.nodes.length} cards drawn`);
  if (svgEl.querySelectorAll('.r8-road').length !== d.edges.length) out.push(`${svgEl.querySelectorAll('.r8-road').length} of ${d.edges.length} arrows drawn`);
  const rects = [];
  for (const g of nodes) {
    const r = box(g); rects.push([g.dataset.node, r]);
    if (r.l < -2 || r.t < -2 || r.r > vb.width + 2 || r.b > vb.height + 2) out.push(`${g.dataset.node} leaves the drawing`);
    for (const t of g.querySelectorAll('text')) {
      const b = box(t);
      if (b.l < -2 || b.t < -2 || b.r > vb.width + 2 || b.b > vb.height + 2) out.push(`text in ${g.dataset.node} leaves the drawing`);
      if (t.getBBox().width > 184) out.push(`text "${t.textContent}" in ${g.dataset.node} is too wide`);
    }
  }
  rects.forEach(([a, r], i) => rects.slice(i + 1).forEach(([b, q]) => {
    if (r.l < q.r - 4 && q.l < r.r - 4 && r.t < q.b - 4 && q.t < r.b - 4) out.push(`card ${a} overlaps ${b}`);
  }));
  for (const t of [...svgEl.querySelectorAll('text')].filter((x) => !x.closest('.layer-node'))) {
    const b = box(t);
    if (b.l < -2 || b.t < -2 || b.r > vb.width + 2 || b.b > vb.height + 2) out.push(`label "${t.textContent}" leaves the drawing`);
  }
  const sideways = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  if (sideways) out.push(`the page scrolls sideways by ${sideways}`);
  return [...new Set(out)].slice(0, 8);
}, graph);

// A Trail: every job card inside the drawing, no overlaps, text inside its card, every needs arrow drawn.
const trailFaults = (page, graph) => page.evaluate((d) => {
  const out = [];
  const svgEl = document.querySelector('.r8-stage.trail svg.r8-trail');
  if (!svgEl) return ['no trail drawing'];
  const inv = svgEl.getScreenCTM().inverse(), vb = svgEl.viewBox.baseVal;
  const box = (el) => { const r = el.getBoundingClientRect(), a = new DOMPoint(r.left, r.top).matrixTransform(inv), b = new DOMPoint(r.right, r.bottom).matrixTransform(inv); return { l: a.x, t: a.y, r: b.x, b: b.y }; };
  const nodes = [...svgEl.querySelectorAll('.trail-node')];
  if (nodes.length !== d.nodes.length) out.push(`${nodes.length} of ${d.nodes.length} jobs drawn`);
  if (svgEl.querySelectorAll('.r8-road').length !== d.edges.length) out.push(`${svgEl.querySelectorAll('.r8-road').length} of ${d.edges.length} needs arrows drawn`);
  const rects = [];
  for (const g of nodes) {
    const r = box(g); rects.push([g.dataset.node, r]);
    if (r.l < -2 || r.t < -2 || r.r > vb.width + 2 || r.b > vb.height + 2) out.push(`${g.dataset.node} leaves the drawing`);
    for (const t of g.querySelectorAll('text')) {
      const b = box(t);
      if (b.l < r.l - 2 || b.r > r.r + 2 || b.t < r.t - 2 || b.b > r.b + 2) out.push(`text "${t.textContent}" leaves its job ${g.dataset.node}`);
      if (t.getBBox().width > 190) out.push(`text "${t.textContent}" in ${g.dataset.node} is too wide`);
    }
  }
  rects.forEach(([a, r], i) => rects.slice(i + 1).forEach(([b, q]) => {
    if (r.l < q.r - 4 && q.l < r.r - 4 && r.t < q.b - 4 && q.t < r.b - 4) out.push(`job ${a} overlaps ${b}`);
  }));
  for (const t of [...svgEl.querySelectorAll('text')].filter((x) => !x.closest('.trail-node'))) {
    const b = box(t);
    if (b.l < -2 || b.t < -2 || b.r > vb.width + 2 || b.b > vb.height + 2) out.push(`label "${t.textContent}" leaves the drawing`);
  }
  const sideways = document.documentElement.scrollWidth - document.documentElement.clientWidth;
  if (sideways) out.push(`the page scrolls sideways by ${sideways}`);
  return [...new Set(out)].slice(0, 8);
}, graph);

// Favourites: every tile has a whole preview, no cut ellipsis, nothing outside its card.
const tileFaults = (page) => page.evaluate(() => {
  const out = [];
  for (const card of document.querySelectorAll('.r8-tile')) {
    const svg = card.querySelector('.r8-tile-pic > svg');
    if (!svg) { out.push(`${card.dataset.fav}: no preview`); continue; }
    const vb = svg.viewBox.baseVal;
    for (const t of svg.querySelectorAll('text')) {
      const b = t.getBBox();
      if (b.x < -2 || b.y < -2 || b.x + b.width > vb.width + 2 || b.y + b.height > vb.height + 2) out.push(`${card.dataset.fav}: "${t.textContent}" leaves the card`);
      if (/…/.test(t.textContent)) out.push(`${card.dataset.fav}: "${t.textContent}" is cut`);
    }
  }
  return out.slice(0, 8);
});

test('atlas parity: every drawing fits, every proof holds, every box answers, and the screens hold up', { timeout: 300000 }, async () => {
  const fixture = buildFixture();
  const drawn = fixture.atlas.drawn[fixture.pid];
  const graphs = new Map(drawn.graphs.map((g) => [g.id, g]));
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.stack || e.message));
    page.on('console', (m) => { if (m.type() === 'error' && !m.text().includes('Failed to load resource')) errors.push(m.text()); });
    await page.goto(`${host.base}/desktop`, { waitUntil: 'load' });
    await page.addScriptTag({ url: `${host.base}/api/bundle.js` });
    await page.waitForSelector('[data-tab="project"]', { timeout: 20000 });
    await pickProject(page, fixture.pid);
    await page.locator('[data-tab="project-map"]').click();
    await page.locator('[data-project-map="projects"]').getByRole('button', { name: /shop/ }).click();
    const atlas = page.locator('.hps-atlas');
    await atlas.locator('.lens-node').first().waitFor({ timeout: 20000 });

    const visitTab = async (view) => {
      await atlas.locator('.layers button', { hasText: GROUP[view] }).first().click();
      await wait(200);
      const tab = atlas.locator('.d-views button', { hasText: TABS[view] });
      if (await tab.count()) { await tab.first().click(); await wait(250); }
    };
    const renderedGraph = async (candidates) => {
      const count = await atlas.locator('#world .d-node').count();
      const text = await atlas.locator('#whole').innerText();
      return candidates.find((g) => g.nodes.length === count && g.nodes.some((n) => text.includes(n.name))) || candidates[0];
    };

    // 1. Simple C Lens: default lens and behind-the-scenes lens.
    const simpleLens = graphs.get('parts') && fixture.atlas.projects[0].lens;
    assert.deepEqual(await lensFaults(page, simpleLens, null), [], 'simple lens');
    await atlas.getByRole('button', { name: 'Show behind the scenes' }).click();
    await wait(300);
    assert.deepEqual(await lensFaults(page, simpleLens, true), [], 'simple lens with optional branches');
    await atlas.getByRole('button', { name: 'Hide behind the scenes' }).click();
    await wait(200);

    // 2. Technical: every classic canvas drawing fits and nothing overlaps.
    await atlas.locator('[data-mode="technical"]').click();
    await wait(500);
    const bad = [];
    const measured = [];
    for (const view of ['context', 'blocks', 'concept', 'logical', 'dataflow', 'events', 'libs']) {
      await visitTab(view);
      const g = graphs.get(view);
      assert.ok(await atlas.locator('#world').count(), `${view} is a drawing`);
      const wrong = await faultsOf(page, g);
      if (wrong.length) bad.push(`${view}: ${wrong.join(' | ')}`);
      measured.push(view);
    }
    await visitTab('physical');
    const phys = [...graphs.values()].filter((g) => g.id.startsWith('physical:'));
    const ph = await renderedGraph(phys);
    const phWrong = await faultsOf(page, ph);
    if (phWrong.length) bad.push(`${ph.id}: ${phWrong.join(' | ')}`);
    measured.push(ph.id);
    await visitTab('states');
    const st = [...graphs.values()].filter((g) => g.id.startsWith('states:'));
    assert.ok(st.length >= 1, 'a state drawing from the declared values');
    const sg = await renderedGraph(st);
    const stWrong = await faultsOf(page, sg);
    if (stWrong.length) bad.push(`${sg.id}: ${stWrong.join(' | ')}`);
    measured.push(sg.id);
    assert.deepEqual(bad, [], bad.join('\n'));

    // 3. Components C Lens: default, Show all, and keyboard selection.
    await visitTab('parts');
    await atlas.locator('.lens-node').first().waitFor({ timeout: 10000 });
    assert.deepEqual(await lensFaults(page, graphs.get('parts'), null), [], 'components lens');
    measured.push('parts');
    await atlas.getByRole('button', { name: 'Show all' }).click();
    await wait(500);
    assert.deepEqual(await lensFaults(page, graphs.get('parts:all'), null), [], 'components lens all');
    measured.push('parts:all');
    const baseNode = atlas.locator('.lens-node[data-node="class:BaseEMixin"]');
    await baseNode.focus();
    await page.keyboard.press('Enter');
    await wait(300);
    assert.match(await atlas.locator('.r8-detail h3').innerText(), /BaseEMixin/, 'Enter selects a lens component');
    await atlas.getByRole('button', { name: 'Focus links' }).click();
    await wait(300);
    const motion = await page.evaluate(() => ({
      reduced: matchMedia('(prefers-reduced-motion: reduce)').matches,
      anim: getComputedStyle(document.querySelector('.r8-road.lit') || document.querySelector('.r8-road')).animationName,
    }));
    assert.equal(motion.reduced, true, 'the test runs under reduced motion');
    assert.equal(motion.anim, 'none', 'reduced motion turns the moving link off');

    // 4. Deployment B Layers, every card answers a click and a keyboard Enter.
    await visitTab('runs');
    await atlas.locator('.layer-node').first().waitFor({ timeout: 10000 });
    const runsGraph = graphs.get('runs');
    assert.deepEqual(await layersFaults(page, runsGraph), [], 'deployment layers');
    measured.push('runs');
    for (const n of runsGraph.nodes) {
      await atlas.locator(`.layer-node[data-node="${n.id}"]`).click();
      await wait(120);
      assert.equal(await atlas.locator('.r8-detail h3').innerText(), n.title || n.name, `layer card ${n.id} answers`);
    }
    await atlas.locator(`.layer-node[data-node="${runsGraph.nodes[0].id}"]`).focus();
    await page.keyboard.press('Enter');
    await wait(150);
    assert.ok(await atlas.locator('.r8-detail h3').count(), 'Enter selects a layer card');

    // 5. Pipeline A Trail: main sheet and all-jobs sheet both fit and answer.
    await visitTab('build');
    await atlas.locator('.trail-node').first().waitFor({ timeout: 10000 });
    const mainSheet = [...graphs.values()].find((g) => g.id.startsWith('build:') && g.primary && !g.all_jobs);
    assert.ok(mainSheet, 'a primary workflow sheet');
    assert.deepEqual(await trailFaults(page, mainSheet), [], 'pipeline main');
    measured.push(mainSheet.id);
    for (const n of mainSheet.nodes) {
      await atlas.locator(`.trail-node[data-node="${attr(n.id)}"]`).click();
      await wait(80);
      assert.equal(await atlas.locator('.r8-detail h3').innerText(), n.title || n.name, `pipeline job ${n.id} answers`);
    }
    await atlas.locator('.trail-node[data-node="publish"]').focus();
    await page.keyboard.press('Enter');
    await wait(150);
    assert.equal(await atlas.locator('.r8-detail h3').innerText(), 'publish', 'Enter selects a pipeline job');
    await atlas.getByRole('button', { name: 'Show release jobs' }).click();
    await wait(500);
    const allSheet = graphs.get(`${mainSheet.id}:all`);
    assert.ok(allSheet, 'an all-jobs sheet');
    assert.deepEqual(await trailFaults(page, allSheet), [], 'pipeline all');
    measured.push(allSheet.id);
    await atlas.getByRole('button', { name: 'Hide release jobs' }).click();
    await wait(250);

    // 6. Favourites: star Simple and Components through the screen controls and check the tiles' previews.
    await visitTab('context');
    await atlas.locator('[data-mode="simple"]').click();
    await atlas.locator('.lens-node').first().waitFor({ timeout: 10000 });
    await atlas.locator('#star').click();
    await page.waitForFunction(() => document.querySelector('#star')?.textContent === '★ Starred');
    await atlas.locator('[data-mode="technical"]').click();
    await visitTab('parts');
    await atlas.locator('.lens-node').first().waitFor({ timeout: 10000 });
    await atlas.locator('.d-head [data-star]').click();
    await page.waitForFunction(() => document.querySelector('.d-head [data-star]')?.textContent === '★ Starred');
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await page.waitForFunction(() => document.querySelectorAll('.r8-tile').length === 2);
    assert.deepEqual(await tileFaults(page), [], 'favourite tiles');
    await atlas.locator('.r8-tile[data-fav="parts"] .r8-tile-open').click();
    await wait(300);
    assert.equal(await atlas.locator('.d-views button', { hasText: 'Components' }).getAttribute('aria-pressed'), 'true');
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await wait(300);

    // 7. Lists beside the drawings answer with real rows.
    await visitTab('flows');
    assert.ok((await atlas.locator('#whole').innerText()).includes('Add an item'), 'Sequence shows its recorded run');
    await visitTab('calls');
    assert.ok((await atlas.locator('#whole').innerText()).includes('/items'), 'Endpoints shows its rows');
    await visitTab('docs');
    assert.ok((await atlas.locator('#whole').innerText()).includes('README.md'), 'Documents shows its rows');

    // 8. Every line of proof stands in the project's own file at the line it names.
    const read = (file, line) => readFileSync(path.join(fixture.folder, file), 'utf8').split('\n')[line - 1];
    let proofs = 0;
    const wrongProofs = [];
    for (const graph of drawn.graphs) {
      for (const holder of [...graph.nodes, ...graph.edges]) {
        for (const [file, line, text] of holder.proof ?? []) {
          proofs += 1;
          const there = read(file, line) ?? '';
          if (!there.includes(text.slice(0, Math.min(24, text.length)))) {
            wrongProofs.push(`${graph.id} ${holder.id}: ${file}:${line} says "${there.trim().slice(0, 50)}", not "${text.slice(0, 50)}"`);
          }
        }
      }
    }
    assert.deepEqual(wrongProofs.slice(0, 6), [], `${wrongProofs.length} proofs do not hold`);
    assert.ok(proofs >= 10, `${proofs} lines of proof checked`);

    // 9. Every classic box answers a click, lights its own lines, and closes again.
    await visitTab('concept');
    const clicked = await page.evaluate(() => {
      const out = [];
      let n = 0;
      for (const node of [...document.querySelectorAll('#world .d-node:not(.k-start)')]) {
        node.click();
        const said = document.querySelector('#about h3')?.textContent;
        if (!said || !node.classList.contains('chosen')) out.push(`${node.dataset.n}: no answer`);
        node.click();
        if (document.querySelector('#about h3')) out.push(`${node.dataset.n}: does not close`);
        n += 1;
      }
      return { out, n };
    });
    assert.deepEqual(clicked.out.slice(0, 4), []);
    assert.ok(clicked.n > 0, `${clicked.n} boxes answered`);

    // 10. Back leaves the drawing for where it came from; Forward returns with the choice still chosen.
    await visitTab('logical');
    const first = atlas.locator('#world .d-node').first();
    const chosenId = await first.getAttribute('data-n');
    await first.click();
    await atlas.locator('#about h3').first().waitFor({ timeout: 5000 });
    await page.goBack();
    await wait(250);
    assert.notEqual(await atlas.locator('.d-views button[aria-pressed="true"]').innerText(), 'Logical', 'one step back is the previous drawing');
    await page.goForward();
    await atlas.locator('#world .d-node').first().waitFor({ timeout: 5000 });
    assert.equal(await atlas.locator('.d-node.chosen').getAttribute('data-n'), chosenId, 'the box you chose is still chosen');
    assert.ok(await atlas.locator('#about h3').count() > 0, 'and it still says what it is');

    // 11. Logical screen: search marks hits, project lines toggle, a table opens and comes back, zoom works.
    await visitTab('logical');
    await atlas.locator('#world .d-node').first().waitFor({ timeout: 10000 });
    await atlas.locator('#find').fill('items');
    await wait(150);
    assert.ok(await atlas.locator('#world .d-node.hit').count() >= 1, 'the search marks its hits');
    assert.ok(await atlas.locator('#world.sought').count() === 1, 'the rest of the drawing is set back');
    await atlas.locator('#find').fill('');
    await wait(150);
    assert.equal(await atlas.locator('#world.sought').count(), 0);
    const flip = atlas.locator('button', { hasText: /project lines/ });
    assert.ok(await flip.count() === 1, 'the project-lines toggle is offered when there are trunk lines');
    assert.equal(await atlas.locator('#world.no-trunk').count(), 1, 'the project lines start hidden');
    await atlas.locator('button', { hasText: 'Show project lines' }).click();
    await wait(100);
    assert.equal(await atlas.locator('#world.no-trunk').count(), 0, 'the project lines show');
    await atlas.locator('button', { hasText: 'Hide project lines' }).click();
    await wait(100);
    assert.equal(await atlas.locator('#world.no-trunk').count(), 1, 'and hide again');
    await atlas.locator('#world .d-node').filter({ hasText: 'items' }).first().click();
    await atlas.locator('#about h3').first().waitFor({ timeout: 5000 });
    await atlas.locator('#about button', { hasText: 'Open this table' }).click();
    await atlas.locator('.page h2').first().waitFor({ timeout: 5000 });
    assert.ok((await atlas.locator('.page h2').first().innerText()).includes('items'), 'the table page opens');
    assert.ok((await atlas.locator('.page').innerText()).includes('status'), 'with its columns');
    await page.goBack();
    await atlas.locator('#world .d-node').first().waitFor({ timeout: 5000 });
    assert.ok(await atlas.locator('.d-node.chosen').count() >= 1, 'Back returns to the logical drawing');
    // The classic canvas zoom (inside #canvas) still changes the scale and returns.
    const classicScale = atlas.locator('#scale');
    const before = await classicScale.innerText();
    await atlas.locator('button[aria-label="Zoom in"]').click();
    await wait(100);
    const zoomed = await classicScale.innerText();
    assert.notEqual(zoomed, before, 'zoom in changes the scale');
    await atlas.locator('button', { hasText: 'Whole' }).click();
    await wait(100);
    await atlas.locator('#scale').click();
    await wait(100);
    assert.notEqual(await atlas.locator('#scale').innerText(), zoomed, 'the scale button returns to reading size');

    // 12. Both themes reach 4.5 to 1 for the words on Simple and Components.
    for (const view of ['simple', 'parts']) {
      if (view === 'simple') {
        await atlas.locator('[data-mode="simple"]').click();
        await atlas.locator('.lens-node').first().waitFor({ timeout: 10000 });
      } else {
        await atlas.locator('[data-mode="technical"]').click();
        await visitTab('parts');
        await atlas.locator('.lens-node').first().waitFor({ timeout: 10000 });
      }
      for (const theme of [{ mode: 'light', id: 'caffeine' }, { mode: 'dark', id: 'ember' }]) {
        await page.evaluate((want) => {
          document.querySelectorAll('.dockyard-root[data-theme]').forEach((node) => {
            node.setAttribute('data-theme', want.mode);
            node.setAttribute('data-dy-theme', want.id);
          });
        }, theme);
        await wait(200);
        const faint = await page.evaluate(() => {
          const ctx = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
          const px = (css, under) => { ctx.clearRect(0, 0, 1, 1); if (under) { ctx.fillStyle = `rgb(${under.slice(0, 3).join(',')})`; ctx.fillRect(0, 0, 1, 1); } ctx.fillStyle = css; ctx.fillRect(0, 0, 1, 1); return [...ctx.getImageData(0, 0, 1, 1).data]; };
          const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
          const back = (node) => { const over = []; for (let n = node; n; n = n.parentElement) { const c = px(getComputedStyle(n).backgroundColor); if (c[3]) over.push(getComputedStyle(n).backgroundColor); if (c[3] > 250) break; } return over.reverse().reduce((under, css) => px(css, under), [255, 255, 255, 255]); };
          const out = new Map();
          for (const n of document.querySelectorAll('#map *')) {
            if (n.closest('svg') || ![...n.childNodes].some((k) => k.nodeType === 3 && k.textContent.trim()) || !n.getClientRects().length || n.disabled) continue;
            const under = back(n);
            let fade = 1; for (let m = n; m; m = m.parentElement) fade *= Number(getComputedStyle(m).opacity);
            const c = px(getComputedStyle(n).color, under).map((v, i) => (i < 3 ? under[i] + (v - under[i]) * fade : v));
            const [hi, lo] = [lum(c), lum(under)].sort((a, b) => b - a);
            const ratio = (hi + 0.05) / (lo + 0.05);
            if (ratio < 4.5) out.set(`${n.className || n.tagName}`, `"${n.textContent.trim().slice(0, 22)}" ${ratio.toFixed(2)}`);
          }
          return [...out].slice(0, 6);
        });
        assert.deepEqual(faint, [], `${view} ${theme.mode}: ${faint.join(' | ')}`);
      }
    }

    // 13. No window size scrolls sideways, phone included, on each of the new screens.
    for (const [w, h] of [[1920, 1080], [1280, 720], [768, 1024], [420, 844]]) {
      await page.setViewportSize({ width: w, height: h });
      await wait(150);
      for (const view of ['simple', 'parts', 'runs', 'build']) {
        if (view === 'simple') {
          await atlas.locator('[data-mode="simple"]').click();
          await wait(200);
        } else {
          await atlas.locator('[data-mode="technical"]').click();
          await visitTab(view);
          await wait(200);
        }
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 0, `${view} at ${w} wide scrolls sideways`);
      }
    }

    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    execFileSync('rm', ['-rf', built.dir]);
  }
});
