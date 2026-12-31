// The Project map tab: the chooser names the project Hermes knows, and opening it mounts the approved
// Map screens (the real-backend journey is in atlas.test.mjs). A read that fails says so plainly.
import assert from 'node:assert/strict';
import http from 'node:http';
import { rmSync } from 'node:fs';
import { test } from 'node:test';
import { buildDesktopBundle, chromium } from './planning-canvas-test-bundle.mjs';
import { pickProject } from './test-support/project-scope.mjs';

const PROJECT = 'p1';

function startHost(code, { failAtlas = false } = {}) {
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    if (url.pathname === '/desktop') {
      res.setHeader('content-type', 'text/html; charset=utf-8');
      res.end('<!doctype html><html><head><meta charset="utf-8"></head><body><div id="root"></div></body></html>');
      return;
    }
    if (url.pathname === '/api/bundle.js') {
      res.setHeader('content-type', 'text/javascript; charset=utf-8');
      res.end(code);
      return;
    }
    const p = url.pathname.replace(/^\/api/, '');
    let status = 200;
    let payload = {};
    if (p === '/project-map/projects') payload = { projects: [{ id: PROJECT, name: 'shop', state: 'ready', why: null }], can_write: true };
    else if (p === `/project-map/projects/${PROJECT}/atlas`) { status = failAtlas ? 500 : 200; payload = failAtlas ? { detail: 'no' } : null; }
    else if (p === '/dashboard') payload = { projects: [{ id: PROJECT, name: 'shop', health: 'healthy', work: {} }], owed_decisions: 0, totals: {} };
    res.writeHead(status, { 'content-type': 'application/json' });
    res.end(JSON.stringify(payload));
  });
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => resolve({
      base: `http://127.0.0.1:${server.address().port}`,
      close: () => new Promise((r) => server.close(r)),
    }));
  });
}

async function openMap(page, host) {
  await page.goto(`${host.base}/desktop`, { waitUntil: 'load' });
  await page.addScriptTag({ url: `${host.base}/api/bundle.js` });
  await page.waitForSelector('[data-tab="project"]', { timeout: 20000 });
  await pickProject(page, PROJECT);
  await page.locator('[data-tab="project-map"]').click();
  await page.locator('[data-project-map="projects"]').waitFor({ timeout: 20000 });
}

test('the project map: the chooser names the project, and an Atlas read that fails says so', { timeout: 120000 }, async () => {
  const built = buildDesktopBundle();
  const host = await startHost(built.code, { failAtlas: true });
  let browser;
  try {
    browser = await chromium.launch({ headless: true, args: ['--disable-gpu'] });
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await openMap(page, host);
    await page.locator('[data-project-map="projects"] h1', { hasText: 'See your project' }).waitFor({ timeout: 15000 });
    const root = page.locator('[data-project-map]');
    assert.equal(await root.getAttribute('data-project-map'), 'projects');
    await root.getByRole('button', { name: /shop/ }).click();
    await page.locator('[data-project-map="project"] .hps-atlas-error').waitFor({ timeout: 20000 });
    assert.match(await page.locator('[data-project-map="project"]').innerText(), /could not be read just now/);
    await page.locator('[data-project-map="project"] [data-action="map-back"]').first().click();
    await page.locator('[data-project-map="projects"]').waitFor({ timeout: 10000 });
    assert.deepEqual(errors, [], errors.join('\n'));
    await page.close();
  } finally {
    await browser?.close();
    await host.close();
    rmSync(built.dir, { recursive: true, force: true });
  }
});
