# Changelog

## Versioning

The mainline (`main`) carries the version: the root `pyproject.toml`, every workspace
package's `pyproject.toml` and `__version__`, the Claude Code plugin's `plugin.json` and
`uv.lock` state the same number, and a release is the commit that sets it, tagged
`vX.Y.Z` on `main`. `specto --version` prints it.

Semantic versioning, in its 0.x reading: a minor bump (0.2 -> 0.3) for new features or a
breaking change (the canvas document, the command API, a view's params or ports, a file
under `.specto/`), a patch bump (0.2.0 -> 0.2.1) for fixes alone. The per-plugin
`PluginManifest.version` values and the `api_level` in `api-info.json` are independent of
the release and move on their own schedule.

## Unreleased

- `--agent auto` takes Claude Code when the installed Copilot CLI speaks a protocol
  Specto's Copilot SDK does not (Copilot CLI 1.0.117 with SDK 1.0.34): before, the window
  chose Copilot and every turn failed with "SDK protocol version mismatch".
- `SPECTO_AGENT=claude` (or `copilot`, `auto`) sets this machine's default agent for
  every window it opens; `--agent` still wins.
- The window's agent defaults to `--agent auto`: GitHub Copilot when it is installed,
  else Claude Code, else none, with the agent icon in error saying neither is installed
  (ADR 0032, amended). Before, Copilot was the only default and a machine without it
  had no agent unless launched with `--agent claude`. An explicit `--agent copilot` or
  `--agent claude` still runs that one only.
- The usd view draws at most 60 frames a second while it moves (`--max-fps` on the usd
  source; 0 lifts the cap). Uncapped, Storm drew a small view thousands of times a
  second in bursts between idles while the camera was dragged, which made some
  MacBooks' power coils whine; the paced load is even and two frames stay in flight.
- The urdf view shows MuJoCo's MJCF (ADR 0036): an `.xml` whose root element is
  `<mujoco>` opens in it on a double-click (any other `.xml` opens as before), and
  `canvas.open_file` does the same. Specto reads it with the standard library, nothing of
  MuJoCo: bodies as links under a `world` root, a body's joints as a chain, `<include>`
  files, `<default>` classes with `childclass`, `<frame>`, the compiler's `angle`,
  `eulerseq`, `autolimits`, `meshdir`, `texturedir` and `assetdir`, every orientation form
  and `fromto`. Box, sphere, cylinder, capsule and ellipsoid geoms and STL or OBJ mesh
  assets draw; a geom is a visual by its group (0-2) and a collision by its contact bits.
  `params.joints` takes MuJoCo's qpos, in radians and metres (a joint's `ref` included);
  a linear joint equality is a mimic; free and ball joints get no slider. Files come only
  from the project, never the network, and a DOCTYPE is refused, as for a URDF. Plane and
  height-field geoms and the elements that add bodies (`replicate`, `attach`, `composite`,
  `flexcomp`) are not shown and say so in health. Viewing and posing only: no physics.
  `tools/fetch_sample_robot.py --sample panda` fetches a public MJCF robot to look at.
- A robot's COLLADA visuals stand where the URDF puts them. The urdf view shows a DAE
  through its converted GLB, which is Y up, and drew it unturned in the link's Z-up frame:
  a UR5's links lay on their sides, apart from each other, while its STL colliders were
  right. The model now says which meshes are Y up (`geometry.up`, ADR 0029's contract)
  and the page turns them back. `tools/fetch_sample_robot.py` fetches a public UR5, pinned
  by commit and sha256, into a scratch folder to look at (never committed;
  `THIRD_PARTY_NOTICES.md` 5.2). The urdf reader's tests pass on macOS: two of
  them asserted Windows path rules (an NTFS stream name, a rooted path without a drive)
  on every platform.
- The urdf view's page (SPEC-43.2): the robot in Babylon.js, beside the 3d view. Python
  sends the parsed model and the page does the forward kinematics (a node per link under
  the joint that holds it; mimic joints follow their masters). Box, cylinder and sphere
  through MeshBuilder; STL, OBJ, glTF and GLB meshes through Babylon's loaders, each file
  loaded once and shared by the links that use it, STL in its file's own coordinates;
  collision geometry loads the first time a collision mode shows. A missing or unreadable
  mesh draws the link's collision primitive, else a 5 cm magenta wire box. Five view
  modes from the footer's pill: lit, unlit, wireframe, collision (each link's colliders
  flat in the usd view's tints, hover names "link · shape") and visual + collision (35 %
  shells with wire edges). The VIEW panel: camera speed, World origin, Frame selected,
  Free / Orbit, Default lights or a bundled HDRI with intensity, rotation and background,
  the ground grid (on by default), link frames, joint axes, centre of mass, inertia boxes
  (the box of equivalent inertia per link), the up axis
  (X, Y or Z, negatable, default Z) and Reset pose. The ROBOT panel: a search that keeps
  each match's ancestors, the tree of links under their joints with R/P/C/F markers,
  joint sliders in degrees or mm (URDF limits, continuous joints wrap at 180, a click on
  the value types one, one undo step per release, locked while a track drives) and the
  selection's properties. Selection works both ways; a double-click or F frames. Without
  WebGL the panels still work and health says why. The shared web navigation (viewnav.js)
  gains the usd view's orbit mode, opt-in; the 3d view is unchanged.
- Source files open in a new read-only `code` view (ADR 0035): Python, C/C++, C#, Rust,
  Go, JS/TS, Lua, GLSL/HLSL/WGSL, shell, SQL, YAML/TOML/INI, Dockerfile, Makefile/CMake,
  USDA, diffs, logs and the other languages Monaco knows, with highlighting, line
  numbers, folding, find, go to line, a minimap and word wrap. Plain text (`.txt`,
  `.yaml`, `.log`) opens there too instead of the json inspector. The view sniffs the
  encoding and line endings, shows the first 16 MB of a larger file and says so, and
  refuses a binary file. Lines the user selects go out on its selection port as
  `<item key>#L<a>-L<b>`, a selection in selects them, and the agent points at lines
  with `params.lines`; `snap` reports the file, language, encoding, line count, the
  visible lines and the selection. Nothing is ever written to the file.
