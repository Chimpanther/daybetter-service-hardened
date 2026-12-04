"""DayBetter Services integration."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .api import DayBetterApi, DayBetterApiError, DayBetterAuthenticationError
from .const import CONF_API_CREDENTIAL, DOMAIN
from .coordinator import DayBetterCoordinator

PLATFORMS: list[Platform] = [Platform.LIGHT, Platform.SWITCH, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up DayBetter from a native config entry."""
    credential = entry.data.get(CONF_API_CREDENTIAL)
    if not isinstance(credential, str) or not credential:
        raise ConfigEntryAuthFailed("DayBetter API credential is missing")

    api = DayBetterApi(hass, credential)
    try:
        await api.async_authenticate()
    except DayBetterAuthenticationError as err:
        raise ConfigEntryAuthFailed("DayBetter API credential was rejected") from err
    except DayBetterApiError as err:
        raise ConfigEntryNotReady("Could not connect to DayBetter") from err

    coordinator = DayBetterCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload platforms and stop coordinator polling."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        if coordinator is not None:
            await coordinator.async_shutdown()
        if not hass.data.get(DOMAIN):
            hass.data.pop(DOMAIN, None)
    return unload_ok
