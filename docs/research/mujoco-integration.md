# MuJoCo in Specto: research (2026-11-28)

Research only; nothing built. Hands-on results are from this Mac (macOS 27, Apple silicon) in a throwaway venv; anything else is read from the sources listed at the end, and guesses are marked as guesses.

## Short version

- Both MuJoCo runtimes work here at 4.0.1: the native Python package steps and renders offscreen, and the official WebAssembly package `@mujoco/mujoco` loads menagerie models with their meshes and steps them in Node.
- Recommendation: run the simulation in Python (the agent's or the user's process) and stream its state to Specto, which draws it with the robot page it already has (the URDF view, plus the MJCF reader another builder is adding). Add an in-page WebAssembly playground second, and a MuJoCo-rendered frame source only if exact MuJoCo pixels are needed.

## Options

| Option | How it fits Specto | Effort | Risks and platforms |
|---|---|---|---|
| (i) Specto spawns a MuJoCo frame source | Same pattern as the usd source: `specto_app/usd/source.py:397-414` (`load`, `set_camera`, `resize`, `set_time`) on the JSON-lines control channel (`frames/control.py:1-35`), with `frames/stub_source.py` as the template. Add `play`, `pause`, `step`, `reset`, `set_ctrl`, `perturb`; emit `state` events. ADR 0026's newest-wins collapse already suits `set_ctrl`. | M | MuJoCo's renderer is plain OpenGL and looks worse than Babylon. About 9 ms per 1080p frame to copy. Takes a GPU view slot from the budget. |
| (ii) Sim in the agent's or user's Python; state streamed to the robot view | The MJCF viewer plus a live `pose` stream: `urdf_view.py:17-25` already takes a `pose {joints}` message. Recording writes CSV or Parquet in the shape `specto_readers/joint_track.py:1-32` reads (a time column plus joint columns), so timeline playback comes free; sensors become timeline plots. The agent drives it through command-API params (`docs/contracts.md:180`; MCP at `:619`). | M | Free joints need a root body pose as well as joint angles, so the pose message needs a body-pose extension. Contact and force overlays must be drawn in Babylon. |
| (iii) Attach to an existing `launch_passive` session | A small SDK helper, `specto.mujoco.attach(m, d)`, that pushes state as (ii) does. | S, on top of (ii) | On macOS `launch_passive` needs `mjpython` (read in `mujoco/viewer.py`, not run). Specto should never host MuJoCo's viewer. |
| (b) WebAssembly in the page | The robot or 3d page loads `@mujoco/mujoco`, writes the MJCF and meshes from Specto's items host into Emscripten's in-memory file system, and steps inside `requestAnimationFrame`. State goes back over the page bridge as the same `joints` or `state` messages. Needs no agent. | M to L | The README calls it a work in progress: developed on Linux and Chrome, Windows experimental, mjSpec untested in real apps. About 11 MB of WASM. The multithreaded build needs COOP and COEP headers: `web/scheme.py:564` can already set response headers, but whether QtWebEngine treats a `specto://` page as cross-origin isolated is untested. Guess: the single-threaded build is enough. |
| Extras | The `mujoco.usd` exporter (recorded rollouts open in the usd view); ghost rollouts (several poses on one page) from MJX; a menagerie browser (each model has its own licence, mostly permissive); replay of policy logs as joint tracks. | S to M each | MJX needs JAX; Linux with NVIDIA in practice (guess). |

## Recommended phases

1. **(ii) plus record and replay.** A `specto.mujoco` SDK streamer that sends state at 30-60 Hz and writes joint tracks, and agent commands for reset, controls and keyframes. Reuses the robot page, keeps Python off the render thread (ADR 0004), and needs no new GPU process.
2. **(b) playground.** The single-threaded WASM build in the MJCF page: play, pause, step, reset, actuator sliders, drag to perturb (`mjv_movePerturb` is bound). The page bridge reports `qpos` and sensors back.
3. **(i) frame source,** only if users need MuJoCo's exact pixels, such as depth and segmentation cameras for checking vision pipelines.

## Verified by running it

Versions: `mujoco` 4.0.1 from pip, on Python 3.15.2 (4.0.0 released 2026-11-06, 4.0.1 on 2026-11-11; `mujoco-mjx` also 4.0.1). Models: `franka_emika_panda/scene.xml` and `unitree_go2/scene.xml`, sparse-cloned from mujoco_menagerie.

Native stepping, 5000 steps at dt 0.002:

| Model | Size | Load | Per step | Real time |
|---|---|---|---|---|
| Panda | nq 9, nu 8, ngeom 82 | 222 ms | 5.9 µs | about 336x |
| Go2 | nq 19, nu 12, ngeom 57 | 169 ms | 20.4 µs | about 98x, 7 contacts |

Native offscreen rendering with `mujoco.Renderer`:

- Works with `MUJOCO_GL` unset, `cgl` and `glfw`. `egl` and `osmesa` are refused on macOS ("invalid value for environment variable MUJOCO_GL").
- 640x480: context creation 30-88 ms; one frame (update scene, render, read back to numpy) 7.4 ms for the Panda, 9.1 ms for the Go2.
- 1920x1080, step plus render: 8.9 ms with `cgl`, 8.7 ms with `glfw`. Raise `model.vis.global_.offwidth` and `offheight` first; the default offscreen buffer is too small.
- Depth and segmentation rendering both work. Creating and rendering on a non-main Python thread works.
- One warning: "ARB_clip_control unavailable while mjDEPTH_ZEROFAR requested, depth accuracy will be limited" (macOS OpenGL 4.1).

WebAssembly in Node v22.23.4, `@mujoco/mujoco` 4.0.1 (npm 2026-11-11, maintained by Google DeepMind, Apache-2.0; single-threaded 11.2 MB `.wasm`, `/mt` 11.3 MB; ESM with TypeScript types):

| Model | Load | Per step | Real time |
|---|---|---|---|
| Panda | 937 ms | 24 µs | about 83x |
| Go2 | 805 ms | 25 µs | about 80x |

- Init 30 ms; copying the model folder (MJCF plus meshes) into the in-memory file system took 6-10 ms; `MjModel.from_xml_path` then loaded the meshes.
- Against native: loading about 4x slower; stepping about 4x slower on the Panda, about the same on the Go2.
- `mjv_updateScene` with `MjvScene`, `MjvOption`, `MjvCamera` and `MjvPerturb` works (59 scene geoms for the Panda, 35 for the Go2). `mjv_movePerturb` and `mjv_applyPerturbForce` are bound.

## Not tested

- The WASM build inside QtWebEngine, and its multithreaded build.
- MuJoCo's passive viewer and MJX.
- Sensor streaming: neither test scene has sensors (`nsensor` 0).
- WASM maturity comes from the package README only; the delegated web lookup never reported back.

## Sources

- https://www.npmjs.com/package/@mujoco/mujoco (and its README, read from the installed package)
- https://github.com/google-deepmind/mujoco/tree/main/wasm
- https://pypi.org/project/mujoco/ (release dates from https://pypi.org/pypi/mujoco/json)
- https://pypi.org/project/mujoco-mjx/
- https://mujoco.readthedocs.io/en/latest/python.html (viewer, rendering, `MUJOCO_GL`)
- https://mujoco.readthedocs.io/en/latest/changelog.html (4.0.0 and 4.0.1 notes)
- https://github.com/google-deepmind/mujoco_menagerie
- https://github.com/zalo/mujoco_wasm (the community predecessor; now a small demo suite on the official bindings; not fetched)
