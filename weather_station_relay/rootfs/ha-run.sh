#!/bin/sh
# Write a Caddyfile from the Home Assistant app options (/data/options.json),
# then hand over to the upstream caddy binary unchanged.
#
# The relay listens on port 80 for the uploads a weather station sends to
# Weather Underground or Weathercloud (local DNS points those hostnames here),
# moves them under the Cloud Weather Proxy integration's paths, adds the Home
# Assistant access token and forwards them to Home Assistant.
#
# The upstream image is Alpine with busybox only (no jq), and the options are
# flat booleans/strings written by the Supervisor, so a small sed is enough.
set -eu

OPTIONS=/data/options.json
CADDYFILE=/tmp/Caddyfile

opt() {
  # Prints the value of a top-level key, without quotes; empty if missing.
  [ -f "$OPTIONS" ] || return 0
  tr -d '\n' < "$OPTIONS" \
    | sed -n -E "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"?([^\",}]*)\"?.*/\1/p"
}

HA_URL="$(opt ha_url)"
HA_URL="${HA_URL%/}"
HA_TOKEN="$(opt ha_token)"
VERIFY_TLS="$(opt verify_tls)"
LOG_REQUESTS="$(opt log_requests)"

if [ -z "$HA_URL" ] || [ "$HA_URL" = "null" ]; then
  echo "[weather-relay] Set 'Home Assistant URL' in the app's Configuration tab." >&2
  exit 1
fi
if [ -z "$HA_TOKEN" ] || [ "$HA_TOKEN" = "null" ]; then
  echo "[weather-relay] Set 'Access token' in the app's Configuration tab" \
       "(a long-lived access token from your Home Assistant profile)." >&2
  exit 1
fi

# The token reaches Caddy as an environment variable and is read at request
# time ({env.HA_TOKEN}), so it is never written into the Caddyfile.
export HA_TOKEN

TRANSPORT=""
case "$HA_URL" in
  https://*)
    if [ "$VERIFY_TLS" = "false" ]; then
      TRANSPORT="transport http {
				tls_insecure_skip_verify
			}"
      echo "[weather-relay] Not checking Home Assistant's TLS certificate"
    fi
    ;;
esac

LOG=""
if [ "$LOG_REQUESTS" = "true" ]; then
  LOG="log {
		output stdout
		format console
	}"
fi

# Home Assistant answers 400 to X-Forwarded-For from a proxy it doesn't trust,
# so the forwarding headers Caddy adds by default are removed.
proxy_block() {
  cat <<EOF
reverse_proxy ${HA_URL} {
			header_up Authorization "Bearer {env.HA_TOKEN}"
			header_up Host {upstream_hostport}
			header_up -X-Forwarded-For
			header_up -X-Forwarded-Proto
			header_up -X-Forwarded-Host
			${TRANSPORT}
		}
EOF
}

cat > "$CADDYFILE" <<EOF
{
	admin off
	auto_https off
	persist_config off
}

# Any hostname: local DNS decides which uploads arrive here.
:80 {
	${LOG}

	# Weather Underground (rtupdate.wunderground.com and
	# weatherstation.wunderground.com)
	@wunderground path /weatherstation/updateweatherstation.php
	handle @wunderground {
		rewrite * /wunderground{path}?{query}
		$(proxy_block)
	}

	# Weathercloud (api.weathercloud.net)
	@weathercloud path /v01/set/*
	handle @weathercloud {
		rewrite * /weathercloud{path}?{query}
		$(proxy_block)
	}

	handle {
		respond "Not a weather station upload" 404
	}
}
EOF

echo "[weather-relay] Forwarding weather station uploads on port 80 to ${HA_URL}"

exec caddy run --config "$CADDYFILE" --adapter caddyfile
