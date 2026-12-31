"""The Atlas: the data the approved Map screens draw, built from the project's own folder.

Every box and arrow is decided by plain code from what the reader saw in the files (imports, routes,
build steps, tables, git history). Each arrow keeps the file and line that prove it. Names and sentences
are plain words taken from the project itself (folder, module and table names); nothing is invented.
"""
from __future__ import annotations

import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from . import grouping as grouping_mod
from . import reader as reader_mod
from . import atlas_tech as tech_mod
from . import atlas_behaviour as behaviour_mod
from . import atlas_components as components_mod
from . import naming as naming_mod
from . import workflows as workflows_mod
from .errors import NotThere
from .service import (
    ProjectMap,
    _database,
    _folder_name,
    _module_index,
    _part_of_name,
    _resolve_links,
)
from .source import git_resolver, source_index, source_of

NAME, SUB = 8.4, 7.5  # width of a letter at 14 px bold and 12.5 px, in the app's code font
MARGIN = 4
MOST_OUTSIDE = 6  # outside libraries drawn one by one; the rest are counted in one box


def plural(n: int, word: str) -> str:
    """One file, two files: never "1 files"."""
    return f"{n} {word}{'' if n == 1 else 's'}"


def _rows(text: str, chars: int) -> int:
    chars = max(6, chars - 1)
    n, room = 1, chars
    for word in re.split(r"\s+", str(text).strip()):
        for bit in re.split(r"(?<=[_/.-])", word):
            if not bit:
                continue
            if len(bit) > room and room < chars:
                n += 1
                room = chars
            room -= len(bit)
        room -= 1
    return n


def _box(w: int, name: str, tech: str = "", what: str = "") -> Dict[str, int]:
    inner = w - 28 - 28
    return {"w": w, "h": 23 + 19 * _rows(name, int(inner / NAME))
            + (17 * _rows(tech, int(inner / SUB)) if tech else 0)
            + (3 + 17 * _rows(what, int(inner / SUB)) if what else 0)}


def _label(text: str, chars: int = 13, how: str = "") -> Dict[str, Any]:
    words = text.split()
    lines = [""]
    for w in words:
        if lines[-1] and len(lines[-1]) + 1 + len(w) > chars:
            lines.append(w)
        else:
            lines[-1] = (lines[-1] + " " + w).strip()
    return {"lines": lines, **({"how": how} if how else {}),
            "w": max(len(x) for x in lines + ([f"[{how}]" if how else ""])) * 7.2 + 14,
            "h": 16 * (len(lines) + bool(how)) + 4}


def _text_of(folder: str, path: str, line: int) -> Optional[str]:
    """One line of a project file by the map's own rule: bounded read, secrets redacted."""
    raw = reader_mod.open_within(folder, path)
    if raw is None:
        return None
    try:
        lines = raw.decode("utf-8", "replace").splitlines()
    except Exception:  # noqa: BLE001
        return None
    if not 0 < line <= len(lines):
        return None
    return reader_mod._tidy_line(lines[line - 1]).strip()

def _proof(folder: str, path: str, line: int) -> Optional[Tuple[str, int, str]]:
    text = _text_of(folder, path, line)
    return (path, line, text[:200]) if text else None


def _stack(nodes: List[Dict[str, Any]], x: int, height: Optional[int] = None, gap: int = 24) -> int:
    """Place nodes in one column at x, evenly inside ``height`` when given. Returns the column height."""
    if not nodes:
        return 0
    total = sum(n["h"] for n in nodes)
    span = height if height and height > total else total + gap * (len(nodes) + 1)
    free = span - total - gap * (len(nodes) + 1)
    step = free / (len(nodes) + 1)
    y = step if height and height > total else gap + max(0.0, step)
    for node in nodes:
        node["x"], node["y"] = x, round(y, 1)
        y += node["h"] + gap + max(0.0, step)
    return span


def _edge(eid: str, a: Dict[str, Any], b: Dict[str, Any], says: str, how: str,
          proof: Optional[Tuple[str, int, str]], *, both: bool = False) -> Optional[Dict[str, Any]]:
    """A straight arrow between two box edges at the same height, with its label above it."""
    if a["x"] + a["w"] <= b["x"]:
        x1, x2 = a["x"] + a["w"], b["x"]
    elif b["x"] + b["w"] <= a["x"]:
        x1, x2 = b["x"] + b["w"], a["x"]
    elif a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"]:
        top, bottom = (a, b) if a["y"] + a["h"] <= b["y"] else (b, a)
        x = int(round(top["x"] + top["w"] / 2))
        y1, y2 = top["y"] + top["h"], bottom["y"]
        label = _label(says, 13, how)
        return {"id": eid, "a": a["id"], "b": b["id"], "says": says, "how": how,
                "proof": [list(proof)] if proof else [], "pts": [[x, y1], [x, y2]],
                "label": label, "lx": round(x + 10, 1), "ly": round((y1 + y2) / 2 - label["h"] / 2, 1),
                **({"both": True} if both else {})}
    else:
        return None
    y = int(round(a["y"] + a["h"] / 2))
    if not (b["y"] + 6 <= y <= b["y"] + b["h"] - 6):
        y = int(round(b["y"] + b["h"] / 2))
    label = _label(says, 13, how)
    lx = round((x1 + x2) / 2 - label["w"] / 2, 1)
    ly = round(y - label["h"] / 2 - 4, 1)
    edge = {"id": eid, "a": a["id"], "b": b["id"], "says": says, "how": how,
            "proof": [list(proof)] if proof else [], "pts": [[x1, y], [x2, y]],
            "label": label, "lx": lx, "ly": ly}
    if both:
        edge["both"] = True
    return edge


