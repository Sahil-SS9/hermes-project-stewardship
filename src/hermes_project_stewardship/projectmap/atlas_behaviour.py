"""The behaviour, API, deployment and recorded-run drawings of the Atlas.

Everything here is read from the project's own folder, never run:

- a recorded run is read from ``.hps/runs.json`` in the project's folder, when the project has recorded one
  with its own tests (see ``run_format`` below). Nothing in the map runs the project, and a project with no
  recorded run gets an empty list, which the screens show as "not drawn";
- states are read from the values a table's own declaration allows (``CHECK (x IN (...))``), and the moves
  the code makes between them (an ``UPDATE ... SET x=... WHERE x=...`` in one statement, or an assignment
  guarded by a comparison in one function);
- events are read from the calls that send one (``.emit('name', ...)``) and the ones that listen
  (``.on('name', ...)``), with the fields the sent call carries;
- API and data: each route's handler, and the functions it calls (to depth 3, resolved only when a name
  is defined once, or in the same file), and the INSERT/SELECT/UPDATE/DELETE statements those functions
  hold, give one column per thing the database keeps;
- deployment is read from the manifests a project ships: Dockerfiles, a docker-compose file, systemd
  services.

Recorded run format (``.hps/runs.json``)::

    {"runs": [{"title": "Buy a shelf",
               "test": "tests/test_shop.py::test_buy",
               "end": "The shelf row is written and read back.",
               "steps": [{"from": "shop", "to": "store",
                          "calls": [["add", "with a name", "src/shop/service.py", 5]]}]}]}

``from`` and ``to`` are part names of the project (or ``You``); a call is ``[name, said, file, line]`` and
``file``:``line`` must be a line of the project's own file. Invalid entries are dropped; nothing is invented.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from . import reader as reader_mod
from . import atlas_tech as tech_mod

RUNS_FILE = ".hps/runs.json"
MAX_RUNS = 50
MAX_STEPS = 200
MAX_CALLS = 200

_STATE_COLUMN = re.compile(r"^(status|state|phase|stage|step|kind|mode|level|approval_state|removal_state)$", re.I)


# ---- small shared helpers -------------------------------------------------------------- #

def _border(node: Dict[str, Any], toward: Tuple[float, float]) -> List[float]:
    """Where a line from this box's middle to ``toward`` leaves the box."""
    cx, cy = node["x"] + node["w"] / 2, node["y"] + node["h"] / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if abs(dx) < 0.01 and abs(dy) < 0.01:
        return [round(cx, 1), round(cy, 1)]
    scale = min((node["w"] / 2) / abs(dx) if abs(dx) > 0.01 else 1e9,
                (node["h"] / 2) / abs(dy) if abs(dy) > 0.01 else 1e9)
    return [round(cx + dx * scale, 1), round(cy + dy * scale, 1)]


def _link(a: Dict[str, Any], b: Dict[str, Any], **extra: Any) -> Dict[str, Any]:
    """A curved line from one box's edge to the other's: never crosses a box."""
    pa = _border(a, (b["x"] + b["w"] / 2, b["y"] + b["h"] / 2))
    pb = _border(b, (a["x"] + a["w"] / 2, a["y"] + a["h"] / 2))
    return {"pts": [pa, pb], "curve": True, **extra}


def _proofs(folder: str, file: str, line: int, limit: int = 4) -> List[List[Any]]:
    p = tech_mod.proof_at(folder, file, line)
    return [list(p)] if p else []


def _scan(read: reader_mod.MapRead, folder: str, *, tests: bool = False):
    """Every source file's lines, read with the map's own bounds and redaction. Yields (path, lines)."""
    for opened in read.files:
        if opened.kind != "source":
            continue
        if not tests and tech_mod._is_test_path(opened.path):
            continue
        if tests and not tech_mod._is_test_path(opened.path):
            continue
        raw = reader_mod.text_in(read, opened.path)
        if raw is None:
            continue
        yield opened.path, raw.splitlines()


def _fn_above(lines: List[str], index: int) -> str:
    """The name of the function a line sits in: nearest def or function at or above it."""
    for at in range(min(index, len(lines) - 1), max(-1, index - 400), -1):
        found = re.match(r"\s*(?:async\s+)?(?:def|function)\s+(\w+)", lines[at])
        if found:
            return found[1]
        found = re.match(r"\s*(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(", lines[at])
        if found:
            return found[1]
    return ""


# ---- recorded runs (read only) ---------------------------------------------------------- #

def _str(value: Any, limit: int = 200) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text[:limit] if text else None


