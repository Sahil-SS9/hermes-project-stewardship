"""Which part of the project each file belongs to.

Two ways, in this order:

1. A grouping file the project itself keeps, at the top of its folder, named ``.project-map.json``. It names the
   parts and says which of the project's own folders each one covers. It is used only when every name and every
   path in it checks out and every file the reader saw is covered exactly once; anything else and the whole file
   is set aside, with the reason kept, and the map says the grouping file was not used.
2. Otherwise the parts are the project's own top-level folders, decided by the shape of the folder and named
   after them. The same folder always gives the same parts. No name is invented and no project is assumed.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional

GROUPING_FILE = ".project-map.json"
MAX_PARTS = 60
MAX_NAME = 60
MAX_PATHS_PER_PART = 200
_NAME_BAD = re.compile(r"[\x00-\x1f\x7f]")  # control characters never go into a part's name


@dataclass
class Part:
    """One part of the project: a name, the folders it covers, and the files inside them."""

    name: str
    paths: List[str] = field(default_factory=list)  # project-relative folders or files this part covers
    files: List[str] = field(default_factory=list)  # the files that landed in it, filled in later
    source: str = "determined"  # "named" from the grouping file, or "determined" from the folder's shape

    def as_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "paths": list(self.paths), "files": list(self.files), "source": self.source}


@dataclass
class Grouping:
    """The parts of one project, and whether the project's own grouping file was used."""

    parts: List[Part] = field(default_factory=list)
    used_file: bool = False
    file_reason: Optional[str] = None  # why the grouping file was set aside, when it was
    top: str = ""  # the folder the parts were grouped under: "" is the project's own top

    def part(self, name: str) -> Optional[Part]:
        for one in self.parts:
            if one.name == name:
                return one
        return None


def _group_base(root: Path) -> Path:
    """The folder the parts hang off: a single package under src/ when there is one, else src/ when it has
    folders, else the project's own top."""
    src = root / "src"
    if src.is_dir():
        try:
            kids = sorted(d for d in src.iterdir() if d.is_dir() and not d.name.startswith("."))
        except OSError:
            kids = []
        if len(kids) == 1 and (kids[0] / "__init__.py").is_file():
            return kids[0]
        if kids:
            return src
    return root


def _part_of(rel: str, base_rel: str) -> str:
    """The part a file belongs to, decided by the shape of the folder. ``rel`` is the file's path from the
    project's top; ``base_rel`` is the grouping folder's path from the top, "" when the top is the base."""
    parts = PurePosixPath(rel).parts
    if base_rel:
        prefix = base_rel + "/"
        if rel.startswith(prefix):
            rest = rel[len(prefix):]
            segs = PurePosixPath(rest).parts
            return segs[0] if len(segs) > 1 else PurePosixPath(base_rel).name
    return parts[0] if len(parts) > 1 else "(top level)"


def determine(root: str | Path, files: List[str]) -> Grouping:
    """The parts decided by the shape of the folder: the same folder always gives the same parts."""
    place = Path(root)
    base = _group_base(place)
    base_rel = "" if base == place else base.relative_to(place).as_posix()
    groups: Dict[str, List[str]] = {}
    order: List[str] = []
    for rel in sorted(files):
        name = _part_of(rel, base_rel)
        if name not in groups:
            groups[name] = []
            order.append(name)
        groups[name].append(rel)
    base_name = PurePosixPath(base_rel).name if base_rel else ""
    parts: List[Part] = []
    for name in order:
        files_in_group = groups[name]
        if name == "(top level)":
            part_paths: List[str] = []
        elif base_rel and name == base_name:
            # the files sit directly in the grouping folder: a prefix here would cover its subfolders too
            part_paths = []
        elif base_rel and all(one.startswith(base_rel + "/") for one in files_in_group):
            part_paths = [f"{base_rel}/{name}"]
        else:
            # a part off the project's top names its own folder
            part_paths = [name]
        parts.append(Part(name=name, paths=part_paths, files=files_in_group, source="determined"))
    return Grouping(parts=parts, top=base_rel)


def _valid_name(name: Any) -> bool:
    return isinstance(name, str) and 0 < len(name) <= MAX_NAME and not _NAME_BAD.search(name)


def _valid_paths(paths: Any) -> bool:
    return (isinstance(paths, list) and 0 < len(paths) <= MAX_PATHS_PER_PART
            and all(isinstance(p, str) and p and not p.startswith("/") and ".." not in PurePosixPath(p).parts
                    for p in paths))


def load(root: str | Path, files: List[str]) -> Grouping:
    """The grouping file when it checks out entirely, otherwise the parts the folder's shape decides.

    The file is used only when every name is plain, every path is the project's own and exists, no file is
    covered twice, and every file the reader saw is covered. Anything else and the file is set aside with the
    reason kept; the map shows the determined parts and says the file was not used.
    """
    place = Path(root)
    fallback = determine(place, files)
    candidate = place / GROUPING_FILE
    if not candidate.is_file():
        return fallback
    try:
        data = json.loads(candidate.read_text("utf-8", "replace"))
    except (OSError, ValueError, RecursionError):
        fallback.file_reason = "the grouping file is not readable JSON, so it was set aside"
        return fallback
    if not isinstance(data, dict) or not isinstance(data.get("parts"), list):
        fallback.file_reason = "the grouping file has no list of parts, so it was set aside"
        return fallback
    raw = data["parts"]
    if len(raw) > MAX_PARTS:
        fallback.file_reason = f"the grouping file names more than {MAX_PARTS} parts, so it was set aside"
        return fallback
    parts: List[Part] = []
    seen_names: Dict[str, str] = {}
    covered: Dict[str, str] = {}
    for entry in raw:
        if not isinstance(entry, dict) or not _valid_name(entry.get("name")) or not _valid_paths(entry.get("paths")):
            fallback.file_reason = "the grouping file has a part whose name or paths do not check out, so it was set aside"
            return fallback
        name = entry["name"]
        folded = name.casefold()
        if folded in seen_names:
            fallback.file_reason = f"the grouping file names two parts “{name}” and “{seen_names[folded]}” the same, so it was set aside"
            return fallback
        seen_names[folded] = name
        paths: List[str] = []
        for item in entry["paths"]:
            clean = item.strip("/")
            target = place / clean
            if not target.exists():
                fallback.file_reason = f"the grouping file points at “{item}”, which is not in the project, so it was set aside"
                return fallback
            paths.append(clean)
        parts.append(Part(name=name, paths=paths, source="named"))
    # Every file the reader saw must be covered exactly once.
    file_set = set(files)
    for part in parts:
        for rel in sorted(file_set):
            for covered_path in part.paths:
                if rel == covered_path or rel.startswith(covered_path + "/"):
                    if rel in covered:
                        other = covered[rel]
                        fallback.file_reason = f"the grouping file puts “{rel}” in both “{other}” and “{part.name}”, so it was set aside"
                        return fallback
                    covered[rel] = part.name
    missing = sorted(file_set - set(covered))
    if missing:
        shown = ", ".join(missing[:3]) + ("…" if len(missing) > 3 else "")
        fallback.file_reason = f"the grouping file does not cover {shown}, so it was set aside"
        return fallback
    for part in parts:
        part.files = sorted(rel for rel in covered if _in_part(rel, part))
    return Grouping(parts=parts, used_file=True, top="")


def _in_part(rel: str, part: Part) -> bool:
    return any(rel == p or rel.startswith(p + "/") for p in part.paths)