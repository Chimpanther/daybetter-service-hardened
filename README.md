# DayBetter Services Hardened

Public GitHub fork with a hardened Home Assistant integration derived from [THDayBetter/daybetter_service](https://github.com/THDayBetter/daybetter_service). The starting point is upstream tag `v1.1.6` at commit `4225e44cf90e3ed3d494ee91110f3efafb7816d4`; upstream changes are reviewed manually and are never installed automatically.

The integration keeps the Home Assistant domain `daybetter_services` for entity compatibility. The custom component directory, manifest domain and HACS metadata use that same value.

One DayBetter account entry is supported per Home Assistant instance. Home Assistant's config-flow unique ID prevents duplicate entries and duplicated entity IDs.

## Security model

- Calls use fixed HTTPS endpoints on `a.dbiot.org`; TLS validation remains enabled and redirects are refused.
- The app-provided Home Assistant API credential is stored only in the Home Assistant config entry. The bearer token is held in memory and is not written to disk or logs.
- Read-only polls use explicit timeouts and bounded retries for network errors, HTTP 5xx and HTTP 429. Mutating control requests are never retried automatically.
- HTTP status, JSON envelope, integer result code, payload shape, device identifiers and sensor values are validated. Errors omit API bodies and credentials.
- Sensor data is joined to devices only by an unambiguous exact `deviceId` or `deviceName` match. Display and group names are not identity keys.

See [SECURITY.md](docs/SECURITY.md), [UPSTREAM-LICENSE-NOTE.md](UPSTREAM-LICENSE-NOTE.md) and [ROLLBACK.md](docs/ROLLBACK.md).

## Install on Home Assistant

HACS accepts only public GitHub repositories and can add compatible repositories as custom repositories. The Home Assistant deployment uses a manual installation so it can be pinned to the exact reviewed commit. No HACS update or automatic upstream sync is configured.

1. Record the full 40-character reviewed Git commit.
2. Copy `custom_components/daybetter_services` from that commit into Home Assistant's `custom_components` directory.
3. Restart Home Assistant, then add **DayBetter Services** under **Settings → Devices & services**.
4. Enter the Home Assistant API credential shown in the DayBetter app into the config flow. Do not place it in YAML, source control, issue reports or chat.

The deployment path, backup identifier and rollback evidence are kept in the private deployment checkpoint.

## Testing

Run the assertion-based suite inside the exact Home Assistant Core image tested on Citadel. The current verified image is `ghcr.io/home-assistant/home-assistant@sha256:313029fcb3acece69f9f3294eb1344c8e1ade8ab93d3b42b03e368994da1b587` (Core 2026.11.3). For a network-isolated, read-only run from the repository root:

```bash
docker run --rm --network none --read-only --tmpfs /tmp \
  -v "$PWD:/src:ro" -w /src \
  ghcr.io/home-assistant/home-assistant@sha256:313029fcb3acece69f9f3294eb1344c8e1ade8ab93d3b42b03e368994da1b587 \
  python -m unittest discover -s tests -v
```

The tests use Python's standard `unittest` plus dependencies already shipped in the pinned Home Assistant image. No extra test or runtime requirements are needed.

## Updates

Review upstream source and relevant PRs manually, run the full test and runtime checks, then update the fork with the reviewed commit. Install only that exact commit. There is no automatic upstream update mechanism.
