// Round 8: the approved C Lens, B Layers, A Trail and Favourites screens inside the plugin, fed by the
// real Atlas backend from a disposable project. Covers Simple, Components, Deployment, Pipeline,
// Favourites, task/chat/Back, Rename, zoom, walk, replay, full screen and copy path in a real browser.
import assert from 'node:assert/strict';
import path from 'node:path';
import { existsSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { test } from 'node:test';
import { buildDesktopBundle, chromium } from './planning-canvas-test-bundle.mjs';
import { pickProject } from './test-support/project-scope.mjs';
import { buildFixture, startAtlasHost } from './test-support/atlas-fixture.mjs';

const pageWait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function openMap(browser, host, fixture, beforeGoto) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.stack || e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !m.text().includes('Failed to load resource')) errors.push('console: ' + m.text()); });
  if (beforeGoto) await beforeGoto(page);
  await page.goto(`${host.base}/desktop`, { waitUntil: 'load' });
  await page.addScriptTag({ url: `${host.base}/api/bundle.js` });
  await page.waitForSelector('[data-tab="project"]', { timeout: 20000 });
  await pickProject(page, fixture.pid);
  await page.locator('[data-tab="project-map"]').click();
  await page.locator('[data-project-map="projects"]').waitFor({ timeout: 20000 });
  await page.locator('[data-project-map="projects"]').getByRole('button', { name: /shop/ }).click();
  await page.locator('.hps-atlas .lens-node').first().waitFor({ timeout: 20000 });
  return { page, errors, atlas: page.locator('.hps-atlas') };
}

function rmBuilt(built) {
  try { execFileSync('rm', ['-rf', built.dir]); } catch { /* temp */ }
}

// A one-shot signal: { p } resolves when done() is called. within() races a signal
// against a timer so a missing interception fails the test instead of hanging it.
const signal = () => { let done; const p = new Promise((resolve) => { done = resolve; }); return { p, done }; };
const within = async (promise, ms) => {
  let timer;
  const guard = new Promise((resolve) => { timer = setTimeout(() => resolve('timeout'), ms); });
  const outcome = await Promise.race([promise.then(() => 'hit'), guard]);
  clearTimeout(timer);
  return outcome;
};
// render() replaces #map's children on every redraw. Counting those mutations turns
// "the delayed answer has been applied" into a waited-for event instead of a guess.
const watchRenders = (page) => page.evaluate(() => {
  window.__atlasRenders = 0;
  new MutationObserver(() => { window.__atlasRenders += 1; }).observe(document.querySelector('#map'), { childList: true });
});
const renderCount = (page) => page.evaluate(() => window.__atlasRenders);

