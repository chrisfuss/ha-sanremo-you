"""Sensor entities for the Sanremo YOU integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfMass, UnitOfPressure, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import SanremoYouData
from .const import DOMAIN, MAINTENANCE_BACKFLUSH, MAINTENANCE_DESCALE
from .coordinator import SanremoYouCoordinator
from .entity import SanremoYouEntity
from .scalerunner import ScaleRunnerCoordinator


@dataclass(frozen=True, kw_only=True)
class SanremoYouSensorDescription(SensorEntityDescription):
    """Sensor entity description for Sanremo YOU."""

    value_fn: Callable[[SanremoYouData], float | int | str | None]


SENSOR_DESCRIPTIONS: tuple[SanremoYouSensorDescription, ...] = (
    SanremoYouSensorDescription(
        key="group_temperature",
        translation_key="group_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:coffee",
        value_fn=lambda d: d.group_temperature,
    ),
    SanremoYouSensorDescription(
        key="heater_temperature",
        translation_key="heater_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:thermometer",
        value_fn=lambda d: d.heater_temperature,
    ),
    SanremoYouSensorDescription(
        key="steam_boiler_pressure",
        translation_key="steam_boiler_pressure",
        native_unit_of_measurement=UnitOfPressure.BAR,
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:gauge",
        value_fn=lambda d: d.service_heater_pressure,
    ),
    SanremoYouSensorDescription(
        key="pump_pressure",
        translation_key="pump_pressure",
        native_unit_of_measurement=UnitOfPressure.BAR,
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:gauge-full",
        value_fn=lambda d: d.pump_pressure,
    ),
    SanremoYouSensorDescription(
        key="extraction_time",
        translation_key="extraction_time",
        native_unit_of_measurement=UnitOfTime.SECONDS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:timer-outline",
        value_fn=lambda d: d.dose_time,
    ),
    SanremoYouSensorDescription(
        key="daily_shots",
        translation_key="daily_shots",
        state_class=SensorStateClass.TOTAL,
        icon="mdi:counter",
        value_fn=lambda d: d.daily_coffee,
    ),
    SanremoYouSensorDescription(
        key="machine_status",
        translation_key="machine_status",
        icon="mdi:state-machine",
        value_fn=lambda d: d.machine_status_label,
    ),
    SanremoYouSensorDescription(
        key="alarms",
        translation_key="alarms",
        icon="mdi:alert-circle-outline",
        value_fn=lambda d: d.alarms_text,
    ),
    SanremoYouSensorDescription(
        key="warnings",
        translation_key="warnings",
        icon="mdi:alert-outline",
        value_fn=lambda d: d.warnings_text,
    ),
    SanremoYouSensorDescription(
        key="counter_dose_1",
        translation_key="counter_dose_1",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:numeric-1-box",
        value_fn=lambda d: d.counter_dose_1,
    ),
    SanremoYouSensorDescription(
        key="counter_dose_2",
        translation_key="counter_dose_2",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:numeric-2-box",
        value_fn=lambda d: d.counter_dose_2,
    ),
    SanremoYouSensorDescription(
        key="counter_dose_3",
        translation_key="counter_dose_3",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:numeric-3-box",
        value_fn=lambda d: d.counter_dose_3,
    ),
    SanremoYouSensorDescription(
        key="counter_continuous",
        translation_key="counter_continuous",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:coffee",
        value_fn=lambda d: d.counter_continuous,
    ),
    SanremoYouSensorDescription(
        key="counter_paddle",
        translation_key="counter_paddle",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:hand-wave",
        value_fn=lambda d: d.counter_paddle,
    ),
    SanremoYouSensorDescription(
        key="counter_steam",
        translation_key="counter_steam",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:weather-fog",
        value_fn=lambda d: d.counter_steam,
    ),
    SanremoYouSensorDescription(
        key="counter_tea",
        translation_key="counter_tea",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:tea",
        value_fn=lambda d: d.counter_tea,
    ),
    # ── Total counter ──
    SanremoYouSensorDescription(
        key="counter_total",
        translation_key="counter_total",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:sigma",
        value_fn=lambda d: d.counter_total,
    ),
    # ── Real-time brewing sensors (from WebSocket) ──
    SanremoYouSensorDescription(
        key="group_status",
        translation_key="group_status",
        icon="mdi:coffee-maker",
        value_fn=lambda d: d.group_status_label,
    ),
    SanremoYouSensorDescription(
        key="status_phase",
        translation_key="status_phase",
        icon="mdi:progress-clock",
        value_fn=lambda d: d.status_phase,
    ),
    SanremoYouSensorDescription(
        key="realtime_flow",
        translation_key="realtime_flow",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:water-flow",
        value_fn=lambda d: d.realtime_flow,
    ),
    SanremoYouSensorDescription(
        key="counter_vol",
        translation_key="counter_vol",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:counter",
        value_fn=lambda d: d.counter_vol,
    ),
    SanremoYouSensorDescription(
        key="set_press_paddle",
        translation_key="set_press_paddle",
        native_unit_of_measurement=UnitOfPressure.BAR,
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:gauge",
        value_fn=lambda d: d.set_press_paddle,
    ),
    # ── Beanconqueror scale sensors (from WebSocket) ──
    SanremoYouSensorDescription(
        key="cup_weight",
        translation_key="cup_weight",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:scale",
        value_fn=lambda d: d.cup_weight_from_scale,
    ),
    SanremoYouSensorDescription(
        key="recipe_weight_setpoint",
        translation_key="recipe_weight_setpoint",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:target",
        value_fn=lambda d: d.recipe_weight_setpoint,
    ),
    SanremoYouSensorDescription(
        key="scale_flow_rate",
        translation_key="scale_flow_rate",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:waves",
        value_fn=lambda d: d.realtime_flow_from_scale,
    ),
    # ── Diagnostic (network/device) sensors ──
    SanremoYouSensorDescription(
        key="wifi_ssid",
        translation_key="wifi_ssid",
        icon="mdi:wifi",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.wifi_ssid or None,
    ),
    SanremoYouSensorDescription(
        key="wifi_signal",
        translation_key="wifi_signal",
        icon="mdi:wifi-strength-3",
        state_class=SensorStateClass.MEASUREMENT,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement="dBm",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.rssi if d.rssi else None,
    ),
    SanremoYouSensorDescription(
        key="ip_address",
        translation_key="ip_address",
        icon="mdi:ip-network",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.ip_address or None,
    ),
    SanremoYouSensorDescription(
        key="mac_address",
        translation_key="mac_address",
        icon="mdi:network-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.mac_address or None,
    ),
    SanremoYouSensorDescription(
        key="firmware_version",
        translation_key="firmware_version",
        icon="mdi:chip",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.firmware_version or None,
    ),
    SanremoYouSensorDescription(
        key="free_memory",
        translation_key="free_memory",
        icon="mdi:memory",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="B",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.free_memory if d.free_memory else None,
    ),
)


@dataclass(frozen=True, kw_only=True)
class SanremoYouDerivedSensorDescription(SensorEntityDescription):
    """Sensor whose value comes from the coordinator rather than raw data."""

    value_fn: Callable[[SanremoYouCoordinator], Any]
    attrs_fn: Callable[[SanremoYouCoordinator], dict[str, Any] | None] | None = None


def _last_shot(attribute: str) -> Callable[[SanremoYouCoordinator], Any]:
    """Return a getter for one field of the last shot."""
    return lambda c: getattr(c.last_shot, attribute) if c.last_shot else None


def _last_shot_time(coordinator: SanremoYouCoordinator) -> datetime | None:
    """Return when the last shot started."""
    if not coordinator.last_shot or not coordinator.last_shot.started:
        return None
    return datetime.fromisoformat(coordinator.last_shot.started)


def _maintenance_attrs(kind: str) -> Callable[[SanremoYouCoordinator], dict[str, Any]]:
    """Return a getter for the attributes of a maintenance counter."""
    return lambda c: {
        "last_reset": c.maintenance_reset_at(kind),
        "interval": c.maintenance_interval(kind),
    }


DERIVED_SENSOR_DESCRIPTIONS: tuple[SanremoYouDerivedSensorDescription, ...] = (
    # ── Shot log ──
    SanremoYouDerivedSensorDescription(
        key="last_shot",
        translation_key="last_shot",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:coffee-outline",
        value_fn=_last_shot_time,
        attrs_fn=lambda c: c.last_shot.as_dict() if c.last_shot else None,
    ),
    SanremoYouDerivedSensorDescription(
        key="last_shot_duration",
        translation_key="last_shot_duration",
        native_unit_of_measurement=UnitOfTime.SECONDS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:timer-outline",
        value_fn=_last_shot("duration"),
    ),
    SanremoYouDerivedSensorDescription(
        key="last_shot_volume",
        translation_key="last_shot_volume",
        native_unit_of_measurement="mL",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:cup-water",
        value_fn=_last_shot("volume_ml"),
    ),
    SanremoYouDerivedSensorDescription(
        key="last_shot_peak_pressure",
        translation_key="last_shot_peak_pressure",
        native_unit_of_measurement=UnitOfPressure.BAR,
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:gauge-full",
        value_fn=_last_shot("peak_pressure"),
    ),
    SanremoYouDerivedSensorDescription(
        key="last_shot_weight",
        translation_key="last_shot_weight",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:scale",
        value_fn=_last_shot("weight_g"),
    ),
    # ── Maintenance ──
    SanremoYouDerivedSensorDescription(
        key="shots_since_backflush",
        translation_key="shots_since_backflush",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:shimmer",
        value_fn=lambda c: c.maintenance_count(MAINTENANCE_BACKFLUSH),
        attrs_fn=_maintenance_attrs(MAINTENANCE_BACKFLUSH),
    ),
    SanremoYouDerivedSensorDescription(
        key="shots_since_descale",
        translation_key="shots_since_descale",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:water-opacity",
        value_fn=lambda c: c.maintenance_count(MAINTENANCE_DESCALE),
        attrs_fn=_maintenance_attrs(MAINTENANCE_DESCALE),
    ),
    # ── YOUmod custom firmware ──
    SanremoYouDerivedSensorDescription(
        key="youmod_power_version",
        translation_key="youmod_power_version",
        icon="mdi:chip",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: c.youmod.power_version,
    ),
    SanremoYouDerivedSensorDescription(
        key="youmod_display_version",
        translation_key="youmod_display_version",
        icon="mdi:chip",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: c.youmod.display_rev,
    ),
    SanremoYouDerivedSensorDescription(
        key="youmod_target_weight",
        translation_key="youmod_target_weight",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        suggested_display_precision=1,
        icon="mdi:target",
        value_fn=lambda c: c.youmod.target_g,
    ),
    SanremoYouDerivedSensorDescription(
        key="youmod_dose_weight",
        translation_key="youmod_dose_weight",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        suggested_display_precision=1,
        icon="mdi:grain",
        value_fn=lambda c: c.youmod.dose_g,
    ),
)


@dataclass(frozen=True, kw_only=True)
class ScaleRunnerSensorDescription(SensorEntityDescription):
    """Sensor fed by the ScaleRunner scale bridge."""

    data_key: str


SCALERUNNER_SENSOR_DESCRIPTIONS: tuple[ScaleRunnerSensorDescription, ...] = (
    ScaleRunnerSensorDescription(
        key="scalerunner_weight",
        translation_key="scalerunner_weight",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:scale",
        data_key="live_g",
    ),
    ScaleRunnerSensorDescription(
        key="scalerunner_flow",
        translation_key="scalerunner_flow",
        native_unit_of_measurement="g/s",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:water-outline",
        data_key="flow_gps",
    ),
    ScaleRunnerSensorDescription(
        key="scalerunner_target_weight",
        translation_key="scalerunner_target_weight",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        suggested_display_precision=1,
        icon="mdi:target",
        data_key="active_target_g",
    ),
    ScaleRunnerSensorDescription(
        key="scalerunner_last_weight",
        translation_key="scalerunner_last_weight",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:scale-balance",
        data_key="last_settled_g",
    ),
    ScaleRunnerSensorDescription(
        key="scalerunner_last_overshoot",
        translation_key="scalerunner_last_overshoot",
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:arrow-up-bold-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
        data_key="last_overshoot_g",
    ),
    ScaleRunnerSensorDescription(
        key="scalerunner_scale_name",
        translation_key="scalerunner_scale_name",
        icon="mdi:bluetooth",
        entity_category=EntityCategory.DIAGNOSTIC,
        data_key="scale_name",
    ),
    ScaleRunnerSensorDescription(
        key="scalerunner_version",
        translation_key="scalerunner_version",
        icon="mdi:chip",
        entity_category=EntityCategory.DIAGNOSTIC,
        data_key="version",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensor entities."""
    coordinator: SanremoYouCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        SanremoYouSensor(coordinator, entry.entry_id, description)
        for description in SENSOR_DESCRIPTIONS
    ]
    entities.extend(
        SanremoYouDerivedSensor(coordinator, entry.entry_id, description)
        for description in DERIVED_SENSOR_DESCRIPTIONS
    )
    if coordinator.scalerunner is not None:
        entities.extend(
            ScaleRunnerSensor(coordinator, entry.entry_id, description)
            for description in SCALERUNNER_SENSOR_DESCRIPTIONS
        )
    async_add_entities(entities)