def recorded_runs(folder: str, read: reader_mod.MapRead, part_names: List[str]) -> List[Dict[str, Any]]:
    """The project's own recorded runs, read from ``.hps/runs.json``, each step checked against its own files.

    Nothing here runs the project. A file that is missing, too large, not JSON or shaped differently gives
    no runs; an entry whose parts or files are not the project's own is dropped, never repaired.
    """
    raw = reader_mod.open_within(folder, RUNS_FILE)
    if raw is None:
        return []
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001 -- not JSON is simply no recorded run
        return []
    runs = data.get("runs") if isinstance(data, dict) else None
    if not isinstance(runs, list):
        return []
    known_parts = set(part_names) | {"You"}
    out: List[Dict[str, Any]] = []
    for run in runs[:MAX_RUNS]:
        if not isinstance(run, dict):
            continue
        title, test, end = _str(run.get("title"), 160), _str(run.get("test"), 300), _str(run.get("end"), 400)
        steps_raw = run.get("steps")
        if not title or not test or not end or not isinstance(steps_raw, list) or not steps_raw:
            continue
        steps: List[Dict[str, Any]] = []
        for step in steps_raw[:MAX_STEPS]:
            if not isinstance(step, dict):
                continue
            a, b = _str(step.get("from"), 80), _str(step.get("to"), 80)
            calls_raw = step.get("calls")
            if not a or not b or a not in known_parts or b not in known_parts or not isinstance(calls_raw, list):
                continue
            calls: List[List[Any]] = []
            for call in calls_raw[:MAX_CALLS]:
                if not (isinstance(call, list) and len(call) == 4):
                    continue
                name, said, file, line = call
                if not isinstance(name, str) or not isinstance(file, str) or not isinstance(line, int):
                    continue
                name = name.strip()[:120]
                said = said.strip()[:160] if isinstance(said, str) else ""
                opened = read.file(file)
                if not name or opened is None or not 1 <= line <= opened.lines:
                    continue
                calls.append([name, said, file, line])
            if not calls:
                continue
            steps.append({"from": a, "to": b, "calls": calls})
        if not steps:
            continue
        out.append({"title": title, "test": test, "end": end, "steps": steps})
    return out


# ---- states --------------------------------------------------------------------------- #

def _state_transitions(folder: str, read: reader_mod.MapRead, table: str, column: str,
                       states: List[str]) -> List[Dict[str, Any]]:
    """Moves the project's own code makes between two allowed values of one state column."""
    found: Dict[Tuple[str, str], Dict[str, Any]] = {}
    wanted = set(states)
    update = re.compile(r"UPDATE\s+[\"'`\[]?%s[\"'`\]]?\b" % re.escape(table), re.IGNORECASE)
    stop = re.compile(r'"""|\'\'\'|["\']\s*[,)]|;')
    set_part = re.compile(r"\bSET\b(.*?)(?=\bWHERE\b|$)", re.IGNORECASE | re.DOTALL)
    where_part = re.compile(r"\bWHERE\b(.*)", re.IGNORECASE | re.DOTALL)
    set_value = re.compile(r"\b%s\s*=\s*[?:\w]*['\"]?([\w-]+)" % re.escape(column), re.IGNORECASE)
    where_value = re.compile(r"\b%s\s*=\s*[?:\w]*['\"]?([\w-]+)" % re.escape(column), re.IGNORECASE)
    assign = re.compile(r"\.%s\s*=\s*['\"]([\w-]+)['\"]" % re.escape(column))
    check = re.compile(r"\.%s\s*==?\s*['\"]([\w-]+)['\"]" % re.escape(column))
    for path, lines in _scan(read, folder):
        text = "\n".join(lines)
        for m in update.finditer(text):
            here = text.count("\n", 0, m.start()) + 1
            window = text[m.start():m.start() + 900]
            end = stop.search(window)
            body = window[:end.start()] if end else window
            sets = set_part.search(body)
            wheres = where_part.search(body)
            if not sets or not wheres:
                continue
            to = set_value.search(sets.group(1))
            frm = where_value.search(wheres.group(1))
            if not to or not frm or to.group(1) not in wanted or frm.group(1) not in wanted:
                continue
            if to.group(1) == frm.group(1):
                continue
            key = (frm.group(1), to.group(1))
            row = found.setdefault(key, {"from": key[0], "to": key[1], "n": 0, "proof": []})
            row["n"] += 1
            if len(row["proof"]) < 3:
                row["proof"] += _proofs(folder, path, here, 1)
        for index, line in enumerate(lines):
            for one in assign.finditer(line):
                to = one.group(1)
                if to not in wanted:
                    continue
                guard = None
                for back in range(index, max(-1, index - 12), -1):
                    near = check.search(lines[back])
                    if near:
                        guard = near.group(1)
                        break
                if not guard or guard not in wanted or guard == to:
                    continue
                key = (guard, to)
                row = found.setdefault(key, {"from": key[0], "to": key[1], "n": 0, "proof": []})
                row["n"] += 1
                if len(row["proof"]) < 3:
                    row["proof"] += _proofs(folder, path, index + 1, 1)
    return list(found.values())


