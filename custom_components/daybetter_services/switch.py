"""DayBetter switch platform."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DayBetterCoordinator
from .devices import device_info, device_state, platform_devices, stable_device_id


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create switches for PID-classified devices."""
    coordinator: DayBetterCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        DayBetterSwitch(coordinator, device)
        for device in platform_devices(coordinator.data, "switch")
    )


class DayBetterSwitch(CoordinatorEntity[DayBetterCoordinator], SwitchEntity):
    """One cloud switch backed by coordinator-confirmed state."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: DayBetterCoordinator, device: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._device_id = stable_device_id(device)
        assert self._device_id is not None
        self._device_name = str(device.get("deviceName") or self._device_id)
        self._attr_unique_id = self._device_id
        self._attr_name = "Switch"
        self._attr_device_info = device_info(device)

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

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.api.control_device(self._device_name, True)
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.api.control_device(self._device_name, False)
        await self.coordinator.async_request_refresh()
