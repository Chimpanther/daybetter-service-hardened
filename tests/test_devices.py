"""Device classification and sensor parsing tests."""
from __future__ import annotations

import unittest

from custom_components.daybetter_services.devices import (
    platform_devices,
    sensor_value,
    stable_device_id,
)
from custom_components.daybetter_services.sensor import convert_sensor_value


class DeviceTests(unittest.TestCase):
    def test_pid_classification_excludes_sensor_overlap_and_ambiguous_ids(self):
        snapshot = {
            "pids": {"light": "L1,S1", "sensor": "S1", "switch": ["SW1"]},
            "devices": [
                {"deviceId": "lamp-1", "deviceName": "lamp-one", "deviceMoldPid": "L1"},
                {"deviceId": "sensor-1", "deviceName": "sensor-name", "deviceMoldPid": "S1"},
                {"deviceId": "switch-1", "deviceName": "switch-name", "deviceMoldPid": "SW1"},
                {"deviceId": "same", "deviceName": "duplicate-one", "deviceMoldPid": "L1"},
                {"deviceId": "same", "deviceName": "duplicate-two", "deviceMoldPid": "L1"},
                {"deviceGroupName": "Living room", "deviceMoldPid": "L1"},
            ],
        }

        self.assertEqual([d["deviceId"] for d in platform_devices(snapshot, "light")], ["lamp-1"])
        self.assertEqual([d["deviceId"] for d in platform_devices(snapshot, "sensor")], ["sensor-1"])
        self.assertEqual([d["deviceId"] for d in platform_devices(snapshot, "switch")], ["switch-1"])
        self.assertIsNone(stable_device_id({"deviceGroupName": "Living room"}))

    def test_sensor_value_reads_only_the_selected_devices_merged_record(self):
        selected = {"deviceId": "sensor-1", "deviceGroupName": "Living", "temp": 21}
        unrelated = {"deviceId": "sensor-2", "temp": -10}
        self.assertEqual(sensor_value(selected, ("temp", "temperature")), 21)
        self.assertEqual(sensor_value(unrelated, ("temp", "temperature")), -10)
        self.assertIsNone(sensor_value({"deviceGroupName": "Living", "temp": 21}, ("temp",)))

    def test_sensor_values_are_scaled_and_range_checked(self):
        self.assertEqual(convert_sensor_value("temperature", 213), 21.3)
        self.assertEqual(convert_sensor_value("temperature", -45), -45)
        self.assertEqual(convert_sensor_value("humidity", 575), 57.5)
        self.assertEqual(convert_sensor_value("battery", 870), 87)
        self.assertIsNone(convert_sensor_value("humidity", 1010))
        self.assertIsNone(convert_sensor_value("temperature", "not numeric"))


if __name__ == "__main__":
    unittest.main()
