# Security and provenance

## Request boundaries

The client sends requests only to `https://a.dbiot.org/daybetter/hass/api/v1.0/hass/{integrate,devices,pids,status,control}`. The older `cloud.v2.dbiot.link` login and discovery modules from upstream are not used. A redirect is treated as an error; the HTTP library's certificate validation is left enabled.

The app credential is held by a native Home Assistant config entry. The exchanged bearer token is memory-only and is reacquired on startup. Neither value is included in logs, diagnostics, entity attributes or exception text. HTTP 401/403 responses and failed credential exchanges request Home Assistant reauthentication. The vendor's application-code semantics on HTTP 200 are undocumented, so those failures remain generic API errors until a real response contract is verified.

## Retry and state rules

The integration polls every five minutes through `DataUpdateCoordinator`. Safe polling calls have a 15 second timeout and at most two retries. Exponential backoff and HTTP 429 `Retry-After` waits are bounded to 60 seconds per retry. Light and switch mutations have no automatic retries because a timeout can leave the remote result uncertain.

Entities read state only from the coordinator snapshot. They do not optimistically claim that a command succeeded. Each command gets one immediate poll after success. Failed commands also trigger a poll to reconcile possible partial effects from earlier steps in a compound light command. Classification uses DayBetter PID groups; duplicate stable identifiers are excluded. A status row is merged only when every stable identifier it carries resolves uniquely to the same device; identityless and contradictory rows are discarded. For a dual-mode light, active HS/Kelvin mode changes only when the latest poll reports exactly one valid color representation. It starts as `unknown` when status omits both or returns both, then retains a previously observed mode through ambiguous polls because upstream does not document an active-mode field.

## Provenance and updates

The repository starts from upstream `v1.1.6` / `4225e44cf90e3ed3d494ee91110f3efafb7816d4`. PRs #4 and #7 were reviewed as proposals; neither is blindly cherry-picked. Upstream history and attribution are retained, and `upstream` remains a read-only source remote. The public fork is updated only with reviewed commits; no upstream update is installed automatically.

The fork and code are public under the user's explicit authorization. No release package is created by this project. The upstream README claims MIT but the referenced `LICENSE` file is missing at the reviewed tag. See [UPSTREAM-LICENSE-NOTE.md](../UPSTREAM-LICENSE-NOTE.md). No license was invented, and rights for any broader redistribution remain unresolved.

## Reporting

Do not attach raw Home Assistant config entries, request headers, API responses, tokens or credential screenshots to logs or issue reports. Report sanitized timestamps, endpoint names, HTTP status and entity identifiers only where needed.
