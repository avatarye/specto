"""The usd source's frame pace: at most ``max_fps`` renderer steps a second.

Uncapped, a step the renderer finishes quickly is followed at once by the next, so a
camera drag turns into bursts of full GPU load between idles, at rates in the audible
range; on some laptops (Apple silicon MacBooks among them) the power stage's coils whine
with it. A steady pace evens the load out and draws no more frames than a display shows.
A step that takes longer than the pace allows is not held back: the next is due at once.
"""

from __future__ import annotations

#: the default cap: the common display refresh
MAX_FPS = 60.0


class Pace:
    """When the next step may be submitted (times from ``time.perf_counter``)."""

    def __init__(self, max_fps: float = MAX_FPS) -> None:
        self.interval = 1.0 / max_fps if max_fps and max_fps > 0 else 0.0
        self._next = 0.0

    def due(self, now: float) -> bool:
        return now >= self._next

    def wait(self, now: float) -> float:
        """Seconds until the next step is due (0 when it is)."""
        return max(0.0, self._next - now)

    def took(self, now: float) -> None:
        """A step was submitted at ``now``: the next is due one interval after this one
        was, keeping the cadence; a step later than a whole interval starts it over."""
        if not self.interval:
            return
        self._next += self.interval
        if self._next <= now:
            self._next = now + self.interval
