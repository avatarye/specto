"""MuJoCo's MJCF as the urdf view's robot model (ADR 0036): the body tree as links and
joints of the host/page contract (ADR 0029), with includes, defaults classes, the
compiler's angle and asset folders, every orientation form, and the same file rules as a
URDF (nothing outside the project, no DOCTYPE, no network)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from specto_readers.mjcf import MjcfError
from specto_readers.urdf import UrdfError, build_robot, missing_notes


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def stl(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\0" * 80 + (0).to_bytes(4, "little"))
    return path


def model_of(tmp_path: Path, xml: str, name: str = "m.xml") -> dict[str, Any]:
    return build_robot(write(tmp_path / name, xml), environ={})["model"]


def link(model: dict[str, Any], name: str) -> dict[str, Any]:
    return next(lk for lk in model["links"] if lk["name"] == name)


def joint(model: dict[str, Any], name: str) -> dict[str, Any]:
    return next(j for j in model["joints"] if j["name"] == name)


# -- the model's own forward kinematics, as the page does it ---------------------------------


def _rot(axis: list[float], angle: float) -> np.ndarray:
    x, y, z = np.asarray(axis, float) / np.linalg.norm(axis)
    c, s = math.cos(angle), math.sin(angle)
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + s * k + (1 - c) * (k @ k)


def _tf(origin: dict[str, list[float]]) -> np.ndarray:
    r, p, y = origin["rpy"]
    t = np.eye(4)
    t[:3, :3] = _rot([0, 0, 1], y) @ _rot([0, 1, 0], p) @ _rot([1, 0, 0], r)
    t[:3, 3] = origin["xyz"]
    return t


def frames(model: dict[str, Any], values: dict[str, float] | None = None) -> dict[str, np.ndarray]:
    """Each link's frame in the root's, at the joint values (others 0)."""
    values = values or {}
    out = {model["root"]: np.eye(4)}
    todo = list(model["joints"])
    while todo:
        j = next(j for j in todo if j["parent"] in out)
        todo.remove(j)
        move = np.eye(4)
        q = values.get(j["name"], 0.0)
        if j["type"] in ("revolute", "continuous"):
            move[:3, :3] = _rot(j["axis"], q)
        elif j["type"] == "prismatic":
            move[:3, 3] = np.asarray(j["axis"]) * q
        out[j["child"]] = out[j["parent"]] @ _tf(j["origin"]) @ move
    return out


def at(model: dict[str, Any], link_name: str, part: dict[str, Any], values=None) -> np.ndarray:
    """Where a visual's, collision's or inertial's origin is in the root's frame."""
    return (frames(model, values)[link_name] @ _tf(part["origin"]))[:3, 3]


# -- bodies, joints, geoms --------------------------------------------------------------------

ARM = """<mujoco model="arm">
  <compiler angle="radian"/>
  <worldbody>
    <geom name="floor" type="plane" size="1 1 0.1"/>
    <body name="base" pos="0 0 0.1">
      <geom type="box" size="0.1 0.15 0.05" rgba="1 0 0 1"/>
      <body name="upper" pos="0 0 0.05">
        <joint name="shoulder" type="hinge" axis="0 1 0" range="-1.5 1.5" damping="0.1"/>
        <inertial pos="0 0 0.2" mass="2.5" diaginertia="1 2 3"/>
        <geom type="cylinder" size="0.05 0.2" pos="0 0 0.2"/>
        <body name="finger" pos="0 0 0.4">
          <joint name="grip" type="slide" axis="1 0 0" range="0 0.04"/>
          <geom type="sphere" size="0.02"/>
        </body>
      </body>
    </body>
  </worldbody>