- A new `urdf` view shows one robot description (SPEC-43.1, ADR 0029; the page is
  SPEC-43.2). A double-click on a `.urdf` opens it. Specto parses the file with the
  standard library (no new dependency; a DOCTYPE or entity declaration is refused) and
  finds its meshes itself: `params.package_paths` first, then the nearest `package.xml`,
  then `ROS_PACKAGE_PATH` and `AMENT_PREFIX_PATH`, never by stripping prefixes and never
  over the network; a DAE mesh goes through the 3d view's converter. Only files in the
  project or a package the robot names, and the GLBs its DAEs convert to, are served,
  and a network or device path in a URDF is refused before anything is read. A mesh that
  is missing, unservable or unreadable draws as a placeholder and turns the view's health
  to the new amber `warn`, with one note per cause; `snap` lists each one. The agent
  poses the robot through `params.joints` (radians and metres), and a slider release is
  one undo step.
- A `3d` view places each of its items on its own (ADR 0034): `params.placements`, by
  item key, sets an item's up (`+x -x +y -y +z -z`, the item axis that points up),
  rotation (degrees about X, then Y, then Z), scale and position. Gaussian splats from
  different tools, which disagree on their up, can now stand side by side. The VIEW
  panel's Placement group stands the selected item on an up preset, turns it 90 degrees
  about an axis or resets it; Babylon's gizmos, picked in its Gizmo row (Move, Turn,
  Scale; none by default), move, turn (Shift snaps to 15 degrees) and scale it, the
  camera staying put while a gizmo drags, and letting go is one undo step. The agent sets
  the same param. Picking
  a point cloud now lands where the point is drawn: under the view-wide `up: z` a click
  used to miss, or mark the wrong point.
- The agent icon's idle blink runs only while the Specto window is the active one. Every
  blink made the idle window draw, and on macOS the GPU driver holds a render pool for
  each burst: about 290 MB of physical footprint for a second, every 4-7 s, in an app no
  one was using (any Qt Quick window does it; a bare one reproduces it). In the
  background an idle window now draws nothing; the agent's working and thinking motions
  still show there.
- Web views on macOS no longer grow the app's memory with every frame. Qt Quick draws
  through OpenGL there, on Apple's OpenGL-over-Metal driver, and each GPU-composited
  web-view frame it drew left one more render pipeline state in that driver, never
  freed: about 60 a second, 85-145 MB of physical footprint a minute while a 3D or map
  view animated, and 9 MB (map) or 3 MB (3D) each time a view was opened, switched
  between two files four times and closed, kept after the view closed. On macOS under
  the OpenGL backend Chromium now composites in software
  (`--disable-gpu-compositing`, `qt_setup.web_engine_flags`); WebGL still renders on the
  GPU. A large animated web view costs more CPU this way (a 1180 x 880 3D view spinning
  at 120 fps: about 80 % of a core for the app and its renderer, against 40 %).
  `SPECTO_WEB_GPU_COMPOSITING=1` keeps GPU compositing.
- `tools/parked/build_openusd.py` applies the repository's OpenUSD patches
  (`tools/parked/openusd-patches/`) to its clone, once, and stops when one no longer fits.
  0001 makes HgiMetal release what it made: its indirect command encoder kept every pooled
  indirect command buffer and argument buffer, its compute pipelines their pipeline
  states, and the Metal-GL interop its compute pipelines, Metal library and GL programs.
  Each Storm engine makes its own Hgi, so every stage load left them behind (about 4 MB
  per Kitchen_set load on macOS). Rebuild OpenUSD to pick it up.
- On macOS a usd view no longer keeps most of Storm's GPU memory for every stage it
  loaded: about 60 MB of physical footprint per Kitchen_set load (none of it in RSS),
  now under 1 MB with the patched OpenUSD build. The frame
  source renders on its main thread but runs no Cocoa event loop, so nothing drained the
  Metal objects Storm's engines autorelease. It now drains an autorelease pool around
  every turn of its loop. `tools/soak_usd_switch.py` samples the physical footprint on
  macOS, where RSS misses the GPU memory a process owns.
- Specto builds and runs on macOS (Apple silicon), with the setup steps in
  `docs/setup/developer.md`. The usd view renders with Storm there. Storm on macOS used
  to crash its frame source on `import pxr` (exit -11): OpenUSD linked its Python modules
  to `libpython3.12.dylib`, a second copy of the interpreter that uv's CPython, which
  has libpython built in, never initialises. `tools/parked/build_openusd.py` now builds
  with `PXR_PY_UNDEFINED_DYNAMIC_LOOKUP=ON` on macOS, and Storm detection refuses a build
  whose `pxr` links a libpython the running interpreter does not load, naming the
  rebuild. `tools/soak_usd_switch.py --renderer storm` soaks Storm's stage switches.
  The Everything search tests are marked Windows-only, and the child-environment test
  allows the variable macOS adds to every process (`__CF_USER_TEXT_ENCODING`).
