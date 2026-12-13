"""The Sanremo YOU Coffee Machine integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, Platform
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SanremoYouApi
from .const import CONF_HOST, CONF_SCALERUNNER_HOST, DOMAIN
from .coordinator import SanremoYouCoordinator
from .scalerunner import ScaleRunnerCoordinator
from .frontend import JSModuleRegistration

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.TIME,
    Platform.BUTTON,
]

type SanremoYouConfigEntry = ConfigEntry


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the Sanremo YOU integration (frontend registration)."""

    async def _register_frontend(_event=None) -> None:
        registration = JSModuleRegistration(hass)
        await registration.async_register()

    if hass.state == CoreState.running:
        await _register_frontend()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _register_frontend)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: SanremoYouConfigEntry) -> bool:
    """Set up Sanremo YOU from a config entry."""
    session = async_get_clientsession(hass)
    api = SanremoYouApi(entry.data[CONF_HOST], session)

    coordinator = SanremoYouCoordinator(hass, api, entry.entry_id)
    await coordinator.async_load()

    # Optional ScaleRunner scale bridge. It may be offline, so do not let
    # it block or fail the setup of the machine itself.
    if scalerunner_host := entry.options.get(CONF_SCALERUNNER_HOST, "").strip():
        coordinator.scalerunner = ScaleRunnerCoordinator(hass, scalerunner_host)
        await coordinator.scalerunner.async_refresh()

    await coordinator.async_config_entry_first_refresh()

    # Start WebSocket listener for real-time data (port 81)
    coordinator.start_websocket()
    entry.async_on_unload(coordinator.stop_websocket)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: SanremoYouConfigEntry) -> None:
    """Reload the entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SanremoYouConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
