"""Entity state and control tests against the real HA entity APIs."""
from __future__ import annotations

import unittest
from unittest.mock import AsyncMock

from homeassistant.components.light import ColorMode

from custom_components.daybetter_services.api import DayBetterApiError
from custom_components.daybetter_services.coordinator import DayBetterCoordinator

from custom_components.daybetter_services.light import DayBetterLight
from custom_components.daybetter_services.sensor import DayBetterSensor
from custom_components.daybetter_services.switch import DayBetterSwitch


class FakeCoordinator:
    def __init__(self, device):
        self.data = {"devices": [device], "pids": {}}
        self.last_update_success = True
        self.api = AsyncMock()
        self.async_request_refresh = AsyncMock()

    async def async_control_device(self, device_name, action, **kwargs):
        await DayBetterCoordinator.async_control_device(self, device_name, action, **kwargs)

    def async_add_listener(self, *args, **kwargs):
        return lambda: None


class EntityTests(unittest.IsolatedAsyncioTestCase):
    async def test_sensor_reads_late_values_from_a_new_coordinator_snapshot(self):
        initial = {
            "deviceId": "sensor-id", "deviceMoldPid": "sensor-pid", "temp": 201,
        }
        coordinator = FakeCoordinator(initial)
        sensor = DayBetterSensor(coordinator, "sensor-id", initial, "temperature")

        self.assertEqual(sensor.native_value, 20.1)
        coordinator.data = {"devices": [{
            "deviceId": "sensor-id", "deviceMoldPid": "sensor-pid", "temp": 234,
        }], "pids": {}}

        self.assertEqual(sensor.native_value, 23.4)

    async def test_light_control_does_not_claim_a_state_before_poll_confirmation(self):
        coordinator = FakeCoordinator({
            "deviceId": "lamp-id", "deviceName": "lamp-name", "deviceState": 0,
            "deviceFeatures": [2],
        })
        light = DayBetterLight(coordinator, coordinator.data["devices"][0])

        self.assertFalse(light.is_on)
        await light.async_turn_on(brightness=128)

        coordinator.api.control_device.assert_awaited_once_with(
            "lamp-name", True, brightness=128, hs_color=None, color_temp_kelvin=None
        )
        self.assertEqual(coordinator.async_request_refresh.await_count, 1)
        self.assertFalse(light.is_on)
        coordinator.data["devices"][0]["deviceState"] = 1
        self.assertTrue(light.is_on)

    async def test_light_reconciles_after_failed_control_command(self):
        coordinator = FakeCoordinator({
            "deviceId": "lamp-id", "deviceName": "lamp-name",
            "deviceState": 0, "deviceFeatures": [2],
        })
        coordinator.api.control_device.side_effect = DayBetterApiError("setting update failed")
        coordinator.async_request_refresh.side_effect = RuntimeError("poll unavailable")
        light = DayBetterLight(coordinator, coordinator.data["devices"][0])

        with self.assertRaises(DayBetterApiError) as caught:
            await light.async_turn_on(brightness=128)

        self.assertEqual(str(caught.exception), "setting update failed")
        self.assertEqual(coordinator.async_request_refresh.await_count, 1)

    async def test_dual_mode_light_tracks_only_unambiguous_polled_color_mode(self):
        coordinator = FakeCoordinator({
            "deviceId": "lamp-id", "deviceName": "lamp-name", "deviceState": 1,
            "deviceFeatures": [2, 3, 4], "brightness": 150,
            "hue": 210, "saturation": 0.75,
        })
        light = DayBetterLight(coordinator, coordinator.data["devices"][0])

        self.assertEqual(light.color_mode, ColorMode.HS)
        self.assertEqual(light.hs_color, (210.0, 75.0))
        self.assertIsNone(light.color_temp_kelvin)

        await light.async_turn_on(color_temp_kelvin=4_000)

        # A successful request alone is not treated as the current device state.
        self.assertEqual(light.color_mode, ColorMode.HS)
        coordinator.data = {"devices": [{
            "deviceId": "lamp-id", "deviceName": "lamp-name", "deviceState": 1,
            "deviceFeatures": [2, 3, 4], "brightness": 150, "kelvin": 4_000,
        }], "pids": {}}
        self.assertEqual(light.color_mode, ColorMode.COLOR_TEMP)
        self.assertEqual(light.color_temp_kelvin, 4_000)
        self.assertIsNone(light.hs_color)

        # External changes are reflected when the next coordinator snapshot
        # reports a uniquely identifiable active color representation.
        coordinator.data["devices"][0].update({"hue": 35, "saturation": 0.4})
        coordinator.data["devices"][0].pop("kelvin")
        self.assertEqual(light.color_mode, ColorMode.HS)

    async def test_dual_mode_light_starts_unknown_without_unambiguous_status(self):
        coordinator = FakeCoordinator({
            "deviceId": "lamp-id", "deviceName": "lamp-name", "deviceState": 1,
            "deviceFeatures": [2, 3, 4], "brightness": 150,
        })
        light = DayBetterLight(coordinator, coordinator.data["devices"][0])

        self.assertEqual(light.color_mode, ColorMode.UNKNOWN)
        self.assertEqual(light.state_attributes["color_mode"], ColorMode.UNKNOWN)

        # An ambiguous snapshot cannot invent the mode for a newly created entity.
        coordinator.data["devices"][0].update({
            "hue": 210, "saturation": 0.75, "kelvin": 4_000,
        })
        self.assertEqual(light.color_mode, ColorMode.UNKNOWN)

        # It becomes known only after a later poll carries one valid mode.
        coordinator.data["devices"][0].pop("hue")
        coordinator.data["devices"][0].pop("saturation")
        self.assertEqual(light.color_mode, ColorMode.COLOR_TEMP)

    async def test_switch_state_is_read_from_coordinator_snapshot(self):
        device = {"deviceId": "switch-id", "deviceName": "switch-name", "deviceState": 0}
        coordinator = FakeCoordinator(device)
        switch = DayBetterSwitch(coordinator, device)

        await switch.async_turn_on()

        coordinator.api.control_device.assert_awaited_once_with("switch-name", True)
        self.assertEqual(coordinator.async_request_refresh.await_count, 1)
        self.assertFalse(switch.is_on)
        coordinator.data["devices"][0]["deviceState"] = 1
        self.assertTrue(switch.is_on)


    async def test_switch_reconciles_after_failed_control_command(self):
        device = {"deviceId": "switch-id", "deviceName": "switch-name", "deviceState": 0}
        coordinator = FakeCoordinator(device)
        coordinator.api.control_device.side_effect = DayBetterApiError("switch request failed")
        switch = DayBetterSwitch(coordinator, device)

        with self.assertRaises(DayBetterApiError):
            await switch.async_turn_on()

        self.assertEqual(coordinator.async_request_refresh.await_count, 1)

    async def test_switch_off_reconciles_after_failed_control_command(self):
        device = {"deviceId": "switch-id", "deviceName": "switch-name", "deviceState": 1}
        coordinator = FakeCoordinator(device)
        coordinator.api.control_device.side_effect = DayBetterApiError("switch off request failed")
        switch = DayBetterSwitch(coordinator, device)

        with self.assertRaises(DayBetterApiError):
            await switch.async_turn_off()

        self.assertEqual(coordinator.async_request_refresh.await_count, 1)


if __name__ == "__main__":
    unittest.main()
