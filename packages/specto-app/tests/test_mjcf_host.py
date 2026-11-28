"""MuJoCo's MJCF in the urdf view's host (ADR 0035): an ``.xml`` item whose root is
``<mujoco>`` is parsed into the same model, its meshes served the same way, and posed
through the same ``params.joints``; what the model holds that Specto does not show turns
health amber, and an ``.xml`` that is no robot says what it is."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_urdf_host import REGISTRIES, make_host, set_params
from web_helpers import Sink

import specto_intake  # noqa: F401  (registers the intaker resolver)
from specto_app.hosts import clear_pending
from specto_app.views.urdf_view import URDF_MANIFEST, UrdfHost
from specto_app.web.runtime import reset_runtime, runtime
from specto_core import Engine, Project
from specto_core.jobs import InlineJobManager

ARM = """<mujoco model="arm">
  <compiler angle="radian" meshdir="assets"/>
  <asset><mesh file="base.stl"/><mesh name="gone" file="gone.stl"/></asset>
  <worldbody>
    <geom type="plane" size="1 1 0.1"/>
    <body name="base">
      <geom type="mesh" mesh="base" contype="0" conaffinity="0"/>
      <body name="upper" pos="0 0 0.1">
        <joint name="shoulder" axis="0 1 0" range="-1.5 1.5"/>
        <geom type="capsule" size="0.03 0.1"/>
        <geom type="mesh" mesh="gone" contype="0" conaffinity="0"/>
      </body>
    </body>
  </worldbody>
</mujoco>
"""


@pytest.fixture
def engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SPECTO_CACHE_DIR", str(tmp_path / "cache"))
    reset_runtime()
    clear_pending()
    proj = Project.init(tmp_path / "proj", "robots")
    folder = proj.root / "arm"
    (folder / "assets").mkdir(parents=True)
    (folder / "arm.xml").write_text(ARM, encoding="utf-8")
    (folder / "assets" / "base.stl").write_bytes(b"solid b\nendsolid b\n")
    (folder / "package.xml").write_text("<package><name>arm</name></package>", encoding="utf-8")
    eng = Engine(project=proj, jobs=InlineJobManager())
    yield eng
    for reg in REGISTRIES:
        reg.dispose_all()
    REGISTRIES.clear()
    eng.links.close()
    reset_runtime()


def submit(engine: Engine, sources: list[str], params: dict | None = None) -> None:
    doc = engine.live.document()
    doc["views"]["robo"] = {
        "type": "urdf",
        "label": "Arm",
        "layout": {"position": [300, 0], "size": [800, 600]},
        "params": dict(params or {}),
    }
    doc["links"]["l2"] = {
        "kind": "intaker",
        "scope": "pinned",
        "label": "robot",
        "source": {"view": "project", "port": "all_files"},
        "target": {"view": "robo", "port": "data"},
        "params": {"sources": sources},
        "summary": {"sentence": "The urdf view shows the robot."},
    }
    engine.live.submit(doc, origin="agent:test", label="mjcf")


def host_of(engine: Engine) -> tuple[UrdfHost, Sink]:
    _ctx, host, sink = make_host(engine)
    return host, sink


def test_the_urdf_view_takes_mjcf_beside_urdf():
    assert URDF_MANIFEST.accepts == ["urdf", "mjcf"]
    assert "MJCF" in URDF_MANIFEST.doc


def test_an_mjcf_reaches_the_page_as_the_same_model(engine: Engine):
    submit(engine, ["arm/arm.xml"])
    host, sink = host_of(engine)
    model = sink.last("model")["model"]
    assert model["name"] == "arm" and model["root"] == "world"
    assert [lk["name"] for lk in model["links"]] == ["world", "base", "upper"]
    assert "notes" not in model  # the contract's model has no such key
    base = model["links"][1]["visuals"][0]["geometry"]
    enc = host.key.replace("/", "%2F")
    assert base["url"] == f"specto://items/l2/{enc}/m0/base.stl" and base["ext"] == "stl"
    capsule = model["links"][2]["visuals"][0]["geometry"]
    assert capsule == {"type": "capsule", "radius": 0.03, "length": 0.2}
    # the items host serves the model file's own part and its meshes
    parts = runtime().items.parts("l2", host.key)
    assert parts[".xml"].endswith("arm.xml") and parts[".m0"].endswith("base.stl")
    snap = host.snapshot()
    assert snap["format"] == "mjcf" and snap["actuated"] == ["shoulder"]
    assert snap["notes"] == ["1 plane geom not shown"]
    # amber: the mesh not found and what the model holds that is not shown
    health = host.ctx.health_of("robo")
    assert health["status"] == "warn"
    assert health["message"] == (
        "arm: 3 links, 2 joints · 1 mesh missing: not found next to the MJCF · "
        "1 plane geom not shown"
    )


def test_an_mjcf_is_posed_through_params_joints_in_radians(engine: Engine):
    submit(engine, ["arm/arm.xml"], {"joints": {"shoulder": 9.0}})
    host, sink = host_of(engine)
    pose = sink.last("pose")
    assert pose == {"joints": {"shoulder": 1.5}, "source": "params"}  # clamped to its range
    set_params(engine, joints={"shoulder": -0.4})
    host.flush()
    assert sink.last("pose")["joints"] == {"shoulder": -0.4}


def test_an_xml_that_is_no_robot_says_what_it_is(engine: Engine):
    submit(engine, ["arm/package.xml"])
    host, sink = host_of(engine)
    assert sink.last("model")["model"] is None
    health = host.ctx.health_of("robo")
    assert health["status"] == "error"
    assert health["message"] == (
        "package.xml is neither a URDF (<robot>) nor an MJCF (<mujoco>): its root element "
        "is <package>"
    )


def test_an_mjcf_error_reaches_health_without_the_exceptions_name(engine: Engine):
    (engine.project.root / "arm" / "bad.xml").write_text(
        '<mujoco><worldbody><geom type="mesh" mesh="nope"/></worldbody></mujoco>',
        encoding="utf-8",
    )
    submit(engine, ["arm/bad.xml"])
    host, _sink = host_of(engine)
    message = host.ctx.health_of("robo")["message"]
    assert message.startswith("a geom of the world body names the mesh 'nope'")
