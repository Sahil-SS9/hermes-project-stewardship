// R8 Project map screens: C Lens (Simple, Components), B Layers (Deployment), A Trail (Pipeline,
// Favourites). Scoped to .hps-atlas, on top of the approved Option A styles.
export const ATLAS_R8_CSS = `@scope (.hps-atlas) {
.dockyard-root .r8-board { position: relative; border: 1px solid var(--dy-border); border-radius: 17px; background: var(--dy-surface); overflow: hidden; box-shadow: 0 8px 30px rgba(21, 41, 74, .03); }
.dockyard-root .r8-board + .r8-board { margin-top: 18px; }
.dockyard-root .r8-tools { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; padding: 10px 16px; border-bottom: 1px solid var(--dy-border); }
.dockyard-root .r8-tools .push, .dockyard-root .r8-detail .push { margin-left: auto; }
.dockyard-root .r8-tools small, .dockyard-root .r8-legend { font: 600 11px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; letter-spacing: 1px; text-transform: uppercase; color: var(--dy-text-2); }
.dockyard-root .r8-btn { cursor: pointer; font: inherit; font-weight: 560; font-size: 14px; line-height: 1.3; color: var(--dy-text); background: transparent; border: 1px solid transparent; padding: 8px 13px; border-radius: 9px; }
.dockyard-root .r8-btn:hover, .dockyard-root .r8-btn.on { color: var(--dy-accent-text); background: var(--dy-accent-soft); }
.dockyard-root .r8-btn.border { border-color: var(--dy-border); }
.dockyard-root .r8-btn.gold { color: #8a5a00; }
.dockyard-root .dark .r8-btn.gold, .dockyard-root[data-theme="dark"] .r8-btn.gold { color: #ffd47b; }
.dockyard-root .r8-btn:focus-visible, .dockyard-root .r8-node:focus-visible, .dockyard-root .r8-tile-open:focus-visible { outline: 3px solid var(--dy-focus); outline-offset: 2px; }
.dockyard-root .r8-btn:disabled { opacity: .55; cursor: not-allowed; }
.dockyard-root .r8-select { font: inherit; font-size: 13px; padding: 7px 10px; border: 1px solid var(--dy-control-border); border-radius: 8px; background: var(--dy-surface); color: var(--dy-text); max-width: 260px; }
.dockyard-root .r8-stage { overflow: auto; padding: 12px; background: radial-gradient(var(--dy-border) .85px, transparent 1px) 0 0 / 17px 17px, linear-gradient(110deg, var(--dy-surface), var(--dy-bg)); }
.dockyard-root .r8-stage.lens { background: radial-gradient(ellipse at center, var(--dy-accent-soft), transparent 68%), var(--dy-bg); }
.dockyard-root .r8-stage.layers { background: linear-gradient(30deg, transparent 48%, var(--dy-border) 49%, transparent 51%) 0 0 / 52px 30px, linear-gradient(-30deg, transparent 48%, var(--dy-border) 49%, transparent 51%) 0 0 / 52px 30px, var(--dy-bg); }
.dockyard-root .r8-stage.trail { background: radial-gradient(var(--dy-border) .9px, transparent 1px) 0 0 / 22px 22px, linear-gradient(110deg, var(--dy-surface), var(--dy-bg)); }
.dockyard-root .r8-stage svg.r8-svg { display: block; margin: auto; width: 100%; min-width: 760px; max-width: 1160px; height: auto; }
.dockyard-root .r8-stage svg.r8-svg text { fill: var(--dy-text); font-family: 'Segoe UI', system-ui, sans-serif; font-size: 15px; font-weight: 650; }
.dockyard-root .r8-stage svg.r8-svg .note { fill: var(--dy-text-2); font-size: 12px; font-weight: 500; }
.dockyard-root .r8-stage svg.r8-svg .tiny { font-size: 11px; }
.dockyard-root .r8-node { cursor: pointer; }
.dockyard-root .r8-node .face { transition: stroke .15s; }
.dockyard-root .r8-node:hover .face, .dockyard-root .r8-node:focus .face, .dockyard-root .r8-node.chosen .face { stroke: var(--dy-accent-text); stroke-width: 3; }
.dockyard-root .r8-node .art { transition: transform .22s; }
.dockyard-root .r8-node:hover .art { transform: translateY(-3px); }
.dockyard-root .r8-node.hot .face { stroke: var(--dy-action); stroke-width: 3; }
.dockyard-root .r8-road { fill: none; stroke: #758298; stroke-width: 2; }
.dockyard-root[data-theme="dark"] .r8-road { stroke: #8694b0; }
.dockyard-root .r8-road.lit { stroke: var(--dy-accent-text); stroke-width: 3; stroke-dasharray: 6 5; animation: r8-march 1s linear infinite; }
.dockyard-root .r8-road.hot { stroke: var(--dy-action); stroke-width: 3; }
@keyframes r8-march { to { stroke-dashoffset: -22; } }
.dockyard-root .r8-edge-label { paint-order: stroke; stroke: var(--dy-bg); stroke-width: 4px; stroke-linejoin: round; }
.dockyard-root .r8-detail { display: flex; align-items: flex-start; gap: 16px; flex-wrap: wrap; padding: 18px 22px; border-top: 1px solid var(--dy-border); }
.dockyard-root .r8-detail .r8-about { flex: 1; min-width: 220px; }
.dockyard-root .r8-detail h3 { margin: 0; font-size: 18px; line-height: 1.3; }
.dockyard-root .r8-detail p { margin: 4px 0; color: var(--dy-text-2); font-size: 14px; }
.dockyard-root .r8-detail small.r8-kind { font: 600 11px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; letter-spacing: 1px; text-transform: uppercase; color: var(--dy-text-2); }
.dockyard-root .r8-detail code.r8-code { display: block; overflow-wrap: anywhere; color: var(--dy-text-2); font-size: 13px; padding: 4px 0; }
.dockyard-root .r8-detail details { margin-top: 8px; }
.dockyard-root .r8-detail summary { cursor: pointer; color: var(--dy-accent-text); font-size: 13px; }
.dockyard-root .r8-detail .r8-acts { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.dockyard-root .r8-list { margin: 6px 0 0; padding-left: 20px; font-size: 13.5px; line-height: 1.5; color: var(--dy-text-2); }
.dockyard-root .r8-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.dockyard-root .r8-chip { border: 1px solid var(--dy-border); background: transparent; color: var(--dy-text); border-radius: 8px; padding: 5px 9px; font-size: 12.5px; cursor: pointer; }
.dockyard-root .r8-chip:hover { border-color: var(--dy-action); color: var(--dy-accent-text); }
.dockyard-root .r8-extra { padding: 8px 22px 14px; border-top: 1px solid var(--dy-border); }
.dockyard-root .r8-shelf { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); gap: 15px; padding: 22px; }
.dockyard-root .r8-tile { border: 1px solid var(--dy-border); border-radius: 14px; padding: 12px; display: flex; flex-direction: column; gap: 8px; }
.dockyard-root .r8-tile.unavailable { border-style: dashed; }
.dockyard-root .r8-tile-open { display: block; width: 100%; text-align: left; border: 0; background: transparent; padding: 0; color: var(--dy-text); font: inherit; cursor: pointer; }
.dockyard-root .r8-tile-open:hover strong { text-decoration: underline; text-underline-offset: 3px; }
.dockyard-root .r8-tile-pic { display: block; width: 100%; background: var(--dy-bg); border-radius: 9px; padding: 6px; }
.dockyard-root .r8-tile-pic svg { display: block; width: 100%; height: auto; }
.dockyard-root .r8-tile small { display: block; margin-top: 8px; font: 600 10.5px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; letter-spacing: .8px; text-transform: uppercase; color: var(--dy-text-2); }
.dockyard-root .r8-tile strong { display: block; font-size: 15px; line-height: 1.3; }
.dockyard-root .r8-tile span.r8-tile-says { display: block; font-size: 13px; color: var(--dy-text-2); }
.dockyard-root .r8-empty { padding: 28px 22px; }
.dockyard-root .r8-empty h3 { margin: 0 0 4px; font-size: 18px; }
.dockyard-root .r8-empty p { margin: 0 0 12px; color: var(--dy-text-2); }
.dockyard-root .r8-note { margin: 10px 2px 0; font-size: 12.5px; color: var(--dy-text-2); }
.dockyard-root .r8-warn { color: var(--dy-warning); font-size: 13px; }
.dockyard-root .r8-pill { display: inline-block; font-size: 10.5px; border: 1px solid var(--dy-border); border-radius: 999px; padding: 1px 6px; margin-left: 6px; color: var(--dy-text-2); vertical-align: middle; }
@media (prefers-reduced-motion: reduce) { .dockyard-root .r8-board *, .dockyard-root .r8-board *::before, .dockyard-root .r8-board *::after { animation: none !important; transition: none !important; } }
@media (max-width: 700px) {
  .dockyard-root .r8-tools small { width: 100%; }
  .dockyard-root .r8-stage svg.r8-svg { min-width: 740px; }
  .dockyard-root .r8-btn { padding: 7px 8px; font-size: 13px; }
}
}
`;