def build_states(folder: str, read: reader_mod.MapRead, tables: List[Dict[str, Any]],
                 things: List[Dict[str, Any]], used_tables: Optional[set] = None) -> List[Dict[str, Any]]:
    """One state drawing per state column whose own declaration lists its values, for tables the code uses."""
    thing_of = {name: thing["name"] for thing in things for name in thing["tables"]}
    sheets: List[Dict[str, Any]] = []
    for table in tables:
        if used_tables is not None and table["name"] not in used_tables:
            continue
        for column in table["columns"]:
            allowed = [str(v) for v in (column.get("allowed") or [])]
            if len(allowed) < 2 or len(allowed) > 12:
                continue
            name = column["name"]
            if not _STATE_COLUMN.match(name):
                continue
            moves = _state_transitions(folder, read, table["name"], name, allowed)
            nodes: List[Dict[str, Any]] = []
            start_node: Optional[Dict[str, Any]] = None
            default = column.get("default")
            if isinstance(default, str):
                default = default.strip("'\"")
            if default in allowed:
                start_node = {"id": "(new)", "kind": "start", "name": name, "w": 22, "h": 22, "x": 0, "y": 0,
                              "proof": [], "tech": "", "what": "", "sort": "", "parts": []}
            for value in allowed:
                width = int(max(96, len(value) * 8.8 + 48))
                nodes.append({"id": value, "kind": "state", "name": value, "end": False, "w": width, "h": 40,
                              "x": 0, "y": 0, "proof": _proofs(folder, table["file"], table["line"], 1),
                              "tech": "", "what": "", "sort": "", "parts": []})
            every = ([start_node] if start_node else []) + nodes
            per_row = 4
            gap_x, gap_y = 72, 64
            for i, node in enumerate(every):
                row, col = divmod(i, per_row)
                node["x"] = int(round(col * (260 + gap_x)))
                node["y"] = int(round(40 + row * (40 + gap_y)))
            edges: List[Dict[str, Any]] = []
            if start_node and default in allowed:
                target = next(n for n in nodes if n["id"] == default)
                edges.append({"id": "s0", "a": "(new)", "b": target["id"], "how": "starts",
                              "proof": _proofs(folder, table["file"], table["line"], 1),
                              **_link(start_node, target)})
            by_id = {n["id"]: n for n in nodes}
            for i, move in enumerate(moves):
                a, b = by_id.get(move["from"]), by_id.get(move["to"])
                if a is None or b is None:
                    continue
                edges.append({"id": f"m{i}", "a": a["id"], "b": b["id"], "how": "seen", "n": move.get("n", 0),
                              "proof": move["proof"], **_link(a, b)})
            sheet = tech_mod._graph(f"states:{table['name']}.{name}", None, every, edges, [],
                                    table=table["name"], column=name,
                                    name=thing_of.get(table["name"], table["name"]))
            sheets.append(sheet)
    return sheets


# ---- events --------------------------------------------------------------------------- #

_EMIT = re.compile(
    r"(?<![.`\w])(?:\w+\s*\.\s*)*(?:emit|publish|send_event|dispatchEvent)\s*\(\s*"
    r"(?:['\"]([\w.:\-/*]+)['\"]|([A-Z][A-Z0-9_]{2,}))")
_LISTEN = re.compile(
    r"(?<![.`\w])(?:\w+\s*\.\s*)*(?:on|subscribe)\s*\(\s*"
    r"(?:['\"]([\w.:\-/*]+)['\"]|([A-Z][A-Z0-9_]{2,}))")
# The browser's own events are not the project's messages.
_DOM_EVENTS = frozenset({"click", "input", "change", "keydown", "keyup", "keypress", "mousedown", "mousemove",
                         "mouseup", "pointerdown", "pointermove", "pointerup", "wheel", "scroll", "resize",
                         "load", "DOMContentLoaded", "submit", "focus", "blur", "error", "pageerror", "message",
                         "storage", "popstate", "hashchange", "visibilitychange", "touchstart", "touchend",
                         "touchmove", "contextmenu", "dblclick", "animationend", "transitionend"})


def _event_name(name: Optional[str]) -> Optional[str]:
    if not name or name in _DOM_EVENTS:
        return None
    if len(name) < 3 or not re.match(r"^[A-Za-z][\w.:\-/]*$", name):
        return None
    return name
_CONSTANT = re.compile(r"^[ \t]*([A-Z][A-Z0-9_]{2,})[ \t]*=[ \t]*['\"]([\w.:\-/]+)['\"]", re.MULTILINE)


def _call_args(text: str, start: int) -> str:
    """The text inside the parentheses of a call that opens at ``start`` (bounded)."""
    depth = 0
    for at in range(start, min(len(text), start + 600)):
        ch = text[at]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1:at]
    return ""


def _carried(args: str, event_literal: str) -> List[str]:
    rest = args.replace(event_literal, "", 1) if event_literal else args
    keys: List[str] = []
    brace = re.search(r"\{([^{}]*)\}", rest[:400], re.DOTALL)
    if brace:
        for m in re.finditer(r"[\"\x27]?(\w+)[\"\x27]?\s*:", brace.group(1)):
            if m.group(1) not in keys:
                keys.append(m.group(1))
    for m in re.finditer(r"\b(\w+)\s*=", rest[:400]):
        if m.group(1) not in keys:
            keys.append(m.group(1))
    return keys[:12]


