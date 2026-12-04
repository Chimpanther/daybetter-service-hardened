# DayBetter Services Hardened

A hardened fork of the [DayBetter Home Assistant integration](https://github.com/THDayBetter/daybetter_service), based on upstream `v1.1.6` (`4225e44`).

The Home Assistant domain is still `daybetter_services`, so existing entity IDs should stay the same. One DayBetter account per Home Assistant instance.

## What changed

- Requests only go to fixed HTTPS endpoints on `a.dbiot.org`. TLS checks stay on, and redirects are rejected.
- The API credential from the DayBetter app is stored in the Home Assistant config entry. The access token is kept in memory and is not written to disk or logs.
- Polls have timeouts and a couple of retries. Commands that change device state are not retried.
- Responses are checked before use. Error messages don't include credentials or raw API bodies.

See [docs/SECURITY.md](docs/SECURITY.md) for a bit more detail, and [UPSTREAM-LICENSE-NOTE.md](UPSTREAM-LICENSE-NOTE.md) about the upstream license.

## Install

1. Copy `custom_components/daybetter_services` into your Home Assistant `custom_components` folder.
2. Restart Home Assistant and add **DayBetter Services Hardened** under Settings → Devices & services.
3. Paste the Home Assistant API credential from the DayBetter app. Don't put it in YAML or commit it.

You can add this repo as a custom HACS repository if you want. I usually just copy the folder so I know exactly which commit is installed.

## Tests

The tests expect Home Assistant 2026.11.3. The simplest way is to run them in the official image:

```bash
docker run --rm --network none --read-only --tmpfs /tmp \
  -v "$PWD:/src:ro" -w /src \
  ghcr.io/home-assistant/home-assistant@sha256:313029fcb3acece69f9f3294eb1344c8e1ade8ab93d3b42b03e368994da1b587 \
  python -m unittest discover -s tests -v
```

## Updates

I review upstream changes and run the tests before I update my install. Nothing is pulled in automatically.
