"""The urdf view's robot model (SPEC-43.1, ADR 0029): a URDF parsed (the standard
library's xml.etree) into the host/page contract's model, its mesh references found by
Specto's own package:// resolver, in the design's order, and what cannot be found listed
under ``missing`` with its cause, never guessed by stripping prefixes and never fetched."""

from __future__ import annotations

import math
import os
from pathlib import Path

import pytest

from specto_readers.mesh_assets import TEXTURE_EXTS
from specto_readers.urdf import (
    PackageResolver,
    UrdfError,
    build_robot,
    missing_notes,
    package_name_of,
    parse_urdf,
)

ARM = """<?xml version="1.0"?>
<robot name="arm">
  <material name="grey"><color rgba="0.5 0.5 0.5 1"/></material>
  <link name="base">
    <visual>
      <geometry><mesh filename="package://arm_description/meshes/base.stl"
                      scale="0.001 0.001 0.001"/></geometry>
      <material name="grey"/>
    </visual>
    <collision><origin xyz="0 0 0.05"/><geometry><box size="0.2 0.3 0.1"/></geometry></collision>
    <inertial>
      <origin xyz="0 0 0.1"/><mass value="2.5"/>
      <inertia ixx="1" ixy="0.1" ixz="0.2" iyy="2" iyz="0.3" izz="3"/>
    </inertial>
  </link>
  <link name="upper">
    <visual>
      <origin xyz="0 0 0.2" rpy="0 1.2 0.3"/>
      <geometry><cylinder radius="0.05" length="0.4"/></geometry>
      <material name="red"><color rgba="1 0 0 1"/></material>
    </visual>
    <visual><geometry><mesh filename="meshes/cover.obj"/></geometry></visual>
    <collision><geometry><sphere radius="0.06"/></geometry></collision>
  </link>
  <link name="finger"/>
  <link name="tool"/>
  <joint name="shoulder" type="revolute">
    <parent link="base"/><child link="upper"/>
    <origin xyz="0 0 0.1" rpy="0.1 0 0"/><axis xyz="0 1 0"/>
    <limit lower="-1.5" upper="1.5" effort="10" velocity="2"/>
    <dynamics damping="0.1" friction="0.2"/>
  </joint>
  <joint name="grip" type="prismatic">
    <parent link="upper"/><child link="finger"/><axis xyz="1 0 0"/>
    <limit lower="0" upper="0.04" effort="1" velocity="1"/>
    <mimic joint="shoulder" multiplier="2" offset="0.1"/>
  </joint>
  <joint name="tool_fix" type="fixed"><parent link="finger"/><child link="tool"/></joint>
</robot>
"""


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def package(root: Path, name: str) -> Path:
    """A ROS package folder: a package.xml naming it."""
    write(root / "package.xml", f"<package format='3'><name>{name}</name></package>")
    return root


def stl(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"solid t\nendsolid t\n")
    return path


# -- the model -----------------------------------------------------------------------------


def test_the_model_follows_the_contract(tmp_path: Path):
    pkg = package(tmp_path / "ws" / "arm_description", "arm_description")
    urdf = write(pkg / "urdf" / "arm.urdf", ARM)
    stl(pkg / "meshes" / "base.stl")
    stl(urdf.parent / "meshes" / "cover.obj")

    robot = build_robot(urdf)
    model = robot["model"]
    assert model["name"] == "arm" and model["root"] == "base"
    assert [lk["name"] for lk in model["links"]] == ["base", "upper", "finger", "tool"]
    assert model["missing"] == []

    base = model["links"][0]
    (vis,) = base["visuals"]
    assert vis["origin"] == {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]}
    assert vis["geometry"] == {
        "type": "mesh",
        "url": None,
        "ext": "stl",
        "up": None,
        "scale": [0.001, 0.001, 0.001],
        "uri": "package://arm_description/meshes/base.stl",
        "file": "m0",
    }
    # a named material takes its colour from the robot's global material
    assert vis["material"] == {"name": "grey", "color": [0.5, 0.5, 0.5, 1.0], "texture_url": None}
    (col,) = base["collisions"]
    assert col == {
        "origin": {"xyz": [0.0, 0.0, 0.05], "rpy": [0.0, 0.0, 0.0]},
        "geometry": {"type": "box", "size": [0.2, 0.3, 0.1]},
    }
    assert base["inertial"] == {
        "origin": {"xyz": [0.0, 0.0, 0.1], "rpy": [0.0, 0.0, 0.0]},
        "mass": 2.5,
        "inertia": {"ixx": 1.0, "ixy": 0.1, "ixz": 0.2, "iyy": 2.0, "iyz": 0.3, "izz": 3.0},
    }

    upper = model["links"][1]
    cyl, cover = upper["visuals"]
    assert cyl["geometry"] == {"type": "cylinder", "radius": 0.05, "length": 0.4}
    assert cyl["origin"]["xyz"] == pytest.approx([0.0, 0.0, 0.2])
    assert cyl["origin"]["rpy"] == pytest.approx([0.0, 1.2, 0.3])
    assert cyl["material"] == {"name": "red", "color": [1.0, 0.0, 0.0, 1.0], "texture_url": None}
    assert cover["geometry"]["ext"] == "obj" and cover["geometry"]["scale"] == [1.0, 1.0, 1.0]
    assert cover["material"] is None
    assert upper["collisions"][0]["geometry"] == {"type": "sphere", "radius": 0.06}
    assert model["links"][2] == {
        "name": "finger",
        "visuals": [],
        "collisions": [],
        "inertial": None,
    }

    shoulder, grip, fix = model["joints"]
    assert shoulder["name"] == "shoulder" and shoulder["type"] == "revolute"
    assert (shoulder["parent"], shoulder["child"]) == ("base", "upper")
    assert shoulder["origin"]["xyz"] == pytest.approx([0.0, 0.0, 0.1])
    assert shoulder["origin"]["rpy"] == pytest.approx([0.1, 0.0, 0.0])
    assert shoulder["axis"] == [0.0, 1.0, 0.0]
    assert shoulder["limit"] == {"lower": -1.5, "upper": 1.5, "effort": 10.0, "velocity": 2.0}
    assert shoulder["dynamics"] == {"damping": 0.1, "friction": 0.2}
    assert shoulder["mimic"] is None
    assert grip["mimic"] == {"joint": "shoulder", "multiplier": 2.0, "offset": 0.1}
    assert grip["dynamics"] is None
    # URDF's defaults: a fixed joint's axis is x, it has no limit
    assert fix["type"] == "fixed" and fix["axis"] == [1.0, 0.0, 0.0] and fix["limit"] is None

    # the mesh files the host serves, by the role the geometry names
    assert robot["files"] == {
        "m0": str((pkg / "meshes" / "base.stl").resolve()),
        "m1": str((urdf.parent / "meshes" / "cover.obj").resolve()),
    }
    assert robot["packages"] == {
        "arm_description": {"path": str(pkg.resolve()), "via": "package.xml"}
    }
    # the joints a slider moves: grip mimics shoulder, tool_fix is fixed
    assert robot["actuated"] == ["shoulder"]


