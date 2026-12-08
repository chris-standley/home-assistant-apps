# Weather Station Relay

This app is the "forwarding HTTP server" half of a
[Cloud Weather Proxy](https://github.com/lhw/cloudweatherproxy) setup. Your
weather station keeps uploading as it always has; local DNS sends those
uploads to Home Assistant instead of the internet, and this app passes them to
the integration.

```
station ──HTTP──▶ rtupdate.wunderground.com (local DNS → HA host)
                  └─ this app, port 80
                     └─ /wunderground/… + access token ──▶ Home Assistant
```

It only works with stations that upload over **HTTP**. A station that uses
HTTPS and checks certificates can't be redirected this way.

## Setup

1. **Install the integration.** Install **Cloud Weather Proxy** from the
   Marketplace (HACS), restart, then add it under **Settings → Devices &
   services**. Leave its "Proxy …" options off to keep the data local, or turn
   them on to pass uploads on to the real service too.
2. **Free port 80.** Nothing else on the Home Assistant host may use port 80.
   Stop or remove any app that does (for example Nginx Proxy Manager).
3. **Get the webhook ID.** If your Cloud Weather Proxy version has webhook
   paths, open the integration's **Reconfigure** form: the long ID in the paths
   shown there (`/api/cloudweatherproxy/<webhook ID>/…`) is all the relay
   needs, and no access token is involved.

   With an older version, create a long-lived access token instead: profile →
   **Security** → **Long-lived access tokens**. A token can do anything its user
   can, so make it as a dedicated non-admin user with **Can only log in from
   the local network** turned on, not as yourself.
4. **Configure and start this app.** Paste the ID into **Webhook ID** (or the
   token into **Access token**), set **Home Assistant URL** (see below), save,
   and start the app.
5. **Point the station's hostname at Home Assistant.** In your router or DNS
   server, add local DNS records pointing at your Home Assistant host's IP:
   - Weather Underground: `rtupdate.wunderground.com` and
     `weatherstation.wunderground.com`
   - Weathercloud: `api.weathercloud.net`

   On UniFi this is a DNS record under the gateway's settings; Pi-hole and
   AdGuard Home call it a local DNS record or DNS rewrite. These records apply
   to every device using that DNS server, which only matters if you browse
   those sites.
6. **Restart the station** (or wait for its DNS cache to expire). New sensors
   appear under the Cloud Weather Proxy integration after its first upload.

## Options

| Option | What it does |
| --- | --- |
| **Home Assistant URL** | Where uploads go. `http://homeassistant:8123` suits a standard install. If Home Assistant serves HTTPS itself, use the hostname and port on its certificate, e.g. `https://homeassistant.example.com:8443`. |
| **Webhook ID** | The ID from the integration's webhook paths. When set, uploads go to those paths and need no access token. |
| **Access token** | Only used when **Webhook ID** is empty: a long-lived access token, which the integration's original paths require. |
| **Check Home Assistant's certificate** | Leave on unless you must use an address the certificate doesn't cover, such as an IP address. |
| **Log uploads** | Write each upload to the app log. Weather Underground puts the station password in the address, so only turn this on while troubleshooting. |

## Troubleshooting

- **No sensors appear:** turn on **Log uploads** and watch the app log. No
  lines means the station isn't reaching the relay: check the DNS record and
  restart the station. Lines with errors mean Home Assistant refused the
  upload: check the URL and token.
- **The app won't start:** something else is using port 80, or the token or URL
  is empty (the log says which).
- **401 from Home Assistant:** the token is wrong or was deleted.
- **404 from Home Assistant with a webhook ID:** the ID doesn't match (it
  changes if you create new webhook paths), or Home Assistant sees the relay's
  requests as coming from outside your network.
- **TLS errors:** the URL's hostname doesn't match Home Assistant's certificate,
  or the certificate has expired.

## Updating

The Caddy image is **pinned by digest** and tracked by a scheduled GitHub
Action. When a new Caddy release is published, the Action re-pins the digest,
bumps the app version and links the release notes in the changelog, so Home
Assistant offers an **Update**.

## Support

- Cloud Weather Proxy integration: https://github.com/lhw/cloudweatherproxy
- Caddy: https://caddyserver.com/docs/
