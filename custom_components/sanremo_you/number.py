"""Number entities for the Sanremo YOU integration."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfPressure, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import SanremoYouApi, SanremoYouData
from .const import DOMAIN, MAINTENANCE_BACKFLUSH, MAINTENANCE_DESCALE
from .coordinator import SanremoYouCoordinator
from .entity import SanremoYouEntity

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class SanremoYouNumberDescription(NumberEntityDescription):
    """Number entity description for Sanremo YOU."""

    value_fn: Callable[[SanremoYouData], float]
    set_fn: Callable[[SanremoYouApi, float], Coroutine[Any, Any, bool]]


NUMBER_DESCRIPTIONS: tuple[SanremoYouNumberDescription, ...] = (
    SanremoYouNumberDescription(
        key="coffee_boiler_setpoint",
        translation_key="coffee_boiler_setpoint",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=NumberDeviceClass.TEMPERATURE,
        native_min_value=80.0,
        native_max_value=100.0,
        native_step=0.1,
        mode=NumberMode.BOX,
        icon="mdi:thermometer",
        value_fn=lambda d: d.setpoint_group_temp,
        set_fn=lambda api, v: api.set_coffee_boiler_temp(v),
    ),
    SanremoYouNumberDescription(
        key="group_temp_setpoint",
        translation_key="group_temp_setpoint",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=NumberDeviceClass.TEMPERATURE,
        native_min_value=80.0,
        native_max_value=100.0,
        native_step=0.1,
        mode=NumberMode.BOX,
        icon="mdi:coffee",
        value_fn=lambda d: d.setpoint_filter_holder_temp,
        set_fn=lambda api, v: api.set_group_temp(v),
    ),
    SanremoYouNumberDescription(
        key="steam_pressure_setpoint",
        translation_key="steam_pressure_setpoint",
        native_unit_of_measurement=UnitOfPressure.BAR,
        device_class=NumberDeviceClass.PRESSURE,
        native_min_value=0.5,
        native_max_value=2.0,
        native_step=0.1,
        mode=NumberMode.BOX,
        icon="mdi:gauge",
        value_fn=lambda d: d.setpoint_pressure_steam,
        set_fn=lambda api, v: api.set_steam_pressure(v),
    ),
    # ── Dose settings (via /api/doses) ──
    SanremoYouNumberDescription(
        key="dose_key1",
        translation_key="dose_key1",
        native_min_value=10,
        native_max_value=500,
        native_step=1,
        mode=NumberMode.BOX,
        icon="mdi:numeric-1-box",
        value_fn=lambda d: d.dose_key1,
        set_fn=lambda api, v: api.set_dose("key1", int(v)),
    ),
    SanremoYouNumberDescription(
        key="dose_key2",
        translation_key="dose_key2",
        native_min_value=10,
        native_max_value=500,
        native_step=1,
        mode=NumberMode.BOX,
        icon="mdi:numeric-2-box",
        value_fn=lambda d: d.dose_key2,
        set_fn=lambda api, v: api.set_dose("key2", int(v)),
    ),
    SanremoYouNumberDescription(
        key="dose_key3",
        translation_key="dose_key3",
        native_min_value=10,
        native_max_value=500,
        native_step=1,
        mode=NumberMode.BOX,
        icon="mdi:numeric-3-box",
        value_fn=lambda d: d.dose_key3,
        set_fn=lambda api, v: api.set_dose("key3", int(v)),
    ),
    SanremoYouNumberDescription(
        key="dose_tea",
        translation_key="dose_tea",
        native_min_value=10,
        native_max_value=500,
        native_step=1,
        mode=NumberMode.BOX,
        icon="mdi:tea",
        value_fn=lambda d: d.dose_tea,
        set_fn=lambda api, v: api.set_dose("keyTea", int(v)),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up number entities."""
    coordinator: SanremoYouCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[NumberEntity] = [
        SanremoYouNumber(coordinator, entry.entry_id, description)
        for description in NUMBER_DESCRIPTIONS
    ]
    entities.extend(
        SanremoYouMaintenanceIntervalNumber(coordinator, entry.entry_id, kind)
        for kind in (MAINTENANCE_BACKFLUSH, MAINTENANCE_DESCALE)
    )
    async_add_entities(entities)


class SanremoYouNumber(SanremoYouEntity, NumberEntity):
    """Number entity for Sanremo YOU setpoints."""

    entity_description: SanremoYouNumberDescription

    def __init__(
        self,
        coordinator: SanremoYouCoordinator,
        entry_id: str,
        description: SanremoYouNumberDescription,
    ) -> None:
        """Initialize the number entity."""
        super().__init__(coordinator, entry_id)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._object_id_key = description.key

    @property
    def _is_youmod_channel(self) -> bool:
        """Return True if YOUmod has taken over this value.

        YOUmod firmware uses the tea dose register as a data channel, so it
        no longer holds a tea dose and must not be written to.
        """
        return (
            self.entity_description.key == "dose_tea"
            and self.coordinator.youmod.detected
        )

    @property
    def available(self) -> bool:
        """Return False for the tea dose while YOUmod is using it."""
        return super().available and not self._is_youmod_channel

    @property
    def native_value(self) -> float:
        """Return the current setpoint value."""
        return self.entity_description.value_fn(self.coordinator.data)

    async def async_set_native_value(self, value: float) -> None:
        """Set the setpoint value."""
        if self._is_youmod_channel:
            _LOGGER.warning("Tea dose is used by YOUmod and cannot be changed")
            return
        success = await self.entity_description.set_fn(self.coordinator.api, value)
        if success:
            _LOGGER.debug(
                "Set %s to %s", self.entity_description.key, value
            )
            await self.coordinator.async_request_refresh()
        else:
            _LOGGER.warning(
                "Failed to set %s to %s", self.entity_description.key, value
            )


class SanremoYouMaintenanceIntervalNumber(SanremoYouEntity, NumberEntity):
    """Number of shots after which a maintenance reminder turns on."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 0
    _attr_native_max_value = 10000
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:counter"

    def __init__(
        self, coordinator: SanremoYouCoordinator, entry_id: str, kind: str
    ) -> None:
        """Initialize the interval number."""
        super().__init__(coordinator, entry_id)
        self._kind = kind
        key = f"{kind}_interval"
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = key
        self._object_id_key = key

    @property
    def native_value(self) -> float:
        """Return the reminder interval in shots."""
        return self.coordinator.maintenance_interval(self._kind)

    async def async_set_native_value(self, value: float) -> None:
        """Set the reminder interval in shots."""
        self.coordinator.async_set_maintenance_interval(self._kind, int(value))
