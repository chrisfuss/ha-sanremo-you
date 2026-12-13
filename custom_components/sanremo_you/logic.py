"""Pure logic helpers for the Sanremo YOU integration.

Nothing in this module imports Home Assistant, so it can be unit tested
on its own.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

# ── YOUmod custom firmware ──
#
# YOUmod reuses the machine's tea dose register (``keyTea``) as a small data
# channel. The value rotates through tagged ranges; anything at or above
# 20000 is channel data, not a tea dose.
YOUMOD_CHANNEL_MIN = 20000

# Power firmware revision from which the WebSocket stop command is supported
YOUMOD_WS_STOP_MIN_POWER_REV = 156


@dataclass
class YoumodInfo:
    """What the YOUmod firmware has reported over the tea dose channel."""

    detected: bool = False
    power_rev: int | None = None
    display_rev: int | None = None
    target_g: float | None = None
    dose_g: float | None = None

    def update(self, key_tea: int | None) -> bool:
        """Decode one tea dose reading. Return True if it was channel data."""
        if key_tea is None:
            return False
        try:
            kt = int(key_tea)
        except (TypeError, ValueError):
            return False
        if kt < YOUMOD_CHANNEL_MIN:
            return False

        self.detected = True
        if 20000 <= kt <= 20120:
            self.dose_g = (kt - 20000) / 2.0
        elif 24000 <= kt <= 25200:
            target = (kt - 24000) / 10.0
            self.target_g = target if target >= 5.0 else 0.0
        elif 32000 <= kt <= 32999:
            self.power_rev = kt - 32000
        elif 33000 <= kt <= 39999:
            self.display_rev = kt - 33000
        return True

    @property
    def power_version(self) -> str | None:
        """Power board firmware version, e.g. 12.50 for revision 170."""
        if self.power_rev is None:
            return None
        if 120 <= self.power_rev <= 219:
            return f"12.{self.power_rev - 120:02d}"
        return str(self.power_rev)

    @property
    def supports_ws_stop(self) -> bool:
        """Return True if the firmware accepts the WebSocket stop command."""
        return (
            self.power_rev is not None
            and self.power_rev >= YOUMOD_WS_STOP_MIN_POWER_REV
        )


# ── Shot detection ──

BREWING_GROUP_STATUSES = (1, 2, 3, 4, 6, 7)
BREWING_PHASES = (1, 2, 3, 4, 5, 6)

# Shots shorter than this are treated as a flush / purge
FLUSH_MAX_SECONDS = 5.0


def is_brewing(group_status: int, status_phase: int) -> bool:
    """Return True if the group is currently dispensing."""
    return group_status in BREWING_GROUP_STATUSES or status_phase in BREWING_PHASES


def stop_mode(group_status: int, status_phase: int) -> str:
    """Return the /api/action/{mode}/stop mode for the running shot."""
    if group_status == 2:
        return "p2"
    if group_status == 3:
        return "p3"
    if group_status in (4, 6) or status_phase in (5, 6):
        return "man"
    return "p1"


@dataclass
class ShotRecord:
    """Summary of one finished shot."""

    started: str = ""
    duration: float = 0.0
    profile: str = ""
    volume_ml: float = 0.0
    peak_pressure: float = 0.0
    average_pressure: float = 0.0
    peak_flow: float = 0.0
    boiler_temperature: float = 0.0
    group_temperature: float = 0.0
    weight_g: float | None = None
    flush: bool = False

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable dict."""
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ShotRecord:
        """Build a record from stored data, ignoring unknown keys."""
        known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**known)


class ShotTracker:
    """Turn a stream of machine samples into finished shot records."""

    def __init__(self) -> None:
        """Initialize the tracker."""
        self._active = False
        self._start_wall: datetime | None = None
        self._start_mono = 0.0
        self._last_mono = 0.0
        self._profile = ""
        self._pressures: list[float] = []
        self._peak_flow = 0.0
        self._volume = 0.0
        self._dose_time = 0.0
        self._weight: float | None = None
        self._boiler = 0.0
        self._group = 0.0

    @property
    def active(self) -> bool:
        """Return True while a shot is running."""
        return self._active

    def feed(
        self,
        *,
        now_mono: float,
        now_wall: datetime,
        brewing: bool,
        profile: str,
        pump_pressure: float,
        flow: float,
        volume_ml: float,
        dose_time: float,
        boiler_temperature: float,
        group_temperature: float,
        weight_g: float | None = None,
    ) -> ShotRecord | None:
        """Feed one sample. Return a record when a shot has just ended."""
        if brewing:
            if not self._active:
                self._active = True
                self._start_wall = now_wall
                self._start_mono = now_mono
                self._profile = profile
                self._pressures = []
                self._peak_flow = 0.0
                self._volume = 0.0
                self._dose_time = 0.0
                self._weight = None
                self._boiler = boiler_temperature
                self._group = group_temperature
            self._last_mono = now_mono
            if profile and not self._profile:
                self._profile = profile
            self._pressures.append(pump_pressure)
            self._peak_flow = max(self._peak_flow, flow)
            self._volume = max(self._volume, volume_ml)
            self._dose_time = max(self._dose_time, dose_time)
            if weight_g is not None:
                self._weight = max(self._weight or 0.0, weight_g)
            return None

        if not self._active:
            return None

        self._active = False
        # Prefer the machine's own shot timer; fall back to what we observed
        duration = self._dose_time or (self._last_mono - self._start_mono)
        pressures = self._pressures or [0.0]
        return ShotRecord(
            started=self._start_wall.isoformat() if self._start_wall else "",
            duration=round(duration, 1),
            profile=self._profile,
            volume_ml=round(self._volume, 1),
            peak_pressure=round(max(pressures), 1),
            average_pressure=round(sum(pressures) / len(pressures), 1),
            peak_flow=round(self._peak_flow, 1),
            boiler_temperature=round(self._boiler, 1),
            group_temperature=round(self._group, 1),
            weight_g=round(self._weight, 1) if self._weight is not None else None,
            flush=duration < FLUSH_MAX_SECONDS,
        )


# ── Ready to brew ──

READY_BOILER_TOLERANCE = 1.0
READY_GROUP_TOLERANCE = 3.0


def is_ready(
    *,
    machine_on: bool,
    boiler_temperature: float,
    group_temperature: float,
    boiler_setpoint: float,
) -> bool:
    """Return True once the coffee boiler and the group are up to temperature.

    The group settles roughly 1.5 °C below the coffee boiler setpoint, so it
    is compared against that setpoint with a wider tolerance.
    """
    if not machine_on or boiler_setpoint <= 0:
        return False
    return (
        boiler_temperature >= boiler_setpoint - READY_BOILER_TOLERANCE
        and group_temperature >= boiler_setpoint - READY_GROUP_TOLERANCE
    )


# ── Maintenance counters ──


def shots_since(total: int, baseline: int | None) -> int | None:
    """Return shots pulled since the baseline, or None if unknown."""
    if not total or baseline is None:
        return None
    return max(0, total - baseline)


def is_due(count: int | None, interval: int) -> bool:
    """Return True if a maintenance interval has been reached."""
    return bool(interval) and count is not None and count >= interval
