// Focused check of the Bot teams scoping fix (t_f7d2d779).
// Runs the real src modules with a stubbed host transport.
import assert from 'node:assert/strict'
import { bindContext } from './src/runtime/context.js'
import { loadTeamsData } from './src/data/loaders.js'

const calls = []
const projects = [
  // Healthier-looking row with a LOWER id sorts first when nothing is selected.
  { id: 'p_02a143cd', linked: false, health: 'degraded', work: { blocked: 0 }, unacked_notifications: 0 },
  { id: 'alignsynch', linked: true, health: 'healthy', work: { blocked: 17 }, unacked_notifications: 0 },
  { id: 'p_8b3dc3de', linked: true, health: 'healthy', work: { blocked: 19 }, unacked_notifications: 0 },
]

const roster = {
  project_id: 'alignsynch', membership_revision: 1,
  members: [{ profile_slug: 'alignsynch', role: 'lead', state: 'active' }],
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
      if (team[1] === 'alignsynch') return roster
      throw new Error('503: project is not bound to the requested canonical board')
    }
    throw new Error('unexpected ' + path)
  },
})

// 1. The switcher's project owns the tab.
let view = await loadTeamsData('alignsynch')
assert.equal(view.project.id, 'alignsynch')
assert.equal(view.team.membership_revision, 1)
assert.ok(calls.includes('/projects/alignsynch/team'), 'read the selected project roster')
assert.ok(!calls.includes('/projects/p_02a143cd/team'), 'must not read another project')

// 2. "All projects" (*) keeps the previous behaviour: the first listed project,
//    which is the degraded row — exactly how the tab reached p_02a143cd.
calls.length = 0
view = await loadTeamsData('*')
assert.equal(view.project.id, 'p_02a143cd')
assert.ok(calls.includes('/projects/p_02a143cd/team') === false,
  'an unlinked first row makes no roster call')

// 3. A selected project that is unlinked shows the notice and makes no roster call.
calls.length = 0
view = await loadTeamsData('p_02a143cd')
assert.equal(view.project.id, 'p_02a143cd')
assert.equal(view.project.linked, false)
assert.equal(view.team, null)
assert.ok(!calls.some((p) => p.endsWith('/team')), 'no roster read for an unlinked project')

console.log('ok: selected project scoping, All-projects fallback, unlinked notice')
