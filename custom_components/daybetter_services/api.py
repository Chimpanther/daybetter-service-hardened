"""Authenticated client for the DayBetter Home Assistant API."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import logging
from typing import Any

from aiohttp import ClientError, ClientTimeout
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__package__)

API_BASE_URL = "https://a.dbiot.org/daybetter/hass/api/v1.0/hass"
REQUEST_TIMEOUT = ClientTimeout(total=15)
READ_RETRIES = 2
MAX_RETRY_DELAY = 60.0


class DayBetterApiError(Exception):
    """A sanitized API or transport error."""


class DayBetterAuthenticationError(DayBetterApiError):
    """The DayBetter credential or access token was rejected."""


class DayBetterRateLimitError(DayBetterApiError):
    """The API continued rate limiting after bounded retries."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def _retry_after(value: str | None, attempt: int) -> float:
    """Return a bounded retry delay from Retry-After or exponential backoff."""
    delay = min(0.5 * (2**attempt), MAX_RETRY_DELAY)
    if value:
        try:
            delay = max(delay, float(value))
        except ValueError:
            try:
                requested = parsedate_to_datetime(value)
                if requested.tzinfo is None:
                    requested = requested.replace(tzinfo=timezone.utc)
                delay = max(delay, (requested - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    return min(max(delay, 0.0), MAX_RETRY_DELAY)


def _identity_values(device: dict[str, Any]) -> set[str]:
    """Return only stable API identity fields; display/group names are excluded."""
    values: set[str] = set()
    for field in ("deviceId", "deviceName"):
        value = device.get(field)
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            normalized = str(value).strip()
            if normalized:
                values.add(normalized)
    return values


def merge_devices_and_status(
    devices: list[dict[str, Any]], statuses: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Merge status only when every reported identity resolves to one device."""
    device_identity_counts: dict[str, int] = {}
    status_identity_counts: dict[str, int] = {}
    for device in devices:
        for identity in _identity_values(device):
            device_identity_counts[identity] = device_identity_counts.get(identity, 0) + 1
    for status in statuses:
        for identity in _identity_values(status):
            status_identity_counts[identity] = status_identity_counts.get(identity, 0) + 1

    matched_rows: dict[int, list[dict[str, Any]]] = {}
    for row in statuses:
        identities = _identity_values(row)
        if not identities:
            continue

        resolved_devices: set[int] = set()
        valid = True
        for identity in identities:
            if (
                device_identity_counts.get(identity) != 1
                or status_identity_counts.get(identity) != 1
            ):
                valid = False
                break
            matches = {
                index
                for index, device in enumerate(devices)
                if identity in _identity_values(device)
            }
            if len(matches) != 1:
                valid = False
                break
            resolved_devices.update(matches)

        # Contradictory identities (for example, id-1 plus lamp-two) are
        # discarded instead of being allowed to attach to either device.
        if valid and len(resolved_devices) == 1:
            index = next(iter(resolved_devices))
            matched_rows.setdefault(index, []).append(row)

    merged: list[dict[str, Any]] = []
    for index, device in enumerate(devices):
        result = dict(device)
        rows = matched_rows.get(index, [])
        if len(rows) == 1:
            result.update(rows[0])
        merged.append(result)
    return merged


def _status_rows(
    value: Any, devices: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Normalize status rows, trusting mapping keys only after exact device matching."""
    if isinstance(value, list):
        if not all(isinstance(row, dict) for row in value):
            raise DayBetterApiError("DayBetter returned an invalid status list")
        return [dict(row) for row in value]
    if not isinstance(value, dict):
        raise DayBetterApiError("DayBetter returned an invalid status response")
    if "deviceId" in value or "deviceName" in value:
        return [dict(value)]

    rows: list[dict[str, Any]] = []
    for key, row in value.items():
        if not isinstance(row, dict):
            raise DayBetterApiError("DayBetter returned an invalid status mapping")
        result = dict(row)
        normalized_key = (
            str(key).strip()
            if isinstance(key, (str, int)) and not isinstance(key, bool)
            else ""
        )
        matches = [
            device
            for device in (devices or [])
            if normalized_key and normalized_key in _identity_values(device)
        ]
        if len(matches) == 1:
            device = matches[0]
            candidate_ids = _identity_values(device)
            row_ids = _identity_values(result)
            if row_ids and not row_ids.issubset(candidate_ids):
                # A row identity that contradicts its uniquely matched map key
                # is unsafe; do not attach its measurements to either device.
                continue
            if not row_ids:
                device_id = device.get("deviceId")
                if (
                    isinstance(device_id, (str, int))
                    and not isinstance(device_id, bool)
                    and str(device_id).strip() == normalized_key
                ):
                    result["deviceId"] = normalized_key
                else:
                    device_name = device.get("deviceName")
                    if (
                        isinstance(device_name, (str, int))
                        and not isinstance(device_name, bool)
                        and str(device_name).strip() == normalized_key
                    ):
                        result["deviceName"] = normalized_key
        # Unknown or ambiguous keys remain untrusted. Explicit row identities
        # may still be reconciled by merge_devices_and_status.
        rows.append(result)
    return rows


class DayBetterApi:
    """Small API client; the long-lived credential stays in the HA config entry."""

    def __init__(self, hass: Any, credential: str, *, session: Any = None) -> None:
        self._session = session or async_get_clientsession(hass)
        self._credential = credential
        self._token: str | None = None

    async def async_authenticate(self) -> None:
        """Exchange the app-provided HA credential for a short-lived API token."""
        envelope = await self._post(
            "integrate",
            {"hassCode": self._credential},
            authenticated=False,
            read_only=False,
            require_data=True,
            authentication_exchange=True,
        )
        data = envelope["data"]
        token = data.get("hassCodeToken") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token.strip():
            raise DayBetterAuthenticationError("DayBetter did not return a valid access token")
        self._token = token

    async def _post(
        self,
        endpoint: str,
        payload: dict[str, Any],
        *,
        authenticated: bool = True,
        read_only: bool,
        require_data: bool = True,
        authentication_exchange: bool = False,
    ) -> dict[str, Any]:
        """POST to a fixed HTTPS endpoint with redirects disabled and safe retries."""
        if not endpoint.isascii() or "/" in endpoint or not endpoint.isalnum():
            raise DayBetterApiError("Invalid DayBetter endpoint")
        if authenticated and not self._token:
            raise DayBetterAuthenticationError("DayBetter authentication is required")

        url = f"{API_BASE_URL}/{endpoint}"
        headers = {"Accept": "application/json"}
        if authenticated:
            headers["Authorization"] = f"Bearer {self._token}"
        max_attempts = READ_RETRIES + 1 if read_only else 1

        for attempt in range(max_attempts):
            try:
                async with self._session.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=REQUEST_TIMEOUT,
                    allow_redirects=False,
                ) as response:
                    status = response.status
                    if status in (401, 403):
                        raise DayBetterAuthenticationError("DayBetter rejected the stored credential")
                    if 300 <= status < 400:
                        raise DayBetterApiError("DayBetter redirected a request; redirect refused")
                    if status == 429 and read_only and attempt + 1 < max_attempts:
                        await asyncio.sleep(_retry_after(response.headers.get("Retry-After"), attempt))
                        continue
                    if status >= 500 and read_only and attempt + 1 < max_attempts:
                        await asyncio.sleep(_retry_after(None, attempt))
                        continue
                    if status == 429:
                        raise DayBetterRateLimitError(
                            "DayBetter rate limit persisted after retries",
                            _retry_after(response.headers.get("Retry-After"), attempt),
                        )
                    if status != 200:
                        raise DayBetterApiError(f"DayBetter returned HTTP {status}")
                    try:
                        envelope = await response.json()
                    except (ValueError, TypeError):
                        raise DayBetterApiError("DayBetter returned invalid JSON") from None
            except (asyncio.TimeoutError, ClientError):
                if read_only and attempt + 1 < max_attempts:
                    await asyncio.sleep(_retry_after(None, attempt))
                    continue
                raise DayBetterApiError("DayBetter request failed or timed out") from None

            auth_error = DayBetterAuthenticationError if authentication_exchange else DayBetterApiError
            if not isinstance(envelope, dict) or type(envelope.get("code")) is not int:
                raise auth_error("DayBetter returned an invalid response envelope")
            if envelope["code"] != 1:
                raise auth_error("DayBetter rejected the request")
            if require_data and "data" not in envelope:
                raise DayBetterApiError("DayBetter response is missing data")
            return envelope

        raise DayBetterApiError("DayBetter request failed")

    async def fetch_devices(self) -> list[dict[str, Any]]:
        """Fetch the account's devices."""
        envelope = await self._post("devices", {}, read_only=True)
        devices = envelope["data"]
        if not isinstance(devices, list) or not all(isinstance(item, dict) for item in devices):
            raise DayBetterApiError("DayBetter returned an invalid device list")
        return [dict(item) for item in devices]

    async def fetch_pids(self) -> dict[str, Any]:
        """Fetch PID classifications."""
        envelope = await self._post("pids", {}, read_only=True)
        pids = envelope["data"]
        if not isinstance(pids, dict):
            raise DayBetterApiError("DayBetter returned invalid device classifications")
        for kind in ("light", "switch", "sensor"):
            value = pids.get(kind, "")
            if not (
                isinstance(value, str)
                or isinstance(value, list)
                and all(isinstance(item, str) for item in value)
            ):
                raise DayBetterApiError("DayBetter returned invalid device classifications")
        return pids

    async def fetch_statuses(
        self, devices: list[dict[str, Any]] | None = None
    ) -> list[dict[str, Any]]:
        """Fetch current states and sensor readings."""
        envelope = await self._post("status", {}, read_only=True)
        statuses = _status_rows(envelope["data"], devices)
        if not any(_has_sensor_values(row) for row in statuses):
            for key in ("sensorData", "sensors", "sensor", "thData", "extData"):
                if key not in envelope:
                    continue
                try:
                    candidates = _status_rows(envelope[key], devices)
                except DayBetterApiError:
                    continue
                if any(_has_sensor_values(row) for row in candidates):
                    statuses = candidates
                    break
        return statuses

    async def fetch_snapshot(self) -> dict[str, Any]:
        """Fetch devices, categories and status for one coherent coordinator update."""
        devices = await self.fetch_devices()
        pids = await self.fetch_pids()
        statuses = await self.fetch_statuses(devices)
        return {"devices": merge_devices_and_status(devices, statuses), "pids": pids}

    async def control_device(
        self,
        device_name: str,
        action: bool,
        *,
        brightness: int | None = None,
        hs_color: tuple[float, float] | None = None,
        color_temp_kelvin: int | None = None,
    ) -> None:
        """Control a device without retrying a mutating request."""
        if not isinstance(device_name, str) or not device_name.strip():
            raise DayBetterApiError("DayBetter device identity is missing")
        if type(action) is not bool:
            raise DayBetterApiError("Invalid DayBetter power state")
        if brightness is not None and (type(brightness) is not int or not 0 <= brightness <= 255):
            raise DayBetterApiError("Invalid DayBetter brightness")
        if color_temp_kelvin is not None and (
            type(color_temp_kelvin) is not int or not 1000 <= color_temp_kelvin <= 12000
        ):
            raise DayBetterApiError("Invalid DayBetter color temperature")
        if hs_color is not None:
            if not isinstance(hs_color, tuple) or len(hs_color) != 2:
                raise DayBetterApiError("Invalid DayBetter color")
            hue, saturation = hs_color
            if not isinstance(hue, (int, float)) or not isinstance(saturation, (int, float)):
                raise DayBetterApiError("Invalid DayBetter color")
            if not (0 <= hue <= 360 and 0 <= saturation <= 100):
                raise DayBetterApiError("Invalid DayBetter color")

        settings_requested = action and any(
            value is not None for value in (brightness, hs_color, color_temp_kelvin)
        )
        if settings_requested:
            await self._post(
                "control",
                {"deviceName": device_name, "type": 1, "on": True},
                read_only=False,
                require_data=False,
            )
        elif not action:
            await self._post(
                "control",
                {"deviceName": device_name, "type": 1, "on": False},
                read_only=False,
                require_data=False,
            )
            return
        elif all(value is None for value in (brightness, hs_color, color_temp_kelvin)):
            await self._post(
                "control",
                {"deviceName": device_name, "type": 1, "on": True},
                read_only=False,
                require_data=False,
            )
            return

        if hs_color is not None:
            hue, saturation = hs_color
            payload = {
                "deviceName": device_name,
                "type": 3,
                "hue": float(hue),
                "saturation": float(saturation) / 100,
                "brightness": brightness / 255 if brightness is not None else 1.0,
            }
            await self._post("control", payload, read_only=False, require_data=False)
            return
        if color_temp_kelvin is not None:
            if brightness is not None:
                await self._post(
                    "control",
                    {"deviceName": device_name, "type": 2, "brightness": brightness},
                    read_only=False,
                    require_data=False,
                )
            await self._post(
                "control",
                {"deviceName": device_name, "type": 4, "kelvin": color_temp_kelvin},
                read_only=False,
                require_data=False,
            )
            return
        if brightness is not None:
            await self._post(
                "control",
                {"deviceName": device_name, "type": 2, "brightness": brightness},
                read_only=False,
                require_data=False,
            )


def _has_sensor_values(row: dict[str, Any]) -> bool:
    """Return whether a status row contains a recognized sensor measurement."""
    keys = ("temp", "temperature", "tempC", "temp_c", "t", "humi", "humidity", "hum", "rh", "h", "battery", "bat", "batteryLevel", "bettery")
    containers = ("deviceData", "data", "sensorData", "status", "extend", "extra")
    if any(row.get(key) not in (None, "") for key in keys):
        return True
    return any(
        isinstance(row.get(container), dict)
        and any(row[container].get(key) not in (None, "") for key in keys)
        for container in containers
    )