def test_one_file_used_twice_is_one_role(tmp_path: Path):
    urdf = write(
        tmp_path / "twin.urdf",
        """<robot name="twin">
          <link name="a"><visual><geometry><mesh filename="m.stl"/></geometry></visual>
                         <collision><geometry><mesh filename="m.stl"/></geometry></collision></link>
        </robot>""",
    )
    stl(tmp_path / "m.stl")
    robot = build_robot(urdf)
    link = robot["model"]["links"][0]
    assert link["visuals"][0]["geometry"]["file"] == "m0"
    assert link["collisions"][0]["geometry"]["file"] == "m0"
    assert list(robot["files"]) == ["m0"]


def test_continuous_joints_and_defaults(tmp_path: Path):
    urdf = write(
        tmp_path / "wheel.urdf",
        """<robot name="cart">
          <link name="body"/><link name="wheel"/>
          <joint name="spin" type="continuous">
            <parent link="body"/><child link="wheel"/><axis xyz="0 0 1"/>
            <limit effort="5" velocity="10"/>
          </joint>
        </robot>""",
    )
    (spin,) = build_robot(urdf)["model"]["joints"]
    # URDF's limit defaults lower and upper to 0; the page wraps a continuous joint
    assert spin["limit"] == {"lower": 0.0, "upper": 0.0, "effort": 5.0, "velocity": 10.0}
    assert spin["origin"] == {"xyz": [0.0, 0.0, 0.0], "rpy": [0.0, 0.0, 0.0]}
    assert build_robot(urdf)["actuated"] == ["spin"]


def test_a_file_that_is_not_a_urdf_is_an_error(tmp_path: Path):
    with pytest.raises(UrdfError, match="neither a URDF"):
        build_robot(write(tmp_path / "x.urdf", "<notarobot/>"))
    with pytest.raises(UrdfError):
        build_robot(write(tmp_path / "y.urdf", "<robot name='r'><link"))
    with pytest.raises(UrdfError, match="cannot read"):
        build_robot(tmp_path / "absent.urdf")


def test_rpy_survives_the_round_trip(tmp_path: Path):
    rpy = (0.3, -0.7, 2.9)
    urdf = write(
        tmp_path / "r.urdf",
        f"""<robot name="r"><link name="a"><visual>
              <origin xyz="1 2 3" rpy="{rpy[0]} {rpy[1]} {rpy[2]}"/>
              <geometry><box size="1 1 1"/></geometry></visual></link></robot>""",
    )
    origin = build_robot(urdf)["model"]["links"][0]["visuals"][0]["origin"]
    assert origin["xyz"] == pytest.approx([1, 2, 3])
    assert origin["rpy"] == pytest.approx(list(rpy))
    assert all(math.isfinite(v) for v in origin["rpy"])


# -- the resolver, in the design's order ------------------------------------------------------


def test_package_paths_come_first_by_name_or_by_folder(tmp_path: Path):
    # the package is found next to the URDF too, but params.package_paths wins
    near = package(tmp_path / "near" / "arm_description", "arm_description")
    urdf = write(near / "urdf" / "arm.urdf", ARM)
    stl(near / "meshes" / "base.stl")
    chosen = package(tmp_path / "chosen", "arm_description")  # mapped: its package.xml
    stl(chosen / "meshes" / "base.stl")
    uri = "package://arm_description/meshes/base.stl"

    by_name = PackageResolver(urdf, package_paths={"arm_description": str(chosen)})
    hit = by_name.resolve(uri)
    assert hit.path == str((chosen / "meshes" / "base.stl").resolve())
    assert hit.via == "package_paths" and hit.cause is None

    # a list of folders: each is searched for the package (a folder named for it, or a
    # package.xml naming it)
    shelf = tmp_path / "shelf"
    stl(shelf / "arm_description" / "meshes" / "base.stl")
    package(shelf / "arm_description", "arm_description")  # a folder counts by its package.xml
    by_folder = PackageResolver(urdf, package_paths=[str(tmp_path / "empty"), str(shelf)])
    assert by_folder.resolve(uri).path == str(
        (shelf / "arm_description" / "meshes" / "base.stl").resolve()
    )
    renamed = package(tmp_path / "shelf2" / "src" / "whatever", "arm_description")
    stl(renamed / "meshes" / "base.stl")
    deep = PackageResolver(urdf, package_paths=[str(tmp_path / "shelf2")])
    assert deep.resolve(uri).path == str((renamed / "meshes" / "base.stl").resolve())


def test_the_nearest_package_xml_walking_up_then_the_project(tmp_path: Path):
    # the URDF lives outside its package; the project holds the package elsewhere
    proj = tmp_path / "proj"
    urdf = write(proj / "robots" / "arm.urdf", ARM)
    pkg = package(proj / "src" / "arm_pkg", "arm_description")
    stl(pkg / "meshes" / "base.stl")
    res = PackageResolver(urdf, search_roots=[proj], environ={})
    hit = res.resolve("package://arm_description/meshes/base.stl")
    assert hit.path == str((pkg / "meshes" / "base.stl").resolve()) and hit.via == "package.xml"
    # a package.xml with another name is not taken, whatever its folder is called
    other = package(proj / "src" / "arm_description", "not_it")
    stl(other / "meshes" / "base.stl")
    assert res.resolve("package://arm_description/meshes/base.stl").path == hit.path


def test_ros_package_path_and_ament_prefix_path(tmp_path: Path):
    urdf = write(tmp_path / "lonely" / "arm.urdf", ARM)
    ros = tmp_path / "ros"
    stl(ros / "arm_description" / "meshes" / "base.stl")
    package(ros / "arm_description", "arm_description")
    res = PackageResolver(urdf, environ={"ROS_PACKAGE_PATH": str(ros)})
    hit = res.resolve("package://arm_description/meshes/base.stl")
    assert hit.via == "ROS_PACKAGE_PATH" and hit.path.endswith("base.stl")

    ament = tmp_path / "install"
    stl(ament / "share" / "arm_description" / "meshes" / "base.stl")
    package(ament / "share" / "arm_description", "arm_description")
    res = PackageResolver(urdf, environ={"AMENT_PREFIX_PATH": str(ament)})
    hit = res.resolve("package://arm_description/meshes/base.stl")
    assert hit.via == "AMENT_PREFIX_PATH"
    assert hit.path == str((ament / "share" / "arm_description" / "meshes" / "base.stl").resolve())


