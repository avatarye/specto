"""``code`` view (ADR 0035): one source or plain-text file of its collection, read-only, in
Monaco: syntax highlighting, line numbers, folding, find, the minimap, go to line and a
word wrap toggle. Ports per ADR 0014: ``data`` (the collection its intaker resolved) and
``selection`` in, ``selection`` out.

The host is the ``json`` host's (stepping, the shown item, drag out) with what Monaco
cannot know: the file's language (``code_lang.language_for``), its encoding and line
endings sniffed from its first bytes (the page decodes the bytes with that encoding), its
line count, and how much of it the page loads. A file over ``MAX_SHOWN_BYTES`` shows its
first ``MAX_SHOWN_BYTES`` (the items host's ``?range=``) and says so. A file whose part
role the items host cannot serve (no extension: a ``Dockerfile``) comes inline, read
here under the same cap. A file with a NUL byte and no UTF-16 mark is refused as binary.

Selection keys are ``<item key>#L<a>-L<b>`` (``#L<a>`` for one line, ``code_lang``):
lines the user selects go out (the page's ``select {from, to}``; a caret alone sends
null and nothing goes out); a selection set from outside shows its item and selects and
reveals its lines, and is not republished. The agent points at lines with
``params.lines`` (``"120-140"`` or ``"120"``) in the canvas document, the same reveal.
``params.wrap`` and ``params.minimap`` are written by the page's footer. Nothing is
ever written to the file: there is no save path.
"""

from __future__ import annotations

import contextlib
import os
import re
from pathlib import Path
from typing import Any

from specto_core.errors import SpectoError
from specto_core.kinds import PluginManifest, ViewCost, ViewManifest
from specto_core.links import Selection

from ..hosts.base import SimpleFactory
from ..web.scheme import item_url
from .code_lang import SNIFF_BYTES, count_lines, language_for, line_key, parse_line_key, sniff
from .json_view import JsonViewHost, selected_key

#: what the page loads of a file at most (Monaco keeps it all in memory; past ~20 MB it
#: drops tokenizing and folding anyway): a larger file shows its head
MAX_SHOWN_BYTES = 16 * 1024 * 1024
#: files larger than this are not counted for lines (the count reads the whole file)
MAX_COUNTED_BYTES = 512 * 1024 * 1024
_ROLE_SERVED_RE = re.compile(r"^\.[a-z0-9_-]{1,32}$")
_LINES_RE = re.compile(r"^\s*L?([1-9]\d*)(?:\s*-\s*L?([1-9]\d*))?\s*$")

CODE_MANIFEST = ViewManifest(
    type="code",
    label="Code",
    host="web",
    doc="One source or plain-text file, read-only, in Monaco. Selected lines go out as "
    "<item key>#L<a>-L<b>; one coming in selects them; params.lines points the user at "
    "lines.",
    guide="Any language Monaco knows plus GLSL/HLSL/WGSL, USDA, Dockerfile, Makefile/CMake "
    "and logs; the picked item of its collection (or the first), stepping through the "
    "rest. snap reports the file, language, encoding, line endings, line count, visible "
    "lines and selection; nothing is written to the file. Ctrl+F finds, Ctrl+G goes to "
    "a line (Cmd on macOS); the footer folds all, shows or hides the minimap and wraps "
    "long lines. PageUp / PageDown scroll; Alt+PageUp / Alt+PageDown step through the "
    "collection. A file over 16 MB shows its first 16 MB and says so.",
    accepts=["code", "text"],
    cost=ViewCost(web_views=1),
    defaults={"wrap": False, "minimap": True},
    state_schema={
        "type": "object",
        "properties": {
            "wrap": {"type": "boolean", "default": False, "description": "Wrap long lines."},
            "minimap": {
                "type": "boolean",
                "default": True,
                "description": "Show the minimap.",
            },
            "lines": {
                "type": "string",
                "pattern": r"^\s*L?[1-9]\d*(\s*-\s*L?[1-9]\d*)?\s*$",
                "description": "Lines to select and show, '120-140' or '120' (1-based).",
            },
        },
        "additionalProperties": True,
    },
    example={
        "view": {"type": "code", "label": "main.py · src", "params": {"lines": "40-52"}},
    },
)
CODE_PLUGIN = PluginManifest(name="app-code", version="0.1.0", views=[CODE_MANIFEST])


def parse_lines_param(value: Any) -> tuple[int, int] | None:
    """``(120, 140)`` for ``"120-140"`` (or ``"L120-L140"``), ``(120, 120)`` for ``"120"``
    or ``120``; None for anything else."""
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value, value
    m = _LINES_RE.match(value) if isinstance(value, str) else None
    if m is None:
        return None
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    return min(a, b), max(a, b)


#: ``source_facts`` by (path, mtime_ns, size): a file is read and counted once until it
#: changes (a selection in or a page reload shows the same file again)
_FACTS: dict[tuple[str, int, int], dict[str, Any]] = {}
_FACTS_MAX = 64


