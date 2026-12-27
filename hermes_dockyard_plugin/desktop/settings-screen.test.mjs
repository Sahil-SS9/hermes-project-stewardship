// C8 — Settings option A (signed 16/09) rendered check: three uppercase
// category labels group the Project configuration fields. Since 27/12 the panel
// shows only settings that something acts on, so the labels are General /
// Autonomy / Alerts.
// Runs against the disposable real backend the suite provides (STEWARD_DESKTOP_URL).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const require = createRequire(path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'dashboard', 'package.json'))
const { chromium } = require('playwright')
const BASE = process.env.STEWARD_DESKTOP_URL || 'http://127.0.0.1:19500/desktop'
const API = process.env.STEWARD_API_URL
const settingsOf = async (project, change) => {
  const res = await fetch(`${API}/projects/${project}/settings`, {
    method: change ? 'PATCH' : 'GET',
    headers: { 'x-hermes-session-token': 'demo-session-token', 'content-type': 'application/json' },
    body: change ? JSON.stringify(change) : undefined,
  })
  assert.ok(res.ok, `settings of ${project}: ${res.status}`)
  return res.json()
}

// Nothing reads these six. Shown, they promised checks that nobody makes.
const NOT_IN_USE = {
  autonomy_policy: { human_gate_risk: 'high', auto_start_low_risk: true },
  verification_policy: { require_tests: false },
  release_policy: { require_rollback: false, soak_hours: 12 },
  notification_policy: { digest: 'weekly' },
}

test('C8 Settings: three uppercase category labels, and only settings that something acts on; saving leaves the hidden ones as they were', { timeout: 180000 }, async () => {
  const browser = await chromium.launch({ headless: true })
  const page = await browser.newPage({ viewport: { width: 1280, height: 820 } })
  const errors = []
  page.on('pageerror', (error) => errors.push(String(error)))
  const project = 'payments-relaunch'
  const before = (await settingsOf(project)).policies
  try {
    await settingsOf(project, NOT_IN_USE)
    await page.goto(BASE, { waitUntil: 'networkidle' })
    await page.getByRole('button', { name: 'Project context', exact: true }).click()
    await page.getByRole('combobox', { name: 'Find project' }).fill(project)
    await page.getByRole('listbox', { name: 'Projects' }).getByRole('option', { name: project, exact: true }).click()
    await page.waitForTimeout(1200)
    // Sahil 04/10: the top-bar tab is App settings now; a project's settings live in the project.
    await page.locator('[data-tab="project"]').click()
    await page.locator('[data-project-view="settings"]').click()
    await page.locator('[data-project-settings-form]').waitFor({ timeout: 8000 })

    // The three signed category labels render (CSS uppercases them).
    const labels = await page.locator('[data-project-settings-form] .dockyard-settings-category-label').allInnerTexts()
    assert.deepEqual(labels, ['GENERAL', 'AUTONOMY', 'ALERTS'])

    // Exactly these fields, by the words a person reads.
    const form = page.locator('[data-project-settings-form]')
    assert.deepEqual(await form.locator('fieldset label > span:first-child, fieldset label strong').allInnerTexts(),
      ['Mission', 'Lead profile', 'Member profiles', 'Autonomy level', 'Maximum open initiatives', 'Alert threshold'])

    // The panel is one form (the categories are groupings inside it, not separate forms).
    assert.equal(await form.count(), 1, 'single settings form')

    // A save from here does not touch what was saved for the hidden ones.
    await page.locator('[data-action="edit-project-settings"]').click()
    await form.getByLabel('Alert threshold').selectOption('high')
    const saved = page.waitForResponse((res) => res.request().method() === 'PATCH' && res.url().includes('/settings'))
    await page.locator('[data-action="save-project-settings"]').click()
    assert.equal((await saved).status(), 200)
    const after = (await settingsOf(project)).policies
    assert.equal(after.notification.severity_threshold, 'high', 'the change was saved')
    for (const [policy, values] of Object.entries(NOT_IN_USE)) {
      for (const [key, value] of Object.entries(values)) assert.equal(after[policy.replace('_policy', '')][key], value, `${key} kept`)
    }

    assert.deepEqual(errors, [], 'no page errors')
  } finally {
    await settingsOf(project, { notification_policy: { severity_threshold: before.notification?.severity_threshold ?? 'medium' } })
    await browser.close()
  }
})

// Owner decision 03/10/2026 (Q3): Settings shows the open-initiative limit the
// backend enforces. Nothing saved -> 5 (persistence/service.py), never the old
// 3 that quietly lowered the real limit on the next save. A saved number is
// kept. Fixtures: mobile-client saved nothing; payments-relaunch saved 50.
test('Q3 Settings: "Maximum open initiatives" shows 5 when nothing is saved and keeps a saved number', { timeout: 180000 }, async () => {
  const browser = await chromium.launch({ headless: true })
  const page = await browser.newPage({ viewport: { width: 1280, height: 820 } })
  const errors = []
  page.on('pageerror', (error) => errors.push(String(error)))
  const openSettings = async (project) => {
    await page.goto(BASE, { waitUntil: 'networkidle' })
    await page.getByRole('button', { name: 'Project context', exact: true }).click()
    await page.getByRole('combobox', { name: 'Find project' }).fill(project)
    await page.getByRole('listbox', { name: 'Projects' }).getByRole('option', { name: project, exact: true }).click()
    await page.waitForTimeout(1200)
    // Sahil 04/10: the top-bar tab is App settings now; a project's settings live in the project.
    await page.locator('[data-tab="project"]').click()
    await page.locator('[data-project-view="settings"]').click()
    await page.locator('[data-project-settings-form]').waitFor({ timeout: 8000 })
    return page.locator('[data-project-settings-form]').getByLabel('Maximum open initiatives').inputValue()
  }
  try {
    assert.equal(await openSettings('mobile-client'), '5', 'nothing saved: the backend default, 5')
    assert.equal(await openSettings('payments-relaunch'), '50', 'a saved number is kept')
    assert.deepEqual(errors, [], 'no page errors')
  } finally {
    await browser.close()
  }
})
