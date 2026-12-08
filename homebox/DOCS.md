# Homebox

[Homebox](https://homebox.software/) is a home inventory system: record what
you own, where it lives, what you paid, serial numbers, warranty dates, and
attach receipts, photos and manuals.

This app wraps the **official** `ghcr.io/sysadminsmedia/homebox` image. That's
the maintained fork — the original `hay-kot/homebox` was archived in 2024.

## Installation

1. Add this repository to Home Assistant (**Settings → Apps → App Store →
   ⋮ → Repositories**):

   ```
   https://github.com/chris-standley/home-assistant-apps
   ```

2. Install **Homebox** and start it.
3. Open `http://<your-ha-ip>:7745` (or **Open Web UI** on the app page).

## First-time setup

1. With **Allow sign-ups** on (the default), click **Register** and create your
   account. The first account owns the household ("group").
2. Turn **Allow sign-ups** off in the app's **Configuration** tab and restart
   the app. Add other people from Homebox with an invite link instead.
3. In Homebox, set your currency under **Profile → Group settings**.

## Options

| Option | What it does |
| --- | --- |
| **Allow sign-ups** | Anyone who can reach Homebox can create an account. Turn off once you've registered. |
| **Auto-number assets** | Give each new item the next asset ID. |
| **Largest upload (MB)** | Biggest single attachment (manual PDFs can be large). Default 50. |
| **Behind a reverse proxy** | Trust `X-Forwarded-*` headers. Turn on only if you reach Homebox through a proxy or tunnel. |
| **Log level** | How much goes in the app log. |

## Access

Homebox only serves from the root of a URL, so Home Assistant **ingress isn't
used**. On the LAN, use port `7745`. For access away from home, put it behind
your existing reverse proxy or tunnel (and turn on **Behind a reverse proxy**)
rather than opening the port to the internet.

## Storage and backups

Everything lives in the app's private `/data` folder — the SQLite database, all
attachments, and the secret used to hash API keys (generated on first start;
don't delete it, or existing API keys stop working). It's part of Home Assistant's backups, so it's in your nightly
and off-site backups automatically.

## API

Homebox has a REST API under `/api/v1`. Create
an API token in Homebox under **Profile** if you want another tool — such as an
assistant filing purchases from order emails — to add items.

## Updating

The image is **pinned by digest** and tracked by a scheduled GitHub Action.
When upstream publishes a new release, the Action re-pins the digest, bumps the
app version and writes the upstream version and release-notes link into the
changelog, so Home Assistant offers an **Update**.

## Support

- Homebox docs: https://homebox.software/en/
- Source and releases: https://github.com/sysadminsmedia/homebox