def test_relative_and_file_uris_resolve_directly(tmp_path: Path):
    urdf = write(tmp_path / "r" / "arm.urdf", ARM)
    rel = stl(tmp_path / "r" / "meshes" / "a.stl")
    absolute = stl(tmp_path / "elsewhere" / "b.stl")
    res = PackageResolver(urdf, environ={})
    assert res.resolve("meshes/a.stl").path == str(rel.resolve())
    assert res.resolve("meshes/a.stl").via == "relative"
    assert res.resolve(absolute.resolve().as_uri()).path == str(absolute.resolve())
    assert res.resolve(str(absolute)).path == str(absolute.resolve())


def test_nothing_is_guessed_by_stripping_prefixes(tmp_path: Path):
    # meshes/base.stl sits next to the URDF, but package://arm_description/... is not it
    urdf = write(tmp_path / "arm.urdf", ARM)
    stl(tmp_path / "meshes" / "base.stl")
    stl(tmp_path / "arm_description" / "meshes" / "base.stl")  # no package.xml: not searched
    res = PackageResolver(urdf, environ={})
    miss = res.resolve("package://arm_description/meshes/base.stl")
    assert miss.path is None and miss.cause == "package `arm_description` not found"


def test_http_is_never_fetched(tmp_path: Path):
    res = PackageResolver(write(tmp_path / "a.urdf", ARM), environ={})
    miss = res.resolve("https://example.com/base.stl")
    assert miss.path is None and miss.cause == "http(s) is never fetched (offline)"


def test_missing_meshes_are_listed_with_their_causes(tmp_path: Path):
    pkg = package(tmp_path / "arm_description", "arm_description")
    urdf = write(
        pkg / "urdf" / "arm.urdf",
        """<robot name="arm">
          <link name="a">
            <visual><geometry><mesh filename="package://arm_description/meshes/gone.stl"/></geometry></visual>
            <visual><geometry><mesh filename="package://gripper/meshes/f.stl"/></geometry></visual>
            <collision><geometry><mesh filename="package://gripper/meshes/f_col.stl"/></geometry></collision>
          </link>
          <link name="b">
            <visual><geometry><mesh filename="package://gripper/meshes/g.stl"/></geometry></visual>
            <visual><geometry><mesh filename="meshes/part.ply"/></geometry></visual>
            <visual><geometry><mesh filename="http://example.com/x.stl"/></geometry></visual>
          </link>
        </robot>""",
    )
    stl(pkg / "urdf" / "meshes" / "part.ply")
    robot = build_robot(urdf, environ={})
    missing = robot["model"]["missing"]
    assert missing == [
        {
            "link": "a",
            "kind": "visual",
            "uri": "package://arm_description/meshes/gone.stl",
            "cause": "not in package `arm_description` (found by package.xml)",
        },
        {
            "link": "a",
            "kind": "visual",
            "uri": "package://gripper/meshes/f.stl",
            "cause": "package `gripper` not found",
        },
        {
            "link": "a",
            "kind": "collision",
            "uri": "package://gripper/meshes/f_col.stl",
            "cause": "package `gripper` not found",
        },
        {
            "link": "b",
            "kind": "visual",
            "uri": "package://gripper/meshes/g.stl",
            "cause": "package `gripper` not found",
        },
        {
            "link": "b",
            "kind": "visual",
            "uri": "meshes/part.ply",
            "cause": "mesh format .ply is not supported (STL, OBJ, glTF, DAE)",
        },
        {
            "link": "b",
            "kind": "visual",
            "uri": "http://example.com/x.stl",
            "cause": "http(s) is never fetched (offline)",
        },
    ]
    # a missing mesh keeps its geometry with no url: the page draws the placeholder
    geo = robot["model"]["links"][0]["visuals"][0]["geometry"]
    assert geo == {
        "type": "mesh",
        "url": None,
        "ext": "stl",
        "up": None,
        "scale": [1.0, 1.0, 1.0],
        "uri": "package://arm_description/meshes/gone.stl",
    }
    assert robot["files"] == {}

    # one health note per cause (never per file), most meshes first, naming the step
    # that found a package
    assert missing_notes(missing) == [
        "3 meshes missing: package `gripper` not found; set `params.package_paths`",
        "1 mesh missing: not in package `arm_description` (found by package.xml)",
        "1 mesh missing: mesh format .ply is not supported (STL, OBJ, glTF, DAE)",
        "1 mesh missing: http(s) is never fetched (offline)",
    ]
    two = [*missing, {**missing[0], "uri": "package://arm_description/meshes/other.stl"}]
    assert missing_notes(two)[1] == (
        "2 meshes missing: not in package `arm_description` (found by package.xml)"
    )


def test_a_dae_goes_as_spec_42s_converted_glb(tmp_path: Path):
    """The page has no DAE loader: SPEC-42's dae.prepare converts it and the GLB is
    served (ext glb). Without a cache folder, or for a DAE it cannot read, the mesh
    draws as a placeholder with one note."""
    from mesh_samples import write_dae

    urdf = write(
        tmp_path / "d.urdf",
        """<robot name="d"><link name="a">
             <visual><geometry><mesh filename="m/body.dae"/></geometry></visual>
             <visual><geometry><mesh filename="m/broken.dae"/></geometry></visual>
           </link></robot>""",
    )
    write_dae(tmp_path / "m" / "body.dae")
    write(tmp_path / "m" / "broken.dae", "<COLLADA>not quite</COLLADA>")

    robot = build_robot(urdf, environ={}, cache_dir=tmp_path / "cache")
    good, bad = robot["model"]["links"][0]["visuals"]
    assert good["geometry"]["ext"] == "glb" and good["geometry"]["uri"] == "m/body.dae"
    # the converted GLB is Y up (ADR 0028 decision 7): the page turns it back into the
    # link's frame, where a COLLADA mesh is Z up
    assert good["geometry"]["up"] == "y" and bad["geometry"]["up"] is None
    assert robot["files"][good["geometry"]["file"]].endswith(".glb")
    assert "file" not in bad["geometry"] and bad["geometry"]["ext"] is None
    (miss,) = robot["model"]["missing"]
    assert miss["uri"] == "m/broken.dae" and miss["cause"].startswith("DAE not converted: ")

    # no cache folder: no conversion, one note
    robot = build_robot(urdf, environ={})
    assert robot["files"] == {}
    assert [m["cause"] for m in robot["model"]["missing"]] == [
        "DAE not converted: no cache folder"
    ] * 2


def test_a_material_texture_is_resolved_like_a_mesh(tmp_path: Path):
    urdf = write(
        tmp_path / "t.urdf",
        """<robot name="t">
          <material name="skin"><texture filename="tex/skin.png"/></material>
          <link name="a"><visual><geometry><box size="1 1 1"/></geometry>
            <material name="skin"/></visual></link></robot>""",
    )
    stl(tmp_path / "tex" / "skin.png")
    robot = build_robot(urdf)
    mat = robot["model"]["links"][0]["visuals"][0]["material"]
    assert mat == {"name": "skin", "color": None, "texture_url": None, "texture_file": "m0"}
    assert robot["files"]["m0"].endswith("skin.png")