test('atlas: the real backend powers the Simple C Lens, Components C Lens, Favourites and Context drawing', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const project = fixture.atlas.projects[0];
  const context = fixture.atlas.drawn[fixture.pid].graphs.find((g) => g.id === 'context');
  assert.ok(context.nodes.length >= 3);
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);

    // Simple C Lens: parts around the meaningful centre, plain-language detail, recent work rail.
    const lensNodes = atlas.locator('.lens-node');
    const initialCount = await lensNodes.count();
    assert.ok(initialCount >= 2, 'the lens draws the main parts');
    // A coloured disc is not evidence that the referenced symbol is actually drawn.
    const renderedIcons = await lensNodes.evaluateAll((nodes) => nodes.map((node) => {
      const use = node.querySelector('.art use');
      const box = use?.getBBox();
      return !!box && box.width > 0 && box.height > 0;
    }));
    assert.ok(renderedIcons.every(Boolean), 'each Simple part has visible icon geometry');
    for (const name of project.lens.main) assert.ok((await atlas.locator('.r8-lens').textContent()).includes(name), `part ${name} is drawn`);
    const detail = atlas.locator('.r8-detail');
    assert.match(await detail.locator('h3').innerText(), /core/);
    assert.match(await detail.innerText(), /files|uses|used by/i, 'the part says what it does in ordinary words');
    const railText = (await atlas.locator('#rail').innerText()).toLowerCase();
    assert.ok(railText.includes('chat-test-1'), 'the newest change names the recorded chat');
    assert.ok(railText.includes('touched last'), 'the touched mark is shown');

    // Zoom, selecting a neighbour (changes focus), exact Back restoration including zoom.
    await atlas.getByRole('button', { name: '+' }).click();
    await pageWait(150);
    assert.equal(await atlas.locator('[data-zoom="pct"]').innerText(), '125%');
    await atlas.locator('.lens-node[data-part="docs"]').click();
    await pageWait(300);
    assert.equal(await detail.locator('h3').innerText(), 'docs');
    assert.equal(await atlas.locator('.lens-node.chosen').getAttribute('data-part'), 'docs');
    assert.equal(await atlas.locator('[data-zoom="pct"]').innerText(), '125%', 'selecting a neighbour keeps the zoom');
    await atlas.locator('#trail .arrows button').first().click();
    await pageWait(300);
    assert.equal(await detail.locator('h3').innerText(), 'core', 'Back returns to the previous centre');
    assert.equal(await atlas.locator('[data-zoom="pct"]').innerText(), '125%', 'Back restores the zoom exactly');
    await atlas.getByRole('button', { name: 'Whole' }).click();
    await pageWait(150);
    assert.equal(await atlas.locator('[data-zoom="pct"]').innerText(), '100%');

    // Behind the scenes: optional branches appear and go away again.
    await atlas.getByRole('button', { name: 'Show behind the scenes' }).click();
    await atlas.locator('.r8-extra').waitFor({ timeout: 5000 });
    assert.ok(await atlas.locator('.lens-node').count() > initialCount);
    await atlas.getByRole('button', { name: 'Hide behind the scenes' }).click();
    await atlas.locator('.r8-extra').waitFor({ state: 'detached', timeout: 5000 });

    // Technical opens on Favourites: empty at first with a useful empty state.
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.r8-empty').waitFor({ timeout: 15000 });
    assert.match(await atlas.locator('#whole').innerText(), /Keep a drawing close/);
    assert.ok(await atlas.locator('.layers button', { hasText: 'Favourites' }).evaluate((b) => b.getAttribute('aria-pressed') === 'true'));

    await atlas.locator('.layers button', { hasText: 'Structure' }).first().click();
    await pageWait(250);
    // Matrix counts must include repeated uses and links inside each part.
    await atlas.locator('.d-views button', { hasText: 'Matrix' }).click();
    const files = fixture.atlas.tech[project.id].files;
    const names = [...project.zones.flatMap((zone) => zone.parts), ...project.base.parts];
    const expectedCounts = names.flatMap((from) => names.map((to) => Object.values(files)
      .filter((file) => file.part === from)
      .flatMap((file) => file.uses).filter(([path]) => files[path]?.part === to).length));
    assert.ok(expectedCounts.some((n) => n > 0));
    const matrix = atlas.locator('.matrix');
    await matrix.waitFor();
    assert.deepEqual((await matrix.locator(':scope > :is(i, button.cell)').allTextContents()).map(Number), expectedCounts);

    // Components C Lens: the composition boundary, the hub, its capabilities and the importer.
    await atlas.locator('.d-views button', { hasText: 'Components' }).click();
    await atlas.locator('.lens-node').first().waitFor({ timeout: 15000 });
    assert.match(await atlas.locator('.r8-lens text').first().textContent(), /SERVICE CORE \/ PYTHON/);
    assert.match(await atlas.locator('.r8-detail h3').innerText(), /Service/);
    assert.match(await atlas.locator('.r8-detail').innerText(), /View source/i);
    const componentDefault = await atlas.locator('.lens-node').count();
    assert.equal(componentDefault, 6, 'hub + four capabilities + the importer');
    await atlas.getByRole('button', { name: 'Show all' }).click();
    await pageWait(500);
    assert.equal(await atlas.locator('.lens-node').count(), 7, 'Show all reveals every capability');
    assert.ok((await atlas.locator('.r8-lens').textContent()).includes('BaseEMixin'));
    await atlas.locator('.lens-node[data-node="class:BaseEMixin"]').click();
    await pageWait(250);
    assert.match(await atlas.locator('.r8-detail h3').innerText(), /BaseEMixin/);
    await atlas.getByRole('button', { name: 'Focus links' }).click();
    await pageWait(300);
    assert.equal(await atlas.locator('.lens-node').count(), componentDefault);

    // Star from the view header, then Favourites holds the tile and reopens the exact drawing.
    const star = atlas.locator('.d-head [data-star]');
    assert.equal(await star.innerText(), '☆ Add to favourites');
    await star.click();
    await page.waitForFunction(() => document.querySelector('.d-head [data-star]')?.textContent === '★ Starred');
    assert.deepEqual(host.favWrites.at(-1), { drawing: 'parts', starred: true });
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await pageWait(400);
    assert.equal(await atlas.locator('.r8-tile').count(), 1);
    assert.match(await atlas.locator('.r8-tile').innerText(), /Components/);
    await atlas.locator('.r8-tile-open').click();
    await pageWait(400);
    assert.equal(await atlas.locator('.d-views button', { hasText: 'Components' }).getAttribute('aria-pressed'), 'true');

    // Context drawing still draws from the backend and answers a click and a second click.
    await atlas.locator('.d-views button', { hasText: 'Context' }).click();
    await atlas.locator('#world .d-node').first().waitFor({ timeout: 15000 });
    assert.equal(await atlas.locator('#world .d-node').count(), context.nodes.length, 'every context box is drawn');
    assert.equal(await atlas.locator('#world .d-wire').count(), context.edges.length, 'every context line is drawn');
    const firstNode = atlas.locator('#world .d-node').first();
    await firstNode.click();
    await atlas.locator('#about h3').first().waitFor({ timeout: 10000 });
    assert.ok((await atlas.locator('#about').innerText()).length > 10);
    await firstNode.click();
    assert.equal(await atlas.locator('#about h3').count(), 0, 'clicking again closes it');

    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas deployment layers and pipeline trail draw the declared host and workflow', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Delivery' }).first().click();
    await atlas.locator('.layer-node').first().waitFor({ timeout: 15000 });

    // Deployment B Layers: isometric service cards, startup dependency, storage and bindings.
    assert.equal(await atlas.locator('.layer-node').count(), 3, 'web, db and the shared volume');
    const depText = await atlas.locator('.r8-layers').textContent();
    assert.match(depText, /DOCKER HOST \/ DEFAULT NETWORK/);
    assert.match(await atlas.locator('.r8-legend').innerText(), /db starts first/i);
    assert.match(await atlas.locator('.r8-detail').innerText(), /port 8000 to 8000/);
    assert.match(await atlas.locator('.r8-detail').innerText(), /No recorded run, so live status is unknown/);
    assert.match(await atlas.locator('.r8-detail').innerText(), /Startup dependencies \(depends_on\) are not network traffic/);
    assert.equal(await atlas.locator('.r8-road').count(), 3, 'db starts web + two mounts');
    await atlas.locator('.layer-node[data-node="svc:db"]').click();
    await pageWait(250);
    assert.match(await atlas.locator('.r8-detail h3').innerText(), /db/);
    await atlas.getByRole('button', { name: 'Focus links' }).click();
    await pageWait(200);
    assert.ok((await atlas.locator('.r8-tools').innerText()).includes('Show all'));

    // Pipeline A Trail: jobs and real needs edges, matrix branches, steps inside the job, release split.
    await atlas.locator('.d-views button', { hasText: 'Pipeline' }).click();
    await atlas.locator('.trail-node').first().waitFor({ timeout: 15000 });
    assert.equal(await atlas.locator('select.r8-select').inputValue(), 'build:ci');
    assert.equal(await atlas.locator('.trail-node').count(), 7, 'mode, four builds, publish, merge');
    const labels = await atlas.locator('.trail-node').evaluateAll((els) => els.map((g) => g.getAttribute('aria-label')));
    for (const label of ['mode', 'Slim · AMD64', 'Slim · ARM64', 'Desktop · AMD64', 'Desktop · ARM64', 'publish', 'merge']) {
      assert.ok(labels.includes(label), `pipeline draws ${label}`);
    }
    assert.equal(await atlas.locator('.r8-road').count(), 11, 'every real needs edge is drawn');
    assert.match(await atlas.locator('.r8-legend').innerText(), /every pull request/i);
    await atlas.locator('.trail-node[data-node="publish"]').click();
    await pageWait(250);
    const pubDetail = await atlas.locator('.r8-detail').innerText();
    assert.match(pubDetail, /only on a push to main/);
    assert.match(pubDetail, /Push by digest/, 'steps live inside the job detail');
    assert.match(pubDetail, /Pull requests stop before jobs/);
    await atlas.getByRole('button', { name: 'Show release jobs' }).click();
    await pageWait(400);
    assert.equal(await atlas.locator('.trail-node').count(), 8, 'the release-only job appears in the all-jobs sheet');
    assert.ok((await atlas.locator('.trail-node').evaluateAll((els) => els.map((g) => g.getAttribute('aria-label')))).includes('release-publish'));
    await atlas.getByRole('button', { name: 'Hide release jobs' }).click();
    await pageWait(300);
    assert.equal(await atlas.locator('.trail-node').count(), 7);

    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas controls: walk through, full screen, replay, behind the scenes and copy path all act', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);

    await atlas.locator('#walk').click();
    await atlas.locator('.walking .caption').waitFor({ timeout: 5000 });
    assert.match(await atlas.locator('.walking .caption').innerText(), /^1 of \d+\./);
    await page.keyboard.press('ArrowRight');
    assert.match(await atlas.locator('.walking .caption').innerText(), /^2 of \d+\./);
    assert.ok(await atlas.locator('.lens-node.chosen').count() >= 1, 'walking highlights the part on the lens');
    while (await atlas.locator('.walking').count()) {
      const next = atlas.locator('.walking').getByRole('button', { name: /Finish|Next/ });
      if (!(await next.count())) break;
      await next.first().click();
      await pageWait(150);
    }
    assert.equal(await atlas.locator('.walking').count(), 0, 'Finish returns to the map');

    await atlas.locator('#big').click();
    assert.equal(await atlas.locator('.dockyard-root').first().evaluate((n) => n.classList.contains('big')), true);
    await atlas.locator('#big').click();
    assert.equal(await atlas.locator('.dockyard-root').first().evaluate((n) => n.classList.contains('big')), false);

    await atlas.getByRole('button', { name: /^Replay/ }).click();
    await atlas.locator('header.replay').waitFor({ timeout: 5000 });
    await atlas.locator('header.replay').getByRole('button', { name: 'Stop' }).click();
    await atlas.locator('header.replay').waitFor({ state: 'detached', timeout: 5000 });

    await atlas.getByRole('button', { name: 'Show behind the scenes' }).click();
    await atlas.locator('.r8-extra').waitFor({ timeout: 5000 });
    await atlas.getByRole('button', { name: 'Hide behind the scenes' }).click();
    await atlas.locator('.r8-extra').waitFor({ state: 'detached', timeout: 5000 });

    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'APIs' }).first().click();
    await pageWait(300);
    if (await atlas.locator('.d-views button', { hasText: 'Endpoints' }).count()) {
      await atlas.locator('.d-views button', { hasText: 'Endpoints' }).click();
      await pageWait(250);
    }
    await atlas.locator('#whole button.textlink.code').first().click();
    await atlas.getByRole('button', { name: 'Copy path' }).first().waitFor({ timeout: 10000 });
    await atlas.getByRole('button', { name: 'Copy path' }).first().click();
    await page.locator('#toast', { hasText: 'Path copied.' }).waitFor({ timeout: 5000 });
    assert.deepEqual(await page.evaluate(() => window.__hostClipboard), ['src/core/api.py']);

    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas back: a task opened from an opened change returns to the same change, task and navigation state', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Structure' }).first().click();
    await pageWait(250);
    await atlas.locator('.d-views button', { hasText: 'Components' }).click();
    await atlas.locator('.lens-node').first().waitFor({ timeout: 15000 });
    await page.locator('#rail .work').first().waitFor({ timeout: 10000 });
    const navBefore = await page.evaluate(() => JSON.stringify(window.history.state));
    const historyLength = await page.evaluate(() => window.history.length);
    const project = fixture.atlas.projects[0];
    const workKey = (change) => `${fixture.pid}/${change.from ?? 'other'}`;
    const work = (change) => page.locator(`.work[data-work="${workKey(change)}"]`);
    const openChangeGroup = async (change) => {
      const item = work(change);
      await item.waitFor({ timeout: 10000 });
      await item.locator('p.meta button').click();
      await item.locator(`li[data-change="${change.id}"]`).waitFor({ timeout: 5000 });
      assert.equal(await item.evaluate((node) => node.classList.contains('open')), true);
    };
    const assertStillThere = async (change, extra = '') => {
      await atlas.locator('.lens-node').first().waitFor({ timeout: 10000 });
      assert.equal(await page.locator('.hps-atlas .dockyard-root').first().getAttribute('data-view'), 'technical', `Technical still selected ${extra}`);
      assert.equal(await atlas.locator('[data-mode="technical"]').first().getAttribute('aria-pressed'), 'true');
      assert.equal(await atlas.locator('.d-views button', { hasText: 'Components' }).first().getAttribute('aria-pressed'), 'true');
      const item = work(change);
      assert.equal(await item.count(), 1, `same piece of work on the rail ${extra}`);
      assert.equal(await item.evaluate((node) => node.classList.contains('open')), true, `historical change stays open ${extra}`);
      assert.equal(await item.locator(`li[data-change="${change.id}"]`).count(), 1);
      assert.equal(await item.locator('.is em').first().innerText(), 'Task');
      assert.equal(await item.getByRole('button', { name: 'Open task' }).count(), 1);
      assert.equal(await item.getByRole('button', { name: 'Make a task' }).count(), 0);
      assert.equal(await page.evaluate(() => JSON.stringify(window.history.state)), navBefore, `navigation state intact ${extra}`);
      assert.equal(await page.evaluate(() => window.history.length), historyLength, `history stack unchanged ${extra}`);
      assert.equal(await page.locator('#trail .arrows button').first().isEnabled(), true);
    };

    const fresh = project.changes.find((one) => !one.task && one.from);
    assert.ok(fresh, 'the fixture has a historical change with no task');
    await openChangeGroup(fresh);
    const freshWork = work(fresh);
    await freshWork.getByRole('button', { name: 'Make a task' }).click();
    await freshWork.locator('.task-form input').fill('Look at the shelf');
    await freshWork.locator('.task-form button', { hasText: /^Make task$/ }).click();
    await freshWork.locator('.is', { hasText: 'waiting on the project map board' }).waitFor({ timeout: 10000 });
    assert.equal(host.posts.filter((one) => one.path.endsWith('/task')).length, 1);
    assert.equal(host.posts.find((one) => one.path.endsWith('/task')).body.title, 'Look at the shelf');
    await freshWork.getByRole('button', { name: 'Open task' }).click();
    await page.locator('[data-map-task="t_1"]').waitFor({ timeout: 10000 });
    await page.getByRole('button', { name: 'Back to the map' }).click();
    await assertStillThere(fresh, 'after a waiting task was made and opened');

    const existing = project.changes.find((one) => one.task);
    assert.ok(existing, 'the fixture has a change with an existing task');
    if (!(await work(existing).count())) {
      await page.locator('#rail').getByRole('button', { name: /more piece of work/i }).first().click();
      await work(existing).waitFor({ timeout: 5000 });
    }
    await openChangeGroup(existing);
    const existingWork = work(existing);
    await existingWork.getByRole('button', { name: 'Open task' }).click();
    await page.locator(`[data-map-task="${existing.task.id}"]`).waitFor({ timeout: 10000 });
    await page.getByRole('button', { name: 'Back to the map' }).click();
    await assertStillThere(existing, 'after an existing task');

    host.setTaskGone(true);
    await existingWork.getByRole('button', { name: 'Open task' }).click();
    await page.locator('[data-map-task="error"]').waitFor({ timeout: 10000 });
    assert.match(await page.locator('[data-map-task="error"]').innerText(), /not on Hermes/i);
    await page.getByRole('button', { name: 'Back to the map' }).click();
    await assertStillThere(existing, 'after an unavailable task');
    host.setTaskGone(false);

    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas rename: a saved display name is persisted by the app and shown after a reload', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    const project = fixture.atlas.projects[0];
    const partName = project.lens.centre;

    // Part focus (Simple C Lens detail) has the approved Rename control; saving goes to the app, not the project.
    await atlas.locator('.r8-detail').getByRole('button', { name: 'Rename' }).click();
    await atlas.locator('dialog[open] input').fill('Kitchen shelf');
    await atlas.locator('dialog[open]').getByRole('button', { name: 'Save name' }).click();
    await atlas.locator('#toast', { hasText: 'Renamed. Your name is kept, even when the map updates.' }).waitFor({ timeout: 5000 });
    await page.waitForFunction(() => document.querySelector('.r8-detail h3')?.textContent === 'Kitchen shelf');
    assert.deepEqual(host.nameSaves.at(-1), { part: partName, name: 'Kitchen shelf' });

    // The part page has the same control and shows the saved name.
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Structure' }).first().click();
    await pageWait(250);
    await atlas.locator('.d-views button', { hasText: 'Components' }).click();
    await atlas.locator('.lens-node').first().waitFor({ timeout: 15000 });
    await atlas.locator('.r8-detail').getByRole('button', { name: 'Open this part' }).click();
    await atlas.locator('.page h2').first().waitFor({ timeout: 10000 });
    const pageRename = atlas.locator('.page').getByRole('button', { name: 'Rename' });
    await pageRename.waitFor({ timeout: 10000 });
    await pageRename.click();
    await atlas.locator('dialog[open] input').fill('Back shelf');
    await atlas.locator('dialog[open]').getByRole('button', { name: 'Save name' }).click();
    await atlas.locator('#toast', { hasText: 'Renamed. Your name is kept, even when the map updates.' }).waitFor({ timeout: 5000 });
    await page.waitForFunction(() => document.querySelector('.page h2')?.textContent === 'Back shelf');
    assert.deepEqual(host.nameSaves.at(-1), { part: partName, name: 'Back shelf' });

    // Reloading the whole app reads the saved name back from the app's own store.
    await page.reload({ waitUntil: 'load' });
    await page.addScriptTag({ url: `${host.base}/api/bundle.js` });
    await page.waitForSelector('[data-tab="project"]', { timeout: 20000 });
    await pickProject(page, fixture.pid);
    await page.locator('[data-tab="project-map"]').click();
    await page.locator('[data-project-map="projects"]').waitFor({ timeout: 20000 });
    await page.locator('[data-project-map="projects"]').getByRole('button', { name: /shop/ }).click();
    await atlas.waitFor({ timeout: 20000 });
    await page.waitForFunction(() => (document.querySelector('.hps-atlas')?.innerText ?? '').includes('Back shelf'), null, { timeout: 20000 });
    assert.equal(existsSync(path.join(fixture.folder, '.project-map.json')), false, 'renaming never writes a grouping file into the project');
    assert.equal(execFileSync('git', ['-C', fixture.folder, 'status', '--porcelain']).toString(), '', 'the project files are untouched');

    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas favourites: star, remove, persist across reload, save failure and unavailable states', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);

    await atlas.locator('#star').click();
    await page.waitForFunction(() => document.querySelector('#star')?.textContent === '★ Starred');
    assert.deepEqual(host.favWrites.at(-1), { drawing: 'simple', starred: true });

    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Structure' }).first().click();
    await pageWait(200);
    await atlas.locator('.d-views button', { hasText: 'Components' }).click();
    await atlas.locator('.lens-node').first().waitFor({ timeout: 15000 });
    await atlas.locator('.d-head [data-star]').click();
    await page.waitForFunction(() => document.querySelector('.d-head [data-star]')?.textContent === '★ Starred');
    assert.deepEqual(host.favWrites.at(-1), { drawing: 'parts', starred: true });
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await page.waitForFunction(() => document.querySelectorAll('.r8-tile').length === 2);
    const tileIds = await atlas.locator('.r8-tile').evaluateAll((els) => els.map((e) => e.getAttribute('data-fav')));
    assert.deepEqual(tileIds, ['simple', 'parts']);
    assert.equal(await atlas.locator('.r8-tile-pic > svg').count(), 2, 'each star has its own thumbnail');
    await atlas.locator('.r8-tile[data-fav="simple"] .r8-tile-open').click();
    await page.waitForFunction(() => document.querySelector('.hps-atlas .dockyard-root')?.getAttribute('data-view') === 'simple');
    assert.equal(await atlas.locator('#star').innerText(), '★ Starred');

    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await page.waitForFunction(() => document.querySelectorAll('.r8-tile').length === 2);
    await atlas.locator('.r8-tile[data-fav="parts"]').getByRole('button', { name: '★ Remove' }).click();
    await page.waitForFunction(() => document.querySelectorAll('.r8-tile').length === 1);
    assert.deepEqual(host.favWrites.at(-1), { drawing: 'parts', starred: false });
    assert.deepEqual(host.favourites(), ['simple']);

    host.setFavouritesFail(true);
    await atlas.locator('.layers button', { hasText: 'Delivery' }).first().click();
    await atlas.locator('.layer-node').first().waitFor({ timeout: 10000 });
    await atlas.locator('.d-head [data-star]').click();
    await page.locator('#toast', { hasText: 'That star could not be saved just now.' }).waitFor({ timeout: 5000 });
    assert.equal(await atlas.locator('.d-head [data-star]').innerText(), '☆ Add to favourites', 'the star is reverted');
    assert.deepEqual(host.favourites(), ['simple']);
    host.setFavouritesFail(false);

    await page.reload({ waitUntil: 'load' });
    await page.addScriptTag({ url: `${host.base}/api/bundle.js` });
    await page.waitForSelector('[data-tab="project"]', { timeout: 20000 });
    await pickProject(page, fixture.pid);
    await page.locator('[data-tab="project-map"]').click();
    await page.locator('[data-project-map="projects"]').waitFor({ timeout: 20000 });
    await page.locator('[data-project-map="projects"]').getByRole('button', { name: /shop/ }).click();
    await atlas.waitFor({ timeout: 20000 });
    await page.waitForFunction(() => document.querySelector('#star')?.textContent === '★ Starred', null, { timeout: 10000 });
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await page.waitForFunction(() => document.querySelectorAll('.r8-tile').length === 1);

    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas favourites: a single Components preview stays compact with visible labels and links', async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture, { favourites: ['parts'] });
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    const tile = atlas.locator('.r8-tile[data-fav="parts"]');
    await tile.locator('.r8-tile-pic .nb').first().waitFor();
    for (const width of [1440, 414]) {
      await page.setViewportSize({ width, height: 900 });
      const pic = await tile.evaluate((card) => {
        const svg = card.querySelector('.r8-tile-pic > svg');
        const paint = (selector) => getComputedStyle(svg.querySelector(selector));
        const rect = svg.getBoundingClientRect();
        return { height: rect.height, width: rect.width, card: card.clientWidth,
          label: paint('.tn').fill, box: paint('.nb').fill, line: paint('.ln').stroke,
          lineFill: paint('.ln').fill };
      });
      const detail = `at ${width}px: ${JSON.stringify(pic)}`;
      assert.notEqual(pic.box, pic.label, detail);
      assert.notEqual(pic.line, 'none', detail);
      assert.equal(pic.lineFill, 'none', detail);
      assert.ok(pic.height > 0 && pic.height <= 220, detail);
      assert.ok(pic.width > 0 && pic.width <= pic.card, detail);
    }
    await tile.locator('.r8-tile-open').click();
    await atlas.locator('.lens-node').first().waitFor();
    assert.deepEqual(errors, []);
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas favourites: an unavailable favourite and an unreadable store both say so honestly', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  fixture.atlas.drawn[fixture.pid].graphs = fixture.atlas.drawn[fixture.pid].graphs.filter((g) => g.id !== 'runs');
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture, { favourites: ['runs'] });
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await page.waitForFunction(() => document.querySelectorAll('.r8-tile').length === 1);
    const tile = atlas.locator('.r8-tile[data-fav="runs"]');
    assert.ok(await tile.evaluate((n) => n.classList.contains('unavailable')));
    assert.match(await tile.innerText(), /Not drawn for this project/);
    await tile.getByRole('button', { name: '★ Remove' }).click();
    await atlas.locator('.r8-empty', { hasText: 'Keep a drawing close' }).waitFor({ timeout: 5000 });

    const host2 = await startAtlasHost(built.code, fixture, { noFavourites: true });
    try {
      const { page: page2, errors: errors2, atlas: atlas2 } = await openMap(browser, host2, fixture);
      await atlas2.locator('[data-mode="technical"]').click();
      await atlas2.locator('.r8-empty', { hasText: 'Favourites could not be read' }).waitFor({ timeout: 10000 });
      await atlas2.getByRole('button', { name: 'Try again' }).waitFor();
      assert.deepEqual(errors2, [], errors2.join('\n'));
      await page2.close();
    } finally { await host2.close(); }
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas favourites: a late read cannot wipe a star made while the read was in flight', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  // 'runs' is already starred when the page opens, so the late read has to keep it too.
  const host = await startAtlasHost(built.code, fixture, { favourites: ['runs'] });
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const gotRead = signal();
    const releaseRead = signal();
    const beforeGoto = async (page) => {
      await page.route('**/*', async (route) => {
        const request = route.request();
        if (!request.url().startsWith(host.base + '/')) return route.abort();
        if (!request.url().endsWith('/favourites') || request.method() !== 'GET') return route.continue();
        const response = await route.fetch();
        gotRead.done();
        await releaseRead.p;
        return route.fulfill({ response });
      });
    };
    const { page, errors, atlas } = await openMap(browser, host, fixture, beforeGoto);
    assert.equal(await within(gotRead.p, 15000), 'hit', 'the favourites read was intercepted');
    await watchRenders(page);
    await atlas.locator('#star').click();
    await page.waitForFunction(() => document.querySelector('#star')?.textContent === '★ Starred', null, { timeout: 10000 });
    assert.deepEqual(host.favWrites.at(-1), { drawing: 'simple', starred: true });
    assert.deepEqual(host.favourites(), ['runs', 'simple'], 'the save landed while the read was held');
    const baseline = await renderCount(page);
    releaseRead.done();
    await page.waitForFunction((n) => window.__atlasRenders > n, baseline, { timeout: 10000 });
    assert.equal(await atlas.locator('#star').innerText(), '★ Starred', 'the late read replayed the newer star instead of wiping it');
    assert.deepEqual(host.favourites(), ['runs', 'simple'], 'the late read changed nothing on the server');
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await page.waitForFunction(() => document.querySelectorAll('.r8-tile').length === 2, null, { timeout: 10000 });
    const tileIds = await atlas.locator('.r8-tile').evaluateAll((els) => els.map((e) => e.getAttribute('data-fav')));
    assert.deepEqual(tileIds, ['runs', 'simple'], 'the gallery kept the pre-existing star and the new one');
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas favourites: a late save cannot roll back a star saved after it', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const gotWrite = signal();
    const releaseWrite = signal();
    const beforeGoto = async (page) => {
      await page.route('**/*', async (route) => {
        const request = route.request();
        if (!request.url().startsWith(host.base + '/')) return route.abort();
        if (!request.url().endsWith('/favourites') || request.method() !== 'PUT') return route.continue();
        const body = JSON.parse(request.postData() || '{}');
        if (body.drawing !== 'simple') return route.continue();
        const response = await route.fetch();
        gotWrite.done();
        await releaseWrite.p;
        return route.fulfill({ response });
      });
    };
    const { page, errors, atlas } = await openMap(browser, host, fixture, beforeGoto);
    await atlas.locator('#star').click();
    assert.equal(await within(gotWrite.p, 15000), 'hit', 'the simple save was intercepted');
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Structure' }).first().click();
    await atlas.locator('.d-views button', { hasText: 'Components' }).click();
    await atlas.locator('.lens-node').first().waitFor({ timeout: 15000 });
    assert.equal(await atlas.locator('.d-head [data-star]').isDisabled(), false, 'another drawing keeps its own star usable while one save is pending');
    await atlas.locator('.d-head [data-star]').click();
    await page.waitForFunction(() => document.querySelector('.d-head [data-star]')?.textContent === '★ Starred', null, { timeout: 10000 });
    assert.deepEqual(host.favWrites.at(-1), { drawing: 'parts', starred: true });
    assert.deepEqual(host.favourites(), ['simple', 'parts'], 'both saves landed while the first was held');
    await watchRenders(page);
    const baseline = await renderCount(page);
    releaseWrite.done();
    await page.waitForFunction((n) => window.__atlasRenders > n, baseline, { timeout: 10000 });
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await page.waitForFunction(() => document.querySelectorAll('.r8-tile').length === 2, null, { timeout: 10000 });
    const tileIds = await atlas.locator('.r8-tile').evaluateAll((els) => els.map((e) => e.getAttribute('data-fav')));
    assert.deepEqual(tileIds, ['simple', 'parts'], 'the late save replayed the newer star instead of rolling it back');
    assert.deepEqual(host.favourites(), ['simple', 'parts'], 'the late save changed nothing on the server');
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas favourites: the star says it is saving until the server answers', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const gotWrite = signal();
    const releaseWrite = signal();
    const beforeGoto = async (page) => {
      await page.route('**/*', async (route) => {
        const request = route.request();
        if (!request.url().startsWith(host.base + '/')) return route.abort();
        if (!request.url().endsWith('/favourites') || request.method() !== 'PUT') return route.continue();
        const body = JSON.parse(request.postData() || '{}');
        if (body.drawing !== 'simple') return route.continue();
        const response = await route.fetch();
        gotWrite.done();
        await releaseWrite.p;
        return route.fulfill({ response });
      });
    };
    const { page, errors, atlas } = await openMap(browser, host, fixture, beforeGoto);
    await atlas.locator('#star').click();
    assert.equal(await within(gotWrite.p, 15000), 'hit', 'the save was intercepted');
    assert.deepEqual(host.favourites(), ['simple'], 'the server already saved while the UI is still pending');
    await page.waitForFunction(() => {
      const star = document.querySelector('#star');
      return star?.getAttribute('aria-busy') === 'true' && star.disabled === true && star.textContent === '★ Saving…';
    }, null, { timeout: 10000 });
    releaseWrite.done();
    await page.waitForFunction(() => {
      const star = document.querySelector('#star');
      return star?.getAttribute('aria-busy') === 'false' && star.disabled === false && star.textContent === '★ Starred';
    }, null, { timeout: 10000 });
    assert.deepEqual(host.favourites(), ['simple']);
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas favourites: a refused star is not resurrected by a late read', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture, { favourites: ['runs'] });
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const gotRead = signal();
    const releaseRead = signal();
    const beforeGoto = async (page) => {
      await page.route('**/*', async (route) => {
        const request = route.request();
        if (!request.url().startsWith(host.base + '/')) return route.abort();
        if (!request.url().endsWith('/favourites') || request.method() !== 'GET') return route.continue();
        const response = await route.fetch();
        gotRead.done();
        await releaseRead.p;
        return route.fulfill({ response });
      });
    };
    const { page, errors, atlas } = await openMap(browser, host, fixture, beforeGoto);
    assert.equal(await within(gotRead.p, 15000), 'hit', 'the favourites read was intercepted');
    host.setFavouritesFail(true);
    await atlas.locator('#star').click();
    await page.locator('#toast', { hasText: 'That star could not be saved just now.' }).waitFor({ timeout: 5000 });
    assert.equal(await atlas.locator('#star').innerText(), '☆ Add to favourites', 'the refused star is taken back');
    assert.deepEqual(host.favWrites.at(-1), { drawing: 'simple', starred: true }, 'the refusal was attempted against the server');
    assert.deepEqual(host.favourites(), ['runs'], 'the server refused the star and kept what it had');
    await watchRenders(page);
    const baseline = await renderCount(page);
    releaseRead.done();
    await page.waitForFunction((n) => window.__atlasRenders > n, baseline, { timeout: 10000 });
    assert.equal(await atlas.locator('#star').innerText(), '☆ Add to favourites', 'the late read did not resurrect the refused star');
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Favourites' }).click();
    await page.waitForFunction(() => document.querySelectorAll('.r8-tile').length === 1, null, { timeout: 10000 });
    const tileIds = await atlas.locator('.r8-tile').evaluateAll((els) => els.map((e) => e.getAttribute('data-fav')));
    assert.deepEqual(tileIds, ['runs'], 'only the pre-existing star is in the gallery');
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas pipeline: long-target matrix branches keep their own identity, detail and arrows in the plugin', { timeout: 180000 }, async () => {
  const LONG_YML = `name: Long targets
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        target: [long-platform-identifier-one, long-platform-identifier-two]
    steps:
      - name: Run
  ship:
    needs: [test]
    runs-on: ubuntu-latest
    steps:
      - name: Ship
`;
  const DYN_YML = `name: Dynamic matrix
on: [push]
jobs:
  dyn:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        os: \${{ fromJson(needs.setup.outputs.os) }}
    steps:
      - name: Run
`;
  const fixture = buildFixture({ '.github/workflows/long-targets.yml': LONG_YML, '.github/workflows/dyn.yml': DYN_YML });
  const graph = fixture.atlas.drawn[fixture.pid].graphs.find((g) => g.id === 'build:long-targets');
  assert.ok(graph && graph.expanded === 'test');
  const legs = graph.nodes.filter((n) => n.job === 'test');
  assert.equal(legs.length, 2);
  assert.equal(new Set(legs.map((n) => n.id)).size, 2, 'the two branches have their own ids');
  assert.equal(new Set(legs.map((n) => n.name)).size, 2, 'the two branches have their own labels');
  assert.deepEqual(legs.map((n) => n.branch.target), ['long-platform-identifier-one', 'long-platform-identifier-two']);
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Delivery' }).first().click();
    await atlas.locator('.d-views button', { hasText: 'Pipeline' }).click();
    await atlas.locator('select.r8-select').selectOption('build:long-targets');
    await atlas.locator('.trail-node').first().waitFor({ timeout: 15000 });
    assert.equal(await atlas.locator('.trail-node').count(), 3, 'two branches and the job that needs them');
    await atlas.locator('.trail-node[data-node="ship"]').waitFor({ timeout: 5000 });

    // Each branch has its own node, its own detail, and its own arrow into ship.
    for (const leg of legs) {
      await atlas.locator(`.trail-node[data-node="${leg.id}"]`).click();
      await pageWait(200);
      const detail = await atlas.locator('.r8-detail').innerText();
      assert.ok(detail.includes(`This branch: target: ${leg.branch.target}`), `${leg.id} shows its own target`);
      assert.ok(detail.includes(leg.name), `${leg.id} shows its own label`);
    }
    const roads = await atlas.locator('.r8-road').evaluateAll((els) => els.map((el) => el.getAttribute('data-e')));
    assert.equal(roads.length, 2, 'one needs arrow from each branch to ship');
    for (const leg of legs) assert.ok(roads.includes(`n:${leg.id}->ship`), `${leg.id} has its own arrow to ship`);

    // A count that cannot be known is said to be not counted, never shown as zero.
    await atlas.locator('select.r8-select').selectOption('build:dyn');
    await atlas.locator('.trail-node[data-node="dyn"]').waitFor({ timeout: 10000 });
    await atlas.locator('.trail-node[data-node="dyn"]').click();
    await pageWait(200);
    const dynDetail = await atlas.locator('.r8-detail').innerText();
    assert.match(dynDetail, /combinations not counted here/);
    assert.ok(!/0 combinations?/.test(dynDetail), 'an unknown count is not shown as a known zero');

    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas zoom: Whole fits a tall logical drawing in the window at desktop and 420 px', { timeout: 180000 }, async () => {
  const rows = Array.from({ length: 36 }, (_, i) => `    c.execute("CREATE TABLE t${i} (id INTEGER PRIMARY KEY, name TEXT, note TEXT)")`).join('\n');
  const TABLES_PY = `import sqlite3\n\ndef make():\n    c = sqlite3.connect(":memory:")\n${rows}\n    return c\n`;
  const fixture = buildFixture({ 'src/core/tables.py': TABLES_PY });
  const logical = fixture.atlas.drawn[fixture.pid].graphs.find((g) => g.id === 'logical');
  assert.ok(logical && logical.nodes.length >= 40 && logical.h > 1200, 'a tall logical drawing');
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Data' }).first().click();
    await atlas.locator('.d-views button', { hasText: 'Logical' }).click();
    await atlas.locator('#world .d-node').first().waitFor({ timeout: 15000 });
    const fits = () => page.evaluate(() => {
      const rs = [...document.querySelectorAll('#world .d-node')].map((n) => n.getBoundingClientRect());
      return { top: Math.min(...rs.map((r) => r.top)), bottom: Math.max(...rs.map((r) => r.bottom)),
        left: Math.min(...rs.map((r) => r.left)), right: Math.max(...rs.map((r) => r.right)), ih: innerHeight, iw: innerWidth };
    });
    await atlas.locator('.d-zoom button[title="See the whole drawing in one window"]').click();
    await pageWait(350);
    let f = await fits();
    assert.ok(f.top >= -1 && f.bottom <= f.ih + 1, `Whole fits the height in the window: ${f.top}..${f.bottom} of ${f.ih}`);
    assert.ok(f.left >= -1 && f.right <= f.iw + 1, 'and the width');
    await page.setViewportSize({ width: 420, height: 900 });
    await pageWait(500);
    await atlas.locator('.d-zoom button[title="See the whole drawing in one window"]').click();
    await pageWait(350);
    f = await fits();
    assert.ok(f.top >= -1 && f.bottom <= f.ih + 1, `Whole fits the height at 420 px: ${f.top}..${f.bottom} of ${f.ih}`);
    assert.ok(f.left >= -1 && f.right <= f.iw + 1, 'and the width at 420 px');
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});


