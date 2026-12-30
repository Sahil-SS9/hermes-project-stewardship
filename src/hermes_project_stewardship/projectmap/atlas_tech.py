"""The technical drawings of the Atlas: the data models, the libraries, the build and the data flow.

Every box and every line here is read from the project's own files, and each one keeps the file and line
that prove it. The names are the project's own (table, part and file names): nothing is invented and
nothing is guessed. A view whose facts the project's code does not show is left out by the screens
themselves, which name it in their own note.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import reader as reader_mod
from . import workflows as workflows_mod

MARGIN = 4
NAME_W, SUB_W = 8.4, 7.5
TABLE_W, THING_W, PART_W, LIB_W = 196, 210, 214, 200

_SQL_VERB = re.compile(
    r"\b(insert\s+(?:or\s+\w+\s+)?into|replace\s+into|delete\s+from|update|from|join)\s+[\"'`\[]?(\w+)",
    re.IGNORECASE)

_VERBS = {"insert into": "insert", "replace into": "replace", "delete from": "delete", "update": "update",
          "from": "select", "join": "join"}


# ---- words and boxes ----------------------------------------------------------------------- #

def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def text_of(folder: str, path: str, line: int) -> Optional[str]:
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


def proof_at(folder: str, path: str, line: int) -> Optional[Tuple[str, int, str]]:
    text = text_of(folder, path, line)
    return (path, line, text[:200]) if text else None


def rows(text: str, chars: int) -> int:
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


def box(w: int, name: str, tech: str = "", what: str = "") -> Dict[str, int]:
    inner = w - 28 - 28
    return {"w": w, "h": 23 + 19 * rows(name, int(inner / NAME_W))
            + (17 * rows(tech, int(inner / SUB_W)) if tech else 0)
            + (3 + 17 * rows(what, int(inner / SUB_W)) if what else 0)}


def _wide(name: str, base: int = 200, cap: int = 360) -> int:
    """A box wide enough for a long name on one line, up to a point."""
    return int(min(cap, max(base, len(name) * 8.8 + 66)))


def _chip_rows(names: Iterable[str], width: int) -> int:
    """How many lines a row of step chips takes in a box of this width: each chip fits its own words + padding."""
    room = max(40, width - 120)
    lines, used = 1, 0
    for name in names:
        size = min(room, int(len(str(name)) * 9.2 + 46))
        if used and used + size > room:
            lines += 1
            used = 0
        used += size + 10
    return lines


def _node(nid: str, kind: str, name: str, w: int, h: int, **extra: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {"id": nid, "kind": kind, "name": name, "w": int(w), "h": int(h),
                           "x": 0, "y": 0, "proof": [], "tech": "", "what": "", "sort": ""}
    out.update(extra)
    return out


def _frame(fid: str, label: str, kind: str, x: float, y: float, w: float, h: float, **extra: Any) -> Dict[str, Any]:
    out = {"id": fid, "label": label, "kind": kind, "x": int(x), "y": int(y), "w": int(w), "h": int(h),
           "tx": 0, "ty": 0, "hidden": False}
    out.update(extra)
    return out


def _graph(gid: str, kind: Optional[str], nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
           frames: Optional[List[Dict[str, Any]]] = None, title: Optional[str] = None,
           **extra: Any) -> Dict[str, Any]:
    for one in nodes:
        one.setdefault("proof", [])
        one.setdefault("tech", "")
        one.setdefault("what", "")
        one.setdefault("sort", "")
        one.setdefault("parts", [])
    w = max((n["x"] + n["w"] for n in nodes), default=0) + MARGIN
    h = max((n["y"] + n["h"] for n in nodes), default=0) + MARGIN
    for f in frames or []:
        w = max(w, f["x"] + f["w"] + MARGIN)
        h = max(h, f["y"] + f["h"] + MARGIN)
    for e in edges:
        for p in e.get("pts") or []:
            w = max(w, p[0] + MARGIN)
            h = max(h, p[1] + MARGIN)
    out: Dict[str, Any] = {"id": gid, "kind": kind, "nodes": nodes, "edges": edges, "frames": frames or [],
                           "title": title, "w": int(round(w)), "h": int(round(h)),
                           "measured": {"cross": 0, "through": [], "bends": 0, "length": 0}, "how": "rows"}
    out.update(extra)
    return out


# ---- the tables, once each -------------------------------------------------------------- #


def _is_test_path(path: str) -> bool:
    low = "/" + path.lower()
    return ("/tests/" in low or "/test/" in low or "/__tests__/" in low
            or bool(re.search(r"(^|/)(test_|conftest)", low)) or ".test." in low or "_test." in low)


def table_facts(read: reader_mod.MapRead, group: Any = None, part_of: Any = None) -> List[Dict[str, Any]]:
    """Every table and view the code declares, once, with the columns and keys its newest own declaration gives.

    A table the tests declare as a fixture is kept out of the way of the project's own declaration of the
    same name: one name is one table. A table that only a test declares is that test's own fixture, not
    something the project keeps, and is left out. The definition the map shows keeps file, line and SQL.
    Views are kept with their kind so the models can say a view is a view, not a stored table."""
    best: Dict[str, Dict[str, Any]] = {}
    own: Dict[str, bool] = {}
    for opened in read.files:
        test_file = _is_test_path(opened.path)
        declared = [(table, table.get("kind") or "table") for table in opened.tables]
        declared += [(view, "view") for view in opened.views]
        for table, kind in declared:
            if not table.get("columns") and not table.get("keys"):
                continue  # a name with nothing declared inside it is not a table the reader can show
            row = {"name": table["name"], "file": opened.path, "line": int(table["line"]),
                   "columns": list(table["columns"]), "keys": list(table.get("keys") or []),
                   "sql": table.get("sql") or "", "kind": kind}
            if kind == "view":
                row["reads"] = list(table.get("reads") or [])
            score = (0 if test_file else 1, 1 if kind != "view" else 0, len(row["columns"]))
            known = best.get(row["name"])
            own[table["name"]] = own.get(table["name"], False) or not test_file
            if known is None or score >= known["_score"]:
                row["_score"] = score
                best[row["name"]] = row
    out = []
    for name in sorted(best):
        if not own[name]:
            continue  # only a test declares it: a fixture, not the project's own table
        row = best[name]
        row.pop("_score", None)
        row["part"] = part_of(name) if part_of else None
        row["to"] = sorted({c["to"].split(".")[0] for c in row["columns"] if c.get("to")})
        out.append(row)
    return out


def things_of(tables: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tables that share the first word of their name are one thing. Nothing else is claimed about them."""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for table in tables:
        head = table["name"].split("_")[0] or table["name"]
        groups.setdefault(head, []).append(table)
    out = []
    for index, name in enumerate(sorted(groups)):
        members = sorted(groups[name], key=lambda t: t["name"])
        head = sorted(members, key=lambda t: (-len(t["columns"]), t["name"]))[0]
        out.append({"id": name, "name": name, "what": plural(len(members), "table"),
                    "tables": [m["name"] for m in members], "head": head["name"], "zone": index + 1,
                    "members": members})
    return out


