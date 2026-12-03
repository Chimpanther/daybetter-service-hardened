# Security and provenance

## Request boundaries

The client sends requests only to `https://a.dbiot.org/daybetter/hass/api/v1.0/hass/{integrate,devices,pids,status,control}`. The older `cloud.v2.dbiot.link` login and discovery modules from upstream are not used. A redirect is treated as an error; the HTTP library's certificate validation is left enabled.

The app credential is held by a native Home Assistant config entry. The exchanged bearer token is memory-only and is reacquired on startup. Neither value is included in logs, diagnostics, entity attributes or exception text. An authentication rejection requests Home Assistant reauthentication.

## Retry and state rules

The integration polls every five minutes through `DataUpdateCoordinator`. Safe polling calls have a 15 second timeout, at most two retries and a five second maximum wait per retry. Rate limits use a bounded `Retry-After` value. Light and switch mutations have no automatic retries because a timeout can leave the remote result uncertain.

Entities read state only from the coordinator snapshot. They do not optimistically claim that a command succeeded. A successful command requests an immediate poll. Classification uses DayBetter PID groups; duplicate stable identifiers are excluded. A status row is merged only when every stable identifier it carries resolves uniquely to the same device; identityless and contradictory rows are discarded. For a dual-mode light, active HS/Kelvin mode changes only when the latest poll reports exactly one valid color representation. It starts as `unknown` when status omits both or returns both, then retains a previously observed mode through ambiguous polls because upstream does not document an active-mode field.

## Provenance and updates

The fork starts from upstream `v1.1.6` / `4225e44cf90e3ed3d494ee91110f3efafb7816d4`. PRs #4 and #7 were reviewed as proposals; neither is blindly cherry-picked. Upstream history and attribution are retained, and `upstream` remains a read-only source remote. Updates are reviewed and installed by exact commit; no upstream update is installed automatically.

The upstream README claims MIT but the referenced `LICENSE` file is missing at the reviewed tag. See [UPSTREAM-LICENSE-NOTE.md](../UPSTREAM-LICENSE-NOTE.md). No license is asserted or supplied here on the upstream author's behalf; the licensing basis remains unresolved.

## Reporting

Do not attach raw Home Assistant config entries, request headers, API responses, tokens or credential screenshots to logs or issue reports. Report sanitized timestamps, endpoint names, HTTP status and entity identifiers only where needed.
