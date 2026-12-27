// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
//
// Workflows (Sahil's pick, 07/10/2026): New workflow opens this dialog, from
// the builder and from the Workflows tab alike. It asks first where the
// workflow lives (Sahil 08/10/2026): this project, or global (every project
// can use it, once turned on there). Then come the ways in: blank, a template
// or an import. The AI is a fourth, shown only with the previews: describe,
// read its plan, answer its questions, then Create workflow; the conversation
// then carries on in the AI sidebar beside the canvas. Nothing is saved until
// Create workflow.
//
// Use a template offers the 30 built-in templates (builtin-templates.json)
// on five tabs, then a Saved tab
// for the ones in the library. A built-in names no bot: it asks who does the
// work and who checks it, and warns when one bot would check its own work.
import { useState } from '../../runtime/react.js'
import { useEffect } from '../../runtime/react.js'
import { jsxs } from '../../runtime/react.js'
import { jsx } from '../../runtime/react.js'
import { Button } from '../../lib/ui.js'
import { useDialogFocusManager } from '../../lib/ui.js'
import { practiceDraft } from './standins.js'
import { answerQuestion } from './standins.js'
import { readImport } from './standins.js'
import { uniqueName } from './standins.js'
import { previewsShown } from './standins.js'
import { TemplatePicker } from './shared.js'
import { StepsPreview } from './shared.js'
import BUILTINS from './builtin-templates.json'
import { ImportResult } from './shared.js'
import { AiPlan } from './shared.js'
import { PracticeAiNote } from './shared.js'
import { PreviewTag } from './shared.js'

export const WAYS = Object.freeze([
  { way: 'blank', title: 'Start blank', text: 'An empty workflow with one step.' },
  { way: 'template', title: 'Use a template', text: 'Start from one of 30 built-in templates, or one saved in your library.' },
  { way: 'import', title: 'Import', text: 'Paste a workflow, or choose a file.' },
  { way: 'ai', title: 'Describe it to the AI', text: 'Say what you want. The AI explains its plan and drafts the steps.' },
])
// Where a new workflow lives. A global one is kept in the library (the
// Workflows tab); each project turns it on before it runs there.
export const SCOPES = Object.freeze([
  { scope: 'project', title: 'This project', text: 'Only this project uses it. It opens on the canvas, ready to build.' },
  { scope: 'global', title: 'Global', text: 'Every project can use it, once turned on there. It is kept on the Workflows tab.' },
])
export const AI_EXAMPLES = Object.freeze(['Fix a bug until the tests pass', 'Prepare a weekly release', 'Research a topic and write a summary'])

export function NameField({ value, onChange, error }) {
  return jsxs('label', { className: 'dy-wfd-field', children: [
    jsx('span', { children: 'Workflow name' }),
    jsx('input', { value, 'data-wfd-name': true, 'aria-invalid': error ? 'true' : 'false', 'aria-describedby': error ? 'wfd-name-error' : undefined, onChange: (e) => onChange(e.target.value) }),
    error ? jsx('span', { className: 'dy-wfd-error', id: 'wfd-name-error', 'data-wfd-name-error': true, children: error }) : null,
  ] })
}

export async function readFileText(file) {
  if (!file) return ''
  if (typeof file.text === 'function') return file.text()
  return new Promise((resolve, reject) => { const r = new FileReader(); r.onload = () => resolve(String(r.result ?? '')); r.onerror = reject; r.readAsText(file) })
}

// A built-in template's steps with the bots picked on use: the checker takes
// its check steps, the worker takes the other steps; sign-offs stay yours.
export function builtinNodes(template, whoWorks, whoChecks) {
  const checks = new Set(template.check_steps ?? [])
  return template.nodes.map((n) => {
    if (n.kind === 'gate' || n.human_gate) return { ...n }
    const who = checks.has(n.id) ? whoChecks : whoWorks
    return who ? { ...n, phase_team: who } : { ...n }
  })
}