def column_line(folder: str, table: Dict[str, Any], column: str) -> Tuple[int, Optional[Tuple[str, int, str]]]:
    """The line inside a CREATE TABLE that names one column, and its proof."""
    raw = reader_mod.open_within(folder, table["file"])
    if raw is None:
        return table["line"], proof_at(folder, table["file"], table["line"])
    lines = raw.decode("utf-8", "replace").splitlines()
    pattern = re.compile(r"\b%s\b" % re.escape(column))
    for index in range(int(table["line"]) - 1, min(len(lines), int(table["line"]) + 200)):
        if pattern.search(lines[index]):
            return index + 1, proof_at(folder, table["file"], index + 1)
    return table["line"], proof_at(folder, table["file"], table["line"])


# ---- where the rows sit, and the lane each line runs along ---------------------------------- #


def _place_rows(boxes: List[Dict[str, Any]], per_row: int, gap_x: int = 52, gap_y: int = 34,
                lanes: Optional[Dict[int, int]] = None, top: int = 0) -> Dict[int, float]:
    """Place boxes in rows of ``per_row``. Returns the bottom of each row, where its lane sits below."""
    rows: List[List[Dict[str, Any]]] = [boxes[i:i + per_row] for i in range(0, len(boxes), per_row)]
    bottoms: Dict[int, float] = {}
    y = float(top)
    for index, row in enumerate(rows):
        x = 0.0
        for item in row:
            item["x"], item["y"] = int(round(x)), int(round(y))
            item["row"] = index
            x += item["w"] + gap_x
        height = max(item["h"] for item in row)
        bottoms[index] = y + height
        y += height + gap_y + 10 * (lanes or {}).get(index, 0)
    return bottoms


def _route_channels(boxes: List[Dict[str, Any]], edges: List[Dict[str, Any]], bottoms: Dict[int, float],
                    gap: int = 26, step: int = 9, pad: int = 14, cross_curves: bool = False) -> None:
    """Every line runs in the empty strips: out of a box's side into the gap beside its column, along that gap
    down to the lane under the row, across the lane, and up the gap beside the other box into its side.

    A line whose two boxes stand in different rows of frames is drawn as a curve instead when
    ``cross_curves`` is set, so it never runs through the boxes between them."""
    by_id = {b["id"]: b for b in boxes}
    used: Dict[int, int] = {}
    for edge in edges:
        a, b = by_id.get(edge["a"]), by_id.get(edge["b"])
        if a is None or b is None:
            continue
        ay, by = round(a["y"] + a["h"] / 2, 1), round(b["y"] + b["h"] / 2, 1)
        if a.get("row") != b.get("row") and cross_curves:
            from_x = a["x"] + a["w"] if b["x"] > a["x"] else a["x"]
            to_x = b["x"] if b["x"] > a["x"] else b["x"] + b["w"]
            edge["curve"] = True
            edge["pts"] = [[from_x, ay], [to_x, by]]
            continue
        row = max(a.get("row", 0), b.get("row", 0))
        n = used.get(row, 0)
        used[row] = n + 1
        lane = round(bottoms.get(row, max(a["y"] + a["h"], b["y"] + b["h"])) + pad + n * step, 1)
        if abs(a["x"] - b["x"]) < 1:
            out_x, in_x = a["x"] + a["w"], b["x"] + b["w"]
            ga = gb = a["x"] + a["w"] + gap / 2
        elif b["x"] > a["x"]:
            out_x, in_x = a["x"] + a["w"], b["x"]
            ga, gb = a["x"] + a["w"] + gap / 2, b["x"] - gap / 2
        else:
            out_x, in_x = a["x"], b["x"] + b["w"]
            ga, gb = a["x"] - gap / 2, b["x"] + b["w"] + gap / 2
        edge["pts"] = [[out_x, ay], [ga, ay], [ga, lane], [gb, lane], [gb, by], [in_x, by]]
        edge.pop("curve", None)


