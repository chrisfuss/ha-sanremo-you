"""Binary sensor entities for the Sanremo YOU integration."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, MAINTENANCE_BACKFLUSH, MAINTENANCE_DESCALE
from .coordinator import SanremoYouCoordinator
from .entity import SanremoYouEntity
from .sensor import ScaleRunnerEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up binary sensor entities."""
    coordinator: SanremoYouCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = [
        SanremoYouWaterTankSensor(coordinator, entry.entry_id),
        SanremoYouScaleConnectionSensor(coordinator, entry.entry_id),
        SanremoYouWebSocketSensor(coordinator, entry.entry_id),
        SanremoYouOtaSensor(coordinator, entry.entry_id),
        SanremoYouReadySensor(coordinator, entry.entry_id),
        SanremoYouShotActiveSensor(coordinator, entry.entry_id),
        SanremoYouYoumodSensor(coordinator, entry.entry_id),
        SanremoYouMaintenanceDueSensor(
            coordinator, entry.entry_id, MAINTENANCE_BACKFLUSH
        ),
        SanremoYouMaintenanceDueSensor(
            coordinator, entry.entry_id, MAINTENANCE_DESCALE
        ),
    ]
    if coordinator.scalerunner is not None:
        entities.append(ScaleRunnerConnectedSensor(coordinator, entry.entry_id))
        entities.append(ScaleRunnerBrewByWeightSensor(coordinator, entry.entry_id))
    async_add_entities(entities)


class SanremoYouWaterTankSensor(SanremoYouEntity, BinarySensorEntity):
    """Binary sensor for the water tank level."""

    _attr_translation_key = "water_tank"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_icon = "mdi:water"

    def __init__(self, coordinator: SanremoYouCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_water_tank"
        self._object_id_key = "water_tank"

    @property
    def is_on(self) -> bool:
        """Return True if water tank has a problem (empty)."""
        # level_sensor_status: 1 = OK, 0 = empty/problem
        return self.coordinator.data.level_sensor_status == 0


class SanremoYouScaleConnectionSensor(SanremoYouEntity, BinarySensorEntity):
    """Binary sensor for Beanconqueror external scale connection."""

    _attr_translation_key = "scale_connection"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_icon = "mdi:scale"

    def __init__(self, coordinator: SanremoYouCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_scale_connection"
        self._object_id_key = "scale_connection"

    @property
    def is_on(self) -> bool:
        """Return True if an external scale is connected."""
        # appScaleConnection: 0=disconnected, 1=connected, 2=active brew
        return self.coordinator.data.app_scale_connection > 0


class SanremoYouWebSocketSensor(SanremoYouEntity, BinarySensorEntity):
    """Binary sensor for WebSocket connection status."""

    _attr_translation_key = "websocket_connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:lan-connect"

    def __init__(self, coordinator: SanremoYouCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_websocket_connected"
        self._object_id_key = "websocket_connected"

    @property
    def is_on(self) -> bool:
        """Return True if WebSocket is connected."""
        return self.coordinator.ws_connected

    @property
    def extra_state_attributes(self) -> dict[str, str | None]:
        """Return why the WebSocket is not connected, if known."""
        return {"last_error": self.coordinator.ws_last_error}


class SanremoYouOtaSensor(SanremoYouEntity, BinarySensorEntity):
    """Binary sensor for OTA firmware update availability."""

    _attr_translation_key = "ota_available"
    _attr_device_class = BinarySensorDeviceClass.UPDATE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:cellphone-arrow-down"

    def __init__(self, coordinator: SanremoYouCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_ota_available"
        self._object_id_key = "ota_available"

    @property
    def is_on(self) -> bool:
        """Return True if a firmware update is available."""
        return self.coordinator.data.ota_available


class SanremoYouReadySensor(SanremoYouEntity, BinarySensorEntity):
    """Binary sensor that turns on once the machine is ready to brew."""

    _attr_translation_key = "ready"
    _attr_icon = "mdi:coffee-maker-check"

    def __init__(self, coordinator: SanremoYouCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_ready"
        self._object_id_key = "ready"

    @property
    def is_on(self) -> bool:
        """Return True if boiler and group are up to temperature."""
        return self.coordinator.ready


class SanremoYouShotActiveSensor(SanremoYouEntity, BinarySensorEntity):
    """Binary sensor that is on while a shot is being pulled."""

    _attr_translation_key = "shot_active"
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_icon = "mdi:coffee-to-go"

    def __init__(self, coordinator: SanremoYouCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_shot_active"
        self._object_id_key = "shot_active"

    @property
    def is_on(self) -> bool:
        """Return True while a shot is running."""
        return self.coordinator.shot_active


class SanremoYouYoumodSensor(SanremoYouEntity, BinarySensorEntity):
    """Binary sensor that reports whether YOUmod firmware was detected."""

    _attr_translation_key = "youmod"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:puzzle"

    def __init__(self, coordinator: SanremoYouCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id)
        self._attr_unique_id = f"{entry_id}_youmod"
        self._object_id_key = "youmod"

    @property
    def is_on(self) -> bool:
        """Return True if YOUmod firmware has been detected."""
        return self.coordinator.youmod.detected


class SanremoYouMaintenanceDueSensor(SanremoYouEntity, BinarySensorEntity):
    """Binary sensor that turns on when a maintenance task is due."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_icon = "mdi:wrench-clock"

    def __init__(
        self, coordinator: SanremoYouCoordinator, entry_id: str, kind: str
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id)
        self._kind = kind
        key = f"{kind}_due"
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = key
        self._object_id_key = key

    @property
    def is_on(self) -> bool:
        """Return True if the shot count has reached the interval."""
        return self.coordinator.maintenance_due(self._kind)


class ScaleRunnerConnectedSensor(ScaleRunnerEntity, BinarySensorEntity):
    """Binary sensor: a Bluetooth scale is connected to the ScaleRunner."""

    _attr_translation_key = "scalerunner_connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_icon = "mdi:scale"

    def __init__(self, coordinator: SanremoYouCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id, "scalerunner_connected")

    @property
    def is_on(self) -> bool:
        """Return True if a scale is connected."""
        return bool(self.coordinator.data and self.coordinator.data.get("connected"))


class ScaleRunnerBrewByWeightSensor(ScaleRunnerEntity, BinarySensorEntity):
    """Binary sensor: brew-by-weight is enabled on the ScaleRunner."""

    _attr_translation_key = "scalerunner_bbw"
    _attr_icon = "mdi:weight-gram"

    def __init__(self, coordinator: SanremoYouCoordinator, entry_id: str) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry_id, "scalerunner_bbw")

    @property
    def is_on(self) -> bool:
        """Return True if brew-by-weight is enabled."""
        return bool(self.coordinator.data and self.coordinator.data.get("enabled"))