def test_a_mesh_keeps_its_uri(tmp_path: Path):
    urdf = write(tmp_path / "u.urdf", ARM)
    model = parse_urdf(urdf)
    cover = model["links"][1]["visuals"][1]["geometry"]
    assert cover["uri"] == "meshes/cover.obj" and cover["url"] is None
    assert cover["scale"] == [1.0, 1.0, 1.0]


# -- the parser: the standard library, strict about what it reads ------------------------------


def robot(body: str, name: str = "r") -> bytes:
    return f'<?xml version="1.0"?><robot name="{name}">{body}</robot>'.encode()


def test_a_doctype_or_an_entity_is_refused_before_parsing():
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE robot [<!ENTITY a "aaaaaaaaaa">'
        b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><robot name="&b;"/>'
    )
    with pytest.raises(UrdfError, match="DOCTYPE or an entity"):
        parse_urdf(bomb)
    with pytest.raises(UrdfError, match="DOCTYPE"):
        parse_urdf(b'<!DOCTYPE robot SYSTEM "robot.dtd"><robot name="r"/>')
    with pytest.raises(UrdfError, match="DOCTYPE"):
        parse_urdf(b'<!DOCTYPE robot><robot name="r"/>')


def test_a_doctype_in_a_package_xml_is_not_read(tmp_path: Path):
    pkg = tmp_path / "evil"
    write(
        pkg / "package.xml",
        '<!DOCTYPE p [<!ENTITY n "arm_description">]><package><name>&n;</name></package>',
    )
    urdf = write(pkg / "urdf" / "arm.urdf", ARM)
    res = PackageResolver(urdf, environ={})
    assert res.find_package("arm_description") is None


def test_numbers_are_coerced_strictly_and_rpy_is_kept_as_written():
    model = parse_urdf(
        robot(
            '<link name="a"><visual>'
            '<origin xyz=" 1e-3  2\t3 " rpy="0.1 -0.2 3.14159265358979"/>'
            '<geometry><box size="1 2 3"/></geometry></visual></link>'
        )
    )
    origin = model["links"][0]["visuals"][0]["origin"]
    assert origin == {"xyz": [0.001, 2.0, 3.0], "rpy": [0.1, -0.2, 3.14159265358979]}


BOX = '<geometry><box size="1 1 1"/></geometry>'


@pytest.mark.parametrize(
    ("body", "match"),
    [
        (
            f'<link name="a"><visual><origin xyz="1 2"/>{BOX}</visual></link>',
            "link a <origin xyz> needs 3",
        ),
        (
            f'<link name="a"><visual><origin rpy="1 x 2"/>{BOX}</visual></link>',
            "link a <origin rpy> is not numbers",
        ),
        (
            '<link name="a"><visual><geometry><box size="1 1 nan"/></geometry></visual></link>',
            "<box size> needs 3 finite",
        ),
        (
            '<link name="a"><visual><geometry><cylinder radius="0.1"/></geometry></visual></link>',
            "<cylinder> has no length",
        ),
        (
            '<link name="a"><inertial><mass value="heavy"/></inertial></link>',
            "<mass> value is not numbers",
        ),
        (
            '<link name="a"/><link name="b"/><joint name="j" type="revolute"><parent link="a"/>'
            '<child link="b"/><limit lower="-1" upper="one"/></joint>',
            "joint j <limit> upper",
        ),
        (
            '<link name="a"><visual><geometry><mesh filename="a.stl" scale="1 2"/></geometry>'
            "</visual></link>",
            "<mesh scale> needs 1 or 3",
        ),
    ],
)
def test_a_number_that_is_not_one_is_an_error_naming_its_element(body: str, match: str):
    with pytest.raises(UrdfError, match=match):
        parse_urdf(robot(body))


def test_named_materials_resolve_and_a_visuals_own_colour_wins():
    sphere = '<geometry><sphere radius="1"/></geometry>'
    model = parse_urdf(
        robot(
            '<material name="blue"><color rgba="0 0 1 1"/></material>'
            '<link name="a">'
            f'<visual>{sphere}<material name="blue"/></visual>'
            f'<visual>{sphere}<material name="blue"><color rgba="1 0 0 0.5"/></material></visual>'
            f'<visual>{sphere}<material name="nope"/></visual>'
            "</link>"
        )
    )
    mats = [v["material"] for v in model["links"][0]["visuals"]]
    assert mats[0] == {"name": "blue", "color": [0.0, 0.0, 1.0, 1.0], "texture_url": None}
    assert mats[1]["color"] == [1.0, 0.0, 0.0, 0.5]
    assert mats[2] == {"name": "nope", "color": None, "texture_url": None}


def test_mimic_defaults_and_a_mimic_of_nothing_is_refused():
    body = (
        '<link name="a"/><link name="b"/><link name="c"/>'
        '<joint name="m" type="revolute"><parent link="a"/><child link="b"/>'
        '<limit lower="-1" upper="1" effort="1" velocity="1"/></joint>'
        '<joint name="f" type="revolute"><parent link="b"/><child link="c"/>'
        '<mimic joint="m"/></joint>'
    )
    _m, f = parse_urdf(robot(body))["joints"]
    assert f["mimic"] == {"joint": "m", "multiplier": 1.0, "offset": 0.0}
    with pytest.raises(UrdfError, match="mimics 'gone'"):
        parse_urdf(robot(body.replace('<mimic joint="m"/>', '<mimic joint="gone"/>')))
    with pytest.raises(UrdfError, match="names no joint"):
        parse_urdf(robot(body.replace('<mimic joint="m"/>', "<mimic/>")))


@pytest.mark.parametrize(
    ("body", "match"),
    [
        ("<link/>", "a <link> has no name"),
        ('<link name="a"/><link name="a"/>', "two links are named 'a'"),
        (
            '<link name="a"/><link name="b"/><joint name="j" type="hinge"><parent link="a"/>'
            '<child link="b"/></joint>',
            "type 'hinge'",
        ),
        (
            '<link name="a"/><joint name="j" type="fixed"><parent link="a"/><child link="z"/>'
            "</joint>",
            "child link 'z' is not in the robot",
        ),
        (
            '<link name="a"/><link name="b"/><joint name="j" type="fixed"><parent link="a"/>'
            "</joint>",
            "has no <child link>",
        ),
        (
            '<link name="a"/><link name="b"/><link name="c"/>'
            '<joint name="j" type="fixed"><parent link="a"/><child link="c"/></joint>'
            '<joint name="k" type="fixed"><parent link="b"/><child link="c"/></joint>',
            "child of two joints",
        ),
        (
            '<link name="a"/><link name="b"/>'
            '<joint name="j" type="fixed"><parent link="a"/><child link="b"/></joint>'
            '<joint name="j" type="fixed"><parent link="b"/><child link="a"/></joint>',
            "two joints are named 'j'",
        ),
        ('<link name="a"><visual><geometry><mesh/></geometry></visual></link>', "has no filename"),
    ],
)
def test_malformed_robots_say_what_is_wrong(body: str, match: str):
    with pytest.raises(UrdfError, match=match):
        parse_urdf(robot(body))


