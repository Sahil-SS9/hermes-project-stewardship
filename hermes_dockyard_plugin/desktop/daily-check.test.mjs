// The Daily check tab, walked the way a person does: the first visit, one day, a problem, its task, the settings,
// every project, a fix, a day without GitHub, an alert, and a narrow panel.
// Runs against the disposable real backend (run-browser-suite.mjs), which reads a made-up GitHub (_daily_fixtures.py).
import { after, before, test } from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const require = createRequire(path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'dashboard', 'package.json'))
const { chromium } = require('playwright')
const BASE = process.env.STEWARD_DESKTOP_URL || 'http://127.0.0.1:19500/desktop'
const API = process.env.STEWARD_API_URL
const HEADERS = { 'x-hermes-session-token': 'demo-session-token', 'content-type': 'application/json' }

let browser, page
const errors = []
const ask = async (address, method = 'GET', body) => {
  const res = await fetch(`${API}/daily-check${address}`, { method, headers: HEADERS, body: body && JSON.stringify(body) })
  assert.ok(res.ok, `${method} ${address}: ${res.status}`)
  return res.json()
}
const happens = (what) => fetch(BASE.replace('/desktop', `/fixture/daily/${what}`), { method: 'PUT' })
const text = (selector) => page.locator(selector).first().innerText()
const action = (name) => page.locator(`[data-action="daily-${name}"]`).first()
const row = (project, within = '') => page.locator(`${within} [data-problem]`, { hasText: project }).first()
const sections = () => page.locator('[data-section]').evaluateAll((all) => Object.fromEntries(all.map((one) => [one.dataset.section, one.querySelectorAll('[data-problem]').length])))
const headline = (wanted) => page.locator('.dy-dc h1', { hasText: wanted }).waitFor({ timeout: 20000 })
const daily = async () => { await page.locator('[data-tab="daily"]').click(); await page.locator('.dy-dc h1, .dy-dc h2').first().waitFor() }

before(async () => {
  browser = await chromium.launch({ headless: true })
  page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, reducedMotion: 'reduce' })
  page.setDefaultTimeout(10000)
  page.on('pageerror', (error) => errors.push(String(error)))
  page.on('console', (message) => { if (message.type() === 'error' && !/Failed to load resource/.test(message.text())) errors.push(message.text()) })
  await page.goto(BASE, { waitUntil: 'networkidle' })
})
after(async () => { await browser?.close(); await happens('forgotten') })

test('the first visit: it shows your projects, leaves copies out, and starts only when you say so', { timeout: 90000 }, async () => {
  await daily()
  await headline('Shall I check on your projects every morning?')
  const begin = action('start')
  await page.getByText('projects you worked on lately').waitFor()
  assert.equal(await begin.innerText(), 'Check 11 projects every morning')
  assert.equal(await page.locator('.dy-dc-picks').first().locator('li').count(), 8, 'the first eight')
  await action('show-all').click()
  await page.getByRole('checkbox', { name: /garden/ }).uncheck()
  assert.equal(await begin.innerText(), 'Check 10 projects every morning')
  await page.getByText('copy of other people’s projects (forks), left out').click()
  assert.equal(await page.getByRole('checkbox', { name: /somebody-elses-tool/ }).isChecked(), false)
  await action('tick').click()
  assert.equal(await begin.innerText(), 'Check 11 projects every morning')
  await action('tick').click()
  assert.equal(await begin.isDisabled(), true, 'nothing ticked, nothing to start')
  await action('tick').click()
  assert.equal((await ask('')).on, false, 'nothing has started yet')
  await begin.click()
  await headline('3 problems in 11 projects')
})

