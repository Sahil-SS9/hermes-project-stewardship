"""The Components drawing: what an application core is made of, and how its parts depend on each other.

Two ways to read a component boundary from the project's own Python code, both static and evidence-backed:

- a composition core: the class with the most project-defined base classes (a coordinator and its mixins),
  with the modules outside that core that import it. Edges say whether a dependency is an import, class
  composition ("includes"), or a call observed in a recorded run;
- when a project has no such class composition, the source modules of its main application part, with
  their imports and the modules outside that import them.

Every node and edge keeps the file and line that prove it. Test files are never component nodes.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from . import reader as reader_mod
from . import atlas_tech as tech_mod

_CLASS_START = re.compile(r"^class\s+(\w+)\s*(?:\((.*))?$")
_CLASS_PLAIN = re.compile(r"^class\s+(\w+)\s*:\s*$")
_FROM_IMPORT = re.compile(r"^\s*from\s+([.\w]+)\s+import\s+(.*)$")
_HEADER_LINES = 60  # a class whose brackets are not closed by then is not going to close them


def _doc_words(text: str) -> str:
    """The first sentence of a module or class docstring, plain and short."""
    body = re.sub(r'^\s*[rRuUfFbB]{0,2}("""|\'\'\'|"|\')', "", text.strip())
    body = re.sub(r'("""|\'\'\'|"|\')\s*$', "", body)
    plain = " ".join(body.split())
    sentence = re.split(r"(?<=[.!?])\s", plain)[0] if plain else ""
    return sentence.replace("``", "")[:200]


def _module_docstring(lines: List[str]) -> Tuple[str, int]:
    for index, raw in enumerate(lines[:40]):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        if text.startswith(('"""', "'''")):
            quote = text[:3]
            found = text[3:]
            if quote in found[3:]:
                return _doc_words(text), index + 1
            buff = [found]
            for more in lines[index + 1:index + 30]:
                if quote in more:
                    buff.append(more.split(quote)[0])
                    break
                buff.append(more)
            return _doc_words(" ".join(buff)), index + 1
        if text.startswith(('"', "'")):
            return _doc_words(text), index + 1
        break
    return "", 0


def _class_docstring(lines: List[str], at: int) -> str:
    """First sentence of a class docstring, from the first non-empty line after the class header."""
    for raw in lines[at:at + 6]:
        text = raw.strip()
        if not text:
            continue
        if text.startswith(('"""', "'''")):
            return _doc_words(text)
        break
    return ""


