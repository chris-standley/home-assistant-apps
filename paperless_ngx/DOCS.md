# Paperless-ngx

[Paperless-ngx](https://docs.paperless-ngx.com/) turns paper and PDFs into a
searchable archive: it OCRs everything, tags and files it, and can read
documents from a drop folder or an email inbox.

This app wraps the **official** `ghcr.io/paperless-ngx/paperless-ngx` image.
Paperless needs Redis as a task queue; rather than a second app, Redis runs in
the same container as one more service, listening on localhost only.

## Installation

1. Add this repository to Home Assistant (**Settings → Apps → App Store →
   ⋮ → Repositories**):

   ```
   https://github.com/chris-standley/home-assistant-apps
   ```

2. Install **Paperless-ngx**. The first build pulls a large image and adds
   Redis, so it takes several minutes.
3. In **Configuration**, set **Admin username** and **Admin password**, then
   start the app. The first start runs database migrations — give it a minute
   or two.
4. Click **Open Web UI** (or turn on **Show in sidebar**) and log in. Then clear **Admin password**
   from the options (the account stays) and change the password in Paperless if
   you like.

## Getting documents in

- **Drop folder:** anything put in `share/paperless/consume` is imported and
  then removed from the folder. With the Samba app that's
  `\\<ha-host>\share\paperless\consume`. Turn on **Consume subfolders as tags**
  to have `consume/Warranty/receipt.pdf` tagged *Warranty*.
- **Upload:** drag files onto the Paperless web page.
- **Email:** Paperless can fetch attachments from a mailbox (**Mail** in the
  sidebar). Use an app-specific password.
- **API:** `/api/` with a token from your Paperless profile — useful for an
  assistant that files receipts and manuals automatically.

## Options

| Option | What it does |
| --- | --- |
| **Public URL** | Only if you also publish port 8000 through your own reverse proxy or tunnel, e.g. `https://paperless.example.com`, so logins pass the CSRF check there. Not needed for ingress. |
| **OCR language(s)** | Tesseract codes joined with `+`, e.g. `eng` or `eng+deu`. |
| **Admin username / password / email** | Creates the admin on start if it doesn't exist yet. Clear the password afterwards. |
| **Filename format** | How stored files are named, e.g. `{{ created_year }}/{{ correspondent }}/{{ title }}`. |
| **Poll the consume folder** | Check every 60 s instead of watching for changes. |
| **Consume subfolders as tags** | Import from subfolders and tag by folder name. |
| **Extra settings** | Any other [setting](https://docs.paperless-ngx.com/configuration/), one per line as `PAPERLESS_NAME=value`. |

The secret key is generated on first start and kept in the app's data, and the
time zone follows Home Assistant's.

## Access

- **Ingress (recommended):** **Open Web UI** on the app page, or the
  **Paperless** sidebar entry once **Show in sidebar** is on. It opens inside
  Home Assistant, so it works wherever Home Assistant does — at home, through
  your remote access, and in the companion app. You still log in to Paperless
  itself.
- **Direct:** `http://<your-ha-ip>:8000` on the LAN, for the REST API (e.g. an
  assistant filing documents), the Paperless mobile apps and scanners. If you
  don't need it, remove the port in the app's **Network** settings.

Under the hood Paperless runs under this app's ingress path, and a small nginx
in the container serves both ways in. On the direct port it accepts addresses
with or without that path, and it never passes on Home Assistant user headers
from outside.

## Storage and backups

| What | Where |
| --- | --- |
| Database (SQLite), search index, classifier | `/data/paperless/data` |
| Documents (originals, archived PDFs, thumbnails) | `/data/paperless/media` |
| Secret key | `/data/secret_key` |
| Drop folder | `/share/paperless/consume` |

`/data` is the app's private folder and is included in Home Assistant backups,
so your documents go wherever your backups go.

## Updating

The image is **pinned by digest** and tracked by a scheduled GitHub Action.
When upstream publishes a new release, the Action re-pins the digest, bumps the
app version and writes the upstream version and release-notes link into the
changelog, so Home Assistant offers an **Update**. Paperless runs any database
migrations itself when the new version starts. Read the release notes before a
major version.

## Support

- Paperless-ngx docs: https://docs.paperless-ngx.com/
- Source and releases: https://github.com/paperless-ngx/paperless-ngx
