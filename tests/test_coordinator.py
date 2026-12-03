"""Coordinator polling and recovery tests."""
from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.daybetter_services.api import (
    DayBetterApiError,
    DayBetterAuthenticationError,
    DayBetterRateLimitError,
)
from custom_components.daybetter_services.coordinator import DayBetterCoordinator
from custom_components.daybetter_services.const import UPDATE_INTERVAL_MINUTES


class CoordinatorTests(unittest.IsolatedAsyncioTestCase):
    async def test_coordinator_constructs_with_the_installed_ha_api(self):
        hass = HomeAssistant(str(Path(__file__).parents[1]))
        coordinator = DayBetterCoordinator(
            hass,
            SimpleNamespace(entry_id="test-entry", async_on_unload=lambda callback: None),
            SimpleNamespace(),
        )

        self.assertEqual(coordinator.update_interval.total_seconds(), 300)
        await coordinator.async_shutdown()
        await hass.async_stop()

    async def test_ha_loader_finds_manifest_config_flow_and_platforms(self):
        integration_root = Path(__file__).parents[1]
        hass = HomeAssistant(str(integration_root))
        hass.data["integrations"] = {}
        hass.data["preload_platforms"] = {}
        hass.data["components"] = {}
        hass.data["missing_platforms"] = set()
        integration = await async_get_integration(hass, "daybetter_services")

        self.assertEqual(integration.manifest["domain"], "daybetter_services")
        self.assertEqual(integration.manifest["version"], "2.0.0")
        self.assertTrue(integration.manifest["config_flow"])
        self.assertIsNotNone(integration.config_flow)
        self.assertTrue((integration_root / "custom_components/daybetter_services/translations/en.json").is_file())
        self.assertFalse((integration_root / "custom_components/daybetter_services/translations/strings.json").exists())
        for platform in ("light", "switch", "sensor"):
            self.assertTrue(callable(integration.get_platform(platform).async_setup_entry))
        await hass.async_stop()

    async def test_poll_returns_reconciled_snapshot(self):
        snapshot = {"devices": [{"deviceId": "one", "deviceState": 1}], "pids": {}}
        fake = SimpleNamespace(api=SimpleNamespace(fetch_snapshot=AsyncMock(return_value=snapshot)))

        self.assertIs(await DayBetterCoordinator._async_update_data(fake), snapshot)

    async def test_auth_expiry_requests_home_assistant_reauthentication(self):
        fake = SimpleNamespace(api=SimpleNamespace(
            fetch_snapshot=AsyncMock(side_effect=DayBetterAuthenticationError("auth"))
        ))

        with self.assertRaises(ConfigEntryAuthFailed):
            await DayBetterCoordinator._async_update_data(fake)

    async def test_transient_poll_error_marks_update_failed(self):
        fake = SimpleNamespace(api=SimpleNamespace(
            fetch_snapshot=AsyncMock(side_effect=DayBetterApiError("network"))
        ))

        with self.assertRaises(UpdateFailed):
            await DayBetterCoordinator._async_update_data(fake)

    async def test_rate_limit_sets_a_retry_delay(self):
        fake = SimpleNamespace(api=SimpleNamespace(
            fetch_snapshot=AsyncMock(side_effect=DayBetterRateLimitError("429", 3.0))
        ))

        with self.assertRaises(UpdateFailed) as caught:
            await DayBetterCoordinator._async_update_data(fake)

        self.assertEqual(caught.exception.retry_after, 3.0)

    def test_poll_interval_is_five_minutes(self):
        self.assertEqual(UPDATE_INTERVAL_MINUTES, 5)


if __name__ == "__main__":
    unittest.main()
