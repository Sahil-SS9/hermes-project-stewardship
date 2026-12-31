// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
import { useDockyardStyles } from '../runtime/context.js'
import { useStylesheet } from '../runtime/context.js'
import { useState } from '../runtime/react.js'
import { useRef } from '../runtime/react.js'
import { useEffect } from '../runtime/react.js'
import { useMemo } from '../runtime/react.js'
import { Fragment } from '../runtime/react.js'
import { emitToast } from '../runtime/context.js'
import { TOAST_EVENT } from '../runtime/context.js'
import { loadDashboardData } from '../data/loaders.js'
import { loadProjectData } from '../data/loaders.js'
import { loadBacklogData } from '../data/loaders.js'
import { loadTeamsData } from '../data/loaders.js'
import { loadInboxData } from '../data/loaders.js'
import { resolveDeepLink } from './deep-link.js'
import { loadAppSettingsData } from '../data/loaders.js'
import { api } from '../runtime/context.js'
import { sortProjects } from '../data/loaders.js'
import { jsx } from '../runtime/react.js'
import { ErrorState } from '../lib/ui.js'
import { LoadingState } from '../lib/ui.js'
import { DashboardView } from '../views/dashboard.js'
import { ProjectDashboard } from '../project/dashboard.js'
import { BacklogView } from '../views/backlog.js'
import { TeamsView } from '../views/teams.js'
import { InboxView } from '../views/inbox.js'
import { WorkflowLibraryView } from '../views/workflow-library.js'
import { NotificationsView } from '../views/notifications.js'
import { AppSettingsView } from '../views/app-settings.js'
import { RoadmapView } from '../views/roadmap.js'
import { DailyCheckView } from '../views/daily-check.js'
import { ProjectMapView } from '../views/project-map.js'
import { ArchivedProjectsDialog } from '../views/archived-projects.js'
import { loadArchivedProjects } from '../views/archived-projects.js'
import { RESTORE_FROM } from '../views/archived-projects.js'
import { jsxs } from '../runtime/react.js'
import { ConsoleBar } from '../lib/ui.js'
import { ToastRegion } from '../lib/ui.js'
import { useDialogFocusManager } from '../lib/ui.js'
import { Button } from '../lib/ui.js'
import { OnboardingWizard } from '../lib/ui.js'
import { ALL_PROJECTS } from '../lib/project-switcher.js'
import { ProjectChooser } from '../lib/project-switcher.js'
import { ScopeNote } from '../lib/project-switcher.js'
import { projectName } from '../lib/project-switcher.js'
import { scopeDashboard } from '../data/scope.js'
import { scopeInbox } from '../data/scope.js'
import { hiddenNotifications } from '../data/scope.js'
import { DEFAULT_FONT } from '../styles/themes.js'
import { DEFAULT_THEME } from '../styles/themes.js'
import { fontById } from '../styles/themes.js'
import { useHostDark } from '../runtime/host-theme.js'
import { useHostIsDesktop } from '../runtime/host-theme.js'
import { useHostAccent } from '../runtime/host-theme.js'
import { themeById } from '../styles/themes.js'
import { themeMode } from '../styles/themes.js'
// Sahil 04/10 (demo feedback d): screens that work on one project ask for one
// while the switcher is on All projects.
const ONE_PROJECT_TABS = Object.freeze({ project: 'Projects', backlog: 'Backlog' })
export function DashboardPage({ inboxCss = '' } = {}) {
  useDockyardStyles()
  useStylesheet('dy-inbox-stylesheet', 'dyInboxStylesheet', inboxCss)
  const [tab, setTab] = useState('dashboard')
  // The switcher's choice: a project id, or ALL_PROJECTS ("*").
  const [selectedProject, setSelectedProject] = useState(null)
  const isAll = selectedProject === ALL_PROJECTS
  // Archived projects (Sahil 11/10/2026, option A): hidden everywhere else; the
  // project switcher's menu lists them, and restoring one opens it.
  const [archivedCount, setArchivedCount] = useState(0)
  const [archivedOpen, setArchivedOpen] = useState(false)
  const askArchived = () => {
    loadArchivedProjects().then((rows) => setArchivedCount(rows.length), () => setArchivedCount(0))
  }
  // Sahil 05/10 (demo feedback h): theme and typeface for the whole app, kept
  // in the backend (/settings/appearance). Match Hermes follows Hermes
  // Desktop's own light/dark mode live (until now nothing set dark mode).
  const [appearance, setAppearance] = useState({ theme: DEFAULT_THEME, font: DEFAULT_FONT })
  // Read through the plugin SDK's useTheme(), never the app's markup.
  const hostDark = useHostDark()
  const hostDesktop = useHostIsDesktop()
  // Match Hermes in Desktop: primary buttons take Desktop's accent with text
  // computed to stay readable (runtime/host-theme.js); null keeps the app's.
  const [rootElement, setRootElement] = useState(null)
  const hostAccent = useHostAccent(rootElement, hostDesktop && appearance.theme === 'auto')
  // Asked for once, right after the first data load starts: the dashboard
  // stays the first request (same rule as the remembered project below).
  const appearanceAsked = useRef(false)
  const askAppearance = () => {
    if (appearanceAsked.current) return
    appearanceAsked.current = true
    api('/settings/appearance').then(
      (saved) => { if (saved) setAppearance({ theme: themeById(saved.theme).id, font: fontById(saved.font).id }) },
      () => {}, // unavailable: the defaults stand
    )
  }
  const appearanceRef = useRef(appearance)
  appearanceRef.current = appearance
  const changeAppearance = async (patch) => {
    const before = appearanceRef.current
    setAppearance({ ...before, ...patch })
    try {
      const saved = await api('/settings/appearance', { method: 'PUT', body: patch, quiet: true })
      setAppearance({ theme: themeById(saved?.theme).id, font: fontById(saved?.font).id })
      return true
    } catch {
      setAppearance(before)
      emitToast('danger', 'That change was not saved. Try again.')
      return false
    }
  }
  const [projectOptions, setProjectOptions] = useState([])
  const [projectEntryView, setProjectEntryView] = useState('overview')
  // Roadmap scope: 'all' (the signed default) or one project. Every request
  // bumps the version, so the view re-mounts on it even when the scope is
  // unchanged (re-picking the picker's current project still narrows).
  const [roadmap, setRoadmap] = useState({ scope: 'all', version: 0 })
  const showRoadmap = (scope) => setRoadmap(({ version }) => ({ scope, version: version + 1 }))
  const [dashboardHomeVersion, setDashboardHomeVersion] = useState(0)
  // The Daily check: the problem an alert opened, and a new version whenever the tab is asked for again.
  const [daily, setDaily] = useState({ problem: null, version: 0 })
  const showDaily = (problem = null) => setDaily(({ version }) => ({ problem, version: version + 1 }))
  // The onboarding wizard: null (closed), 'new' (New project) or 'existing'
  // (Onboard existing project, Sahil 05/10). Same wizard either way.
  const [onboarding, setOnboarding] = useState(null)
  const openNewProject = () => setOnboarding('new')
  const openOnboardExisting = () => setOnboarding('existing')
  const [toasts, setToasts] = useState([])
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [requestVersion, setRequestVersion] = useState(0)
  const [counts, setCounts] = useState({ approvals: null, notifications: null })
  const [loadScope, setLoadScope] = useState(null)
  // P6.4 (review R3): a deep link can pre-select an exact work item; the
  // project dashboard opens its drawer on arrival.
  const [pendingWorkRef, setPendingWorkRef] = useState(null)
  // The Workflows tab hands the builder a workflow to open ({ project, name,
  // conversation?, checks? }), and the builder hands the tab a global
  // workflow it just made, to mark in the list.
  const [pendingWorkflow, setPendingWorkflow] = useState(null)
  const [libraryHighlight, setLibraryHighlight] = useState(null)
  const loadSerial = useRef(0)
  const [dirtyProject, setDirtyProject] = useState(null)
  // F-1/F-2: every way out of a project with unsaved edits asks first, and the
  // prompt can save (when the dirty panel offers a save handle). One guard for
  // all: the switcher, a tab, the header search, an alert, and a project just
  // onboarded or restored (27/12/2026: the last four left without asking).
  // { target, go }: where to, and how to get there.
  const [pendingNav, setPendingNav] = useState(null)
  // Once you agree to leave, the project view starts afresh. A link into the
  // project already on screen would otherwise leave the edits standing there.
  const [visit, setVisit] = useState(0)
  const leaving = (target, go) => { if (dirtyProject) setPendingNav({ target, go }); else go() }
  // A one-off filter for the Backlog, set by a deep link (the Dashboard's unassigned-work alert).
  const [backlogPreset, setBacklogPreset] = useState(null)
  useEffect(() => { if (tab !== 'backlog') setBacklogPreset(null) }, [tab])
  const dirtySaver = useRef(null)
  const [navSaving, setNavSaving] = useState(false)
  const markDirty = (projectId) => (dirty, saver) => { setDirtyProject(dirty ? projectId : null); dirtySaver.current = dirty ? (saver ?? null) : null }
  // Sahil 02/10: Project Stewardship reopens on the last project the person chose. The
  // choice is kept in the backend (GET/PUT /settings/last-project), never in
  // browser storage (26/08 locked rule). Only a person's choice is saved:
  // the automatic first pick (the remembered project, or All projects when
  // nothing is remembered, Sahil 05/10) is not. It is requested once per app load, right after
  // the first load starts: the dashboard stays the first request (repro-live
  // fails the first GET) and the first pick waits for no extra round trip.
  const lastProject = useRef({ request: null, saved: null, auto: null })
  const rememberedProject = () => {
    const memory = lastProject.current
    memory.request ??= api('/settings/last-project').then(
      (result) => {
        const saved = typeof result?.project_id === 'string' && result.project_id ? result.project_id : null
        memory.saved ??= saved
        return saved
      },
      () => null, // unavailable: open on All projects, as when nothing is remembered
    )
    return memory.request
  }
  // Open until the page goes away. A load a newer one superseded is stale for
  // its tab, but still delivers the project list (below).
  const mounted = useRef(false)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])
  // The switcher's projects are the whole fleet's, not one tab's data. A quick
  // tab switch used to throw them away with the superseded Dashboard load and
  // leave the switcher empty (10/10/2026; the Roadmap test lost that race about
  // 1 run in 10). Then the first pick: the remembered choice (a project still
  // listed, or All projects); otherwise All projects (Sahil 05/10, design d).
  // It never replaces a project someone chose meanwhile, and a list never
  // replaces one from a newer load (an older load can finish last).
  const projectsFrom = useRef(0)
  const adoptProjects = (projects, serial) => {
    if (serial < projectsFrom.current) return
    projectsFrom.current = serial
    const options = sortProjects(projects)
    setProjectOptions(options)
    if (!options.length) return
    rememberedProject().then((saved) => {
      if (!mounted.current) return
      const pick = saved === ALL_PROJECTS || (saved && options.some((option) => option.id === saved)) ? saved : ALL_PROJECTS
      setSelectedProject((chosen) => {
        if (chosen) return chosen
        lastProject.current.auto = pick
        return pick
      })
    })
  }
  useEffect(() => {
    const memory = lastProject.current
    const auto = memory.auto
    memory.auto = null
    if (!selectedProject || selectedProject === auto || selectedProject === memory.saved) return
    memory.saved = selectedProject
    api('/settings/last-project', { method: 'PUT', body: { project_id: selectedProject }, quiet: true }).catch(() => {})
  }, [selectedProject])
  useEffect(() => {
    const timers = new Map()
    const handleToast = (event) => {
      const toast = event.detail
      if (!toast?.id || !toast?.message) return
      setToasts((current) => [...current.slice(-3), toast])
      timers.set(toast.id, window.setTimeout(() => {
        setToasts((current) => current.filter((item) => item.id !== toast.id))
        timers.delete(toast.id)
      }, 5000))
    }
    window.addEventListener(TOAST_EVENT, handleToast)
    return () => {
      window.removeEventListener(TOAST_EVENT, handleToast)
      for (const timer of timers.values()) window.clearTimeout(timer)
    }
  }, [])

  useEffect(() => {
    const serial = ++loadSerial.current
    let current = true
    const nextLoadScope = `${tab}:${selectedProject ?? ''}`
    if (loadScope !== nextLoadScope) {
      setData(null)
      setLoadScope(nextLoadScope)
    }
    setError(null)
    const loader = isAll && (ONE_PROJECT_TABS[tab] || tab === 'workflows')
    ? async () => ({})
    : tab === 'workflows-library'
    ? async () => ({ workflows: (await api('/workflow-library')).workflows ?? [] })
    : tab === 'dashboard'
      ? loadDashboardData
      : (tab === 'roadmap' || tab === 'daily' || tab === 'project-map')
        // These load their own data; the shell only gates the tab.
        ? async () => ({})
      : tab === 'settings'
        ? loadAppSettingsData
      : (tab === 'project' || tab === 'workflows')
        ? () => loadProjectData(selectedProject)
      : tab === 'backlog'
        ? () => loadBacklogData(selectedProject)
      : tab === 'teams'
        ? () => loadTeamsData(selectedProject)
      : tab === 'inbox'
        ? loadInboxData
        : async () => api('/notifications?limit=200')
    const loading = loader()
    // No project picked yet: ask for the remembered one alongside this load.
    if (!selectedProject) rememberedProject()
    askAppearance()
    askArchived()
    loading.then(
      (result) => {
        if (mounted.current && result?.projects) adoptProjects(result.projects, serial)
        if (!current || serial !== loadSerial.current) return
        setData({ tab, projectId: selectedProject, payload: result })
        if (tab === 'dashboard') {
          setCounts({
            approvals: Number(result.inbox?.count ?? result.owed_decisions ?? 0),
            notifications: Number((result.notifications?.notifications ?? []).filter((note) => (note.state ?? (note.acked ? 'seen' : 'new')) === 'new').length),
          })
        } else if (tab === 'inbox') {
          setCounts((previous) => ({ ...previous, approvals: Number(result.count ?? result.items?.length ?? 0) }))
        } else if (tab === 'notifications') {
          setCounts((previous) => ({ ...previous, notifications: Number((result.notifications ?? []).filter((note) => (note.state ?? (note.acked ? 'seen' : 'new')) === 'new').length) }))
        }
      },
      (failure) => { if (current && serial === loadSerial.current) setError({ tab, error: failure }) },
    )
    return () => { current = false }
  }, [tab, selectedProject, requestVersion])

  const refresh = () => setRequestVersion((version) => version + 1)
  // Sahil 04/10 (demo feedback d): the switcher scopes every screen; picking a
  // project (or All projects) keeps you on the screen you are on.
  const selectProject = (projectId) => {
    if (projectId === selectedProject) { if (tab === 'roadmap') showRoadmap(projectId); return }
    leaving(`project:${projectId}`, () => {
      setSelectedProject(projectId)
      if (tab === 'roadmap') showRoadmap(projectId)
    })
  }
  const showAllProjects = () => selectProject(ALL_PROJECTS)
  // Archive (Project > Settings) hides the project everywhere, so the app
  // leaves it for All projects and says where to restore it (11/10/2026).
  const projectArchived = (projectId) => {
    setDirtyProject(null)
    setSelectedProject(ALL_PROJECTS)
    goTab('dashboard')
    refresh()
    emitToast('success', `${projectId} is archived: hidden everywhere, nothing deleted. Restore it any time from ${RESTORE_FROM}.`)
  }
  // Restored from the switcher's list: the lists refresh and the project opens.
  const projectRestored = (projectId) => {
    refresh()
    setArchivedOpen(false)
    leaving(`project:${projectId}`, () => goTab('project', { project: projectId, entryView: 'overview' }))
  }
  // opts.entryView / opts.project let a guarded switch land on a specific
  // project view (or owner project) once the unsaved-changes prompt clears.
  const goTab = (next, opts = {}) => {
    if (opts.project) setSelectedProject(opts.project)
    if (next === 'project') { setProjectEntryView(opts.entryView ?? 'overview'); setPendingWorkflow(opts.workflow ?? null) }
    if (next === 'workflows') setLibraryHighlight(opts.highlight ?? null)
    // The Roadmap follows the switcher; "View in Roadmap" moves the switcher too.
    if (next === 'roadmap' && opts.roadmapScope) setSelectedProject(opts.roadmapScope === 'all' ? ALL_PROJECTS : opts.roadmapScope)
    if (next === 'roadmap') showRoadmap(opts.roadmapScope ?? selectedProject)
    if (next === 'dashboard') setDashboardHomeVersion((value) => value + 1)
    if (next === 'daily') showDaily()
    setTab(next)
  }
  const requestTab = (next, opts = {}) => {
    if (next === tab) goTab(next, opts)
    else leaving(`tab:${next}`, () => goTab(next, opts))
  }
  const cancelNav = () => setPendingNav(null)
  const continueNav = () => {
    const nav = pendingNav
    setPendingNav(null)
    setDirtyProject(null); dirtySaver.current = null
    setVisit((count) => count + 1)
    nav?.go()
  }
  const saveThenNavigate = async () => {
    if (!dirtySaver.current) return
    setNavSaving(true)
    const ok = await dirtySaver.current()
    setNavSaving(false)
    if (ok === true) continueNav()
    // 'look': the board needs a look first, and it is behind this prompt.
    else if (ok === 'look') cancelNav()
  }
  useDialogFocusManager(pendingNav ? '[data-project-switch-confirm] .dockyard-modal' : null)
  const dismissToast = (id) => setToasts((current) => current.filter((toast) => toast.id !== id))
  // The backend answers { project }, not { project_id }. Reading the wrong one
  // left All projects on screen after every onboarding (24/12/2026).
  const completeOnboarding = (result) => {
    setOnboarding(null)
    leaving(`project:${result?.project}`, () => goTab('project', { project: result?.project }))
  }
  // A board just saved is the newest copy there is: the page holds it until the
  // refresh lands. A save that finishes after a project switch is not for this page.
  const canvasSaved = (projectId, canvas) => setData((previous) => (
    previous?.payload?.project?.id === projectId ? { ...previous, payload: { ...previous.payload, canvas } } : previous))
  const acknowledge = (id) => {
    setData((previous) => {
      if (previous?.tab !== 'notifications' || !previous.payload?.notifications) return previous
      return {
        ...previous,
        payload: {
          ...previous.payload,
          notifications: previous.payload.notifications.map((note) => note.id === id ? { ...note, acked: true, state: 'seen' } : note),
        },
      }
    })
    setCounts((previous) => ({ ...previous, notifications: Math.max(0, Number(previous.notifications ?? 1) - 1) }))
  }
  // P6.4 (review R3): notifications deep-link to the EXACT object. Open
  // navigates only — ack stays separate from resolution (P6.5). Exact
  // targets: s2:work/<ref> opens the project the ref belongs to AND the
  // ref's detail drawer; s1:project/<id> opens that exact project or
  // surfaces an explicit error state (never a silent different project);
  // s6:initiative/<ref> / s4 open the approval inbox focused on the ref.
  const [deepLinkNotice, setDeepLinkNotice] = useState(null)
  const [inboxFocusRef, setInboxFocusRef] = useState(null)
  // Navigation from a notification, inbox row or fleet item. ``owner`` is the
  // project that row belongs to; the link itself never names one, so without
  // it an object opened from "All projects" had no project to render against.
  // The routing decision lives in ./deep-link.js so it can be tested without
  // a mounted screen; this applies it.
  const openDeepLink = (link, owner) => {
    const target = resolveDeepLink({
      link,
      owner,
      projectContext: data?.payload?.projectContext ?? {},
      projects: data?.payload?.projects ?? [],
      selectedProject,
    })
    if (!target) return
    const go = () => {
      if (target.notice !== undefined) setDeepLinkNotice(target.notice)
      if (target.focusRef !== undefined) setInboxFocusRef(target.focusRef)
      if (target.project !== undefined) setSelectedProject(target.project)
      if (target.entryView !== undefined) setProjectEntryView(target.entryView)
      if (target.workRef !== undefined) setPendingWorkRef(target.workRef)
      if (target.backlogPreset) setBacklogPreset({ ...target.backlogPreset, at: Date.now() })
      if (target.tab === 'daily') showDaily(target.problem)
      setTab(target.tab)
    }
    leaving(target.tab === 'project' ? `project:${target.project}` : `tab:${target.tab}`, go)
  }

  const payload = data?.tab === tab && data.projectId === selectedProject ? data.payload : null
  const scoped = useMemo(() => {
    if (!payload || isAll || !selectedProject) return null
    if (tab === 'dashboard') return scopeDashboard(payload, selectedProject)
    if (tab === 'inbox') return scopeInbox(payload, selectedProject)
    return null
  }, [payload, tab, selectedProject, isAll])
  const scopeLabel = isAll ? 'All projects' : projectName(projectOptions.find((project) => project.id === selectedProject) ?? { id: selectedProject })
  const scopeNote = (hidden, noun) => (!isAll && selectedProject
    ? jsx(ScopeNote, { name: scopeLabel, hidden, noun, onShowAll: showAllProjects }, 'scope-note') : null)
  const activeError = error?.tab === tab ? error.error : null
  let content
  if (isAll && ONE_PROJECT_TABS[tab]) {
    content = jsx(ProjectChooser, { projects: projectOptions, screen: ONE_PROJECT_TABS[tab], onPick: selectProject, onNewProject: openNewProject, onOnboardExisting: openOnboardExisting })
  } else if (activeError) {
    content = jsx(ErrorState, { error: activeError, onRetry: refresh })
  } else if (!payload) {
    content = jsx(LoadingState, {})
  } else if (tab === 'dashboard') {
    content = jsxs(Fragment, { children: [
      scopeNote(scoped?.hidden ?? 0, 'items that need you'),
      jsx(DashboardView, { view: scoped?.view ?? payload, onInbox: () => setTab('inbox'), onRefresh: refresh, onOpen: openDeepLink, resetView: dashboardHomeVersion }, 'dashboard'),
    ] })
  } else if (tab === 'project') {
    content = jsx(ProjectDashboard, {
      view: payload,
      initialView: projectEntryView,
      onSelectProject: selectProject,
      onProjectDirty: markDirty(payload.project?.id ?? null),
      onRefresh: refresh,
      onOpenLibrary: (opts) => requestTab('workflows', { highlight: opts?.highlight }),
      openWorkflow: pendingWorkflow,
      onOpenWorkflowDone: () => setPendingWorkflow(null),
      onOpenRoadmap: () => requestTab('roadmap', { roadmapScope: payload.project?.id }),
      // C1: the header strip's attention drawer opens approvals in the inbox.
      onOpenLink: openDeepLink,
      pendingWorkRef,
      onPendingWorkConsumed: () => setPendingWorkRef(null),
      notice: deepLinkNotice,
      onArchived: projectArchived,
      onCanvasSaved: canvasSaved,
      appTheme: themeMode(appearance.theme, hostDark),
    }, `project:${payload.project?.id ?? payload.missingProject ?? 'none'}:${visit}`)
  } else if (tab === 'settings') {
    // Sahil 04/10 (demo feedback e): App settings. Project settings stay in the project.
    content = jsx(AppSettingsView, {
      view: payload,
      selectedProject: isAll ? null : selectedProject,
      appearance,
      onAppearance: changeAppearance,
      onOpenProjectSettings: () => requestTab('project', { entryView: 'settings' }),
      onForgetProject: () => { lastProject.current.saved = null },
      onRefresh: refresh,
    }, 'app-settings')
  } else if (tab === 'workflows') {
    // Option A (Sahil 28/09): the top Workflows tab IS the library. Project
    // workflows live under Project > Workflows. Enablement and runs act on the
    // project selected in the global picker, never an implicit first project.
    content = jsx(WorkflowLibraryView, {
      projectId: isAll ? null : selectedProject,
      projectLabel: isAll ? null : scopeLabel,
      highlight: libraryHighlight,
      onOpenBuilder: (row, extra = {}) => {
        // Quan M1: guarded like every other tab switch (no silent loss of edits).
        // A project row opens that workflow (it used to open the first one);
        // one just made there brings its AI conversation along.
        const owner = row?.owner_project_id
        if (extra.created) refresh()
        const workflow = row?.scope === 'project' ? { project: owner ?? selectedProject, name: row.name, conversation: extra.conversation ?? null, checks: extra.checks ?? null } : undefined
        requestTab('project', { entryView: 'workflows', project: owner && owner !== selectedProject ? owner : undefined, workflow })
      },
    }, `workflow-library:${isAll ? 'all' : selectedProject ?? 'none'}`)
  } else if (tab === 'roadmap') {
    // The view owns its scope after mounting; the shell re-mounts it (new
    // version key) for "View in Roadmap", the tab bar (All) and the picker.
    // Sahil 04/10 (demo feedback d, f): the Roadmap follows the switcher; its
    // own picker is gone.
    const roadmapScope = isAll || !selectedProject ? 'all' : selectedProject
    content = jsxs(Fragment, { children: [
      scopeNote(0, 'items'),
      jsx(RoadmapView, {
        initialScope: roadmapScope,
        onRefresh: refresh,
        onOpen: ({ project, entryView, workRef }) => {
          if (workRef) setPendingWorkRef(workRef)
          requestTab('project', { project, entryView })
        },
      }, `roadmap:${roadmapScope}:${roadmap.version}`),
    ] })
  } else if (tab === 'daily') {
    // Every GitHub project the user watches, whichever project the switcher is on.
    content = jsx(DailyCheckView, { problem: daily.problem, onOpenSettings: () => requestTab('settings'), onLeave: () => requestTab('dashboard') }, `daily:${daily.version}`)
  } else if (tab === 'project-map') {
    // The project map (ROADMAP item 4): picks its own project and reads its own
    // endpoint; the shell only gates the tab.
    content = jsx(ProjectMapView, {}, 'project-map')
  } else if (tab === 'backlog') {
    content = jsx(BacklogView, { view: payload, onRefresh: refresh, preset: backlogPreset?.projectId === selectedProject ? backlogPreset : null })
  } else if (tab === 'teams') {
    content = jsx(TeamsView, { view: payload, onRefresh: refresh })
  } else if (tab === 'inbox') {
    content = jsxs(Fragment, { children: [
      scopeNote(scoped?.hidden ?? 0, 'approvals'),
      jsx(InboxView, { view: scoped?.view ?? payload, onRefresh: refresh, focusRef: inboxFocusRef, onOpenProject: openDeepLink }, 'inbox'),
    ] })
  } else {
    content = jsxs(Fragment, { children: [
      scopeNote(hiddenNotifications(payload, selectedProject), 'notifications'),
      jsx(NotificationsView, { view: payload, scopeProjectId: isAll ? null : selectedProject, onRefresh: refresh, onAcknowledged: acknowledge, onOpen: openDeepLink, onOpenSettings: () => requestTab('settings') }, 'notifications'),
    ] })
  }

  const theme = themeById(appearance.theme)
  return jsxs('div', {
    ref: setRootElement,
    className: 'dockyard-root',
    'data-theme': themeMode(theme.id, hostDark),
    'data-dy-theme': theme.id,
    'data-dy-host': hostDesktop ? 'hermes-desktop' : undefined,
    'data-dy-art': theme.art ? 'true' : undefined,
    'data-dy-font': appearance.font !== DEFAULT_FONT ? appearance.font : undefined,
    style: hostAccent
      ? { '--dy-host-action': hostAccent.fill, '--dy-host-on-action': hostAccent.ink }
      : undefined,
    children: [
    jsxs('div', { className: 'dockyard-shell', children: [
      jsx(ConsoleBar, { tab, counts, projects: projectOptions, selectedProject, onProjectChange: selectProject,
        onTab: requestTab, onNewProject: openNewProject, onOnboardExisting: openOnboardExisting, onOpen: openDeepLink,
        archivedCount, onOpenArchived: () => setArchivedOpen(true) }),
      jsx('main', {
        id: 'dockyard-panel',
        role: 'tabpanel',
        'aria-labelledby': `dockyard-tab-${tab}`,
        children: content,
      }),
    ]}),
    jsx(ToastRegion, { toasts, onDismiss: dismissToast }),
    pendingNav ? jsxs('section', { className: 'dockyard-modal-layer', 'data-project-switch-confirm': true, 'data-nav-target': pendingNav.target, children: [
      jsxs('div', { className: 'dockyard-modal', role: 'alertdialog', 'aria-modal': true, 'aria-label': 'Unsaved changes',
        onKeyDown: (event) => { if (event.key === 'Escape' && !navSaving) { event.stopPropagation(); cancelNav() } }, children: [
        jsx('h2', { children: 'Unsaved changes' }),
        jsx('p', { children: `This project has unsaved changes. ${dirtySaver.current ? 'Save them and continue, discard them, or cancel to keep editing.' : 'Discard them to continue, or cancel to keep editing.'}` }),
        jsxs('div', { className: 'dockyard-modal-actions', children: [
          jsx(Button, { action: 'nav-cancel', disabled: navSaving, onClick: cancelNav, children: 'Cancel' }),
          jsx(Button, { variant: 'danger', action: 'nav-discard', disabled: navSaving, onClick: continueNav, children: 'Discard' }),
          dirtySaver.current ? jsx(Button, { variant: 'primary', action: 'nav-save', disabled: navSaving, onClick: saveThenNavigate, children: navSaving ? 'Saving...' : 'Save and continue' }) : null,
        ]}),
      ]}),
    ]}) : null,
    archivedOpen ? jsx(ArchivedProjectsDialog, { onClose: () => setArchivedOpen(false), onRestored: projectRestored, onCount: setArchivedCount }) : null,
    onboarding ? jsx(OnboardingWizard, { intent: onboarding, onClose: () => setOnboarding(null), onComplete: completeOnboarding }) : null,
  ]})
}