def build_events(folder: str, read: reader_mod.MapRead, group: Any) -> Optional[Dict[str, Any]]:
    """Senders on the left, the message in the middle, listeners on the right — from the calls in the code."""
    constants: Dict[str, str] = {}
    for _, lines in _scan(read, folder):
        for m in _CONSTANT.finditer("\n".join(lines)):
            constants.setdefault(m.group(1), m.group(2))
    events: Dict[str, Dict[str, Any]] = {}
    senders: Dict[str, set] = {}
    listeners: Dict[str, set] = {}
    send_proof: Dict[str, List[Any]] = {}
    listen_proof: Dict[str, List[Any]] = {}
    wildcard: set = set()

    for path, lines in _scan(read, folder):
        text = "\n".join(lines)
        from .service import _part_of_name
        part = _part_of_name(path, group) or "~Other files"
        for m in _EMIT.finditer(text):
            name = _event_name(m.group(1) or constants.get(m.group(2) or ""))
            if not name:
                continue
            line = text.count("\n", 0, m.start()) + 1
            args = _call_args(text, text.find("(", m.start()))
            entry = events.setdefault(name, {"name": name, "carries": [], "quiet": True, "proof": []})
            for key in _carried(args, m.group(0)):
                if key not in entry["carries"]:
                    entry["carries"].append(key)
            if len(entry["proof"]) < 3:
                entry["proof"] += _proofs(folder, path, line, 1)
            senders.setdefault(name, set()).add(part)
            send_proof.setdefault(f"{name}|{part}", _proofs(folder, path, line, 1))
        for m in _LISTEN.finditer(text):
            raw = m.group(1) or constants.get(m.group(2) or "")
            if raw == "*":
                line = text.count("\n", 0, m.start()) + 1
                wildcard.add(part)
                listen_proof.setdefault(f"*|{part}", _proofs(folder, path, line, 1))
                continue
            name = _event_name(raw)
            if not name:
                continue
            line = text.count("\n", 0, m.start()) + 1
            if name in events:  # seen after the sender's file was read already: mark it now
                events[name]["quiet"] = False
            listeners.setdefault(name, set()).add(part)
            listen_proof.setdefault(f"{name}|{part}", _proofs(folder, path, line, 1))
    if not events:
        return None
    # The busiest 24 at most: a drawing of every message the code can send would be a wall, not a picture.
    every = sorted(events, key=lambda name: (-(len(senders.get(name, ())) + len(listeners.get(name, ()))),
                                              name))[:24]
    names = sorted(every)
    for name in names:
        if wildcard or listeners.get(name):
            events[name]["quiet"] = False
    sender_names = sorted({p for n in names for p in senders.get(n, ())})
    listener_names = sorted({p for n in names for p in (listeners.get(n, set()) | wildcard)})
    nodes: List[Dict[str, Any]] = []

    def part_node(part: str, col: int, prefix: str) -> Dict[str, Any]:
        width = tech_mod._wide(part, 200, 320)
        return tech_mod._node(f"{prefix}:{part}", "part", part, width, 46, plain=True, col=col)

    for part in sender_names:
        nodes.append(part_node(part, 0, "from"))
    event_nodes: Dict[str, Dict[str, Any]] = {}
    for name in names:
        entry = events[name]
        carries = f"carries {', '.join(entry['carries'])}" if entry["carries"] else ""
        quiet = "never seen in any test" if entry["quiet"] else ""
        width = tech_mod._wide(name, 220, 420)
        size = tech_mod.box(width, name, carries, quiet)
        node = tech_mod._node(f"event:{name}", "event", name, width, size["h"] + 8,
                              carries=list(entry["carries"]), quiet=bool(entry["quiet"]),
                              col=1, proof=entry["proof"])
        event_nodes[name] = node
    nodes += list(event_nodes.values())
    for part in listener_names:
        nodes.append(part_node(part, 2, "to"))
    columns = [[n for n in nodes if n["col"] == c] for c in (0, 1, 2)]
    heights = []
    x = 0
    widths = [0, 0, 0]
    for c, column in enumerate(columns):
        y = 0.0
        for item in column:
            item["x"] = x
            item["y"] = int(round(y))
            y += item["h"] + 22
        heights.append(y)
        widths[c] = max((item["w"] for item in column), default=220)
        x += widths[c] + 150
    tallest = max(heights) if heights else 0
    for c, column in enumerate(columns):
        for item in column:
            item["y"] = int(round(item["y"] + (tallest - heights[c]) / 2))
    by_id = {n["id"]: n for n in nodes}
    edges: List[Dict[str, Any]] = []
    index = 0
    for name in names:
        event = event_nodes[name]
        for part in sorted(senders.get(name, ())):
            source = by_id[f"from:{part}"]
            edges.append({"id": f"e{index}", "a": source["id"], "b": event["id"], "how": "sends",
                          "proof": send_proof.get(f"{name}|{part}", []), **_link(source, event)})
            index += 1
        for part in sorted(listeners.get(name, set()) | wildcard):
            target = by_id[f"to:{part}"]
            proof = listen_proof.get(f"{name}|{part}") or listen_proof.get(f"*|{part}", [])
            edges.append({"id": f"e{index}", "a": event["id"], "b": target["id"], "how": "hears",
                          "proof": proof, **_link(event, target)})
            index += 1
    return tech_mod._graph("events", None, nodes, edges, [], cols=3)


def group_part_of(path: str, group: Any) -> str:
    from .service import _part_of_name
    return _part_of_name(path, group) or "~Other files"


# ---- API and data ---------------------------------------------------------------------- #

