// Shared fixture and same-origin host for the Project map browser tests (Round 8).
import http from 'node:http';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const REPO = path.resolve(HERE, '..', '..', '..');
export const ATLAS_DRAWINGS = ['simple', 'context', 'blocks', 'parts', 'links', 'concept', 'logical', 'physical',
  'dataflow', 'flows', 'states', 'events', 'api', 'calls', 'runs', 'build', 'libs', 'docs'];

const STORE_PY = `import sqlite3

def db():
    conn = sqlite3.connect("shop.db")
    conn.execute("""CREATE TABLE items (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        shelf_id INTEGER REFERENCES shelves(id),
        status TEXT DEFAULT 'new' CHECK (status IN ('new','paid','gone'))
    )""")
    conn.execute("CREATE TABLE shelves (id INTEGER PRIMARY KEY, label TEXT)")
    conn.execute("CREATE TABLE boxes (id INTEGER PRIMARY KEY, shelf_id INTEGER REFERENCES shelves(id))")
    conn.execute("CREATE TABLE crates (id INTEGER PRIMARY KEY, shelf_id INTEGER REFERENCES shelves(id))")
    conn.execute("CREATE TABLE labels (id INTEGER PRIMARY KEY, shelf_id INTEGER REFERENCES shelves(id))")
    conn.execute("CREATE TABLE tags (id INTEGER PRIMARY KEY, shelf_id INTEGER REFERENCES shelves(id))")
    conn.execute("CREATE TABLE stock (id INTEGER PRIMARY KEY, shelf_id INTEGER REFERENCES shelves(id))")
    return conn
`;

const MODEL_PY = `"""Core model types and their base capabilities."""

class BaseAMixin:
    """First capability."""
    pass

class BaseBMixin:
    """Second capability."""
    pass

class BaseCMixin:
    """Third capability."""
    pass

class BaseDMixin:
    """Fourth capability."""
    pass

class BaseEMixin:
    """Fifth capability."""
    pass

class Service(BaseAMixin, BaseBMixin, BaseCMixin, BaseDMixin, BaseEMixin):
    """Coordinates the capabilities above."""
    pass
`;

const SERVICE_PY = `import requests
from .store import db
from .model import Service

def add(name):
    db().execute("INSERT INTO items (name) VALUES (?)", (name,))
    return db().execute("SELECT name FROM items").fetchall()

def pay():
    db().execute("UPDATE items SET status='paid' WHERE status='new'")

def ship():
    db().execute("UPDATE items SET status='gone' WHERE status='paid'")

def count():
    return db().execute("SELECT count(*) FROM items").fetchone()
`;

const EVENTS_PY = `def announce(bus):
    bus.emit("shop.paid", {"item": 1})
    bus.emit("shop.silent", {"x": 2})
`;

const API_PY = `from fastapi import APIRouter
from .service import add, pay, count

router = APIRouter()

@router.post("/orders/{id}/pay")
def pay_order(id: int):
    pay()

@router.get("/items/count")
def count_items():
    return count()

@router.get("/items")
def list_items():
    return add("x")

@router.get("/health")
def health():
    return {"ok": True}
`;

const GUIDE_PY = `from core.service import add
from core.model import Service

def say():
    return "hi"
`;

const COMPOSE_YML = `services:
  web:
    build: .
    image: shop-web
    ports:
      - "8000:8000"
    depends_on:
      - db
    volumes:
      - shared:/data
  db:
    image: postgres:16
    volumes:
      - shared:/data
volumes:
  shared:
`;

const CI_YML = `name: Shop pipeline
on:
  pull_request:
  push:
    branches: [main]
  workflow_call:
    inputs:
      release-phase:
        type: string
jobs:
  mode:
    name: Decide whether to build
    runs-on: ubuntu-latest
    steps:
      - name: Resolve phase
  build:
    name: Build and test image
    needs: [mode]
    strategy:
      matrix:
        arch: [amd64, arm64]
        variant: [slim, desktop]
    steps:
      - name: Build image
      - name: Run tests
  publish:
    name: Publish by digest
    needs: [mode, build]
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    steps:
      - name: Push by digest
  merge:
    name: Merge tags
    needs: [mode, publish]
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    steps:
      - name: Assemble manifest list
  release-publish:
    name: Publish tested image
    if: inputs.release-phase == 'publish'
    needs: [mode]
    steps:
      - name: Push version tags
`;

