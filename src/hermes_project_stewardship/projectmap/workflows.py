"""GitHub Actions workflows, read into jobs, needs and triggers for the Pipeline drawing.

The workflow files are read with the small YAML reader (never run, never sent anywhere). Every job keeps
the file and line that declare it; matrix jobs are expanded into their parallel branches; a job's steps
stay inside the job. Release-only jobs are kept apart from the main publishing path so pull-request and
release distinctions stay visible.
"""
from __future__ import annotations

import itertools
import re
from typing import Any, Dict, List, Tuple

from . import yaml_lite
from . import reader as reader_mod

_EVENT_WORDS = {
    "push": "every push", "pull_request": "every pull request", "pull_request_target": "every pull request",
    "workflow_dispatch": "by hand", "workflow_call": "when another workflow calls it",
    "schedule": "on a timer", "release": "every release", "workflow_run": "when another workflow finishes",
}


def _line_of(text: str, needle: str) -> int:
    for number, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return number
    return 1


def _job_line(text: str, job_id: str) -> int:
    """The line that declares a job: two spaces in, the id, a colon. Never a comment that mentions it."""
    match = re.search(r"^  " + re.escape(job_id) + r":[ \t]*(?:#.*)?$", text, re.MULTILINE)
    if match:
        return text[:match.start()].count("\n") + 1
    return _line_of(text, str(job_id) + ":")


def _starts(on: Any) -> List[str]:
    """Plain words for the workflow's ``on:`` triggers."""
    if on is None:
        return []
    if isinstance(on, str):
        return [_EVENT_WORDS.get(on, on)]
    if isinstance(on, list):
        return [_EVENT_WORDS.get(str(one), str(one)) for one in on]
    if not isinstance(on, dict):
        return [str(on)]
    out: List[str] = []
    for event, value in on.items():
        words = _EVENT_WORDS.get(str(event), str(event))
        if isinstance(value, dict):
            branches = value.get("branches")
            if isinstance(branches, list) and branches:
                words += " to " + ", ".join(str(b) for b in branches)
            tags = value.get("tags")
            if isinstance(tags, list) and tags:
                words += " on tag " + ", ".join(str(t) for t in tags)
            paths = value.get("paths")
            if isinstance(paths, list) and paths:
                words += " when " + ", ".join(str(p) for p in paths[:3])
        out.append(words)
    return out