- Specto and its test suite run on Ubuntu (SPEC-101). On Linux a source at an absolute
  path, `/` included, lists in the file tree under that path (`/data/a.txt`, never
  `//a.txt`, which reads as a network path), and a whole-drive source on Windows (`C:\`)
  lists the drive's contents under `C:` instead of an empty `/` folder. An NT object path
  (`/??/...`, `\??\...`) is refused as a device path on every platform, not only on
  Windows. Child interpreters keep the locale's character type (`LC_CTYPE`).
- Closing a usd view while its stage is still drawing its first frame no longer freezes
  the window (SPEC-87): the view hands its frame source a stop and returns; the source
  ends on its own once the frame is done, or is killed after 5 s, also when the app quits.
- A tcp endpoint's port is ASCII digits (SPEC-98): a superscript digit raised an error
  instead of a refusal, and a fullwidth one was taken. A bracketed IPv6 loopback
  (`tcp://[::1]:5000`) connects; the brackets reached the socket call before.
- A view retyped before its host is built gets inputs resolved for its new type
  (SPEC-84). Only a host's rebuild re-resolved a retyped view's links, so a view retyped
  in the moment before its slot attached (a gallery turned 3d view) was handed the
  gallery's collection, without scenes. The link runtime now re-resolves on the type
  change itself, once, whoever hears it first.
- An endpoint read from a file names this machine only (SPEC-88). A tcp address in
  `.specto/endpoint.json` or an instance file may name only a loopback host, so an agent
  cannot redirect `specto`, SDK and MCP calls to a server of its own; a remote host still
  works through `--endpoint` / `SPECTO_ENDPOINT`. A unix socket address is never a network
  or device path, and the repo's GUI drivers (`tools/gui_drive.py`, `tools/gui_qtdrive.py`)
  judge the address the same way before they open it. A refused endpoint's fix says to
  delete `.specto/endpoint.json` and restart the app.
- A project that lives on a share (or on a mapped drive, which resolves to one) serves
  its content-link items, intaker items and scratch notes again (SPEC-91): the items
  host judges a part's path against the root of what delivered it, else the project's,
  instead of refusing every network part it had no collection root for. A part on
  another share stays refused, and so does a part with a bare leading slash (the
  current drive's root on Windows). The leading-slash rule is one helper,
  `pathguard.below_root`.
- Launchers on a project that lives on a share open files under the project root and
  start in its folders again (SPEC-96); a path on another share stays refused, and a
  launcher's command on a share still never runs.
- A run-time intake walk and a watcher's listing are bounded (SPEC-94): past 100,000
  files or 10 s the walk stops, and the link's status says which source was cut short,
  which sources after it were not walked, and to narrow its folder or glob. The walk
  never enters the project's `.specto/`, so its cache costs nothing. Before, an
  agent-written `C:/**/*.x` walked the whole drive on every rescan. `intake.preview`
  keeps its own 20,000-file cap and now stops after 10 s too. The submit and the intake
  spec split a source into base and glob with one helper (`pathguard.split_glob`).
- Security fix (SPEC-73): the prompt bar agent's `scratch_append` no longer asks Windows
  whether a network path in its `image` or `file` argument exists; such a path (or a
  device or stream path) is refused by its text first.
- Security fix (SPEC-71): a legacy scratch text or image card can no longer name a file
  outside its own folder. A text card with `file: ../../../x.txt` read that file into the
  pad and then deleted it, an image card moved such a file in, and either asked a
  network share whether its file existed. Only a plain file directly in the card's folder
  is taken now, and a page folder or assets folder that is a symlink or junction to
  somewhere else is never read from or written into at migration.
- Launchers judge a network or device path by its text before any filesystem call
  (SPEC-76): a command in `launchers.toml` that is (or expands to) `\\host\share\x.exe`
  never runs, a cwd like it is refused, and a path to open like it is refused with a
  fix-it; the Open with menu offers nothing for such an item.
- An absolute local source means the same at submit and at run time (SPEC-90). A
  drive-root glob (`C:/**/*.x`) passed the submit but the intake spec cut its root to
  `C:`, which is refused, so the intaker failed when it ran; it now starts at `C:/`. A
  long-path source (`\\?\C:\data\x.png`) was read as a glob because of the `?` in its
  prefix, so an existing file reported missing and a long-path glob got the root `/`.
- The type-to-search latency check moved from the test suite to `tools/bench_search.py`
  (SPEC-89). Its 100 ms wall-clock bound failed in loaded full runs (217-1541 ms) while the
  search itself did no measurable CPU work: the time is Everything's reply over IPC. The
  bench reports min, median and max over 20 runs and fails when the median is over 100 ms.
- Files that land while auto-update starts are shown again (SPEC-83). Since change
  notifications came in, the watcher took its first listing only once they were armed,
  so a file that arrived in that moment (a few to a hundred milliseconds, longer the
  first time) counted as already known: the view never showed it until something else
  changed. The first listing now comes at once, and one more follows when notifications
  are armed.
- A client connects only to a local pipe (SPEC-74). `.specto/endpoint.json` is
  agent-writable, and a pipe address such as `\\host\pipe\x` was opened as written, so
  any `specto` command, MCP call or SDK connect could reach out over SMB and hand that
  host the user's Windows sign-in hash. A pipe address is now a bare name or
  `\\.\pipe\<name>`; anything else is refused before anything is opened.
- A Python link's collection for a 3d view is prepared with the project as its root
  (SPEC-80), as an intaker's is with its source: an OBJ whose `mtllib` leaves the project
  is named under `missing` and never opened. The 3d reader compares an OBJ's folder and
  the root by their resolved names, so an MTL inside a root reached through a junction,
  a symlink or an 8.3 short name is found.
- Security fix (SPEC-75): a Python link's output can no longer make Specto connect to
  another machine. A network path (`\\host\share\x.png`, `//host/...`), an NT object
  path, a device or stream name among the roots and paths a script returns (files,
  content or collection outputs) is refused by its text, with the port's usual fix-it,
  before any file is stat'ed; on Windows that stat would have sent the user's NTLM hash
  to the host. Relative paths, a leading slash meaning a path below the project, and
  drive paths work as before; a project opened on a network share still serves its own
  files. As a backstop, the items host (what the image, video, gallery, pdf, markdown,
  map and html views fetch through) judges each item part's recorded path the same way
  before it looks for the file, whatever produced the item.
- A file or folder renamed only in case (`a.txt` to `A.txt`) on a watched folder is a
  change again, never an arrival, as long as its contents did not change (SPEC-81). The
  watcher handled the rename's two notices in one order only, and a full listing
  (polling, or the 30 s safety net) always read it as one file gone and a new one
  arrived, so a gallery could mark it "new".
- The 3d reader opens an OBJ's `mtllib` only when it resolves inside the root (SPEC-70),
  the rule it already applied afterwards to decide what is servable: an absolute path, a
  `\\?\C:\` path or a `..` path that leaves the root is named under `missing` without
  being read. Local files only; they were read, then listed as unservable.
- An intaker source that is an absolute local glob (`C:/data/**/*.jpg`) no longer fails
  the submit with an exception (SPEC-79). It is not walked: the submit checks only that
  its base folder (`C:/data`) exists. `intake.preview` now refuses the NT object spelling
  of a network path (`\??\UNC\...`) as the canvas document does, instead of reading it
  as a glob under the project folder, and the sources fix-it and description say that an
  absolute local path is accepted.
- A DAE's `<image><init_from>` goes through the same path allowlist before trimesh may
  look for the texture (SPEC-69, `specto_core.pathguard`): a network or device path in
  any spelling is refused by its text in the conversion's own resolver, so the isolated
  child never connects out; the model converts without that texture. Before, trimesh
  stat'ed the path (an SMB connect on Windows) before its own root check refused it.
- Security fix (SPEC-71), the rest of SPEC-67: the scratch pad's other paths are judged
  by their text too. A legacy card in the agent-writable `index.json` with a network
  path was resolved when the store opened (no click), and a dropped Specto item or file
  entry with such a path was asked whether it exists. Now a legacy card with a network
  path keeps its label as plain text, a dropped item with one is skipped, and a file
  entry with one is refused, all before any filesystem call.
- Security fix (SPEC-72): an intaker's `sources` can no longer make Specto connect to
  another machine. A network path as a source (`\\host\share`, `//host/...`, the
  `\??\UNC\...` spelling), a device path or a rooted path that is no drive path was
  stat'ed at submit, before the document's problems were reported, and by
  `intake.preview`, which takes a spec from its caller; on Windows that stat connects out
  over SMB and can hand the host the user's sign-in hash, and agents write sources. Both
  now judge the text first (`specto_core.pathguard`): the submit refuses the source with
  a problem and a fix-it, `intake.preview` answers with an error, and every intake root
  passes the same guard before it is resolved.
- Security fix (SPEC-67): a link in a scratch pad page can no longer make Specto connect
  to another machine. A network path as a link target (`\\host\share\x.png`, `//host/...`,
  the same percent-encoded, a `file://host/...` URL or the `\??\UNC\...` spelling) was
  turned into a network path, and the pad asked whether that file exists on every rebuild
  of its collection, which on Windows connects out over SMB and can hand the user's
  sign-in hash to that host; agents write pad text, so no click was needed. Link targets
  and dropped `file:` URLs now pass the same allowlist as SPEC-61's paths
  (`specto_core.pathguard`) before anything is read; a `file://host/...` URL is no link.
- The 3d reader's check of an OBJ's MTL and texture references at resolve goes through
  the same path allowlist as the items host (SPEC-68, `specto_core.pathguard`): a
  reference naming a network or device path, in any spelling (`\\host\x`, `//host/x`,
  `\??\UNC\host\x`, `%5C%5Chost%5Cx`), is listed as unservable and never looked for
  on disk. It kept the drive before, so nothing reached out; the guard makes that a rule.
- The agent's standing reference of view types is a third shorter (SPEC-56): the usd and
  3d cards, in particular, now say what picks the view and one clause per param (with
  its default on the same line), and the controls and the long form of the params moved
  to `describe view:<type>` (a manifest's new `guide` field). The test now measures the
  reference the app builds (core plus the app's views): 24.3k characters before, under
  19.5k now.
- The usd view keeps its RTX renderer across stage switches (SPEC-64, ADR 0031): it
  clears the runtime stage between two stages instead of starting a fresh renderer, which
  saves 1.0-1.4 s and the "starting" phase on every pick. A 59-switch soak of mixed
  public stages ran clean. `SPECTO_USD_FRESH_RENDERER=1` brings back a renderer per stage.
- Developers can now see inside the RTX first frame (SPEC-65, developer.md "Profiling a
  usd load"): `tools/ovrtx_probe` hands ovrtx carb settings for its CPU profiler or its
  streaming log, and `tools/ovrtx_trace_top.py` summarises the trace. The warehouse's
  5-6 s is ovrtx's material compile and handoff, then texture streaming, not Specto code.
- `tools/soak_usd_switch.py` soaks a usd view's stage switches the way a user makes them
  (mid first frame, a pending load replaced, a failed load, closes during a load) and
  samples memory per load (SPEC-78, developer.md). Its first run found no reuse leak.
- Security fix (SPEC-61): a path in a note's image (relative, or a page asset's), an
  OBJ's material map or a xacro include can no longer make Specto connect to another
  machine. On Windows a network path there (`\\host\share\x.png`, or the `\??\UNC\...`
  spelling) replaced the folder it was meant to sit in, and merely looking for the file
  connected out over SMB, which can hand the user's Windows sign-in hash to that host.
  Such paths are now judged by their text first, through one allowlist
  (`specto_core.pathguard`: a relative path, a drive path, or a POSIX path), and refused
  before anything is read.
- A gallery with auto-update on shows its "+N new" pill again (SPEC-59): files arriving
  in the folders its intaker watches count as new once the gallery shows them, a click
  scrolls to the first of them, and the pill retires when they are in view. The
  arrivals event names the files that arrived (`arrived`), so a filter edit or a rescan
  landing in between marks nothing. `snap` reports the gallery's `new` (`count`,
  `first`).
- Changing a view's type by a submit that keeps its id builds the new type's view
  (SPEC-48). The old host stayed (a 3d view turned gallery kept saying it had no host);
  now it goes, the view's links resolve again for the new type (a 3d view gets its
  scenes prepared), and the new one takes the view's place, paused if the view is off
  screen or collapsed. A collapsed view that pauses is labelled collapsed, not
  off-screen.
- The web build leaves no truncated HDRI behind (SPEC-45): each `.hdr` streams into a
  `.part` beside it and is renamed into place once its sha256 matches, and a source
  checkout's `specto_web.hdri_source` serves a cached `.hdr` only at the manifest's
  size. A build killed mid-download used to leave a cut-off file that the usd view's
  dome light then read.
- In the 3d view a glTF/GLB keeps its own Y up and is no longer turned by the view's
  `up` param (SPEC-50, ADR 0028 amended), the same as a converted DAE. A Z-up STL, a DAE
  and a glTF now line up in one scene under `up: z`. A glTF exported Z up against the glTF
  specification has to be fixed at its source; `up` turns only STL, OBJ, PLY, point
  clouds and splats.
- The generated TypeScript declarations (`packages/specto-web/types/specto-api.d.ts`)
  name every interface with a valid identifier (SPEC-49): the 3d view's state is
  `_3dState`, and a `$defs` name that reaches an interface is mangled the same way, so
  `tsc` accepts the file (it stopped at `interface 3dState`).
- The offscreen `search` flow no longer fails now and then (SPEC-41). The test driver
  answers a `locate` after the window's next frame, so it reads the item tree that frame
  draws: a list applies its model's row changes at its polish, and until then a removed
  row's delegate was still found, visible (3 runs in 8 on `main`). A normal `shell.locate`
  forces nothing; the fix is in the driver alone.
- The real-mouse GUI tools cannot collide on a shared desktop (SPEC-7).
  `tools/gui_session.py` and `gui_drive.py` drive the desktop only while holding the
  desktop lock, and take it themselves when not run under `desktop_lock.py run`
  (`gui_session.py --lock-wait` sets how long they wait); a desktop another session
  holds is refused. The lock is now an OS lock the system frees when its holder process
  ends, so it never goes stale; `desktop_lock.py` keeps `run` and `status` (`acquire`
  and `release` are gone), and `--keep` leaves the app open but releases the lock when
  the session exits. `--fresh` (also in `gui_qtdrive.py` and the suite's reseeding)
  wipes, under the lock, only a folder a GUI session created; delete a `--work` folder
  from before this once. A session given no `--project` runs on a folder of its own
  under the temp dir, and later sessions sweep old ones a killed session left.
- A usd view on a machine with neither USD renderer now says so (SPEC-26). Without the
  `rtx` and `storm` extras (a plain `uv run` re-syncs them away) the view showed the stub
  source's test pattern with health `ok`, and the only clue was "Renderer: Stub". Health
  stays `ok`, but the status line and `snap`'s `fallback_reason` now name what is missing (ovrtx
  not installed, no OpenUSD imaging build) with the fix, and one notice says it. A
  fallback a test or scripted flow asks for (a disabled or faked capability) stays silent.
- Gallery thumbnail cache follow-ups (SPEC-17). Thumbnails of files that were deleted or
  changed leave `.specto/cache/thumbs/`, pruned in the background at most once a day
  when a gallery opens. Only the cache's own files are touched (`<hash>.png` in its
  folder and a killed writer's `<hash>.<pid>.tmp`); a PNG with no source recorded, links
  and junctions are left alone. A missing file inside the project is pruned; one outside
  it is pruned only when its folder is still there, so the thumbnails of sources outside
  the project on a drive that is not plugged in are kept. Long code and JSON lines wrap
  on excerpt cards instead of being cut at the edge, continuations keeping their indent
  (old clipped cards are rendered again). Big images (2 MP and up) keep their thumbnail
  on disk too, so a reopened project reads a 12 MP PNG's thumbnail in under a
  millisecond instead of decoding it again (about 200 ms); smaller images decode as
  before; an image's cache key holds the decoder's version and options. A video inside
  an archive shows its poster frame: the member is copied into the cache folder for
  libmpv and removed again, as a job of its own, up to 512 MB (64 MB from a compressed
  tar, which is read into memory), only with room left on the drive and within 15 s,
  and a cancelled job stops it; past any of those, or with no cache folder, it keeps
  the kind card.
- Paused galleries, images and videos give back their GPU memory (SPEC-3, ADR 0030). A
  paused view is one off-screen, collapsed or behind the overworld. After 3 s paused,
  the view leaves the scene: the gallery's atlas and the video's frame buffer and mpv
  render context are freed, and an image lets go of its decoded picture. A view panned
  out and straight back keeps everything. Each comes back as it was: scroll, zoom,
  selection, the frame shown, playing or not. Coming back costs
  the decode: a gallery re-decodes its visible thumbnails (about 0.6 s), an image its
  picture (0.4 s for a 24-megapixel photo), and a video reopens its file (about 1.4 s).
  An off-screen video kept about 265 MB even if never shown and now keeps under 2 MB; a
  gallery with a filled atlas kept 67 MB and now keeps 1 MB. Web views keep their pages,
  because QtWebEngine offers no release that pays off. `tools/bench_gpu_release.py`
  measures it all on the GPU tier. Also fixed: gallery thumbnails could stay half faded
  in when the app was busy.
- 3d view meshes, follow-ups (SPEC-58): when Babylon's MTL loader cannot take the hook
  that strips texture map options, the view's health says so ("OBJ texture map options
  are not stripped"). Two resolves converting one DAE at once no longer fail with "the
  conversion wrote no readable GLB": the second waits for the first. A crashed
  conversion's temporaries are swept from the cache after an hour.
- A usd view's stage load now reports where its time went (SPEC-27). Once the stage's
  first complete frame is out, the source sends `load_timings` (the renderer swap, the
  stage opened, the renderer's stage populated, the environment set up, from there to
  that frame, the total), and `snap` shows them as `load_timings`.
  `tools/bench_usd_load.py` times loads in the source alone, fresh or reused renderer,
  with an optional py-spy profile. On a public 26k-prim warehouse with warm caches a
  reload takes 7-10 s, 5-7 s of it the renderer's first frame, and the same with every
  texture swapped for a 1x1 image: the time is materials and geometry, not texture
  decode. The other numbers (the fresh renderer's swap, `reset_stage`, ovrtx's caches)
  are in `docs/setup/developer.md`, "Profiling a usd load".
- The agent's change and yours both land when you edit the canvas while it works
  (SPEC-18, ADR 0013 amendment). Its submit is merged field by field with what you
  changed since its turn began: you drag a view while it relabels the view, and both
  stick; a whole document it read before your drag keeps your drag. Only a field you
  both changed is refused, and the agent keeps your value or asks you. The agent is
  judged against what it last wrote, not against the turn's start: undo its change
  mid-turn and its next document keeps your undo instead of doing the change again (its
  own undo, from the undo tool, counts as its word taken back). The agent may also
  leave the label out of a plain move, resize or relabel; the app writes it from the
  change ("moved kobi"). A change of the canvas off the GUI thread (or off the canvas's
  serialise lock, which every endpoint takes) now warns in the app and fails the tests.
  `specto_sdk.testing.TcpEndpoint` now takes the `InProcessEndpoint` it serves
  (`TcpEndpoint(ep)`), not a handler.
- Auto-update no longer lists a watched folder every second (SPEC-8, ADR 0027). Watched
  links follow the system's change notifications (ReadDirectoryChangesW, inotify,
  FSEvents) and apply only the paths they name. On a 100,000-file folder the watcher's
  idle cost fell from about a fifth of a core to 0.2 %, and an arrival's collection lands
  in about 2.6 s instead of 7 s. A full listing still runs every 30 s (10 s on a network
  drive, at most 30 s apart) as a safety net, once a write storm settles and when
  Windows reports lost notices. A watched folder renamed or replaced is watched again on
  its path; a case-only rename is a change, not an arrival; writers' `.*.tmp` and
  `.*.part` temporaries are ignored; links watching one folder share one watch. Where
  notifications cannot be trusted (a network file system on Linux or macOS, a source not
  there yet, a drive that sends no notices) the watcher polls as before, tries
  notifications again at a doubling gap up to 5 minutes, and the status bar says
  "auto-update on (polling: ...)". `SPECTO_WATCH=poll` forces polling. New event
  `link.watching`. On Windows a watched folder holds a handle, so the folders above it
  cannot be renamed while it is watched, nor for 5 s after (a folder nobody follows
  keeps its watch that long, so switching auto-update off and on reuses it).
  **New runtime dependency:** watchdog.
