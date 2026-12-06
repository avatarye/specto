"""The code view's vocabulary in core (ADR 0035): the ``code`` data kind behind the
``@code`` screener alias, file names a locator knows without an extension (a
``Dockerfile``, a ``Makefile``), the view type (role viewer), its ports, and the dedicated
view a double-click on a source file opens (ADR 0023). Its manifest is the app's, as the
html view's is."""

from __future__ import annotations

from doc_helpers import app_plugins

from specto_core import Engine, gestures
from specto_core.canvas_document import file_tree_of
from specto_core.kinds import DATA_KINDS, default_plugins
from specto_core.live_canvas import LiveCanvas
from specto_core.ports import PLAYER_TYPES, VIEW_PORTS, VIEW_ROLES, VIEW_TYPES


def test_source_files_are_of_the_code_kind_and_still_read_as_text():
    plugins = default_plugins()
    assert "code" in DATA_KINDS
    for path in ("src/main.py", "a/b.RS", "lib/x.cpp", "shaders/lit.frag", "s/k.hlsl", "w.wgsl"):
        assert plugins.kinds_for_path(path) == ["code", "text"], path
    # a usda is a stage first; its source is code for a view that asks for it
    assert plugins.kinds_for_path("look/c.usda") == ["usd_stage_ref", "code", "text"]
    # the plain-text locator is unchanged
    assert plugins.kinds_for_path("notes/a.txt") == ["text"]


def test_a_locator_names_files_that_have_no_extension():
    plugins = default_plugins()
    assert plugins.kinds_for_path("docker/Dockerfile") == ["code", "text"]
    assert plugins.kinds_for_path("Makefile") == ["code", "text"]
    assert plugins.kinds_for_path("GNUmakefile") == ["code", "text"]
    assert plugins.kinds_for_path("build/README") == []
    # the scan's {extension or name: kinds}, plain data for a worker process
    ext_kinds = plugins.ext_kinds()
    assert ext_kinds[".py"] == ["code", "text"] and ext_kinds["dockerfile"] == ["code", "text"]
    # the alias screens the names too
    code = plugins.aliases()["@code"]
    assert ".py" in code and "makefile" in code and "dockerfile" in code


def test_the_code_view_is_a_viewer_with_a_selection_in_and_out():
    assert "code" in VIEW_TYPES and VIEW_ROLES["code"] == "viewer"
    assert "code" not in PLAYER_TYPES
    decl = VIEW_PORTS["code"]
    assert decl.inputs == {"data": "collection", "selection": "selection"}
    assert decl.outputs == {"selection": "selection"}
    assert decl.propagates == {}  # a selection set from outside is shown, not republished


def test_describe_gives_the_code_views_role_and_ports_without_the_app(engine: Engine):
    info = engine.call("describe", {"target": "view:code"})["info"]
    assert info["role"] == "viewer"
    assert info["ports"]["outputs"] == {"selection": "selection"}


def test_a_double_click_on_a_source_or_plain_text_file_opens_a_code_view():
    live = LiveCanvas.headless("demo")
    tree = file_tree_of(live.data["views"])
    plugins = app_plugins()
    for path in ("src/main.py", "Dockerfile", "conf/app.yaml", "notes/h.txt", "logs/run.log"):
        assert plugins.typed_view_for(path) == "code", path
    # a kind with a narrower view keeps it
    for path, vtype in [
        ("notes/plan.md", "markdown"),
        ("look/f.html", "html"),
        ("look/g.json", "json"),
        ("look/c.usda", "usd"),
    ]:
        assert plugins.typed_view_for(path) == vtype, path
    opened = gestures.open_file(live, tree, "src/main.py", mode="dedicated", plugins=plugins)
    doc = live.document()
    view = doc["views"][opened.view]
    assert view["type"] == "code" and view["label"] == "main.py · src"
    (feed,) = [ln for ln in doc["links"].values() if ln["target"]["view"] == opened.view]
    assert (feed["kind"], feed["scope"]) == ("intaker", "pinned")
    assert feed["target"]["port"] == "data" and feed["params"]["sources"] == ["src/main.py"]


def test_a_dotfile_name_has_the_same_kinds_in_core_and_the_intake():
    from specto_core.kinds import default_plugins

    reg = default_plugins()
    for name in (".gitignore", ".dockerignore", ".editorconfig"):
        kinds = reg.kinds_for_path(f"repo/{name}")
        assert "code" in kinds, (name, kinds)
        assert kinds == reg.ext_kinds()[name], name
    assert reg.kinds_for_path("src/main.py") == reg.ext_kinds()[".py"]
