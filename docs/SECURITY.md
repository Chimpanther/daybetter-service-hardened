# Security

The client only calls `https://a.dbiot.org/daybetter/hass/api/v1.0/hass/{integrate,devices,pids,status,control}`. The older `cloud.v2.dbiot.link` login and discovery code is not used. Redirects are treated as errors, and TLS certificate checks stay on.

The app credential lives in a normal Home Assistant config entry. The bearer token stays in memory and is fetched again on startup. It shouldn't show up in logs, diagnostics, entity attributes or exception text. HTTP 401/403 and a failed login will trigger Home Assistant reauthentication.

## Retries and state

The integration polls about every five minutes through Home Assistant's `DataUpdateCoordinator`. Read-only calls time out after 15 seconds and retry at most twice. Backoff and HTTP 429 `Retry-After` waits are capped at 60 seconds. Light and switch commands are not retried, since a timeout might mean the device already changed.

Entities use the last confirmed poll. They don't assume a command worked. After a command, there's one extra poll, including when the command failed partway through.

Devices are matched by DayBetter PIDs and stable IDs. Ambiguous status rows are ignored. For lights that support both HS and Kelvin, the mode only changes when a poll shows exactly one of them.

## Updates and license

This repo starts from upstream `v1.1.6` (`4225e44`). Upstream history is kept. I review upstream changes before taking them in.

The upstream README says MIT and points at a `LICENSE` file, but that file isn't in the `v1.1.6` tag. I didn't add a license file here. See [UPSTREAM-LICENSE-NOTE.md](../UPSTREAM-LICENSE-NOTE.md).

## Reporting issues

Please don't attach config entries, request headers, API responses, tokens or screenshots of credentials. A timestamp, the endpoint name, the HTTP status and the entity id is usually enough.
