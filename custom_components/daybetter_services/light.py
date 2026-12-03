"""DayBetter light platform."""
from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DayBetterCoordinator
from .devices import device_info, device_state, platform_devices, sensor_value, stable_device_id

MIN_COLOR_TEMP_KELVIN = 2_000
MAX_COLOR_TEMP_KELVIN = 6_666


def _features(device: dict[str, Any]) -> set[int]:
    values = device.get("deviceFeatures", [])
    if not isinstance(values, list):
        return set()
    return {value for value in values if type(value) is int}


def _supported_modes(device: dict[str, Any]) -> set[ColorMode]:
    features = _features(device)
    modes: set[ColorMode] = set()
    if 3 in features:
        modes.add(ColorMode.HS)
    if 4 in features:
        modes.add(ColorMode.COLOR_TEMP)
    if modes:
        return modes
    if 2 in features:
        return {ColorMode.BRIGHTNESS}
    return {ColorMode.ONOFF}


def _reported_hs_color(device: dict[str, Any]) -> tuple[float, float] | None:
    """Return a valid HS reading from the latest API snapshot."""
    hue = sensor_value(device, ("hue",))
    saturation = sensor_value(device, ("saturation",))
    if isinstance(hue, (int, float)) and isinstance(saturation, (int, float)):
        saturation_percent = saturation * 100 if 0 <= saturation <= 1 else saturation
        if 0 <= hue <= 360 and 0 <= saturation_percent <= 100:
            return float(hue), float(saturation_percent)
    return None


def _reported_color_temp_kelvin(device: dict[str, Any]) -> int | None:
    """Return a valid Kelvin reading from the latest API snapshot."""
    value = sensor_value(device, ("kelvin", "colorTempKelvin", "color_temp_kelvin"))
    if type(value) is int and MIN_COLOR_TEMP_KELVIN <= value <= MAX_COLOR_TEMP_KELVIN:
        return value
    return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create lights for PID-classified devices."""
    coordinator: DayBetterCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        DayBetterLight(coordinator, device)
        for device in platform_devices(coordinator.data, "light")
    )


class DayBetterLight(CoordinatorEntity[DayBetterCoordinator], LightEntity):
    """One cloud light backed only by coordinator-confirmed state."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: DayBetterCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._device_id = stable_device_id(device)
        assert self._device_id is not None
        self._device_name = str(device.get("deviceName") or self._device_id)
        self._attr_unique_id = self._device_id
        self._attr_name = "Light"
        self._attr_device_info = device_info(device)
        self._attr_supported_color_modes = _supported_modes(device)
        if {
            ColorMode.HS,
            ColorMode.COLOR_TEMP,
        }.issubset(self._attr_supported_color_modes):
            # DeviceFeatures describe capabilities, not the mode currently
            # selected on the physical light.
            self._confirmed_color_mode = ColorMode.UNKNOWN
        elif ColorMode.HS in self._attr_supported_color_modes:
            self._confirmed_color_mode = ColorMode.HS
        elif ColorMode.COLOR_TEMP in self._attr_supported_color_modes:
            self._confirmed_color_mode = ColorMode.COLOR_TEMP
        else:
            self._confirmed_color_mode = next(iter(self._attr_supported_color_modes))
        if ColorMode.COLOR_TEMP in self._attr_supported_color_modes:
            self._attr_min_color_temp_kelvin = MIN_COLOR_TEMP_KELVIN
            self._attr_max_color_temp_kelvin = MAX_COLOR_TEMP_KELVIN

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
    def is_on(self) -> bool | None:
        device = self._current_device
        return device_state(device) if device is not None else None

    @property
    def color_mode(self) -> ColorMode | None:
        """Use an unambiguous mode observed in the latest API state."""
        device = self._current_device
        if device is None or device_state(device) is False:
            return self._confirmed_color_mode

        reports_hs = _reported_hs_color(device) is not None
        reports_color_temp = _reported_color_temp_kelvin(device) is not None
        if reports_hs != reports_color_temp:
            active_mode = ColorMode.HS if reports_hs else ColorMode.COLOR_TEMP
            if active_mode in self._attr_supported_color_modes:
                self._confirmed_color_mode = active_mode
        return self._confirmed_color_mode

    @property
    def brightness(self) -> int | None:
        device = self._current_device
        if device is None or not (self._attr_supported_color_modes & {
            ColorMode.BRIGHTNESS, ColorMode.HS, ColorMode.COLOR_TEMP
        }):
            return None
        value = sensor_value(device, ("brightness",))
        if type(value) is int and 0 <= value <= 255:
            return value
        return None

    @property
    def hs_color(self) -> tuple[float, float] | None:
        device = self._current_device
        if device is None or ColorMode.HS not in self._attr_supported_color_modes:
            return None
        return _reported_hs_color(device)

    @property
    def color_temp_kelvin(self) -> int | None:
        device = self._current_device
        if device is None or ColorMode.COLOR_TEMP not in self._attr_supported_color_modes:
            return None
        return _reported_color_temp_kelvin(device)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on and apply requested settings; report only the polled state."""
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        hs_color = kwargs.get(ATTR_HS_COLOR)
        kelvin = kwargs.get(ATTR_COLOR_TEMP_KELVIN)
        modes = self._attr_supported_color_modes
        await self.coordinator.api.control_device(
            self._device_name,
            True,
            brightness=brightness if ColorMode.BRIGHTNESS in modes or ColorMode.HS in modes or ColorMode.COLOR_TEMP in modes else None,
            hs_color=hs_color if ColorMode.HS in modes else None,
            color_temp_kelvin=kelvin if ColorMode.COLOR_TEMP in modes else None,
        )
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off and reconcile state from the cloud."""
        await self.coordinator.api.control_device(self._device_name, False)
        await self.coordinator.async_request_refresh()