_CALL = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
_DEF = re.compile(r"^\s*(?:async\s+)?(?:def|function)\s+(\w+)")


def _code_index(folder: str, read: reader_mod.MapRead) -> Dict[str, Any]:
    """Functions, what each calls, and the tables each holds a statement for — static, from the text."""
    defs: Dict[str, List[str]] = {}
    calls: Dict[Tuple[str, str], set] = {}
    for path, lines in _scan(read, folder):
        current = ""
        for index, line in enumerate(lines):
            m = _DEF.match(line)
            if m:
                current = m.group(1)
                defs.setdefault(current, [])
                if path not in defs[current]:
                    defs[current].append(path)
                continue
            if not current:
                continue
            bucket = calls.setdefault((path, current), set())
            for found in _CALL.finditer(line):
                name = found.group(1)
                if name not in ("if", "for", "while", "return", "print", "len", "str", "int", "dict", "list",
                                "range", "open", "set", "tuple", "bool", "float", "type", "isinstance"):
                    bucket.add(name)
    return {"defs": defs, "calls": calls}


def api_data(folder: str, read: reader_mod.MapRead, routes: List[Dict[str, Any]],
              things: List[Dict[str, Any]], uses: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Which routes (by group) create, read, update or delete each thing the database keeps."""
    index = _code_index(folder, read)
    defs, calls = index["defs"], index["calls"]
    uses_by_fn: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for use in uses:
        if not use.get("fn") or not use.get("file"):
            continue
        uses_by_fn.setdefault((use["file"], use["fn"]), []).append(use)
    thing_of = {name: thing["name"] for thing in things for name in thing["tables"]}
    letter = {"insert": "C", "replace": "C", "select": "R", "join": "R", "update": "U", "delete": "D"}

    def closure(file: str, name: str) -> List[Tuple[str, str]]:
        seen: List[Tuple[str, str]] = []
        todo = [(file, name)]
        for _ in range(4):
            nxt: List[Tuple[str, str]] = []
            for here_file, here in todo:
                if (here_file, here) in seen:
                    continue
                seen.append((here_file, here))
                for called in sorted(calls.get((here_file, here), ())):
                    where = defs.get(called)
                    if not where:
                        continue
                    if here_file in where:
                        nxt.append((here_file, called))
                    elif len(where) == 1:
                        nxt.append((where[0], called))
            todo = [one for one in nxt if one not in seen]
            if not todo:
                break
        return seen

    groups: Dict[str, Dict[str, Any]] = {}
    touching = 0
    for route in routes:
        path = str(route.get("path") or "")
        skip = {"api", "v1", "v2", "v3", "stewardship", "projects", "project", "project-map", "plugins",
                "hermes-project-stewardship"}
        bits = [bit for bit in path.split("/") if bit and not bit.startswith(("{", ":")) and bit not in skip]
        group_name = bits[0] if bits else "other"
        if len(group_name) > 24:
            group_name = group_name[:24]
        row = groups.setdefault(group_name, {"name": group_name, "n": 0, "methods": {}, "seen": 0, "data": {}})
        row["n"] += 1
        row["methods"][route["method"]] = row["methods"].get(route["method"], 0) + 1
        handler = route.get("name") or ""
        if not handler or handler not in defs:
            continue
        found = False
        for fn_file, fn_name in closure(route["file"], handler):
            for use in uses_by_fn.get((fn_file, fn_name), []):
                thing = thing_of.get(use["table"])
                if not thing:
                    continue
                found = True
                had = row["data"].get(thing, "")
                row["data"][thing] = "".join(c for c in "CRUD" if c in had or c == letter.get(use["verb"], ""))
        if found:
            row["seen"] += 1
            touching += 1
    kept = [row for row in groups.values() if row["data"]]
    if not kept:
        return {"seen": 0, "groups": [], "things": [], "id": "api"}
    kept.sort(key=lambda row: (-row["n"], row["name"]))
    used_things = sorted({thing for row in kept for thing in row["data"]})
    return {"seen": touching, "groups": kept, "things": used_things, "id": "api"}


# ---- deployment ------------------------------------------------------------------------ #

def _dockerfile(folder: str, path: str) -> Dict[str, Any]:
    raw = reader_mod.open_within(folder, path)
    lines = raw.decode("utf-8", "replace").splitlines() if raw else []
    image, ports, cmd, line = "", [], "", 1
    for at, text in enumerate(lines, start=1):
        m = re.match(r"\s*FROM\s+(\S+)", text, re.I)
        if m and not image:
            image, line = m.group(1), at
        m = re.match(r"\s*EXPOSE\s+(.+)", text, re.I)
        if m:
            ports += [p.strip() for p in m.group(1).split() if p.strip().isdigit()]
        m = re.match(r"\s*(?:CMD|ENTRYPOINT)\s+(.+)", text, re.I)
        if m:
            cmd = m.group(1).strip()[:120]
    return {"image": image, "ports": ports, "cmd": cmd, "line": line}


def _line_match(text: str, pattern: str, start: int = 1) -> int:
    """The first line at or after ``start`` that matches the regex, or 1."""
    for number, row in enumerate(text.splitlines(), start=1):
        if number >= start and re.search(pattern, row):
            return number
    return max(1, start)


def _compose_document(folder: str, read: reader_mod.MapRead, path: str) -> Dict[str, Any]:
    """A compose file read with the small YAML reader, with the line of each service, volume and dependency."""
    from . import yaml_lite
    text = reader_mod.text_in(read, path) or ""
    doc = yaml_lite.parse(text)
    if not isinstance(doc, dict):
        return {"services": [], "networks": [], "volumes": [], "text": text}
    raw_services = doc.get("services")
    services: List[Dict[str, Any]] = []
    if isinstance(raw_services, dict):
        for name, entry in raw_services.items():
            if not isinstance(entry, dict):
                continue
            line = _line_match(text, r"^\s{2}" + re.escape(str(name)) + r"\s*:\s*$")
            ports = _str_list(entry.get("ports"))
            volumes = _str_list(entry.get("volumes"))
            depends = entry.get("depends_on")
            if isinstance(depends, dict):
                depends = list(depends)
            depends = _str_list(depends) if depends else []
            networks = entry.get("networks")
            networks = list(networks) if isinstance(networks, dict) else _str_list(networks)
            services.append({
                "name": str(name), "line": line, "image": str(entry.get("image") or ""),
                "build": str(entry.get("build") or "") if entry.get("build") else "",
                "container_name": str(entry.get("container_name") or ""),
                "command": entry.get("command"), "ports": ports,
                "network_mode": str(entry.get("network_mode") or ""), "volumes": volumes,
                "depends_on": depends, "networks": networks,
                "restart": str(entry.get("restart") or ""),
                "environment": _str_list(entry.get("environment")),
            })
            services[-1]["depends_lines"] = {
                dep: _line_match(text, r"-\s*[\"']?" + re.escape(dep) + r"[\"']?\s*$", line) for dep in depends}
            services[-1]["volume_lines"] = {
                vol: _line_match(text, re.escape(vol.split(":")[0]), line) for vol in volumes}
            services[-1]["port_lines"] = {
                port: _line_match(text, re.escape(port), line) for port in ports}
    networks_top = doc.get("networks")
    networks = list(networks_top) if isinstance(networks_top, dict) else _str_list(networks_top)
    volumes_top = doc.get("volumes")
    volumes = list(volumes_top) if isinstance(volumes_top, dict) else _str_list(volumes_top)
    return {"services": services, "networks": networks, "volumes": volumes, "text": text}


def _str_list(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(one) for one in value if isinstance(one, (str, int)) and str(one).strip()]
    return []


def _command_words(command: Any) -> str:
    if isinstance(command, list):
        return " ".join(str(one) for one in command)
    return str(command or "").strip()


def _bindings(service: Dict[str, Any]) -> List[str]:
    """Where a declared service is reachable: its command host, loopback command flag, or published ports."""
    out: List[str] = []
    words = _command_words(service.get("command"))
    if service.get("network_mode"):
        out.append("host network" if service["network_mode"] == "host" else f"network {service['network_mode']}")
    for port in service.get("ports") or []:
        out.append(_port_binding(port))
    if "--host" in words:
        found = re.search(r"--host\s+(\S+)", words)
        if found:
            out.append(f"{found.group(1)} only")
    return out


def _port_binding(spec: str) -> str:
    pieces = str(spec).split(":")
    if len(pieces) >= 3:
        return f"{pieces[0]} port {pieces[1]} to {pieces[2]}"
    if len(pieces) == 2:
        return f"port {pieces[0]} to {pieces[1]}"
    return f"port {pieces[0]}"


def _volume_parts(spec: str) -> Tuple[str, str]:
    """A compose volume's source and target, and nothing else (mode suffixes are not part of either)."""
    pieces = str(spec).split(":")
    if len(pieces) >= 2:
        return pieces[0], pieces[1]
    return pieces[0], ""


def _observed_deployment(folder: str, read: reader_mod.MapRead) -> Dict[str, Any]:
    """An optional recorded observation of the deployment (``.hps/deployment.json``), never a live status.

    Format: ``{"services": [{"name": "<service>", "state": "running|stopped", "ports": ["..."],
    "health": "..."}]}``. An absent or unreadable file is no observation; declared Compose stays declared."""
    import json
    text = reader_mod.text_in(read, ".hps/deployment.json")
    if not text:
        return {}
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("services"), list):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for one in data["services"][:60]:
        if isinstance(one, dict) and isinstance(one.get("name"), str) and one["name"]:
            out[one["name"]] = {"state": str(one.get("state") or "")[:40],
                                "ports": _str_list(one.get("ports"))[:12],
                                "health": str(one.get("health") or "")[:40]}
    return out