def test_not_xml_or_not_a_robot_is_an_error():
    with pytest.raises(UrdfError, match="not well-formed"):
        parse_urdf(b'<robot name="r"><link name="a">')  # truncated
    with pytest.raises(UrdfError, match="not well-formed"):
        parse_urdf(b"")
    with pytest.raises(UrdfError, match="its root element is <sdf>"):
        parse_urdf(b'<sdf version="1.6"/>')


def test_partial_robots_parse():
    # one link, nothing else: a robot of its own, its root
    lone = parse_urdf(robot('<link name="only"/>', name=""))
    assert lone["root"] == "only" and lone["joints"] == [] and lone["name"] == "the URDF"
    # a visual with no geometry, or an empty geometry, is left out; unknown tags are ignored
    model = parse_urdf(
        robot(
            '<link name="a">'
            '<visual><origin xyz="0 0 1"/></visual>'
            "<visual><geometry/></visual>"
            f"<collision>{BOX}</collision>"
            '<inertial><mass value="2"/></inertial>'
            "</link>"
            '<gazebo reference="a"><material>Gazebo/Grey</material></gazebo>'
            '<transmission name="t"/>'
        )
    )
    link = model["links"][0]
    assert link["visuals"] == [] and len(link["collisions"]) == 1
    # an inertia left out is zeros
    assert link["inertial"]["mass"] == 2.0 and link["inertial"]["inertia"]["ixx"] == 0.0
    # an empty robot
    empty = parse_urdf(robot(""))
    assert empty["links"] == [] and empty["root"] is None


def test_a_uniform_mesh_scale_is_three_numbers():
    model = parse_urdf(
        robot(
            '<link name="a"><visual><geometry><mesh filename="a.stl" scale="0.01"/>'
            "</geometry></visual></link>"
        )
    )
    assert model["links"][0]["visuals"][0]["geometry"]["scale"] == [0.01, 0.01, 0.01]


def test_the_resolvers_folder_is_picklable_for_xacros_child_process(tmp_path: Path):
    import pickle

    pkg = package(tmp_path / "ws" / "arm_description", "arm_description")
    urdf = write(pkg / "urdf" / "arm.urdf", ARM)
    folder = PackageResolver(urdf, environ={}).folder
    again = pickle.loads(pickle.dumps(folder))
    assert again("arm_description") == str(pkg.resolve())
    assert again("nope") is None


def test_xml_text_parses_with_the_same_refusals_and_resolves_next_to_its_file(tmp_path: Path):
    """xacro's output (SPEC-43.3) arrives as text: parse_urdf(text=...) runs the same
    pre-pass, and build_robot(path, text=...) resolves meshes next to ``path``."""
    model = parse_urdf(text='<robot name="t"><link name="a"/></robot>')
    assert model["name"] == "t" and model["root"] == "a"
    with pytest.raises(UrdfError, match=r"arm.urdf.xacro declares a DOCTYPE"):
        parse_urdf(text='<!DOCTYPE r><robot name="r"/>', label="arm.urdf.xacro")
    with pytest.raises(UrdfError, match="no URDF given"):
        parse_urdf()
    xacro = write(tmp_path / "robots" / "arm.urdf.xacro", "<!-- the xacro source -->")
    stl(tmp_path / "robots" / "meshes" / "a.stl")
    expanded = (
        '<robot name="x"><link name="a"><visual><geometry>'
        '<mesh filename="meshes/a.stl"/></geometry></visual></link></robot>'
    )
    robot = build_robot(xacro, text=expanded, environ={})
    assert robot["model"]["name"] == "x" and robot["model"]["missing"] == []
    assert robot["files"]["m0"] == str((tmp_path / "robots" / "meshes" / "a.stl").resolve())
    with pytest.raises(UrdfError, match=r"arm.urdf.xacro is not well-formed"):
        build_robot(xacro, text="<robot", environ={})


# -- what may be served: typed regular files, capped; nothing out of a package -------------


def test_only_images_are_served_as_textures_and_a_secret_key_never_is(tmp_path: Path):
    """A texture outside the project and its packages is never served (ADR 0029 decision 6),
    and inside them only an image gets a role; a key file is listed missing (kind
    texture)."""
    secret = write(tmp_path / "home" / ".ssh" / "id_rsa", "-----BEGIN OPENSSH PRIVATE KEY-----\n")
    inside = write(tmp_path / "proj" / ".ssh" / "id_rsa", "key")
    urdf = write(
        tmp_path / "proj" / "t.urdf",
        f"""<robot name="t">
          <material name="m"><texture filename="{secret.as_uri()}"/></material>
          <link name="a">
            <visual><geometry><box size="1 1 1"/></geometry><material name="m"/></visual>
            <visual><geometry><box size="1 1 1"/></geometry>
              <material name="i"><texture filename="{inside}"/></material></visual>
            <visual><geometry><box size="1 1 1"/></geometry>
              <material name="n"><texture filename="tex/none.png"/></material></visual>
          </link></robot>""",
    )
    robot = build_robot(urdf, environ={}, search_roots=[tmp_path / "proj"])
    assert robot["files"] == {}
    mats = [v["material"] for v in robot["model"]["links"][0]["visuals"]]
    assert all("texture_file" not in m and m["texture_url"] is None for m in mats)
    causes = [(m["kind"], m["cause"]) for m in robot["model"]["missing"]]
    assert causes == [
        ("texture", "outside the project and its packages"),
        ("texture", "texture format (none) is not an image"),
        ("texture", "not found next to the URDF"),
    ]
    assert missing_notes(robot["model"]["missing"])[0] == (
        "1 texture missing: outside the project and its packages"
    )


def test_a_mesh_reference_to_a_non_mesh_file_is_never_served(tmp_path: Path):
    outside = write(tmp_path / "home" / ".ssh" / "id_rsa", "key")
    secret = write(tmp_path / "proj" / "keys" / "id_rsa", "key")
    folder = tmp_path / "proj" / "keys" / "id_rsa.stl"
    folder.mkdir()  # a folder named like a mesh is not a regular file
    urdf = write(
        tmp_path / "proj" / "s.urdf",
        f"""<robot name="s"><link name="a">
          <visual><geometry><mesh filename="{outside}"/></geometry></visual>
          <visual><geometry><mesh filename="{secret}"/></geometry></visual>
          <visual><geometry><mesh filename="{folder.as_uri()}"/></geometry></visual>
        </link></robot>""",
    )
    robot = build_robot(urdf, environ={})
    assert robot["files"] == {}
    causes = [m["cause"] for m in robot["model"]["missing"]]
    assert causes == [
        "outside the project and its packages",
        "mesh format (none) is not supported (STL, OBJ, glTF, DAE)",
        "not found at its absolute path",
    ]


