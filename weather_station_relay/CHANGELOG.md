# Changelog

## 0.2.0

- New **Webhook ID** option. With a Cloud Weather Proxy version that has
  webhook paths, the relay sends uploads there and no access token is needed.
  The access token is now only used when the webhook ID is empty.

## 0.1.1 — 2026-12-08

- Updated to the latest upstream release: **v2.11.9** (tracks the `2-alpine` tag).
  Release notes: https://github.com/caddyserver/caddy/releases/tag/v2.11.9
  Pinned digest: `sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0`


## 0.1.0

- Initial release. A small relay, wrapping the official `caddy:2-alpine`
  image, that takes a weather station's Weather Underground or Weathercloud
  uploads on port 80 and forwards them, with an access token, to the Cloud
  Weather Proxy integration.
