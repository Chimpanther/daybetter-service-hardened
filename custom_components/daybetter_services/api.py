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
        """POST to a fixed HTTPS endpoint with redirec