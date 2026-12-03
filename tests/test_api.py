"""Regression tests for the DayBetter API security and command contract."""
from __future__ import annotations

import unittest
import asyncio
from unittest.mock import AsyncMock, patch

from custom_components.daybetter_services.api import (
    API_BASE_URL,
    DayBetterApi,
    DayBetterApiError,
    DayBetterAuthenticationError,
    merge_devices_and_status,
    _status_rows,
)


TOKEN = "test-token-must-never-appear-in-errors"


class FakeResponse:
    def __init__(self, status: int, body=None, headers=None):
        self.status = status
        self.body = body
        self.headers = headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self):
        if isinstance(self.body, Exception):
            raise self.body
        return self.body


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class DayBetterApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_auth_uses_only_the_fixed_https_origin_without_redirects(self):
        session = FakeSession([FakeResponse(200, {"code": 1, "data": {"hassCodeToken": TOKEN}})])
        api = DayBetterApi(None, "device-credential", session=session)

        await api.async_authenticate()

        url, kwargs = session.calls[0]
        self.assertEqual(url, f"{API_BASE_URL}/integrate")
        self.assertTrue(url.startswith("https://a.dbiot.org/"))
        self.assertFalse(kwargs["allow_redirects"])
        self.assertNotIn("Authorization", kwargs["headers"])
        self.assertEqual(kwargs["json"], {"hassCode": "device-credential"})

    async def test_auth_rejects_malformed_or_fail_open_result_codes(self):
        for body in (
            {"data": {"hassCodeToken": TOKEN}},
            {"code": True, "data": {"hassCodeToken": TOKEN}},
            {"code": 0, "data": {"hassCodeToken": TOKEN}},
            {"code": 1, "data": {}},
        ):
            with self.subTest(body=body):
                api = DayBetterApi(None, "device-credential", session=FakeSession([FakeResponse(200, body)]))
                with self.assertRaises(DayBetterAuthenticationError):
                    await api.async_authenticate()

    async def test_redirect_is_rejected_and_not_followed(self):
        session = FakeSession([FakeResponse(302, {"message": TOKEN}, {"Location": "https://attacker.invalid/"})])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        with self.assertRaises(DayBetterApiError) as caught:
            await api.fetch_devices()

        self.assertEqual(len(session.calls), 1)
        self.assertNotIn(TOKEN, str(caught.exception))
        self.assertEqual(session.calls[0][0], f"{API_BASE_URL}/devices")

    async def test_auth_failure_does_not_include_credentials_or_server_body(self):
        session = FakeSession([FakeResponse(401, {"message": TOKEN})])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        with self.assertRaises(DayBetterAuthenticationError) as caught:
            await api.fetch_devices()

        self.assertNotIn(TOKEN, str(caught.exception))
        self.assertEqual(len(session.calls), 1)

    async def test_read_only_rate_limit_retries_with_a_bound(self):
        session = FakeSession([
            FakeResponse(429, {"code": 0}, {"Retry-After": "0"}),
            FakeResponse(200, {"code": 1, "data": []}),
        ])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        with patch("custom_components.daybetter_services.api.asyncio.sleep", new=AsyncMock()) as sleep:
            self.assertEqual(await api.fetch_devices(), [])

        self.assertEqual(len(session.calls), 2)
        sleep.assert_awaited_once()

    async def test_read_only_rate_limit_honors_retry_after_header(self):
        session = FakeSession([
            FakeResponse(429, {"code": 0}, {"Retry-After": "60"}),
            FakeResponse(200, {"code": 1, "data": []}),
        ])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        with patch("custom_components.daybetter_services.api.asyncio.sleep", new=AsyncMock()) as sleep:
            self.assertEqual(await api.fetch_devices(), [])

        self.assertEqual(len(session.calls), 2)
        sleep.assert_awaited_once_with(60.0)

    async def test_read_timeout_retries_but_remains_bounded(self):
        session = FakeSession([
            asyncio.TimeoutError(),
            FakeResponse(200, {"code": 1, "data": []}),
        ])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        with patch("custom_components.daybetter_services.api.asyncio.sleep", new=AsyncMock()) as sleep:
            self.assertEqual(await api.fetch_devices(), [])

        self.assertEqual(len(session.calls), 2)
        sleep.assert_awaited_once()

    async def test_malformed_json_and_payload_shapes_fail_closed(self):
        bad_json = DayBetterApi(None, "device-credential", session=FakeSession([
            FakeResponse(200, ValueError("body must not escape"))
        ]))
        bad_json._token = TOKEN
        with self.assertRaises(DayBetterApiError):
            await bad_json.fetch_devices()

        bad_shape = DayBetterApi(None, "device-credential", session=FakeSession([
            FakeResponse(200, {"code": 1, "data": {"devices": []}})
        ]))
        bad_shape._token = TOKEN
        with self.assertRaises(DayBetterApiError):
            await bad_shape.fetch_devices()

    async def test_mutating_command_is_not_retried(self):
        session = FakeSession([FakeResponse(503, {"message": TOKEN})])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        with self.assertRaises(DayBetterApiError):
            await api.control_device("lamp-1", True)

        self.assertEqual(len(session.calls), 1)

    async def test_compound_control_stops_after_partial_failure_without_retry(self):
        session = FakeSession([
            FakeResponse(200, {"code": 1, "data": {}}),
            FakeResponse(503, {"message": TOKEN}),
        ])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        with self.assertRaises(DayBetterApiError):
            await api.control_device("lamp-1", True, brightness=128)

        self.assertEqual(len(session.calls), 2)
        self.assertEqual(session.calls[0][1]["json"], {
            "deviceName": "lamp-1", "type": 1, "on": True,
        })
        self.assertEqual(session.calls[1][1]["json"], {
            "deviceName": "lamp-1", "type": 2, "brightness": 128,
        })

    async def test_brightness_turn_on_sends_explicit_on_before_level(self):
        session = FakeSession([
            FakeResponse(200, {"code": 1, "data": {}}),
            FakeResponse(200, {"code": 1, "data": {}}),
        ])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        await api.control_device("lamp-1", True, brightness=128)

        self.assertEqual([call[1]["json"] for call in session.calls], [
            {"deviceName": "lamp-1", "type": 1, "on": True},
            {"deviceName": "lamp-1", "type": 2, "brightness": 128},
        ])

    async def test_hs_color_turn_on_sends_power_then_color_and_brightness(self):
        session = FakeSession([
            FakeResponse(200, {"code": 1, "data": {}}),
            FakeResponse(200, {"code": 1, "data": {}}),
        ])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        await api.control_device("lamp-1", True, brightness=64, hs_color=(210.0, 75.0))

        self.assertEqual(session.calls[1][1]["json"], {
            "deviceName": "lamp-1", "type": 3, "hue": 210.0,
            "saturation": 0.75, "brightness": 64 / 255,
        })

    async def test_color_temperature_and_brightness_are_both_sent(self):
        session = FakeSession([FakeResponse(200, {"code": 1, "data": {}}) for _ in range(3)])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        await api.control_device("lamp-1", True, brightness=100, color_temp_kelvin=4000)

        self.assertEqual([call[1]["json"]["type"] for call in session.calls], [1, 2, 4])
        self.assertEqual(session.calls[-1][1]["json"]["kelvin"], 4000)

    async def test_kelvin_command_uses_kelvin_without_mired_conversion(self):
        session = FakeSession([
            FakeResponse(200, {"code": 1, "data": {}}),
            FakeResponse(200, {"code": 1, "data": {}}),
        ])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        await api.control_device("lamp-1", True, color_temp_kelvin=4000)

        self.assertEqual(session.calls[1][1]["json"], {
            "deviceName": "lamp-1", "type": 4, "kelvin": 4000,
        })

    async def test_api_error_code_must_be_the_integer_one(self):
        for code in (None, False, 0, "1", 2):
            with self.subTest(code=code):
                api = DayBetterApi(None, "device-credential", session=FakeSession([
                    FakeResponse(200, {"code": code, "data": []})
                ]))
                api._token = TOKEN
                with self.assertRaises(DayBetterApiError):
                    await api.fetch_devices()

    def test_status_rows_are_merged_only_with_exact_device_identity(self):
        devices = [
            {"deviceId": "id-1", "deviceName": "lamp-one"},
            {"deviceId": "id-2", "deviceName": "sensor-two", "deviceGroupName": "Living room"},
        ]
        statuses = [
            {"deviceId": "id-1", "deviceState": 1},
            {"deviceName": "unrelated", "temp": 213},
        ]

        merged = merge_devices_and_status(devices, statuses)

        self.assertEqual(merged[0]["deviceState"], 1)
        self.assertNotIn("temp", merged[1])
        self.assertEqual(merged[1]["deviceGroupName"], "Living room")

    def test_duplicate_names_are_not_used_to_merge_sensor_state(self):
        devices = [
            {"deviceId": "id-1", "deviceName": "shared-name"},
            {"deviceId": "id-2", "deviceName": "shared-name"},
        ]
        merged = merge_devices_and_status(devices, [{"deviceName": "shared-name", "temp": 215}])

        self.assertNotIn("temp", merged[0])
        self.assertNotIn("temp", merged[1])

    def test_conflicting_status_identifiers_cannot_fan_out_across_devices(self):
        devices = [
            {"deviceId": "id-1", "deviceName": "lamp-one"},
            {"deviceId": "id-2", "deviceName": "lamp-two"},
        ]
        statuses = [{
            "deviceId": "id-1", "deviceName": "lamp-two", "deviceState": 1,
            "brightness": 200,
        }]

        merged = merge_devices_and_status(devices, statuses)

        self.assertNotIn("deviceState", merged[0])
        self.assertNotIn("deviceState", merged[1])
        self.assertNotIn("brightness", merged[0])
        self.assertNotIn("brightness", merged[1])

    def test_status_mapping_key_is_not_assumed_without_device_context(self):
        devices = [{"deviceId": "id-1", "deviceName": "sensor-one"}]
        statuses = _status_rows({"unverified-label": {"temp": 215}})

        merged = merge_devices_and_status(devices, statuses)

        self.assertNotIn("temp", merged[0])

    async def test_status_mapping_key_matches_known_device_identity(self):
        session = FakeSession([
            FakeResponse(200, {"code": 1, "data": [
                {"deviceId": "id-1", "deviceName": "sensor-one"},
            ]}),
            FakeResponse(200, {"code": 1, "data": {"light": "", "switch": "", "sensor": "S1"}}),
            FakeResponse(200, {"code": 1, "data": {"id-1": {"temp": 215}}}),
        ])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        snapshot = await api.fetch_snapshot()

        self.assertEqual(snapshot["devices"][0]["deviceId"], "id-1")
        self.assertEqual(snapshot["devices"][0].get("temp"), 215)

    async def test_mapping_key_conflicting_with_explicit_device_identity_is_discarded(self):
        session = FakeSession([
            FakeResponse(200, {"code": 1, "data": [
                {"deviceId": "id-1", "deviceName": "sensor-one"},
                {"deviceId": "id-2", "deviceName": "sensor-two"},
            ]}),
            FakeResponse(200, {"code": 1, "data": {"light": "", "switch": "", "sensor": "S1"}}),
            FakeResponse(200, {"code": 1, "data": {
                "id-1": {"deviceId": "id-2", "temp": 999},
            }}),
        ])
        api = DayBetterApi(None, "device-credential", session=session)
        api._token = TOKEN

        snapshot = await api.fetch_snapshot()

        self.assertNotIn("temp", snapshot["devices"][0])
        self.assertNotIn("temp", snapshot["devices"][1])


if __name__ == "__main__":
    unittest.main()