- The gallery's render thread no longer builds thumbnails while the GUI waits (SPEC-1).
  A pushed thumbnail goes to the item's own prepare thread (every tier's downsample, its
  gutter, its mip chain; ADR 0004). The render thread only uploads prepared cells, at
  most 24 tiles and 3 ms per frame. A new atlas page is cleared on the GPU
  (`glClearTexImage`) instead of a CPU fill uploaded to every mip level (21 MiB for a
  2048 px page). Measured with `tools/bench_gallery.py` against its `--before` mode
  (the same build preparing on the render thread and filling pages on the CPU, as
  before), six interleaved 30 s runs each, 13,200 images scrolled at 40 rows/s, decode
  workers at normal priority on both sides, on a machine shared with other work. In
  five of the six runs after the change the item's sync averages 1.1-1.2 ms (was
  3.8-4.6) with a worst of 3-5 ms (was 15-23), the frame p99 is 26-33 ms (was 33-40)
  and the window draws 60-64 fps (was 47-56). Frames over 33 ms fell from 19-64 per run
  to 1-14; one per run on both sides is a gen-2 collection on the GUI thread (105-156
  ms with 13k items; SPEC-54), and the rest after the change waited on the GUI thread
  or the swap, never on the render thread's own work (about 5 ms at most). The sixth
  run had a 2 s burst of long frames, three of them 35-54 ms from sync to the end of
  render, that no other run showed (69 frames over 33 ms). Decode workers now run below
  normal priority; it made no measurable difference to these numbers. A thumbnail
  larger than the large tier now rounds its shrunk size to the nearest pixel, as the
  other tiers do, where it truncated (at most 1 px larger). `tools/bench_gallery.py`
  reports frames over 33 ms and the worst frame from the item's own render-thread
  timing (`GalleryItem.frameTimes`), beside the gen-2 collections; its criterion fails
  on a frame over 33 ms that no gen-2 collection overlapped (that exemption goes when
  SPEC-54 lands); `--trace-stalls` names GUI-thread stalls.
