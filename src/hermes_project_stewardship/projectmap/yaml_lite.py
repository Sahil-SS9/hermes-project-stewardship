"""A small YAML reader for the manifests the map reads: GitHub workflows and Compose files.

It covers the subset those files use -- indentation-based mappings and lists, quoted and plain scalars,
inline lists, comments and literal/folded block scalars -- and nothing else. It never evaluates anything and
never resolves tags or aliases; anything it does not understand is kept as plain text. A file it cannot
read gives None rather than a guess.
"""
from __future__ import annotations

import re
from typing import Any, List, Optional, Tuple

_LINE = Tuple[int, str]  # indentation, content


def _strip_comment(text: str) -> str:
    """Remove a trailing YAML comment: a # at the start, or after whitespace, outside quotes."""
    quote = ""
    for index, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = ""
            continue
        if ch in "'\"":
            quote = ch
            continue
        if ch == "#" and (index == 0 or text[index - 1] in " \t"):
            return text[:index].rstrip()
    return text.rstrip()


def _scalar(text: str) -> Any:
    """One plain or quoted value, an inline list, an inline mapping, or the text itself."""
    value = text.strip()
    if not value:
        return ""
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_scalar(piece) for piece in _split_inline(inner)]
    if value.startswith("{") and value.endswith("}"):
        inner = value[1:-1].strip()
        if not inner:
            return {}
        out: dict = {}
        for piece in _split_inline(inner):
            pair = _key_value(piece)
            if pair is None:
                out[piece] = None
            else:
                out[pair[0]] = _scalar(pair[1])
        return out
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        body = value[1:-1]
        if value[0] == '"':
            body = body.replace('\\"', '"').replace("\\\\", "\\").replace("\\n", "\n")
        else:
            body = body.replace("''", "'")
        return body
    low = value.lower()
    if low in ("null", "~"):
        return None
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"-?\d+", value):
        try:
            return int(value)
        except ValueError:
            return value
    return value


def _split_inline(text: str) -> List[str]:
    """Split an inline list's items at the commas outside quotes."""
    out: List[str] = []
    current: List[str] = []
    quote = ""
    depth = 0
    for ch in text:
        if quote:
            current.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in "'\"":
            quote = ch
            current.append(ch)
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            out.append("".join(current).strip())
            current = []
            continue
        current.append(ch)
    if "".join(current).strip():
        out.append("".join(current).strip())
    return out


def _tokens(text: str) -> List[Tuple[int, str, str]]:
    """(indent, content, raw line) for every line that carries content; block scalar bodies stay raw."""
    lines: List[Tuple[int, str, str]] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = raw.lstrip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(stripped)
        lines.append((indent, stripped.rstrip(), raw))
    return lines


def _key_value(content: str) -> Optional[Tuple[str, str]]:
    """Split ``key: value`` at the first mapping colon outside quotes; None when the line is not a key."""
    quote = ""
    for index, ch in enumerate(content):
        if quote:
            if ch == quote:
                quote = ""
            continue
        if ch in "'\"":
            quote = ch
            continue
        if ch == ":" and (index + 1 == len(content) or content[index + 1] in " \t"):
            key = content[:index].strip()
            if len(key) >= 2 and key[0] == key[-1] and key[0] in "'\"":
                key = key[1:-1]
            return key, content[index + 1:].strip()
    return None


class _Reader:
    def __init__(self, text: str) -> None:
        self.lines = _tokens(text)
        self.at = 0

    def block(self, indent: int) -> Any:
        if self.at >= len(self.lines):
            return None
        first_indent, first_content, _ = self.lines[self.at]
        if first_indent < indent:
            return None
        if first_content.startswith("- ") or first_content == "-":
            return self.list_block(first_indent)
        return self.map_block(first_indent)

    def list_block(self, indent: int) -> List[Any]:
        out: List[Any] = []
        while self.at < len(self.lines):
            line_indent, content, _ = self.lines[self.at]
            if line_indent != indent or not (content.startswith("- ") or content == "-"):
                break
            rest = content[1:].strip()
            self.at += 1
            if not rest:
                out.append(self.block(indent + 1) if self.at < len(self.lines) and self.lines[self.at][0] > indent else None)
                continue
            if rest.startswith("{"):
                # An inline mapping on the list item, e.g. `- { os: linux, runner: small }`: not a key line.
                out.append(_scalar(_strip_comment(rest)))
                continue
            pair = _key_value(rest)
            if pair is not None:
                key, value = pair
                item: dict = {}
                if value in ("|", "|-", "|+", ">", ">-", ">+", "|2", ">2"):
                    item[key] = self.block_scalar(indent, value)
                elif value == "":
                    nxt = self.lines[self.at][0] if self.at < len(self.lines) else -1
                    item[key] = self.block(nxt) if nxt > indent else None
                else:
                    item[key] = _scalar(_strip_comment(value))
                # The rest of this list item's own mapping keys sit at the next line's indent.
                if self.at < len(self.lines) and self.lines[self.at][0] > indent:
                    more_indent = self.lines[self.at][0]
                    extra = self.map_block(more_indent)
                    if isinstance(extra, dict):
                        item.update(extra)
                out.append(item)
                continue
            out.append(_scalar(_strip_comment(rest)))
        return out

    def map_block(self, indent: int) -> Any:
        out: dict = {}
        while self.at < len(self.lines):
            line_indent, content, _ = self.lines[self.at]
            if line_indent < indent:
                break
            if line_indent > indent:
                # A deeper line that no key claimed: skip it rather than misread it as a sibling.
                self.at += 1
                continue
            if content.startswith("- ") or content == "-":
                break
            pair = _key_value(content)
            if pair is None:
                self.at += 1
                continue
            key, value = pair
            self.at += 1
            if value in ("|", "|-", "|+", ">", ">-", ">+", "|2", ">2"):
                out[key] = self.block_scalar(indent, value)
            elif value == "":
                if self.at < len(self.lines) and self.lines[self.at][0] > indent:
                    out[key] = self.block(self.lines[self.at][0])
                else:
                    out[key] = None
            else:
                out[key] = _scalar(_strip_comment(value))
        return out

    def block_scalar(self, parent_indent: int, style: str) -> str:
        """A literal (|) or folded (>) block: all following lines more indented than its key."""
        rows: List[str] = []
        base: Optional[int] = None
        while self.at < len(self.lines):
            indent, _, raw = self.lines[self.at]
            if indent <= parent_indent:
                break
            if base is None:
                base = indent
            rows.append(raw[base:] if len(raw) >= base else raw.lstrip(" "))
            self.at += 1
        if style.startswith(">"):
            return " ".join(row.strip() for row in rows if row.strip())
        return "\n".join(rows)


def parse(text: str) -> Any:
    """Read one YAML document into Python values; an unreadable document gives None."""
    try:
        reader = _Reader(text)
        if not reader.lines:
            return None
        return reader.block(reader.lines[0][0])
    except Exception:  # noqa: BLE001 -- a manifest the small reader cannot follow is simply not read
        return None