class SanremoYouSensor(SanremoYouEntity, SensorEntity):
    """Sensor entity for Sanremo YOU."""

    entity_description: SanremoYouSensorDescription

    def __init__(
        self,
        coordinator: SanremoYouCoordinator,
        entry_id: str,
        description: SanremoYouSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._object_id_key = description.key

    @property
    def native_value(self) -> float | int | str | None:
        """Return the sensor value."""
        return self.entity_description.value_fn(self.coordinator.data)


class SanremoYouDerivedSensor(SanremoYouEntity, SensorEntity):
    """Sensor for the shot log, maintenance counters and YOUmod info."""

    entity_description: SanremoYouDerivedSensorDescription

    def __init__(
        self,
        coordinator: SanremoYouCoordinator,
        entry_id: str,
        description: SanremoYouDerivedSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._object_id_key = description.key

    @property
    def native_value(self) -> Any:
        """Return the sensor value."""
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes, if any."""
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator)


class ScaleRunnerEntity(CoordinatorEntity[ScaleRunnerCoordinator]):
    """Base for entities fed by the ScaleRunner scale bridge.

    They follow the bridge's own coordinator, so they stay available while
    the machine is off, and are attached to the machine's device.
    """

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: SanremoYouCoordinator, entry_id: str, key: str
    ) -> None:
        """Initialize the entity."""
        assert coordinator.scalerunner is not None
        super().__init__(coordinator.scalerunner)
        self._machine = coordinator
        self._entry_id = entry_id
        self._key = key
        self._attr_unique_id = f"{entry_id}_{key}"

    @property
    def suggested_object_id(self) -> str | None:
        """Return a stable English object ID."""
        return self._key

    @property
    def device_info(self) -> DeviceInfo:
        """Attach to the machine's device."""
        return DeviceInfo(identifiers={(DOMAIN, self._entry_id)})


class ScaleRunnerSensor(ScaleRunnerEntity, SensorEntity):
    """Sensor for one value of the ScaleRunner status."""

    entity_description: ScaleRunnerSensorDescription

    def __init__(
        self,
        coordinator: SanremoYouCoordinator,
        entry_id: str,
        description: ScaleRunnerSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """Return the sensor value."""
        if not self.coordinator.data:
            return None
        value = self.coordinator.data.get(self.entity_description.data_key)
        return None if value == "" else value
