"""Child process of test_scene3d_gizmo.py (ADR 0034): the real 3D page and the vendored
Babylon in headless Qt WebEngine (``scene3d_render_child.py``'s page and stand-in bridge),
driven by real Qt mouse events. It loads a GLB, selects it, shows the move gizmo, then
drags a gizmo handle, presses one without moving, and drags off the gizmo; it prints one
``RESULT {json}`` line with the page's state after each (the camera, the item's place
node, what it sent and kept), or ``{"error": ...}``.

    python scene3d_gizmo_child.py <work folder>
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene3d_render_child as child  # first: it sets the offscreen platform for Qt
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QMouseEvent
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication
from scene3d_helpers import write_pbr_spheres_glb

SPY = """
window.__sent = []; window.__params = [];
Specto.send = function (k, p) { window.__sent.push(k); };
Specto.setParams = function (p) { window.__params.push(p); return Promise.resolve({ ok: true }); };
"""
LOCATE = """
(function () {
  const eng = BABYLON.Engine.LastCreatedEngine || BABYLON.EngineStore.LastCreatedEngine;
  const scene = eng.scenes[0];
  const cam = scene.activeCamera;
  const ul = BABYLON.UtilityLayerRenderer.DefaultUtilityLayer.utilityLayerScene;
  const canvas = document.getElementById("c");
  const r = canvas.getBoundingClientRect();
  const k = canvas.clientWidth / eng.getRenderWidth();
  const vp = cam.viewport.toGlobal(eng.getRenderWidth(), eng.getRenderHeight());
  const out = [];
  ul.meshes.forEach(function (m) {
    if (!m.isEnabled() || !m.isPickable || !m.getBoundingInfo) return;
    const c = m.getBoundingInfo().boundingSphere.centerWorld;
    const p = BABYLON.Vector3.Project(c, BABYLON.Matrix.Identity(), scene.getTransformMatrix(), vp);
    const x = p.x * k, y = p.y * k;
    const hit = ul.pick(x, y, undefined, false, cam);
    if (hit && hit.hit) out.push({ name: m.name, x: x, y: y, px: r.left + x, py: r.top + y });
  });
  const place = scene.getTransformNodeByName("place:spheres");
  return JSON.stringify({
    hits: out, canvas: [r.left, r.top, r.width, r.height], place: place.position.asArray(),
  });
})()
"""
STATE = """
(function () {
  const eng = BABYLON.Engine.LastCreatedEngine || BABYLON.EngineStore.LastCreatedEngine;
  const scene = eng.scenes[0];
  const place = scene.getTransformNodeByName("place:spheres");
  const g = document.getElementById("placement");
  return JSON.stringify({
    camera: scene.activeCamera.position.asArray(), place: place.position.asArray(),
    sent: window.__sent, params: window.__params, panelOff: g.classList.contains("off") });
})()
"""


def main() -> int:
    tmp = Path(sys.argv[1])
    tmp.mkdir(parents=True, exist_ok=True)
    glb = write_pbr_spheres_glb(tmp / "spheres.glb")
    html = tmp / "page.html"
    html.write_text(child.page_html(), encoding="utf-8")
    app = QApplication([sys.argv[0]])
    view = QWebEngineView()
    view.settings().setAttribute(
        QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
    )
    view.resize(1000, 600)
    view.show()
    view.load(QUrl.fromLocalFile(str(html)))
    entries = [
        {
            "id": "spheres", "index": 0, "kind": "mesh", "label": "spheres.glb",
            "url": glb.resolve().as_uri(), "ext": ".glb", "bounds": [[-5.4, 0, -1], [5.4, 2, 1]],
        }
    ]  # fmt: skip
    scene = {
        "entries": entries, "params": {"point_size": 2, "up": "y"}, "generation": 1,
        "camera": {"position": [0, 3.2, 11.5], "target": [0, 1, 0], "up": [0, 1, 0],
                   "fov_y": 0.8, "near": 0.05, "far": 400},
        "environments": [],
    }  # fmt: skip
    log: dict = {}
    st: dict = {"phase": "boot", "t0": time.monotonic(), "wait": 0.0}

    res: dict = {}
    asked: set = set()

    def ask(tag, code):
        if tag not in asked:
            asked.add(tag)
            view.page().runJavaScript(code, 0, lambda r: res.__setitem__(tag, r))
        r = res.get(tag)
        return json.loads(r) if isinstance(r, str) and r not in ("null", "") else None

    def run(code):
        view.page().runJavaScript(code, 0, lambda _r: None)

    def mouse(kind, x, y, held):
        w = view.focusProxy() or view
        local = QPointF(x, y)
        glob = QPointF(w.mapToGlobal(QPoint(int(x), int(y))))
        typ = {
            "press": QEvent.Type.MouseButtonPress,
            "move": QEvent.Type.MouseMove,
            "release": QEvent.Type.MouseButtonRelease,
        }[kind]
        button = Qt.MouseButton.NoButton if kind == "move" else Qt.MouseButton.LeftButton
        buttons = Qt.MouseButton.LeftButton if held else Qt.MouseButton.NoButton
        ev = QMouseEvent(typ, local, glob, button, buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(w, ev)

    def gesture(x, y, dx, dy, steps=8):
        mouse("move", x, y, False)
        mouse("press", x, y, True)
        for i in range(1, steps + 1):
            mouse("move", x + dx * i / steps, y + dy * i / steps, True)
        mouse("release", x + dx, y + dy, False)

    def done(rc):
        print("RESULT " + json.dumps(log), flush=True)
        timer.stop()
        app.exit(rc)

    def tick():
        now = time.monotonic()
        if now - st["t0"] > 60:
            log["error"] = "timed out in " + st["phase"]
            done(1)
            return
        if now < st["wait"]:
            return
        ph = st["phase"]
        if ph == "boot":
            ready = res.get("ready") == "complete:object"
            view.page().runJavaScript(
                "document.readyState + ':' + typeof BABYLON",
                0,
                lambda r: res.__setitem__("ready", r),
            )
            if ready:
                run("window.__fire('config', {params: {}});")
                run(f"window.__fire('scene', {json.dumps(scene)});")
                st.update(phase="load")
        elif ph == "load":
            items = ask("items", "JSON.stringify(window.__report && window.__report.items)")
            if "items" in res:
                asked.discard("items")
                res.pop("items")
            spheres = (items or {}).get("spheres", {})
            if spheres.get("error"):
                log["error"] = "load: " + str(spheres["error"])  # "WebGL ..." when there is none
                done(1)
                return
            if spheres.get("loaded"):
                run(SPY)
                run("window.__fire('picked', {item: 'spheres', index: null, position: null});")
                run("document.querySelector('#placement .place-mode[data-mode=move]').click();")
                st.update(phase="locate", wait=now + 1.0)
        elif ph == "locate":
            loc = ask("loc1", LOCATE)
            if loc is not None:
                log["locate"] = {"hits": loc["hits"][:3], "canvas": loc["canvas"]}
                if not loc["hits"]:
                    log["error"] = "no gizmo handle under its own projection"
                    done(1)
                    return
                st.update(loc=loc, phase="before")
        elif ph == "before":
            b = ask("before", STATE)
            if b is not None:
                st["before"] = b
                h = st["loc"]["hits"][0]
                gesture(h["px"], h["py"], 60, -40)
                st.update(phase="after-drag", wait=now + 1.0)
        elif ph == "after-drag":
            d = ask("drag", STATE)
            if d is not None:
                st.update(drag=d, phase="relocate")
        elif ph == "relocate":
            loc = ask("loc2", LOCATE)
            if loc is not None:
                h = loc["hits"][0]
                gesture(h["px"], h["py"], 2, 0, steps=1)  # a short press, inside the slop
                st.update(phase="after-click", wait=now + 1.0)
        elif ph == "after-click":
            c = ask("click", STATE)
            if c is not None:
                st["click"] = c
                cv = st["loc"]["canvas"]
                gesture(cv[0] + cv[2] * 0.15, cv[1] + cv[3] * 0.2, 0, -80)  # off the gizmo: walk
                st.update(phase="after-nav", wait=now + 1.0)
        elif ph == "after-nav":
            n = ask("nav", STATE)
            if n is not None:
                log.update(before=st["before"], drag=st["drag"], click=st["click"], nav=n)
                done(0)

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(100)
    rc = app.exec()
    view.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
