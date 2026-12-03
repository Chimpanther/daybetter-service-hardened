"""Cloud polling and state reconciliation."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    DayBetterApi,
    DayBetterApiError,
    DayBetterAuthenticationError,
    DayBetterRateLimitError,
)
from .const import DOMAIN, UPDATE_INTERVAL_MINUTES

_LOGGER = logging.getLogger(__package__)


class DayBetterCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch account devices and reconcile current cloud state."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: DayBetterApi,
    ) -> None:
        self.api = api
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=UPDATE_INTERVAL_MINUTES),
            always_update=False,
        )

    async def _async_update_data(self) -> dict[str, Any]:
        """Poll the API; never substitute empty values for a failed response."""
        try:
            return await self.api.fetch_snapshot()
        except DayBetterAuthenticationError as err:
            raise ConfigEntryAuthFailed("DayBetter authentication expired") from err
        except DayBetterRateLimitError as err:
            raise UpdateFailed(
                "DayBetter rate limit persisted",
                retry_after=getattr(err, "retry_after", None),
            ) from err
        except DayBetterApiError as err:
            raise UpdateFailed("DayBetter polling failed") from err

    async def async_control_device(
        self, device_name: str, action: bool, **kwargs: Any
    ) -> None:
        """Send a control request and refresh confirmed state, even after partial failure."""
        try:
            await self.api.control_device(device_name, action, **kwargs)
        except DayBetterApiError:
            try:
                await self.async_request_refresh()
            except ConfigEntryAuthFailed:
                raise
            except Exception:
                _LOGGER.debug("DayBetter state refresh failed after a control error")
            raise
        await self.async_request_refresh()