def source_facts(path: str) -> dict[str, Any]:
    st = os.stat(path)
    cache_key = (path, st.st_mtime_ns, st.st_size)
    hit = _FACTS.get(cache_key)
    if hit is None:
        hit = _read_facts(path, st)
        if len(_FACTS) >= _FACTS_MAX:
            _FACTS.pop(next(iter(_FACTS)))
        _FACTS[cache_key] = hit
    return dict(hit)


def _read_facts(path: str, st: os.stat_result) -> dict[str, Any]:
    """What the page and ``snap`` need of the file at ``path``: ``language``,
    ``encoding``, ``bom``, ``eol``, ``binary``, ``bytes``, ``lines`` (None for a UTF-16
    or very large file) and ``truncated`` (``{shown_bytes, total_bytes}`` past
    ``MAX_SHOWN_BYTES``, else None)."""
    size = st.st_size
    with open(path, "rb") as f:
        head = f.read(SNIFF_BYTES)
    facts: dict[str, Any] = dict(sniff(head))
    first = head.split(b"\n", 1)[0][:200].decode("utf-8", errors="replace")
    facts["language"] = language_for(path, first_line=first)
    facts["bytes"] = size
    facts["stamp"] = f"{st.st_mtime_ns}:{size}"  # the page refetches a file that changed
    single_byte_newlines = not str(facts["encoding"]).startswith("utf-16")
    facts["lines"] = (
        count_lines(path, facts["eol"])
        if single_byte_newlines and size <= MAX_COUNTED_BYTES and not facts["binary"]
        else None
    )
    facts["truncated"] = (
        {"shown_bytes": MAX_SHOWN_BYTES, "total_bytes": size} if size > MAX_SHOWN_BYTES else None
    )
    return facts