def test_a_mesh_over_the_cap_is_not_served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import specto_readers.urdf as urdf_mod

    monkeypatch.setattr(urdf_mod, "MAX_SERVED_BYTES", 8)
    urdf = write(
        tmp_path / "big.urdf",
        """<robot name="b"><link name="a"><visual><geometry>
             <mesh filename="big.stl"/></geometry></visual></link></robot>""",
    )
    stl(tmp_path / "big.stl")  # 20 bytes
    robot = build_robot(urdf, environ={})
    assert robot["files"] == {}
    assert robot["model"]["missing"][0]["cause"] == "mesh file over 0 MB"


def test_package_paths_never_reach_out_of_the_package(tmp_path: Path):
    pkg = package(tmp_path / "ws" / "arm_description", "arm_description")
    urdf = write(pkg / "urdf" / "arm.urdf", ARM)
    stl(tmp_path / "outside.stl")
    res = PackageResolver(urdf, environ={})
    for uri in (
        "package://arm_description/../../outside.stl",
        "package://arm_description/meshes/../../../outside.stl",
    ):
        miss = res.resolve(uri)
        assert miss.path is None, uri
        assert miss.cause == "not in package `arm_description` (found by package.xml)"
    stl(pkg / "meshes" / "in.stl")
    assert res.resolve("package://arm_description/meshes/../meshes/in.stl").path is not None


def test_an_oversized_file_is_not_a_urdf_and_not_a_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import specto_readers.urdf as urdf_mod

    monkeypatch.setattr(urdf_mod, "MAX_BYTES", 64)
    big = write(tmp_path / "big.urdf", '<robot name="r">' + " " * 100 + "</robot>")
    with pytest.raises(UrdfError, match="over 0 MB"):
        parse_urdf(big)
    with pytest.raises(UrdfError, match="over 0 MB"):
        parse_urdf(text="<robot>" + " " * 100 + "</robot>")
    pkg = tmp_path / "pkg"
    write(pkg / "package.xml", "<package><name>p</name>" + " " * 100 + "</package>")
    assert package_name_of(pkg) is None


def test_a_symlink_loop_in_the_project_is_walked_once(tmp_path: Path):
    import os

    root = tmp_path / "proj"
    (root / "a").mkdir(parents=True)
    try:
        os.symlink(root, root / "a" / "loop", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks need privileges here")
    urdf = write(root / "robots" / "arm.urdf", ARM)
    res = PackageResolver(urdf, search_roots=[root], environ={})
    assert res.find_package("nowhere") is None  # terminates, finds nothing
    pkg = package(root / "a" / "deep", "arm_description")
    res = PackageResolver(urdf, search_roots=[root], environ={})
    assert res.find_package("arm_description") == (pkg.resolve(), "package.xml")


@pytest.mark.skipif(os.name == "nt", reason="POSIX file names")
def test_a_colon_is_an_ordinary_name_character_on_posix(tmp_path: Path):
    """POSIX file systems have no alternate data streams: ``secret.txt:x.png`` is a file
    of that very name beside secret.txt, never a part of it, so the guard lets the name
    through (``pathguard``: the stream refusal is Windows') and only that file is served."""
    from specto_readers.urdf import servable

    secret = write(tmp_path / "secret.txt", "secret")
    colon = Path(f"{secret}:x.png")
    assert servable(colon, TEXTURE_EXTS) == "not found"  # nothing of secret.txt is reached
    colon.write_bytes(b"its own bytes")
    assert servable(colon, TEXTURE_EXTS) is None
    assert secret.read_text() == "secret" and colon.read_bytes() == b"its own bytes"
    assert servable(secret, TEXTURE_EXTS) == "type .txt is not served"


@pytest.mark.skipif(os.name != "nt", reason="NTFS stream names")
def test_a_windows_stream_name_is_never_served(tmp_path: Path):
    """``secret.txt:x.png`` names an NTFS alternate data stream of secret.txt; its
    suffix looks like an image, but a name with ':' after the drive is refused."""
    from specto_readers.urdf import servable

    secret = write(tmp_path / "secret.txt", "secret")
    stream = f"{secret}:x.png"
    assert servable(stream, TEXTURE_EXTS) == "a stream name is not served"
    assert servable(tmp_path / "ok.png", TEXTURE_EXTS) == "not found"  # the drive's ':' is fine
    try:
        Path(stream).write_bytes(b"\x89PNG\r\n")  # NTFS: a real stream
    except OSError:
        pass
    urdf = write(
        tmp_path / "t.urdf",
        """<robot name="t"><link name="a"><visual><geometry><box size="1 1 1"/></geometry>
          <material name="m"><texture filename="secret.txt:x.png"/></material>
        </visual></link></robot>""",
    )
    robot = build_robot(urdf, environ={})
    assert robot["files"] == {}
    (miss,) = robot["model"]["missing"]
    assert miss["kind"] == "texture" and miss["uri"] == "secret.txt:x.png"


# -- ADR 0029 decision 6: never the network, only the project and its packages, caps ------


def _no_filesystem(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    import os
    import pathlib

    def spy(name):
        def boom(*_a, **_k):
            calls.append(name)
            raise AssertionError(f"filesystem call: {name}")

        return boom

    for name in ("resolve", "stat", "is_file", "is_dir", "exists", "iterdir", "read_bytes"):
        monkeypatch.setattr(pathlib.Path, name, spy(f"Path.{name}"))
    for name in ("stat", "lstat", "scandir", "listdir"):
        monkeypatch.setattr(os, name, spy(f"os.{name}"))
    monkeypatch.setattr(os.path, "realpath", spy("os.path.realpath"))
    return calls


@pytest.mark.skipif(os.name != "nt", reason="Windows path forms")
@pytest.mark.parametrize(
    ("uri", "cause"),
    [
        (r"\\attacker\share\x.stl", "a network path is never read"),
        ("//attacker/share/x.stl", "a network path is never read"),
        ("file://attacker/share/x.stl", "a network path is never read"),
        ("file:////attacker/share/x.stl", "a network path is never read"),
        (r"\\?\UNC\attacker\share\x.stl", "a device path is never read"),
        (r"\\.\pipe\x", "a device path is never read"),
        ("meshes/NUL.stl", "a device name is never read"),
        ("secret.txt:x.png", "a stream name is never read"),
        (r"package://arm_description/\\attacker\share\x.stl", "a network path is never read"),
        ("package://arm_description///attacker/share/x.stl", "a network path is never read"),
        # review round 2: NT object paths reach a share past any blocklist
        (r"\??\UNC\attacker\share\x.stl", "a device path is never read"),
        ("/??/UNC/attacker/share/x.stl", "a device path is never read"),
        ("file:///%3F%3F/UNC/attacker/share/x.stl", "a device path is never read"),
        (r"package://arm_description/\??\UNC\attacker\x.stl", "a device path is never read"),
        (r"\Device\HarddiskVolume1\x.stl", "a rooted path that is not a drive path is never read"),
        ("/work/x.stl", "a rooted path that is not a drive path is never read"),
        ("C:x.stl", "a rooted path that is not a drive path is never read"),
    ],
)
def test_a_network_or_device_reference_never_touches_the_filesystem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, uri: str, cause: str
):
    urdf = write(tmp_path / "arm.urdf", ARM)
    res = PackageResolver(urdf, environ={})
    calls = _no_filesystem(monkeypatch)
    hit = res.resolve(uri)
    assert (hit.path, hit.cause) == (None, cause)
    assert calls == []


@pytest.mark.skipif(os.name != "nt", reason="Windows path forms")
def test_network_package_paths_are_never_searched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    urdf = write(tmp_path / "arm.urdf", ARM)
    res = PackageResolver(
        urdf,
        package_paths={"gripper": r"\\attacker\share\gripper"},
        environ={"ROS_PACKAGE_PATH": r"\\attacker\ros"},
    )
    assert res.by_name == {} and res.ros_paths == []
    res2 = PackageResolver(urdf, package_paths=["//attacker/share"], environ={})
    assert res2.folders == []


def test_a_package_folder_outside_the_project_is_in_scope(tmp_path: Path):
    """A package found outside the project (package_paths, ROS) serves its own files."""
    pkg = package(tmp_path / "ros" / "gripper", "gripper")
    stl(pkg / "meshes" / "f.stl")
    stray = stl(tmp_path / "ros" / "stray.stl")
    f_uri = (pkg / "meshes" / "f.stl").as_uri()
    urdf = write(
        tmp_path / "proj" / "r.urdf",
        f"""<robot name="r"><link name="a">
          <visual><geometry><mesh filename="package://gripper/meshes/f.stl"/></geometry></visual>
          <visual><geometry><mesh filename="{f_uri}"/></geometry></visual>
          <visual><geometry><mesh filename="{stray.as_uri()}"/></geometry></visual>
        </link></robot>""",
    )
    robot = build_robot(
        urdf, environ={}, search_roots=[tmp_path / "proj"], package_paths={"gripper": str(pkg)}
    )
    assert list(robot["files"].values()) == [str((pkg / "meshes" / "f.stl").resolve())]
    assert [m["cause"] for m in robot["model"]["missing"]] == [
        "outside the project and its packages"
    ]
    assert str(pkg.resolve()) in robot["scope"]


def test_package_paths_never_take_an_absolute_path_inside(tmp_path: Path):
    pkg = package(tmp_path / "ws" / "arm_description", "arm_description")
    urdf = write(pkg / "urdf" / "arm.urdf", ARM)
    elsewhere = stl(tmp_path / "elsewhere.stl")
    res = PackageResolver(urdf, environ={})
    hit = res.resolve(f"package://arm_description/{elsewhere}")
    assert hit.path is None and hit.cause.startswith("not in package")
    # a rooted path with no drive: on Windows no path form the guard accepts, refused by
    # its text; on POSIX it is the absolute path above again, outside the package
    hit = res.resolve("package://arm_description//etc/x")
    assert hit.path is None
    if os.name == "nt":
        assert hit.cause.endswith("is never read")
    else:
        assert hit.cause.startswith("not in package")


def test_a_rooted_path_in_a_package_reference_is_never_looked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Whatever the platform calls ``package://pkg//etc/x``, nothing asks the disk for it."""
    pkg = package(tmp_path / "ws" / "arm_description", "arm_description")
    urdf = write(pkg / "urdf" / "arm.urdf", ARM)
    res = PackageResolver(urdf, environ={})
    assert res.find_package("arm_description") is not None  # the search is done before the spy
    asked: list[str] = []
    real = Path.stat

    def spy(self, *a, **k):
        asked.append(str(self))
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "stat", spy)
    hit = res.resolve("package://arm_description//etc/x")
    assert hit.path is None and not [p for p in asked if p.replace("\\", "/").endswith("etc/x")]