export const FIXTURE_FILES = {
  'src/core/__init__.py': '',
  'src/core/store.py': STORE_PY,
  'src/core/model.py': MODEL_PY,
  'src/core/service.py': SERVICE_PY,
  'src/core/events.py': EVENTS_PY,
  'src/core/api.py': API_PY,
  'src/docs/__init__.py': '',
  'src/docs/guide.py': GUIDE_PY,
  'Dockerfile': 'FROM python:3.12-slim\nEXPOSE 8000\nCMD ["uvicorn", "app:app"]\n',
  'docker-compose.yml': COMPOSE_YML,
  '.github/workflows/ci.yml': CI_YML,
  '.hps/runs.json': JSON.stringify({ runs: [{ title: 'Add an item', test: 'tests/test_shop.py::test_add', end: 'The item is kept.',
    steps: [{ from: 'core', to: 'docs', calls: [['say', 'says hi', 'src/docs/guide.py', 4]] }] }] }),
  'package.json': JSON.stringify({ name: 'shop', scripts: { build: 'vite build', test: 'vitest run' }, dependencies: { 'left-pad': '^1.3.0' } }),
  'requirements.txt': 'requests==2.31.0\npyyaml>=6,<7\n',
  'README.md': '# Shop\nA shop.\n',
};

export const FIXTURE_CHANGED = {
  'src/core/service.py': SERVICE_PY + '# chat change\n',
  'src/core/api.py': API_PY + '# chat change\n',
};

const PY = `
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
spec = json.loads(os.environ["ATLAS_FIXTURE_JSON"])
root = Path(tempfile.mkdtemp(prefix="atlas-r8-"))
proj = root / "shop"
for rel, text in spec["changed"].items():
    pass
for rel, text in spec["files"].items():
    target = proj / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
def git(*args):
    subprocess.run(["git", *args], cwd=proj, check=True, capture_output=True)
git("init", "-q"); git("config", "user.email", "map@test"); git("config", "user.name", "Map")
git("add", "-A"); git("commit", "-qm", "Add the store")
git("commit", "--allow-empty", "-qm", "noop")
for rel, text in spec["changed"].items():
    (proj / rel).write_text(text)
git("commit", "-am", "Fix the shelf\\n\\nProject-Chat: chat-test-1")
for gone in spec["removed"]:
    git("rm", "-q", gone); git("commit", "-qm", "Remove " + gone)
def out(*args):
    return subprocess.run(["git", *args], cwd=proj, check=True, capture_output=True, text=True).stdout.strip()
head = out("rev-parse", "HEAD"); older = out("rev-parse", "HEAD~1")
from hermes_project_stewardship.projectmap.service import ProjectMap, _project_id
from hermes_project_stewardship.projectmap.atlas import atlas, atlas_code
pid = _project_id(str(proj))
class Board:
    def tasks(self, limit=200):
        return [{"id": "t_9", "title": "From the project map: change " + older[:12], "status": "backlog", "assignee": None,
                 "body": "Project: " + pid + chr(10) + chr(10) + "Commit: " + older + chr(10)}]
    def read(self, task_id):
        found = next((t for t in self.tasks() if t["id"] == task_id), None)
        return {"id": found["id"], "title": found["title"], "bot": None, "state": "waiting"} if found else None
m = ProjectMap(lambda: [str(proj)], board=Board(), chats=lambda pid: {"chat-test-1": {"id": "chat-test-1", "title": "chat-test-1"}})
print(json.dumps({"pid": pid, "atlas": atlas(m, pid), "code": atlas_code(m, pid), "head": head, "older": older, "folder": str(proj)}))
`;

export function buildFixture(extraFiles = {}, changed = FIXTURE_CHANGED, removed = []) {
  const files = { ...FIXTURE_FILES, ...extraFiles };
  const python = process.env.HPS_PYTHON || path.join(REPO, '.venv', 'bin', 'python');
  const out = execFileSync(python, ['-c', PY], {
    cwd: REPO,
    env: { ...process.env, PYTHONPATH: `${REPO}:${REPO}/src`, PYTHONDONTWRITEBYTECODE: '1',
      ATLAS_FIXTURE_JSON: JSON.stringify({ files, changed, removed }) },
    maxBuffer: 64 * 1024 * 1024,
  });
  return JSON.parse(out.toString());
}

