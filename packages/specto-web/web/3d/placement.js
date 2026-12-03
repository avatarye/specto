/* Placements of 3D items (ADR 0034): the math the 3D page uses to stand, turn, scale and
 * move one item in its view, from the view param `placements` (by item key). It matches
 * the host's `specto_app/views/placement.py`, which carries pick rays into an item's own
 * coordinates; change both together.
 *
 * An item's point goes to the scene, innermost first: its up turn (the placement's up,
 * else the file's declared up, else the view-wide `up`), then `scale`, then `rotation`
 * (degrees about X, then Y, then Z), then `position`. The page hangs every item on its own
 * `place:<id>` node (position, rotationQuaternion, scaling: Babylon applies them as
 * scale, rotate, translate) with an `up:<id>` node under it. The scene is right-handed,
 * Y up. Plain functions on `SpectoPlacement`: no Babylon here. */
(function () {
  "use strict";
  const PRESETS = ["+x", "-x", "+y", "-y", "+z", "-z"];
  const VIEW_UP = { y: "+y", z: "+z" };
  const D = Math.PI / 180;
  // preset -> the up node's rotation (radians about X, Y, Z; one axis each), taking that
  // item axis to the scene's +Y
  const UP_TURNS = {
    "+y": [0, 0, 0],
    "-y": [Math.PI, 0, 0],
    "+z": [-Math.PI / 2, 0, 0],
    "-z": [Math.PI / 2, 0, 0],
    "+x": [0, 0, Math.PI / 2],
    "-x": [0, 0, -Math.PI / 2],
  };

  function vec3(v, fallback) {
    if (typeof v === "number" && isFinite(v)) return [v, v, v];
    if (!Array.isArray(v) || v.length !== 3 || !v.every(function (x) { return typeof x === "number" && isFinite(x); })) {
      return [fallback, fallback, fallback];
    }
    return v.slice();
  }

  /** The well-formed placement of item `id` in `params` ({} when it has none). */
  function of(params, id) {
    const all = params && params.placements;
    const p = all && typeof all === "object" ? all[id] : null;
    return p && typeof p === "object" ? p : {};
  }

  /** The up preset an item stands on: its placement's, else its file's declared up
   * (`entry.up`: "y" or "z"), else the view-wide `up`. */
  function effectiveUp(params, entry) {
    const own = of(params, entry.id).up;
    if (PRESETS.indexOf(own) >= 0) return own;
    if (VIEW_UP[entry.up]) return VIEW_UP[entry.up];
    return VIEW_UP[params && params.up] || "+y";
  }

  /** A placement's fields with the defaults filled in: {up, rotation, position, scale}. */
  function resolve(params, entry) {
    const p = of(params, entry.id);
    return {
      up: effectiveUp(params, entry),
      rotation: vec3(p.rotation, 0),
      position: vec3(p.position, 0),
      scale: vec3(p.scale, 1),
    };
  }

  // Hamilton quaternions [x, y, z, w]; a * b turns by b, then by a
  function qmul(a, b) {
    return [
      a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
      a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
      a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
      a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2],
    ];
  }
  function axis(i, deg) {
    const h = deg * D / 2, q = [0, 0, 0, Math.cos(h)];
    q[i] = Math.sin(h);
    return q;
  }

  /** Degrees about X, then Y, then Z, as a quaternion [x, y, z, w]. */
  function eulerToQuat(r) {
    return qmul(axis(2, r[2]), qmul(axis(1, r[1]), axis(0, r[0])));
  }

  /** A quaternion [x, y, z, w] as degrees about X, then Y, then Z (Y in -90..90). */
  function quatToEuler(q) {
    const n = Math.hypot(q[0], q[1], q[2], q[3]) || 1;
    const x = q[0] / n, y = q[1] / n, z = q[2] / n, w = q[3] / n;
    // the rotation matrix's entries this decomposition needs (R = Rz Ry Rx)
    const m20 = 2 * (x * z - w * y);
    const m21 = 2 * (y * z + w * x), m22 = 1 - 2 * (x * x + y * y);
    const m10 = 2 * (x * y + w * z), m00 = 1 - 2 * (y * y + z * z);
    const sy = Math.max(-1, Math.min(1, -m20));
    let rx, rz;
    const ry = Math.asin(sy);
    if (Math.abs(sy) < 0.999999) {
      rx = Math.atan2(m21, m22);
      rz = Math.atan2(m10, m00);
    } else {
      // gimbal lock: Y at +-90 (R = Ry Rx with Z at 0): the whole turn goes on X
      const m12 = 2 * (y * z - w * x), m11 = 1 - 2 * (x * x + z * z);
      rx = Math.atan2(-m12, m11);
      rz = 0;
    }
    return [rx / D, ry / D, rz / D].map(function (v) { return Math.round(v * 1e6) / 1e6; });
  }

  /** Turns a vector [x, y, z] by a quaternion (for tests and the page's own checks). */
  function turn(q, v) {
    const p = qmul(qmul(q, [v[0], v[1], v[2], 0]), [-q[0], -q[1], -q[2], q[3]]);
    return [p[0], p[1], p[2]];
  }

  /** Item `entry`'s point [x, y, z] (its own coordinates, after its unit) where its
   * place and up nodes draw it in the scene: the up turn, scale, rotation, position.
   * The host's `item_matrix` must agree (tests/fixtures/placements.json). */
  function toScene(params, entry, point) {
    const r = resolve(params, entry);
    const u = UP_TURNS[r.up];
    const v = turn(eulerToQuat([u[0] / D, u[1] / D, u[2] / D]), point);
    const t = turn(eulerToQuat(r.rotation), [v[0] * r.scale[0], v[1] * r.scale[1], v[2] * r.scale[2]]);
    return [t[0] + r.position[0], t[1] + r.position[1], t[2] + r.position[2]];
  }

  /** A placement as it is kept: only the fields that differ from the defaults, rounded;
   * null when nothing is left (the key is then dropped from `placements`). */
  function compact(p) {
    const out = {};
    const r = function (v, k) { return Math.round(v * k) / k; };
    if (PRESETS.indexOf(p.up) >= 0) out.up = p.up;
    const rot = vec3(p.rotation, 0).map(function (v) { const a = r(((v % 360) + 540) % 360 - 180, 1e4); return a === -180 ? 180 : a; });
    if (rot.some(function (v) { return v !== 0; })) out.rotation = rot;
    const pos = vec3(p.position, 0).map(function (v) { return r(v, 1e6); });
    if (pos.some(function (v) { return v !== 0; })) out.position = pos;
    const sc = vec3(p.scale, 1).map(function (v) { return r(v, 1e6); });
    if (sc.some(function (v) { return v !== 1; })) out.scale = sc;
    return Object.keys(out).length ? out : null;
  }

  const api = { PRESETS: PRESETS, UP_TURNS: UP_TURNS, of: of, effectiveUp: effectiveUp, resolve: resolve, eulerToQuat: eulerToQuat, quatToEuler: quatToEuler, turn: turn, toScene: toScene, compact: compact };
  if (typeof window !== "undefined") window.SpectoPlacement = api;
  if (typeof globalThis !== "undefined") globalThis.SpectoPlacement = api;
})();