def _steps(job: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for step in job.get("steps") or []:
        if not isinstance(step, dict):
            continue
        name = step.get("name")
        if name:
            out.append(str(name)[:120])
            continue
        uses = step.get("uses")
        if uses:
            out.append(str(uses).split("@")[0].split("/")[-1][:80])
            continue
        run = step.get("run")
        if run:
            first = str(run).strip().split("\n")[0][:80]
            if first:
                out.append(first)
    return out


def _needs(job: Dict[str, Any]) -> List[str]:
    needs = job.get("needs")
    if not needs:
        return []
    if isinstance(needs, str):
        return [needs]
    if isinstance(needs, list):
        return [str(one) for one in needs if isinstance(one, (str, int))]


def _matrix(job: Dict[str, Any]) -> Tuple[Dict[str, List[Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """A matrix job's axes, its ``include:`` entries and its ``exclude:`` entries, as written."""
    strategy = job.get("strategy")
    if not isinstance(strategy, dict):
        return {}, [], []
    matrix = strategy.get("matrix")
    if not isinstance(matrix, dict):
        return {}, [], []
    axes: Dict[str, List[Any]] = {}
    include: List[Dict[str, Any]] = []
    exclude: List[Dict[str, Any]] = []
    for key, value in matrix.items():
        if key == "include" and isinstance(value, list):
            include = [one for one in value if isinstance(one, dict)]
        elif key == "exclude" and isinstance(value, list):
            exclude = [one for one in value if isinstance(one, dict)]
        elif isinstance(value, list):
            axes[str(key)] = list(value)
        elif isinstance(value, str):
            axes[str(key)] = [value]
    return axes, include, exclude


def _condition_tree(condition: str):
    """A job's condition read as and / or / not over its comparisons; ValueError when it cannot be read.

    Only what decides whether the main branch is *required* is recognised: ``github.ref ==
    'refs/heads/main'`` (and its inequality as a negation) and ``github.event_name == 'push'``. Every
    other comparison, call or word is left free. No Actions interpreter: anything else stays unknown.
    """
    text = str(condition or "").strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2].strip()
    tokens: List[Tuple[str, str]] = []
    at, end = 0, len(text)
    while at < end:
        ch = text[at]
        if ch.isspace():
            at += 1
            continue
        if text.startswith(("&&", "||", "==", "!="), at):
            tokens.append(("op", text[at:at + 2]))
            at += 2
            continue
        if ch in "()!":
            tokens.append(("op", ch))
            at += 1
            continue
        if ch in "'\"":
            close = at + 1
            while close < end and text[close] != ch:
                close += 1
            if close >= end:
                raise ValueError("unclosed string")
            tokens.append(("str", text[at + 1:close]))
            at = close + 1
            continue
        match = re.match(r"[A-Za-z_][\w.-]*", text[at:])
        if not match:
            raise ValueError("unreadable condition")
        word = match.group(0)
        stop = at + len(word)
        if stop < end and text[stop] == "(":
            depth, close = 0, stop
            while close < end:
                if text[close] == "(":
                    depth += 1
                elif text[close] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                close += 1
            if close >= end:
                raise ValueError("unclosed call")
            tokens.append(("word", text[at:close + 1]))
            at = close + 1
        else:
            tokens.append(("word", word))
            at = stop
    if not tokens:
        raise ValueError("empty condition")
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else None

    def take():
        nonlocal pos
        token = tokens[pos]
        pos += 1
        return token

    def operand():
        token = peek()
        if token is None:
            raise ValueError("missing word")
        if token[0] == "str":
            take()
            return ("str", token[1])
        if token[0] == "word":
            take()
            return ("id", token[1])
        raise ValueError("unexpected word")

    def compared():
        left = operand()
        token = peek()
        if token and token[0] == "op" and token[1] in ("==", "!="):
            op = take()[1]
            right = operand()
            for one, other in ((left, right), (right, left)):
                if one == ("id", "github.ref") and other == ("str", "refs/heads/main"):
                    node = ("refmain",)
                    return node if op == "==" else ("not", node)
                if one == ("id", "github.event_name") and other == ("str", "push"):
                    node = ("push",)
                    return node if op == "==" else ("not", node)
            return ("free",)
        return ("free",)

    def primary():
        token = peek()
        if token == ("op", "("):
            take()
            node = either()
            if peek() != ("op", ")"):
                raise ValueError("unclosed group")
            take()
            return node
        return compared()

    def unary():
        if peek() == ("op", "!"):
            take()
            return ("not", unary())
        return primary()

    def conjunction():
        node = unary()
        while peek() == ("op", "&&"):
            take()
            node = ("and", node, unary())
        return node

    def either():
        node = conjunction()
        while peek() == ("op", "||"):
            take()
            node = ("or", node, conjunction())
        return node

    tree = either()
    if pos != len(tokens):
        raise ValueError("trailing words")
    return tree


def _truths(node, fixed: Dict[str, bool]):
    """The values a condition can take when some recognised atoms are fixed; the rest are free."""
    kind = node[0]
    if kind in ("refmain", "push"):
        return {fixed[kind]} if kind in fixed else {True, False}
    if kind == "free":
        return {True, False}
    if kind == "not":
        return {not value for value in _truths(node[1], fixed)}
    if kind == "and":
        left, right = _truths(node[1], fixed), _truths(node[2], fixed)
        return ({True} if True in left and True in right else set()) | ({False} if False in left or False in right else set())
    if kind == "or":
        left, right = _truths(node[1], fixed), _truths(node[2], fixed)
        return ({True} if True in left or True in right else set()) | ({False} if False in left and False in right else set())
    raise ValueError("unknown condition node")


def _path_of(condition: str) -> str:
    """How broadly a job runs, read from its own condition: the release phase, a push to the main branch
    (both required), the main branch alone (required), a pull request only (or never), or every run.

    "Requires the main branch" is decided from the whole condition: an inequality that excludes main, a
    choice that also allows another event, or a different branch called main-fix does not require it.
    What cannot be read, or is not a comparison this knows, stays "any" with the source kept.
    """
    low = str(condition or "").lower()
    if "release-phase" in low or "phase == 'publish'" in low or 'phase == "publish"' in low:
        return "release"
    try:
        tree = _condition_tree(condition)
    except ValueError:
        tree = None
    if tree is not None:
        # The main branch is required only when the condition cannot hold with it false.
        if True not in _truths(tree, {"refmain": False}):
            return "main" if True not in _truths(tree, {"push": False}) else "main_ref"
    if "||" in low:
        return "any"  # a choice between conditions is not one event class
    if "event_name == 'pull_request'" in low or 'event_name == "pull_request"' in low:
        return "pr"
    if "event_name != 'pull_request'" in low or 'event_name != "pull_request"' in low:
        return "not_pr"
    return "any"


def _pretty(value: Any) -> str:
    text = str(value)
    if any(ch.isdigit() for ch in text) or text.lower() in ("amd64", "arm64", "x64", "x86", "ios"):
        return text.upper()
    return text[:1].upper() + text[1:]


# How GitHub Actions would run a job's matrix is worked out before anything is drawn: the axes product
# is counted, never built past MAX_MATRIX_PRODUCT, and a job is drawn as its branches only up to
# MAX_MATRIX_LEGS. What the job keeps in its facts is capped at LIST_KEEP entries; the counts are exact.
# The plan kept on the job holds at most MAX_MATRIX_PRODUCT combinations: a larger matrix still has its
# exact count, but no list of combinations (bounded "large").
MAX_MATRIX_LEGS = 6
MAX_MATRIX_PRODUCT = 64
LIST_KEEP = 24
_LABEL_KEYS = ("name", "cell", "variant", "language", "arch", "os", "target", "producer", "runner")


def _entries(value: Any) -> List[Dict[str, Any]]:
    """The dictionaries in an include/exclude list, whatever else was written there."""
    return [one for one in value if isinstance(one, dict)] if isinstance(value, list) else []


def _plan(axes: Dict[str, List[str]], include: List[Dict[str, str]],
          exclude: List[Dict[str, str]]) -> Dict[str, Any]:
    """GitHub Actions' own matrix rules, worked out before any list is cut down for storage or drawing.

    The axes make one combination each; an ``exclude`` removes the combinations it matches; an
    ``include`` then adds its extra keys to every combination it matches and becomes a combination of
    its own when it matches none. Exclusions come first, as GitHub runs them, so an include entry can
    add back a combination an exclude removed. A dynamic value (${{ }}) or an axes product past
    MAX_MATRIX_PRODUCT is counted only, never built; when the count cannot be known it is None. The
    count stays exact, but no more than MAX_MATRIX_PRODUCT combinations are ever kept: a larger matrix
    (include-only lists and unmatched include rows included) comes back with combos None.
    """
    if any("${" in x for values in axes.values() for x in values) or any("${" in v for one in include for v in one.values()):
        return {"count": None, "combos": None, "keys": [], "bounded": "dynamic"}
    keys = list(axes)
    product = 1
    for key in keys:
        product *= len(axes[key])
    if keys and product > MAX_MATRIX_PRODUCT:
        return {"count": product if not include and not exclude else None, "combos": None, "keys": keys,
                "bounded": "large"}
    combos: List[Dict[str, str]] = []
    if keys:
        combos = [dict(zip(keys, values)) for values in itertools.product(*[axes[key] for key in keys])]
    if exclude and combos:
        combos = [one for one in combos
                  if not any(all(one.get(k) == v for k, v in ex.items()) for ex in exclude)]
    extra: List[Dict[str, str]] = []
    legs = len(combos)
    for entry in include:
        # An include entry joins the combinations it matches; otherwise it is a leg of its own.
        matched = [one for one in combos
                   if all(one.get(k) == v for k, v in entry.items() if k in axes)] if combos else []
        if matched:
            for one in matched:
                one.update(entry)
        else:
            legs += 1
            if len(combos) + len(extra) < MAX_MATRIX_PRODUCT:
                extra.append(dict(entry))
    if legs > MAX_MATRIX_PRODUCT:
        # Counted exactly, but no list kept: materialised combinations never pass the stated limit.
        return {"count": legs, "combos": None, "keys": keys, "bounded": "large"}
    combos = combos + extra
    return {"count": len(combos), "combos": combos, "keys": keys, "bounded": ""}


def matrix_plan(job: Dict[str, Any]) -> Dict[str, Any]:
    """The legs GitHub Actions would run for this job's matrix: counted and listed within bounds.

    A plan worked out when the workflow was read (``job["plan"]``) was made from the whole include and
    exclude list, before the rows the facts keep were cut down; it is used as it stands.
    """
    stored = job.get("plan")
    if isinstance(stored, dict) and "count" in stored and "combos" in stored and "keys" in stored:
        return stored
    matrix = job.get("matrix")
    raw: Dict[str, Any] = matrix if isinstance(matrix, dict) else {}
    axes = {str(k): [str(x) for x in v] for k, v in raw.items() if isinstance(v, list) and v}
    include = [{str(k): str(v) for k, v in one.items()} for one in _entries(job.get("include"))]
    exclude = [{str(k): str(v) for k, v in one.items()} for one in _entries(job.get("exclude"))]
    return _plan(axes, include, exclude)


def _nice(value: Any) -> str:
    """A short name for an included leg: keep the writing as it is (Linux-x64), upper only the short codes."""
    text = str(value).strip().lstrip("-")
    if text.lower() in ("amd64", "arm64", "x64", "x86", "ios"):
        return text.upper()
    return text[:1].upper() + text[1:]


def _combo_label(combo: Dict[str, str]) -> Tuple[str, str]:
    """A short human label for a combination an include made: the first name-like value, else a value."""
    for key in _LABEL_KEYS:
        value = combo.get(key)
        if isinstance(value, str) and value.strip() and "\n" not in value:
            return key, _nice(value)
    for value in combo.values():
        if isinstance(value, str) and value.strip() and "\n" not in value:
            return "", _nice(value)
    return "", ""


def _short_label(text: str) -> str:
    return text if len(text) <= 24 else text[:23] + "…"


def _middle_label(text: str, limit: int = 24) -> str:
    """A long label cut in its middle so both ends stay: two long values part where they differ."""
    if len(text) <= limit:
        return text
    room = limit - 1
    head = room // 2
    tail = room - head
    return text[:head].rstrip() + "…" + text[-tail:].lstrip()


def expand_job(job: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The branches a job's matrix asks for: one node per combination GitHub would run, or the job alone.

    A branch's identity is its place in the job's legs (``job::0``, ``job::1``), never its shortened
    label; the labels themselves are kept apart, by a short differing value or, failing that, by keeping
    both ends of a long one. A count that cannot be known is None, not zero.
    """
    plan = matrix_plan(job)
    count, combos, keys = plan["count"], plan["combos"], plan["keys"]
    alone = {"id": job["id"], "label": job.get("name") or job["id"], "across": [], "parts": {}}
    if count is None:
        return [{**alone, "legs": None}]
    if combos is None or count < 2 or count > MAX_MATRIX_LEGS:
        return [{**alone, "legs": count}]
    labels: List[str] = []
    raw: List[str] = []
    for combo in combos:
        if keys and all(k in combo for k in keys):
            text = " · ".join(_pretty(combo[k]) for k in reversed(keys))
        else:
            text = _combo_label(combo)[1]
        raw.append(text)
        labels.append(_short_label(text))
    if len(set(labels)) < len(labels):
        # Two combinations share a word (two Rust scans, say): add the next short value that tells them apart.
        for at, combo in enumerate(combos):
            if labels.count(labels[at]) < 2:
                continue
            peers = [combos[j] for j in range(len(combos)) if j != at and labels[j] == labels[at]]
            for key, value in combo.items():
                if not isinstance(value, str) or not value.strip() or "\n" in value or len(value) > 20:
                    continue
                if _nice(value) == labels[at]:
                    continue
                if all(peer.get(key) != value for peer in peers):
                    labels[at] = _short_label(f"{labels[at]} · {_nice(value)}")
                    break
    if len(set(labels)) < len(labels):
        # Still shared (two long values cut at the same point): keep both ends of the full label visible.
        shared = {label for label in labels if labels.count(label) > 1}
        for at, label in enumerate(labels):
            if label in shared and raw[at]:
                labels[at] = _middle_label(raw[at])
    used: set = set()
    for at, label in enumerate(labels):
        if label in used:
            number = 2
            while f"{label} · {number}" in used or f"{label} · {number}" in labels:
                number += 1
            labels[at] = f"{label} · {number}"
        used.add(labels[at])
    out: List[Dict[str, Any]] = []
    for at, (combo, label) in enumerate(zip(combos, labels)):
        if keys and all(k in combo for k in keys):
            across = [str(combo[k]) for k in reversed(keys)]
        else:
            across = [str(v) for v in combo.values()]
        out.append({"id": f"{job['id']}::{at}", "label": label, "across": across, "parts": dict(combo)})
    return out


def workflow_facts(folder: str, read: reader_mod.MapRead) -> List[Dict[str, Any]]:
    """Every GitHub workflow file in the project, as plain facts: triggers, jobs, needs, matrix, steps."""
    out: List[Dict[str, Any]] = []
    for opened in read.files:
        path = opened.path
        if not path.startswith(".github/workflows/") or not path.endswith((".yml", ".yaml")):
            continue
        text = reader_mod.text_in(read, path)
        if text is None:
            continue
        doc = yaml_lite.parse(text)
        if not isinstance(doc, dict):
            continue
        jobs_raw = doc.get("jobs")
        if not isinstance(jobs_raw, dict) or not jobs_raw:
            continue
        jobs: List[Dict[str, Any]] = []
        for job_id, job in jobs_raw.items():
            if not isinstance(job, dict):
                continue
            axes, include, exclude = _matrix(job)
            condition = str(job.get("if") or "")
            matrix_words = {k: [str(x) for x in v] for k, v in axes.items()}
            # The plan is worked out from the whole include and exclude list before the rows the facts
            # keep are cut down to LIST_KEEP: a 25-row include list still counts as 25 legs.
            strategy = job.get("strategy") if isinstance(job.get("strategy"), dict) else {}
            whole = strategy.get("matrix")
            if isinstance(whole, str) and "${" in whole:
                plan: Dict[str, Any] = {"count": None, "combos": None, "keys": [], "bounded": "dynamic"}
            else:
                plan = _plan(matrix_words,
                             [{str(k): str(v) for k, v in one.items()} for one in include],
                             [{str(k): str(v) for k, v in one.items()} for one in exclude])
            jobs.append({
                "id": str(job_id), "name": str(job.get("name") or job_id),
                "needs": _needs(job), "runs": "" if "${" in str(job.get("runs-on") or "") else str(job.get("runs-on") or ""),
                "steps": _steps(job), "if": condition[:300], "path": _path_of(condition),
                "matrix": matrix_words, "plan": plan,
                "include": include[:LIST_KEEP], "include_count": len(include),
                "exclude": exclude[:LIST_KEEP], "exclude_count": len(exclude),
                "line": _job_line(text, str(job_id)),
            })
        out.append({"file": path, "name": str(doc.get("name") or path.rsplit("/", 1)[-1]),
                    "starts": _starts(doc.get("on") if "on" in doc else doc.get(True)), "jobs": jobs})
    return out
