# Paperless-ngx — Home Assistant App

Run [Paperless-ngx](https://docs.paperless-ngx.com/) — scan, OCR, index and
archive your documents — as a Home Assistant app, wrapping the **official**
`ghcr.io/paperless-ngx/paperless-ngx` image.

- **Web UI:** Home Assistant ingress (sidebar / Open Web UI); port `8000` on the LAN for the API
- **Data:** the app's own `/data` folder (database, documents, search index) —
  included in Home Assistant backups
- **Drop folder:** `share/paperless/consume` (scanners, the Samba app)
- **Redis:** runs inside the same container, on localhost only — no second app
- **Updates:** the image digest is tracked automatically; each new upstream
  release shows up as an app update with its version and release notes link

See [DOCS.md](DOCS.md) for setup and options.

> **Unofficial:** this is a community app and is **not affiliated with,
> endorsed by, or supported by the Paperless-ngx project**. It wraps the
> official, unmodified image. See [../DISCLAIMER.md](../DISCLAIMER.md).
