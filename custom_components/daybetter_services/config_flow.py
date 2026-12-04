"""Config flow for DayBetter Services."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry

from .api import (
    DayBetterApi,
    DayBetterApiError,
    DayBetterAuthenticationError,
)
from .const import CONF_API_CREDENTIAL, DOMAIN


def _credential_schema() -> vol.Schema:
    return vol.Schema({vol.Required(CONF_API_CREDENTIAL): str})


class DayBetterConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up an account using its DayBetter Home Assistant API credential."""

    VERSION = 1

    def __init__(self) -> None:
        self._reauth_entry: ConfigEntry | None = None

    async def _validate(self, credential: str) -> str | None:
        """Validate credentials without logging or persisting a bearer token."""
        try:
            api = DayBetterApi(self.hass, credential)
            await api.async_authenticate()
            await api.fetch_devices()
        except DayBetterAuthenticationError:
            return "invalid_auth"
        except DayBetterApiError:
            return "cannot_connect"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle initial setup."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors: dict[str, str] = {}
        if user_input is not None:
            credential = user_input.get(CONF_API_CREDENTIAL)
            if not isinstance(credential, str) or not credential.strip() or len(credential) > 4096:
                errors["base"] = "invalid_auth"
            else:
                credential = credential.strip()
                error = await self._validate(credential)
                if error is None:
                    return self.async_create_entry(
                        title="DayBetter",
                        data={CONF_API_CREDENTIAL: credential},
                    )
                errors["base"] = error
        return self.async_show_form(
            step_id="user",
            data_schema=_credential_schema(),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> config_entries.ConfigFlowResult:
        """Ask for the credential again after the cloud rejects the token."""
        entry_id = self.context.get("entry_id")
        self._reauth_entry = self.hass.config_entries.async_get_entry(entry_id)
        if self._reauth_entry is None:
            return self.async_abort(reason="reauth_entry_missing")
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Validate a replacement credential and reload the entry."""
        errors: dict[str, str] = {}
        if user_input is not None:
            credential = user_input.get(CONF_API_CREDENTIAL)
            if not isinstance(credential, str) or not credential.strip() or len(credential) > 4096:
                errors["base"] = "invalid_auth"
            else:
                credential = credential.strip()
                error = await self._validate(credential)
                if error is None and self._reauth_entry is not None:
                    return self.async_update_reload_and_abort(
                        self._reauth_entry,
                        data_updates={CONF_API_CREDENTIAL: credential},
                        reason="reauth_successful",
                    )
                errors["base"] = error or "cannot_connect"
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=_credential_schema(),
            errors=errors,
        )
