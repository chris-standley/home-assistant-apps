# Changelog

## 0.2.5 — 2026-12-22

- Updated to the latest upstream release: **v3.6.3** (tracks the `latest` tag).
  Release notes: https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.6.3
  Pinned digest: `sha256:51992fd0d2b070a52c55b389025ee13d80991f05828f3c07b360e15d6a58b517`


## 0.2.4 — 2026-12-17

- Updated to the latest upstream release: **v3.6.2** (tracks the `latest` tag).
  Release notes: https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.6.2
  Pinned digest: `sha256:c73251886e7a45378371a3995a8dd29868e2e0473b02caf8c1da40f24df52628`


## 0.2.3 — 2026-12-16

- Updated to the latest upstream release: **v3.6.1** (tracks the `latest` tag).
  Release notes: https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.6.1
  Pinned digest: `sha256:8e9c6b70613bedf4c5c9cfaf651a75707261c8d6e83f43efbe7e21bd207e6056`


## 0.2.2 — 2026-12-11

- Updated to the latest upstream release: **v3.6.0** (tracks the `latest` tag).
  Release notes: https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.6.0
  Pinned digest: `sha256:1b19c2776eac9188d3ce2dde9795ef97260c190ba8ad5abf77a3f8a74e2125d0`


## 0.2.1

- Fix "CSRF verification failed" when logging in or saving through ingress.
  Home Assistant's `Referrer-Policy: no-referrer` makes browsers send
  `Origin: null`; on the ingress port the real origin is now restored.

## 0.2.0

- **Home Assistant ingress.** Paperless now opens inside Home Assistant (sidebar
  panel and **Open Web UI**), so it works wherever you reach Home Assistant, with
  no extra port forwarding. Port `8000` keeps working on the LAN for the API,
  mobile apps and scanners.
- A small nginx in the container is the front door for both. Paperless itself
  now listens on localhost only.

## 0.1.1 — 2026-12-08

- Updated to the latest upstream release: **v3.5.1** (tracks the `latest` tag).
  Release notes: https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.5.1
  Pinned digest: `sha256:8508853b8a0f8394074260957d0be186c8c64f346973b24a7583de4580f306b9`


## 0.1.0

- Initial release. Paperless-ngx document management, wrapping the official
  `ghcr.io/paperless-ngx/paperless-ngx` image, with Redis running in the same
  container. SQLite database, documents and search index in the app's backed-up
  `/data` folder; drop folder at `share/paperless/consume`.