test('atlas zoom: Whole fits the clear part of the window, not under the navigation or an open detail', { timeout: 240000 }, async () => {
  const rows = [];
  for (let i = 0; i < 40; i++) rows.push(`    c.execute("CREATE TABLE t${i} (id INTEGER PRIMARY KEY, name TEXT, note TEXT)")`);
  const extra = {
    'src/core/tables.py': `import sqlite3\n\ndef make():\n    c = sqlite3.connect(":memory:")\n${rows.join('\n')}\n    return c\n`,
  };
  for (let p = 0; p < 24; p++) {
    extra[`src/part${String(p).padStart(2, '0')}/mod.py`] = 'import sqlite3\n\ndef go():\n    c = sqlite3.connect("shop.db")\n    return c.execute("SELECT name FROM items").fetchall()\n';
  }
  // This writer opens a real, many-connection detail sheet taller than half a phone screen.
  const writes = Array.from({ length: 16 }, (_, i) => `    c.execute("INSERT INTO t${i} (name) VALUES ('example')")`);
  extra['src/persistence/store.py'] = `import sqlite3\n\ndef save():\n    c = sqlite3.connect("shop.db")\n${writes.join('\n')}\n`;
  const fixture = buildFixture(extra);
  const drawn = fixture.atlas.drawn[fixture.pid];
  const logical = drawn.graphs.find((g) => g.id === 'logical');
  const dataflow = drawn.graphs.find((g) => g.id === 'dataflow');
  assert.ok(logical && logical.nodes.length >= 40 && logical.h > 1200, 'a tall dense logical drawing');
  assert.ok(dataflow && dataflow.nodes.length >= 20 && dataflow.h > 1200, 'a tall dense data flow');
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    for (const [tab, expected, target] of [
      ['Logical', logical.nodes.length],
      ['Data flow', dataflow.nodes.length],
      ['Data flow', dataflow.nodes.length, 'in:persistence'],
    ]) {
      const { page, errors, atlas } = await openMap(browser, host, fixture);
      await atlas.locator('[data-mode="technical"]').click();
      await atlas.locator('.layers button', { hasText: 'Data' }).first().click();
      await atlas.locator('.d-views button', { hasText: tab }).first().click();
      await page.waitForFunction((n) => document.querySelectorAll('#world .d-node').length === n, expected);
      // Use DOM clicks for the controls so locator auto-scroll cannot hide a bad fit. The busy card gets a real pointer click.
      const click = (selector) => page.evaluate((sel) => { const el = document.querySelector(sel); if (!el) throw Error('missing ' + sel); el.click(); }, selector);
      const clickText = (where, pattern) => page.evaluate(([sel, pat]) => {
        const re = new RegExp(pat);
        const el = [...document.querySelectorAll(sel)].find((one) => re.test(one.textContent));
        if (!el) throw Error('missing ' + pat + ' in ' + sel);
        el.click();
      }, [where, pattern]);
      const whole = async () => { await click('.d-zoom button[title="See the whole drawing in one window"]'); await pageWait(450); };
      const measure = () => page.evaluate(() => {
        const box = (r) => ({ left: r.left, top: r.top, right: r.right, bottom: r.bottom });
        const cards = [...document.querySelectorAll('#world .d-node')];
        const obstructions = [];
        for (const el of document.querySelectorAll('.hps-atlas *')) {
          const style = getComputedStyle(el);
          if (style.position !== 'sticky' && style.position !== 'fixed') continue;
          if (style.display === 'none' || style.visibility === 'hidden') continue;
          const r = el.getBoundingClientRect();
          if (r.width < 8 || r.height < 8) continue;
          if (r.top <= 8 && r.bottom <= innerHeight / 2) obstructions.push({ name: 'top bar', rect: box(r) });
          else if (r.bottom >= innerHeight - 8) obstructions.push({ name: 'bottom sheet', rect: box(r) });
        }
        const told = document.querySelector('#about .d-told');
        if (told) { const r = told.getBoundingClientRect(); if (r.width > 8 && r.height > 8) obstructions.push({ name: 'detail sheet', rect: box(r) }); }
        const problems = [];
        for (const card of cards) {
          const b = card.getBoundingClientRect(), id = card.getAttribute('data-n');
          if (b.left < -0.5 || b.top < -0.5 || b.right > innerWidth + 0.5 || b.bottom > innerHeight + 0.5) problems.push(`${id} outside the window`);
          for (const o of obstructions) {
            if (b.left < o.rect.right && b.right > o.rect.left && b.top < o.rect.bottom && b.bottom > o.rect.top) problems.push(`${id} under the ${o.name}`);
          }
          const hit = document.elementFromPoint((b.left + b.right) / 2, (b.top + b.bottom) / 2);
          if (!hit || hit.closest('.d-node') !== card) problems.push(`${id} centre covered by ${hit ? (hit.className || hit.tagName) : 'nothing'}`);
        }
        return { width: innerWidth, height: innerHeight, count: cards.length, problems };
      });
      const check = async (stage, selected) => {
        const got = await measure();
        if (selected) {
          assert.equal(await page.locator('#world .d-node.chosen').getAttribute('data-n'), selected, `${stage}: same selection`);
          const detail = await page.locator('#about .d-told').boundingBox();
          assert.ok(detail, `${stage}: detail stays open`);
          if (target && got.width === 420) {
            assert.ok(detail.height > got.height / 2 && detail.y < got.height / 2, `${stage}: tall sheet crosses the midpoint`);
          }
        }
        assert.equal(got.count, expected, `${tab} ${stage}: the expected cards are drawn`);
        assert.deepEqual(got.problems, [], `${tab} ${stage}: ${got.width}x${got.height} Whole leaves every card clear`);
      };
      // 420 px first: unselected, selected, Open then Back; then the desktop width with the selection.
      await page.setViewportSize({ width: 420, height: 900 });
      await pageWait(300);
      await whole();
      await check('at 420 px unselected');
      const clearScale = await page.locator('#scale').textContent();
      if (target) await page.locator(`#world button[data-n="${target}"]`).click();
      else await page.evaluate(() => [...document.querySelectorAll('#world .d-node')].find((n) => n.tagName === 'BUTTON').click());
      await page.locator('#about .d-told').waitFor({ timeout: 5000 });
      if (target) await check('immediately after opening the tall sheet in Whole', target);
      await whole();
      await check('at 420 px with a card selected', target);
      const chosen = await page.evaluate(() => document.querySelector('#world .d-node.chosen')?.getAttribute('data-n'));
      await clickText('#about button', 'Open this (table|part)');
      await page.waitForFunction(() => !document.querySelector('#about .d-told'), null, { timeout: 10000 });
      await clickText('#trail button', 'Back');
      await page.waitForFunction((n) => document.querySelectorAll('#world .d-node').length === n, expected, { timeout: 10000 });
      await page.locator('#about .d-told').waitFor({ timeout: 10000 });
      assert.equal(await page.evaluate(() => document.querySelector('#world .d-node.chosen')?.getAttribute('data-n')), chosen, 'Back keeps the selection');
      await whole();
      await check('at 420 px after Open and Back', chosen);
      // Reading size and sideways pan still work after Whole.
      await click('#scale');
      await pageWait(250);
      const reading = await page.evaluate(() => ({ roomy: document.querySelector('#canvas').classList.contains('roomy'), scrollWidth: document.querySelector('#canvas').scrollWidth, clientWidth: document.querySelector('#canvas').clientWidth }));
      assert.ok(reading.roomy && reading.scrollWidth > reading.clientWidth, `${tab}: reading size at 420 px still pans sideways`);
      await whole();
      // Desktop width with the same selection open, then without it.
      await page.setViewportSize({ width: 1440, height: 950 });
      await pageWait(450);
      await whole();
      await check('at 1440 px after resize, selection open', chosen);
      if (target) {
        await page.setViewportSize({ width: 420, height: 900 });
        await whole();
        await check('back at 420 px with the same detail', chosen);
        await clickText('#about button', 'Show all 16');
        await page.waitForFunction(() => document.querySelectorAll('#about .d-joined li').length === 16);
        await check('immediately after expanding connections in Whole', chosen);
        await whole();
        await check('at 420 px with all connections expanded', chosen);
      }
      await click('#about .d-shut');
      await page.waitForFunction(() => !document.querySelector('#about .d-told'), null, { timeout: 5000 });
      if (target) {
        assert.equal(await page.locator('#scale').textContent(), clearScale, 'closing the sheet reclaims the full height');
        await check('at 420 px after closing the detail');
        await page.setViewportSize({ width: 1440, height: 950 });
      }
      await whole();
      await check('at 1440 px unselected');
      assert.deepEqual(errors, [], errors.join('\n'));
      await page.close();
    }
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});


