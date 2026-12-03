"""Device identity and classification helpers."""
from __future__ import annotations

from typing import Any

from homeassistant.helpers import device_registry as dr

from .const import DOMAIN


def stable_device_id(device: dict[str, Any]) -> str | None:
    """Return a stable API identifier, never a display/group name."""
    for field in ("deviceId", "deviceName"):
        value = device.get(field)
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            normalized = str(value).strip()
            if normalized:
                return normalized
    return None


def pid_values(pids: dict[str, Any], kind: str) -> set[str]:
    """Normalize the API's comma-separated or list-based PID values."""
    value = pids.get(kind, "")
    values = value.split(",") if isinstance(value, str) else value
    if not isinstance(values, list):
        return set()
    return {item.strip() for item in values if isinstance(item, str) and item.strip()}


def platform_devices(
    snapshot: dict[str, Any], kind: str
) -> list[dict[str, Any]]:
    """Return uniquely identified devices classified for one platform."""
    pids = snapshot.get("pids", {})
    devices = snapshot.get("devices", [])
    if not isinstance(pids, dict) or not isinstance(devices, list):
        return []
    allowed = pid_values(pids, kind)
    sensors = pid_values(pids, "sensor")
    if kind != "sensor":
        allowed -= sensors
    candidates = [
        device
        for device in devices
        if isinstance(device, dict)
        and str(device.get("deviceMoldPid", "")).strip() in allowed
        and stable_device_id(device) is not None
        and (kind == "sensor" or isinstance(device.get("deviceName"), str) and device["deviceName"].strip())
    ]
    counts: dict[str, int] = {}
    for device in candidates:
        device_id = stable_device_id(device)
        assert device_id is not None
        counts[device_id] = counts.get(device_id, 0) + 1
    return [
        device
        for device in candidates
        if counts[stable_device_id(device) or ""] == 1
    ]


def device_info(device: dict[str, Any]) -> dr.DeviceInfo:
    """Build one shared HA device record for all entities of an API device."""
    device_id = stable_device_id(device)
    assert device_id is not None
    name = device.get("deviceGroupName") or device.get("deviceName") or "DayBetter"
    model = device.get("deviceClass")
    return dr.DeviceInfo(
        identifiers={(DOMAIN, device_id)},
        name=str(name),
        manufacturer="DayBetter",
        model=str(model) if isinstance(model, (str, int)) and model else None,
    )


def device_state(device: dict[str, Any]) -> bool | None:
    """Parse only explicit on/off values from the API."""
    for key in ("deviceState", "on", "isOn"):
        value = device.get(key)
        if type(value) is bool:
            return value
        if type(value) is int and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip() in ("0", "1"):
            return value.strip() == "1"
    return None


def sensor_value(device: dict[str, Any], keys: tuple[str, ...]) -> Any | None:
    """Read a recognized sensor value without guessing across devices."""
    if stable_device_id(device) is None:
        return None
    for key in keys:
        if device.get(key) not in (None, ""):
            return device[key]
    for container_key in ("deviceData", "data", "sensorData", "status", "extend", "extra"):
        container = device.get(container_key)
        if isinstance(container, dict):
            for key in keys:
                if container.get(key) not in (None, ""):
                    return container[key]
    return None
