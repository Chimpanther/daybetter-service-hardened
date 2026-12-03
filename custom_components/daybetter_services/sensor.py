"""DayBetter temperature, humidity and battery sensors."""
from __future__ import annotations

from typing import Any, Literal

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DayBetterCoordinator
from .devices import device_info, platform_devices, sensor_value, stable_device_id

SensorKind = Literal["temperature", "humidity", "battery"]
SENSOR_KINDS: tuple[SensorKind, ...] = ("temperature", "humidity", "battery")
TEMP_KEYS = ("temp", "temperature", "tempC", "temp_c", "t")
HUMIDITY_KEYS = ("humi", "humidity", "hum", "rh", "h")
BATTERY_KEYS = ("battery", "bat", "batteryLevel", "bettery")


def _number(raw: Any) -> float | None:
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        return None
    try:
        value = float(raw.strip()) if isinstance(raw, str) else float(raw)
    except (TypeError, ValueError):
        return None
    return value if value == value and abs(value) != float("inf") else None


def convert_sensor_value(kind: SensorKind, raw: Any) -> float | None:
    """Convert known DayBetter sensor encodings and reject impossible values."""
    value = _number(raw)
    if value is None:
        return None
    if kind == "temperature":
        if abs(value) > 100:
            value /= 10
        return value if -80 <= value <= 100 else None
    if kind == "humidity":
        if 100 < value <= 1000:
            value /= 10
        return value if 0 <= value <= 100 else None
    if 100 < value <= 1000:
        value /= 10
    return value if 0 <= value <= 100 else None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create sensors from sensor-classified devices with stable identities."""
    coordinator: DayBetterCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[DayBetterSensor] = []
    for device in platform_devices(coordinator.data, "sensor"):
        device_id = stable_device_id(device)
        assert device_id is not None
        entities.extend(
            DayBetterSensor(coordinator, device_id, device, kind)
            for kind in SENSOR_KINDS
        )
    async_add_entities(entities)


class DayBetterSensor(CoordinatorEntity[DayBetterCoordinator], SensorEntity):
    """One sensor entity bound to a uniquely identified cloud device."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DayBetterCoordinator,
        device_id: str,
        device: dict[str, Any],
        kind: SensorKind,
    ) -> None:
        super().__init__(coordinator)
        self._device_id = device_id
        self._kind = kind
        self._attr_unique_id = f"{device_id}_{kind}"
        self._attr_device_info = device_info(device)
        if kind == "temperature":
            self._attr_name = "Temperature"
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_suggested_display_precision = 1
        elif kind == "humidity":
            self._attr_name = "Humidity"
            self._attr_device_class = SensorDeviceClass.HUMIDITY
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_suggested_display_precision = 0
        else:
            self._attr_name = "Battery"
            self._attr_device_class = SensorDeviceClass.BATTERY
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_suggested_display_precision = 0

    @property
    def _current_device(self) -> dict[str, Any] | None:
        for device in self.coordinator.data.get("devices", []):
            if stable_device_id(device) == self._device_id:
                return device
        return None

    @property
    def available(self) -> bool:
        return super().available and self._current_device is not None

    @property
    def native_value(self) -> float | None:
        device = self._current_device
        if device is None:
            return None
        keys = {
            "temperature": TEMP_KEYS,
            "humidity": HUMIDITY_KEYS,
            "battery": BATTERY_KEYS,
        }[self._kind]
        return convert_sensor_value(self._kind, sensor_value(device, keys))