test('atlas pipeline: a job says main-only only when its condition requires the main branch', { timeout: 180000 }, async () => {
  const CONDITIONS_YML = `name: Conditions
on: [push, pull_request, workflow_dispatch]
jobs:
  exceptmain:
    if: github.ref != 'refs/heads/main'
    runs-on: ubuntu-latest
    steps:
      - name: Run
  mainorpr:
    if: github.ref == 'refs/heads/main' || github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    steps:
      - name: Run
  differentbranch:
    if: github.ref == 'refs/heads/main-fix'
    runs-on: ubuntu-latest
    steps:
      - name: Run
  pushmain:
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    steps:
      - name: Run
  requiredmain:
    if: github.ref == 'refs/heads/main' && (github.event_name == 'push' || github.event_name == 'workflow_dispatch')
    runs-on: ubuntu-latest
    steps:
      - name: Run
  mainonly:
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    steps:
      - name: Run
  hyphenated:
    if: \${{ !cancelled() && needs.deploy-docs.result == 'success' && github.ref == 'refs/heads/main' && (github.event_name == 'push' || github.event_name == 'workflow_dispatch') }}
    runs-on: ubuntu-latest
    steps:
      - name: Run
`;
  const fixture = buildFixture({ '.github/workflows/conditions.yml': CONDITIONS_YML });
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    await atlas.locator('[data-mode="technical"]').click();
    await atlas.locator('.layers button', { hasText: 'Delivery' }).first().click();
    await atlas.locator('.d-views button', { hasText: 'Pipeline' }).click();
    await atlas.locator('select.r8-select').selectOption('build:conditions');
    await atlas.locator('.trail-node').first().waitFor({ timeout: 15000 });
    const expected = {
      exceptmain: 'when its condition holds',
      mainorpr: 'when its condition holds',
      differentbranch: 'when its condition holds',
      pushmain: 'only on a push to main',
      requiredmain: 'only on the main branch',
      mainonly: 'only on the main branch',
      hyphenated: 'only on the main branch',
    };
    for (const [job, words] of Object.entries(expected)) {
      await atlas.locator(`.trail-node[data-node="${job}"]`).click();
      await pageWait(200);
      const detail = await atlas.locator('.r8-detail').innerText();
      const said = await page.evaluate(() => {
        const heading = document.querySelector('.r8-detail .r8-about h3');
        for (let node = heading?.nextElementSibling; node; node = node.nextElementSibling) if (node.tagName === 'P') return node.textContent;
        return '';
      });
      assert.ok(said.includes(words), `${job} detail says ${words}: ${said}`);
      if (words === 'when its condition holds') {
        assert.ok(!/only on (the main branch|a push to main)/.test(said), `${job} is not called main-only: ${said}`);
        assert.ok(detail.includes('condition: '), `${job} keeps the condition it was read from`);
      }
    }
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

// Leaves the map by another tab, as a person does, and comes back to the list of projects.
async function leaveMap(page) {
  await page.locator('[data-tab="project"]').click();
  await page.locator('.hps-atlas').waitFor({ state: 'detached', timeout: 10000 });
}
async function returnToMap(page) {
  await page.locator('[data-tab="project-map"]').click();
  await page.locator('[data-project-map="projects"]').getByRole('button', { name: /shop/ }).click({ timeout: 20000 });
}

test('atlas history: a place remembered from another project does not open in this one', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    await leaveMap(page);
    // What another project's map leaves behind when one of its commits was open.
    await page.evaluate(() => window.history.replaceState({ ...window.history.state, stepNo: 1, mapId: 'another-project',
      place: { ...window.history.state.place, tech: true, change: '0123456789ab' } }, '', '#technical/another-project/change/0123456789ab'));
    await returnToMap(page);
    const drawn = atlas.locator('#map > *').first();
    await drawn.waitFor({ timeout: 10000 }).catch(() => {}); // a map that broke says why in the page's errors
    assert.deepEqual(errors, [], errors.join('\n'));
    assert.ok(await drawn.isVisible(), 'this project\u2019s own map is drawn');
    assert.deepEqual(await page.evaluate(() => { const { mapId, place } = window.history.state; return { mapId, change: place.change }; }),
      { mapId: fixture.pid, change: null }, 'the other project\u2019s commit is let go');
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas exit: leaving the map takes its window listeners and its size observer along', { timeout: 180000 }, async () => {
  const fixture = buildFixture();
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture, (fresh) => fresh.addInitScript(() => {
      const held = [], capture = (options) => Boolean(typeof options === 'object' ? options?.capture : options);
      const at = (type, fn, options) => held.findIndex((one) => one.type === type && one.fn === fn && one.capture === capture(options));
      const add = window.addEventListener.bind(window), remove = window.removeEventListener.bind(window), Observer = window.ResizeObserver;
      window.addEventListener = (type, fn, options) => { if (at(type, fn, options) < 0) held.push({ type, fn, capture: capture(options) }); add(type, fn, options); };
      window.removeEventListener = (type, fn, options) => { const n = at(type, fn, options); if (n >= 0) held.splice(n, 1); remove(type, fn, options); };
      const observing = new Set();
      window.ResizeObserver = class extends Observer {
        observe(...args) { observing.add(this); super.observe(...args); }
        disconnect() { observing.delete(this); super.disconnect(); }
      };
      window.__held = () => [...held.map((one) => one.type).sort(), `${observing.size} observers`];
    }));
    await leaveMap(page);
    const before = await page.evaluate(() => window.__held());
    assert.ok(!before.includes('popstate'), `nothing of the map answers Back any more: ${before}`);
    for (let visit = 0; visit < 2; visit += 1) {
      await returnToMap(page);
      await atlas.locator('.lens-node').first().waitFor({ timeout: 20000 });
      assert.ok((await page.evaluate(() => window.__held())).includes('popstate'), 'an open map does');
      await leaveMap(page);
    }
    assert.deepEqual(await page.evaluate(() => window.__held()), before, 'a visit leaves nothing behind');
    await page.evaluate(() => window.dispatchEvent(new PopStateEvent('popstate', { state: null })));
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});

