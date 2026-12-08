# Changelog

## 0.1.1 — 2026-12-08

- Updated to the latest upstream release: **v3.5.1** (tracks the `latest` tag).
  Release notes: https://github.com/paperless-ngx/paperless-ngx/releases/tag/v3.5.1
  Pinned digest: `sha256:8508853b8a0f8394074260957d0be186c8c64f346973b24a7583de4580f306b9`


## 0.1.0

- Initial release. Paperless-ngx document management, wrapping the official
  `ghcr.io/paperless-ngx/paperless-ngx` image, with Redis running in the same
  container. SQLite database, documents and search index in the app's backed-up
  `/data` folder; drop folder at `share/paperless/consume`.
