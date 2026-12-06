"""MuJoCo's MJCF as the urdf view's robot model (ADR 0036): a second reader beside
``specto_readers.urdf``, feeding the same host/page contract (ADR 0029).

``mjcf_model(root, path, scope=...)`` takes the parsed ``<mujoco>`` element of the model
file (``urdf.build_robot`` reads it, through the same DOCTYPE and entity refusal, and
resolves the files afterwards) and returns the contract's model, files unresolved, with a
``notes`` list of what the model holds that is not shown. Standard library only; nothing
of MuJoCo is imported, and nothing is simulated: this is the model at rest and its
joints.

What is read:

- ``<include file>`` anywhere, the file relative to the main model file's folder (MuJoCo's
  rule), each file once, at most ``MAX_INCLUDES``, never outside ``scope`` (the project);
  an include that cannot be read is an error, since the model is not whole without it;
- ``<compiler>``: ``angle`` (degree by default), ``eulerseq``, ``autolimits``,
  ``meshdir``, ``texturedir``, ``assetdir``, ``strippath``;
- ``<default>`` classes, nested, with ``class`` and ``childclass``, for ``geom``,
  ``joint``, ``mesh`` and ``material``;
- ``<asset>``: ``mesh`` files with their ``scale``, ``refpos`` and ``refquat``,
  ``material`` colours and 2D ``texture`` files;
- the body tree, ``<frame>`` included, with every orientation form (``quat``,
  ``axisangle``, ``euler``, ``xyaxes``, ``zaxis``) and a geom's ``fromto``;
- ``<equality><joint>`` with a linear ``polycoef``, as a mimic joint.

How MJCF maps onto the model (a tree of links, one joint each):

- the world body is the root link ``world``; a body is a link;
- a body's joints become a chain: one joint per MJCF joint, in the order written, with a
  link without geometry (``<body>__<joint>``) between two of them; a body without a joint
  hangs on a ``fixed`` joint (``<body>_fixed``). A link's frame is its body's frame moved
  to its last joint's ``pos``, since the model's joints turn about their child link's
  origin; the body's geoms, inertial and child bodies are placed from there;
- ``hinge`` is ``revolute`` (``continuous`` without a range), ``slide`` is ``prismatic``,
  ``free`` is ``floating`` and ``ball`` is ``ball``; the last two get no slider. Values
  are MuJoCo's qpos, radians and metres: a joint's ``ref`` is taken into its origin, so
  the model drawn at a joint's ``ref`` is the model as written;
- a geom is a visual when its ``group`` is 0, 1 or 2 (what MuJoCo's viewer shows by
  default) and a collision when its ``contype`` or ``conaffinity`` is not 0; one that is
  neither is left out. ``box``, ``sphere``, ``cylinder``, ``capsule``, ``ellipsoid`` and
  ``mesh`` geoms are shown; ``plane``, ``hfield`` and ``sdf`` geoms are not (a note);
- a geom's colour is its ``rgba`` when it sets one, else its material's, else MuJoCo's
  grey.

Not read: actuators, tendons, sensors, sites, cameras, lights, keyframes, contact pairs,
``<replicate>``, ``<attach>``, ``<composite>`` and ``<flexcomp>`` (the last four add
bodies; each is a note).
"""

from __future__ import annotations

import math
import os
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from specto_core.pathguard import path_refusal, under

from .urdf import MAX_BYTES, MESH_EXTS, UrdfError, _numbers, safe_xml

#: the files one model may include, and how deep its elements may nest
MAX_INCLUDES = 64
MAX_DEPTH = 200
#: the root link: MuJoCo's world body
WORLD = "world"
#: the geom groups MuJoCo's viewer shows by default
VISIBLE_GROUPS = (0, 1, 2)
#: MuJoCo's default geom colour; a geom that keeps it takes its material's
DEFAULT_RGBA = [0.5, 0.5, 0.5, 1.0]
#: elements that add bodies or geometry Specto does not build
UNBUILT = ("replicate", "attach", "composite", "flexcomp")
#: geom types with no shape here
UNSHOWN_GEOMS = ("plane", "hfield", "sdf")
#: elements a defaults class is kept for
DEFAULTED = ("geom", "joint", "mesh", "material")

Vec = list[float]
Quat = tuple[float, float, float, float]  # w x y z, MuJoCo's order
Pose = tuple[Vec, Quat]
IDENTITY_Q: Quat = (1.0, 0.0, 0.0, 0.0)
ZERO: Vec = [0.0, 0.0, 0.0]
IDENTITY: Pose = (ZERO, IDENTITY_Q)


class MjcfError(UrdfError):
    """The file is not an MJCF model Specto can read."""


# -- rotations -----------------------------------------------------------------------------