test('one day: the numbers add up, the ready fix is first, and you can go back to any day', { timeout: 60000 }, async () => {
  assert.deepEqual(await sections(), { 'Still open': 3, 'Couldn’t check': 1 })
  assert.equal(await page.locator('.dy-dc-fine').innerText().then((said) => said.split('\n')[0]), '8 projects are fine', '2 with a problem + 1 not checked + 8 fine = 11')
  assert.match(await text('.dy-dc-page h2'), /“Tests” has failed since/)
  assert.match(await text('.dy-dc-ready'), /A fix has been ready since .* pull request #7, but nobody has merged it/s)
  assert.equal(await page.locator('.dy-dc-ready a').getAttribute('href'), 'https://github.com/me/shop/pull/7')
  assert.equal(await page.getByRole('radio').count(), 60)
  assert.match(await text('.dy-dc-past p'), /4 with something new\s+56 quiet/)
  const news = page.locator('.dy-dc-bars button.dy-dc-new')
  await news.nth(1).click()
  await headline(/^1 new problem on /)
  assert.equal(await page.locator('[data-section^="New on"] [data-problem]').innerText().then((said) => said.split('\n')[0]), 'weather')
  assert.equal(await page.locator('[data-action="daily-make-task"]').count(), 0, 'an earlier day is only to look at')
  await page.keyboard.press('ArrowRight')
  await headline(/^Nothing new on /)
  await page.keyboard.press('End')
  await headline('Nothing new today')
  await news.first().click()
  await action('today').click()
  await headline('Nothing new today')
})

test('a problem: what people wrote stays text, and the details are one press away', { timeout: 60000 }, async () => {
  await page.locator('[data-problem]', { hasText: 'ana is waiting for your reply' }).click()
  assert.match(await text('.dy-dc-page h2'), /^ana has waited 9 days for your reply$/)
  assert.match(await text('.dy-dc-said'), /ana wrote · 2 files changed\s+Show prices <b>with<\/b> tax/)
  assert.equal(await page.locator('.dy-dc-said b').count(), 0)
  await row('blog').click()
  assert.equal(await text('.dy-dc-page h2'), '3 of 4 builds fail')
  await page.locator('[data-problem]', { hasText: 'Build fails, a fix is ready' }).click()
  await page.getByText('Details', { exact: true }).click()
  assert.match(await text('.dy-dc-more'), /3 runs since .* all failed\. It stops at “Run tests”\..*FAILED tests\/test_cart\.py.*First run that failed.*Newest run, failed again/s)
})

test('a task waits until a bot gets it, can be taken back, and shows what the bot said', { timeout: 60000 }, async () => {
  await page.locator('[data-problem]', { hasText: 'ana is waiting for your reply' }).click()
  await action('make-task').click()
  await page.locator('[data-task="waiting"]').waitFor()
  assert.match(await text('.dy-dc-task'), /Answer ana on pull request #12\s+Nobody has it yet, so nothing starts by itself\. A bot can only draft the answer\. You post it\./)
  assert.match(await page.locator('[aria-current="true"]').innerText(), /Task made/)
  await page.getByLabel('Give this task to a bot').selectOption('quan')
  await page.locator('[data-task="queued"]').waitFor()
  assert.match(await text('.dy-dc-task'), /Quan has it and starts soon\./)
  await action('task-back').click()
  await page.locator('[data-task="waiting"]').waitFor()
  await page.getByLabel('Give this task to a bot').selectOption('octacon')
  await page.locator('[data-task="queued"]').waitFor()
  await happens('bot-finished')
  await page.locator('[data-task="done"]').waitFor({ timeout: 20000 }) // it shows by itself
  assert.match(await text('.dy-dc-task'), /Octacon finished a draft on .* You post it yourself\.\s+The draft\s+Prices now include tax\.\s+<img src=x onerror=alert\(1\)>/)
  assert.equal(await page.locator('.dy-dc img').count(), 0)
  await row('blog').click()
  await action('make-task').click()
  await action('task-undo').click()
  await action('make-task').waitFor()
})

test('a day that can’t be read is not passed off as another one', { timeout: 60000 }, async () => {
  await page.route(/daily-check\?day=/, (route) => route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"too busy"}' }))
  await page.locator('.dy-dc-bars button.dy-dc-new').first().click()
  await page.getByRole('alert').filter({ hasText: 'This couldn’t be read just now' }).waitFor()
  await page.unroute(/daily-check\?day=/)
  await action('reload').click()
  await headline(/^1 new problem on /)
  assert.equal(await page.getByRole('alert').filter({ hasText: 'just now' }).count(), 0)
  await action('today').click()
  await headline('Nothing new today')
})

test('put aside and bring back', { timeout: 60000 }, async () => {
  await row('blog').click()
  await action('aside').click()
  await page.getByRole('button', { name: /It’s fine like this/ }).click()
  await page.locator('[data-section="Put aside"]').waitFor()
  assert.equal((await sections())['Still open'], 2)
  await row('blog', '[data-section="Put aside"]').click()
  await action('bring-back').click()
  await page.locator('[data-section="Put aside"]').waitFor({ state: 'detached' })
})

test('a task that is done but did not help says so, until somebody opens it again', { timeout: 60000 }, async () => {
  await row('blog').click()
  await action('make-task').click()
  await page.getByLabel('Give this task to a bot').selectOption('quan')
  await page.locator('[data-task="queued"]').waitFor()
  await happens('bot-finished')
  await page.waitForTimeout(1100) // GitHub dates a run by the second
  await happens('blog-fails-again')
  await action('run').click()
  await headline('A task is done, but its problem is still there')
  await row('blog', '[data-section="Task done, still wrong"]').click()
  assert.match(await text('.dy-dc-ready'), /^Quan marked it done on .*, but it has failed again since\./)
  assert.match(await page.locator('.dy-dc-bars button').last().getAttribute('aria-label'), /^Today: 1 reminder, 3 open$/)
  await action('task-again').click()
  await headline('Nothing new today')
  await page.locator('[data-task="queued"]').waitFor()
})

test('settings are saved right away, and the example is the real message', { timeout: 60000 }, async () => {
  await action('settings').click()
  await headline('What gets checked')
  // An answer from before the last click arrives after it: the switch must not jump back.
  const discord = page.getByRole('switch', { name: 'Discord', exact: true })
  await discord.evaluate((one) => { window.jumps = []; new MutationObserver(() => window.jumps.push(one.getAttribute('aria-checked'))).observe(one, { attributes: true, attributeFilter: ['aria-checked'] }) })
  let old = null
  await page.route(/\/daily-check$/, async (route) => { const response = await route.fetch(); if (!old) { old = true; await discord.click(); await page.waitForTimeout(300) } await route.fulfill({ response }) })
  await page.getByRole('switch', { name: 'Pop-up', exact: true }).click()
  for (let n = 0; (await ask('')).settings.tell.discord; n += 1) { assert.ok(n < 100, 'Discord was not saved'); await page.waitForTimeout(50) }
  await page.waitForTimeout(200)
  await page.unrouteAll({ behavior: 'wait' }) // the answer that was held back is through by then
  assert.deepEqual(await page.evaluate(() => window.jumps), ['false'])
  for (const name of ['Pop-up', 'Discord']) await page.getByRole('switch', { name, exact: true }).click()
  const saved = async (wanted) => { for (let n = 0; ; n += 1) { const s = (await ask('')).settings, now = [s.tell.popup, s.tell.discord, s.follow_new]; if (now.every((one) => one === wanted)) return; assert.ok(n < 100, `saved: ${now}`); await page.waitForTimeout(50) } }
  for (const wanted of [false, true]) { // three at once, as fast as they can be clicked
    for (const name of ['Pop-up', 'Discord', 'New projects']) await page.getByRole('switch', { name, exact: true }).click({ noWaitAfter: true })
    await saved(wanted)
    assert.equal(await page.locator(`.dy-dc-settings [role="switch"][aria-checked="${wanted}"]`).count() >= 3, true)
  }
  const days = page.getByLabel('Days', { exact: true })
  await days.fill('61')
  await days.blur()
  assert.equal(await days.inputValue(), '3', 'a number that can’t be saved does not stay')
  assert.match(await text('.dy-dc-bubble'), /^Project Stewardship: 1 new problem\s+blog: Quan marked it done on .*, but it has failed again since\.$/)
  await action('off').click()
  await action('on').waitFor()
  await action('back').click()
  await page.getByText('The daily check is switched off').waitFor()
  assert.equal(await action('run').isDisabled(), true)
  await action('on').click()
  await page.getByText('The daily check is switched off').waitFor({ state: 'detached' })
})

test('what was changed somewhere else shows up, and is not overwritten', { timeout: 60000 }, async () => {
  await daily()
  await ask('/settings', 'PATCH', { tell: { discord: false }, wait_days: 5, time: '08:15' })
  await action('settings').click()
  await page.locator('[role="switch"][aria-label="Discord"][aria-checked="false"]').waitFor()
  assert.equal(await page.getByLabel('Days', { exact: true }).inputValue(), '5')
  assert.equal(await page.getByLabel('Time', { exact: true }).inputValue(), '08:15')
  await action('pick').click()
  assert.equal(await page.locator('.dy-dc-when input').inputValue(), '08:15')
  await ask('/settings', 'PATCH', { tell: { discord: true }, wait_days: 3, time: '07:00' })
  await daily()
})

test('every project, and one check switched off for one of them', { timeout: 60000 }, async () => {
  await action('projects').click()
  await headline('11 projects')
  const line = (name) => page.locator(`[data-repo="me/${name}"]`)
  assert.match(await line('shop').innerText(), /1 of 1 build fails\s+1 person waiting/)
  assert.match(await line('robot').innerText(), /Couldn’t check/)
  await page.getByRole('searchbox', { name: 'Find a project' }).fill('wea')
  assert.equal(await page.locator('[data-repo]').count(), 1)
  await line('weather').click()
  await headline('weather')
  await action('skip-builds').click()
  await page.getByText('Switched off for this project.').waitFor()
  await action('back').click()
  assert.match(await line('weather').innerText(), /Not checked\s+Nobody waiting/)
  await line('weather').click()
  await action('check-builds').click()
  await page.getByText('Switched off for this project.').waitFor({ state: 'detached' })
  await action('watch').click()
  await page.getByText('You took it off the list.').waitFor()
  await action('watch').click()
  await page.getByRole('heading', { name: 'Nothing is wrong' }).waitFor() // nobody has looked since, so nothing is forgotten
  await action('back').click()
  await headline('11 projects')
  await line('shop').click()
  await page.locator('[data-problem]', { hasText: 'ana has waited' }).click()
  assert.match(await text('.dy-dc-page h2'), /^ana has waited/)
  await daily()
  await headline('Nothing new today')
  await action('projects').click()
  await line('blog').click()
  await action('watch').click()
  await page.getByText('You took it off the list.').waitFor()
  await action('back').click()
  await headline('10 projects')
  await action('back').click()
  await row('blog').waitFor({ state: 'detached' })
  assert.match(await text('.dy-dc-fine'), /See all 10/)
  await ask('/projects/me/blog', 'PUT', { watched: true })
  await action('run').click()
  await row('blog').waitFor()
})

test('with every check switched off nothing is called fine, and switched on again everything is back', { timeout: 60000 }, async () => {
  for (let n = 0; (await ask('')).running; n += 1) { assert.ok(n < 200, 'still checking'); await page.waitForTimeout(50) }
  await daily()
  await headline('Nothing new today')
  const before = await sections()
  await ask('/settings', 'PATCH', { checks: { builds: false, replies: false } })
  await daily()
  await headline('Nothing is checked')
  assert.deepEqual(await sections(), {})
  assert.equal(await text('.dy-dc-page h2'), 'Nothing to look at here')
  assert.equal(await text('.dy-dc-fine'), 'See all 11')
  await ask('/settings', 'PATCH', { checks: { builds: true, replies: true } })
  await daily()
  await headline('Nothing new today')
  assert.deepEqual(await sections(), before)
})

test('a day without GitHub changes nothing and says why; a fix closes the problem by itself', { timeout: 90000 }, async () => {
  const before = await sections()
  await happens('offline')
  await action('run').click()
  await page.getByText(/Couldn’t check today\. GitHub can't be reached/).waitFor({ timeout: 20000 })
  assert.deepEqual(await sections(), before)
  await happens('online')
  await happens('shop-fixed')
  await action('retry').click()
  await headline('1 fixed, nothing new today')
  await row('shop', '[data-section="Fixed since yesterday"]').click()
  assert.equal(await text('.dy-dc-page h2'), '“Tests” passes again')
})

test('an alert opens the problem it is about', { timeout: 60000 }, async () => {
  await happens('weather-breaks')
  await action('run').click()
  await headline(/^1 new problem today/)
  await page.locator('[data-tab="notifications"]').click()
  const note = page.locator('.dockyard-root', { hasText: 'The build “CI” fails.' })
  await note.waitFor()
  await page.getByRole('button', { name: 'Open', exact: true }).first().click()
  await page.locator('.dy-dc-page h2').waitFor()
  assert.match(await text('.dy-dc-page .dy-dc-of'), /weather/)
})

test('an alert about something that is over says so, and opens nothing else', { timeout: 60000 }, async () => {
  await happens('weather-fixed')
  await daily()
  await action('run').click()
  await page.locator('[data-section="Fixed since yesterday"] [data-problem]', { hasText: 'weather' }).waitFor({ timeout: 20000 })
  await happens('a-day-later')
  await page.locator('[data-tab="notifications"]').click()
  await page.getByLabel('Filter by state').selectOption('resolved')
  await page.locator('.dy-notif-filters').waitFor()
  await page.getByRole('button', { name: 'Open', exact: true }).first().click()
  await page.locator('.dy-dc-page h2', { hasText: '“CI” passes again' }).waitFor()
  assert.match(await text('.dy-dc-facts'), /because the check passed\. That was on /)
  assert.equal(await page.locator('[data-problem][aria-current="true"]').count(), 0)
  assert.equal(await page.locator('[data-action="daily-make-task"]').count(), 0)
})

test('a new project is found when you open the list', { timeout: 60000 }, async () => {
  await happens('new-project')
  await daily()
  await action('projects').click()
  await action('pick').click()
  await page.getByRole('checkbox', { name: /brand-new/ }).waitFor({ timeout: 20000 })
  await daily()
})

test('before today’s first check nothing is called quiet, and the keyboard still reaches every day', { timeout: 60000 }, async () => {
  await happens('a-new-morning')
  await daily()
  await headline('Nothing new since the last check')
  assert.match(await text('.dy-dc-head'), /Last checked on .* at \d\d:\d\d\./)
  await page.locator('.dy-dc-bars [tabindex="0"]').focus()
  assert.match(await page.evaluate(() => document.activeElement.getAttribute('aria-label')), /^Today: not checked$/)
  await page.keyboard.press('ArrowLeft')
  await headline(/ on (Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day /)
  await page.keyboard.press('ArrowRight')
  await headline('Nothing new since the last check')
})

test('on a narrow panel the list and the problem are two steps, and nothing sticks out', { timeout: 60000 }, async () => {
  await page.setViewportSize({ width: 390, height: 844 })
  try {
    await daily()
    await page.locator('.dy-dc-list').waitFor()
    assert.equal(await page.locator('.dy-dc-page').isVisible(), false)
    await row('blog').click()
    assert.equal(await page.locator('.dy-dc-list').isVisible(), false)
    assert.equal(await text('.dy-dc-page h2'), '3 of 4 builds fail')
    const wide = await page.locator('.dy-dc').evaluate((root) => [...root.querySelectorAll('*')].filter((node) => node.getClientRects().length && node.getBoundingClientRect().right > root.getBoundingClientRect().right + 1).map((node) => node.className || node.tagName))
    assert.deepEqual(wide, [])
    await action('to-list').click()
    await page.locator('.dy-dc-list').waitFor()
  } finally {
    await page.setViewportSize({ width: 1440, height: 1000 })
  }
})

test('nothing went wrong behind the scenes', () => { assert.deepEqual([...new Set(errors)], []) })
