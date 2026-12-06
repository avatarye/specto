"""Seam 2: the ``code`` host on ports, headless (ADR 0036). ``data`` is the collection its
intaker resolved and ``selection`` picks the item and, with ``#L<a>-L<b>``, its lines;
the page gets the item's URL with its language, encoding, line endings and line count;
lines the user selects go out on ``selection`` as ``<item key>#L<a>-L<b>``; nothing is
ever written to the file."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app_doc_helpers import pin
from web_helpers import Sink, new_engine, registry

pytest.importorskip("PySide6.QtCore")

from specto_app.views import code_view
from specto_app.views.code_view import CodeViewHost
from specto_core.links import Selection

SOURCE = "".join(f"def f{i}():\n    return {i}\n" for i in range(20))  # 40 lines


def compose(engine, sources: list[str], *, vid: str = "coda", params: dict | None = None) -> str:
    doc = engine.live.document()
    doc["views"][vid] = {
        "type": "code",
        "label": "main.py · src",
        "layout": {"position": [380, 0], "size": [640, 480]},
        "params": params or {},
    }
    pin(doc, vid, sources=sources)
    res = engine.live.submit(doc, origin="agent:s1", label="a code view")
    return res.renamed.get(vid, vid)  # the canvas names its views


def test_the_code_view_shows_a_source_file_with_its_facts(tmp_path: Path):
    engine, proj = new_engine(tmp_path, frames=1)
    (proj.root / "src").mkdir()
    (proj.root / "src" / "main.py").write_text(SOURCE)
    reg = registry(engine)
    h = reg.host(compose(engine, ["src/main.py"]))
    assert isinstance(h, CodeViewHost)
    sink = Sink(h.bridge)
    h.bridge.ready()
    h.flush()
    item = sink.last("item")
    key = h.current_key
    assert item["key"] == key and item["url"].startswith("specto://items/")
    assert item["url"].endswith("/py") and item["role"] == ".py"
    assert item["language"] == "python" and item["encoding"] == "utf-8"
    assert item["eol"] == "LF" and item["lines"] == 40 and item["bytes"] == len(SOURCE)
    assert item["truncated"] is None and item["binary"] is False
    assert "path" not in item  # the page never sees a file system path
    snap = h.snapshot()
    assert snap["item"] == key and snap["path"] == "src/main.py"
    assert snap["language"] == "python" and snap["lines"] == 40 and snap["encoding"] == "utf-8"
    assert snap["selection"] is None and snap["read_only"] is True
    assert "params:wrap" in snap["capabilities"] and "params:minimap" in snap["capabilities"]
    assert "emit:selection" in snap["capabilities"]
    assert engine.plugins.view("code").accepts == ["code", "text"]


def test_lines_the_user_selects_go_out_and_a_selection_set_from_outside_selects_lines(
    tmp_path: Path,
):
    engine, proj = new_engine(tmp_path, frames=1)
    (proj.root / "src").mkdir()
    (proj.root / "src" / "main.py").write_text(SOURCE)
    reg = registry(engine)
    vid = compose(engine, ["src/main.py"])
    h = reg.host(vid)
    sink = Sink(h.bridge)
    h.bridge.ready()
    key = h.current_key

    h.bridge.send("select", json.dumps({"from": 3, "to": 5}))
    out = engine.links.output_of(vid, "selection")
    assert out == Selection(keys=[f"{key}#L3-L5"], last=f"{key}#L3-L5")
    assert h.snapshot()["selection"] == f"{key}#L3-L5"
    h.bridge.send("select", json.dumps({"from": 7, "to": 7}))
    assert engine.links.output_of(vid, "selection").last == f"{key}#L7"
    h.bridge.send("select", "null")  # the selection collapsed to a caret
    assert h.snapshot()["selection"] is None

    # a selection set from outside: the item, its lines selected and revealed
    h.receive("selection", Selection(keys=[f"{key}#L10-L12"], last=f"{key}#L10-L12"))
    h.flush()
    assert sink.last("item")["key"] == key and sink.last("item")["select"] == [10, 12]
    assert h.snapshot()["selection"] == f"{key}#L10-L12"
    assert engine.links.output_of(vid, "selection").last == f"{key}#L7"  # not republished
    # lines past the end are clamped by the page; a key without lines just shows the item
    h.receive("selection", Selection(keys=[key], last=key))
    h.flush()
    assert sink.last("item")["select"] is None


def test_the_agent_points_at_lines_through_the_views_lines_param(tmp_path: Path):
    engine, proj = new_engine(tmp_path, frames=1)
    (proj.root / "src").mkdir()
    (proj.root / "src" / "main.py").write_text(SOURCE)
    reg = registry(engine)
    vid = compose(engine, ["src/main.py"], params={"lines": "4-6"})
    h = reg.host(vid)
    sink = Sink(h.bridge)
    h.bridge.ready()
    h.flush()
    assert sink.last("item")["select"] == [4, 6]
    doc = engine.live.document()
    doc["views"][vid]["params"]["lines"] = "30"
    engine.live.submit(doc, origin="agent:s1", label="point at line 30")
    h.flush()
    assert sink.last("reveal") == {"select": [30, 30]}


def test_a_large_file_shows_its_head_and_says_so(tmp_path: Path, monkeypatch):
    engine, proj = new_engine(tmp_path, frames=1)
    (proj.root / "logs").mkdir()
    text = "".join(f"line {i}\n" for i in range(1000))
    (proj.root / "logs" / "run.log").write_text(text)
    monkeypatch.setattr(code_view, "MAX_SHOWN_BYTES", 1024)
    reg = registry(engine)
    h = reg.host(compose(engine, ["logs/run.log"]))
    sink = Sink(h.bridge)
    h.bridge.ready()
    h.flush()
    item = sink.last("item")
    assert item["url"].endswith("/log?range=0-1023")
    assert item["truncated"] == {"shown_bytes": 1024, "total_bytes": len(text)}
    assert item["lines"] == 1000 and item["language"] == "log"
    assert h.snapshot()["truncated"] == {"shown_bytes": 1024, "total_bytes": len(text)}


def test_a_file_without_an_extension_comes_inline_and_a_binary_file_is_refused(tmp_path: Path):
    engine, proj = new_engine(tmp_path, frames=1)
    (proj.root / "docker").mkdir()
    (proj.root / "docker" / "Dockerfile").write_text("FROM python:3.12\r\nRUN pip install x\r\n")
    (proj.root / "docker" / "blob.py").write_bytes(b"\x00\x01\x02 not text")
    reg = registry(engine)
    h = reg.host(compose(engine, ["docker/Dockerfile"]))
    sink = Sink(h.bridge)
    h.bridge.ready()
    h.flush()
    item = sink.last("item")
    assert item["url"] is None and item["text"] == "FROM python:3.12\r\nRUN pip install x\r\n"
    assert item["language"] == "dockerfile" and item["eol"] == "CRLF" and item["lines"] == 2

    h2 = reg.host(compose(engine, ["docker/blob.py"], vid="cobu"))
    sink2 = Sink(h2.bridge)
    h2.bridge.ready()
    h2.flush()
    item = sink2.last("item")
    assert item["url"] is None and item.get("binary") is True and "binary" in item["reason"], item


def three_files(tmp_path: Path, middle: bytes = b"print('b')\n"):
    engine, proj = new_engine(tmp_path, frames=1)
    (proj.root / "src").mkdir()
    (proj.root / "src" / "a.py").write_text(SOURCE)
    (proj.root / "src" / "b.py").write_bytes(middle)
    (proj.root / "src" / "c.py").write_text("print('c')\n")
    reg = registry(engine)
    return engine, proj, reg


def key_of(h, name: str) -> str:
    return next(k for k, it in h.items.items() if any(p.endswith(name) for p in dict(it.parts).values()))


def test_stepping_moves_past_a_binary_file(tmp_path: Path):
    engine, _proj, reg = three_files(tmp_path, middle=b"\x00\x01 binary")
    h = reg.host(compose(engine, ["src/a.py", "src/b.py", "src/c.py"]))
    Sink(h.bridge)
    h.bridge.ready()
    keys = h.step_keys()
    assert keys[0] == key_of(h, "a.py") and len(keys) == 3
    assert h.step_item(1) == 1  # the binary file: refused, but the step lands on it
    assert h.step_item(1) == 2  # and the next step moves on
    assert h.current_key == keys[2]


def test_the_lines_param_selects_only_in_the_file_it_was_set_for(tmp_path: Path):
    engine, _proj, reg = three_files(tmp_path)
    h = reg.host(compose(engine, ["src/a.py", "src/b.py", "src/c.py"], params={"lines": "4-6"}))
    sink = Sink(h.bridge)
    h.bridge.ready()
    h.flush()
    assert sink.last("item")["select"] == [4, 6]
    other = key_of(h, "c.py")
    h.receive("selection", Selection(keys=[other], last=other))
    h.flush()
    assert sink.last("item")["key"] == other and sink.last("item")["select"] is None


def test_the_same_file_coming_again_keeps_its_selected_lines(tmp_path: Path):
    engine, proj, reg = three_files(tmp_path)
    h = reg.host(compose(engine, ["src/a.py"]))
    sink = Sink(h.bridge)
    h.bridge.ready()
    key = h.current_key
    h.bridge.send("select", json.dumps({"from": 8, "to": 9}))
    (proj.root / "src" / "a.py").write_text(SOURCE + "# edited\n")  # the agent edits it
    h.show_key(key)  # what a refreshed collection does with the shown item
    h.flush()
    assert sink.last("item")["select"] == [8, 9] and h.snapshot()["selection"] == f"{key}#L8-L9"


def test_a_files_facts_are_read_once_until_it_changes(tmp_path: Path, monkeypatch):
    engine, proj, reg = three_files(tmp_path)
    counted: list[str] = []
    real = code_view.count_lines
    monkeypatch.setattr(code_view, "count_lines", lambda p, eol: counted.append(p) or real(p, eol))
    h = reg.host(compose(engine, ["src/a.py"]))
    Sink(h.bridge)
    h.bridge.ready()
    key = h.current_key
    for lines in ((1, 2), (3, 4), None):
        h.show_key(key, lines)
    assert len(counted) == 1
    (proj.root / "src" / "a.py").write_text(SOURCE + "# a longer file now\n")
    h.show_key(key)
    assert len(counted) == 2 and h.facts["lines"] == 41


def test_a_refused_key_does_not_replace_the_shown_file_on_a_page_reload(tmp_path: Path):
    engine, _proj, reg = three_files(tmp_path)
    h = reg.host(compose(engine, ["src/a.py"]))
    sink = Sink(h.bridge)
    h.bridge.ready()
    good = h.current_key
    h.receive("selection", Selection(keys=["nope"], last="nope"))
    h.flush()
    assert "not in the collection" in sink.last("item")["reason"]
    assert h.snapshot()["health"]["status"] == "warn"
    h.bridge.ready()  # the page reloads
    h.flush()
    assert sink.last("item")["key"] == good and sink.last("item")["url"]