def _qmul(a: Quat, b: Quat) -> Quat:
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def _qconj(q: Quat) -> Quat:
    return (q[0], -q[1], -q[2], -q[3])


def _rotate(q: Quat, v: Sequence[float]) -> Vec:
    _w, x, y, z = _qmul(_qmul(q, (0.0, v[0], v[1], v[2])), _qconj(q))
    return [x, y, z]


def _unit(v: Sequence[float], what: str) -> Vec:
    n = math.sqrt(sum(c * c for c in v))
    if n < 1e-12:
        raise MjcfError(f"{what} has no length")
    return [c / n for c in v]


def _cross(a: Sequence[float], b: Sequence[float]) -> Vec:
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _axis_angle(axis: Sequence[float], angle: float) -> Quat:
    s = math.sin(angle / 2.0)
    return (math.cos(angle / 2.0), axis[0] * s, axis[1] * s, axis[2] * s)


def _z_to(v: Sequence[float], what: str) -> Quat:
    """The smallest turn taking +Z onto ``v`` (MJCF's ``zaxis``, and ``fromto``)."""
    z = _unit(v, what)
    axis = _cross([0.0, 0.0, 1.0], z)
    s = math.sqrt(sum(c * c for c in axis))
    axis = [1.0, 0.0, 0.0] if s < 1e-10 else [c / s for c in axis]
    return _axis_angle(axis, math.atan2(s, z[2]))