def _imports_with_symbols(lines: List[str]) -> List[Dict[str, Any]]:
    """Every `from x import y [as z]` in a module, with the line and the local name it binds."""
    out: List[Dict[str, Any]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        found = _FROM_IMPORT.match(line)
        if not found:
            index += 1
            continue
        module = found[1]
        rest = found[2].strip()
        start = index + 1
        if rest.startswith("(") and ")" not in rest:
            buff = [rest[1:]]
            index += 1
            while index < len(lines) and ")" not in lines[index]:
                buff.append(lines[index])
                index += 1
            if index < len(lines):
                buff.append(lines[index].split(")")[0])
            rest = " ".join(buff)
        else:
            rest = rest.split("#")[0]
            rest = rest.strip().strip("()")
        for piece in rest.split(","):
            piece = piece.strip()
            if not piece or piece == "*":
                continue
            m = re.match(r"(\w+)(?:\s+as\s+(\w+))?", piece)
            if m:
                out.append({"module": module, "name": m[1], "local": m[2] or m[1], "line": start,
                            "relative": module.startswith(".")})
        index += 1
    return out


def _classes_in(path: str, lines: List[str]) -> List[Dict[str, Any]]:
    """Every top-level class in one module: its name, line, raw base names and its docstring."""
    out: List[Dict[str, Any]] = []
    for index, line in enumerate(lines):
        plain = _CLASS_PLAIN.match(line)
        if plain:
            out.append({"name": plain[1], "line": index + 1, "bases": [], "doc": _class_docstring(lines, index + 1)})
            continue
        found = _CLASS_START.match(line)
        if not found:
            continue
        name = found[1]
        rest = found[2] or ""
        depth = 1 + rest.count("(") - rest.count(")")
        end = index
        while depth > 0 and end + 1 < min(len(lines), index + _HEADER_LINES):
            end += 1
            depth += lines[end].count("(") - lines[end].count(")")
            rest += " " + lines[end]
        header = rest.split("):", 1)[0]
        bases: List[str] = []
        for piece in header.replace("(", "").replace(")", "").split(","):
            token = piece.strip().split("=")[0].strip()
            if not token or token in ("object", "metaclass") or "[" in token or "." in token:
                continue
            if re.match(r"^\w+$", token):
                bases.append(token)
        out.append({"name": name, "line": index + 1, "bases": bases, "doc": _class_docstring(lines, end + 1)})
    return out


def _module_target(file: str, module: str, modules: Dict[str, str]) -> Optional[str]:
    """The project file a Python module string names, relative or absolute."""
    from .service import _resolve_python_relative
    if module.startswith("."):
        paths = set(modules.values())
        return _resolve_python_relative(file, module, paths)
    return modules.get(module)


def _structure(read: reader_mod.MapRead, group: Any, module_index: Dict[str, str]) -> Dict[str, Any]:
    """Classes, imports and docstrings of every parsed non-test Python module."""
    modules: Dict[str, Dict[str, Any]] = {}
    for opened in read.files:
        if opened.language != "Python" or tech_mod._is_test_path(opened.path):
            continue
        text = reader_mod.text_in(read, opened.path)
        if text is None:
            continue
        lines = text.splitlines()
        doc, _ = _module_docstring(lines)
        modules[opened.path] = {"doc": doc, "classes": _classes_in(opened.path, lines),
                                "imports": _imports_with_symbols(lines), "lines": len(lines),
                                "part": _part_of(opened.path, group)}
    return modules


def _part_of(path: str, group: Any) -> str:
    from .service import _part_of_name
    return _part_of_name(path, group) or "~Other files"


def _border(node: Dict[str, Any], toward: Tuple[float, float]) -> List[float]:
    cx, cy = node["x"] + node["w"] / 2, node["y"] + node["h"] / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if abs(dx) < 0.01 and abs(dy) < 0.01:
        return [round(cx, 1), round(cy, 1)]
    scale = min((node["w"] / 2) / abs(dx) if abs(dx) > 0.01 else 1e9,
                (node["h"] / 2) / abs(dy) if abs(dy) > 0.01 else 1e9)
    return [round(cx + dx * scale, 1), round(cy + dy * scale, 1)]


def _proof(folder: str, path: str, line: int) -> List[Any]:
    found = tech_mod.proof_at(folder, path, line)
    return [list(found)] if found else []


def _class_proof(folder: str, path: str, line: int) -> List[Any]:
    """The class header block lines (up to four) as proof: the class line and its base list."""
    out: List[Any] = []
    for at in range(line, line + 4):
        found = tech_mod.proof_at(folder, path, at)
        if found:
            out.append(list(found))
        else:
            break
    return out


def _component_node(folder: str, kind: str, name: str, tech: str, what: str, path: str, line: int,
                    part: str, proof: List[Any], **extra: Any) -> Dict[str, Any]:
    node = {"id": f"{kind}:{name}", "kind": "component" if kind == "class" else "module",
            "name": name, "title": name, "tech": tech, "what": what, "sort": name, "w": 180, "h": 100,
            "x": 0, "y": 0, "proof": proof, "parts": [part] if part else [], "part": part,
            "path": path, "line": line, "hidden": False}
    node.update(extra)
    return node


def _importer_groups(modules: Dict[str, Dict[str, Any]], hub_path: str, hub_name: str,
                     module_index: Dict[str, str], group: Any, boundary_parts: set) -> List[Dict[str, Any]]:
    """Modules outside the boundary that import the hub class (one group per part, with all their sites)."""
    groups: Dict[str, Dict[str, Any]] = {}
    for path, info in modules.items():
        part = info["part"]
        if part in boundary_parts:
            continue
        for imp in info["imports"]:
            target = _module_target(path, imp["module"], module_index)
            if target != hub_path or imp["name"] != hub_name:
                continue
            g = groups.setdefault(part, {"part": part, "sites": [], "files": []})
            if path not in g["files"]:
                g["files"].append(path)
            g["sites"].append({"file": path, "line": imp["line"]})
    for g in groups.values():
        g["files"].sort()
        g["sites"].sort(key=lambda one: (one["file"], one["line"]))
    return sorted(groups.values(), key=lambda g: (-len(g["files"]), g["part"]))


def _main_path_order(group: Any) -> List[str]:
    """The parts of the project, main-looking first, so an importer on the main map is preferred."""
    return [p.name for p in group.parts]


def _layout_lens(nodes: List[Dict[str, Any]], hub: Dict[str, Any], importer: Optional[Dict[str, Any]],
                 boundary_nodes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """C Lens layout: the hub in the middle, its capabilities around it, importers outside the boundary."""
    total = len(boundary_nodes)
    if total <= 5:
        width, height = 1080, 480
        hub_cx, hub_cy = 540, 230
        slots = ([(540, 70), (870, 137), (870, 337), (540, 410)] if importer is not None
                 else [(130, 230), (540, 70), (870, 137), (870, 337), (540, 410)])
        frame = {"id": "boundary", "label": "", "kind": "core", "x": 308, "y": 6, "w": 762, "h": 468,
                 "tx": 0, "ty": 0, "hidden": False}
        others = [n for n in boundary_nodes if n is not hub]
        for i, node in enumerate(others):
            cx, cy = slots[i] if i < len(slots) else (170, 380)
            node["x"], node["y"] = int(cx - node["w"] / 2), int(cy - 56)
    else:
        rows = (total - 1 + 1) // 2
        width = 1400
        height = max(520, rows * 108 + 120)
        hub_cx, hub_cy = 700, height // 2
        others = [n for n in boundary_nodes if n is not hub]
        left = others[: (len(others) + 1) // 2]
        right = others[(len(others) + 1) // 2:]
        for column, x in ((left, 330), (right, 1070)):
            start = hub_cy - (len(column) - 1) * 54
            for i, node in enumerate(column):
                cy = start + i * 108
                node["x"], node["y"] = int(x - node["w"] / 2), int(cy - 56)
        frame = {"id": "boundary", "label": "", "kind": "core", "x": 230, "y": 6, "w": width - 260,
                 "h": height - 12, "tx": 0, "ty": 0, "hidden": False}
    hub["x"], hub["y"] = int(hub_cx - hub["w"] / 2), int(hub_cy - 56)
    if importer is not None:
        importer["x"], importer["y"] = 130 - importer["w"] // 2, int(hub_cy - 56)
    return {"w": width, "h": height, "frame": frame}


def _finish_graph(folder: str, nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]], frame: Dict[str, Any],
                  title: str, *, hub: Dict[str, Any], boundary: str, hidden_count: int, importer_count: int,
                  observed: bool, width: int = 1080, height: int = 480) -> Dict[str, Any]:
    by_id = {n["id"]: n for n in nodes}
    for edge in edges:
        a, b = by_id.get(edge["a"]), by_id.get(edge["b"])
        if a is None or b is None:
            continue
        ac = (a["x"] + a["w"] / 2, a["y"] + a["h"] / 2)
        bc = (b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
        edge["pts"] = [_border(a, bc), _border(b, ac)]
        edge["curve"] = True
    graph = {"id": "parts", "kind": "components", "nodes": nodes, "edges": edges, "frames": [frame],
             "title": title, "w": int(width), "h": int(height),
             "measured": {"cross": 0, "through": [], "bends": 0, "length": 0}, "how": "lens",
             "hub": hub["id"], "boundary": boundary, "hidden_count": hidden_count,
             "importer_count": importer_count, "observed": observed}
    return graph


def build_components(folder: str, read: reader_mod.MapRead, group: Any, links: List[Dict[str, Any]],
                     module_index: Dict[str, str], flows: Optional[List[Dict[str, Any]]] = None,
                     main_order: Optional[List[str]] = None) -> Dict[str, Any]:
    """The Components drawing for one project (see the module docstring)."""
    modules = _structure(read, group, module_index)
    classes: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for path, info in modules.items():
        for cls in info["classes"]:
            classes[(path, cls["name"])] = {**cls, "path": path, "part": info["part"], "module_doc": info["doc"]}
    resolved: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for (path, name), cls in classes.items():
        bases: List[Dict[str, Any]] = []
        imports = modules.get(path, {}).get("imports", [])
        for base in cls.get("bases") or []:
            target: Optional[Tuple[str, str]] = None
            import_line = 0
            if (path, base) in classes:
                target = (path, base)
            else:
                for imp in imports:
                    if imp["local"] != base and imp["name"] != base:
                        continue
                    target_path = _module_target(path, imp["module"], module_index)
                    if target_path and (target_path, imp["name"]) in classes:
                        target = (target_path, imp["name"])
                        import_line = imp["line"]
                        break
            if target and target != (path, name):
                base_info = classes[target]
                bases.append({"name": target[1], "path": target[0], "line": int(base_info["line"]),
                              "import_line": import_line, "doc": base_info.get("doc") or base_info.get("module_doc") or ""})
        resolved[(path, name)] = bases
    # importer count per class (how many non-test files import it)
    import_sites: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for path, info in modules.items():
        for imp in info["imports"]:
            target_path = _module_target(path, imp["module"], module_index)
            if target_path and (target_path, imp["name"]) in classes:
                import_sites.setdefault((target_path, imp["name"]), []).append({"file": path, "line": imp["line"]})
    composed = [(key, bases) for key, bases in resolved.items() if bases]
    if composed:
        # A composition core is a coordinator with several project base classes; reach (distinct parts
        # importing it) is the tie-breaker, so a widely used exception with one base is never picked.
        wide = [kv for kv in composed if len(kv[1]) >= 3] or composed

        def hub_score(kv: Tuple[Tuple[str, str], List[Dict[str, Any]]]) -> Tuple[int, int]:
            sites = import_sites.get(kv[0], [])
            parts = {_part_of(site["file"], group) for site in sites}
            return (4 * len(parts) + len({site["file"] for site in sites}) + len(kv[1]), len(kv[1]))

        hub_key, hub_bases = max(wide, key=lambda kv: (hub_score(kv), -len(kv[0][0]), kv[0][1]))
        hub_cls = classes[hub_key]
        hub_path, hub_name = hub_key
        boundary_parts = {hub_cls["part"]} | {classes[(b["path"], b["name"])]["part"] for b in hub_bases}
        hub_doc = hub_cls.get("doc") or hub_cls.get("module_doc") or ""
        hub_what = hub_doc or f"Defined in {hub_path}:{hub_cls['line']}."
        hub = _component_node(folder, "class", hub_name, "class", hub_what, hub_path, int(hub_cls["line"]),
                              hub_cls["part"], _class_proof(folder, hub_path, int(hub_cls["line"])),
                              role="hub", bases_count=len(hub_bases),
                              base_names=[b["name"] for b in hub_bases])
        edges: List[Dict[str, Any]] = []
        seen_base = set()
        base_nodes: List[Dict[str, Any]] = []
        for base in hub_bases:
            base_key = (base["path"], base["name"])
            if base_key in seen_base:
                continue
            seen_base.add(base_key)
            base_cls = classes[base_key]
            proof = _proof(folder, base["path"], base["line"])
            if base["import_line"]:
                proof = proof + _proof(folder, hub_path, base["import_line"])
            node = _component_node(folder, "class", base["name"], "mixin" if "Mixin" in base["name"] else "class",
                                   base["doc"] or base_cls.get("module_doc") or f"Defined in {base['path']}:{base['line']}.",
                                   base["path"], base["line"], base_cls["part"], proof)
            base_nodes.append(node)
            edge_proofs = _class_proof(folder, hub_path, int(hub_cls["line"]))
            if base["import_line"]:
                edge_proofs += _proof(folder, hub_path, base["import_line"])
            edge_proofs += _proof(folder, base["path"], base["line"])
            edges.append({"id": f"includes:{hub_name}:{base['name']}", "a": hub["id"], "b": node["id"],
                          "how": "includes", "says": "includes", "n": 1, "proof": edge_proofs})
        importers = _importer_groups(modules, hub_path, hub_name, module_index, group, boundary_parts)
        order = {name: i for i, name in enumerate(main_order or _main_path_order(group))}
        importers.sort(key=lambda g: (-len(g["files"]), order.get(g["part"], 999), g["part"]))
        importer_node = None
        if importers:
            top = importers[0]
            sites = sorted(top["sites"], key=lambda one: (one["file"], one["line"])) if top["sites"] else [{"file": top["files"][0], "line": 1}]
            seen_files = set()
            site_lines = []
            for one in sites:
                if one["file"] in seen_files:
                    continue
                seen_files.add(one["file"])
                site_lines.append(one)
                if len(site_lines) >= 6:
                    break
            site = site_lines[0]
            first_file = str(site["file"])
            first_line = int(site["line"])
            importer_proof = []
            for one in site_lines:
                importer_proof += _proof(folder, str(one["file"]), int(one["line"]))
            part_name = top["part"] if top["part"] not in ("(top level)", "~Other files") else first_file.rsplit("/", 1)[-1]
            importer_node = _component_node(
                folder, "module", part_name, first_file,
                f"Imports {hub_name} from {hub_path}.",
                first_file, first_line, top["part"], importer_proof, role="importer")
            edges.append({"id": f"imports:{part_name}:{hub_name}", "a": importer_node["id"], "b": hub["id"],
                          "how": "imports", "says": "imports", "n": 1,
                          "proof": _proof(folder, first_file, first_line)})
        # The default drawing shows the hub, its first four capabilities and the nearest importer; "Show all"
        # opens a second sheet with every project base class in a wider layout.
        default_bases = base_nodes[:4]
        extra_count = max(0, len(base_nodes) - 4)
        full_nodes = ([importer_node] if importer_node else []) + [hub] + base_nodes
        observed_edges = _observed_edges(flows, full_nodes, edges)
        all_edges = edges + observed_edges
        label = "Agent core / Python" if "agent" in hub_name.lower() else f"{hub_name} core / Python"

        def emit(subset: List[Dict[str, Any]], gid: str, all_components: bool) -> Dict[str, Any]:
            # Each sheet owns its own copy of the nodes: laying out the wide sheet must not move the compact one.
            subset = copy.deepcopy(subset)
            hub_one = next(n for n in subset if n["id"] == hub["id"])
            imp_one = copy.deepcopy(importer_node) if importer_node is not None else None
            keep = {n["id"] for n in subset} | ({imp_one["id"]} if imp_one else set())
            kept_edges = copy.deepcopy([e for e in all_edges if e["a"] in keep and e["b"] in keep])
            nodes = ([imp_one] if imp_one else []) + subset
            layout = _layout_lens(nodes, hub_one, imp_one, subset)
            layout["frame"]["label"] = label
            graph = _finish_graph(folder, nodes, kept_edges, layout["frame"], label, hub=hub_one, boundary=label,
                                  hidden_count=extra_count, importer_count=len(importers),
                                  observed=bool(observed_edges), width=layout["w"], height=layout["h"])
            graph.update({"id": gid, "all_components": all_components, "extra_count": extra_count})
            return graph

        graphs = [emit([hub] + default_bases, "parts", False)]
        if extra_count:
            graphs.append(emit([hub] + base_nodes, "parts:all", True))
        return graphs
    return _module_components(folder, read, group, links, modules, flows or [])


def _observed_edges(flows: Optional[List[Dict[str, Any]]], nodes: List[Dict[str, Any]],
                    edges: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Calls a recorded run made between two drawn components, only when both ends are components here."""
    if not flows:
        return []
    known = {e["a"] for e in edges} | {e["b"] for e in edges}
    by_part: Dict[str, Dict[str, Any]] = {}
    for node in nodes:
        if node.get("part") and node["id"] in known:
            by_part.setdefault(node["part"], node)
    out: List[Dict[str, Any]] = []
    seen = set()
    for flow in flows:
        for step in flow.get("steps") or []:
            a, b = by_part.get(step.get("from")), by_part.get(step.get("to"))
            if a is None or b is None or a["id"] == b["id"] or (a["id"], b["id"]) in seen:
                continue
            seen.add((a["id"], b["id"]))
            proof = []
            for call in step.get("calls") or []:
                if isinstance(call, list) and len(call) == 4:
                    proof = [[call[2], call[3], str(call[0])]]
                    break
            out.append({"id": f"observed:{a['id']}:{b['id']}", "a": a["id"], "b": b["id"],
                        "how": "observed", "says": "calls", "n": 1, "proof": proof})
    return out


def _module_components(folder: str, read: reader_mod.MapRead, group: Any, links: List[Dict[str, Any]],
                       modules: Dict[str, Dict[str, Any]], flows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Fallback when no class composition exists: the source modules of the main application part."""
    from .service import _part_of_name
    parts = [p for p in group.parts if p.name not in ("(top level)", "~Tests", "~Documents", "~Other files", "~Other files")]
    counts: Dict[str, int] = {}
    for path in modules:
        part = _part_of_name(path, group) or ""
        counts[part] = counts.get(part, 0) + 1
    candidates = [p for p in parts if p.name in counts and not tech_mod._is_test_path(p.name)]
    if not candidates:
        placeholder = {"id": "parts", "kind": "components", "nodes": [], "edges": [], "frames": [],
                       "title": "Components", "w": 1080, "h": 480, "how": "lens", "hub": None,
                       "boundary": "", "hidden_count": 0, "importer_count": 0, "observed": False,
                       "all_components": False, "extra_count": 0}
        return [placeholder]
    boundary = max(candidates, key=lambda p: (counts.get(p.name, 0), 1 if p.name.lower() in ("core", "app", "src") else 0,
                                              -len(p.name), p.name))
    inside = [path for path in modules if _part_of_name(path, group) == boundary.name and
              not path.endswith("__init__.py")]
    inside.sort()
    if not inside:
        inside = [path for path in modules if _part_of_name(path, group) == boundary.name][:1]
    nodes: List[Dict[str, Any]] = []
    by_path: Dict[str, Dict[str, Any]] = {}
    for path in inside[:14]:
        info = modules[path]
        name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        line = 1
        text = reader_mod.text_in(read, path) or ""
        for number, row in enumerate(text.splitlines(), start=1):
            if re.match(r"\s*(?:async\s+)?(?:def|class)\s+\w+", row):
                line = number
                break
        doc = info.get("doc") or f"Source module in {path}."
        node = _component_node(folder, "module", name, path, doc, path, line, boundary.name,
                               _proof(folder, path, line))
        nodes.append(node)
        by_path[path] = node
    # imports between the modules inside the boundary
    edges: List[Dict[str, Any]] = []
    importers: Dict[str, List[Dict[str, Any]]] = {}
    for link in links:
        src, dst = link["from"]["file"], link.get("to")
        if dst in by_path:
            if src in by_path:
                edges.append({"id": f"imports:{src}->{dst}", "a": by_path[src]["id"], "b": by_path[dst]["id"],
                              "how": "imports", "says": "imports", "n": 1,
                              "proof": _proof(folder, src, int(link["from"]["line"]))})
            else:
                part = _part_of_name(src, group) or "~Other files"
                importers.setdefault(part, []).append({"file": src, "line": int(link["from"]["line"]), "to": dst})
    importer_node = None
    if importers:
        part = sorted(importers, key=lambda k: (-len(importers[k]), k))[0]
        first = sorted(importers[part], key=lambda one: (one["file"], one["line"]))[0]
        name = part if part not in ("(top level)", "~Other files") else first["file"].rsplit("/", 1)[-1]
        importer_node = _component_node(folder, "module", name, first["file"],
                                        f"Imports {first['to']}.", first["file"], first["line"], part,
                                        _proof(folder, first["file"], first["line"]), role="importer")
        target = by_path[first["to"]]
        edges.append({"id": f"imports:{name}:{target['name']}", "a": importer_node["id"], "b": target["id"],
                      "how": "imports", "says": "imports", "n": 1,
                      "proof": _proof(folder, first["file"], first["line"])})
    # pick the hub: the module with most import links inside (or the first)
    degree: Dict[str, int] = {n["id"]: 0 for n in nodes}
    for e in edges:
        if e["a"] in degree:
            degree[e["a"]] += 1
        if e["b"] in degree:
            degree[e["b"]] += 1
    hub = max(nodes, key=lambda n: (degree.get(n["id"], 0), n["name"]))
    others = [n for n in nodes if n is not hub]
    extra_count = max(0, len(others) - 4)
    default_others = others[:4]
    label = f"{boundary.name} / Python" if boundary.name else "Application core / Python"
    observed = _observed_edges(flows, ([importer_node] if importer_node else []) + [hub] + others, edges)
    all_edges = edges + observed

    def emit(subset: List[Dict[str, Any]], gid: str, all_components: bool) -> Dict[str, Any]:
        subset = copy.deepcopy(subset)
        hub_one = copy.deepcopy(hub)
        imp_one = copy.deepcopy(importer_node) if importer_node is not None else None
        keep = {hub_one["id"]} | {n["id"] for n in subset} | ({imp_one["id"]} if imp_one else set())
        kept_edges = copy.deepcopy([e for e in all_edges if e["a"] in keep and e["b"] in keep])
        boundary_nodes = [hub_one] + subset
        all_nodes = ([imp_one] if imp_one else []) + boundary_nodes
        layout = _layout_lens(all_nodes, hub_one, imp_one, boundary_nodes)
        layout["frame"]["label"] = label
        graph = _finish_graph(folder, all_nodes, kept_edges, layout["frame"], label, hub=hub_one, boundary=label,
                              hidden_count=extra_count, importer_count=len(importers), observed=bool(observed),
                              width=layout["w"], height=layout["h"])
        graph.update({"id": gid, "all_components": all_components, "extra_count": extra_count})
        return graph

    graphs = [emit(default_others, "parts", False)]
    if extra_count:
        graphs.append(emit(others, "parts:all", True))
    return graphs