def test_references_past_the_cap_are_listed_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import specto_readers.urdf as urdf_mod

    monkeypatch.setattr(urdf_mod, "MAX_REFERENCES", 2)
    for n in range(3):
        stl(tmp_path / f"m{n}.stl")
    body = "".join(
        f'<visual><geometry><mesh filename="m{n}.stl"/></geometry></visual>' for n in range(3)
    )
    urdf = write(tmp_path / "c.urdf", f'<robot name="c"><link name="a">{body}</link></robot>')
    robot = build_robot(urdf, environ={})
    assert len(robot["files"]) == 2
    assert robot["model"]["missing"] == [
        {
            "link": "a",
            "kind": "visual",
            "uri": "m2.stl",
            "cause": "over 2 mesh and texture references",
        }
    ]


def test_dae_conversions_past_the_cap_are_listed_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import specto_readers.urdf as urdf_mod

    converted: list[str] = []

    def fake(path, cache_dir, *, beside=True):
        converted.append(path)
        glb = stl(Path(cache_dir) / (Path(path).stem + ".glb"))
        return str(glb), None

    monkeypatch.setattr(urdf_mod, "MAX_DAE_CONVERSIONS", 1)
    monkeypatch.setattr(urdf_mod, "dae_source", fake)
    for n in range(2):
        stl(tmp_path / f"d{n}.dae")
    body = "".join(
        f'<visual><geometry><mesh filename="d{n}.dae"/></geometry></visual>' for n in (0, 0, 1)
    )
    urdf = write(tmp_path / "d.urdf", f'<robot name="d"><link name="a">{body}</link></robot>')
    robot = build_robot(urdf, environ={}, cache_dir=tmp_path / "cache")
    assert len(converted) == 1  # d0 once, though used twice
    assert [m["cause"] for m in robot["model"]["missing"]] == ["over 1 DAE conversions"]


def test_one_search_budget_for_every_package_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import specto_readers.urdf as urdf_mod

    monkeypatch.setattr(urdf_mod, "SEARCH_MAX_DIRS", 3)
    proj = tmp_path / "proj"
    for n in range(6):
        (proj / f"d{n}").mkdir(parents=True)
    urdf = write(proj / "arm.urdf", ARM)
    res = PackageResolver(urdf, search_roots=[proj], environ={})
    assert res.find_package("nope_a") is None
    assert res.budget.spent and res.budget.left == 0
    hit = res.resolve("package://nope_b/x.stl")
    assert hit.cause == "package `nope_b` not found (the search budget of 3 folders is spent)"