</mujoco>
"""


def test_bodies_are_links_under_the_world_and_joints_keep_their_names(tmp_path: Path):
    model = model_of(tmp_path, ARM)
    assert model["name"] == "arm" and model["root"] == "world"
    assert [lk["name"] for lk in model["links"]] == ["world", "base", "upper", "finger"]
    assert [(j["name"], j["type"], j["parent"], j["child"]) for j in model["joints"]] == [
        ("base_fixed", "fixed", "world", "base"),  # a body without a joint is welded
        ("shoulder", "revolute", "base", "upper"),
        ("grip", "prismatic", "upper", "finger"),
    ]
    shoulder = joint(model, "shoulder")
    assert shoulder["origin"] == {"xyz": [0.0, 0.0, 0.05], "rpy": [0.0, 0.0, 0.0]}
    assert shoulder["axis"] == [0.0, 1.0, 0.0]
    assert shoulder["limit"] == {"lower": -1.5, "upper": 1.5, "effort": 0.0, "velocity": 0.0}
    assert shoulder["dynamics"] == {"damping": 0.1, "friction": 0.0}
    assert shoulder["mimic"] is None
    assert joint(model, "grip")["limit"]["upper"] == 0.04
    assert model["missing"] == []


def test_geoms_are_shapes_in_the_models_units_full_sizes_from_half_sizes(tmp_path: Path):
    model = model_of(tmp_path, ARM)
    (box,) = link(model, "base")["visuals"]
    assert box["geometry"] == {"type": "box", "size": [0.2, 0.3, 0.1]}
    assert box["material"] == {"name": None, "color": [1.0, 0.0, 0.0, 1.0], "texture_url": None}
    (cyl,) = link(model, "upper")["visuals"]
    assert cyl["geometry"] == {"type": "cylinder", "radius": 0.05, "length": 0.4}
    assert cyl["origin"]["xyz"] == [0.0, 0.0, 0.2]
    assert cyl["material"]["color"] == [0.5, 0.5, 0.5, 1.0]  # MuJoCo's default grey
    assert link(model, "finger")["visuals"][0]["geometry"] == {"type": "sphere", "radius": 0.02}
    # a geom that collides (MuJoCo's default) is a collision as well
    assert link(model, "base")["collisions"][0]["geometry"] == box["geometry"]
    assert link(model, "upper")["inertial"] == {
        "origin": {"xyz": [0.0, 0.0, 0.2], "rpy": [0.0, 0.0, 0.0]},
        "mass": 2.5,
        "inertia": {"ixx": 1.0, "ixy": 0.0, "ixz": 0.0, "iyy": 2.0, "iyz": 0.0, "izz": 3.0},
    }


def test_a_plane_is_not_shown_and_the_result_says_so(tmp_path: Path):
    robot = build_robot(write(tmp_path / "m.xml", ARM), environ={})
    assert link(robot["model"], "world")["visuals"] == []
    assert robot["notes"] == ["1 plane geom not shown"]
    assert robot["format"] == "mjcf"
    assert robot["actuated"] == ["shoulder", "grip"]
    assert "notes" not in robot["model"]  # the page's contract has no such key


def test_capsules_and_ellipsoids_are_shapes_of_their_own(tmp_path: Path):
    model = model_of(
        tmp_path,
        """<mujoco><worldbody><body name="b">
             <geom type="capsule" size="0.03 0.1"/>
             <geom type="ellipsoid" size="0.1 0.2 0.3"/>
             <geom type="capsule" size="0.02" fromto="0 0 0 0.3 0 0"/>
             <geom type="box" size="0.01" fromto="0 0 1 0 0 3"/>
           </body></worldbody></mujoco>""",
    )
    cap, ell, seg, box = link(model, "b")["visuals"]
    assert cap["geometry"] == {"type": "capsule", "radius": 0.03, "length": 0.2}
    assert ell["geometry"] == {"type": "ellipsoid", "radii": [0.1, 0.2, 0.3]}
    # fromto: the segment's middle, Z along it (MuJoCo's own compile turns +Z from the
    # second point to the first), the length between the points
    assert seg["geometry"] == {"type": "capsule", "radius": 0.02, "length": 0.3}
    assert seg["origin"]["xyz"] == [0.15, 0.0, 0.0]
    assert seg["origin"]["rpy"] == pytest.approx([0.0, -math.pi / 2, 0.0])
    assert box["geometry"] == {"type": "box", "size": [0.02, 0.02, 2.0]}
    assert box["origin"]["xyz"] == [0.0, 0.0, 2.0]


def test_visual_and_collision_follow_group_and_contact_bits(tmp_path: Path):
    """Menagerie's convention: visuals in group 2 without contacts, colliders in group 3."""
    model = model_of(
        tmp_path,
        """<mujoco><worldbody><body name="b">
             <geom name="vis" type="sphere" size="0.1" group="2" contype="0" conaffinity="0"/>
             <geom name="col" type="sphere" size="0.2" group="3"/>
             <geom name="both" type="sphere" size="0.3"/>
             <geom name="neither" type="sphere" size="0.4" group="4" contype="0" conaffinity="0"/>
           </body></worldbody></mujoco>""",
    )
    b = link(model, "b")
    assert [v["geometry"]["radius"] for v in b["visuals"]] == [0.1, 0.3]
    assert [c["geometry"]["radius"] for c in b["collisions"]] == [0.2, 0.3]


