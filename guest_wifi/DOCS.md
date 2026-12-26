# Guest WiFi

## Before you start

- UniFi Network 9.1 or later, with a guest WiFi network.
- Port 80 free on the Home Assistant host.
- The Mosquitto broker app and the MQTT integration, for the entities.

## 1. Set up the app

1. In UniFi Network, open **Integrations** (it may be under **Settings →
   Control Plane**) and create an API key.
2. On this app's **Configuration** tab, enter the console address, the API key
   and the phones to notify, e.g. `mobile_app_my_phone`.
3. Start the app. The log should say "Listening for approvals from Home
   Assistant" and show no UniFi errors.

## 2. Point UniFi at it

1. Go to **Clients → Hotspot → Landing Page**. Under authentication methods,
   turn off the current one, select **External Portal Server** and enter the IP
   address of Home Assistant.
2. In the same place, add that IP address to **Pre-Authorization Allowances**,
   or guests can't load the page.
3. If your firewall rules block guests from Home Assistant's network, allow the
   guest network to reach Home Assistant's IP address on **TCP port 80 only**.

To go back, reselect the previous authentication method.

## Entities

| Entity | Shows |
| --- | --- |
| `sensor.guest_wifi_guests` | How many guests are connected, with `names` and `guests` attributes |
| `sensor.guest_wifi_guest_names` | Their names, e.g. "Alice, Bob" |
| `binary_sensor.guest_wifi_guests_connected` | On while any guest is connected |
| `sensor.guest_wifi_pending_requests` | Requests waiting for an answer |

A dashboard card listing everyone (Markdown card):

```yaml
type: markdown
title: Guests
content: >-
  {% set guests = state_attr('sensor.guest_wifi_guests', 'guests') or [] %}
  {% for g in guests %}

  - **{{ g.name }}**{% if g.access_ends %}, until {{ as_timestamp(g.access_ends) | timestamp_custom('%a %H:%M') }}{% endif %}

  {% else %}No guests are connected.{% endfor %}
```

## Good to know

- A device is recognised by its WiFi (MAC) address. Phones can use a rotating
  private address, particularly on open networks. When it changes, that guest
  is asked for their name again; the same name joins the same guest.
- Every visit needs approval, and access ends when the chosen time runs out.
- Unanswered requests lapse after 30 minutes. A refused device can't ask again
  for 10 minutes.
- "Connected" means on the guest WiFi and approved. Someone stays on the list
  for 10 minutes (adjustable) after their device drops off.
- Names and device addresses are kept in the app's data and its backups until
  you select **Forget**.
