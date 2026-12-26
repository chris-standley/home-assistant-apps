# Guest WiFi

## Before you start

- UniFi Network 9.1 or later, with a guest WiFi network.
- Port 80 free on the Home Assistant machine.
- The Mosquitto broker app and the MQTT integration, for the entities.

## 1. Set up the app

1. In UniFi Network, open **Integrations** (it may be under **Settings →
   Control Plane**) and create an API key. A key can do whatever the admin who
   made it can, so make it from a separate local admin that only manages Network.
   A view-only admin isn't enough, because the app has to let guests on.
2. On this app's **Configuration** tab, enter the console address, the API key
   and the phones to notify, e.g. `mobile_app_my_phone`.
3. Start the app. The log should say "Listening for approvals from Home
   Assistant" and show no UniFi errors.

## 2. Point UniFi at it

1. Go to **Clients → Hotspot → Landing Page**. Under authentication methods,
   turn off the current one, select **External Portal Server** and enter the IP
   address of Home Assistant.
2. Add two firewall policies, in this order: allow the guest network to reach Home
   Assistant's IP address on **TCP port 80**, then block it from everything else
   on that address.
3. If guests still can't load the page, add the address to **Pre-Authorization
   Allowances**. The block policy keeps the other ports closed.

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

## Children's devices

Guests can tick "This is a child's device", and you can approve any request with
child restrictions whether they ticked it or not. You can also add or remove
them later on the app's page. Restrictions go on before access does; if UniFi
won't apply them, the device isn't let on.

The app creates a content filter and up to four firewall policies in UniFi, all
named "Guest WiFi app: children's devices". They apply only to those devices:

- adult and harmful sites are blocked, with Safe Search on for Google, Bing and
  YouTube (UniFi's Family filter);
- other DNS services are blocked, including the well-known encrypted ones and
  Apple's Private Relay, so lookups have to go through that filter;
- the usual VPN ports, and UniFi's VPN and proxy category, are blocked.

This is a good barrier, not a perfect one. A VPN dressed up as ordinary web
traffic can get through, mobile data isn't covered, and a phone that changes its
private WiFi address appears as a new device, which needs approving again.

Don't rename the filter or policies. The app checks them every ten minutes and
puts back anything that has changed. If it can't for about five minutes, it
notifies your phones. The filter uses the same API as UniFi's own
pages, which Ubiquiti doesn't document, so an update could break it.

## How it's kept safe

People who haven't been approved can reach this app, so it runs as two
processes. The guests' page has no keys, runs as a user with no rights, and is
blocked by the kernel from opening connections or starting programs. It can only
ask the other process to look up a device or pass on a request, and that process
checks everything it's sent. The page limits how many connections and requests
each device can make. If it can't be locked down, the app won't start.

Turn on **Watchdog** for this app: if the guests' page stops, so does the app,
and the watchdog restarts it.

## Good to know

- The device type comes from the guest's browser, helped by the name the device
  gives UniFi. It's a hint, not proof. Some iPads describe themselves as Macs;
  if UniFi has no name for one, it's shown as "Mac or iPad".
- A device is recognised by its WiFi (MAC) address. Phones can use a rotating
  private address, particularly on open networks. When it changes, that guest
  is asked for their name again; the same name joins the same guest.
- Guests choose when access ends. Each day runs to midnight at the end of it, and
  days that would repeat today or tomorrow are left out. Change the list with
  **Durations to offer**.
- Every visit needs approval, and access ends when the chosen time runs out.
- Unanswered requests lapse after 30 minutes. A refused device can't ask again
  for 10 minutes.
- "Connected" means on the guest WiFi and approved. Someone stays on the list
  for 10 minutes (adjustable) after their device drops off.
- Names and device addresses are kept in the app's data and its backups until
  you select **Forget**.