def test_angles_are_degrees_unless_the_compiler_says_radian(tmp_path: Path):
    xml = """<mujoco>{compiler}<worldbody>
               <body name="b" euler="90 0 0">
                 <joint name="j" range="-90 45" ref="30"/>
                 <geom type="sphere" size="0.1" axisangle="0 0 1 90"/>
               </body></worldbody></mujoco>"""
    model = model_of(tmp_path, xml.format(compiler=""))
    j = joint(model, "j")
    assert j["limit"]["lower"] == pytest.approx(-math.pi / 2)
    assert j["limit"]["upper"] == pytest.approx(math.pi / 4)
    assert link(model, "b")["visuals"][0]["origin"]["rpy"] == pytest.approx([0, 0, math.pi / 2])
    radian = model_of(tmp_path, xml.format(compiler='<compiler angle="radian"/>'), "r.xml")
    assert joint(radian, "j")["limit"]["lower"] == -90.0


def test_a_joints_ref_is_taken_into_its_origin_so_values_are_mujocos_qpos(tmp_path: Path):
    """The model as written is the pose at qpos = ref; qpos 0 turns the joint back."""
    model = model_of(
        tmp_path,
        """<mujoco><compiler angle="radian"/><worldbody>
             <body name="arm" pos="0 0 1">
               <joint name="j" axis="0 1 0" ref="0.5"/>
               <body name="tip" pos="1 0 0"><geom type="sphere" size="0.1"/></body>
             </body></worldbody></mujoco>""",
    )
    tip = link(model, "tip")["visuals"][0]
    assert at(model, "tip", tip, {"j": 0.5}) == pytest.approx([1.0, 0.0, 1.0])
    # a hinge about +Y by -0.5 from there: x' = cos, z' = 1 + sin(0.5)
    assert at(model, "tip", tip, {"j": 0.0}) == pytest.approx(
        [math.cos(0.5), 0.0, 1.0 + math.sin(0.5)]
    )


def test_a_joint_off_its_bodys_origin_turns_about_its_own_pos(tmp_path: Path):
    """The link's frame sits at the joint's pos, so the model's joint (which turns about
    its child's origin) turns about the right point; the body's geoms and child bodies
    are placed from there."""
    model = model_of(
        tmp_path,
        """<mujoco><compiler angle="radian"/><worldbody>
             <body name="door" pos="1 0 0">
               <joint name="hinge" pos="0 0.5 0" axis="0 0 1"/>
               <geom name="panel" type="box" size="0.01 0.5 1" pos="0 0 0"/>
               <body name="knob" pos="0 -0.4 0"><geom type="sphere" size="0.03"/></body>
             </body></worldbody></mujoco>""",
    )
    assert joint(model, "hinge")["origin"]["xyz"] == [1.0, 0.5, 0.0]
    panel = link(model, "door")["visuals"][0]
    knob = link(model, "knob")["visuals"][0]
    assert at(model, "door", panel) == pytest.approx([1.0, 0.0, 0.0])
    assert at(model, "knob", knob) == pytest.approx([1.0, -0.4, 0.0])
    # a quarter turn about the hinge line at (1, 0.5): the knob swings out to +x
    assert at(model, "knob", knob, {"hinge": math.pi / 2}) == pytest.approx([1.9, 0.5, 0.0])
    assert at(model, "door", panel, {"hinge": math.pi / 2}) == pytest.approx([1.5, 0.5, 0.0])