def _from_axes(x: Vec, y: Vec, z: Vec) -> Quat:
    """The rotation whose columns are ``x``, ``y`` and ``z`` (orthonormal)."""
    m00, m10, m20 = x
    m01, m11, m21 = y
    m02, m12, m22 = z
    trace = m00 + m11 + m22
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2.0
        q = (0.25 * s, (m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s)
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        q = ((m21 - m12) / s, 0.25 * s, (m01 + m10) / s, (m02 + m20) / s)
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        q = ((m02 - m20) / s, (m01 + m10) / s, 0.25 * s, (m12 + m21) / s)
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        q = ((m10 - m01) / s, (m02 + m20) / s, (m12 + m21) / s, 0.25 * s)
    return q


def _rpy(q: Quat) -> Vec:
    """``q`` as URDF's roll, pitch and yaw (turns about the fixed X, Y, then Z axes)."""
    w, x, y, z = q
    r20 = 2.0 * (x * z - w * y)
    sp = max(-1.0, min(1.0, -r20))
    if abs(sp) > 1.0 - 1e-12:  # the pitch is a quarter turn: roll and yaw share an axis
        r01 = 2.0 * (x * y - w * z)
        r11 = 1.0 - 2.0 * (x * x + z * z)
        return [0.0, math.copysign(math.pi / 2.0, sp), math.atan2(-r01, r11)]
    r21 = 2.0 * (y * z + w * x)
    r22 = 1.0 - 2.0 * (x * x + y * y)
    r10 = 2.0 * (x * y + w * z)
    r00 = 1.0 - 2.0 * (y * y + z * z)
    return [math.atan2(r21, r22), math.asin(sp), math.atan2(r10, r00)]


def _compose(a: Pose, b: Pose) -> Pose:
    """``b`` given in ``a``'s frame, in the frame ``a`` is given in."""
    moved = _rotate(a[1], b[0])
    return ([a[0][i] + moved[i] for i in range(3)], _qmul(a[1], b[1]))


def _shift(v: Sequence[float]) -> Pose:
    return ([float(c) for c in v], IDENTITY_Q)


def _origin(pose: Pose) -> dict[str, Vec]:
    return {"xyz": [_clean(c) for c in pose[0]], "rpy": [_clean(c) for c in _rpy(pose[1])]}


def _clean(v: float) -> float:
    """A float without the rounding dust of the rotations (and never ``-0.0``)."""
    r = round(v, 12)
    return 0.0 if r == 0 else r


# -- the document: includes, compiler, defaults ------------------------------------------------


@dataclass
class _Includes:
    main: Path
    scope: list[Path]
    seen: set[str] = field(default_factory=set)

    def load(self, text: str | None, by: str) -> ET.Element:
        """The root element of the file an ``<include>`` names."""
        ref = (text or "").strip()
        if not ref:
            raise MjcfError(f"an <include> in {by} names no file")
        refused = path_refusal(ref)
        if refused:
            raise MjcfError(f"include `{ref}`: {refused} is never read")
        target = Path(ref) if os.path.isabs(ref) else self.main.parent / ref
        # the text first (abspath is lexical), then the resolved path (links)
        if not under(os.path.abspath(target), self.scope):
            raise MjcfError(f"include `{ref}` is outside the project")
        real = target.resolve()
        if not under(real, self.scope):
            raise MjcfError(f"include `{ref}` is outside the project")
        key = os.path.normcase(str(real))
        if key in self.seen:
            raise MjcfError(f"`{ref}` is included twice (MuJoCo allows a file once)")
        if len(self.seen) > MAX_INCLUDES:
            raise MjcfError(f"over {MAX_INCLUDES} included files")
        self.seen.add(key)
        try:
            if not real.is_file():
                raise MjcfError(f"include `{ref}` not found next to {self.main.name}")
            if real.stat().st_size > MAX_BYTES:
                raise MjcfError(f"include `{ref}` is over {MAX_BYTES // (1024 * 1024)} MB")
            data = real.read_bytes()
        except OSError as e:
            raise MjcfError(f"cannot read include `{ref}`: {e.strerror or e}") from None
        return safe_xml(data, real.name, "an MJCF")


def _expand(el: ET.Element, includes: _Includes, by: str, depth: int = 0) -> None:
    """Every ``<include>`` under ``el`` replaced by what its file's root element holds."""
    if depth > MAX_DEPTH:
        raise MjcfError(f"{by} nests elements over {MAX_DEPTH} deep")
    out: list[ET.Element] = []
    for child in list(el):
        if child.tag == "include":
            root = includes.load(child.get("file"), by)
            _expand(root, includes, child.get("file") or by, depth + 1)
            out.extend(list(root))
        else:
            _expand(child, includes, by, depth + 1)
            out.append(child)
    el[:] = out


def _flag(attrs: dict[str, str], name: str, default: bool, what: str) -> bool:
    raw = attrs.get(name)
    if raw is None:
        return default
    if raw.strip() not in ("true", "false"):
        raise MjcfError(f"{what} {name} is {raw!r}; MJCF's are true and false")
    return raw.strip() == "true"


@dataclass
class _Compiler:
    degree: bool = True
    eulerseq: str = "xyz"
    autolimits: bool = True
    meshdir: str = ""
    texturedir: str = ""
    strippath: bool = False

    @classmethod
    def read(cls, root: ET.Element) -> _Compiler:
        attrs: dict[str, str] = {}
        for el in root.findall("compiler"):
            attrs.update(el.attrib)
        angle = attrs.get("angle", "degree").strip()
        if angle not in ("degree", "radian"):
            raise MjcfError(f"<compiler angle> is {angle!r}; MJCF's are degree and radian")
        seq = attrs.get("eulerseq", "xyz").strip()
        if len(seq) != 3 or any(c not in "xyzXYZ" for c in seq):
            raise MjcfError(f"<compiler eulerseq> is {seq!r}; three of x, y, z, X, Y, Z")
        if attrs.get("coordinate", "local").strip() != "local":
            raise MjcfError(
                "<compiler coordinate> is global, which MuJoCo itself no longer reads; "
                "load and save the model with MuJoCo 2.3.3 or older"
            )
        assets = attrs.get("assetdir", "")
        return cls(
            degree=angle == "degree",
            eulerseq=seq,
            autolimits=_flag(attrs, "autolimits", True, "<compiler>"),
            meshdir=attrs.get("meshdir", assets).strip(),
            texturedir=attrs.get("texturedir", assets).strip(),
            strippath=_flag(attrs, "strippath", False, "<compiler>"),
        )

    def angle(self, value: float) -> float:
        return math.radians(value) if self.degree else value

    def file(self, name: str, folder: str) -> str:
        """An asset's file as the reference the resolver takes: MuJoCo's rule (an
        absolute name as it is, else under ``folder``, itself absolute or relative to
        the model file)."""
        text = name.strip().replace("\\", "/")
        if self.strippath:
            text = PurePosixPath(text).name
        if os.path.isabs(text) or PurePosixPath(text).is_absolute() or not folder:
            return text
        return folder.replace("\\", "/").rstrip("/") + "/" + text


Settings = dict[str, dict[str, str]]


def _defaults(root: ET.Element) -> dict[str, Settings]:
    """``{class: {element: attributes}}``: each class starts as a copy of the one it is
    nested in; the top one is ``main`` unless it names itself."""
    classes: dict[str, Settings] = {"main": {tag: {} for tag in DEFAULTED}}

    def read(el: ET.Element, name: str, base: Settings, depth: int) -> None:
        if depth > MAX_DEPTH:
            raise MjcfError(f"<default> classes nest over {MAX_DEPTH} deep")
        own = {tag: dict(attrs) for tag, attrs in base.items()}
        for child in el:
            if child.tag in own:
                own[child.tag].update(child.attrib)
        classes[name] = own
        for child in el:
            if child.tag != "default":
                continue
            cname = (child.get("class") or "").strip()
            if not cname:
                raise MjcfError("a nested <default> has no class")
            if cname in classes:
                raise MjcfError(f"two <default> classes are named {cname!r}")
            read(child, cname, own, depth + 1)

    for el in root.findall("default"):
        name = (el.get("class") or "").strip() or "main"
        read(el, name, classes.get(name, classes["main"]), 0)
        classes["main"] = classes[name]  # the top class, whatever it calls itself
    return classes


# -- the model --------------------------------------------------------------------------------


@dataclass
class _Joint:
    """One MJCF joint of a body, in the body's frame."""

    name: str | None
    kind: str  # hinge, slide, ball, free
    pos: Vec
    axis: Vec
    attrs: dict[str, str]
    what: str


@dataclass
class _Model:
    compiler: _Compiler
    classes: dict[str, Settings]
    meshes: dict[str, dict[str, Any]] = field(default_factory=dict)
    materials: dict[str, dict[str, Any]] = field(default_factory=dict)
    textures: dict[str, str | None] = field(default_factory=dict)
    links: list[dict[str, Any]] = field(default_factory=list)
    joints: list[dict[str, Any]] = field(default_factory=list)
    link_names: set[str] = field(default_factory=set)
    joint_names: set[str] = field(default_factory=set)
    refs: dict[str, float] = field(default_factory=dict)  # joint -> its ref
    unshown: dict[str, int] = field(default_factory=dict)
    bodies: int = 0

    # ---- attributes ----
    def attrs(self, el: ET.Element, childclass: str | None, what: str) -> dict[str, str]:
        """``el``'s attributes over its defaults class's (its own ``class``, else the
        nearest ``childclass``, else ``main``)."""
        cname = (el.get("class") or "").strip() or childclass or "main"
        settings = self.classes.get(cname)
        if settings is None:
            raise MjcfError(f"{what} names the class {cname!r}, which no <default> defines")
        return {**settings.get(el.tag, {}), **el.attrib}

    def quat(self, attrs: dict[str, str], what: str) -> Quat:
        """The orientation ``attrs`` gives, by whichever of MJCF's five forms."""
        c = self.compiler
        if "quat" in attrs:
            w, x, y, z = _numbers(attrs["quat"], 4, f"{what} quat")
            n = math.sqrt(w * w + x * x + y * y + z * z)
            if n < 1e-12:
                raise MjcfError(f"{what} quat has no length")
            return (w / n, x / n, y / n, z / n)
        if "axisangle" in attrs:
            x, y, z, a = _numbers(attrs["axisangle"], 4, f"{what} axisangle")
            return _axis_angle(_unit([x, y, z], f"{what} axisangle"), c.angle(a))
        if "euler" in attrs:
            q = IDENTITY_Q
            for letter, value in zip(
                c.eulerseq, _numbers(attrs["euler"], 3, f"{what} euler"), strict=True
            ):
                axis = [float(letter.lower() == k) for k in "xyz"]
                turn = _axis_angle(axis, c.angle(value))
                # a lower-case axis turns with the frame, an upper-case one stays the parent's
                q = _qmul(q, turn) if letter.islower() else _qmul(turn, q)
            return q
        if "xyaxes" in attrs:
            v = _numbers(attrs["xyaxes"], 6, f"{what} xyaxes")
            x = _unit(v[:3], f"{what} xyaxes")
            d = sum(x[i] * v[3 + i] for i in range(3))
            y = _unit([v[3 + i] - d * x[i] for i in range(3)], f"{what} xyaxes")
            return _from_axes(x, y, _cross(x, y))
        if "zaxis" in attrs:
            return _z_to(_numbers(attrs["zaxis"], 3, f"{what} zaxis"), f"{what} zaxis")
        return IDENTITY_Q

    def pose(self, attrs: dict[str, str], what: str) -> Pose:
        pos = _numbers(attrs["pos"], 3, f"{what} pos") if "pos" in attrs else list(ZERO)
        return (pos, self.quat(attrs, what))

    # ---- names ----
    def link(self, name: str) -> dict[str, Any]:
        name = _fresh(name, self.link_names)
        link = {"name": name, "visuals": [], "collisions": [], "inertial": None}
        self.links.append(link)
        return link

    def joint(self, name: str, kind: str, parent: str, child: str, origin: Pose) -> dict[str, Any]:
        joint = {
            "name": _fresh(name, self.joint_names),
            "type": kind,
            "parent": parent,
            "child": child,
            "origin": _origin(origin),
            "axis": [0.0, 0.0, 1.0],
            "limit": None,
            "mimic": None,
            "dynamics": None,
        }
        self.joints.append(joint)
        return joint

    def note_unshown(self, what: str) -> None:
        self.unshown[what] = self.unshown.get(what, 0) + 1

    # ---- assets ----
    def read_assets(self, root: ET.Element) -> None:
        c = self.compiler
        for asset in root.findall("asset"):
            for el in asset:
                if el.tag == "texture":
                    file = (el.get("file") or "").strip()
                    name = (el.get("name") or "").strip() or PurePosixPath(file).stem
                    flat = (el.get("type") or "cube").strip() == "2d"
                    if name:
                        self.textures[name] = c.file(file, c.texturedir) if file and flat else None
        for asset in root.findall("asset"):
            for el in asset:
                if el.tag == "mesh":
                    self._mesh(el)
                elif el.tag == "material":
                    self._material(el)

    def _mesh(self, el: ET.Element) -> None:
        attrs = self.attrs(el, None, "a <mesh>")
        file = (attrs.get("file") or "").strip()
        name = (attrs.get("name") or "").strip() or PurePosixPath(file.replace("\\", "/")).stem
        if not name:
            raise MjcfError("a <mesh> has neither a name nor a file")
        what = f"mesh {name}"
        scale = _numbers(attrs["scale"], 3, f"{what} scale") if "scale" in attrs else [1.0] * 3
        refpos = _numbers(attrs["refpos"], 3, f"{what} refpos") if "refpos" in attrs else ZERO
        refquat = self.quat({"quat": attrs["refquat"]}, what) if "refquat" in attrs else IDENTITY_Q
        # MuJoCo's vertex is scale * R^T (v - refpos): outside the scale that is the turn
        # R^T and the shift -scale * R^T refpos (exact unless a turn meets an uneven scale)
        turn = _qconj(refquat)
        moved = _rotate(turn, refpos)
        self.meshes[name] = {
            "uri": self.compiler.file(file, self.compiler.meshdir) if file else None,
            "scale": scale,
            "pose": ([-scale[i] * moved[i] for i in range(3)], turn),
        }

    def _material(self, el: ET.Element) -> None:
        attrs = self.attrs(el, None, "a <material>")
        name = (attrs.get("name") or "").strip()
        if not name:
            raise MjcfError("a <material> has no name")
        rgba = (
            _numbers(attrs["rgba"], 4, f"material {name} rgba")
            if "rgba" in attrs
            else [1.0, 1.0, 1.0, 1.0]
        )
        texture = (attrs.get("texture") or "").strip()
        if texture and texture not in self.textures:
            raise MjcfError(f"material {name} names the texture {texture!r}, not in the model")
        self.materials[name] = {"rgba": rgba, "texture": self.textures.get(texture)}

    # ---- the body tree ----
    def body(
        self,
        el: ET.Element,
        parent: str,
        parent_offset: Vec,
        pose: Pose,
        childclass: str | None,
        depth: int,
    ) -> None:
        """The link (and joints) of one ``<body>``, whose frame is ``pose`` in its
        parent body's frame; ``parent`` is that body's link, whose frame is the body's
        moved by ``parent_offset``."""
        if depth > MAX_DEPTH:
            raise MjcfError(f"bodies nest over {MAX_DEPTH} deep")
        self.bodies += 1
        name = (el.get("name") or "").strip() or f"body{self.bodies}"
        childclass = (el.get("childclass") or "").strip() or childclass
        found: list[_Joint] = []
        self._joints(el, IDENTITY, childclass, f"body {name}", found, 0)
        # the body's frame in its parent's link frame, then joint by joint to its own link
        at: Pose = _compose(_shift([-c for c in parent_offset]), pose)
        anchor = list(ZERO)
        link: dict[str, Any] | None = None
        for k, j in enumerate(found):
            last = k == len(found) - 1
            origin = _compose(at, _shift([j.pos[i] - anchor[i] for i in range(3)]))
            jname = j.name or (f"{name}_joint{k + 1}" if len(found) > 1 else f"{name}_joint")
            child = self.link(name if last else f"{name}__{jname}")
            self._joint(j, jname, parent, child["name"], origin)
            parent, at, anchor, link = child["name"], IDENTITY, j.pos, child
        if link is None:
            link = self.link(name)
            self.joint(f"{name}_fixed", "fixed", parent, link["name"], at)
        self._contents(el, link, anchor, IDENTITY, childclass, f"body {name}", depth)

    def _joints(
        self,
        el: ET.Element,
        frame: Pose,
        childclass: str | None,
        what: str,
        out: list[_Joint],
        depth: int,
    ) -> None:
        """The joints of a body, those inside its ``<frame>`` elements included."""
        if depth > MAX_DEPTH:
            raise MjcfError(f"{what} nests frames over {MAX_DEPTH} deep")
        for child in el:
            if child.tag == "frame":
                inner = _compose(frame, self.pose(child.attrib, f"a frame of {what}"))
                cc = (child.get("childclass") or "").strip() or childclass
                self._joints(child, inner, cc, what, out, depth + 1)
            elif child.tag == "freejoint":
                name = (child.get("name") or "").strip() or None
                out.append(_Joint(name, "free", list(ZERO), [0.0, 0.0, 1.0], {}, what))
            elif child.tag == "joint":
                attrs = self.attrs(child, childclass, f"a joint of {what}")
                name = (attrs.get("name") or "").strip() or None
                jwhat = f"joint {name}" if name else f"a joint of {what}"
                kind = (attrs.get("type") or "hinge").strip()
                if kind not in ("hinge", "slide", "ball", "free"):
                    raise MjcfError(
                        f"{jwhat} has type {kind!r}; MJCF's are hinge, slide, ball, free"
                    )
                pos = _numbers(attrs["pos"], 3, f"{jwhat} pos") if "pos" in attrs else list(ZERO)
                axis = (
                    _numbers(attrs["axis"], 3, f"{jwhat} axis")
                    if "axis" in attrs
                    else [0.0, 0.0, 1.0]
                )
                if kind == "free":
                    pos = list(ZERO)
                else:
                    pos = _compose(frame, _shift(pos))[0]
                    axis = _rotate(frame[1], _unit(axis, f"{jwhat} axis"))
                out.append(_Joint(name, kind, pos, axis, attrs, jwhat))

    def _joint(self, j: _Joint, name: str, parent: str, child: str, origin: Pose) -> None:
        c = self.compiler
        a = j.attrs
        ref = 0.0
        if j.kind in ("hinge", "slide") and "ref" in a:
            ref = _numbers(a["ref"], 1, f"{j.what} ref")[0]
            ref = c.angle(ref) if j.kind == "hinge" else ref
        limit = None
        if j.kind in ("hinge", "slide"):
            limit = self._limit(j)
        if j.kind == "hinge":
            origin = _compose(origin, (list(ZERO), _axis_angle(j.axis, -ref)))
            kind = "revolute" if limit is not None else "continuous"
        elif j.kind == "slide":
            origin = _compose(origin, _shift([-ref * c for c in j.axis]))
            kind = "prismatic"
        else:
            kind = "floating" if j.kind == "free" else "ball"
        joint = self.joint(name, kind, parent, child, origin)
        joint["axis"] = [_clean(v) for v in j.axis]
        joint["limit"] = limit
        if "damping" in a or "frictionloss" in a:
            joint["dynamics"] = {
                "damping": _numbers(a.get("damping", "0"), 1, f"{j.what} damping")[0],
                "friction": _numbers(a.get("frictionloss", "0"), 1, f"{j.what} frictionloss")[0],
            }
        self.refs[joint["name"]] = ref

    def _limit(self, j: _Joint) -> dict[str, float] | None:
        """A hinge's or slide's range as the model's limit, when the joint is limited:
        ``limited`` true, or auto (the default) with a range under ``autolimits``."""
        a = j.attrs
        limited = (a.get("limited") or "auto").strip()
        if limited not in ("true", "false", "auto"):
            raise MjcfError(f"{j.what} limited is {limited!r}; MJCF's are true, false, auto")
        has_range = "range" in a
        if limited == "false" or (
            limited == "auto" and not (has_range and self.compiler.autolimits)
        ):
            return None
        if not has_range:
            raise MjcfError(f"{j.what} is limited but has no range")
        lower, upper = _numbers(a["range"], 2, f"{j.what} range")
        if j.kind == "hinge":
            lower, upper = self.compiler.angle(lower), self.compiler.angle(upper)
        return {"lower": lower, "upper": upper, "effort": 0.0, "velocity": 0.0}

    def _contents(
        self,
        el: ET.Element,
        link: dict[str, Any],
        offset: Vec,
        frame: Pose,
        childclass: str | None,
        what: str,
        depth: int,
    ) -> None:
        """A body's geoms, inertial and child bodies (those in its frames too), placed
        in its link's frame: the body's frame moved by ``offset``."""
        if depth > MAX_DEPTH:
            raise MjcfError(f"{what} nests elements over {MAX_DEPTH} deep")
        back = _shift([-c for c in offset])
        for child in el:
            tag = child.tag
            if tag == "geom":
                self._geom(child, link, back, frame, childclass, what)
            elif tag == "inertial":
                iwhat = f"{what} <inertial>"
                pose = _compose(back, _compose(frame, self.pose(child.attrib, iwhat)))
                link["inertial"] = {
                    "origin": _origin(pose),
                    "mass": _number(child.attrib, "mass", iwhat),
                    "inertia": self._inertia(child.attrib, iwhat),
                }
            elif tag == "body":
                pose = _compose(frame, self.pose(child.attrib, f"a body of {what}"))
                self.body(child, link["name"], offset, pose, childclass, depth + 1)
            elif tag == "frame":
                inner = _compose(frame, self.pose(child.attrib, f"a frame of {what}"))
                cc = (child.get("childclass") or "").strip() or childclass
                self._contents(child, link, offset, inner, cc, what, depth + 1)
            elif tag in UNBUILT:
                self.note_unshown(f"<{tag}>")

    def _inertia(self, attrs: dict[str, str], what: str) -> dict[str, float]:
        if "fullinertia" in attrs:
            xx, yy, zz, xy, xz, yz = _numbers(attrs["fullinertia"], 6, f"{what} fullinertia")
        elif "diaginertia" in attrs:
            xx, yy, zz = _numbers(attrs["diaginertia"], 3, f"{what} diaginertia")
            xy = xz = yz = 0.0
        else:
            raise MjcfError(f"{what} has neither diaginertia nor fullinertia")
        return {"ixx": xx, "ixy": xy, "ixz": xz, "iyy": yy, "iyz": yz, "izz": zz}

    def _geom(
        self,
        el: ET.Element,
        link: dict[str, Any],
        back: Pose,
        frame: Pose,
        childclass: str | None,
        body: str,
    ) -> None:
        attrs = self.attrs(el, childclass, f"a geom of {body}")
        name = (attrs.get("name") or "").strip()
        what = f"geom {name}" if name else f"a geom of {body}"
        group = _integer(attrs, "group", 0, what)
        collides = bool(
            _integer(attrs, "contype", 1, what) or _integer(attrs, "conaffinity", 1, what)
        )
        visible = group in VISIBLE_GROUPS
        if not (visible or collides):
            return
        mesh = (attrs.get("mesh") or "").strip()
        kind = "mesh" if mesh else (attrs.get("type") or "sphere").strip()
        if kind in UNSHOWN_GEOMS:
            self.note_unshown(f"{kind} geom")
            return
        size = _numbers(attrs["size"], (1, 2, 3), f"{what} size") if "size" in attrs else []
        pose = self.pose(attrs, what)
        half = None
        if "fromto" in attrs and kind in ("capsule", "cylinder", "box", "ellipsoid"):
            p = _numbers(attrs["fromto"], 6, f"{what} fromto")
            along = [p[3 + i] - p[i] for i in range(3)]
            half = math.sqrt(sum(c * c for c in along)) / 2.0
            # MuJoCo turns +Z from the second point towards the first (its reference says
            # the other way; the shapes fromto allows look the same either way)
            back_along = [-c for c in along]
            pose = (
                [(p[i] + p[3 + i]) / 2.0 for i in range(3)],
                _z_to(back_along, f"{what} fromto"),
            )

        def sizes(n: int) -> Vec:
            if len(size) < n:
                raise MjcfError(f"{what} ({kind}) needs {n} size number{'s' if n > 1 else ''}")
            return size[:n]

        geometry: dict[str, Any]
        if kind == "mesh":
            asset = self.meshes.get(mesh)
            if asset is None:
                raise MjcfError(f"{what} names the mesh {mesh!r}, not in the model's assets")
            pose = _compose(pose, asset["pose"])
            uri = asset["uri"]
            ext = MESH_EXTS.get(PurePosixPath(uri).suffix.lower()) if uri else None
            geometry = {
                "type": "mesh",
                "url": None,
                "ext": ext,
                "up": None,
                "scale": list(asset["scale"]),
                "uri": uri or f"mesh {mesh}",
            }
            if uri is None:  # vertices written in the model, or a built-in shape
                geometry["cause"] = "the mesh is not a file"
        elif kind == "sphere":
            geometry = {"type": "sphere", "radius": sizes(1)[0]}
        elif kind in ("capsule", "cylinder"):
            radius = sizes(1)[0]
            geometry = {
                "type": kind,
                "radius": radius,
                "length": 2.0 * (half if half is not None else sizes(2)[1]),
            }
        elif kind == "box":
            x, y, z = (*sizes(1) * 2, half) if half is not None else sizes(3)
            geometry = {"type": "box", "size": [2.0 * x, 2.0 * y, 2.0 * z]}
        elif kind == "ellipsoid":
            x, y, z = (*sizes(1) * 2, half) if half is not None else sizes(3)
            geometry = {"type": "ellipsoid", "radii": [x, y, z]}
        else:
            raise MjcfError(
                f"{what} has type {kind!r}; MJCF's are plane, hfield, sphere, capsule, "
                "ellipsoid, cylinder, box, mesh, sdf"
            )
        origin = _origin(_compose(back, _compose(frame, pose)))
        if visible:
            link["visuals"].append(
                {"origin": origin, "geometry": geometry, "material": self._colour(attrs, what)}
            )
        if collides:
            shape = dict(geometry) if visible else geometry
            link["collisions"].append({"origin": dict(origin), "geometry": shape})

    def _colour(self, attrs: dict[str, str], what: str) -> dict[str, Any]:
        """A geom's material in the model's terms: its own ``rgba`` when it sets one
        other than MuJoCo's default, else its material's colour; the material's 2D
        texture either way."""
        name = (attrs.get("material") or "").strip() or None
        material = None
        if name is not None:
            material = self.materials.get(name)
            if material is None:
                raise MjcfError(f"{what} names the material {name!r}, not in the model")
        rgba = _numbers(attrs["rgba"], 4, f"{what} rgba") if "rgba" in attrs else None
        if rgba is None or (rgba == DEFAULT_RGBA and material is not None):
            rgba = list(material["rgba"]) if material is not None else list(DEFAULT_RGBA)
        out: dict[str, Any] = {"name": name, "color": rgba, "texture_url": None}
        if material is not None and material["texture"]:
            out["texture"] = material["texture"]
        return out

    # ---- equalities ----
    def read_mimics(self, root: ET.Element) -> None:
        """``<equality><joint joint1 joint2 polycoef>`` with a linear polynomial: joint1
        follows joint2 (the model's mimic). MuJoCo's constraint is on the values less
        their ``ref``."""
        by_name = {j["name"]: j for j in self.joints}
        moving = ("revolute", "continuous", "prismatic")
        for eq in root.findall("equality"):
            for el in eq.findall("joint"):
                if (el.get("active") or "true").strip() == "false":
                    continue
                one = by_name.get((el.get("joint1") or "").strip())
                two = by_name.get((el.get("joint2") or "").strip())
                if one is None or two is None or one is two or one["mimic"] is not None:
                    continue
                if one["type"] not in moving or two["type"] not in moving:
                    continue
                what = f"equality of {one['name']}"
                given = (
                    _numbers(el.get("polycoef"), (1, 2, 3, 4, 5), f"{what} polycoef")
                    if el.get("polycoef") is not None
                    else []
                )
                a = given + [0.0, 1.0, 0.0, 0.0, 0.0][len(given) :]
                if any(a[2:]):
                    continue  # not a line: no mimic says it
                y0, x0 = self.refs.get(one["name"], 0.0), self.refs.get(two["name"], 0.0)
                one["mimic"] = {
                    "joint": two["name"],
                    "multiplier": a[1],
                    "offset": _clean(a[0] + y0 - a[1] * x0),
                }

    def notes(self) -> list[str]:
        return [
            f"{n} {what}{'s' if n != 1 and not what.startswith('<') else ''} not shown"
            for what, n in self.unshown.items()
        ]


def _fresh(name: str, used: set[str]) -> str:
    """``name``, or ``name_2``, ``name_3``, ... when it is taken (a generated name may
    meet one the model wrote)."""
    out, n = name, 1
    while out in used:
        n += 1
        out = f"{name}_{n}"
    used.add(out)
    return out


def _integer(attrs: dict[str, str], name: str, default: int, what: str) -> int:
    raw = attrs.get(name)
    if raw is None:
        return default
    try:
        return int(raw.strip())
    except ValueError:
        raise MjcfError(f"{what} {name} is not a whole number: {raw!r}") from None


def _number(attrs: dict[str, str], name: str, what: str) -> float:
    if name not in attrs:
        raise MjcfError(f"{what} has no {name}")
    return _numbers(attrs[name], 1, f"{what} {name}")[0]


def mjcf_model(
    root: ET.Element, path: str | Path, *, scope: Iterable[str | Path] = ()
) -> dict[str, Any]:
    """The ``<mujoco>`` element ``root`` of the model file ``path`` as the contract's
    model (module docstring), files unresolved: a mesh geometry carries its file as
    ``uri`` (relative to the model file, or absolute) and ``url: None``, or a ``cause``
    when its mesh is not a file; a material its ``texture`` file. ``notes`` lists what
    the model holds that is not shown. ``scope`` is where an included file may lie (the
    project; none: the model file's folder). Raises ``MjcfError``."""
    main = Path(path)
    label = main.name
    if root.tag != "mujoco":
        raise MjcfError(f"{label} is not an MJCF (its root element is <{root.tag}>)")
    folders = [Path(s).resolve() for s in scope] or [main.resolve().parent]
    includes = _Includes(main, folders, {os.path.normcase(str(main.resolve()))})
    try:
        _expand(root, includes, label)
        model = _Model(_Compiler.read(root), _defaults(root))
        model.read_assets(root)
        world = model.link(WORLD)
        for el in root.findall("worldbody"):
            childclass = (el.get("childclass") or "").strip() or None
            model._contents(el, world, list(ZERO), IDENTITY, childclass, "the world body", 0)
        model.read_mimics(root)
    except MjcfError:
        raise
    except UrdfError as e:  # a number that is not one, from the shared coercion
        raise MjcfError(str(e)) from None
    return {
        "name": (root.get("model") or "").strip() or main.stem,
        "root": WORLD,
        "links": model.links,
        "joints": model.joints,
        "missing": [],
        "notes": model.notes(),
    }


__all__ = ["MAX_INCLUDES", "WORLD", "MjcfError", "mjcf_model"]