function TemplateDetail({ pick, members, whoWorks, whoChecks, onWorks, onChecks }) {
  const t = pick.item
  if (pick.source === 'library') return jsxs('div', { className: 'dy-wfd-tpl-detail', 'data-wfd-template-detail': t.name, children: [
    jsx('strong', { children: t.name }),
    jsx(StepsPreview, { nodes: t.definition?.nodes ?? [] }),
  ] })
  const checks = new Set(t.check_steps)
  const roleOf = (n) => (checks.has(n.id) ? 'checker' : 'worker')
  const choose = (label, value, onChange, attr) => jsxs('label', { children: [
    jsx('span', { children: label }),
    jsx('select', { value, [attr]: true, onChange: (e) => onChange(e.target.value), children: [jsx('option', { value: '', children: 'Decide later' }, ''), ...members.map((m) => jsx('option', { value: m, children: m }, m))] }),
  ] })
  const same = Boolean(whoWorks) && whoWorks === whoChecks && checks.size > 0
  return jsxs('div', { className: 'dy-wfd-tpl-detail', 'data-wfd-template-detail': t.name, children: [
    jsxs('div', { className: 'dy-wfd-tpl-detail-head', children: [jsx('strong', { children: t.title }), jsx('span', { children: t.summary })] }),
    jsx(StepsPreview, { nodes: t.nodes, roleOf }),
    jsx('span', { className: 'dy-wfd-based-on', 'data-wfd-based-on': true, children: `Based on ${t.based_on}.` }),
    jsxs('div', { className: 'dy-wfd-row', children: [
      choose('Who does the work?', whoWorks, onWorks, 'data-wfd-who-works'),
      checks.size ? choose('Who checks it?', whoChecks, onChecks, 'data-wfd-who-checks') : null,
    ] }),
    same ? jsx('span', { className: 'dy-wfd-warning', role: 'status', 'data-wfd-same-bot': true, children: `${whoWorks} checks its own work here. A different checker catches more, so pick another bot if you can.` }) : null,
  ] })
}

function ScopeLine({ scope, project, disabled, onChange }) {
  return jsxs('div', { className: 'dy-wfd-scope-line', 'data-wfd-scope-chosen': scope, children: [
    jsx('span', { children: 'Saving to' }),
    jsx('strong', { children: scope === 'global' ? 'Global: every project can use it' : `This project: ${project?.name ?? project?.id ?? ''}` }),
    jsx(Button, { small: true, action: 'wfd-scope-change', disabled, onClick: onChange, children: 'Change' }),
  ] })
}

