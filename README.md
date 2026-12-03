# DayBetter Services Hardened

Private Home Assistant integration derived from [THDayBetter/daybetter_service](https://github.com/THDayBetter/daybetter_service). The starting point is upstream tag `v1.1.6` at commit `4225e44cf90e3ed3d494ee91110f3efafb7816d4`; upstream changes are reviewed manually and are never installed automatically.

The integration keeps the Home Assistant domain `daybetter_services` for entity compatibility. The custom component directory, manifest domain and HACS metadata use that same value.

One DayBetter account entry is supported per Home Assistant instance. Home Assistant's config-flow unique ID prevents duplicate entries and duplicated entity IDs.

## Security model

- Calls use fixed HTTPS endpoints on `a.dbiot.org`; TLS validation remains enabled and redirects are refused.
- The app-provided Home Assistant API credential is stored only in the Home Assistant config entry. The bearer token is held in memory and is not written to disk or logs.
- Read-only polls use explicit timeouts and bounded retries for network errors, HTTP 5xx and HTTP 429. Mutating control requests are never retried automatically.
- HTTP status, JSON envelope, integer result code, payload shape, device identifiers and sensor values are validated. Errors omit API bodies and credentials.
- Sensor data is joined to devices only by an unambiguous exact `deviceId` or `deviceName` match. Display and group names are not identity keys.

See [SECURITY.md](docs/SECURITY.md), [UPSTREAM-LICENSE-NOTE.md](UPSTREAM-LICENSE-NOTE.md) and [ROLLBACK.md](docs/ROLLBACK.md).

## Install on private Home Assistant

HACS cannot install a private GitHub repository; its documentation states that private repositories are unsupported. Use the manual method below from a reviewed commit instead. The `hacs.json` file is retained for consistent metadata but does not make this private repository installable through HACS. See [HACS private repository support](https://hacs.dev/docs/faq/private_repositories/).

1. Check out the exact reviewed commit in the private repository.
2. Copy `custom_components/daybetter_services` into Home Assistant's `/config/custom_components/`.
3. Restart Home Assistant, then add **DayBetter Services** under **Settings → Devices & services**.
4. Enter the Home Assistant API credential shown in the DayBetter app into the config flow. Do not place it in YAML, source control, issue reports or chat.

For this Citadel deployment the active `/config` bind mount is `/mnt/fast/appdata/homeassistant`. Installation and rollback are recorded in the Mission Control checkpoint.

## Testing

Run the assertion-based suite in an isolated environment using the same Home Assistant release as the target with `python -m unittest discover -s tests -v`. The integration itself has no third-party runtime requirements.

## Updates

Review the upstream source and relevant PRs manually, run the full test and runtime checks, then make a private commit. Install only that exact reviewed commit. There is no auto-update mechanism.
