"""Integration tests against a real Home Assistant core with a fake machine."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import aiohttp
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
)

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from custom_components.sanremo_you.const import DOMAIN, EVENT_SHOT_FINISHED

HOST = "10.0.0.5"
SR_HOST = "youmod-ota.local"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow loading the custom integration in these tests."""
    return


class FakeMachine:
    """Holds the state the fake HTTP API reports."""

    def __init__(self) -> None:
        self.status = [0] * 32
        self.status[12] = 1  # on
        self.status[15] = 935  # group temp
        self.status[16] = 950  # coffee boiler temp
        self.status[23] = 1  # water ok
        self.settings = [1200, 950, 950, 19]
        self.dose = [115, 120, 130, 32170]  # tea dose = YOUmod power rev 170
        self.total = 1011
        self.stops: list[str] = []

    def key150(self) -> dict:
        return {
            "status": list(self.status),
            "settings": self.settings,
            "dose": self.dose,
            "name": "SANREMO-YOU",
        }


@pytest.fixture
def machine(aioclient_mock):
    fake = FakeMachine()

    async def post(method, url, data):
        key = data["key"]
        if key == "150":
            body = fake.key150()
        elif key == "105":
            body = {"name": "SANREMO-YOU", "fwVer": "0.13.000", "mac": "aa:bb"}
        else:
            body = {"rssi": -56, "ota": False, "mem": 34000}
        return AiohttpClientMockResponse(method, url, json=body)

    async def stop(method, url, data):
        fake.stops.append(url.path)
        return AiohttpClientMockResponse(method, url, json={"result": True})

    async def counters(method, url, data):
        return AiohttpClientMockResponse(method, url, json={"totals": fake.total})

    aioclient_mock.post(f"http://{HOST}/ajax/post", side_effect=post)
    aioclient_mock.get(f"http://{HOST}/api/counters", side_effect=counters)
    for mode in ("p1", "p2", "p3", "man"):
        aioclient_mock.get(f"http://{HOST}/api/action/{mode}/stop", side_effect=stop)
    return fake


async def _setup(hass: HomeAssistant, options: dict | None = None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN, data={"host": HOST}, options=options or {}, unique_id=HOST
    )
    entry.add_to_hass(hass)
    # The dashboard card needs the real frontend, which is not installed here
    hass.config.components.update({"frontend", "http"})
    with patch(
        "custom_components.sanremo_you.async_setup", return_value=True
    ), patch(
        "custom_components.sanremo_you.coordinator.SanremoYouCoordinator.start_websocket"
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def _poll(hass: HomeAssistant, seconds: int) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


async def test_youmod_and_ready(hass: HomeAssistant, machine) -> None:
    await _setup(hass)

    assert hass.states.get("binary_sensor.sanremo_you_youmod").state == "on"
    assert hass.states.get("sensor.sanremo_you_youmod_power_version").state == "12.50"
    # Tea dose is YOUmod's data channel now: not offered as a setting
    assert hass.states.get("number.sanremo_you_dose_tea").state == "unavailable"
    assert hass.states.get("number.sanremo_you_dose_key1").state == "115"

    assert hass.states.get("binary_sensor.sanremo_you_ready").state == "on"
    assert hass.states.get("binary_sensor.sanremo_you_shot_active").state == "off"
    assert hass.states.get("sensor.sanremo_you_shots_since_backflush").state == "0"
    assert hass.states.get("binary_sensor.sanremo_you_backflush_due").state == "off"
    # No ScaleRunner configured: no ScaleRunner entities
    assert hass.states.get("sensor.sanremo_you_scalerunner_weight") is None


async def test_stock_firmware_keeps_tea_dose(hass: HomeAssistant, machine) -> None:
    machine.dose[3] = 150
    await _setup(hass)
    assert hass.states.get("binary_sensor.sanremo_you_youmod").state == "off"
    assert hass.states.get("number.sanremo_you_dose_tea").state == "150"


async def test_shot_log_stop_and_maintenance(hass: HomeAssistant, machine) -> None:
    await _setup(hass)
    events = async_capture_events(hass, EVENT_SHOT_FINISHED)

    # Shot starts (phase 2), runs for a few polls, then ends
    machine.status[10] = 2
    machine.status[19] = 90  # 9.0 bar
    machine.status[20] = 200
    await _poll(hass, 6)
    assert hass.states.get("binary_sensor.sanremo_you_shot_active").state == "on"

    # Stop button uses the HTTP stop (no WebSocket in this test)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.sanremo_you_stop_shot"}, blocking=True
    )
    assert machine.stops == ["/api/action/p1/stop"]

    machine.status[20] = 380
    machine.status[22] = 274  # machine shot timer: 27.4 s
    await _poll(hass, 12)
    machine.status[10] = 0
    machine.total = 1012
    await _poll(hass, 18)

    assert len(events) == 1
    assert events[0].data["duration"] == 27.4
    assert events[0].data["peak_pressure"] == 9.0
    assert events[0].data["volume_ml"] == 38.0
    assert events[0].data["flush"] is False
    assert hass.states.get("binary_sensor.sanremo_you_shot_active").state == "off"
    assert hass.states.get("sensor.sanremo_you_last_shot_duration").state == "27.4"
    assert hass.states.get("sensor.sanremo_you_shots_since_backflush").state == "1"

    # Reminder interval of 1 shot makes it due; reset clears it
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.sanremo_you_backflush_interval", "value": 1},
        blocking=True,
    )
    assert hass.states.get("binary_sensor.sanremo_you_backflush_due").state == "on"
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.sanremo_you_reset_backflush"}, blocking=True
    )
    assert hass.states.get("sensor.sanremo_you_shots_since_backflush").state == "0"
    assert hass.states.get("binary_sensor.sanremo_you_backflush_due").state == "off"


