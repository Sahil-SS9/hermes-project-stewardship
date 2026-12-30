// GENERATED-STRUCTURE: hand-edited Desktop module. The project map tab's styles only (ROADMAP item 4, "See your
// project"). Appended where DOCKYARD_CSS is used (runtime/context.js), same rule as the other per-screen blocks.
// Every colour comes from the shell's --dy-* tokens, so light, dark and every theme work unchanged. The accent is
// for the one thing to do (Make a task). It answers to the width of its own panel, not the window's.
export const PROJECT_MAP_CSS = `
.dockyard-root .dy-map-root { --pm-quiet: color-mix(in oklab, var(--dy-text) 84%, var(--dy-surface)); --pm-line: var(--dy-border); --pm-paper: color-mix(in oklab, var(--dy-bg) 62%, var(--dy-surface)); container: dy-map / inline-size; max-width: 1500px; margin: 0 auto; padding-bottom: 40px; }
.dockyard-root .dy-map-root :is(h1, h2, h3, p, ul, ol, dl, dd) { margin: 0; padding: 0; } .dockyard-root .dy-map-root :is(ul, ol) { list-style: none; }
.dockyard-root .dy-map-root :is(button, a):focus-visible { outline: 2px solid var(--dy-focus); outline-offset: 2px; }
.dockyard-root .dy-map-root .dy-map-textlink { min-height: 28px; padding: 2px 0; border: 0; background: none; color: var(--dy-text); font: inherit; font-size: 14px; font-weight: 550; text-align: left; text-decoration: underline; text-underline-offset: 4px; text-decoration-color: var(--dy-control-border); cursor: pointer; } .dockyard-root .dy-map-root .dy-map-textlink:hover { text-decoration-color: currentColor; } .dockyard-root .dy-map-root .dy-map-textlink:disabled { color: var(--dy-text-2); text-decoration-color: transparent; cursor: default; }

/* the headline and the two ways of seeing one project */
.dockyard-root .dy-map-root .dy-map-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 14px 40px; margin: 2px 2px 16px; }
.dockyard-root .dy-map-root h1 { font-size: 34px; line-height: 1.14; letter-spacing: -.035em; font-weight: 700; text-wrap: balance; overflow-wrap: anywhere; }
.dockyard-root .dy-map-root h1.dy-map-path { font-family: ui-monospace, monospace; font-size: 24px; font-weight: 620; letter-spacing: -.01em; }
.dockyard-root .dy-map-root .dy-map-lede { max-width: 74ch; margin-top: 9px; font-size: 16px; line-height: 1.5; color: var(--pm-quiet); text-wrap: pretty; }
.dockyard-root .dy-map-root .dy-map-viewswitch { display: flex; flex: none; gap: 6px; }
.dockyard-root .dy-map-root .dy-map-switch { min-height: 34px; padding: 4px 14px; border: 1px solid var(--dy-control-border); border-radius: 9px; background: none; color: var(--dy-text); font: inherit; font-size: 14px; font-weight: 600; cursor: pointer; } .dockyard-root .dy-map-root .dy-map-switch:hover { background: color-mix(in oklab, var(--dy-text) 6%, var(--dy-surface)); } .dockyard-root .dy-map-root .dy-map-switch.dy-map-on { border-color: var(--dy-text); background: var(--dy-text); color: var(--dy-on-action); }
.dockyard-root .dy-map-root .dy-map-back { margin: 0 0 12px 2px; }

/* the honest notes above the body: how parts were named, what could not be read, what was left alone */
.dockyard-root .dy-map-root .dy-map-notes { display: grid; gap: 8px; margin: 0 2px 20px; }
.dockyard-root .dy-map-root .dy-map-note { font-size: 13.5px; line-height: 1.5; color: var(--pm-quiet); }
.dockyard-root .dy-map-root .dy-map-notice { padding: 12px 15px; border: 1px solid var(--dy-control-border); border-radius: 11px; background: var(--dy-surface); font-size: 14px; line-height: 1.5; } .dockyard-root .dy-map-root .dy-map-notice .dy-map-textlink { margin-left: 10px; }
.dockyard-root .dy-map-root .dy-map-notice.dy-map-off { border-color: var(--pm-line); background: var(--pm-paper); color: var(--pm-quiet); }

/* sections and the empty state */
.dockyard-root .dy-map-root .dy-map-section { margin: 30px 0 12px; font-size: 15.5px; line-height: 1.4; font-weight: 650; } .dockyard-root .dy-map-root .dy-map-section:first-of-type { margin-top: 6px; }
.dockyard-root .dy-map-root .dy-map-sub { margin: 26px 0 9px; font-size: 15.5px; line-height: 1.4; font-weight: 650; }
.dockyard-root .dy-map-root .dy-map-empty { font-size: 14px; line-height: 1.5; color: var(--dy-text-2); }

/* the chooser */
.dockyard-root .dy-map-root .dy-map-project-list { display: grid; gap: 8px; margin-top: 18px; }
.dockyard-root .dy-map-root .dy-map-project { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 4px 14px; width: 100%; padding: 15px 18px; border: 1px solid var(--dy-control-border); border-radius: 12px; background: none; color: var(--dy-text); font: inherit; text-align: left; cursor: pointer; } .dockyard-root .dy-map-root .dy-map-project:hover { background: color-mix(in oklab, var(--dy-text) 5%, var(--dy-surface)); } .dockyard-root .dy-map-root .dy-map-project[data-state="unavailable"] { cursor: default; opacity: .72; } .dockyard-root .dy-map-root .dy-map-project[data-state="unavailable"]:hover { background: none; }
.dockyard-root .dy-map-root .dy-map-project-name { font-size: 16px; font-weight: 650; letter-spacing: -.015em; overflow-wrap: anywhere; }
.dockyard-root .dy-map-root .dy-map-badge { justify-self: end; padding: 1px 9px; border-radius: 6px; font-size: 12px; line-height: 19px; font-weight: 600; white-space: nowrap; } .dockyard-root .dy-map-root .dy-map-badge.dy-map-ok { background: color-mix(in oklab, var(--dy-text) 12%, var(--dy-surface)); color: var(--dy-text); } .dockyard-root .dy-map-root .dy-map-badge.dy-map-off { background: var(--pm-paper); color: var(--pm-quiet); }

/* parts, and the arrows that say what leans on what */
.dockyard-root .dy-map-root .dy-map-part-list { display: grid; gap: 6px; }
.dockyard-root .dy-map-root .dy-map-part { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: 4px 14px; width: 100%; padding: 12px 15px; border: 1px solid var(--dy-control-border); border-radius: 11px; background: none; color: var(--dy-text); font: inherit; text-align: left; cursor: pointer; } .dockyard-root .dy-map-root .dy-map-part:hover { background: color-mix(in oklab, var(--dy-text) 5%, var(--dy-surface)); }
.dockyard-root .dy-map-root .dy-map-part-name { font-size: 15px; font-weight: 650; letter-spacing: -.015em; overflow-wrap: anywhere; }
.dockyard-root .dy-map-root .dy-map-part-count { font-size: 13px; color: var(--dy-text-2); white-space: nowrap; font-variant-numeric: tabular-nums; }
.dockyard-root .dy-map-root .dy-map-part-edges { display: flex; align-items: center; gap: 10px; font-size: 12.5px; color: var(--pm-quiet); white-space: nowrap; }
.dockyard-root .dy-map-root .dy-map-edge { display: inline-flex; align-items: center; gap: 3px; }
.dockyard-root .dy-map-root .dy-map-edge.dy-map-mutual, .dockyard-root .dy-map-root .dy-map-edge-item.dy-map-mutual { color: var(--dy-accent-text); }
.dockyard-root .dy-map-root .dy-map-edge-list { display: grid; gap: 5px; margin-top: 6px; }
.dockyard-root .dy-map-root .dy-map-edge-item { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 10px; width: 100%; padding: 9px 13px; border: 1px solid var(--dy-control-border); border-radius: 9px; background: none; color: var(--dy-text); font: inherit; font-size: 14px; text-align: left; cursor: pointer; } .dockyard-root .dy-map-root .dy-map-edge-item:hover { background: color-mix(in oklab, var(--dy-text) 5%, var(--dy-surface)); }
.dockyard-root .dy-map-root .dy-map-edge-count { color: var(--dy-text-2); font-variant-numeric: tabular-nums; }

/* what was touched lately, fading with age */
.dockyard-root .dy-map-root .dy-map-touched-list { display: grid; gap: 6px; }
.dockyard-root .dy-map-root .dy-map-touched { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 4px 14px; padding: 10px 14px; border: 1px solid var(--pm-line); border-radius: 10px; background: var(--dy-surface); }
.dockyard-root .dy-map-root .dy-map-touched-path { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; min-width: 0; border: 0; background: none; color: var(--dy-text); font: inherit; text-align: left; cursor: pointer; } .dockyard-root .dy-map-root .dy-map-touched-path:hover .dy-map-touched-file { text-decoration: underline; text-underline-offset: 3px; }
.dockyard-root .dy-map-root .dy-map-touched-file { font-family: ui-monospace, monospace; font-size: 13.5px; overflow-wrap: anywhere; }
.dockyard-root .dy-map-root .dy-map-touched-part { font-size: 12.5px; color: var(--pm-quiet); }
.dockyard-root .dy-map-root .dy-map-touched-when { font-size: 12.5px; color: var(--dy-text-2); font-variant-numeric: tabular-nums; }
.dockyard-root .dy-map-root .dy-map-source { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--pm-quiet); white-space: nowrap; }
.dockyard-root .dy-map-root .dy-map-source.dy-map-task { color: var(--dy-text); } .dockyard-root .dy-map-root .dy-map-source.dy-map-chat { color: var(--pm-quiet); } .dockyard-root .dy-map-root .dy-map-source.dy-map-unknown { color: var(--dy-text-2); }
.dockyard-root .dy-map-root .dy-map-source-unknown { font-size: 12.5px; }

/* the technical drawings */
.dockyard-root .dy-map-root .dy-map-table-list, .dockyard-root .dy-map-root .dy-map-flow-list, .dockyard-root .dy-map-root .dy-map-sequence-list, .dockyard-root .dy-map-root .dy-map-api-list, .dockyard-root .dy-map-root .dy-map-build-list, .dockyard-root .dy-map-root .dy-map-library-list, .dockyard-root .dy-map-root .dy-map-doc-list { display: grid; gap: 6px; }
.dockyard-root .dy-map-root :is(.dy-map-table, .dy-map-flow, .dy-map-sequence, .dy-map-api, .dy-map-build, .dy-map-library, .dy-map-doc) { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; width: 100%; padding: 10px 13px; border: 1px solid var(--dy-control-border); border-radius: 9px; background: none; color: var(--dy-text); font: inherit; font-size: 14px; text-align: left; cursor: pointer; } .dockyard-root .dy-map-root :is(.dy-map-table, .dy-map-flow, .dy-map-sequence, .dy-map-api, .dy-map-build, .dy-map-library, .dy-map-doc):hover { background: color-mix(in oklab, var(--dy-text) 5%, var(--dy-surface)); }
.dockyard-root .dy-map-root .dy-map-where { font-family: ui-monospace, monospace; font-size: 12px; color: var(--dy-text-2); white-space: nowrap; }
.dockyard-root .dy-map-root .dy-map-table-name, .dockyard-root .dy-map-root .dy-map-build-name, .dockyard-root .dy-map-root .dy-map-library-name, .dockyard-root .dy-map-root .dy-map-doc-title { font-weight: 650; }
.dockyard-root .dy-map-root .dy-map-table-columns, .dockyard-root .dy-map-root .dy-map-table-keys { font-size: 12.5px; color: var(--pm-quiet); }
.dockyard-root .dy-map-root .dy-map-flow { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; } .dockyard-root .dy-map-root .dy-map-flow > span:first-child { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; }
.dockyard-root .dy-map-root .dy-map-flow-end { border: 0; background: none; color: var(--dy-text); font: inherit; font-weight: 600; padding: 0; cursor: pointer; text-decoration: underline; text-underline-offset: 3px; text-decoration-color: var(--dy-control-border); } .dockyard-root .dy-map-root .dy-map-flow-end:hover { text-decoration-color: currentColor; }
.dockyard-root .dy-map-root .dy-map-flow-count { justify-self: end; color: var(--dy-text-2); font-variant-numeric: tabular-nums; }
.dockyard-root .dy-map-root .dy-map-sequence-subject { font-weight: 550; }
.dockyard-root .dy-map-root .dy-map-api-method { display: inline-block; min-width: 52px; padding: 1px 7px; border-radius: 5px; background: color-mix(in oklab, var(--dy-text) 12%, var(--dy-surface)); font-family: ui-monospace, monospace; font-size: 11.5px; font-weight: 700; text-align: center; }
.dockyard-root .dy-map-root .dy-map-api-path, .dockyard-root .dy-map-root .dy-map-build-command { font-family: ui-monospace, monospace; font-size: 13px; overflow-wrap: anywhere; }
.dockyard-root .dy-map-root .dy-map-library-version, .dockyard-root .dy-map-root .dy-map-library-section { font-size: 12.5px; color: var(--pm-quiet); }

/* drilling: files, imports, routes, facts, and the before/after that lives only at the line */
.dockyard-root .dy-map-root .dy-map-file-list, .dockyard-root .dy-map-root .dy-map-import-list, .dockyard-root .dy-map-root .dy-map-route-list, .dockyard-root .dy-map-root .dy-map-fact-list { display: grid; gap: 5px; }
.dockyard-root .dy-map-root :is(.dy-map-file, .dy-map-route, .dy-map-fact, .dy-map-import) { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; width: 100%; padding: 9px 13px; border: 1px solid var(--dy-control-border); border-radius: 9px; background: none; color: var(--dy-text); font: inherit; font-size: 13.5px; text-align: left; cursor: pointer; } .dockyard-root .dy-map-root :is(.dy-map-file, .dy-map-route):hover { background: color-mix(in oklab, var(--dy-text) 5%, var(--dy-surface)); }
.dockyard-root .dy-map-root .dy-map-file { font-family: ui-monospace, monospace; overflow-wrap: anywhere; }
.dockyard-root .dy-map-root .dy-map-file-status { display: inline-block; min-width: 22px; padding: 0 6px; border-radius: 5px; background: color-mix(in oklab, var(--dy-text) 12%, var(--dy-surface)); font-family: inherit; font-size: 11px; font-weight: 700; text-align: center; text-transform: uppercase; }
.dockyard-root .dy-map-root .dy-map-import { cursor: default; } .dockyard-root .dy-map-root .dy-map-import code { font-family: ui-monospace, monospace; }
.dockyard-root .dy-map-root .dy-map-import-resolved { color: var(--pm-quiet); } .dockyard-root .dy-map-root .dy-map-import-external { color: var(--dy-text-2); font-style: italic; }
.dockyard-root .dy-map-root .dy-map-fact { cursor: default; } .dockyard-root .dy-map-root .dy-map-fact-kind { display: inline-block; padding: 0 7px; border-radius: 5px; background: color-mix(in oklab, var(--dy-text) 12%, var(--dy-surface)); font-size: 11.5px; font-weight: 650; }
.dockyard-root .dy-map-root .dy-map-linetext { margin-top: 10px; padding: 12px 15px; border: 1px solid var(--pm-line); border-radius: 10px; background: var(--pm-paper); } .dockyard-root .dy-map-root .dy-map-linetext code { font-family: ui-monospace, monospace; font-size: 13px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.dockyard-root .dy-map-root .dy-map-compare { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 10px; margin-top: 8px; }
.dockyard-root .dy-map-root .dy-map-compare-side { display: grid; gap: 5px; padding: 11px 13px; border: 1px solid var(--pm-line); border-radius: 10px; background: var(--pm-paper); } .dockyard-root .dy-map-root .dy-map-compare-side.dy-map-before { border-color: color-mix(in oklab, var(--dy-text) 26%, var(--dy-surface)); } .dockyard-root .dy-map-root .dy-map-compare-side.dy-map-after { border-color: var(--dy-action); }
.dockyard-root .dy-map-root .dy-map-compare-label { font-size: 11.5px; font-weight: 650; text-transform: uppercase; letter-spacing: .04em; color: var(--dy-text-2); }
.dockyard-root .dy-map-root .dy-map-compare-side code { font-family: ui-monospace, monospace; font-size: 12.5px; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; }
.dockyard-root .dy-map-root .dy-map-compare-when { grid-column: 1 / -1; font-size: 12.5px; color: var(--dy-text-2); }
.dockyard-root .dy-map-root .dy-map-actions { margin-top: 22px; }

/* narrow: the two-up comparisons and the edge arrows stack */
@container dy-map (max-width: 720px) {
  .dockyard-root .dy-map-root .dy-map-head { flex-direction: column; align-items: flex-start; }
  .dockyard-root .dy-map-root .dy-map-compare { grid-template-columns: minmax(0, 1fr); }
  .dockyard-root .dy-map-root .dy-map-part { grid-template-columns: minmax(0, 1fr); }
  .dockyard-root .dy-map-root .dy-map-touched { grid-template-columns: minmax(0, 1fr); }
}
`
