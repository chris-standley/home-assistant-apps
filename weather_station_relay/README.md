# Weather Station Relay — Home Assistant App

Keep a personal weather station's readings local. Many stations can only upload
to Weather Underground or Weathercloud, over plain HTTP to a hostname they
can't change. With a local DNS record pointing that hostname at Home Assistant,
this app catches the uploads on port 80 and hands them to the
[Cloud Weather Proxy](https://github.com/lhw/cloudweatherproxy) integration,
which turns them into sensors.

- **Listens on:** port `80` (LAN), any hostname
- **Forwards to:** Home Assistant, adding your access token
- **Built on:** the official `caddy:2-alpine` image, pinned by digest and
  updated automatically

See [DOCS.md](DOCS.md) for setup.

> **Unofficial:** this is a community app and is **not affiliated with,
> endorsed by, or supported by the Caddy project**, Weather Underground,
> Weathercloud or the Cloud Weather Proxy integration. It wraps the official,
> unmodified Caddy image. See [../DISCLAIMER.md](../DISCLAIMER.md).