def test_a_bodys_joints_become_a_chain_in_the_order_written(tmp_path: Path):
    model = model_of(
        tmp_path,
        """<mujoco><compiler angle="radian"/><worldbody>
             <body name="cart" pos="0 0 1">
               <joint name="slide_x" type="slide" axis="1 0 0"/>
               <joint name="yaw" type="hinge" axis="0 0 1" pos="0.2 0 0"/>
               <geom type="box" size="0.1 0.1 0.1" pos="1 0 0"/>
             </body></worldbody></mujoco>""",
    )
    assert [lk["name"] for lk in model["links"]] == ["world", "cart__slide_x", "cart"]
    assert [(j["name"], j["parent"], j["child"]) for j in model["joints"]] == [
        ("slide_x", "world", "cart__slide_x"),
        ("yaw", "cart__slide_x", "cart"),
    ]
    assert link(model, "cart__slide_x")["visuals"] == []
    box = link(model, "cart")["visuals"][0]
    assert at(model, "cart", box) == pytest.approx([1.0, 0.0, 1.0])
    # slide 0.5 along x, then a quarter turn about the line x = 0.2 (moved with the slide)
    moved = at(model, "cart", box, {"slide_x": 0.5, "yaw": math.pi / 2})
    assert moved == pytest.approx([0.7, 0.8, 1.0])


def test_joint_types_free_ball_and_a_hinge_without_a_range(tmp_path: Path):
    model = model_of(
        tmp_path,
        """<mujoco><worldbody>
             <body name="box"><freejoint name="root"/><geom type="sphere" size="0.1"/>
               <body name="arm"><joint name="socket" type="ball"/>
                 <body name="wheel"><joint/>
                   <body name="rail"><joint type="slide" limited="false" range="0 1"/></body>
                 </body></body></body></worldbody></mujoco>""",
    )
    kinds = {j["name"]: j["type"] for j in model["joints"]}
    assert kinds == {
        "root": "floating",
        "socket": "ball",
        "wheel_joint": "continuous",  # an unnamed joint is named for its body
        "rail_joint": "prismatic",
    }
    assert joint(model, "rail_joint")["limit"] is None
    robot = build_robot(tmp_path / "m.xml", environ={})
    assert robot["actuated"] == ["wheel_joint", "rail_joint"]


def test_without_autolimits_a_range_alone_does_not_limit(tmp_path: Path):
    xml = """<mujoco><compiler autolimits="false" angle="radian"/><worldbody>
               <body name="a"><joint name="free_turn" range="-1 1"/>
                 <body name="b"><joint name="held" range="-1 1" limited="true"/></body>
               </body></worldbody></mujoco>"""
    model = model_of(tmp_path, xml)
    assert joint(model, "free_turn")["type"] == "continuous"
    assert joint(model, "held")["limit"]["upper"] == 1.0


def test_unnamed_bodies_get_names_that_do_not_meet_the_models_own(tmp_path: Path):
    model = model_of(
        tmp_path,
        """<mujoco><worldbody>
             <body><geom type="sphere" size="0.1"/></body>
             <body name="body1"><geom type="sphere" size="0.1"/></body>
           </worldbody></mujoco>""",
    )
    assert [lk["name"] for lk in model["links"]] == ["world", "body1", "body1_2"]