export function startAtlasHost(code, fixture, { favourites = [], noFavourites = false } = {}) {
  const PROJECT = fixture.pid;
  const posts = [];
  const nameSaves = [];
  const taskRequests = [];
  const favWrites = [];
  let taskGone = false;
  let favouritesFail = false;
  let stars = favourites.slice();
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
    if (req.method === 'POST' || req.method === 'PUT') {
      let raw = '';
      req.on('data', (chunk) => { raw += chunk; });
      req.on('end', () => {
        let body = {};
        try { body = raw ? JSON.parse(raw) : {}; } catch { body = {}; }
        if (url.pathname === '/api/settings/last-project') {
          res.writeHead(200, { 'content-type': 'application/json' });
          res.end(JSON.stringify({ project_id: body.project_id ?? null }));
          return;
        }
        if (req.method === 'PUT' && url.pathname === `/api/project-map/projects/${PROJECT}/name`) {
          nameSaves.push(body);
          const names = fixture.atlas.projects[0].names ?? (fixture.atlas.projects[0].names = {});
          names[body.part] = String(body.name ?? '').trim().replace(/\s+/g, ' ');
          res.writeHead(200, { 'content-type': 'application/json' });
          res.end(JSON.stringify({ project: { id: PROJECT, name: 'shop' }, part: body.part,
            name: names[body.part], names: { ...names } }));
          return;
        }
        if (req.method === 'PUT' && url.pathname === `/api/project-map/projects/${PROJECT}/favourites`) {
          favWrites.push(body);
          if (favouritesFail || noFavourites) {
            res.writeHead(500, { 'content-type': 'application/json' });
            res.end(JSON.stringify({ detail: 'the preferences store could not be written' }));
            return;
          }
          const drawing = String(body.drawing ?? '');
          if (!ATLAS_DRAWINGS.includes(drawing)) {
            res.writeHead(422, { 'content-type': 'application/json' });
            res.end(JSON.stringify({ detail: 'that is not a drawing this map knows' }));
            return;
          }
          const at = stars.indexOf(drawing);
          if (body.starred && at < 0) stars.push(drawing);
          if (!body.starred && at >= 0) stars.splice(at, 1);
          res.writeHead(200, { 'content-type': 'application/json' });
          res.end(JSON.stringify({ project: { id: PROJECT, name: 'shop' }, drawing, starred: Boolean(body.starred), favourites: stars.slice() }));
          return;
        }
        posts.push({ path: url.pathname, body });
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ task_id: `t_${posts.length}`, board: 'Project map', state: 'waiting' }));
      });
      return;
    }
    const p = url.pathname.replace(/^\/api/, '');
    let payload = {};
    if (p === '/project-map/projects') payload = { projects: [{ id: PROJECT, name: 'shop', state: 'ready', why: null }], can_write: true };
    else if (p === `/project-map/projects/${PROJECT}/atlas`) payload = fixture.atlas;
    else if (p === `/project-map/projects/${PROJECT}/atlas/code`) payload = fixture.code;
    else if (p === `/project-map/projects/${PROJECT}/favourites`) {
      if (noFavourites) { res.writeHead(503, { 'content-type': 'application/json' }); res.end(JSON.stringify({ detail: 'preferences store unavailable' })); return; }
      payload = { project: { id: PROJECT, name: 'shop' }, favourites: stars.slice() };
    } else if (p === `/project-map/projects/${PROJECT}/task`) {
      const wanted = url.searchParams.get('task') || '';
      const change = url.searchParams.get('change') || '';
      taskRequests.push({ task: wanted, change });
      const known = new Set([String(fixture.head).slice(0, 12), String(fixture.older).slice(0, 12),
        ...fixture.atlas.projects[0].changes.map((one) => one.id)]);
      if (taskGone || !/^t_\d+$/.test(wanted) || !known.has(change)) {
        res.writeHead(404, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ detail: 'this task is not on Hermes\u2019s board any more' }));
        return;
      }
      payload = { project: { id: PROJECT, name: 'shop' }, task: { id: wanted, title: `From the project map: change ${change}`, bot: null, state: 'waiting' } };
    } else if (p === '/bots') payload = { bots: [] };
    else if (p === '/dashboard') payload = { projects: [{ id: PROJECT, name: 'shop', health: 'healthy', work: {} }], owed_decisions: 0, totals: {} };
    else if (p === `/project-map/projects/${PROJECT}`) payload = { project: { id: PROJECT, name: 'shop' }, state: 'ready', parts: [], touched: [], history: { available: true, head: null, why: null }, can_write: true };
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify(payload));
  });
  return new Promise((resolve) => {
    server.listen(0, '127.0.0.1', () => resolve({
      base: `http://127.0.0.1:${server.address().port}`,
      posts, nameSaves, taskRequests, favWrites,
      setTaskGone(value) { taskGone = Boolean(value); },
      setFavouritesFail(value) { favouritesFail = Boolean(value); },
      setFavourites(list) { stars = list.slice(); },
      favourites() { return stars.slice(); },
      close: () => new Promise((r) => server.close(r)),
    }));
  });
}
