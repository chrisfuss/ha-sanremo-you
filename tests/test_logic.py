"""Tests for the pure logic helpers (no Home Assistant needed)."""

from datetime import datetime
import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "sanremo_logic",
    Path(__file__).parent.parent / "custom_components" / "sanremo_you" / "logic.py",
)
logic = importlib.util.module_from_spec(_SPEC)
import sys

sys.modules["sanremo_logic"] = logic
_SPEC.loader.exec_module(logic)


def test_youmod_ignores_real_tea_dose():
    info = logic.YoumodInfo()
    assert info.update(115) is False
    assert info.update(None) is False
    assert info.detected is False


def test_youmod_decodes_channel_values():
    info = logic.YoumodInfo()
    assert info.update(20036) is True  # dose 18.0 g
    assert info.update(24365) is True  # target 36.5 g
    assert info.update(32170) is True  # power rev 170
    assert info.update(33625) is True  # display rev 625
    assert info.detected is True
    assert info.dose_g == 18.0
    assert info.target_g == 36.5
    assert info.power_rev == 170
    assert info.power_version == "12.50"
    assert info.display_rev == 625
    assert info.supports_ws_stop is True


def test_youmod_old_power_firmware_has_no_ws_stop():
    info = logic.YoumodInfo()
    info.update(32154)
    assert info.power_version == "12.34"
    assert info.supports_ws_stop is False


def test_stop_mode():
    assert logic.stop_mode(1, 0) == "p1"
    assert logic.stop_mode(2, 0) == "p2"
    assert logic.stop_mode(3, 0) == "p3"
    assert logic.stop_mode(4, 0) == "man"
    assert logic.stop_mode(0, 5) == "man"
    assert logic.stop_mode(0, 2) == "p1"


def _feed(tracker, t, brewing, **kw):
    values = dict(
        profile="Profile 1",
        pump_pressure=0.0,
        flow=0.0,
        volume_ml=0.0,
        dose_time=0.0,
        boiler_temperature=95.0,
        group_temperature=93.5,
    )
    values.update(kw)
    return tracker.feed(
        now_mono=float(t),
        now_wall=datetime(2026, 12, 13, 8, 0, t),
        brewing=brewing,
        **values,
    )


def test_shot_tracker_records_a_shot():
    tracker = logic.ShotTracker()
    assert _feed(tracker, 0, False) is None
    assert _feed(tracker, 5, True, pump_pressure=3.0, flow=1.0, volume_ml=5) is None
    assert tracker.active
    assert _feed(tracker, 15, True, pump_pressure=9.0, flow=2.5, volume_ml=20, weight_g=12.0) is None
    assert _feed(tracker, 30, True, pump_pressure=6.0, flow=2.0, volume_ml=40, dose_time=27.4, weight_g=36.2) is None
    record = _feed(tracker, 35, False)
    assert record is not None
    assert not tracker.active
    assert record.duration == 27.4  # machine timer wins over observed time
    assert record.peak_pressure == 9.0
    assert record.average_pressure == 6.0
    assert record.peak_flow == 2.5
    assert record.volume_ml == 40
    assert record.weight_g == 36.2
    assert record.profile == "Profile 1"
    assert record.flush is False
    assert record.started == "2026-12-13T08:00:05"
    assert _feed(tracker, 40, False) is None
    assert logic.ShotRecord.from_dict({**record.as_dict(), "extra": 1}) == record


def test_shot_tracker_flags_flush_and_falls_back_to_observed_time():
    tracker = logic.ShotTracker()
    _feed(tracker, 0, True)
    _feed(tracker, 3, True)
    record = _feed(tracker, 5, False)
    assert record.duration == 3.0
    assert record.flush is True
    assert record.weight_g is None


def test_is_ready():
    kw = dict(boiler_setpoint=95.0)
    assert logic.is_ready(machine_on=True, boiler_temperature=95.0, group_temperature=93.5, **kw)
    assert not logic.is_ready(machine_on=False, boiler_temperature=95.0, group_temperature=93.5, **kw)
    assert not logic.is_ready(machine_on=True, boiler_temperature=93.0, group_temperature=93.5, **kw)
    assert not logic.is_ready(machine_on=True, boiler_temperature=95.0, group_temperature=80.0, **kw)
    assert not logic.is_ready(machine_on=True, boiler_temperature=95.0, group_temperature=93.5, boiler_setpoint=0)


def test_maintenance():
    assert logic.shots_since(1011, 1000) == 11
    assert logic.shots_since(0, 1000) is None
    assert logic.shots_since(1011, None) is None
    assert logic.is_due(50, 50)
    assert not logic.is_due(49, 50)
    assert not logic.is_due(500, 0)
    assert not logic.is_due(None, 50)