# -- orientations -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("attr", "x_goes_to"),
    [
        ('quat="0.7071067811865476 0 0 0.7071067811865476"', [0, 1, 0]),  # w x y z
        ('axisangle="0 0 1 90"', [0, 1, 0]),
        ('euler="0 0 90"', [0, 1, 0]),
        ('euler="90 90 0"', [0, 1, 0]),  # xyz, each about the turned frame's axis
        ('xyaxes="0 1 0 -1 0 0"', [0, 1, 0]),
        ('zaxis="1 0 0"', [0, 0, -1]),  # the smallest turn taking z onto x
    ],
)
def test_every_orientation_form(tmp_path: Path, attr: str, x_goes_to: list[float]):
    model = model_of(
        tmp_path,
        f"""<mujoco><worldbody><body name="b" {attr}>
              <geom type="sphere" size="0.1" pos="1 0 0"/></body></worldbody></mujoco>""",
    )
    assert at(model, "b", link(model, "b")["visuals"][0]) == pytest.approx(x_goes_to, abs=1e-9)


def test_eulerseq_upper_case_turns_about_the_parents_axes(tmp_path: Path):
    xml = """<mujoco><compiler eulerseq="{seq}"/><worldbody><body name="b" euler="90 90 0">
               <geom type="sphere" size="0.1" pos="1 0 0"/></body></worldbody></mujoco>"""
    intrinsic = model_of(tmp_path, xml.format(seq="xyz"), "i.xml")
    extrinsic = model_of(tmp_path, xml.format(seq="XYZ"), "e.xml")
    here = at(intrinsic, "b", link(intrinsic, "b")["visuals"][0])
    assert here == pytest.approx([0, 1, 0], abs=1e-9)
    # URDF's rpy: about the fixed x, then the fixed y
    there = at(extrinsic, "b", link(extrinsic, "b")["visuals"][0])
    assert there == pytest.approx([0, 0, -1], abs=1e-9)
    y = xml.replace('pos="1 0 0"', 'pos="0 1 0"')
    i2, e2 = (
        model_of(tmp_path, y.format(seq="xyz"), "i2.xml"),
        model_of(tmp_path, y.format(seq="XYZ"), "e2.xml"),
    )
    assert at(i2, "b", link(i2, "b")["visuals"][0]) == pytest.approx([0, 0, 1], abs=1e-9)
    assert at(e2, "b", link(e2, "b")["visuals"][0]) == pytest.approx([1, 0, 0], abs=1e-9)


def test_a_frame_moves_what_it_holds_and_disappears(tmp_path: Path):
    model = model_of(
        tmp_path,
        """<mujoco><compiler angle="radian"/><worldbody>
             <frame pos="0 0 1" euler="0 0 1.5707963267948966">
               <body name="b" pos="1 0 0">
                 <frame pos="0 0 0.5"><joint name="j" axis="1 0 0"/>
                   <geom type="sphere" size="0.1" pos="1 0 0"/></frame>
               </body>
             </frame></worldbody></mujoco>""",
    )
    assert [lk["name"] for lk in model["links"]] == ["world", "b"]
    ball = link(model, "b")["visuals"][0]
    assert at(model, "b", ball) == pytest.approx([0.0, 2.0, 1.5])
    assert joint(model, "j")["origin"]["xyz"] == pytest.approx([0.0, 1.0, 1.5])


# -- defaults ---------------------------------------------------------------------------------

DEFAULTS = """<mujoco>
  <default>
    <geom type="box" size="0.1 0.1 0.1" rgba="0 0 1 1"/>
    <joint axis="0 1 0"/>
    <default class="arm">
      <geom rgba="0 1 0 1"/>
      <default class="visual"><geom type="sphere" size="0.2" contype="0" conaffinity="0"/></default>
    </default>
  </default>
  <worldbody>
    <body name="a"><geom/>
      <body name="b" childclass="arm"><joint name="j"/><geom/>
        <geom class="visual"/><geom class="main" rgba="1 1 1 1"/>
        <body name="c"><geom/></body>
      </body>
    </body>
  </worldbody>
</mujoco>
"""