// project: { id, name } or null (no project picked: only Global is open).
// taken: the names in use, { project: [...], global: [...] }; a list still
// loading is null, and Create waits for it (the library would add a version
// to a global name that exists, so the dialog must know them).
export function NewWorkflowDialog({ project, taken, templates, members, onCreate, onClose }) {
  const [scope, setScope] = useState(null)
  const [way, setWay] = useState('scope')
  const [name, setName] = useState('')
  const [first, setFirst] = useState('Step 1')
  // The picked template: { source: 'builtin' | 'library', item }.
  const [template, setTemplate] = useState(null)
  const [whoWorks, setWhoWorks] = useState('')
  const [whoChecks, setWhoChecks] = useState('')
  // Picking a template folds the list away, so its steps, the two questions,
  // the name and Create fit the window; "All templates" brings the list back.
  const [browsing, setBrowsing] = useState(true)
  const [importText, setImportText] = useState('')
  const [imported, setImported] = useState(null)
  const [describe, setDescribe] = useState('')
  const [aiDraft, setAiDraft] = useState(null)
  const [aiError, setAiError] = useState(null)
  const [nameError, setNameError] = useState(null)
  const [stepError, setStepError] = useState(null)
  const [wayError, setWayError] = useState(null)
  const [serverError, setServerError] = useState(null)
  const [busy, setBusy] = useState(false)
  useDialogFocusManager(`[data-wfd-new-dialog="${way}"]`)
  useEffect(() => {
    const onKey = (event) => { if (event.key === 'Escape' && !busy) onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, onClose])
  const go = (next) => { setWay(next); setServerError(null); setNameError(null); setWayError(null) }
  const takenNames = (scope && taken?.[scope]) || []
  const pickScope = (next) => { setScope(next); go('choose') }
  const checkName = () => {
    const clean = name.trim()
    const problem = !clean ? 'Give the workflow a name.' : takenNames.includes(clean) ? `"${clean}" already exists. Pick another name.` : null
    setNameError(problem)
    return problem ? null : clean
  }
  const nodesNow = () => {
    if (way === 'blank') return first.trim() ? [{ id: 'step-1', title: first.trim(), depends_on: [], human_gate: false, kind: 'task' }] : null
    if (way === 'template') return !template ? null : template.source === 'library' ? template.item.definition?.nodes ?? null : builtinNodes(template.item, whoWorks, whoChecks)
    if (way === 'import') return imported && imported.kind !== 'invalid' ? imported.nodes : null
    if (way === 'ai') return aiDraft?.nodes ?? null
    return null
  }
  // Create workflow stays enabled: pressed too early, it says what is missing
  // (a disabled button gives no reason).
  const create = async () => {
    const missing = way === 'template' && !template ? 'Pick a template first.'
      : way === 'import' && !(imported && imported.kind !== 'invalid') ? (imported ? 'This text cannot be imported. Fix it first.' : 'Press Check it first.')
        : way === 'ai' && !aiDraft ? 'Press Draft it first.' : null
    setWayError(missing)
    if (missing) return
    if (!taken?.[scope]) { setWayError('Still checking which names are in use. Try again in a moment.'); return }
    if (way === 'blank' && !first.trim()) setStepError('Name the first step.')
    else setStepError(null)
    const clean = checkName()
    const nodes = nodesNow()
    if (!clean || !nodes) return
    setBusy(true); setServerError(null)
    try {
      await onCreate({ scope, name: clean, nodes, checks: way === 'ai' ? aiDraft.checks : null, conversation: way === 'ai' ? { describe: describe.trim(), plan: aiDraft } : null })
    } catch (failure) {
      setServerError(`Couldn't create it: ${String(failure?.message ?? failure).replace(/^\d{3}:\s*/, '')}`)
      setBusy(false)
    }
  }
  const pickTemplate = (pick) => { setTemplate(pick); setName(uniqueName(pick.item.name, takenNames)); setNameError(null); setWayError(null); setBrowsing(false) }
  const check = (text) => {
    const result = readImport(text)
    setImported(result)
    if (result.kind !== 'invalid' && result.name) setName(uniqueName(result.name, takenNames))
  }
  const draft = (text) => {
    const result = practiceDraft(text, members)
    if (result.error) { setAiError(result.error); setAiDraft(null); return }
    setAiError(null); setAiDraft(result); setName(uniqueName(result.name, takenNames))
  }
  const body = () => {
    if (way === 'scope') return jsx('div', { className: 'dy-wfd-ways dy-wfd-scopes', role: 'group', 'aria-label': 'Where it lives', children: SCOPES.map((s) => {
      const off = s.scope === 'project' && !project
      return jsxs('button', { type: 'button', 'data-wfd-scope': s.scope, disabled: off, onClick: () => pickScope(s.scope), children: [
        jsxs('strong', { children: [s.title, s.scope === 'project' && project ? jsx('span', { className: 'dy-wfd-scope-name', children: project.name ?? project.id }) : null] }),
        jsx('span', { children: off ? 'Pick a project in the switcher first.' : s.text }),
      ] }, s.scope)
    }) })
    if (way === 'choose') return jsx('div', { className: 'dy-wfd-ways', children: WAYS.filter((w) => w.way !== 'ai' || previewsShown()).map((w) => jsxs('button', { type: 'button', 'data-wfd-way': w.way, onClick: () => go(w.way), children: [
      jsxs('strong', { children: [w.title, w.way === 'ai' ? jsx(PreviewTag, { children: 'Practice AI' }) : null] }),
      jsx('span', { children: w.text }),
    ] }, w.way)) })
    if (way === 'blank') return jsxs('div', { className: 'dy-wfd-way-body', children: [
      jsx(NameField, { value: name, onChange: setName, error: nameError }),
      jsxs('label', { className: 'dy-wfd-field', children: [
        jsx('span', { children: 'First step' }),
        jsx('input', { value: first, 'data-wfd-first-step': true, 'aria-invalid': stepError ? 'true' : 'false', onChange: (e) => setFirst(e.target.value) }),
        stepError ? jsx('span', { className: 'dy-wfd-error', 'data-wfd-step-error': true, children: stepError }) : null,
      ] }),
    ] })
    if (way === 'template') return template && !browsing
      ? jsxs('div', { className: 'dy-wfd-way-body', children: [
        jsx('div', { children: jsx(Button, { small: true, action: 'wfd-template-change', onClick: () => setBrowsing(true), children: '← All templates' }) }),
        jsx(TemplateDetail, { pick: template, members, whoWorks, whoChecks, onWorks: setWhoWorks, onChecks: setWhoChecks }),
        jsx(NameField, { value: name, onChange: setName, error: nameError }),
      ] }, 'picked')
      : jsx('div', { className: 'dy-wfd-way-body', children: jsx(TemplatePicker, { builtins: BUILTINS.templates, groups: BUILTINS.groups, saved: templates, value: template, onPick: pickTemplate }) }, 'browse')
    if (way === 'import') return jsxs('div', { className: 'dy-wfd-way-body', children: [
      jsxs('label', { className: 'dy-wfd-field', children: [
        jsx('span', { children: 'Paste the workflow' }),
        jsx('textarea', { rows: 5, value: importText, 'data-wfd-import-text': true, placeholder: 'A Project Stewardship export, an n8n workflow or a GitHub Actions file.', onChange: (e) => { setImportText(e.target.value); setImported(null) } }),
      ] }),
      jsxs('div', { className: 'dy-wfd-row', children: [
        jsxs('label', { className: 'dy-wfd-file', children: [jsx('span', { children: 'or choose a file' }), jsx('input', { type: 'file', accept: '.json,.yaml,.yml,.txt', 'data-wfd-import-file': true, onChange: async (e) => { const text = await readFileText(e.target.files?.[0]); setImportText(text); check(text) } })] }),
        jsx(Button, { small: true, action: 'wfd-import-check', onClick: () => check(importText), children: 'Check it' }),
      ] }),
      jsx(ImportResult, { result: imported }),
      imported?.kind === 'invalid' && previewsShown() ? jsx(Button, { small: true, action: 'wfd-import-to-ai', onClick: () => { go('ai'); setDescribe(importText.slice(0, 400)) }, children: 'Describe it to the AI instead' }) : null,
      imported && imported.kind !== 'invalid' ? jsx(NameField, { value: name, onChange: setName, error: nameError }) : null,
    ] })
    return jsxs('div', { className: 'dy-wfd-way-body', children: [
      jsx(PracticeAiNote, {}),
      aiDraft ? null : jsxs('label', { className: 'dy-wfd-field', children: [
        jsx('span', { children: 'What should this workflow do?' }),
        jsx('textarea', { rows: 3, value: describe, 'data-wfd-ai-describe': true, 'aria-invalid': aiError ? 'true' : 'false', placeholder: 'e.g. When a test fails, find the bug, fix it until the tests pass, and ask me before merging.', onChange: (e) => setDescribe(e.target.value) }),
        aiError ? jsx('span', { className: 'dy-wfd-error', 'data-wfd-ai-error': true, children: aiError }) : null,
      ] }),
      aiDraft ? null : jsx('div', { className: 'dy-wfd-chips', role: 'group', 'aria-label': 'Examples', children: AI_EXAMPLES.map((text) => jsx('button', { type: 'button', 'data-wfd-ai-example': text, onClick: () => setDescribe(text), children: text }, text)) }),
      aiDraft ? null : jsx(Button, { action: 'wfd-ai-draft', variant: 'primary', onClick: () => draft(describe), children: 'Draft it' }),
      aiDraft ? jsx(AiPlan, { draft: aiDraft, onAnswer: (id, value) => setAiDraft(answerQuestion(aiDraft, id, value)) }) : null,
      aiDraft ? jsx(Button, { small: true, action: 'wfd-ai-redescribe', onClick: () => setAiDraft(null), children: 'Change the description' }) : null,
      aiDraft ? jsx(NameField, { value: name, onChange: setName, error: nameError }) : null,
    ] })
  }
  const heading = way === 'scope' ? 'Where should it live?' : way === 'choose' ? 'How do you want to start?' : WAYS.find((w) => w.way === way).title
  const atStart = way === 'scope' || way === 'choose'
  return jsx('section', { className: 'dockyard-modal-layer', 'data-wfd-new-dialog': way, onClick: (event) => { if (event.target === event.currentTarget && !busy) onClose() }, children:
    jsxs('div', { className: 'dockyard-modal dy-wfd-modal dy-wfd-new', role: 'dialog', 'aria-modal': true, 'aria-labelledby': 'wfd-new-title', children: [
      jsxs('div', { className: 'dockyard-modal-head', children: [
        jsxs('div', { children: [jsx('h2', { id: 'wfd-new-title', children: 'New workflow' }), jsx('p', { children: heading })] }),
        jsx(Button, { small: true, action: 'wfd-new-close', ariaLabel: 'Close', disabled: busy, onClick: onClose, children: '×' }),
      ] }),
      way === 'scope' ? null : jsx(ScopeLine, { scope, project, disabled: busy, onChange: () => go('scope') }),
      body(),
      serverError ? jsx('p', { className: 'dy-wfd-error', role: 'alert', 'data-wfd-create-error': true, children: serverError }) : null,
      wayError ? jsx('p', { className: 'dy-wfd-error', role: 'alert', 'data-wfd-way-error': true, children: wayError }) : null,
      atStart ? null : jsx('p', { className: 'dockyard-meta', children: 'Nothing is saved until you press Create workflow.' }),
      jsxs('div', { className: 'dockyard-modal-actions', children: [
        atStart ? jsx(Button, { action: 'wfd-new-cancel', onClick: onClose, children: 'Cancel' }) : jsx(Button, { action: 'wfd-new-back', disabled: busy, onClick: () => go('choose'), children: '← All ways in' }),
        atStart ? null : jsx(Button, { action: 'wfd-create', variant: 'primary', disabled: busy, onClick: create, children: busy ? 'Creating…' : 'Create workflow' }),
      ] }),
    ] }) })
}
