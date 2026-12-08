# Homebox — Home Assistant App

Run [Homebox](https://homebox.software/) — home inventory and organisation — as
a Home Assistant app, wrapping the **official** `ghcr.io/sysadminsmedia/homebox`
image (the actively maintained sysadminsmedia fork of the original project).

- **Web UI / API:** port `7745` (LAN)
- **Data:** the app's own `/data` folder (SQLite, photos, receipts, manuals) —
  included in Home Assistant backups
- **Updates:** the image digest is tracked automatically; each new upstream
  release shows up as an app update with its version and release notes link

See [DOCS.md](DOCS.md) for setup and options.

> **Unofficial:** this is a community app and is **not affiliated with,
> endorsed by, or supported by the Homebox project**. It wraps the official,
> unmodified image. See [../DISCLAIMER.md](../DISCLAIMER.md).