def _elbowed(edge: Dict[str, Any], a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """The same edge turned in the empty column between two boxes: out of a's side, along the column, into b.

    Both ends sit on the side of their own box at the box's middle, so the line never runs through a box that
    stands between them. Its words stand in the empty column too, never over a box."""
    if b["x"] >= a["x"] + a["w"]:
        x1, x2 = a["x"] + a["w"], b["x"]
    elif b["x"] + b["w"] <= a["x"]:
        x1, x2 = a["x"], b["x"] + b["w"]
    else:
        return edge
    y1, y2 = round(a["y"] + a["h"] / 2, 1), round(b["y"] + b["h"] / 2, 1)
    middle = round((x1 + x2) / 2, 1)
    edge["pts"] = [[x1, y1], [middle, y1], [middle, y2], [x2, y2]] if y1 != y2 else [[x1, y1], [x2, y2]]
    label = edge.get("label")
    if label:
        edge["lx"] = round(middle - label["w"] / 2, 1)
        edge["ly"] = round((y1 + y2) / 2 - label["h"] / 2, 1) if y1 != y2 else round(y1 - label["h"] - 6, 1)
    return edge


def _spread_labels(edges: List[Dict[str, Any]]) -> None:
    """Words that would stand on the same spot are moved up, one above the last, so none covers another."""
    placed: List[Tuple[float, float, float, float]] = []
    for edge in edges:
        label = edge.get("label")
        if not label or edge.get("lx") is None:
            continue
        for _ in range(8):
            box = (edge["lx"], edge["ly"], edge["lx"] + label["w"], edge["ly"] + label["h"])
            clash = any(box[0] < p[2] and p[0] < box[2] and box[1] < p[3] and p[1] < box[3] for p in placed)
            if not clash:
                break
            edge["ly"] = round(edge["ly"] - label["h"] - 4, 1)
        placed.append((edge["lx"], edge["ly"], edge["lx"] + label["w"], edge["ly"] + label["h"]))


def _pack_labels(edges: List[Dict[str, Any]]) -> None:
    """Words beside one column are set one under the other, each at its own line or below the last: none covers."""
    shown = [e for e in edges if e.get("label") and e.get("lx") is not None]
    shown.sort(key=lambda e: e["ly"])
    bottom = -10_000.0
    for edge in shown:
        label = edge["label"]
        edge["ly"] = round(max(edge["ly"], bottom + 4), 1)
        bottom = edge["ly"] + label["h"]


def _graph(gid: str, kind: str, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
           frames: Optional[List[Dict[str, Any]]] = None, title: Optional[str] = None) -> Dict[str, Any]:
    for n in nodes:
        n.setdefault("proof", [])
        n.setdefault("parts", [])
        n.setdefault("tech", "")
        n.setdefault("what", "")
        n.setdefault("sort", "")
    used = [n for n in nodes if "x" in n]
    w = max((n["x"] + n["w"] for n in used), default=0) + MARGIN
    h = max((n["y"] + n["h"] for n in used), default=0) + MARGIN
    for f in frames or []:
        w = max(w, f["x"] + f["w"] + MARGIN)
        h = max(h, f["y"] + f["h"] + MARGIN)
    out = {"id": gid, "kind": kind, "nodes": nodes, "edges": edges, "frames": frames or [],
           "title": title, "w": int(round(w)), "h": int(round(h)),
           "measured": {"cross": 0, "through": [], "bends": 0, "length": 0}, "how": "layered"}
    return out


# ---------------------------------------------------------------------------------------------- #
# The drawings                                                                                    #
# ---------------------------------------------------------------------------------------------- #

def _context_nodes(folder: str, label: str, read: reader_mod.MapRead,
                   links: List[Dict[str, Any]], part_names: List[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """People on the left, the project in the middle, the outside libraries it imports on the right."""
    persons: List[Dict[str, Any]] = [
        {"id": "owner", "kind": "person", "name": "Project owner",
         "what": "Reads the map and steers the work", "sort": "a"}
    ]
    seen: Dict[str, Dict[str, Any]] = {}
    counts: Dict[str, int] = {}
    for link in links:
        if not link.get("external"):
            continue
        name = str(link.get("to_name") or "").split(".")[0]
        if not name or name in part_names or name == "__future__" or name in sys.stdlib_module_names:
            continue
        counts[name] = counts.get(name, 0) + 1
        if name in seen:
            continue
        proof = _proof(folder, link["from"]["file"], int(link["from"]["line"]))
        if proof is None:
            continue
        seen[name] = {"id": f"lib_{len(seen)}", "kind": "system", "name": name,
                      "what": "Outside library the project imports", "proof": [list(proof)], "sort": name}
    ranked = sorted(seen.values(), key=lambda one: (-counts.get(one["name"], 0), one["name"]))
    keep = ranked[:MOST_OUTSIDE]
    systems: List[Dict[str, Any]] = []
    for item in sorted(keep, key=lambda one: one["name"]):
        item.update(_box(232, item["name"], "", item["what"]))
        systems.append(item)
    rest = len(ranked) - len(keep)
    if rest:
        more = {"id": "lib_more", "kind": "system", "name": "More libraries",
                "what": f"{rest} more libraries the project imports", "proof": [], "sort": "zz"}
        more.update(_box(232, more["name"], "", more["what"]))
        systems.append(more)
    for p in persons:
        p.update(_box(232, p["name"], "", p["what"]))
    return persons, systems


def _build_context(folder: str, label: str, read: reader_mod.MapRead, links: List[Dict[str, Any]],
                   part_names: List[str]) -> Dict[str, Any]:
    persons, systems = _context_nodes(folder, label, read, links, part_names)
    tables = _database(read).get("tables") or []
    pieces: List[Dict[str, Any]] = [{"id": "project", "kind": "piece", "name": label}]
    if tables:
        pieces.append({"id": "store_db", "kind": "store", "name": "Database"})
    project = {"id": "project", "kind": "project", "name": label, "w": 320, "h": 0,
               "proof": [], "parts": [], "tech": "", "what": "", "pieces": pieces}
    routes = [(f.path, r) for f in read.files for r in f.routes]
    commands = [(f.path, s) for f in read.files for s in f.steps]
    specs: List[Tuple[str, str, str, str, Optional[Tuple[str, int, str]]]] = []
    if routes:
        path, r = routes[0]
        proof = _proof(folder, path, int(r["line"]))
        if proof:
            specs.append(("owner", "project", "sends requests to", "HTTP", proof))
    if commands:
        path, c = commands[0]
        proof = _proof(folder, path, int(c.get("line") or 1))
        if proof:
            specs.append(("owner", "project", "types commands into", "Command", proof))
    if not specs:
        for f in read.files:
            if f.path.lower().endswith(("readme.md", "readme.txt", "readme")):
                proof = _proof(folder, f.path, 1)
                if proof:
                    specs.append(("owner", "project", "reads about", "Document", proof))
                break
    height = max(len(systems) * 130 + 40, 220, len(specs) * 60 + 80)
    for sys_node in systems:
        if not sys_node.get("proof"):
            continue
        specs.append(("project", sys_node["id"], "imports", "import", tuple(sys_node["proof"][0])))
    project["h"] = height
    _stack(persons, 0, height)
    project["x"], project["y"] = 471, 0
    _stack(systems, 1030, height)
    nodes = persons + [project] + systems
    by_id = {n["id"]: n for n in nodes}
    edges: List[Dict[str, Any]] = []
    for i, (a_id, b_id, says, how, proof) in enumerate(specs):
        e = _edge(f"e{i}", by_id[a_id], by_id[b_id], says, how, proof)
        if e:
            edges.append(_elbowed(e, by_id[a_id], by_id[b_id]))
    _spread_labels(edges)
    return _graph("context", "context", nodes, edges, title=label)


def _build_blocks(folder: str, label: str, read: reader_mod.MapRead, context: Dict[str, Any]) -> Dict[str, Any]:
    """The same people and outside things, with what the project keeps: an own frame, a piece and stores."""
    nodes: List[Dict[str, Any]] = []
    for n in context["nodes"]:
        copy = {k: v for k, v in n.items() if k not in ("x", "y")}
        if n["id"] == "project":
            copy["kind"] = "piece"
        copy.setdefault("short", False)
        nodes.append(copy)
    tables = _database(read).get("tables") or []
    stores: List[Dict[str, Any]] = []
    if tables and tables[0].get("file") and tables[0].get("line"):
        p = _proof(folder, tables[0]["file"], int(tables[0]["line"]))
        if p:
            store = {"id": "store_db", "kind": "store", "name": "Database",
                     "what": "Tables the code creates and reads", "proof": [list(p)], "sort": "db"}
            store.update(_box(232, store["name"], "", store["what"]))
            stores.append(store)
    person = [n for n in nodes if n["kind"] == "person"]
    piece = [n for n in nodes if n["id"] == "project"]
    system = [n for n in nodes if n["kind"] == "system"]
    height = max(260, len(system) * 130 + 40, len(person) * 110)
    frame = {"id": "own", "label": label, "kind": "own", "x": 400, "y": 20, "w": 520, "h": height,
             "tx": 60, "ty": 0, "hidden": False}
    for n in piece:
        n["x"], n["y"] = frame["x"] + 24, frame["y"] + 64
        n["w"] = frame["w"] - 48
        n["h"] = min(max(n["h"], 120), 200)
        frame["h"] = max(frame["h"], n["y"] + n["h"] + 30 - frame["y"])
    below = frame["y"] + frame["h"] + 20
    for st in stores:
        st["x"], st["y"] = frame["x"] + 24, below
        st["w"] = frame["w"] - 48
        below += st["h"] + 20
        frame["h"] = max(frame["h"], st["y"] + st["h"] + 24 - frame["y"])
    _stack(person, 0, frame["h"])
    _stack(system, 1000, frame["h"])
    by_id = {n["id"]: n for n in nodes + stores}
    edges: List[Dict[str, Any]] = []
    for i, old in enumerate(context["edges"]):
        e = _edge(f"b{i}", by_id[old["a"]], by_id[old["b"]], old["says"], old["how"], None)
        if e:
            e["proof"] = old["proof"]
            edges.append(_elbowed(e, by_id[old["a"]], by_id[old["b"]]))
    for i, st in enumerate(stores):
        e = _edge(f"s{i}", by_id["project"], st, "keeps data in", "SQL", None)
        if e:
            e["proof"] = st["proof"]
            edges.append(_elbowed(e, by_id["project"], st))
    _spread_labels(edges)
    return _graph("blocks", "blocks", nodes + stores, edges, frames=[frame], title=label)


def _build_parts(folder: str, group: Any, links: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One box per part; an arrow from a part to the part it uses, with how many imports prove it."""
    nodes: List[Dict[str, Any]] = []
    parts = list(group.parts)
    for i, part in enumerate(parts):
        what = plural(len(part.files), "file")
        node = {"id": f"part_{i}", "kind": "part", "name": part.name, "what": what, "w": 200,
                "h": 0, "parts": [], "proof": [], "tech": "", "sort": part.name}
        node.update(_box(200, part.name, "", what))
        node["h"] = node["h"] + 22  # the screens print the file and line count under the name, then the changes
        nodes.append(node)
    _stack(nodes, 0, gap=46)
    by_name = {n["name"]: n for n in nodes}
    counts: Dict[Tuple[str, str], int] = {}
    proof: Dict[Tuple[str, str], List[Any]] = {}
    for link in links:
        if link["to"] is None:
            continue
        a_part = _part_of_name(link["from"]["file"], group)
        b_part = _part_of_name(link["to"], group)
        if not a_part or not b_part or a_part == b_part:
            continue
        counts[(a_part, b_part)] = counts.get((a_part, b_part), 0) + 1
        if (a_part, b_part) not in proof:
            p = _proof(folder, link["from"]["file"], int(link["from"]["line"]))
            if p:
                proof[(a_part, b_part)] = [list(p)]
    edges: List[Dict[str, Any]] = []
    for i, ((a_name, b_name), n) in enumerate(sorted(counts.items(), key=lambda kv: -kv[1])):
        a, b = by_name.get(a_name), by_name.get(b_name)
        if not a or not b:
            continue
        e = _edge(f"p{i}", a, b, f"uses ({n})", "import", None)
        if not e:
            continue
        e["proof"] = proof.get((a_name, b_name), [])
        e["n"] = n
        edges.append(e)
    for node in nodes:
        node["row"] = 0
    tech_mod._route_channels(nodes, edges, {0: max(n["y"] + n["h"] for n in nodes)}, gap=46)
    for e in edges:
        label = e["label"]
        e["lx"] = round(max(n["w"] for n in nodes) + 46 + 18, 1)
        e["ly"] = round((e["pts"][0][1] + e["pts"][-1][1]) / 2 - label["h"] / 2, 1)
    _pack_labels(edges)
    return _graph("parts", "parts", nodes, edges, title="Parts")


# ---------------------------------------------------------------------------------------------- #
# The Simple map                                                                                  #
# ---------------------------------------------------------------------------------------------- #

ICONS = ("box", "folder", "file-text", "flask", "package", "database", "server", "monitor", "zap", "globe")


def _icon_for(name: str) -> str:
    low = name.lower()
    if "test" in low:
        return "flask"
    if "doc" in low:
        return "file-text"
    if "api" in low or "route" in low:
        return "globe"
    if "store" in low or "db" in low or "model" in low:
        return "database"
    if "ui" in low or "view" in low or "page" in low:
        return "monitor"
    return "box"


def _changes(git: Any, group: Any, read: reader_mod.MapRead,
             index: Optional[Dict[str, Any]] = None, *,
             chats: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    commits = git.recent() if git.available() else None
    resolver = git_resolver(git)
    for commit in commits or []:
        parts: Dict[str, int] = {}
        for f in commit.files:
            path = f.get("path") or ""
            part = _part_of_name(path, group) or ("~Tests" if "test" in path.lower() else None)
            if part:
                parts[part] = parts.get(part, 0) + 1
        when = getattr(commit, "when", "") or ""
        ts = _epoch(when)
        message = git.message(commit.sha) if chats else None
        named = source_of(index or {}, commit.sha, resolve=resolver, message=message, chats=chats)
        chat = named if named.get("kind") == "chat" else None
        chat_profile = ((chats or {}).get(chat["id"], {}) or {}).get("profile") if chat else None
        out.append({"id": commit.sha[:12], "ts": ts,
                    "what": reader_mod._tidy_line(str(commit.subject or "")),
                    "parts": parts, "chat": chat.get("title") if chat else None,
                    "chat_profile": chat_profile or None,
                    "from": chat.get("id") if chat else commit.sha[:12],
                    "who": reader_mod._tidy_line(str(commit.author or "")), "model": None,
                    "task": named if named.get("kind") == "task" else None})
    return out


def _epoch(when: str) -> int:
    try:
        from datetime import datetime
        return int(datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp())
    except Exception:  # noqa: BLE001
        return 0


def _first_sentence(text: str, limit: int = 200) -> str:
    """The first sentence of a docstring or README paragraph, on one line, short."""
    body = re.sub(r'^\s*[rRuUfFbB]{0,2}("""|\'\'\'|"|\')', "", text.strip())
    body = re.sub(r'("""|\'\'\'|"|\')\s*$', "", body)
    body = re.sub(r"^\s*#+\s*", "", body)
    plain = " ".join(body.split())
    if not plain:
        return ""
    sentence = re.split(r"(?<=[.!?])\s", plain)[0]
    return sentence[:limit]


def _doc_sentence_of_file(read: reader_mod.MapRead, path: str) -> str:
    text = reader_mod.text_in(read, path)
    if text is None:
        return ""
    stripped = text.lstrip()
    if stripped.startswith(('"""', "'''")):
        quote = stripped[:3]
        end = stripped.find(quote, 3)
        body = stripped[3:end] if end > 0 else stripped[3:500]
        return _first_sentence(body)
    if path.lower().endswith((".md", ".rst", ".txt")):
        lines = [row.strip() for row in text.splitlines() if row.strip() and not row.startswith("#")]
        heading = next((row.lstrip("# ").strip() for row in text.splitlines() if row.startswith("#")), "")
        return _first_sentence(heading or (lines[0] if lines else ""))
    return ""


def _part_whats(folder: str, read: reader_mod.MapRead, group: Any,
                links: List[Dict[str, Any]]) -> Dict[str, str]:
    """What each part does, in ordinary words taken from the project itself or from its links.

    Order: the part's own __init__.py docstring, a README in the part, then the module docstring most of its
    files share, then a plain sentence built from its real imports (who it uses, who uses it)."""
    out: Dict[str, str] = {}
    counts: Dict[str, Dict[str, int]] = {}
    for link in links:
        if not link.get("to"):
            continue
        a = _part_of_name(link["from"]["file"], group)
        b = _part_of_name(link["to"], group)
        if a and b and a != b:
            counts.setdefault(a, {})[b] = counts.setdefault(a, {}).get(b, 0) + 1
            counts.setdefault(b, {}).setdefault(a, 0)
    for part in group.parts:
        name = part.name
        files = list(part.files)
        doc = ""
        inits = sorted((f for f in files if f.endswith("__init__.py")), key=lambda f: (f.count("/"), f))
        for candidate in inits:
            doc = _doc_sentence_of_file(read, candidate)
            if doc:
                break
        if not doc:
            readmes = sorted((f for f in files if f.rsplit("/", 1)[-1].lower().startswith("readme")),
                             key=lambda f: (f.rsplit("/", 1)[-1].lower() != "readme.md", f.count("/"), f))
            for candidate in readmes:
                doc = _doc_sentence_of_file(read, candidate)
                if doc:
                    break
        if not doc:
            # a sentence most of its parsed modules open with (if several share one, it describes the part)
            seen: Dict[str, int] = {}
            mine = set(part.files)
            for opened in read.files:
                if opened.path in mine:
                    sentence = _doc_sentence_of_file(read, opened.path)
                    if sentence:
                        seen[sentence] = seen.get(sentence, 0) + 1
            best = max(seen.items(), key=lambda kv: kv[1]) if seen else None
            if best and best[1] >= 2:
                doc = best[0]
        if not doc:
            uses = sorted(counts.get(name, {}).items(), key=lambda kv: (-kv[1], kv[0]))
            uses = [(other, n) for other, n in uses if n > 0]
            used_by = sorted((other for other, targets in counts.items() if counts[other].get(name, 0) > 0 and other != name))
            pieces = [plural(len(part.files), "file")]
            if uses:
                pieces.append("it uses " + ", ".join(f"{other} ({n})" for other, n in uses[:3]))
            if used_by:
                pieces.append("used by " + ", ".join(used_by[:3]))
            doc = "; ".join(pieces) + "."
        out[name] = doc
    return out


def _lens_border(node: Dict[str, Any], toward: Tuple[float, float]) -> List[float]:
    cx, cy = node["x"] + node["w"] / 2, node["y"] + node["h"] / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if abs(dx) < 0.01 and abs(dy) < 0.01:
        return [round(cx, 1), round(cy, 1)]
    scale = min((node["w"] / 2) / abs(dx) if abs(dx) > 0.01 else 1e9,
                (node["h"] / 2) / abs(dy) if abs(dy) > 0.01 else 1e9)
    return [round(cx + dx * scale, 1), round(cy + dy * scale, 1)]


def _lens_graph(folder: str, simple: Dict[str, Any], group: Any, links: List[Dict[str, Any]],
                whats: Dict[str, str], icons: Dict[str, str]) -> Dict[str, Any]:
    """The Simple screen's own lens data: main path parts around a centre, base parts as optional branches."""
    path = list(simple.get("path") or [])
    part_names = [p["name"] for p in simple.get("parts", [])]
    main = [name for name in path if name in part_names] or part_names[:6]
    degree: Dict[str, int] = {}
    for link in links:
        if not link.get("to"):
            continue
        a = _part_of_name(link["from"]["file"], group)
        b = _part_of_name(link["to"], group)
        if a and b and a != b:
            degree[a] = degree.get(a, 0) + 1
            degree[b] = degree.get(b, 0) + 1
    optional = sorted((name for name in part_names if name not in main),
                      key=lambda name: (-degree.get(name, 0), name))[:4]
    nodes: List[Dict[str, Any]] = []
    for name in main + optional:
        row = next((p for p in simple.get("parts", []) if p["name"] == name), {})
        nodes.append({"id": f"part:{name}", "kind": "part", "name": name, "title": name,
                      "tech": plural(int(row.get("files", 0)), "file"), "what": whats.get(name) or row.get("what") or "",
                      "sort": name, "w": 180, "h": 100, "x": 0, "y": 0, "proof": [], "parts": [name],
                      "zone": simple.get("zones") and next((simple["zones"].index(z) + 1 for z in simple["zones"] if name in z["parts"]), 0) or 0,
                      "icon": icons.get(name, "box"), "optional": name in optional, "hidden": name in optional,
                      "files": int(row.get("files", 0))})
    by_name = {n["name"]: n for n in nodes}
    merged: Dict[Tuple[str, str], Dict[str, Any]] = {}
    proof_by: Dict[Tuple[str, str], List[Any]] = {}
    for link in links:
        if not link.get("to"):
            continue
        a = _part_of_name(link["from"]["file"], group)
        b = _part_of_name(link["to"], group)
        if not a or not b or a == b or a not in by_name or b not in by_name:
            continue
        key = (a, b)
        merged[key] = merged.get(key, {"n": 0})
        merged[key]["n"] += 1
        if key not in proof_by:
            proof = _proof(folder, link["from"]["file"], int(link["from"]["line"]))
            proof_by[key] = [list(proof)] if proof else []
    edges: List[Dict[str, Any]] = []
    for (a, b), row in merged.items():
        if (b, a) in merged and a > b:
            continue
        both = (b, a) in merged
        if both:
            total = row["n"] + merged[(b, a)]["n"]
            edges.append({"id": f"lens:{a}:{b}", "a": by_name[a]["id"], "b": by_name[b]["id"],
                          "how": "imports", "says": "imports both ways", "n": total, "both": True,
                          "proof": proof_by.get((a, b)) or []})
        else:
            edges.append({"id": f"lens:{a}:{b}", "a": by_name[a]["id"], "b": by_name[b]["id"],
                          "how": "imports", "says": "imports", "n": row["n"], "proof": proof_by.get((a, b)) or []})
    centre = main[0] if main else (part_names[0] if part_names else "")
    graph = {"id": "simple", "kind": "lens", "nodes": nodes, "edges": edges, "frames": [], "title": simple.get("label") or "",
             "w": 1080, "h": 480, "how": "lens", "centre": centre,
             "main": main, "optional": optional}
    # positions: the centre in the middle, its main neighbours around it, the rest in the other slots;
    # optional (behind the scenes) parts sit in a second row, hidden until that toggle is on.
    if nodes:
        main_set = [n for n in nodes if n["name"] in main]
        linked: Dict[str, List[str]] = {n["name"]: [] for n in main_set}
        main_names = {n["name"] for n in main_set}
        for edge in edges:
            a = edge["a"].split(":", 1)[1]
            b = edge["b"].split(":", 1)[1]
            if a not in main_names or b not in main_names:
                continue
            if b not in linked[a]:
                linked[a].append(b)
            if a not in linked[b]:
                linked[b].append(a)
        slot_pool = [(130, 230), (540, 70), (870, 137), (870, 337), (540, 410), (170, 90), (170, 380), (930, 240)]
        hub = by_name.get(centre)
        neighbours = [by_name[n] for n in linked.get(centre, []) if n != centre and n in by_name]
        others = [n for n in main_set if n is not hub and n not in neighbours]
        if hub is not None:
            hub["x"], hub["y"] = 540 - hub["w"] // 2, 230 - 56
        used = 0
        for node in neighbours:
            if used >= len(slot_pool):
                break
            cx, cy = slot_pool[used]
            node["x"], node["y"] = int(cx - node["w"] / 2), int(cy - 56)
            used += 1
        free = slot_pool[used:]
        for i, node in enumerate(others):
            cx, cy = free[i] if i < len(free) else (100 + (i % 4) * 260, 100 + (i // 4) * 110)
            node["x"], node["y"] = int(cx - node["w"] / 2), int(cy - 56)
        optional_nodes = [n for n in nodes if n["name"] not in main_names]
        for i, node in enumerate(optional_nodes):
            cx, cy = [(140, 550), (400, 550), (680, 550), (940, 550)][i % 4]
            node["x"], node["y"] = int(cx - node["w"] / 2), int(cy - 56)
        if optional_nodes:
            graph["h"] = 640
            graph["h_main"] = 480
        by_id = {n["id"]: n for n in nodes}
        for edge in edges:
            a, b = by_id.get(edge["a"]), by_id.get(edge["b"])
            if a is None or b is None:
                continue
            ac = (a["x"] + a["w"] / 2, a["y"] + a["h"] / 2)
            bc = (b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
            edge["pts"] = [_lens_border(a, bc), _lens_border(b, ac)]
            edge["curve"] = True
    return graph


def _simple(pid: str, folder: str, label: str, group: Any, links: List[Dict[str, Any]],
            read: reader_mod.MapRead, git: Any,
            index: Optional[Dict[str, Any]] = None,
            chats: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    parts = [p for p in group.parts]
    counts: Dict[str, int] = {}
    for link in links:
        if link["to"] is None:
            continue
        a = _part_of_name(link["from"]["file"], group)
        b = _part_of_name(link["to"], group)
        if a and b and a != b:
            counts[a] = counts.get(a, 0) + 1
            counts[b] = counts.get(b, 0) + 1
    ordered = sorted(parts, key=lambda p: (-counts.get(p.name, 0), -len(p.files), p.name))
    main = [p.name for p in ordered if counts.get(p.name, 0) > 0][:6] or [p.name for p in ordered[:1]]
    base = [p.name for p in parts if p.name not in main]
    part_rows = [{"name": p.name, "what": plural(len(p.files), "file"), "main": p.name in main,
                  "files": len(p.files)} for p in parts]
    link_rows = []
    seen: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for link in links:
        if link["to"] is None:
            continue
        a = _part_of_name(link["from"]["file"], group)
        b = _part_of_name(link["to"], group)
        if not a or not b or a == b:
            continue
        key = (a, b)
        if key not in seen:
            proof = _proof(folder, link["from"]["file"], int(link["from"]["line"]))
            seen[key] = {"a": a, "b": b, "n": 0, "proof": [list(proof)] if proof else []}
        seen[key]["n"] += 1
    link_rows = list(seen.values())
    zones: List[Dict[str, Any]] = []
    by_part = {p.name: p for p in parts}

    def zone_for(name: str) -> Any:
        p = by_part[name]
        top = p.paths[0].split("/")[0] if p.paths else ""
        label = top or "The app"
        zone = next((z for z in zones if z["name"] == label), None)
        if zone is None:
            zone = {"name": label, "parts": []}
            zones.append(zone)
        return zone["parts"]

    for name in main:
        zone_for(name).append(name)
    changes = _changes(git, group, read, index, chats=chats)
    short = {p.name: plural(len(p.files), "file") for p in parts}
    icons = {p.name: _icon_for(p.name) for p in parts}
    story = (f"{plural(len(parts), 'part')}, {plural(len(link_rows), 'link')} between them and "
             f"{plural(len(changes), 'change')} in the recorded history. Every line of this map is read "
             f"from the project's own files.")
    return {"id": pid, "label": label, "parts": part_rows, "links": link_rows, "changes": changes,
            "says": {}, "zones": zones, "base": {"parts": base}, "icons": icons, "path": main,
            "story": story, "short": short, "names": {}}


def _handler_name(folder: str, path: str, line: int) -> str:
    """The name of the handler a route line answers with: the next def or assignment after the route."""
    for step in (1, 2, 3):
        text = _text_of(folder, path, line + step) or ""
        match = re.match(r"(?:async\s+)?def\s+(\w+)|(\w+)\s*=\s*(?:router|app)\.", text)
        if match:
            return match.group(1) or match.group(2)
    return ""


def _routes(folder: str, read: reader_mod.MapRead, group: Any) -> List[Dict[str, Any]]:
    """Every route the code declares: method, path, where, its part and its handler's name."""
    routes = []
    for f in read.files:
        for r in f.routes:
            routes.append({"method": r["method"], "path": r["path"], "file": f.path, "line": r["line"],
                           "part": _part_of_name(f.path, group) or "~Other files", "says": "",
                           "name": _handler_name(folder, f.path, int(r["line"]))})
    return routes


def _tech(pid: str, folder: str, label: str, read: reader_mod.MapRead, group: Any,
          links: List[Dict[str, Any]], git: Any, tables: List[Dict[str, Any]],
          uses: List[Dict[str, Any]], routes: List[Dict[str, Any]]) -> Dict[str, Any]:
    commits = (git.recent() if git.available() else None) or []
    order = {c.sha: i for i, c in enumerate(commits)}
    short = {c.sha: c.sha[:12] for c in commits}

    def part_of(path: str) -> str:
        return _part_of_name(path, group) or "~Other files"

    touched: Dict[str, List[str]] = {}
    for commit in commits:
        for changed in commit.files:
            path = changed.get("path") or ""
            if path:
                touched.setdefault(path, [])
                if short[commit.sha] not in touched[path]:
                    touched[path].append(short[commit.sha])
    files: Dict[str, Any] = {}
    by_file: Dict[str, List[Dict[str, Any]]] = {}
    for link in links:
        if link["to"]:
            by_file.setdefault(link["from"]["file"], []).append(link)
    for opened in read.files:
        uses_here = [[link["to"], int(link["from"]["line"]), link.get("to_name") or link["to"]]
                     for link in by_file.get(opened.path, [])]
        files[opened.path] = {"part": part_of(opened.path), "lines": opened.lines, "bytes": opened.bytes,
                              "language": opened.language, "kind": opened.kind, "built": False,
                              "uses": uses_here, "changes": touched.get(opened.path, []),
                              "title": opened.title}
    build = workflows_mod.workflow_facts(folder, read)
    # libraries: what the project asks for, how it is used, and which parts import it
    libs: Dict[str, Dict[str, Any]] = {}
    for f in read.files:
        for lib in f.libraries:
            name = str(lib["name"])
            row = libs.setdefault(name, {"name": name, "want": lib.get("version") or "*", "kind": "development",
                                         "parts": [], "file": f.path, "language": f.language, "files": 0,
                                         "declared": []})
            row["declared"].append({"file": f.path, "line": lib.get("line"),
                                    "text": (tech_mod.text_of(folder, f.path, int(lib.get("line") or 1)) or "")})
            if str(lib.get("section") or "").lower() in ("project", "dependencies", "deps", "run", "runtime",
                                                         "requirements", "build"):
                row["kind"] = "runs"
    for link in links:
        name = str(link.get("to_name") or "").split(".")[0]
        row = libs.get(name)
        if row is None:
            continue
        row["files"] = row["files"] + 1
        part = _part_of_name(link["from"]["file"], group)
        if part and part not in row["parts"]:
            row["parts"].append(part)
    lib_rows = [{**row, "parts": sorted(row["parts"])} for row in libs.values()]
    # documents: when each was last changed, and how many code changes have landed since. The last change
    # is asked of git for a bounded number of documents (the changes in the recorded window already name
    # theirs); a large document set would otherwise mean one history search per document on startup.
    has_git = git.available()
    head = git.head() if has_git else None
    recent_at: Dict[str, Tuple[str, int]] = {}
    for index, commit in enumerate(commits):
        for changed in commit.files:
            path = changed.get("path") or ""
            if path and path not in recent_at:
                recent_at[path] = (commit.sha, index)
    when_of = {commit.sha: commit.when for commit in commits}
    candidates = [f for f in read.files if f.kind == "doc" or f.path.lower().endswith((".md", ".txt", ".rst"))]
    candidates.sort(key=lambda f: (f.path.count("/"), f.path))
    docs = []
    looked_up = 0
    for f in candidates:
        if f.path in recent_at:
            sha, index = recent_at[f.path]
            docs.append({"path": f.path, "title": f.title or f.path, "kind": "document",
                         "at": _epoch(when_of.get(sha, "")), "since": index})
            continue
        touched_at = None
        if has_git and looked_up < MAX_DOC_TOUCHES:
            touched_at = git.last_touched(f.path)
            looked_up += 1
        when = _epoch(touched_at[1]) if touched_at else None
        since = order.get(touched_at[0], len(commits)) if touched_at else len(commits)
        docs.append({"path": f.path, "title": f.title or f.path, "kind": "document", "at": when, "since": since})
    docs_bounds = {"total": len(candidates), "looked_up": looked_up, "limit": MAX_DOC_TOUCHES}
    return {"files": files, "tables": tech_mod.table_payload(folder, tables, uses, part_of),
            "routes": routes, "build": build, "libs": lib_rows, "runs": [], "docs": docs,
            "docs_bounds": docs_bounds,
            "history": {"available": bool(has_git), "head": head, "why": None}}


def atlas(project_map: ProjectMap, pid: str, *, now: Optional[int] = None) -> Dict[str, Any]:
    """The whole Atlas DATA for one project, ready for the approved Map screens."""
    import time as _time

    folder = project_map._folder_for(pid)
    read = reader_mod.read(folder)
    if not read.ok:
        raise NotThere(read.trouble or "that folder couldn't be read")
    files = read.paths()
    group = grouping_mod.load(folder, files)
    git = project_map._git(folder)
    links = _resolve_links(read, group.top)
    label = _folder_name(folder)
    tables = tech_mod.table_facts(read, group, lambda path: _part_of_name(path, group))
    things = tech_mod.things_of(tables)
    uses = tech_mod.sql_uses(read, tables)
    # which task, if any, names each change: read from the map's own board, never guessed
    board = getattr(project_map, "_board", None)
    index = source_index(board.tasks(), pid) if board is not None else {}
    chats = project_map._chats_for(pid)
    simple = _simple(pid, folder, label, group, links, read, git, index, chats)
    ask = getattr(project_map, "_naming", None)
    named = naming_mod.enhance(things, group.parts, ask)
    naming_mod.apply(things, simple, named)
    part_names = [p.name for p in group.parts]
    # A person's saved display name is a preference: it wins over the responder and the map's own name.
    names = simple.setdefault("names", {})
    for key, value in project_map._names_for(pid).items():
        if key in part_names and isinstance(value, str) and value:
            names[key] = value
    simple["naming"] = {"asked": ask is not None, **naming_mod.report(named)}
    if simple["naming"]["written"]:
        simple["story"] += " The grouping into parts and its descriptions were written for you by the responder."
    elif simple["naming"]["asked"]:
        simple["story"] += f" The names here are the project's own: {simple['naming']['why']}."
    whats = _part_whats(folder, read, group, links)
    for row in simple.get("parts", []):
        row["files_word"] = row.get("what") or ""
        if whats.get(row["name"]):
            row["what"] = whats[row["name"]]
    simple["lens"] = _lens_graph(folder, simple, group, links, whats, simple.get("icons", {}))
    coverage = {**read.coverage, "links": {"limit": reader_mod.MAX_LINKS, "truncated": read.links_truncated}}
    simple["coverage"] = coverage
    excluded = coverage.get("excluded") or {}
    left_out = sum(int(v) for v in excluded.values() if isinstance(v, (int, float)))
    parts_words = []
    if left_out:
        bits = [f"{n} {name.replace('_', ' ')}" for name, n in sorted(excluded.items()) if isinstance(n, (int, float)) and n]
        parts_words.append(f"{left_out} were left out ({', '.join(bits)})")
    if coverage.get("unread"):
        why = "the byte bound" if coverage.get("remaining_reason") == "bytes" else "the file bound"
        parts_words.append(f"{coverage['unread']} readable files were not analysed: the batches stopped at {why}")
    if coverage.get("links", {}).get("truncated"):
        parts_words.append(f"the list of imports stopped at the {coverage['links'].get('limit')}-link bound")
    sentence = (f" The project {'tracks' if coverage.get('source') == 'git' else 'has'} "
                f"{coverage.get('tracked')} files: {coverage.get('readable')} readable, "
                f"{coverage.get('read')} analysed")
    if parts_words:
        sentence += f"; {'; '.join(parts_words)}"
    simple["story"] += sentence + "."
    context = _build_context(folder, label, read, links, part_names)
    blocks = _build_blocks(folder, label, read, context)
    flows = behaviour_mod.recorded_runs(folder, read, part_names)
    module_index = _module_index(read, group.top)
    try:
        components_graphs = components_mod.build_components(folder, read, group, links, module_index, flows,
                                                            simple.get("path") or [])
    except Exception:  # noqa: BLE001 -- the component reading must never take the rest of the map down
        components_graphs = [_build_parts(folder, group, links)]
    routes = _routes(folder, read, group)
    tech = _tech(pid, folder, label, read, group, links, git, tables, uses, routes)
    parsed_paths = {one.path for one in read.files}
    unread_by_part: Dict[str, int] = {}
    for item in read.inventory:
        if item["path"] in parsed_paths:
            continue
        part = _part_of_name(item["path"], group) or "~Other files"
        unread_by_part[part] = unread_by_part.get(part, 0) + 1
    tech["coverage"] = coverage
    tech["unread"] = unread_by_part
    graphs: List[Dict[str, Any]] = [context, blocks, *components_graphs]
    for built in (tech_mod.build_concept(folder, things), tech_mod.build_logical(folder, things)):
        if built:
            graphs.append(built)
    graphs.extend(tech_mod.build_physical(folder, things))
    for built in (tech_mod.build_dataflow(read, uses, tables, lambda path: _part_of_name(path, group), things),
                  tech_mod.build_libs(group, tech),
                  behaviour_mod.build_events(folder, read, group),
                  behaviour_mod.build_deployment(folder, read)):
        if built:
            graphs.append(built)
    graphs.extend(tech_mod.build_pipeline(folder, tech))
    used_tables = {use["table"] for use in uses if not tech_mod._is_test_path(use["file"])}
    graphs.extend(behaviour_mod.build_states(folder, read, tables, things, used_tables))
    tests = len({flow["test"] for flow in flows})
    drawn = {"graphs": graphs,
             "api": behaviour_mod.api_data(folder, read, routes, things, uses),
             "tests": tests, "keys": {}}
    return {"made": int(now if now is not None else _time.time()),
            "projects": [simple],
            "drawn": {pid: drawn},
            "flows": {pid: flows},
            "tech": {pid: tech},
            "code": {}}


def _diff_row(raw: str) -> str:
    """One line of a patch, safe to show: the diff's own prefix stays, control characters and secrets do not."""
    prefix = raw[:1] if raw[:1] in ("+", "-", " ") else ""
    return prefix + reader_mod._tidy_line(raw[1:] if prefix else raw)


HUNK_LINES = 400  # lines of one file's change kept for the reading screens; the rest is counted, not shown
CODE_BYTES = 24 * 1024 * 1024  # the reading screens' own bound: a large project loads its first files, counted
MAX_DOC_TOUCHES = 120  # git lookups for a document's last change; the rest show the recent window only
_HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


def _hunks(text: str) -> List[Dict[str, Any]]:
    """The hunks of one file's patch: where each starts on both sides, the section it is in, and its lines."""
    out: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for raw in text.split("\n"):
        found = _HUNK.match(raw)
        if found:
            current = {"old": int(found.group(1)), "new": int(found.group(2)),
                       "count": int(found.group(3)) if found.group(3) is not None else 1,
                       "where": (found.group(4) or "").strip(), "lines": []}
            out.append(current)
            continue
        if current is not None:
            current["lines"].append(raw)
    return out


def atlas_code(project_map: ProjectMap, pid: str) -> Dict[str, Any]:
    """The project's own file text for the reading screens, with the lines each recent change touched."""
    folder = project_map._folder_for(pid)
    read = reader_mod.read(folder)
    if not read.ok:
        raise NotThere(read.trouble or "that folder couldn't be read")
    files: Dict[str, str] = {}
    used = 0
    unreadable = 0
    stopped = False
    for opened in read.files:
        text = reader_mod.text_in(read, opened.path)
        if text is None:
            unreadable += 1
            continue  # refused: too large, a link, not a regular file, or outside the folder
        # the same text rule as every line the map shows: control characters gone, secrets redacted
        clean = "\n".join(reader_mod._tidy_line(line) for line in text.splitlines())
        size = len(clean.encode("utf-8"))
        if used + size > CODE_BYTES:
            stopped = True
            break  # this window is full; every file from here on is outside it
        files[opened.path] = clean
        used += size
    # The reading window has its own bound (24 MB), separate from how many files were analysed.
    left_out = (len(read.files) - len(files) - unreadable) if stopped else 0
    lately: Dict[str, List[Any]] = {}
    git = project_map._git(folder)
    commits = git.recent() if git.available() else None
    changes: Dict[str, Any] = {}
    for commit in commits or []:
        cid = commit.sha[:12]
        files_changed = []
        for f in commit.files:
            path = f.get("path") or ""
            if not path:
                continue
            from_now = path in files
            if not from_now:
                # A deleted file is no longer in this reading, but its deletion is still a change.
                # Keep the same path/secret and size checks as a current file before showing its patch.
                reason, kind = reader_mod._path_category(path)
                if reason is not None or kind is None:
                    continue
            add = 0
            dele = 0
            hunks: List[Any] = []
            item: Dict[str, Any] = {"path": path, "add": 0, "del": 0, "hunks": hunks}
            # the change's own patch, read with git; its lines are shown, never executed
            result = git._run(["git", *_git_safe(), "show", "--format=", "--unified=3", "--no-color",
                               "--no-ext-diff", "--no-textconv", commit.sha, "--", path])
            if result and result.ok and not result.truncated:
                stdout = result.stdout
                top = stdout.split("@@", 1)[0] if "@@" in stdout else stdout
                if not from_now:
                    if "deleted file mode" not in top:
                        continue
                    size = git._run(["git", *_git_safe(), "cat-file", "-s", f"{commit.sha}^:{path}"])
                    if not size or not size.ok or size.truncated:
                        continue
                    try:
                        if int(size.stdout.strip()) > reader_mod.MAX_FILE_BYTES:
                            continue
                    except ValueError:
                        continue
                if "new file mode" in top:
                    item["how"] = "new"
                elif "deleted file mode" in top:
                    item["how"] = "deleted"
                if "Binary files" in top:
                    item["skip"] = "binary"
                room = HUNK_LINES
                for hunk in _hunks(stdout):
                    rows = [_diff_row(raw) for raw in hunk["lines"] if not raw.startswith("\\")]
                    add += sum(1 for raw in rows if raw.startswith("+"))
                    dele += sum(1 for raw in rows if raw.startswith("-"))
                    if room <= 0:
                        continue
                    kept = rows[:room]
                    hunks.append([hunk["old"], hunk["new"], hunk["where"][:120], "", "\n".join(kept)])
                    room -= len(kept)
                    if hunk["count"] > 0:
                        lately.setdefault(path, []).append(
                            [hunk["new"], hunk["new"] + hunk["count"] - 1, cid])
            elif not from_now:
                continue
            item["add"], item["del"] = add, dele
            files_changed.append(item)
        if files_changed:
            changes[cid] = {"files": files_changed}
    return {"files": files, "lately": lately, "built": [], "changes": changes,
            "bounds": {"files": len(files), "left_out": left_out, "bytes": used, "limit_bytes": CODE_BYTES}}


def _git_safe() -> List[str]:
    from .history import _SAFE
    return list(_SAFE)