def test_default_classes_nest_and_childclass_reaches_the_descendants(tmp_path: Path):
    model = model_of(tmp_path, DEFAULTS)
    (a,) = link(model, "a")["visuals"]
    assert a["geometry"]["type"] == "box" and a["material"]["color"] == [0.0, 0.0, 1.0, 1.0]
    plain, visual, back_to_main = link(model, "b")["visuals"]
    assert plain["geometry"]["type"] == "box" and plain["material"]["color"] == [0, 1, 0, 1]
    assert visual["geometry"] == {"type": "sphere", "radius": 0.2}
    assert visual["material"]["color"] == [0.0, 1.0, 0.0, 1.0]  # inherited from arm
    assert back_to_main["material"]["color"] == [1.0, 1.0, 1.0, 1.0]
    assert len(link(model, "b")["collisions"]) == 2  # the visual class does not collide
    assert link(model, "c")["visuals"][0]["material"]["color"] == [0.0, 1.0, 0.0, 1.0]
    assert joint(model, "j")["axis"] == [0.0, 1.0, 0.0]


def test_an_unknown_class_is_an_error_naming_it(tmp_path: Path):
    with pytest.raises(MjcfError, match="class 'nope'"):
        model_of(tmp_path, '<mujoco><worldbody><geom class="nope"/></worldbody></mujoco>')


# -- assets: meshes, materials, textures ------------------------------------------------------

ASSETS = """<mujoco>
  <compiler meshdir="assets" texturedir="tex"/>
  <default><mesh scale="0.001 0.001 0.001"/></default>
  <asset>
    <texture name="skin" type="2d" file="skin.png"/>
    <texture name="sky" type="skybox" builtin="gradient" width="8" height="8"/>
    <material name="painted" rgba="0.2 0.4 0.6 1" texture="skin"/>
    <mesh file="base.stl"/>
    <mesh name="cover" file="parts/cover.obj" scale="1 1 1"/>
    <mesh name="gone" file="gone.stl"/>
    <mesh name="drawn" vertex="0 0 0 1 0 0 0 1 0 0 0 1"/>
  </asset>
  <worldbody>
    <body name="b">
      <geom type="mesh" mesh="base" material="painted"/>
      <geom type="mesh" mesh="cover" rgba="1 0 0 1" material="painted" pos="0 0 1"/>
      <geom type="mesh" mesh="gone"/>
      <geom type="mesh" mesh="drawn"/>
    </body>
  </worldbody>
</mujoco>
"""