def _route_rails(boxes: List[Dict[str, Any]], edges: List[Dict[str, Any]], bottoms: Dict[int, float],
                 step: int = 9, pad: int = 12) -> None:
    """Every line leaves the box above, runs along a lane below its row, and enters the box it names."""
    by_id = {b["id"]: b for b in boxes}
    used: Dict[int, int] = {}
    for edge in edges:
        a, b = by_id.get(edge["a"]), by_id.get(edge["b"])
        if a is None or b is None:
            continue
        row = min(a["row"], b["row"])
        n = used.get(row, 0)
        used[row] = n + 1
        lane = round(bottoms[row] + pad + n * step, 1)
        ax, bx = round(a["x"] + a["w"] / 2, 1), round(b["x"] + b["w"] / 2, 1)
        exit_y = a["y"] + a["h"] if a["row"] <= b["row"] else a["y"]
        entry_y = b["y"] if b["row"] > a["row"] else b["y"] + b["h"]
        edge["pts"] = [[ax, exit_y], [ax, lane], [bx, lane], [bx, entry_y]]


# ---- the conceptual model -------------------------------------------------------------- #


def build_concept(folder: str, things: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """One box per thing the tables cover, and a line for every key that joins two of them."""
    if not things:
        return None
    nodes = []
    for thing in things:
        size = box(THING_W, thing["name"], "", thing["what"])
        nodes.append(_node(thing["name"], "thing", thing["name"], THING_W, size["h"],
                           what=thing["what"], tables=list(thing["tables"]), head=thing["head"],
                           zone=thing["zone"], sort=thing["name"], title=thing.get("title") or thing["name"]))
    by_table = {name: thing["name"] for thing in things for name in thing["tables"]}
    pairs: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for thing in things:
        for table in thing["members"]:
            for column in table["columns"]:
                to = column.get("to")
                if not to:
                    continue
                target, _, target_column = to.partition(".")
                other = by_table.get(target)
                if not other or other == thing["name"]:
                    continue
                key = f"{table['name']}.{column['name']} \u2192 {target}.{target_column}"
                row = pairs.setdefault((thing["name"], other), {"keys": [], "proof": [], "must": True})
                if key not in row["keys"]:
                    row["keys"].append(key)
                line, proof = column_line(folder, table, column["name"])
                if proof and len(row["proof"]) < 4:
                    row["proof"].append(list(proof))
                row["must"] = row["must"] and bool(column.get("must"))
    edges = []
    for index, ((child, parent), row) in enumerate(sorted(pairs.items())):
        edges.append({"id": f"t{index}", "a": child, "b": parent,
                      "ends": ["one" if row["must"] else "maybe", "many"], "how": "declared",
                      "soft": False, "keys": row["keys"][:6], "proof": row["proof"], "n": len(row["keys"])})
    lanes: Dict[int, int] = {}
    per_row = 5
    row_of = {n["id"]: i // per_row for i, n in enumerate(nodes)}
    for edge in edges:
        row = max(row_of[edge["a"]], row_of[edge["b"]])
        lanes[row] = lanes.get(row, 0) + 1
    bottoms = _place_rows(nodes, per_row, lanes=lanes, top=48, gap_y=64)
    _route_channels(nodes, edges, bottoms, gap=52)
    frames = [_frame(n["id"], n.get("title") or n["name"], "thing", n["x"] - 14, n["y"] - 48, n["w"] + 28,
                     n["h"] + 64, zone=n["zone"], what=n["what"])
              for n in nodes]
    for f, n in zip(frames, nodes):
        f["row"] = n["row"]
    return _graph("concept", None, nodes, edges, frames,
                  things=[{k: t[k] for k in ("id", "name", "what", "tables", "head", "zone")} for t in things])


# ---- the logical model ---------------------------------------------------------------- #


def _brief_table(table: Dict[str, Any], thing: str, zone: int, main: bool) -> Dict[str, Any]:
    keys: List[List[str]] = []
    attrs: List[str] = []
    for column in table["columns"]:
        if column.get("key") == "primary":
            keys.append(["key", column["name"]])
        elif column.get("to"):
            target = column["to"].split(".")[0]
            keys.append(["self" if target == table["name"] else "fk", column["name"]])
        elif column["name"].endswith("_id"):
            keys.append(["loose", column["name"]])
        elif len(attrs) < 2:
            attrs.append(column["name"])
    rest = len(table["columns"]) - min(len(keys), 4) - len(attrs)
    shown = keys[:4]
    height = 50 + 20 * (math.ceil(max(1, len(shown)) / 3) + (1 if attrs else 0))
    node = _node(table["name"], "table", table["name"], TABLE_W, height, brief=True,
                 keys=shown, attrs=attrs, rest=max(0, rest), main=main, **{"in": thing}, zone=zone)
    return node


def build_logical(folder: str, things: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Every table with its keys, grouped into a frame per thing, and a line per declared key."""
    if not things:
        return None
    blocks = []
    for thing in things:
        members = sorted(thing["members"], key=lambda t: t["name"])
        main = thing["head"]
        boxes = [_brief_table(t, thing["name"], thing["zone"], t["name"] == main) for t in members]
        columns = 2 if len(boxes) > 8 else 1
        blocks.append({"id": thing["name"], "thing": thing, "boxes": boxes, "cols": columns,
                       "w": columns * TABLE_W + (columns - 1) * 22 + 44})
    nodes: List[Dict[str, Any]] = []
    frames: List[Dict[str, Any]] = []
    max_w = 1360
    rows: List[List[Dict[str, Any]]] = [[]]
    width = 0
    for block in blocks:
        if rows[-1] and width + block["w"] + 30 > max_w:
            rows.append([])
            width = 0
        rows[-1].append(block)
        width += block["w"] + 30
    y = 0.0
    row_of_block: Dict[str, int] = {}
    bottoms: Dict[int, float] = {}
    for index, row in enumerate(rows):
        x = 0.0
        height = 0.0
        for block in row:
            boxes = block["boxes"]
            columns = block["cols"]
            y_pos = y + 44
            col_heights = [0.0] * columns
            for n, item in enumerate(boxes):
                col = n % columns
                item["x"] = int(round(x + 22 + col * (TABLE_W + 22)))
                item["y"] = int(round(y_pos + col_heights[col]))
                item["row"] = index
                col_heights[col] += item["h"] + 18
                nodes.append(item)
            height = max(height, max(col_heights) + 44 + 10)
            frames.append(_frame(block["id"], block["thing"].get("title") or block["thing"]["name"], "thing",
                                 x, y, block["w"], height or 10, zone=block["thing"]["zone"],
                                 what=block["thing"]["what"]))
            row_of_block[block["id"]] = index
            x += block["w"] + 30
        bottoms[index] = y + height
        y += height + 30
    by_name = {n["id"]: n for n in nodes}
    edges: List[Dict[str, Any]] = []
    seen: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for thing in things:
        for table in thing["members"]:
            for column in table["columns"]:
                to = column.get("to")
                if not to:
                    continue
                target, _, target_column = to.partition(".")
                child, parent = by_name.get(table["name"]), by_name.get(target)
                if child is None or parent is None or target == table["name"]:
                    continue
                row = seen.setdefault((target, table["name"]), {"keys": [], "proof": [], "must": True})
                key = f"{table['name']}.{column['name']} \u2192 {target}.{target_column}"
                if key not in row["keys"]:
                    row["keys"].append(key)
                _, proof = column_line(folder, table, column["name"])
                if proof and len(row["proof"]) < 4:
                    row["proof"].append(list(proof))
                row["must"] = row["must"] and bool(column.get("must"))
    for index, ((parent, child), row) in enumerate(sorted(seen.items())):
        edges.append({"id": f"k{index}", "a": parent, "b": child,
                      "ends": ["one" if row["must"] else "maybe", "many"], "how": "declared",
                      "keys": row["keys"][:6], "proof": row["proof"], "n": len(row["keys"])})
    # A hub: the one table the most other tables point at with a declared key. Tables that point at it
    # carry a small tag instead of one long line each, and a single thick line runs to each group of tables.
    pointing: Dict[str, List[str]] = {}
    for thing in things:
        for table in thing["members"]:
            targets = {c["to"].split(".")[0] for c in table["columns"] if c.get("to")}
            for target in targets:
                if target != table["name"]:
                    pointing.setdefault(target, []).append(table["name"])
    hub = max(pointing, key=lambda name: (len(set(pointing[name])), name), default=None)
    trunk_edges: List[Dict[str, Any]] = []
    owned: Dict[str, List[Dict[str, Any]]] = {}
    unowned = 0
    if hub and len(set(pointing[hub])) >= 2 and hub in by_name:
        hub_node = by_name[hub]
        hub_frame = hub_node.get("in")
        prefix = hub.split("_")[0] + "_id"
        for thing in things:
            for table in thing["members"]:
                if table["name"] == hub:
                    continue
                columns = [c for c in table["columns"] if c.get("to") and c["to"].split(".")[0] == hub]
                if columns:
                    owned[table["name"]] = columns
                elif any(c["name"] == prefix for c in table["columns"]):
                    by_name[table["name"]]["tag"] = "loose"
                    unowned += 1
        for name in owned:
            if name in by_name:
                by_name[name]["tag"] = "declared"
        edges = [e for e in edges if not (e["a"] == hub and e["b"] in owned)]
        for thing in things:
            members = [t for t in owned if t in {m["name"] for m in thing["members"]}]
            if not members or thing["name"] == hub_frame:
                continue
            keys: List[str] = []
            proof: List[Any] = []
            for name in sorted(members):
                for column in owned[name]:
                    keys.append(f"{name}.{column['name']} \u2192 {hub}")
                    if len(proof) < 2:
                        _, p = column_line(folder, next(t for t in thing["members"] if t["name"] == name),
                                           column["name"])
                        if p:
                            proof.append(list(p))
            trunk_edges.append({"id": f"h{len(trunk_edges)}", "a": hub, "b": f"frame:{thing['name']}",
                                "trunk": len(members), "ends": ["one", "many"], "how": "declared",
                                "keys": keys, "proof": proof, "n": len(keys)})
    _route_channels(nodes, edges, bottoms, cross_curves=True)
    if trunk_edges:
        boxes = list(nodes) + [{"id": f"frame:{f['id']}", "x": f["x"], "y": f["y"], "w": f["w"], "h": f["h"],
                                "row": row_of_block.get(f["id"], 0)} for f in frames]
        _route_channels(boxes, trunk_edges, bottoms, gap=26, cross_curves=True)
        edges = edges + trunk_edges
    return _graph("logical", None, nodes, edges, frames, hubs=[hub] if trunk_edges else [],
                  owned=len(owned), unowned=unowned)


# ---- one physical sheet per thing -------------------------------------------------------- #


def build_physical(folder: str, things: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One sheet per thing: every column, its type, and whether it is a key."""
    sheets: List[Dict[str, Any]] = []
    for thing in things:
        nodes: List[Dict[str, Any]] = []
        for table in sorted(thing["members"], key=lambda t: t["name"]):
            cols = []
            for column in table["columns"]:
                entry: Dict[str, Any] = {"name": column["name"], "key": column.get("key") == "primary",
                                         "type": column.get("type") or "", "must": bool(column.get("must")),
                                         "to": [column["to"].split(".")[0]] if column.get("to") else []}
                if column["name"].endswith("_id") and not entry["to"] and not entry["key"]:
                    entry["loose"] = True
                cols.append(entry)
            shown = cols[:10]
            height = 34 + 21 * max(1, len(shown)) + (20 if len(cols) > 10 else 0)
            nodes.append(_node(table["name"], "table", table["name"], 250, height,
                               cols=shown, more=max(0, len(cols) - 10), zone=thing["zone"]))
        edges: List[Dict[str, Any]] = []
        index = 0
        for table in thing["members"]:
            for column in table["columns"]:
                to = column.get("to")
                if not to:
                    continue
                target = to.split(".")[0]
                if target == table["name"] or target not in [n["id"] for n in nodes]:
                    continue
                _, proof = column_line(folder, table, column["name"])
                edges.append({"id": f"k{index}", "a": target, "b": table["name"],
                              "ends": ["one" if column.get("must") else "maybe", "many"], "how": "declared",
                              "keys": [f"{table['name']}.{column['name']} \u2192 {to}"],
                              "proof": [list(proof)] if proof else [], "n": 1})
                index += 1
        lanes: Dict[int, int] = {}
        per_row = 3
        for edge in edges:
            row = next(i for i, n in enumerate(nodes) if n["id"] == edge["a"]) // per_row
            lanes[row] = lanes.get(row, 0) + 1
        bottoms = _place_rows(nodes, per_row, gap_x=60, lanes=lanes)
        _route_channels(nodes, edges, bottoms, gap=40)
        sheets.append(_graph(f"physical:{thing['name']}", None, nodes, edges, [], name=thing["name"],
                             what=thing["what"], hub=[], thing=thing["id"]))
    return sheets


# ---- libraries ------------------------------------------------------------------------ #


def build_libs(group: Any, tech: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The parts on the left, the libraries the project asks for on the right, and a curved line per use."""
    libs = [lib for lib in tech.get("libs", []) if lib.get("parts")]
    if not libs:
        return None
    parts: List[str] = []
    for lib in libs:
        for part in lib["parts"]:
            if part not in parts:
                parts.append(part)
    zone_of = {p: i + 1 for i, p in enumerate(parts)}
    part_nodes: List[Dict[str, Any]] = []
    for part in parts:
        part_nodes.append(_node(f"part:{part}", "part", part, _wide(part), box(_wide(part), part)["h"], plain=True,
                                zone=zone_of[part], col=0))
    lib_nodes: List[Dict[str, Any]] = []
    for lib in libs:
        want = lib.get("want") or "*"
        lib_nodes.append(_node(f"lib:{lib['name']}", "lib", lib["name"], _wide(lib["name"]),
                               box(_wide(lib["name"]), lib["name"], want)["h"],
                               tech=want, file=lib.get("file") or "", col=1))
    y = 0.0
    for item in part_nodes:
        item["x"], item["y"] = 0, int(round(y))
        y += item["h"] + 22
    part_bottom = y
    lib_x = max(item["w"] for item in part_nodes) + 150
    y = 0.0
    for item in lib_nodes:
        item["x"], item["y"] = lib_x, int(round(y))
        y += item["h"] + 16
    total = max(part_bottom, y)
    for item in part_nodes:
        item["y"] = int(round(item["y"] + (total - part_bottom) / 2))
    nodes = part_nodes + lib_nodes
    edges: List[Dict[str, Any]] = []
    for index, lib in enumerate(libs):
        for part in lib["parts"]:
            source = next(n for n in part_nodes if n["id"] == f"part:{part}")
            target = next(n for n in lib_nodes if n["id"] == f"lib:{lib['name']}")
            declared = (lib.get("declared") or [{}])[0]
            proof = proof_at_path_safe(declared)
            edges.append({"id": f"u{index}-{part}", "a": source["id"], "b": target["id"], "how": "uses",
                          "proof": [list(proof)] if proof else [], "arrows": False, "curve": True,
                          "pts": [[source["x"] + source["w"], source["y"] + source["h"] / 2],
                                  [target["x"], target["y"] + target["h"] / 2]]})
    return _graph("libs", None, nodes, edges, [], nodes_of_kind={}, cols=2)


def proof_at_path_safe(declared: Dict[str, Any]) -> Optional[Tuple[str, int, str]]:
    """The line a manifest declares a library on, as it is: the proof text is the manifest's own line."""
    file = declared.get("file")
    if not file:
        return None
    line = declared.get("line") or 1
    text = declared.get("text")
    return (file, int(line), text[:200] if text else "")


# ---- the build pipeline --------------------------------------------------------------- #


def build_pipeline(folder: str, tech: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One drawing per GitHub workflow: its jobs and their real needs edges, matrix branches and joins.

    Steps stay inside their job. The main path leaves release-only jobs for the "all jobs" sheet so pull
    request and release distinctions stay clear. Every node and edge carries the workflow line it came from.
    """
    sheets: List[Dict[str, Any]] = []
    for workflow in tech.get("build", []):
        jobs = [one for one in workflow.get("jobs", []) if one.get("id")]
        if not jobs:
            continue
        main = [one for one in jobs if one.get("path") != "release"]
        shown = main or jobs
        release = [one for one in jobs if one not in shown]
        file = workflow.get("file") or ""
        sheets.append(_pipeline_sheet(folder, workflow, shown, f"build:{_slug(file)}", file, release_count=len(release)))
        if release:
            sheets.append(_pipeline_sheet(folder, workflow, jobs, f"build:{_slug(file)}:all", file, all_jobs=True))
    main_sheets = [sheet for sheet in sheets if not sheet.get("all_jobs")]
    if main_sheets:
        # Prefer a workflow that runs on every pull request or push (the ordinary build path), whose matrix
        # runs as visible parallel branches, and that stays legible on one screen; a 40-job release
        # orchestrator is offered in the chooser but is not the opening drawing.
        expanded = [sheet for sheet in main_sheets if sheet.get("expanded")]
        compact = [sheet for sheet in expanded if int(sheet.get("job_count") or 0) <= 12]
        pool = compact or expanded or main_sheets

        def rank(sheet: Dict[str, Any]) -> Tuple[int, int, int, int]:
            starts = [str(one) for one in (sheet.get("starts") or [])]
            ordinary = int(any(one.startswith(("every pull request", "every push")) for one in starts))
            return (ordinary, len(sheet.get("edges") or []), len(sheet.get("nodes") or []),
                    -int(sheet.get("job_count") or 0))

        best = max(pool, key=rank)
        best["primary"] = True
    return sheets


def _slug(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    for suffix in (".yml", ".yaml"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    return name


def _matrix_combos(job: Dict[str, Any]) -> Optional[int]:
    """How many legs GitHub Actions would run for this job's matrix: include and exclude applied.

    None when the count cannot be known from the file (a value worked out while the workflow runs, or
    an axes product too large to count together with its include and exclude lists).
    """
    plan = workflows_mod.matrix_plan(job)
    count = plan.get("count")
    return int(count) if isinstance(count, int) else None


def _pick_expanded(jobs: List[Dict[str, Any]]) -> str:
    """The one matrix job drawn as its parallel branches: the widest that fits, a build/test job on a tie."""
    best, score = "", None
    for job in jobs:
        combos = _matrix_combos(job)
        if combos is None or combos < 2 or combos > workflows_mod.MAX_MATRIX_LEGS:
            continue
        words = (job.get("id", "") + " " + " ".join(job.get("steps") or [])).lower()
        value = (combos, 1 if ("build" in job.get("id", "").lower() or "test" in words) else 0, job.get("id") == "build")
        if score is None or value > score:
            best, score = job["id"], value
    return best


def _border_point(node: Dict[str, Any], toward: Tuple[float, float]) -> List[float]:
    cx, cy = node["x"] + node["w"] / 2, node["y"] + node["h"] / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if abs(dx) < 0.01 and abs(dy) < 0.01:
        return [round(cx, 1), round(cy, 1)]
    scale = min((node["w"] / 2) / abs(dx) if abs(dx) > 0.01 else 1e9,
                (node["h"] / 2) / abs(dy) if abs(dy) > 0.01 else 1e9)
    return [round(cx + dx * scale, 1), round(cy + dy * scale, 1)]


def _pipeline_sheet(folder: str, workflow: Dict[str, Any], jobs: List[Dict[str, Any]], gid: str, file: str,
                    *, release_count: int = 0, all_jobs: bool = False) -> Dict[str, Any]:
    expanded_id = _pick_expanded(jobs)
    by_id = {job["id"]: job for job in jobs}
    nodes: List[Dict[str, Any]] = []
    variants: Dict[str, List[Dict[str, Any]]] = {}
    for job in jobs:
        if job["id"] == expanded_id:
            parts = workflows_mod.expand_job(job)
            variants[job["id"]] = []
            for branch in parts:
                node = _job_node(folder, workflow, job, file, label=branch["label"], variant=branch, expanded=True)
                variants[job["id"]].append(node)
                nodes.append(node)
        else:
            node = _job_node(folder, workflow, job, file, label=job["id"], variant=None, expanded=False)
            variants[job["id"]] = [node]
            nodes.append(node)
    # Edges are the workflow's own `needs:` lists, from every branch of a needed matrix job to every branch
    # of the job that needs it.
    edges: List[Dict[str, Any]] = []
    for job in jobs:
        for need in job.get("needs") or []:
            if need not in by_id:
                continue
            for source in variants.get(need, []):
                for target in variants.get(job["id"], []):
                    if source["id"] == target["id"]:
                        continue
                    proof = proof_at(folder, file, int(target["line"])) if target.get("line") else None
                    edges.append({"id": f"n:{source['id']}->{target['id']}", "a": source["id"], "b": target["id"],
                                  "how": "needs", "says": "", "n": 1,
                                  "proof": [list(proof)] if proof else []})
    # Layers: longest path from a root along the needs edges (a cycle guard stops a broken file looping).
    incoming: Dict[str, List[str]] = {n["id"]: [] for n in nodes}
    incoming_ids = {n["id"] for n in nodes}
    for edge in edges:
        if edge["b"] in incoming_ids and edge["a"] in incoming_ids:
            incoming[edge["b"]].append(edge["a"])
    layer: Dict[str, int] = {}

    def depth(node_id: str, trail: Tuple[str, ...] = ()) -> int:
        if node_id in layer:
            return layer[node_id]
        if node_id in trail:
            return 0
        parents = incoming.get(node_id, [])
        value = 0 if not parents else 1 + max(depth(p, trail + (node_id,)) for p in parents)
        layer[node_id] = value
        return value

    for node in nodes:
        depth(node["id"])
    count = (max(layer.values()) + 1) if layer else 1
    columns: Dict[int, List[Dict[str, Any]]] = {}
    order = {n["id"]: i for i, n in enumerate(nodes)}
    for node in nodes:
        columns.setdefault(layer[node["id"]], []).append(node)
    width = 1080
    gap_y = 28
    for column in columns.values():
        column.sort(key=lambda one: order[one["id"]])
    tallest = max((len(col) for col in columns.values()), default=1)
    max_total = tallest * 88 + (tallest - 1) * gap_y
    has_skip = any(abs(layer.get(edge["a"], 0) - layer.get(edge["b"], 0)) >= 2 for edge in edges)
    height = max(480, max_total + 44) + (60 if has_skip else 0)
    for index, key in enumerate(sorted(columns)):
        column = columns[key]
        cx = 108 + (index * (width - 216) / (count - 1)) if count > 1 else width / 2
        total = len(column) * 88 + (len(column) - 1) * gap_y
        top = ((height - (60 if has_skip else 0)) / 2) - total / 2
        for at, node in enumerate(column):
            node["w"], node["h"] = 192, 88
            node["x"] = int(round(cx - node["w"] / 2))
            node["y"] = int(round(top + at * (88 + gap_y)))
    by_node = {n["id"]: n for n in nodes}
    skip_lane = height - 22
    for edge in edges:
        a, b = by_node.get(edge["a"]), by_node.get(edge["b"])
        if a is None or b is None:
            continue
        ac = (a["x"] + a["w"] / 2, a["y"] + a["h"] / 2)
        bc = (b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
        if abs(layer.get(edge["a"], 0) - layer.get(edge["b"], 0)) >= 2:
            # A need two or more stages back runs along a lane below the drawing, clear of every box.
            sx = round(ac[0], 1)
            tx = round(bc[0], 1)
            edge["pts"] = [[sx, round(a["y"] + a["h"], 1)], [sx, skip_lane], [tx, skip_lane],
                           [tx, round(b["y"] + b["h"], 1)]]
            edge["route"] = "lane"
            edge["curve"] = False
        else:
            edge["pts"] = [_border_point(a, bc), _border_point(b, ac)]
            edge["curve"] = True
    graph = tech_mod_graph(gid, nodes, edges, width, height, workflow.get("name") or _slug(file))
    paths = {job.get("path", "any") for job in jobs}
    notes: List[str] = []
    if "main" in paths and "any" in paths:
        notes.append("Pull requests stop before jobs that run only on a push to main.")
    if release_count:
        notes.append(f"{release_count} release-only job{'s' if release_count != 1 else ''} not shown; use Show release jobs.")
    if not edges and len(jobs) > 1:
        notes.append("No job names another in needs; they run independently.")
    graph.update({"workflow": file, "name": workflow.get("name") or _slug(file), "starts": workflow.get("starts") or [],
                  "job_count": len(jobs), "release_count": release_count, "all_jobs": all_jobs,
                  "main_path": not all_jobs, "expanded": expanded_id, "note": " ".join(notes)})
    return graph


def tech_mod_graph(gid: str, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]], width: int, height: int,
                   title: str) -> Dict[str, Any]:
    return {"id": gid, "kind": None, "nodes": nodes, "edges": edges, "frames": [], "title": title,
            "w": int(width), "h": int(height), "measured": {"cross": 0, "through": [], "bends": 0, "length": 0},
            "how": "trail"}


def _job_node(folder: str, workflow: Dict[str, Any], job: Dict[str, Any], file: str, *, label: str,
              variant: Optional[Dict[str, Any]], expanded: bool) -> Dict[str, Any]:
    line = int(job.get("line") or 1)
    proof = proof_at(folder, file, line)
    combos = _matrix_combos(job)
    if variant is not None:
        legs = variant.get("legs", 0)
        node_id = str(variant.get("id") or f"{job['id']}::{label}")
    else:
        legs = combos if (combos is None or combos > 1) else 0
        node_id = job["id"]
    only = job.get("if") or ""
    path_words = {"main": "only on a push to main", "main_ref": "only on the main branch",
                  "release": "release workflow only", "pr": "only on a pull request",
                  "not_pr": "not on a pull request", "any": "every run of this workflow"}.get(job.get("path", "any"), "")
    if job.get("path", "any") == "any" and only:
        path_words = "when its condition holds"  # a condition is there: not every run of the workflow
    node = {"id": node_id, "kind": "job", "name": label,
            "title": label, "tech": job.get("name") if not expanded else job.get("id"),
            "what": "", "sort": "", "w": 192, "h": 88, "proof": [list(proof)] if proof else [],
            "steps": list(job.get("steps") or []), "needs": list(job.get("needs") or []),
            "only": _short_condition(only), "path": job.get("path", "any"), "path_words": path_words,
            "matrix": job.get("matrix") or {}, "legs": legs, "line": line, "job": job["id"],
            "branch": dict(variant.get("parts") or {}) if variant is not None else {},
            "runs": job.get("runs") or "", "if": only}
    return node


def _short_condition(condition: str) -> str:
    text = str(condition or "").strip()
    if not text:
        return ""
    return text if len(text) <= 120 else text[:117] + "…"


# ---- the data flow -------------------------------------------------------------------- #


def sql_uses(read: reader_mod.MapRead, tables: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every place the code names a table in a statement: the file, line, the words, the verb and the call.

    Read from the text of the project's own files. Nothing is run, and a statement the code builds while it
    runs cannot be seen this way: the drawing says so in its own note."""
    known = {table["name"]: table for table in tables}
    out: List[Dict[str, Any]] = []
    if not known:
        return out
    for opened in read.files:
        if opened.kind != "source":
            continue
        text = reader_mod.text_in(read, opened.path)
        if text is None:
            continue
        lines = text.splitlines()
        for index, line in enumerate(lines, start=1):
            seen_here = set()
            for found in _SQL_VERB.finditer(line):
                verb = " ".join(found[1].lower().split())
                table = found[2]
                if table not in known:
                    continue
                key = _VERBS.get(verb, "select")
                if (key, table) in seen_here:
                    continue
                seen_here.add((key, table))
                out.append({"file": opened.path, "line": index, "verb": key, "table": table,
                            "text": reader_mod._tidy_line(line).strip()[:200],
                            "fn": _fn_name(lines, index)})
    return out


def _fn_name(lines: List[str], line: int) -> str:
    """The name of the function the statement sits in, read from the nearest def or function above it."""
    for index in range(min(line - 1, len(lines) - 1), max(-1, line - 80), -1):
        text = lines[index]
        found = re.match(r"\s*(?:async\s+)?(?:def|function)\s+(\w+)", text)
        if found:
            return found[1]
        found = re.match(r"\s*(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?\(", text)
        if found:
            return found[1]
    return ""


def build_dataflow(read: reader_mod.MapRead, uses: List[Dict[str, Any]], tables: List[Dict[str, Any]],
                   part_of: Any, things: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """Who puts data in, what is kept, and who takes it out: one curved line per place the code does it.

    Only the project's own code is drawn: a test that writes a row to set up its case is not the program
    writing data, so the tests' statements stay out of the picture. What is kept is drawn one box per thing
    the tables cover, the same grouping as the conceptual model."""
    uses = [use for use in uses if not _is_test_path(use["file"])]
    if not uses:
        return None
    thing_of = {name: thing["name"] for thing in (things or []) for name in thing["tables"]}
    for use in uses:
        use["thing"] = thing_of.get(use["table"], use["table"])
    writers: Dict[str, List[Dict[str, Any]]] = {}
    readers: Dict[str, List[Dict[str, Any]]] = {}
    for use in uses:
        part = part_of(use["file"]) or "~Other files"
        bucket = writers if use["verb"] in ("insert", "update", "delete", "replace") else readers
        bucket.setdefault(use["thing"], []).append({**use, "part": part})
    names = sorted({use["thing"] for use in uses})
    cols: List[List[Dict[str, Any]]] = [[], [], []]
    for part in sorted({u["part"] for name in names for u in writers.get(name, [])}):
        cols[0].append(_node(f"in:{part}", "part", part, _wide(part),
                             box(_wide(part), part)["h"], plain=True, zone=0, col=1))
    for name in names:
        tables_in = sorted({u["table"] for u in uses if u["thing"] == name})
        cols[1].append(_node(f"data:{name}", "data", name, _wide(name),
                             box(_wide(name), name, "", plural(len(tables_in), "table"))["h"],
                             tables=tables_in, what=plural(len(tables_in), "table"), col=2))
    for part in sorted({u["part"] for name in names for u in readers.get(name, [])}):
        cols[2].append(_node(f"out:{part}", "part", part, _wide(part),
                             box(_wide(part), part)["h"], plain=True, zone=0, col=3))
    x = 0
    heights = []
    for column in cols:
        y = 0.0
        for item in column:
            item["x"] = x
            item["y"] = int(round(y))
            y += item["h"] + 22
        heights.append(y)
        x += max((item["w"] for item in column), default=210) + 130
    tallest = max(heights) if heights else 0
    for index, column in enumerate(cols):
        for item in column:
            item["y"] = int(round(item["y"] + (tallest - heights[index]) / 2))
    nodes = [n for column in cols for n in column]
    by_id = {n["id"]: n for n in nodes}
    edges: List[Dict[str, Any]] = []
    index = 0
    for name in names:
        data = by_id[f"data:{name}"]
        for use in writers.get(name, []):
            source = by_id.get(f"in:{use['part']}")
            if source is None:
                continue
            paired = f"out:{use['part']}" in by_id and any(
                other["part"] == use["part"] for other in readers.get(name, []))
            edges.append({"id": f"d{index}", "a": source["id"], "b": data["id"], "how": "writes",
                          "both": bool(paired), "curve": True, "arrows": True,
                          "proof": [[use["file"], use["line"], use["text"]]],
                          "pts": [[source["x"] + source["w"], source["y"] + source["h"] / 2],
                                  [data["x"], data["y"] + data["h"] / 2]]})
            index += 1
        for use in readers.get(name, []):
            target = by_id.get(f"out:{use['part']}")
            if target is None:
                continue
            edges.append({"id": f"d{index}", "a": data["id"], "b": target["id"], "how": "reads",
                          "curve": True, "arrows": True, "proof": [[use["file"], use["line"], use["text"]]],
                          "pts": [[data["x"] + data["w"], data["y"] + data["h"] / 2],
                                  [target["x"], target["y"] + target["h"] / 2]]})
            index += 1
    merged: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for edge in edges:
        key = (edge["a"], edge["b"], edge["how"])
        row = merged.setdefault(key, {**edge, "n": 0, "proof": []})
        row["n"] += 1
        row["both"] = bool(row.get("both")) or bool(edge.get("both"))
        if len(row["proof"]) < 4:
            row["proof"].append(edge["proof"][0])
    final = []
    for i, row in enumerate(merged.values()):
        row["id"] = f"d{i}"
        row.pop("n", None)
        final.append(row)
    return _graph("dataflow", None, nodes, final, [], cols=3)


# ---- the reading payloads ------------------------------------------------------------- #


def table_payload(folder: str, tables: List[Dict[str, Any]], uses: List[Dict[str, Any]],
                  part_of: Any) -> List[Dict[str, Any]]:
    """Every table for the reading screen: columns with their rules, keys, the statements that name it."""
    out = []
    for table in tables:
        links = []
        for column in table["columns"]:
            to = column.get("to")
            if not to:
                continue
            target, _, target_column = to.partition(".")
            links.append({"from": [column["name"]], "table": target, "to": [target_column],
                          "delete": column.get("on_delete", "NO ACTION"), "line": table["line"]})
        lines = [[u["file"], u["line"], u["text"], u["verb"], u["fn"]] for u in uses if u["table"] == table["name"]]
        writes = sorted({part_of(u["file"]) or "~Other files" for u in uses
                         if u["table"] == table["name"] and u["verb"] in ("insert", "update", "delete", "replace")})
        reads = sorted({part_of(u["file"]) or "~Other files" for u in uses
                        if u["table"] == table["name"] and u["verb"] in ("select", "join")})
        columns = []
        for column in table["columns"]:
            entry = {"name": column["name"], "type": column.get("type") or "", "must": bool(column.get("must")),
                     "key": column.get("key") == "primary"}
            if column.get("to"):
                entry["to"] = column["to"]
            if column.get("default") is not None:
                entry["default"] = column["default"]
            if column.get("allowed"):
                entry["allowed"] = column["allowed"]
            columns.append(entry)
        out.append({"name": table["name"], "file": table["file"], "line": table["line"],
                    "part": table.get("part"), "sql": table.get("sql") or "", "links": links,
                    "indexes": [], "columns": columns, "writes": writes, "reads": reads,
                    "lines": lines, "keys": table["keys"], "kind": table.get("kind") or "table"})
    return out
