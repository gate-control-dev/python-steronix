# Changelog

## 0.1.0 (unreleased)

- First version, for the integrations API 1.1.0 (`integrations-v1.1.0`):
  `GET /token`, `GET /device` with long polling, `POST /relays/{relay}/open`.
- `DeviceWatcher`: long polling with plain polling as the fallback.
- One error class per answer; every 429 alike, with or without a body.
- HTTPS-only base URLs; redirects are never followed.