class CodeViewHost(JsonViewHost):
    page = "code/index.html"
    content_port = None

    def __init__(self, ctx: Any, view_id: str, manifest: ViewManifest) -> None:
        super().__init__(ctx, view_id, manifest)
        self.facts: dict[str, Any] = {}
        self.selected: tuple[int, int] | None = None  # the lines selected, user or outside
        self._reveal: tuple[int, int] | None = None  # lines a selection in asked for
        self._lines_param = parse_lines_param(self._param("lines"))
        #: the lines param applies to the first file shown after it was set, not to
        #: every file picked later (False once used)
        self._lines_pending = self._lines_param is not None
        self._asked: str | None = None  # a binary file the page was last told about

    def _param(self, name: str) -> Any:
        try:
            return self.params.get(name)
        except SpectoError:  # the view left the document
            return None

    # -- which part: the first whose kind this view accepts (by extension or name) ---------
    def _pick(self, parts: dict[str, str]) -> str | None:
        plugins = self.ctx.engine.plugins
        accepts = set(self.manifest.accepts)
        for role, path in parts.items():
            if accepts & set(plugins.kinds_for_path(path)):
                return role
        return None

    def wanted_roles(self) -> list[str]:  # stepping and the base host ask by role
        return []

    def step_keys(self) -> list[str]:
        return [k for k, it in self.items.items() if self._pick(dict(it.parts)) is not None]

    # -- the shown item ----------------------------------------------------------------------
    def item_payload(self, key: str) -> dict[str, Any]:
        payload: dict[str, Any] = {"key": key, "url": None, "roles": []}
        it = self.items.get(key)
        if it is None:
            payload["reason"] = f"item {key} is not in the collection"
            return payload
        parts = dict(it.parts)
        payload["roles"] = sorted(parts)
        payload["name"] = self.names.get(key, key)
        role = self._pick(parts)
        if role is None:
            payload["reason"] = f"item {key} has no text part (has {', '.join(sorted(parts))})"
            return payload
        path = parts[role]
        payload.update(role=role, file=Path(path).name, path=path)
        try:
            facts = source_facts(path)
        except OSError as e:
            payload["reason"] = f"cannot read {Path(path).name}: {e.strerror or e}"
            return payload
        shown = ("language", "encoding", "bom", "eol", "binary", "bytes", "lines", "stamp")
        payload.update({k: facts[k] for k in shown})
        payload["truncated"] = facts["truncated"]
        payload["_facts"] = facts
        if facts["binary"]:
            payload["reason"] = f"{Path(path).name} is a binary file, not text"
            return payload
        cap = MAX_SHOWN_BYTES if facts["truncated"] else None
        if _ROLE_SERVED_RE.match(role):
            url = item_url(self.data_link, key, role)
            payload["url"] = url + (f"?range=0-{cap - 1}" if cap else "")
        else:  # a name the items host cannot serve as a role: read here
            with open(path, "rb") as f:
                data = f.read(cap) if cap else f.read()
            payload["text"] = data.decode(str(facts["encoding"]), errors="replace").lstrip("﻿")
        return payload

    def show_key(
        self, key: str | None, lines: tuple[int, int] | None = None, *, keep: bool = True
    ) -> dict[str, Any]:
        """Show ``key`` (None: nothing) with ``lines`` selected and revealed. Without
        ``lines``: the same file again keeps its selected lines (``keep``; a selection in
        naming no lines clears them), a file new to the view takes the ``lines`` param
        when it was set for it, else none."""
        self._asked = None
        if key is None:
            self.current_key = self.current_url = self.current_path = None
            self.facts, self.selected = {}, None
            payload: dict[str, Any] = {"key": None, "url": None}
        else:
            payload = self.item_payload(key)
            facts = payload.pop("_facts", None)
            shown = payload["url"] is not None or "text" in payload
            if shown:
                if lines is None and keep and key == self.current_key:
                    lines = self.selected  # the same file again (a change): keep its lines
                elif lines is None and self._lines_pending:
                    lines = self._lines_param
                self._lines_pending = False
                self.current_key, self.current_url = key, payload["url"]
                self.current_path, self.facts = payload["path"], facts or {}
                self.selected = lines
                if facts and facts["binary"]:
                    self.selected = None
            elif payload.get("binary"):
                self._asked = key  # a page reload says so again
            payload["select"] = list(lines) if shown and lines else None
        self.notify("item", {k: v for k, v in payload.items() if k != "path"})
        if key is not None and (payload["url"] is None and "text" not in payload):
            # a binary file replaces what was shown; another refusal keeps it (the page agrees)
            self.set_health("error" if payload.get("binary") else "warn", payload.get("reason", ""))
        self.sync_step()
        return payload

    def on_ready(self) -> None:
        """The page (re)loaded: the shown item again, with its selected lines (or the
        refusal of the last one asked for: a binary file)."""
        if self.current_key is not None and self._asked in (None, self.current_key):
            self.show_key(self.current_key, self.selected)
        elif self._asked is not None:
            self.show_key(self._asked)
        else:
            super().on_ready()

    def show_step(self, key: str) -> bool:
        self._wanted_key = key
        p = self.show_key(key)
        if p.get("binary"):
            # refused, but the step lands on it, so the next step moves on past it
            self.current_key, self.current_url, self.current_path = key, None, None
            self.facts, self.selected = {}, None
            return True
        return p["url"] is not None or "text" in p

    # -- ports --------------------------------------------------------------------------------
    def receive(self, port: str, value: Any) -> None:
        if port == "selection":
            self.refresh_grants()
            picked = selected_key(value)
            if picked is None:
                return
            key, lines = parse_line_key(picked)
            self._wanted_key = key
            self.show_key(key, lines, keep=False)
            return
        super().receive(port, value)

    def on_params_changed(self, params: dict[str, Any]) -> None:
        lines = parse_lines_param(params.get("lines"))
        if lines != self._lines_param:
            self._lines_param = lines
            self._lines_pending = lines is not None and self.current_key is None
            if lines is not None and self.current_key is not None:
                self.selected = lines
                self.notify("reveal", {"select": list(lines)})

    def on_page_event(self, kind: str, payload: Any) -> None:
        if kind == "select":
            self._user_selected(payload)
            return
        super().on_page_event(kind, payload)

    def _user_selected(self, payload: Any) -> None:
        """The page's ``select {from, to}`` (1-based lines) or null (a caret): the lines go
        out on ``selection`` as ``<item key>#L<a>-L<b>``."""
        lines = None
        if isinstance(payload, dict):
            with contextlib.suppress(TypeError, ValueError):
                a, b = int(payload.get("from") or 0), int(payload.get("to") or 0)
                if a > 0 and b > 0:
                    lines = (min(a, b), max(a, b))
        self.selected = lines
        if lines is None or self.current_key is None:
            return
        k = line_key(self.current_key, *lines)
        self.emit("selection", Selection(keys=[k], last=k))

    # -- what snap says -----------------------------------------------------------------------
    def _rel_path(self) -> str | None:
        if not self.current_path:
            return None
        root = self._root()
        if root:
            with contextlib.suppress(ValueError):
                return os.path.relpath(self.current_path, root).replace("\\", "/")
        return Path(self.current_path).name

    def snapshot(self) -> dict[str, Any]:
        snap = super().snapshot()
        snap.pop("outline", None)
        page = snap.get("page") or {}
        f = self.facts
        snap.update(
            {
                "path": self._rel_path(),
                "language": f.get("language"),
                "encoding": f.get("encoding"),
                "bom": f.get("bom"),
                "eol": f.get("eol"),
                "bytes": f.get("bytes"),
                "lines": f.get("lines"),
                "truncated": f.get("truncated"),
                "visible": page.get("visible"),
                "selection": line_key(self.current_key, *self.selected)
                if self.current_key and self.selected
                else None,
                "read_only": True,
            }
        )
        return snap


def factory() -> SimpleFactory:
    return SimpleFactory("code", CodeViewHost, plugin=CODE_PLUGIN)


def register(registry: Any) -> None:
    """``specto.view_hosts`` entry point."""
    registry.add_factory(factory())


__all__ = [
    "CODE_MANIFEST",
    "CODE_PLUGIN",
    "MAX_SHOWN_BYTES",
    "CodeViewHost",
    "factory",
    "parse_lines_param",
    "register",
    "source_facts",
]