def test_a_dae_outside_the_project_converts_into_the_cache_only(tmp_path: Path):
    from mesh_samples import write_dae

    pkg = package(tmp_path / "ros" / "arm_meshes", "arm_meshes")
    write_dae(pkg / "body.dae")
    write_dae(tmp_path / "proj" / "inside.dae")
    urdf = write(
        tmp_path / "proj" / "d.urdf",
        """<robot name="d"><link name="a">
             <visual><geometry><mesh filename="package://arm_meshes/body.dae"/></geometry></visual>
             <visual><geometry><mesh filename="inside.dae"/></geometry></visual>
           </link></robot>""",
    )
    robot = build_robot(
        urdf,
        environ={},
        search_roots=[tmp_path / "proj"],
        package_paths={"arm_meshes": str(pkg)},
        cache_dir=tmp_path / "cache",
    )
    files = list(robot["files"].values())
    assert len(files) == 2 and robot["model"]["missing"] == []
    assert not (pkg / "body.dae.glb").exists()  # never beside a source outside the project
    assert Path(files[0]).is_relative_to((tmp_path / "cache").resolve())
    assert sorted(robot["converted"]) == sorted(files)  # both GLBs, the cached one too
    assert (tmp_path / "proj" / "inside.dae.glb").exists()  # in the project: beside, as SPEC-42


# -- review round 2: package names, folder hits, scope before existence, the budget -----------


@pytest.mark.parametrize("name", ["..", ".", "a.", "a ", "a/b", "1abc", "", "-x"])
def test_a_package_name_is_a_plain_name(tmp_path: Path, name: str):
    """A package named ``..`` would widen the scope to the folder above (a folder of
    packages, AMENT's share): a name must match ``[A-Za-z][A-Za-z0-9_-]*``."""
    shelf = tmp_path / "shelf"
    (shelf / "x").mkdir(parents=True)
    urdf = write(tmp_path / "proj" / "arm.urdf", ARM)
    res = PackageResolver(
        urdf,
        package_paths=[str(shelf / "x")],
        environ={"AMENT_PREFIX_PATH": str(tmp_path / "install" / "x")},
    )
    assert res.find_package(name) is None
    assert res.folder(name) is None


def test_a_folder_named_for_a_package_needs_its_package_xml(tmp_path: Path):
    shelf = tmp_path / "shelf"
    stl(shelf / "gripper" / "meshes" / "f.stl")  # no package.xml
    stl(tmp_path / "install" / "share" / "gripper" / "f.stl")
    urdf = write(tmp_path / "proj" / "arm.urdf", ARM)
    res = PackageResolver(
        urdf,
        package_paths=[str(shelf)],
        environ={"AMENT_PREFIX_PATH": str(tmp_path / "install")},
    )
    assert res.find_package("gripper") is None


def test_an_absolute_reference_outside_the_scope_never_says_whether_it_exists(tmp_path: Path):
    real = stl(tmp_path / "elsewhere" / "real.stl")
    gone = tmp_path / "elsewhere" / "gone.stl"
    urdf = write(
        tmp_path / "proj" / "r.urdf",
        f"""<robot name="r"><link name="a">
          <visual><geometry><mesh filename="{real}"/></geometry></visual>
          <visual><geometry><mesh filename="{gone}"/></geometry></visual>
          <visual><geometry><mesh filename="nope.stl"/></geometry></visual>
        </link></robot>""",
    )
    robot = build_robot(urdf, environ={})
    assert [m["cause"] for m in robot["model"]["missing"]] == [
        "outside the project and its packages",
        "outside the project and its packages",
        "not found next to the URDF",
    ]


def test_every_folder_probe_is_charged_to_the_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import specto_readers.urdf as urdf_mod

    monkeypatch.setattr(urdf_mod, "SEARCH_MAX_DIRS", 2)
    deep = tmp_path / "a" / "b" / "c" / "d"
    urdf = write(deep / "arm.urdf", ARM)
    res = PackageResolver(urdf, environ={})
    # the walk up from the URDF alone has more parents than the budget
    assert res.find_package("nowhere") is None
    assert res.budget.spent and res.budget.left == 0
    # an AMENT probe is charged too: nothing is left for it
    package(tmp_path / "install" / "share" / "late", "late")
    res2 = PackageResolver(urdf, environ={"AMENT_PREFIX_PATH": str(tmp_path / "install")})
    res2.budget.left = 0
    assert res2.find_package("late") is None


def test_a_reference_outside_the_scope_is_judged_before_anything_resolves_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """SPEC-43.1 review 3: ``resolve`` called ``target.resolve()`` (the disk; on a mapped
    network drive, traffic) before the scope test. An absolute or relative reference
    whose text already lies outside the scope is ``Cause.OUTSIDE`` without a filesystem call."""
    import os
    import pathlib

    from specto_readers.urdf import Cause

    proj = tmp_path / "proj"
    urdf = write(proj / "r.urdf", '<robot name="r"><link name="a"/></robot>')
    res = PackageResolver(urdf, environ={})
    calls: list[str] = []

    def trapped(real):
        def call(*a, **k):
            if any("elsewhere" in str(x) for x in a):
                calls.append(str(a[0]))
                raise AssertionError(f"a filesystem call on {a[0]}")
            return real(*a, **k)

        return call

    for name in ("resolve", "is_file", "exists", "stat"):
        monkeypatch.setattr(pathlib.Path, name, trapped(getattr(pathlib.Path, name)))
    for name in ("realpath",):
        monkeypatch.setattr(os.path, name, trapped(getattr(os.path, name)))
    monkeypatch.setattr(os, "stat", trapped(os.stat))
    scope = [str(proj.resolve())]
    try:
        hits = [
            res.resolve(str(tmp_path / "elsewhere" / "x.stl"), scope),
            res.resolve((tmp_path / "elsewhere" / "y.stl").as_uri(), scope),
            res.resolve("../elsewhere/z.stl", scope),
        ]
    finally:
        monkeypatch.undo()
    assert calls == []
    assert [h.cause for h in hits] == [Cause.OUTSIDE] * 3


def test_a_package_paths_mapping_needs_a_package_xml_naming_the_package(tmp_path: Path):
    """SPEC-43.1 review 3: ``{pkg: folder}`` took any folder as the package, so someone
    else's canvas could widen the scope to any folder (``{"x": "C:/Users/me"}``). The
    mapping form now needs a package.xml naming the package there, as the folder form
    does."""
    plain = tmp_path / "home"
    stl(plain / "secret.stl")
    other = package(tmp_path / "other", "not_gripper")
    good = package(tmp_path / "ws" / "gripper", "gripper")
    urdf = write(tmp_path / "proj" / "r.urdf", '<robot name="r"><link name="a"/></robot>')
    res = PackageResolver(
        urdf,
        package_paths={"x": str(plain), "gripper2": str(other), "gripper": str(good)},
        environ={},
    )
    assert res.find_package("x") is None
    assert res.find_package("gripper2") is None
    assert res.find_package("gripper") == (good.resolve(), "package_paths")