async def test_scalerunner(hass: HomeAssistant, machine, aioclient_mock) -> None:
    aioclient_mock.get(
        f"http://{SR_HOST}/status",
        json={
            "version": "1.3.11",
            "connected": True,
            "scale_name": "Acaia Lunar",
            "live_g": 18.4,
            "rel_g": 18.4,
            "flow_gps": 1.9,
            "active_target_g": 36.0,
            "last_settled_g": 36.3,
            "last_overshoot_g": 0.3,
            "enabled": True,
        },
    )
    await _setup(hass, {"scalerunner_host": SR_HOST})

    assert hass.states.get("sensor.sanremo_you_scalerunner_weight").state == "18.4"
    assert hass.states.get("sensor.sanremo_you_scalerunner_flow").state == "1.9"
    assert hass.states.get("sensor.sanremo_you_scalerunner_target_weight").state == "36.0"
    assert hass.states.get("sensor.sanremo_you_scalerunner_scale_name").state == "Acaia Lunar"
    assert hass.states.get("binary_sensor.sanremo_you_scalerunner_connected").state == "on"
    assert hass.states.get("binary_sensor.sanremo_you_scalerunner_bbw").state == "on"


async def test_scalerunner_offline_does_not_break_setup(
    hass: HomeAssistant, machine, aioclient_mock
) -> None:
    aioclient_mock.get(f"http://{SR_HOST}/status", exc=TimeoutError())
    await _setup(hass, {"scalerunner_host": SR_HOST})

    assert hass.states.get("sensor.sanremo_you_scalerunner_weight").state == "unavailable"
    assert hass.states.get("binary_sensor.sanremo_you_ready").state == "on"


async def test_scalerunner_diagnostics_fallback(
    hass: HomeAssistant, machine, aioclient_mock
) -> None:
    aioclient_mock.get(f"http://{SR_HOST}/status", status=404)
    aioclient_mock.get(
        f"http://{SR_HOST}/api/diagnostics",
        json={
            "schema": "youmod_scalerunner_diag_v1",
            "version": "1.3.11",
            "scale": {"connected": True, "name": "Bookoo"},
            "bbw": {"enabled": True, "active_target_g": 40.0},
            "last_shot": {"settled_g": 40.2, "overshoot_g": 0.2},
        },
    )
    await _setup(hass, {"scalerunner_host": SR_HOST})

    assert hass.states.get("sensor.sanremo_you_scalerunner_target_weight").state == "40.0"
    assert hass.states.get("sensor.sanremo_you_scalerunner_last_weight").state == "40.2"
    assert hass.states.get("binary_sensor.sanremo_you_scalerunner_connected").state == "on"


class FakeWebSocket:
    """A WebSocket that delivers queued messages, then stays open."""

    def __init__(self, messages: list[str]) -> None:
        self._messages = list(messages)
        self.sent: list[dict] = []
        self.closed = False
        self._release = asyncio.Event()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.closed = True

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._messages:
            return SimpleNamespace(
                type=aiohttp.WSMsgType.TEXT, data=self._messages.pop(0)
            )
        await self._release.wait()
        raise StopAsyncIteration

    async def send_json(self, payload: dict) -> None:
        self.sent.append(payload)


class FakeSession:
    """Stands in for the aiohttp session used by the WebSocket listener."""

    def __init__(self, ws: FakeWebSocket | None) -> None:
        self._ws = ws

    async def ws_connect(self, url, **kwargs):
        if self._ws is None:
            await asyncio.Event().wait()  # never answers, like a dropped SYN
        return self._ws


async def _setup_with_ws(hass: HomeAssistant, session: FakeSession) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data={"host": HOST}, unique_id=HOST)
    entry.add_to_hass(hass)
    hass.config.components.update({"frontend", "http"})
    real_session = async_get_clientsession(hass)
    with patch(
        "custom_components.sanremo_you.async_setup", return_value=True
    ), patch(
        "custom_components.sanremo_you.coordinator.async_get_clientsession",
        return_value=session,
    ), patch(
        "custom_components.sanremo_you.async_get_clientsession",
        return_value=real_session,
    ), patch(
        "custom_components.sanremo_you.coordinator.WS_CONNECT_TIMEOUT_SECONDS", 0.05
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await asyncio.sleep(0.2)
        await hass.async_block_till_done()
    return entry


async def test_websocket_connect_timeout_is_reported(hass: HomeAssistant, machine) -> None:
    await _setup_with_ws(hass, FakeSession(None))

    state = hass.states.get("binary_sensor.sanremo_you_websocket_connected")
    assert state.state == "off"
    assert state.attributes["last_error"] == "connecting to port 81 timed out"


async def test_websocket_live_data_and_stop(hass: HomeAssistant, machine) -> None:
    ws = FakeWebSocket(
        [
            '{"status": 1, "tempBoilerCoffe": 94.8, "pumpPress": 88,'
            ' "groupStatus": 2, "statusPhase": 2, "counterVol": 150}'
        ]
    )
    await _setup_with_ws(hass, FakeSession(ws))

    state = hass.states.get("binary_sensor.sanremo_you_websocket_connected")
    assert state.state == "on"
    assert state.attributes["last_error"] is None
    assert hass.states.get("sensor.sanremo_you_pump_pressure").state == "8.8"
    assert hass.states.get("binary_sensor.sanremo_you_shot_active").state == "on"

    # YOUmod power rev 170 supports the WebSocket stop: no HTTP stop is sent
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.sanremo_you_stop_shot"}, blocking=True
    )
    assert ws.sent == [{"key": 220, "id": 1, "value": 0}]
    assert machine.stops == []