def test_meshes_resolve_under_meshdir_next_to_the_model_file(tmp_path: Path):
    urdf = write(tmp_path / "robot" / "m.xml", ASSETS)
    stl(tmp_path / "robot" / "assets" / "base.stl")
    write(tmp_path / "robot" / "assets" / "parts" / "cover.obj", "v 0 0 0\n")
    (tmp_path / "robot" / "tex").mkdir()
    (tmp_path / "robot" / "tex" / "skin.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    robot = build_robot(urdf, environ={}, search_roots=[tmp_path])
    base, cover, gone, drawn = link(robot["model"], "b")["visuals"]
    assert base["geometry"] == {
        "type": "mesh",
        "url": None,
        "ext": "stl",
        "up": None,
        "scale": [0.001, 0.001, 0.001],  # the defaults class's
        "uri": "assets/base.stl",  # the mesh's name is its file's stem
        "file": "m0",
    }
    assert robot["files"]["m0"] == str((tmp_path / "robot/assets/base.stl").resolve())
    assert cover["geometry"]["ext"] == "obj" and cover["geometry"]["scale"] == [1.0, 1.0, 1.0]
    # a material's colour and 2D texture; a geom's own rgba wins over the colour
    assert base["material"]["name"] == "painted" and base["material"]["color"] == [0.2, 0.4, 0.6, 1]
    assert robot["files"][base["material"]["texture_file"]].endswith("skin.png")
    assert cover["material"]["color"] == [1.0, 0.0, 0.0, 1.0]
    assert [(m["uri"], m["cause"]) for m in robot["model"]["missing"]] == [
        ("assets/gone.stl", "not found next to the MJCF"),
        ("mesh drawn", "the mesh is not a file"),
        # the same two as colliders
        ("assets/gone.stl", "not found next to the MJCF"),
        ("mesh drawn", "the mesh is not a file"),
    ]
    assert gone["geometry"]["url"] is None and "cause" not in drawn["geometry"]
    assert missing_notes(robot["model"]["missing"])[0].startswith("2 meshes missing: ")


def test_a_mesh_outside_the_project_is_listed_never_looked_for(tmp_path: Path):
    stl(tmp_path / "elsewhere" / "secret.stl")
    xml = """<mujoco><compiler meshdir="../elsewhere"/>
               <asset><mesh file="secret.stl"/><mesh name="abs" file="{abs}"/></asset>
               <worldbody><geom type="mesh" mesh="secret" contype="0" conaffinity="0"/>
                 <geom type="mesh" mesh="abs" contype="0" conaffinity="0"/></worldbody></mujoco>"""
    urdf = write(tmp_path / "proj" / "m.xml", xml.format(abs=tmp_path / "elsewhere/secret.stl"))
    robot = build_robot(urdf, environ={}, search_roots=[tmp_path / "proj"])
    assert robot["files"] == {}
    assert [m["cause"] for m in robot["model"]["missing"]] == [
        "outside the project and its packages"
    ] * 2


def test_a_meshs_reference_frame_moves_the_geom(tmp_path: Path):
    model = model_of(
        tmp_path,
        """<mujoco><asset><mesh name="m" file="m.stl" refpos="1 0 0" scale="2 2 2"/></asset>
             <worldbody><geom type="mesh" mesh="m" pos="0 0 5"/></worldbody></mujoco>""",
    )
    # MuJoCo's vertex is scale * (v - refpos): the file's origin lands at -2 in x
    assert link(model, "world")["visuals"][0]["origin"]["xyz"] == [-2.0, 0.0, 5.0]


# -- includes ---------------------------------------------------------------------------------


def test_includes_are_inserted_where_they_stand_relative_to_the_main_file(tmp_path: Path):
    write(
        tmp_path / "parts" / "defaults.xml",
        '<mujocoinclude><default><geom rgba="1 0 1 1"/></default></mujocoinclude>',
    )
    write(
        tmp_path / "parts" / "arm.xml",
        """<mujoco><body name="arm"><geom type="sphere" size="0.1"/>
             <include file="parts/tip.xml"/></body></mujoco>""",
    )
    write(tmp_path / "parts" / "tip.xml", '<x><body name="tip" pos="0 0 1"/></x>')
    model = model_of(
        tmp_path,
        """<mujoco model="scene"><include file="parts/defaults.xml"/>
             <worldbody><include file="parts/arm.xml"/></worldbody></mujoco>""",
    )
    assert [lk["name"] for lk in model["links"]] == ["world", "arm", "tip"]
    assert link(model, "arm")["visuals"][0]["material"]["color"] == [1.0, 0.0, 1.0, 1.0]


@pytest.mark.parametrize(
    ("file", "why"),
    [
        ("gone.xml", "not found"),
        ("../outside.xml", "outside the project"),
        ("//host/share/x.xml", "is never read"),
        ("", "names no file"),
    ],
)
def test_an_include_that_cannot_be_read_is_an_error(tmp_path: Path, file: str, why: str):
    write(tmp_path / "outside.xml", "<mujoco/>")
    with pytest.raises(MjcfError, match=why):
        build_robot(
            write(tmp_path / "proj" / "m.xml", f'<mujoco><include file="{file}"/></mujoco>'),
            environ={},
            search_roots=[tmp_path / "proj"],
        )


def test_a_file_included_twice_is_refused_so_a_loop_ends(tmp_path: Path):
    write(tmp_path / "a.xml", '<mujoco><include file="m.xml"/></mujoco>')
    with pytest.raises(MjcfError, match="included twice"):
        model_of(tmp_path, '<mujoco><include file="a.xml"/></mujoco>')


def test_an_included_file_goes_through_the_same_xml_refusals(tmp_path: Path):
    write(
        tmp_path / "evil.xml",
        '<!DOCTYPE m [<!ENTITY x SYSTEM "file:///etc/passwd">]><mujoco>&x;</mujoco>',
    )
    with pytest.raises(UrdfError, match="DOCTYPE"):
        model_of(tmp_path, '<mujoco><include file="evil.xml"/></mujoco>')


# -- equalities, errors, the format by its root element --------------------------------------


def test_a_linear_joint_equality_is_a_mimic(tmp_path: Path):
    model = model_of(
        tmp_path,
        """<mujoco><worldbody><body name="hand">
             <body name="left"><joint name="l" type="slide" range="0 0.04"/></body>
             <body name="right"><joint name="r" type="slide" range="0 0.04"/></body>
             <body name="odd"><joint name="o" type="slide" range="0 0.04"/></body>
           </body></worldbody>
           <equality><joint joint1="r" joint2="l" polycoef="0.01 2"/>
             <joint joint1="o" joint2="l" polycoef="0 1 0.5 0 0"/></equality></mujoco>""",
    )
    assert joint(model, "r")["mimic"] == {"joint": "l", "multiplier": 2.0, "offset": 0.01}
    assert joint(model, "o")["mimic"] is None  # a curve is no mimic
    robot = build_robot(tmp_path / "m.xml", environ={})
    assert robot["actuated"] == ["l", "o"]


@pytest.mark.parametrize(
    ("xml", "why"),
    [
        ('<mujoco><worldbody><geom type="mesh" mesh="m"/></worldbody></mujoco>', "mesh 'm'"),
        ('<mujoco><worldbody><geom type="cone" size="1"/></worldbody></mujoco>', "type 'cone'"),
        ('<mujoco><worldbody><geom type="box" size="1"/></worldbody></mujoco>', "3 size numbers"),
        ('<mujoco><worldbody><body pos="a b c"/></worldbody></mujoco>', "pos is not numbers"),
        ('<mujoco><compiler angle="turns"/></mujoco>', "angle"),
        ('<mujoco><worldbody><geom material="m" size="1"/></worldbody></mujoco>', "material 'm'"),
        ("<mujoco><worldbody><body><joint type='screw'/></body></worldbody></mujoco>", "screw"),
    ],
)
def test_what_is_not_a_readable_model_is_an_error_naming_it(tmp_path: Path, xml: str, why: str):
    with pytest.raises(MjcfError, match=why):
        model_of(tmp_path, xml)


def test_a_doctype_is_refused_as_in_a_urdf(tmp_path: Path):
    with pytest.raises(UrdfError, match="DOCTYPE"):
        model_of(tmp_path, '<!DOCTYPE mujoco [<!ENTITY a "b">]><mujoco/>')


def test_the_format_is_the_root_element_not_the_files_name(tmp_path: Path):
    """An .xml whose root is <robot> is a URDF; anything else names both formats."""
    urdf = write(tmp_path / "arm.xml", '<robot name="arm"><link name="base"/></robot>')
    robot = build_robot(urdf, environ={})
    assert robot["format"] == "urdf" and robot["model"]["root"] == "base"
    assert robot["notes"] == []
    with pytest.raises(UrdfError, match=r"neither a URDF \(<robot>\) nor an MJCF \(<mujoco>\)"):
        build_robot(write(tmp_path / "package.xml", "<package><name>x</name></package>"))


def test_bodies_nested_past_the_cap_are_an_error_not_a_crash(tmp_path: Path):
    deep = "<body>" * 400 + "</body>" * 400
    with pytest.raises(MjcfError, match="deep"):
        model_of(tmp_path, f"<mujoco><worldbody>{deep}</worldbody></mujoco>")