def _systemd(folder: str, path: str) -> Dict[str, Any]:
    raw = reader_mod.open_within(folder, path)
    lines = raw.decode("utf-8", "replace").splitlines() if raw else []
    description, exec_start, line = "", "", 1
    for at, text in enumerate(lines, start=1):
        m = re.match(r"\s*Description\s*=\s*(.+)", text)
        if m:
            description = m.group(1).strip()[:160]
        m = re.match(r"\s*ExecStart\s*=\s*(.+)", text)
        if m and not exec_start:
            exec_start, line = m.group(1).strip()[:200], at
    return {"description": description, "exec": exec_start, "line": line}


def build_deployment(folder: str, read: reader_mod.MapRead) -> Optional[Dict[str, Any]]:
    """Where the project runs: Compose services on a host, their network boundary, bindings and storage.

    Declared topology comes from Compose (Dockerfile and systemd units too); it never claims a service is
    live. An optional recorded observation (``.hps/deployment.json``) is shown beside it and marked observed.
    Startup dependencies (``depends_on``) are drawn as 'starts first', never as network traffic.
    """
    dockerfiles = [f.path for f in read.files if f.path.rsplit("/", 1)[-1].startswith("Dockerfile")]
    compose_files = [f.path for f in read.files
                     if f.path.rsplit("/", 1)[-1] in ("docker-compose.yml", "docker-compose.yaml", "compose.yaml", "compose.yml")]
    units = [f.path for f in read.files if f.path.endswith(".service")] if not compose_files else []
    plugins = [f.path for f in read.files if f.path == "plugin.yaml"]
    if not dockerfiles and not compose_files and not units and not plugins:
        return None
    observed = _observed_deployment(folder, read)
    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    frames: List[Dict[str, Any]] = []
    service_nodes: List[Dict[str, Any]] = []
    storage_nodes: List[Dict[str, Any]] = []
    other_nodes: List[Dict[str, Any]] = []
    host_label = ""
    compose_file = ""
    declared_networks: List[str] = []
    declared_volumes: List[str] = []
    if compose_files:
        compose_file = compose_files[0]
        doc = _compose_document(folder, read, compose_file)
        declared_networks = doc.get("networks") or []
        declared_volumes = doc.get("volumes") or []
        mode_names = {one["network_mode"] for one in doc["services"] if one.get("network_mode")}
        if any(one["networks"] for one in doc["services"]):
            named = sorted({n for one in doc["services"] for n in one["networks"]})
            boundary = "network " + ", ".join(named)
        elif mode_names:
            boundary = "host network" if "host" in mode_names else ", ".join(sorted(mode_names))
        elif declared_networks:
            boundary = "network " + ", ".join(declared_networks)
        else:
            boundary = "default network"
        host_label = "Docker host / " + boundary
        mounts: Dict[str, Dict[str, Any]] = {}
        dep_specs: List[Tuple[str, str, Dict[str, Any]]] = []
        for service in doc["services"]:
            name = service["name"]
            tech = service.get("container_name") or service.get("image") or (f"built from {service['build']}" if service.get("build") else "")
            command = _command_words(service.get("command"))
            binds = _bindings(service)
            seen = observed.get(name)
            if seen:
                state_words = ", ".join(word for word in (seen.get("state"), seen.get("health")) if word)
                binds = binds + ([f"observed: {state_words}"] if state_words else [])
            node = tech_mod._node(f"svc:{name}", "service", name, 192, 86,
                                  title=name, tech=tech, what=command, sort="service",
                                  image=service.get("image", ""), build=service.get("build", ""),
                                  command=command, ports=list(service.get("ports") or []),
                                  network_mode=service.get("network_mode", ""), binding=binds,
                                  depends_on=list(service.get("depends_on") or []),
                                  basis="configured", observed=bool(seen), observed_state=seen,
                                  proof=_proofs(folder, compose_file, int(service["line"]), 1),
                                  icon="monitor" if ("dashboard" in name.lower() or "--no-open" in command) else "server")
            service_nodes.append(node)
            for spec in service.get("volumes") or []:
                source, target = _volume_parts(spec)
                if not source:
                    continue
                entry = mounts.setdefault(source, {"name": source, "targets": [], "proof": []})
                if target and target not in entry["targets"]:
                    entry["targets"].append(target)
                if name not in [m[0] for m in entry.get("mounted_by", [])]:
                    entry.setdefault("mounted_by", []).append((name, spec))
                line = int(service.get("volume_lines", {}).get(spec, service["line"]))
                proof = _proofs(folder, compose_file, line, 1)
                if proof and len(entry["proof"]) < 2:
                    entry["proof"].append(proof[0])
            for dep in service.get("depends_on") or []:
                dep_specs.append((name, dep, service))
        for name, dep, service in dep_specs:
            source = next((n for n in service_nodes if n["name"] == dep), None)
            target = next((n for n in service_nodes if n["name"] == name), None)
            if source is None or target is None:
                continue
            line = int(service.get("depends_lines", {}).get(dep, service["line"]))
            edges.append({"id": f"dep:{dep}:{name}", "a": source["id"], "b": target["id"], "how": "needs",
                          "says": "starts first", "n": 1,
                          "proof": _proofs(folder, compose_file, line, 1)})
        for source, entry in mounts.items():
            by = entry.get("mounted_by", [])
            targets = ", ".join(entry["targets"])
            many = len(by) > 1
            name = source if source in declared_volumes else ("Shared folder" if many else source)
            what = (f"Both containers mount the same host folder at {targets}." if len(by) == 2
                    else (f"{len(by)} services mount the same folder at {targets}." if many
                          else (f"Mounted at {targets}." if targets else "A storage volume declared in Compose.")))
            if source in declared_volumes:
                what = f"A named volume declared in Compose, mounted at {targets}." if targets else what
            node = tech_mod._node(f"vol:{source}", "store", name, 192, 86, title=name, tech=source,
                                  what=what, sort="store", basis="configured", icon="database",
                                  shared=many, mounts=targets, proof=entry["proof"][:1])
            storage_nodes.append(node)
            for svc_name, spec in by:
                svc = next((n for n in service_nodes if n["name"] == svc_name), None)
                if svc is None:
                    continue
                svc_doc = next((one for one in doc["services"] if one["name"] == svc_name), {})
                line = int(svc_doc.get("volume_lines", {}).get(spec, 1))
                edges.append({"id": f"mount:{svc_name}:{source}", "a": svc["id"], "b": node["id"], "how": "mount",
                              "says": "mount", "n": 1, "proof": _proofs(folder, compose_file, line, 1)})
    if not compose_files and dockerfiles:
        info = _dockerfile(folder, dockerfiles[0])
        label = info["image"] or dockerfiles[0].rsplit("/", 1)[-1]
        tech = f"{info['image']}" + (f", port {', '.join(info['ports'])}" if info["ports"] else "")
        node = tech_mod._node("image", "service", label, 240, 86, title=label, tech=tech, what=info["cmd"],
                              sort="service", basis="configured", icon="server",
                              proof=_proofs(folder, dockerfiles[0], info["line"], 1))
        service_nodes.append(node)
        host_label = "Docker host / built from " + dockerfiles[0]
    for at, path in enumerate(units):
        info = _systemd(folder, path)
        name = path.rsplit("/", 1)[-1]
        label = info["description"] or name
        node = tech_mod._node(f"unit:{at}", "service", label, 240, 86, title=label, tech=info["exec"],
                              what=name, sort="service", basis="configured", icon="server",
                              proof=_proofs(folder, path, info["line"], 1))
        other_nodes.append(node)
        frames.append(tech_mod._frame(f"unit-frame:{at}", name, "place", 0, 0, 260, 120, hidden=True))
    for at, path in enumerate(plugins):
        from . import yaml_lite
        text = reader_mod.text_in(read, path) or ""
        doc = yaml_lite.parse(text) or {}
        if isinstance(doc, dict):
            label = str(doc.get("name") or "Hermes plugin")
            version = str(doc.get("version") or "")
            node = tech_mod._node(f"plugin:{label}", "service", label, 220, 86, title=label,
                                  tech=f"plugin {version}".strip(), what="A Hermes plugin, declared in plugin.yaml",
                                  sort="service", basis="configured", icon="plug",
                                  proof=_proofs(folder, path, 1, 1))
            other_nodes.append(node)
    nodes = service_nodes + storage_nodes + other_nodes
    if not nodes:
        return None
    # ---- layout: isometric host grouping (B Layers): services above, storage below
    top = (service_nodes + [n for n in other_nodes])[:]
    for index, node in enumerate(top):
        if index < 2 and len(top) == 2:
            cx, cy = [(338, 132), (741, 132)][index]
        elif len(top) == 3:
            cx, cy = [(220, 132), (540, 132), (860, 132)][index]
        else:
            cols = 3
            col, row = index % cols, index // cols
            cx = [220, 540, 860][col]
            cy = 132 + row * 190
        node["w"], node["h"] = 192, 86
        node["x"], node["y"] = int(cx - 96), int(cy - 36)
    bottom = max((n["y"] + n["h"] for n in top), default=200)
    for index, node in enumerate(storage_nodes):
        count = len(storage_nodes)
        cx = 540 if count == 1 else int(540 + (index - (count - 1) / 2) * 330)
        cy = bottom + 178 if count else 0
        node["w"], node["h"] = 192, 86
        node["x"], node["y"] = int(cx - 96), int(cy - 36)
    bottom = max((n["y"] + n["h"] for n in nodes), default=200)
    frame_w = 1060
    frame_h = max(468, bottom - 6 + 34)
    frames.append(tech_mod._frame("host", host_label or "Docker host", "place", 10, 6, frame_w, frame_h))
    width = 1080
    height = max(480, 6 + frame_h + 6)
    by_id = {n["id"]: n for n in nodes}
    for edge in edges:
        a, b = by_id.get(edge["a"]), by_id.get(edge["b"])
        if a is None or b is None:
            continue
        pa = _border(a, (b["x"] + b["w"] / 2, b["y"] + b["h"] / 2))
        pb = _border(b, (a["x"] + a["w"] / 2, a["y"] + a["h"] / 2))
        edge["pts"] = [pa, pb]
        edge["curve"] = True
    graph = tech_mod._graph("runs", None, nodes, edges, frames)
    graph.update({"w": width, "h": height, "how": "layers", "declared": True, "observed": bool(observed),
                  "compose": compose_file, "networks": declared_networks, "volumes": declared_volumes,
                  "host": host_label})
    return graph


# keep the module-level name used by build_events' inner helper out of the linter's way
def _unused() -> None:  # pragma: no cover
    return None