- After a project slash command (`/layout review`), the agent's next turn gets the
  canvas document and the project's commands again (SPEC-30). A slash command goes to
  the agent without the canvas context, yet the bar counted the document as seen, so the
  next turn could tell the agent the document was unchanged when it had never seen it.
  The same holds after a turn that never reached the agent: its session failed to start,
  or it ended with no reply of the agent's (not logged in, or an API error such as
  "overloaded", SPEC-52).
- Switching projects from the app no longer risks a console window popping up when the
  new window's agent or workers start (SPEC-28). The project switch now starts the new
  app the way `specto open` does, with a hidden console rather than none, through one
  shared helper (`specto_core.detached`) that the launchers use too. An app running
  under `pythonw.exe` relaunches with the `python.exe` beside it. The new window also
  breaks away from its parent's job when the job allows, so it outlives the old window
  even when that one was started by `uv run`.
- A folder row's modified time is the folder's own (SPEC-40). On Windows the time the
  listing showed came from the folder's entry in its parent, which falls behind after a
  change for as long as nothing opens the folder (a file added 5 s after the folder was
  last opened left the row 5 s behind, and it did not catch up on its own). The listing
  now stats each folder, about 20 us a folder locally and milliseconds over a network
  drive, and a listing no longer wanted (a new project, a new search) stops between
  entries. A junction or link the source follows (`follow_links`) shows its target's
  time.
