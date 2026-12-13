"""Client and coordinator for the YOUmod ScaleRunner scale bridge.

The ScaleRunner is a small ESP32 bridge that connects a Bluetooth scale to
the Sanremo YOU for brew-by-weight. It serves a JSON status over HTTP.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, SCALERUNNER_SCAN_INTERVAL_SECONDS

_LOGGER = logging.getLogger(__name__)

STATUS_PATH = "/status"
DIAGNOSTICS_PATH = "/api/diagnostics"


def normalize_status(raw: dict[str, Any]) -> dict[str, Any]:
    """Map a ScaleRunner response onto the flat keys the entities use.

    ``/status`` is already flat. ``/api/diagnostics`` nests a subset of the
    same values, which is flattened here.
    """
    if "schema" not in raw:
        return raw

    scale = raw.get("scale") or {}
    bbw = raw.get("bbw") or {}
    last_shot = raw.get("last_shot") or {}
    return {
        "version": raw.get("version"),
        "connected": scale.get("connected"),
        "scale_name": scale.get("name"),
        "enabled": bbw.get("enabled"),
        "active_target_g": bbw.get("active_target_g"),
        "last_settled_g": last_shot.get("settled_g"),
        "last_overshoot_g": last_shot.get("overshoot_g"),
    }


class ScaleRunnerCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll the ScaleRunner bridge for live scale data."""

    def __init__(self, hass: HomeAssistant, host: str) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_scalerunner",
            update_interval=timedelta(seconds=SCALERUNNER_SCAN_INTERVAL_SECONDS),
        )
        self.host = host
        self._session = async_get_clientsession(hass)
        self._path = STATUS_PATH

    @property
    def connected(self) -> bool:
        """Return True if the bridge is reachable and a scale is connected."""
        return bool(
            self.last_update_success and self.data and self.data.get("connected")
        )

    @property
    def weight(self) -> float | None:
        """Return the live weight in grams, if known."""
        if not self.data:
            return None
        value = self.data.get("rel_g", self.data.get("live_g"))
        return float(value) if isinstance(value, (int, float)) else None

    async def _fetch(self, path: str) -> dict[str, Any] | None:
        """Fetch one JSON document, or None if the path does not exist."""
        async with self._session.get(
            f"http://{self.host}{path}",
            timeout=aiohttp.ClientTimeout(total=5),
        ) as response:
            if response.status == 404:
                return None
            response.raise_for_status()
            result = await response.json(content_type=None)
            return result if isinstance(result, dict) else None

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the bridge status."""
        try:
            raw = await self._fetch(self._path)
            if raw is None and self._path == STATUS_PATH:
                # Bridge firmware without /status: use the diagnostics snapshot
                self._path = DIAGNOSTICS_PATH
                raw = await self._fetch(self._path)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise UpdateFailed(f"Error communicating with ScaleRunner: {err}") from err
        if raw is None:
            raise UpdateFailed("ScaleRunner returned no status")
        return normalize_status(raw)
