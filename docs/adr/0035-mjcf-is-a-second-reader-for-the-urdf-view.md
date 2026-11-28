---
status: accepted
date: 2026-11-28
---

# MuJoCo's MJCF is a second reader feeding the urdf view's robot model

Builds on ADR 0029 (a robot is a `urdf` view: Python parses it, the Babylon.js page does the forward kinematics) and ADR 0028 (robot meshes). The board is unreachable from the machine this was built on, so no task id.

## Context

Robot data also comes as MJCF, MuJoCo's model format: an XML file with a `<mujoco>` root, a tree of bodies with joints and geoms, mesh assets, `<include>` files, `<default>` classes and a `<compiler>` element that sets the angle unit and the asset folders. Users want what the urdf view gives a URDF: the robot as modelled, its joints moved, its limits and collision shapes. Running the physics is a separate question (another investigation) and is not decided here.

MJCF differs from URDF in ways a viewer has to settle: a body may have several joints or none, a joint sits anywhere in its body's frame, angles are degrees unless the compiler says radians, shapes include capsules and ellipsoids, a geom is visual or colliding by its group and contact bits rather than by its element, and the format has no file extension of its own (`.xml`).

## Decision

1. **A second reader, not a second view.** `specto_readers.mjcf` turns an MJCF into the model of ADR 0029's host and page contract, and `build_robot` resolves its files, serves them and reports what is missing exactly as for a URDF. The view type stays `urdf` and its page, params, ports, pose mechanism (`params.joints`), selection and health are unchanged. A second view type would copy the page and its contract for the same picture; a 3d view mode was already rejected in ADR 0029.
2. **The standard library, nothing of MuJoCo.** The reader is Specto's own, on `xml.etree` through the same refusal of a DOCTYPE or entity declaration. The `mujoco` package would give the compiled model, but it is a 30 MB native dependency whose compiler opens whatever path the file names; a viewer needs the tree and the numbers, a few hundred lines. The reader is checked against MuJoCo itself outside the repository (see Consequences).
3. **The root element says what a file is, never its name.** `build_robot` reads `<robot>` as a URDF and `<mujoco>` as an MJCF; anything else is an error naming both. A new data kind `mjcf` (alias `@mjcf`) is every `.xml` by extension, as `joint_track` is every `.csv`; the urdf view accepts `urdf` and `mjcf`. Because `.xml` names a thousand formats, the `mjcf` locator carries a content test (`LocatorManifest.content`, `kinds.CONTENT_TESTS`): a double-click opens the urdf view only when the file's first 64 KB show a `<mujoco>` root (read as text, inside the project, never past a DOCTYPE), and any other `.xml` opens as before. A view handed an `.xml` that is no robot (through `@mjcf` over a folder) says so in health; a screener that names the model file is the better feed.
4. **How MJCF maps onto the model.**
   - The world body is the root link `world`; a body is a link. An unnamed body or joint gets a name (`body3`, `<body>_joint`), made unique.
   - A body's joints become a chain in the order written, one model joint each, with a link without geometry (`<body>__<joint>`) between two of them; a body without a joint hangs on a `fixed` joint (`<body>_fixed`). The model's joints turn about their child link's origin, so a link's frame is its body's frame moved to its last joint's `pos`, and the body's geoms, inertial and child bodies are placed from there.
   - `hinge` is `revolute`, or `continuous` when it has no limit; `slide` is `prismatic`; `free` is `floating`; `ball` is a new joint type `ball`. The last two get no slider. A joint is limited as MuJoCo decides it (`limited`, else a `range` under `autolimits`).
   - Values are MuJoCo's qpos, in radians and metres: degrees are converted, and a joint's `ref` is taken into its origin, so the pose at `ref` is the model as written and `params.joints` means what `qpos` means. The zero pose is qpos 0, which differs from MuJoCo's initial pose only for a joint with a `ref`.
   - `<equality><joint>` with a linear `polycoef` is a mimic joint; a curved one is not shown as coupled.
   - A geom is a visual when its `group` is 0, 1 or 2 (what MuJoCo's viewer shows by default) and a collision when its `contype` or `conaffinity` is not 0; one that is neither is left out. Its colour is its `rgba` when it sets one, else its material's, with the material's 2D texture.
   - Sizes become the model's: full sizes from half sizes. The contract gains two shapes, `capsule {radius, length}` (the cylinder part, along Z) and `ellipsoid {radii}`, which the page builds; ADR 0029's contract section is amended with them and with `ball`.
5. **Files follow the URDF rules, with MJCF's own lookup.** A mesh or texture file is looked for where MuJoCo looks: an absolute name as it is, else under `meshdir` / `texturedir` (`assetdir` sets both), itself absolute or relative to the main model file. The reference then goes through the same guard and scope as a URDF's relative reference: only the project (MJCF names no packages), only mesh and image types, never the network. An `<include>` is read relative to the main model file (MuJoCo's rule), once per file, at most 64 files, only inside the project; one that cannot be read is an error, since the model is not whole without it. Elements nest at most 200 deep.
6. **What is not shown is said.** `plane`, `hfield` and `sdf` geoms and the elements that add bodies Specto does not build (`replicate`, `attach`, `composite`, `flexcomp`) are counted in the result's `notes`, which turn health `warn` ("1 plane geom not shown") and show in `snap`. A mesh that is not a file (inline vertices) is listed missing. Actuators, tendons, sensors, sites, cameras, lights, keyframes and contact pairs are not read and not counted: they are not the robot's shape.

## Consequences

- No new dependency. The reader was compared with MuJoCo 4.0.1 (in a throwaway environment, not a test dependency) on three MuJoCo Menagerie robots and a synthetic model using degrees, a non-default `eulerseq`, frames, `ref`, several joints per body with their own `pos`, `fromto`, `zaxis` and `xyaxes`: every body's orientation and inertial position, every primitive collider's pose and size, the limits, the visual and collision counts and the colours agree to 1e-12 over random poses. That comparison found that MuJoCo turns a `fromto` geom's +Z from the second point to the first, the reverse of its reference text; the reader follows the program.
- Every `.xml` now has the data kind `mjcf` by extension (as every `.csv` has `joint_track`); no view but the urdf view accepts it, and only a double-click's content test gives one a view of its own.
- An MJCF scene with a floor shows `warn` for its plane. That is one amber note on most scene files; the ground grid stands in for the floor.
- MJCF's `keyframe` poses, sites and tendons are later work, as is a keyframe as the starting pose. Physics is out of scope here.

## Considered options

- **Its own view type (`mjcf`)**: rejected (decision 1).
- **Converting MJCF to URDF text and parsing that**: rejected. URDF cannot say a capsule, an ellipsoid, a ball joint or a joint off its body's origin, and the text would be a second format to keep exact.
- **The `mujoco` package as the parser**: rejected for the viewer (decision 2). It remains the reference the reader is checked against, and is the natural base if physics comes.
- **Telling MJCF by file name (`*.mjcf`, `scene.xml`)**: rejected; published models are plain `.xml`.
- **Sniffing every `.xml` at intake**: rejected for now. Intake decides kinds by extension for every format, in worker processes that take plain data; a content test there is a larger change than one format justifies. The double-click is where a wrong guess would show.
