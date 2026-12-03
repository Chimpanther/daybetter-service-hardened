"""Setup/unload lifecycle tests for the Home Assistant integration."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.exceptions import ConfigEntryAuthFailed

from custom_components.daybetter_services import async_setup_entry, async_unload_entry
from custom_components.daybetter_services.api import DayBetterAuthenticationError
from custom_components.daybetter_services.const import CONF_API_CREDENTIAL, DOMAIN
from custom_components.daybetter_services import sensor as sensor_platform


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_setup_authenticates_then_starts_coordinator_and_platforms(self):
        api = SimpleNamespace(async_authenticate=AsyncMock())
        coordinator = SimpleNamespace(async_config_entry_first_refresh=AsyncMock())
        entries = SimpleNamespace(async_forward_entry_setups=AsyncMock())
        hass = SimpleNamespace(data={}, config_entries=entries)
        entry = SimpleNamespace(entry_id="entry-1", data={CONF_API_CREDENTIAL: "stored-in-ha"})

        with patch("custom_components.daybetter_services.DayBetterApi", return_value=api), patch(
            "custom_components.daybetter_services.DayBetterCoordinator", return_value=coordinator
        ):
            self.assertTrue(await async_setup_entry(hass, entry))

        api.async_authenticate.assert_awaited_once()
        coordinator.async_config_entry_first_refresh.assert_awaited_once()
        entries.async_forward_entry_setups.assert_awaited_once()
        self.assertIs(hass.data[DOMAIN]["entry-1"], coordinator)

    async def test_setup_maps_rejected_auth_to_native_reauth_signal(self):
        api = SimpleNamespace(async_authenticate=AsyncMock(side_effect=DayBetterAuthenticationError("rejected")))
        hass = SimpleNamespace(data={}, config_entries=SimpleNamespace())
        entry = SimpleNamespace(entry_id="entry-1", data={CONF_API_CREDENTIAL: "credential"})

        with patch("custom_components.daybetter_services.DayBetterApi", return_value=api):
            with self.assertRaises(ConfigEntryAuthFailed):
                await async_setup_entry(hass, entry)

    async def test_unload_stops_coordinator_and_removes_entry_state(self):
        coordinator = SimpleNamespace(async_shutdown=AsyncMock())
        entries = SimpleNamespace(async_unload_platforms=AsyncMock(return_value=True))
        hass = SimpleNamespace(data={DOMAIN: {"entry-1": coordinator}}, config_entries=entries)
        entry = SimpleNamespace(entry_id="entry-1")

        self.assertTrue(await async_unload_entry(hass, entry))

        entries.async_unload_platforms.assert_awaited_once()
        coordinator.async_shutdown.assert_awaited_once()
        self.assertNotIn(DOMAIN, hass.data)

    async def test_sensor_setup_registers_all_entities_when_values_arrive_later(self):
        coordinator = SimpleNamespace(data={
            "pids": {"sensor": "S1"},
            "devices": [{"deviceId": "sensor-1", "deviceMoldPid": "S1", "temp": 21.5}],
        })
        hass = SimpleNamespace(data={DOMAIN: {"entry-1": coordinator}})
        entry = SimpleNamespace(entry_id="entry-1")
        created = []

        def make_entity(coordinator, device_id, device, kind):
            return SimpleNamespace(kind=kind)

        with patch.object(sensor_platform, "DayBetterSensor", side_effect=make_entity):
            await sensor_platform.async_setup_entry(hass, entry, created.extend)

        self.assertEqual([entity.kind for entity in created], [
            "temperature", "humidity", "battery",
        ])


if __name__ == "__main__":
    unittest.main()
