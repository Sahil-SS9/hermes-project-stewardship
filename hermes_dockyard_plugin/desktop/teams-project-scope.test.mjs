// Focused check of the Bot teams scoping fix.
// Runs the real src modules with a stubbed host transport.
import assert from 'node:assert/strict'
import { bindContext } from './src/runtime/context.js'
import { loadTeamsData } from './src/data/loaders.js'

const calls = []
const projects = [
  // Healthier-looking row with a LOWER id sorts first when nothing is selected.
  { id: 'p_unlinked1', linked: false, health: 'degraded', work: { blocked: 0 }, unacked_notifications: 0 },
  { id: 'p_selected', linked: true, health: 'healthy', work: { blocked: 17 }, unacked_notifications: 0 },
  { id: 'p_linked2', linked: true, health: 'healthy', work: { blocked: 19 }, unacked_notifications: 0 },
]

const roster = {
  project_id: 'p_selected', membership_revision: 1,
  members: [{ profile_slug: 'p_selected', role: 'lead', state: 'active' }],
}

bindContext({
  os: {},
  rest: async (path) => {
    calls.push(path)
    if (path === '/dashboard') return { projects }
    if (path === '/bots') return { bots: [] }
    if (path === '/workload') return { busy: [], idle: [], stuck: [], offline: [] }
    if (path === '/bot-groups') return { groups: [] }
    if (path === '/onboard/discover') return { profiles: [] }
    const team = /^\/projects\/([^/]+)\/team$/.exec(path)
    if (team) {
      if (team[1] === 'p_selected') return roster
      throw new Error('503: project is not bound to the requested canonical board')
    }
    throw new Error('unexpected ' + path)
  },
})

// 1. The switcher's project owns the tab.
let view = await loadTeamsData('p_selected')
assert.equal(view.project.id, 'p_selected')
assert.equal(view.team.membership_revision, 1)
assert.ok(calls.includes('/projects/p_selected/team'), 'read the selected project roster')
assert.ok(!calls.includes('/projects/p_unlinked1/team'), 'must not read another project')

// 2. "All projects" (*) keeps the previous behaviour: the first listed project,
//    which is the degraded row — exactly how the tab reached p_unlinked1.
calls.length = 0
view = await loadTeamsData('*')
assert.equal(view.project.id, 'p_unlinked1')
assert.ok(calls.includes('/projects/p_unlinked1/team') === false,
  'an unlinked first row makes no roster call')

// 3. A selected project that is unlinked shows the notice and makes no roster call.
calls.length = 0
view = await loadTeamsData('p_unlinked1')
assert.equal(view.project.id, 'p_unlinked1')
assert.equal(view.project.linked, false)
assert.equal(view.team, null)
assert.ok(!calls.some((p) => p.endsWith('/team')), 'no roster read for an unlinked project')

// 4. A chosen project missing from the list (archived meanwhile) shows no
//    project: never another project's roster under the chosen name.
calls.length = 0
view = await loadTeamsData('p_gone')
assert.equal(view.project, null)
assert.equal(view.team, null)
assert.ok(!calls.some((p) => p.endsWith('/team')), 'no roster read for a missing project')

// 5. No choice yet (first paint) behaves like All projects.
view = await loadTeamsData(null)
assert.equal(view.project.id, 'p_unlinked1')

console.log('ok: selected project scoping, All-projects fallback, unlinked notice, missing project')