test('atlas change: a deleted file shows the lines that went, and a change with no text in it says so', { timeout: 180000 }, async () => {
  const fixture = buildFixture({ 'src/core/old_shelf.py': 'def old_shelf():\n    return 1\n', 'docs/logo.png': 'no text\n' },
    undefined, ['src/core/old_shelf.py', 'docs/logo.png']);
  const built = buildDesktopBundle();
  const host = await startAtlasHost(built.code, fixture);
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const { page, errors, atlas } = await openMap(browser, host, fixture);
    const open = async (what) => {
      const { id } = fixture.atlas.projects[0].changes.find((one) => one.what === what);
      await page.evaluate((hash) => { window.history.pushState(null, '', hash); window.dispatchEvent(new PopStateEvent('popstate', { state: null })); },
        `#technical/${fixture.pid}/change/${id}`);
      await atlas.locator('#page', { hasText: what }).waitFor({ timeout: 10000 });
      await atlas.locator('#page .wait').waitFor({ state: 'detached', timeout: 10000 });
      return atlas.locator('#page');
    };
    const page1 = await open('Remove src/core/old_shelf.py');
    assert.equal(await page1.locator('.delta').count(), 1);
    assert.match(await page1.locator('.delta header').innerText(), /old_shelf\.py[\s\S]*deleted/);
    assert.match(await page1.locator('.delta').innerText(), /def old_shelf\(\):/);
    assert.equal(await page1.getByRole('button', { name: 'Open file' }).count(), 0, 'there is no file left to open');
    const page2 = await open('Remove docs/logo.png');
    assert.match(await page2.innerText(), /None of the files in this change can be shown here/);
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmBuilt(built);
  }
});