- A usd view counts toward the one live RTX view per canvas only where its renderer is
  RTX on this machine (SPEC-36). `auto` on macOS, or on a machine without ovrtx, renders
  with Storm and no longer collapses another stage's view to make room. A view collapsed
  under the old rule stays collapsed until you expand it (its header's expand, or a
  double-click on its file). Scripted flows can play a machine with a capability through
  `SPECTO_FAKE_CAPABILITIES` (comma-separated, e.g. `ovrtx`): present for every choice,
  with the stub USD source in place of the renderer.
- The 3d view opens STL, OBJ and COLLADA (`.dae`) meshes (SPEC-42, ADR 0028), from a
  double-click (dedicated) or a Ctrl+double-click (contextual) in the file tree and in
  any `@3d` intaker. STL and OBJ load with Babylon's own loaders, an OBJ with its MTL and
  textures from next to it (`../textures` too, inside the project; one it cannot reach is
  named in the view's health); a mesh without a material draws in grey. Their unit is the
  view's new `mesh_unit` param (m, cm, mm, in; default m), and its `up` param stands Z-up
  robot meshes upright. A DAE is converted to a GLB on first open (a child process, 120 s
  and 256 MB at most), written next to it as `<name>.dae.glb` (the converted mesh;
  Specto's cache when the folder cannot take it) and written again whenever the DAE
  differs from the one it was made from, an older copy included; an open view loads the
  new one. Its `<unit>` and `<up_axis>` are applied, so it stands upright whatever `up`
  says. STL and OBJ files over 512 MB are refused with the reason.
  **New runtime dependencies:** trimesh and pycollada (with python-dateutil and tzdata).
- Gallery captions sit on the thumbnails (SPEC-6): each key overlays its tile's bottom
  edge, light text on a dark scrim that reads on light and dark images, and takes no row
  height, so more tiles fit. A time-linked gallery marks its current item (the frame at
  the playback time) with a `now`-coloured bar and "· now" after the caption, apart from
  the selection ring; following playback no longer moves the selection, and `snap`
  reports the followed frame as `current`. The arrow keys, Enter, Space and the keyboard
  context menu act from the user's pick, not from the followed frame. A thumbnail too
  small or too short for its caption (a panorama) shows none and no scrim. The ring and
  the scrim now composite over the image, so they also show on transparent parts of a
  thumbnail. New theme tokens: `image_scrim`, `text_on_image`, `current_mark`.
- Switching a usd view's view mode can no longer freeze the app (SPEC-33, ADR 0026). On
  a stage with dense colliders, collision built its convex hulls for minutes on the
  renderer's thread, the source stopped reading, and an orbit's camera moves blocked the
  GUI thread on a full pipe; a canvas saved in collision hung on "streaming textures" the
  same way. Hulls now come from Qhull (milliseconds), built once a stage on a thread of
  their own while the picture goes on, with "building the collision overlay" in health
  and the pill on "Collision…" meanwhile; a failed build is said once and tried again on
  the next ask, and one past 90 s answers an error. The host queues what it sends a frame
  source, camera, time and size updates collapsing to the newest, and the source keeps
  reading while a command runs. **New runtime dependency:** scipy (for Qhull).
- The file tree's search shows its hits inside the tree instead of a flat list (SPEC-38,
  ADR 0022 amendment). While the search box has text the tree shows only the hits and the
  folders above them, those folders open; a folder whose own name matches is a hit too,
  shown in full when hits are under it, closed when none are, and opening it lists it.
  Every gesture works on hit rows as on any row (click, Ctrl, Shift, double-click,
  Ctrl+double-click, the context menu, drag), and Down from the search box moves to the
  first hit; details mode shows a file's time and size and, for a folder only on the way
  to hits, how many hits are under it. Clearing the search brings the tree back as it was
  (open folders, scroll), picks kept; picks set from outside meanwhile (the agent, a
  linked selection) apply at once and show in the tree when the search clears. The search
  tree is built from the hits alone, so nothing is listed for it. `FileSearch.search`
  takes a `HitFilter` (`TreeLister.hit_filter()`) whose folder predicate returns folders
  as hits; the flow `v2-232-search.txt` covers the new behaviour.
- Opening or expanding a view past a quota makes room instead of failing (SPEC-34, ADR
  0025). A double-click on a second stage while the first stage's usd view is live was
  refused with "canvas document has 1 problem" (one live RTX view per canvas) and opened
  nothing; now the second stage opens its own usd view and the first collapses to its
  title bar in the same undo step, with a notice naming it and the quota. A double-click
  on the first stage again expands its view the same way, as does the header's expand.
  The same holds for every quota (a fifth video, a fourth 3D viewport, a ninth web view).
  Locked views are never collapsed. `canvas.open_file` reports the views it collapsed in
  `collapsed` (each with every quota it was collapsed for) and an `expanded` action; an
  agent's `canvas.submit` over a quota is still refused with the fix.
- A double-click on a file in the file tree opens a dedicated view; Ctrl+double-click the
  contextual preview (SPEC-32, ADR 0023). The dedicated view is of the type that shows the
  file's kind (image, video, markdown, json, pdf, html, 3d, usd, map), fed that one file
  by a pinned link from the project source, labelled `<name> · <folder>`; the same file
  again reveals it (selected, panned into view) instead of opening another, and a file no
  view shows opens a new `text` view saying "Not supported: <name> (<ext>)". The preview
  on the tree's picks now says "Contextual · follows selection" in its header and on its
  overworld card; a Ctrl+double-click leaves the file selected, and a kind the preview
  cannot render (a usd stage) opens dedicated instead. The file tree's context menu gains
  "Open in its own view" and "Open in contextual view"; `canvas.open_file` gains `mode`
  (`contextual`, the default as before, or `dedicated`) and reports the mode it took. The
  flow language gains `ctrldblclick`.
- The usd view gets an environment light (SPEC-31): the VIEW panel's Stage / Sky / HDRI
  control (`params.environment`, one user submit per change, kept across stages, reported
  by `snap` and `describe view:usd`, settable by the agent) lights the stage with its own
  lights (and #148's fallback dome), with one of NVIDIA's seven dynamic skies (a Sky list,
  `params.sky`: clear, cirrus, light and heavy cumulus, overcast, night, the textured
  cloudy one; an MDL dome with a sun, RTX only) or with one of the 3d view's five HDRIs as
  a dome light (an HDRI list, `params.hdri`). The sky's **time of day**, **cloudiness** and
  **haze** sliders (`params.time_of_day` in hours, `cloudiness` and `haze` 0-1, null for the
  sky's own value) drive it live through the material's own inputs, the sun moving with
  the time of day and the viewer's own sun light with it (the textured sky takes the time
  of day and the cloudiness; it has no haze), and a **Ground** toggle (`params.ground`,
  off by default) brings in the floor of the preview scene the skies ship with. The
  environment is composed over the stage in the viewer's session, never written to the
  file, and adds to the stage's own lights (ADR 0024): under RTX a reference swapped at
  runtime, under Storm a sublayer of the session layer. Storm cannot render MDL and shows
  an HDRI for the sky (the panel shows which, and lets you pick it); a sky or an HDRI not
  fetched yet falls back the same way, each said under the control, in `snap`
  (`environment_note`) and to the agent. The skies and, on an installed app, the HDRIs
  are fetched on first use, never committed (the skies' licence allows no stand-alone or
  public-repository redistribution): off the GUI thread, from NVIDIA's public bucket and
  Poly Haven, each file pinned by sha256 and size, cut off past its size and checked
  before it is kept, under a lock on the folder, into the user's Specto data folder
  (`<user dir>/skies`, `<user dir>/hdri`; the textured sky's 67 MB of textures last), each
  sky packed as one `.usdz` with its MDL inside, with the progress under the control and a
  plain message offline. A source checkout's web build supplies the HDRIs.
- The usd view gets an orbit camera and F frames the whole selected hierarchy (#39). The
  VIEW panel's Free / Orbit control (`params.camera_mode`, one user submit per change,
  reported by `snap` and `describe view:usd`, settable by the agent) switches between
  Unreal Editor's free camera and one that turns around a pivot: drag orbits the
  selection's centre, else the point under the press, else the point ahead; middle-drag
  pans; right-drag and the wheel dolly toward the pivot; Alt changes nothing and a click
  still picks. Switching keeps the camera where it is, and the status bar's line follows
  the mode. F and the panel's new Frame selected button frame the union of each selected
  prim's whole subtree (the source's `bounds` answers a prim's subtree at the stage's
  current time, visibility and purpose honoured), so an Xform or Scope frames all of its
  children; prims without bounds keep the picked-point cube.
- A folder row's details line is never empty (#38): with details on it shows the folder's
  own modified time, coloured by age like a file's, and once the folder is listed how many
  items it shows (`12 items`, `empty`); an archive shows its file's size; a folder whose
  time is not known yet says `not listed yet`. Every row keeps the one row height. The
  time comes from one stat of the folder itself (SPEC-40: the copy in its parent's
  directory entry falls behind on Windows): no walk, and nothing is read under a folder
  that is not open. Auto-update carries a folder's new time.
- The file tree's search matches the path, not only the name (#36): every word must occur
  somewhere in the file's path below the project folder (`notes readme` finds
  `docs/notes/readme.md`; `docs/read` and `docs\read` match across the separator), never
  in the folders above it; files whose name holds every word rank above those reached
  only through their folders. Both backends agree. Everything is asked for a word that
  also occurs in the project's own path as a regex anchored below the project (as a plain
  term it would match every file), and its candidates are read through up to a bound,
  past which the walk answers rather than an unfinished list.
