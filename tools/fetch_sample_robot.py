"""Fetch a public robot description for looking at the urdf view by hand. Local use only:
the files are third parties' (THIRD_PARTY_NOTICES.md section 5.2) and are never committed;
nothing in Specto, its tests or its build reads them.

    uv run --no-sync python tools/fetch_sample_robot.py <dest> [--sample ur5]

Writes the sample under ``<dest>/<its package folder>/`` in the layout its references
expect, each file from a pinned commit and checked against the size and sha256 recorded
here; a file already there that passes is not fetched again, one that fails after the
fetch is removed and the script exits 2. ``<dest>`` is a scratch folder outside any
checkout: open it as a project (``specto open <dest>``) and double-click the robot.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path
from typing import NamedTuple

RAW = "https://raw.githubusercontent.com/"


class Source(NamedTuple):
    repo: str  # owner/name on GitHub
    commit: str
    base: str  # the folder in the repository the files are under


class File(NamedTuple):
    path: str  # under the sample's folder, and under its source's base
    size: int
    sha256: str
    source: str = "main"


class Sample(NamedTuple):
    folder: str  # written under <dest>
    entry: str  # the file to open, under the folder
    sources: dict[str, Source]
    files: tuple[File, ...]


_UR5_BASE = "urdf_files/ros-industrial/xacro_generated/universal_robots/ur_description"

SAMPLES: dict[str, Sample] = {
    # Universal Robots UR5: the URDF (expanded from ros-industrial's xacro) and its meshes
    # from the urdf_files_dataset, the package.xml that names the package from
    # ros-industrial/universal_robot itself (the dataset leaves it out)
    "ur5": Sample(
        folder="ur_description",
        entry="urdf/ur5.urdf",
        sources={
            "main": Source(
                "Daniella1/urdf_files_dataset",
                "81f4cdac42c3a51ba88833180db5bf3697988c87",
                _UR5_BASE,
            ),
            "package": Source(
                "ros-industrial/universal_robot",
                "39ad110d8f2e8f66856a201cca88aa7a7025e3eb",
                "ur_description",
            ),
        },
        files=(
            File(
                "package.xml",
                2317,
                "102cc54c7d13badb51f9f2b2e1ee77e84d576a1e0df20bcdf9726e7faca93a63",
                "package",
            ),
            File(
                "urdf/ur5.urdf",
                14057,
                "0de5bb8485081eb56bb552896a836db4ea8311bd043b9d85837c70575346ef05",
            ),
            File(
                "meshes/ur5/collision/base.stl",
                28984,
                "1b9d4941ffba8e771ca119ab1c34d2ce7e393273955e14c6f6b56b75875923af",
            ),
            File(
                "meshes/ur5/collision/forearm.stl",
                52584,
                "8e79aa80a532494ba5320c30b40363ff63d228e3d59e2904703dca341dcba2ac",
            ),
            File(
                "meshes/ur5/collision/shoulder.stl",
                33784,
                "1d62e23a8c3ff9e6334fb157c805e6202037bcfca65bc6a36c5c9ae866751b3b",
            ),
            File(
                "meshes/ur5/collision/upperarm.stl",
                58884,
                "55c11ac0ad1e144f230849b2033532e8b140b2e818ea497296d08dfb88757440",
            ),
            File(
                "meshes/ur5/collision/wrist1.stl",
                35184,
                "0a1fd12150140efdee91650dcb4c2d0443065551a9207a2d2dbde58ff1fb4eb7",
            ),
            File(
                "meshes/ur5/collision/wrist2.stl",
                35184,
                "c1d9f7843366068cb331f3f5c43fa716d3eceeb8c80216eccbbc878905dab123",
            ),
            File(
                "meshes/ur5/collision/wrist3.stl",
                22384,
                "cf7220397b56f1d3047be9465eea1181d471b40fc82728052e31c97588585b4b",
            ),
            File(
                "meshes/ur5/visual/base.dae",
                161072,
                "d76755b25c45002b4167cd1a6bb4cf501567627ae0ed9b7e2d94b421d417712d",
            ),
            File(
                "meshes/ur5/visual/forearm.dae",
                1473169,
                "a163079ff71fa2a5cdea9a642a1ec31007b9b6c29ce14d106e7cb088896b4c8b",
            ),
            File(
                "meshes/ur5/visual/shoulder.dae",
                1011530,
                "fce5dd86671eeb56ddc821f138ad5fd45e03a5c7d31bdf59f3b46f193e1c9455",
            ),
            File(
                "meshes/ur5/visual/upperarm.dae",
                2008753,
                "bcfe8208ad1cbeada65166078d6b883413e9aa4e05fa891d1d80d780aecf4fd7",
            ),
            File(
                "meshes/ur5/visual/wrist1.dae",
                952454,
                "0eeddca348d2e2db0d834298a58a3ea09b7aafe59051f1f552d6114d92de5acd",
            ),
            File(
                "meshes/ur5/visual/wrist2.dae",
                951267,
                "9be5d84e57e63adeccd9110cc87d0e457cabb13cdd4603016f9a22233f1dc34e",
            ),
            File(
                "meshes/ur5/visual/wrist3.dae",
                127695,
                "7630f9d288ecbbf24d9def977521e766ccedd6b4e89334253c818a049b462e37",
            ),
        ),
    ),
}


def matches(path: Path, file: File) -> bool:
    """``path`` is the recorded file: its size and its content's sha256."""
    if not path.is_file() or path.stat().st_size != file.size:
        return False
    return hashlib.sha256(path.read_bytes()).hexdigest() == file.sha256


def fetch(sample: Sample, dest: Path) -> Path:
    """The sample under ``dest``, every file checked; its entry file's path."""
    root = dest / sample.folder
    for file in sample.files:
        target = root / file.path
        if matches(target, file):
            continue
        source = sample.sources[file.source]
        url = f"{RAW}{source.repo}/{source.commit}/{source.base}/{file.path}"
        target.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url) as r:
            target.write_bytes(r.read(file.size + 1))
        if not matches(target, file):
            target.unlink()
            print(f"[ERROR] {file.path}: not the pinned file ({url})")
            raise SystemExit(2)
        print(f"[OK] {file.path}")
    return root / sample.entry


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("dest", type=Path, help="a scratch folder outside any checkout")
    ap.add_argument("--sample", choices=sorted(SAMPLES), default="ur5")
    args = ap.parse_args()
    entry = fetch(SAMPLES[args.sample], args.dest.resolve())
    print(f"[OK] {args.sample}: {entry}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
