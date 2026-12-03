"""ADR 0034 with the real Babylon: a drag on the selected item's move gizmo moves the item
and keeps its placement once, while the camera stays and nothing is picked (the view's
navigation leaves a press on a gizmo handle alone); a press on a handle that does not
move it keeps nothing and keeps the selection; a drag off the gizmo still walks the
camera. The page runs in headless Qt WebEngine under real Qt mouse events
(``scene3d_gizmo_child.py``); the node tests check the same against a fake Babylon.
Needs the vendored Babylon and a WebGL2 context; skipped without them."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import specto_web

CHILD = Path(__file__).with_name("scene3d_gizmo_child.py")
WEB = specto_web.find_web_root()

pytestmark = pytest.mark.skipif(
    WEB is None or not (WEB / "vendor" / "babylon" / "babylon.js").is_file(),
    reason="Babylon is not vendored: " + specto_web.BUILD_HINT,
)


def moved(a: list[float], b: list[float]) -> bool:
    return max(abs(x - y) for x, y in zip(a, b, strict=True)) > 1e-6


def test_a_gizmo_drag_moves_the_item_and_leaves_the_camera_alone(tmp_path: Path):
    res = subprocess.run(
        [sys.executable, str(CHILD), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    line = next((x for x in res.stdout.splitlines() if x.startswith("RESULT ")), None)
    said = f"{res.stdout[-3000:]}\n{res.stderr[-3000:]}"
    assert line, f"no result from the child (rc {res.returncode})\n{said}"
    out = json.loads(line[len("RESULT ") :])
    if "WebGL" in str(out.get("error", "")):
        pytest.skip(f"no WebGL2 here: {out['error']}")
    assert "error" not in out, out
    before, drag, click, nav = out["before"], out["drag"], out["click"], out["nav"]

    assert moved(drag["place"], before["place"]), "the gizmo moved the item"
    assert not moved(drag["camera"], before["camera"]), "the camera stayed"
    assert drag["sent"] == [], "the release did not pick"
    assert len(drag["params"]) == 1 and "spheres" in drag["params"][0]["placements"]

    assert click["sent"] == [] and not click["panelOff"], "a press on a handle keeps the pick"
    assert len(click["params"]) == 1, "an unmoved handle keeps nothing"
    assert not moved(click["camera"], drag["camera"])

    assert moved(nav["camera"], click["camera"]), "off the gizmo the drag walks"