- The mark is the E4 redraw (#32): the same S on the same grid, its tail now hooking back
  under the bowl and tapering to a point, the eyes r 6 where E4 places them; every asset
  follows (the body, its centre line, the 16 px drawing, the eye poses, the app icon,
  `specto.svg`, `specto.ico`).

## 0.2.0 - 2026-11-01

The first numbered release: Specto v2 as it stands on the mainline. Versioning starts
here; 0.1.0 was the number the packages carried while v1 and v2 were built, and nothing
was tagged.

### The canvas

- Agent-first: the agent composes the canvas (views, links, positions) through six tools
  over the canvas document; the user looks, interacts and arranges. The agent is a Claude
  Code session behind the agent icon and the hover thread panel, with its own prompt,
  slash commands, saved skills and scoped `.specto/` data files.
- One canvas per project, a Pydantic canvas document, every change (the user's and the
  agent's) one undo step in time order, journaled so the history survives a relaunch.
- Two layers, the pannable canvas and the float layer; the overworld (Tab) shows every
  view as a card with the links drawn as wires; snapping, culling, window frames.
- The tile floor under the canvas and the overworld, with agent, new-view and selection
  cues.
- The scratch pad: one per project, markdown pages as tabs under `.specto/scratch/`,
  fed by drops, paste and the agent.
- Drag out of views: gallery tiles, the image or a crop of it as a PNG, text selections
  from the web views, file tree rows.
- One context menu for the shell (right-click, Shift+F10, the Menu key); launchers open
  files in external programs from `launchers.toml`, per machine or per project.

### Views

- File tree, gallery, image, video (libmpv, sound), markdown, json, html, pdf, map
  (MapLibre, basemaps), 3D (Babylon.js: point clouds, glTF/GLB, splats, HDRI
  environments, view modes), usd, preview and scratch, each with the shared header,
  footer and side-panel standard.
- The usd view runs a separate source process: NVIDIA RTX through ovrtx (`--extra rtx`)
  or Hydra Storm from an OpenUSD imaging build (`--extra storm`); `auto` is RTX first on
  Windows and Linux and always Storm on macOS. Unreal Editor viewport navigation, view
  modes (lit, unlit, wireframe, collision), picks, outliner, time scrubbing, a renderer
  that dies says why.
- Walk-throughs: the agent plans and plays a camera walk along the canvas's links.

### The file tree

- Lists one folder at a time, on expand, on its own worker thread, and never scans the
  whole project for itself (#231, ADR 0022): a 150k-file folder shows rows in about 10 ms
  instead of 7 s. Everything starts collapsed but a chain of single-child folders from the
  root; a folder pick still means every file under it, resolved on the worker; restored
  picks, the `selection` input and `canvas.open_file` list the folders they need first;
  auto-update follows the loaded folders only; counts and sizes show where known.
  `project.all_files` keeps its meaning for the views pinned to it; the project node shows
  no count until one of them has scanned the folder.
- Type-to-search (#232): a search box at the top of the tree (typing in the focused tree
  starts one); the hits replace the tree, best first; click picks, double-click opens, the
  target button shows the hit in the tree, Escape returns. On Windows, Everything answers
  over its SDK DLL when it is running and indexes the project (optional; fetched once by
  `tools/fetch_everything_sdk.py`); otherwise, and elsewhere, a walk of the folder. The
  footer says which backend found nothing. Search never looks inside archives.
  `SPECTO_SEARCH_BACKEND=scan` forces the walk.
- The GUI flows (`tools/gui_flows`): `expand` opens the closed folders above its target
  first, in both drivers, and waits for a freshly opened folder's rows before it clicks the
  next chevron; flows that clicked under a top folder open it first; two offscreen flows
  cover the search box (`v2-232-search.txt`, under the scan backend) and a big folder
  opening one level at a time (`v2-231-lazy-tree.txt`).

### Links

- Ports on every view; data, selection, time and camera links; follow links on a key
  field; port tips and port capsules.
- Python links: per-pick scripts the agent writes under `.specto/links/`, run out of
  process only after the user approves the file; typed outputs.

### Clients, fleet and launch

- `specto` (CLI), `specto-mcp` (MCP server) and `specto_sdk.Client`, all generated from
  `api-info.json`; `specto --version` prints the release.
- `specto open [PATH]` launches the app from a global CLI; `specto instances` and
  `specto message <name> <text>` reach a running window by its instance name.
- Fleet: instance names, peer requests from other nimitz fleet members with allowed
  recipients, `fleet_status` and `fleet_send` for the agent.
- A Claude Code plugin (`specto` skill, `/specto` command, the MCP server) shipped as
  package data with an install plan.

### Platforms and setup

- Windows 11 and Ubuntu 24.04 build, run and test; macOS (Apple Silicon) builds the
  native plugin and runs Storm on OpenGL 4.1 core.
- Setup guides: `docs/setup/developer.md` (build, test and run a checkout) and
  `docs/setup/user.md` (the first launch, the agent and the basics). There is no
  installer yet (#200).

### The GUI flows run offscreen, in three tiers

- A second executor for the flows (#237): `tools/gui_qtdrive.py` starts
  `specto-app --test-driver` and sends Qt test events on the app's own GUI thread
  (`specto_app.testdrive`), so a run opens no window, takes no focus and moves no mouse.
  The driver exists only behind the flag: a normal launch has none. Under it the clipboard
  is in-memory (`specto_app.clipboard`), mpv plays into the null audio output, launchers
  start only the flows' fake programs, `window.raise` raises nothing, and each run has its
  own settings dir and process, so entries run in parallel (`--jobs`, at most 4).
- Every flow belongs to one of three tiers (`TIERS` in `tools/gui_flows/v2_suite.py`,
  checked by `test_gui_tiers.py`): `offscreen` (the default, most flows), `gpu` (a real
  window that never takes the focus: RTX, Storm, mpv video, WebGL pages and the pixel
  asserts that need the real scene graph) and `mouse` (pyautogui under the desktop lock,
  only native drag and drop). `--tier` runs one, `--list` prints it, and the report is one
  line per flow in `<out>/suite-<tier>.txt`. Six orphan flows joined the suite; the
  wheel events now carry timestamps, so a run of notches no longer folds into one flick.

### Publication

- MIT licence: `LICENSE`, the `license` field in every package, and
  `THIRD_PARTY_NOTICES.md` for the vendored, bundled and fetched components. Issue
  numbers (`#NNN`) in the code and docs refer to the prior tracker, not to this
  repository's issues.
- The build-time dependencies (the Qt SDK, libmpv, the OpenUSD imaging build, the
  Everything SDK) default to `~/specto-build` on every platform; `SPECTO_BUILD_ROOT` moves
  the root, `SPECTO_QT_ROOT`, `SPECTO_LIBMPV_DIR` and `SPECTO_OPENUSD` one entry each.
- The test dataset is generated from nothing by `tools/make_testdata.py` (two synthetic
  frame series `cam-a` and `cam-b` at different rates with sidecars and stamps from
  1700000000, a video, GeoJSON, notes, a point cloud, a mesh and archives); nothing else
  is needed to run the tests. `--out DIR` writes it elsewhere for `SPECTO_TESTDATA`.
