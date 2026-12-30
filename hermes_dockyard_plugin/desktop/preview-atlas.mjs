// Local preview of the Project map in the Desktop plugin, fed by the real Atlas backend.
//   PATH=$PWD/.venv/bin:$PATH node hermes_dockyard_plugin/desktop/preview-atlas.mjs [project folder] [port]
// With no folder it makes a small disposable git project. Prints the URL and stays up until Ctrl+C.
// Local only: serves 127.0.0.1, reads only the folder given, writes nothing to any live data.
import http from 'node:http';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildDesktopBundle } from './planning-canvas-test-bundle.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..');
const folder = process.argv[2] || '';
const port = Number(process.argv[3] || 19731);

const PY = `
import json, os, subprocess, sys, tempfile
from pathlib import Path
folder = sys.argv[1] if len(sys.argv) > 1 else ""
if not folder:
    root = Path(tempfile.mkdtemp(prefix="hps-atlas-preview-"))
    proj = root / "shop"
    (proj / "src" / "core").mkdir(parents=True)
    (proj / "src" / "core" / "__init__.py").write_text("")
    (proj / "src" / "core" / "store.py").write_text('import sqlite3\\n\\ndef db():\\n    conn = sqlite3.connect("shop.db")\\n    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")\\n    return conn\\n')
    (proj / "src" / "core" / "service.py").write_text('from .store import db\\nimport json\\n\\ndef add(name):\\n    return db().execute("INSERT INTO items (name) VALUES (?)", (name,))\\n')
    (proj / "src" / "core" / "routes.py").write_text('from .service import add\\n\\ndef get_items():\\n    return []\\n')
    (proj / "src" / "docs").mkdir(parents=True)
    (proj / "src" / "docs" / "__init__.py").write_text("")
    (proj / "src" / "docs" / "guide.py").write_text('from core.service import add\\n\\ndef say():\\n    return "hi"\\n')
    (proj / ".github" / "workflows").mkdir(parents=True)
    (proj / ".github" / "workflows" / "ci.yml").write_text('name: Shop checks\\non:\\n  pull_request:\\n  push:\\n    branches: [main]\\njobs:\\n  build:\\n    name: Build and test\\n    strategy:\\n      matrix:\\n        python: ["3.11", "3.12"]\\n    steps:\\n      - name: Check out\\n      - name: Run tests\\n  ship:\\n    name: Publish image\\n    needs: [build]\\n    if: github.event_name == \\'push\\' && github.ref == \\'refs/heads/main\\'\\n    steps:\\n      - name: Push image\\n')
    (proj / "Dockerfile").write_text('FROM python:3.12-slim\\nEXPOSE 8000\\nCMD ["uvicorn", "app:app"]\\n')
    (proj / "docker-compose.yml").write_text('services:\\n  web:\\n    build: .\\n    ports:\\n      - "8000:8000"\\n    depends_on:\\n      - db\\n    volumes:\\n      - shop-data:/data\\n  db:\\n    image: postgres:16\\n    volumes:\\n      - shop-data:/data\\nvolumes:\\n  shop-data:\\n')
    (proj / "README.md").write_text("# Shop\\nA small demonstration project for the map preview.\\n")
    for a in (["init","-q"],["config","user.email","map@preview"],["config","user.name","Preview"],["add","-A"],["commit","-qm","Add the shop"]):
        subprocess.run(["git",*a], cwd=proj, check=True, capture_output=True)
    folder = str(proj)
from hermes_project_stewardship.projectmap.service import ProjectMap
from hermes_project_stewardship.projectmap.atlas import atlas, atlas_code
m = ProjectMap(lambda: [folder], board=None)
pid = m.projects()["projects"][0]["id"]
print(json.dumps({"pid": pid, "atlas": atlas(m, pid), "code": atlas_code(m, pid)}))
`;

function realData() {
  const python = process.env.HPS_PYTHON || path.join(REPO, '.venv', 'bin', 'python');
  const out = execFileSync(python, ['-c', PY, folder], {
    cwd: REPO,
    env: { ...process.env, PYTHONPATH: `${REPO}:${REPO}/src`, PYTHONDONTWRITEBYTECODE: '1' },
    maxBuffer: 160 * 1024 * 1024,
  });
  return JSON.parse(out.toString());
}

const fixture = realData();
const built = buildDesktopBundle();
const PROJECT = fixture.pid;
const previewTasks = new Map();
let taskCounter = 0;
const previewFavourites = [];
const DRAWINGS = new Set(['simple', 'context', 'blocks', 'parts', 'links', 'concept', 'logical', 'physical', 'dataflow', 'flows', 'states', 'events', 'api', 'calls', 'runs', 'build', 'libs', 'docs']);

