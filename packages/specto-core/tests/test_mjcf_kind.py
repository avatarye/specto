"""MuJoCo's MJCF in core's vocabulary (ADR 0036): the ``mjcf`` data kind, which an
``.xml`` file has only when its root element is ``<mujoco>`` (an extension that names a
thousand formats decides nothing), behind the ``@mjcf`` alias, shown by the urdf view."""

from __future__ import annotations

from pathlib import Path

import pytest
from doc_helpers import app_plugins

from specto_core import gestures
from specto_core.canvas_document import file_tree_of
from specto_core.kinds import DATA_KINDS, default_plugins, xml_root
from specto_core.live_canvas import LiveCanvas
from specto_core.project import Project

MJCF = b'<mujoco model="arm"><worldbody/></mujoco>'


def test_an_xml_file_is_of_the_mjcf_kind_behind_the_mjcf_alias():
    plugins = default_plugins()
    assert "mjcf" in DATA_KINDS
    # MJCF first; an .xml is source code too (ADR 0035), what any other .xml opens as
    assert plugins.kinds_for_path("robots/panda.xml") == ["mjcf", "code", "text"]
    assert plugins.aliases()["@mjcf"] == [".xml"]


@pytest.mark.parametrize(
    ("head", "root"),
    [
        (MJCF, "mujoco"),
        (b'\xef\xbb\xbf<?xml version="1.0"?>\n<!-- a licence\n --> <mujoco>', "mujoco"),
        (b"<mujoco/>", "mujoco"),
        (b"<mujocoinclude><body/></mujocoinclude>", "mujocoinclude"),
        (b'<?xml version="1.0"?><package format="3">', "package"),
        (b"<!DOCTYPE mujoco [<!ENTITY a 'b'>]><mujoco/>", None),  # never read past a DOCTYPE
        (b"<!-- a comment that never ends <mujoco>", None),
        (b"not xml at all", None),
        (b"", None),
    ],
)
def test_the_root_element_is_read_from_a_files_first_bytes(head: bytes, root: str | None):
    assert xml_root(head) == root


def test_only_an_xml_whose_root_is_mujoco_has_a_view_of_its_own():
    plugins = app_plugins()
    assert plugins.typed_view_for("robots/panda.xml", head=lambda: MJCF) == "urdf"
    # another .xml is code (ADR 0035), never a robot
    assert plugins.typed_view_for("pkg/package.xml", head=lambda: b"<package/>") == "code"
    # nothing to read the head with (a canvas without a project): not an MJCF
    assert plugins.typed_view_for("robots/panda.xml") == "code"
    assert plugins.typed_view_for("robots/arm.urdf") == "urdf"  # an extension that decides


def test_a_double_click_on_an_mjcf_opens_the_urdf_view_and_other_xml_does_not(tmp_path: Path):
    project = Project.init(tmp_path / "proj", "demo")
    (project.root / "robots").mkdir()
    (project.root / "robots" / "panda.xml").write_bytes(MJCF)
    (project.root / "package.xml").write_bytes(b"<package><name>x</name></package>")
    live = LiveCanvas.open(project)
    tree = file_tree_of(live.data["views"])
    plugins = app_plugins()
    opened = gestures.open_file(live, tree, "robots/panda.xml", mode="dedicated", plugins=plugins)
    doc = live.document()
    assert doc["views"][opened.view]["type"] == "urdf"
    (feed,) = [ln for ln in doc["links"].values() if ln["target"]["view"] == opened.view]
    assert feed["params"]["sources"] == ["robots/panda.xml"] and feed["scope"] == "pinned"
    other = gestures.open_file(live, tree, "package.xml", mode="dedicated", plugins=plugins)
    assert live.document()["views"][other.view]["type"] == "code"  # source, read-only
    # Ctrl+double-click: the preview has no robot renderer, so the dedicated view again
    again = gestures.open_file(live, tree, "robots/panda.xml", mode="contextual", plugins=plugins)
    assert again.mode == "dedicated" and again.view == opened.view


def test_a_path_out_of_the_project_is_never_read_for_its_kind(tmp_path: Path):
    project = Project.init(tmp_path / "proj", "demo")
    (tmp_path / "outside.xml").write_bytes(MJCF)
    live = LiveCanvas.open(project)
    tree = file_tree_of(live.data["views"])
    opened = gestures.open_file(
        live, tree, "../outside.xml", mode="dedicated", plugins=app_plugins()
    )
    assert live.document()["views"][opened.view]["type"] != "urdf"  # its head never read
