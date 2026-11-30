"""The usd source's frame pace (``specto_app.usd.pace``): at most ``max_fps`` steps a
second, kept on cadence, never holding back a step that is already late."""

from __future__ import annotations

import pytest

from specto_app.usd.pace import MAX_FPS, Pace


def test_the_default_is_60_steps_a_second():
    assert MAX_FPS == 60
    assert Pace().interval == pytest.approx(1 / 60)


def test_the_first_step_goes_at_once_and_the_next_waits_an_interval():
    pace = Pace(50)  # 20 ms
    assert pace.due(100.0)
    pace.took(100.0)
    assert not pace.due(100.005)
    assert pace.wait(100.005) == pytest.approx(0.015)
    assert pace.due(100.020)


def test_a_slightly_late_step_keeps_the_cadence():
    pace = Pace(50)
    pace.took(100.0)
    pace.took(100.025)  # 5 ms late
    assert pace.wait(100.025) == pytest.approx(0.015)  # due at 100.040, not 100.045


def test_a_step_a_whole_interval_late_starts_the_cadence_over():
    pace = Pace(50)
    pace.took(100.0)
    pace.took(101.0)  # after an idle: no catching up in a burst
    assert not pace.due(101.001)
    assert pace.wait(101.0) == pytest.approx(0.020)


def test_zero_lifts_the_cap():
    pace = Pace(0)
    pace.took(100.0)
    assert pace.due(100.0)
    assert pace.wait(100.0) == 0