const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  if (url.pathname === '/' || url.pathname === '/desktop') {
    res.setHeader('content-type', 'text/html; charset=utf-8');
    res.end('<!doctype html><html><head><meta charset="utf-8"><title>Project map preview</title></head>' +
      '<body><div id="root"></div><script src="/api/bundle.js"></script></body></html>');
    return;
  }
  if (url.pathname === '/api/bundle.js') {
    res.setHeader('content-type', 'text/javascript; charset=utf-8');
    res.end(built.code);
    return;
  }
  if (req.method === 'POST' && url.pathname === `/api/project-map/projects/${PROJECT}/task`) {
    let raw = '';
    req.on('data', (chunk) => { raw += chunk; });
    req.on('end', () => {
      let body = {};
      try { body = JSON.parse(raw || '{}'); } catch { body = {}; }
      taskCounter += 1;
      const id = `t_${taskCounter}`;
      const change = String(body.sha ?? '');
      const title = `From the project map: change ${change}`;
      previewTasks.set(id, { id, change, title });
      const found = fixture.atlas.projects[0].changes.find((one) => one.id === change);
      if (found) found.task = { kind: 'task', id, title, state: 'waiting' };
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ task_id: id, board: 'Project map', state: 'waiting' }));
    });
    return;
  }
  if (req.method === 'PUT' && url.pathname === `/api/project-map/projects/${PROJECT}/name`) {
    let raw = '';
    req.on('data', (chunk) => { raw += chunk; });
    req.on('end', () => {
      let body = {};
      try { body = JSON.parse(raw || '{}'); } catch { body = {}; }
      const names = fixture.atlas.projects[0].names ?? (fixture.atlas.projects[0].names = {});
      const name = String(body.name ?? '').trim().replace(/\s+/g, ' ');
      names[String(body.part ?? '')] = name;
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ project: { id: PROJECT, name: 'shop' }, part: body.part, name,
        names: { ...names } }));
    });
    return;
  }
  if (req.method === 'PUT' && url.pathname === `/api/project-map/projects/${PROJECT}/favourites`) {
    let raw = '';
    req.on('data', (chunk) => { raw += chunk; });
    req.on('end', () => {
      let body = {};
      try { body = JSON.parse(raw || '{}'); } catch { body = {}; }
      const drawing = String(body.drawing ?? '');
      if (!DRAWINGS.has(drawing)) {
        res.writeHead(422, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ detail: 'that is not a drawing this map knows' }));
        return;
      }
      const at = previewFavourites.indexOf(drawing);
      if (body.starred && at < 0) previewFavourites.push(drawing);
      if (!body.starred && at >= 0) previewFavourites.splice(at, 1);
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ project: { id: PROJECT, name: 'shop' }, drawing, starred: Boolean(body.starred),
        favourites: [...previewFavourites] }));
    });
    return;
  }
  const p = url.pathname.replace(/^\/api/, '');
  const projectName = fixture.atlas.projects?.[0]?.label || 'shop';
  let payload = {};
  if (p === '/project-map/projects') payload = { projects: [{ id: PROJECT, name: projectName, state: 'ready', why: null }], can_write: true };
  else if (p === `/project-map/projects/${PROJECT}/atlas`) payload = fixture.atlas;
  else if (p === `/project-map/projects/${PROJECT}/atlas/code`) payload = fixture.code;
  else if (p === `/project-map/projects/${PROJECT}/favourites`) payload = { project: { id: PROJECT, name: 'shop' }, favourites: [...previewFavourites] };
  else if (p === `/project-map/projects/${PROJECT}/task`) {
    const wanted = url.searchParams.get('task') || '';
    const change = url.searchParams.get('change') || '';
    const found = previewTasks.get(wanted);
    if (!found || (change && found.change !== change)) {
      res.writeHead(404, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ detail: 'this task is not on Hermes\u2019s board any more' }));
      return;
    }
    payload = { project: { id: PROJECT, name: 'shop' },
      task: { id: found.id, title: found.title, bot: null, state: 'waiting' } };
  }
  else if (p === '/dashboard') payload = { projects: [{ id: PROJECT, name: 'shop', health: 'healthy', work: {} }], owed_decisions: 0, totals: {} };
  else if (p === `/project-map/projects/${PROJECT}`) payload = { project: { id: PROJECT, name: 'shop' }, state: 'ready', parts: [], touched: [], history: { available: true, head: null, why: null }, can_write: true };
  res.writeHead(200, { 'content-type': 'application/json' });
  res.end(JSON.stringify(payload));
});

server.listen(port, '127.0.0.1', () => {
  console.log(`Project map preview: http://127.0.0.1:${port}/desktop  (Ctrl+C to stop)`);
  console.log('Open the Project map tab; the project is listed as "shop".');
});
