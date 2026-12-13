"""DataUpdateCoordinator for the Sanremo YOU integration."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time
from typing import TYPE_CHECKING, Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SanremoYouApi, SanremoYouData, SanremoYouDeviceInfo
from .const import (
    DEFAULT_BACKFLUSH_INTERVAL,
    DEFAULT_DESCALE_INTERVAL,
    DOMAIN,
    EVENT_SHOT_FINISHED,
    GROUP_STATUS_MAP,
    MACHINE_STATUS_ON,
    MAINTENANCE_BACKFLUSH,
    MAINTENANCE_DESCALE,
    SCAN_INTERVAL_SECONDS,
    STORAGE_VERSION,
    WS_CONNECT_TIMEOUT_SECONDS,
    WS_KEY_STOP,
    WS_PORT,
    WS_RECEIVE_TIMEOUT_SECONDS,
    WS_RECONNECT_SECONDS,
    WS_THROTTLE_SECONDS,
)
from .logic import (
    ShotRecord,
    ShotTracker,
    YoumodInfo,
    is_brewing,
    is_due,
    is_ready,
    shots_since,
    stop_mode,
)

if TYPE_CHECKING:
    from .scalerunner import ScaleRunnerCoordinator

_LOGGER = logging.getLogger(__name__)


class SanremoYouCoordinator(DataUpdateCoordinator[SanremoYouData]):
    """Coordinator to manage data fetching from the Sanremo YOU machine.

    Uses WebSocket on port 81 for real-time updates (~1 Hz) and falls back
    to HTTP polling (key 150) every 5 seconds for data not available via WS
    (group temperature, settings, scheduler, device info).
    """

    def __init__(self, hass: HomeAssistant, api: SanremoYouApi, entry_id: str) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
        )
        self.api = api
        self.device_info: SanremoYouDeviceInfo | None = None
        self.scalerunner: ScaleRunnerCoordinator | None = None
        self._ws_task: asyncio.Task | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._ws_connected: bool = False
        self._ws_last_update: float = 0.0
        self._ws_last_error: str | None = None

        # YOUmod custom firmware, shot log and maintenance counters
        self.youmod = YoumodInfo()
        self.last_shot: ShotRecord | None = None
        self._shot_tracker = ShotTracker()
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}"
        )
        self._maintenance: dict[str, dict[str, Any]] = {
            MAINTENANCE_BACKFLUSH: {
                "baseline": None,
                "reset_at": None,
                "interval": DEFAULT_BACKFLUSH_INTERVAL,
            },
            MAINTENANCE_DESCALE: {
                "baseline": None,
                "reset_at": None,
                "interval": DEFAULT_DESCALE_INTERVAL,
            },
        }

    # ── Persistent state (last shot, maintenance counters) ──

    async def async_load(self) -> None:
        """Load persisted state from disk."""
        stored = await self._store.async_load()
        if not stored:
            return
        if raw_shot := stored.get("last_shot"):
            self.last_shot = ShotRecord.from_dict(raw_shot)
        for key, saved in (stored.get("maintenance") or {}).items():
            if key in self._maintenance and isinstance(saved, dict):
                self._maintenance[key].update(saved)

    def _async_save(self) -> None:
        """Schedule a save of the persisted state."""
        self._store.async_delay_save(
            lambda: {
                "last_shot": self.last_shot.as_dict() if self.last_shot else None,
                "maintenance": self._maintenance,
            },
            1,
        )

    # ── Derived state ──

    @property
    def shot_active(self) -> bool:
        """Return True while a shot is running."""
        return self._shot_tracker.active

    @property
    def ready(self) -> bool:
        """Return True once the machine is up to brewing temperature."""
        data = self.data
        if data is None:
            return False
        return is_ready(
            machine_on=data.machine_status == MACHINE_STATUS_ON,
            boiler_temperature=data.heater_temperature,
            group_temperature=data.group_temperature,
            boiler_setpoint=data.setpoint_group_temp,
        )

    def maintenance_count(self, key: str) -> int | None:
        """Return shots pulled since the given maintenance was last reset."""
        total = self.data.counter_total if self.data else 0
        return shots_since(total, self._maintenance[key]["baseline"])

    def maintenance_interval(self, key: str) -> int:
        """Return the reminder interval in shots (0 disables the reminder)."""
        return int(self._maintenance[key]["interval"])

    def maintenance_reset_at(self, key: str) -> str | None:
        """Return when the given maintenance was last reset."""
        return self._maintenance[key]["reset_at"]

    def maintenance_due(self, key: str) -> bool:
        """Return True if the given maintenance is due."""
        return is_due(self.maintenance_count(key), self.maintenance_interval(key))

    def async_reset_maintenance(self, key: str) -> None:
        """Mark the given maintenance as done now."""
        if not self.data or not self.data.counter_total:
            _LOGGER.warning("Shot counter not available, cannot reset %s", key)
            return
        self._maintenance[key]["baseline"] = self.data.counter_total
        self._maintenance[key]["reset_at"] = dt_util.utcnow().isoformat()
        self._async_save()
        self.async_update_listeners()

    def async_set_maintenance_interval(self, key: str, interval: int) -> None:
        """Set the reminder interval in shots."""
        self._maintenance[key]["interval"] = int(interval)
        self._async_save()
        self.async_update_listeners()

    def _post_process(self, data: SanremoYouData) -> None:
        """Update YOUmod info, the shot log and maintenance baselines."""
        self.youmod.update(data.dose_tea)

        # Start counting maintenance from the first total we ever see
        if data.counter_total:
            changed = False
            for state in self._maintenance.values():
                if state["baseline"] is None:
                    state["baseline"] = data.counter_total
                    state["reset_at"] = dt_util.utcnow().isoformat()
                    changed = True
            if changed:
                self._async_save()

        weight: float | None = None
        if self.scalerunner is not None and self.scalerunner.connected:
            weight = self.scalerunner.weight
        elif data.app_scale_connection > 0:
            weight = data.cup_weight_from_scale

        record = self._shot_tracker.feed(
            now_mono=time.monotonic(),
            now_wall=dt_util.now(),
            brewing=is_brewing(data.group_status, data.status_phase),
            profile=GROUP_STATUS_MAP.get(data.group_status, "")
            if data.group_status
            else "",
            pump_pressure=data.pump_pressure,
            flow=float(data.realtime_flow),
            volume_ml=data.counter_vol / 10,
            dose_time=data.dose_time,
            boiler_temperature=data.heater_temperature,
            group_temperature=data.group_temperature,
            weight_g=weight,
        )
        if record is None:
            return

        self.hass.bus.async_fire(EVENT_SHOT_FINISHED, record.as_dict())
        if not record.flush:
            self.last_shot = record
            self._async_save()

    # ── Shot stop ──

    async def async_stop_shot(self) -> bool:
        """Stop the running shot.

        YOUmod firmware only reliably stops a shot started from the display
        through the WebSocket stop command, so try that first.
        """
        data = self.data
        group_status = data.group_status if data else 0
        status_phase = data.status_phase if data else 0

        if self.youmod.supports_ws_stop and self._ws is not None and not self._ws.closed:
            try:
                await self._ws.send_json({"key": WS_KEY_STOP, "id": 1, "value": 0})
                return True
            except (aiohttp.ClientError, ConnectionError, RuntimeError) as err:
                _LOGGER.debug("WebSocket stop failed, using HTTP: %s", err)

        return await self.api.stop_shot_mode(stop_mode(group_status, status_phase))

    # ── WebSocket lifecycle ──

    def start_websocket(self) -> None:
        """Start the WebSocket listener as a background task."""
        if self._ws_task is None or self._ws_task.done():
            self._ws_task = self.hass.async_create_background_task(
                self._ws_listener(), f"{DOMAIN}_ws_listener"
            )
            _LOGGER.debug("WebSocket listener task started")

    async def stop_websocket(self) -> None:
        """Stop the WebSocket listener task."""
        if self._ws_task and not self._ws_task.done():
            self._ws_task.cancel()
            try:
                await self._ws_task
            except asyncio.CancelledError:
                pass
            self._ws_task = None
            self._ws_connected = False
            _LOGGER.debug("WebSocket listener task stopped")

    @property
    def ws_connected(self) -> bool:
        """Return True if WebSocket is connected."""
        return self._ws_connected

    @property
    def ws_last_error(self) -> str | None:
        """Return why the WebSocket last failed, if it did."""
        return self._ws_last_error

    # ── WebSocket listener ──

    async def _ws_listener(self) -> None:
        """Listen to the WebSocket for real-time machine data.

        Connects to ws://<host>:81/, receives JSON status broadcasts
        at ~5 Hz, throttles entity updates to ~1 Hz, and reconnects
        on failure with a delay.
        """
        session = async_get_clientsession(self.hass)
        url = f"ws://{self.api.host}:{WS_PORT}/"
        while True:
            error: str | None = None
            try:
                # Without a timeout a silently dropped connection attempt
                # would hang here forever and never be retried.
                async with asyncio.timeout(WS_CONNECT_TIMEOUT_SECONDS):
                    ws = await session.ws_connect(
                        url,
                        timeout=aiohttp.ClientWSTimeout(
                            ws_receive=WS_RECEIVE_TIMEOUT_SECONDS, ws_close=5
                        ),
                    )
                async with ws:
                    self._ws = ws
                    self._ws_connected = True
                    self._ws_last_error = None
                    _LOGGER.info(
                        "WebSocket connected to %s:%d", self.api.host, WS_PORT
                    )
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            now = time.monotonic()
                            if now - self._ws_last_update >= WS_THROTTLE_SECONDS:
                                self._process_ws_message(msg.data)
                                self._ws_last_update = now
                        elif msg.type in (
                            aiohttp.WSMsgType.CLOSED,
                            aiohttp.WSMsgType.ERROR,
                        ):
                            break
                    error = "connection closed by the machine"
            except asyncio.CancelledError:
                _LOGGER.debug("WebSocket listener cancelled")
                raise
            except TimeoutError:
                error = (
                    "no data received"
                    if self._ws_connected
                    else f"connecting to port {WS_PORT} timed out"
                )
            except Exception as err:  # noqa: BLE001
                error = f"{type(err).__name__}: {err}"
            finally:
                self._ws = None
                self._ws_connected = False

            if error != self._ws_last_error:
                _LOGGER.warning("WebSocket to %s unavailable: %s", url, error)
                self._ws_last_error = error
                self.async_update_listeners()

            await asyncio.sleep(WS_RECONNECT_SECONDS)

    def _process_ws_message(self, raw: str) -> None:
        """Parse a WebSocket message and push updated data to entities."""
        data = self.api.parse_ws_message(raw, self.data)
        if data is not None:
            self._post_process(data)
            self.async_set_updated_data(data)

    # ── HTTP polling (fallback & supplementary data) ──

    async def _async_update_data(self) -> SanremoYouData:
        """Fetch data from the Sanremo YOU machine via HTTP.

        This runs on the coordinator's timer (every 5s). It fetches full
        system data via key 150 (which includes group temp, settings,
        scheduler — data not available from the WebSocket).

        When WebSocket is connected, the WS listener also pushes updates
        between HTTP polls for real-time fields.
        """
        try:
            data = await self.api.get_system_data()

            # Fetch device info on first poll
            if self.device_info is None:
                self.device_info = await self.api.get_device_info()

            # Merge static device_info fields into data
            if self.device_info:
                data.ip_address = data.ip_address or self.device_info.ip_address
                data.mac_address = data.mac_address or self.device_info.mac_address
                data.firmware_version = (
                    data.firmware_version or self.device_info.firmware_version
                )

            # Fetch lightweight status for RSSI and OTA (key 151)
            try:
                lw = await self.api.get_lightweight_status()
                if lw:
                    data.rssi = lw.get("rssi", 0)
                    data.ota_available = bool(lw.get("ota", False))
                    data.free_memory = lw.get("mem", data.free_memory)
            except Exception:
                pass  # Lightweight status fetch is best-effort

            # Fetch counters from clean API (includes totals)
            try:
                counters = await self.api.get_counters()
                if counters:
                    data.counter_dose_1 = counters.get("key1", data.counter_dose_1)
                    data.counter_dose_2 = counters.get("key2", data.counter_dose_2)
                    data.counter_dose_3 = counters.get("key3", data.counter_dose_3)
                    data.counter_continuous = counters.get("keyM", data.counter_continuous)
                    data.counter_paddle = counters.get("lever", data.counter_paddle)
                    data.counter_steam = counters.get("steam", data.counter_steam)
                    data.counter_tea = counters.get("tea", data.counter_tea)
                    data.counter_total = counters.get("totals", 0)
            except Exception:
                pass  # Counter fetch is best-effort

            # Preserve real-time WS fields if available
            if self._ws_connected and self.data is not None:
                data.group_status = self.data.group_status
                data.group_status_label = self.data.group_status_label
                data.status_phase = self.data.status_phase
                data.realtime_flow = self.data.realtime_flow
                data.counter_vol = self.data.counter_vol
                data.set_press_paddle = self.data.set_press_paddle
                data.app_scale_connection = self.data.app_scale_connection
                data.recipe_weight_setpoint = self.data.recipe_weight_setpoint
                data.cup_weight_from_scale = self.data.cup_weight_from_scale
                data.realtime_flow_from_scale = self.data.realtime_flow_from_scale

            self._post_process(data)
            return data

        except (aiohttp.ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Error communicating with Sanremo YOU: {err}") from err
