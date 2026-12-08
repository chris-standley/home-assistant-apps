#!/bin/sh
# Turn the Home Assistant app options (/data/options.json) into Homebox's
# environment variables, then hand over to the upstream binary unchanged.
#
# The upstream image is Alpine with busybox only (no jq), and the options are
# flat booleans/strings/numbers written by the Supervisor, so a small sed is
# enough.
set -eu

OPTIONS=/data/options.json

opt() {
  # Prints the value of a top-level key, without quotes; empty if missing.
  [ -f "$OPTIONS" ] || return 0
  tr -d '\n' < "$OPTIONS" \
    | sed -n -E "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"?([^\",}]*)\"?.*/\1/p"
}

set_env() {
  # set_env NAME option_key — export only when the option has a value.
  v="$(opt "$2")"
  if [ -n "$v" ] && [ "$v" != "null" ]; then
    export "$1=$v"
  fi
}

# Homebox needs a stable secret ("pepper") for hashing API keys; changing it
# invalidates every issued key. Generate it once and keep it with the data.
PEPPER_FILE=/data/api_key_pepper
if [ ! -s "$PEPPER_FILE" ]; then
  umask 077
  head -c 48 /dev/urandom | base64 | tr -d '\n' > "$PEPPER_FILE"
  echo "[homebox-app] generated a new API key pepper"
fi
HBOX_AUTH_API_KEY_PEPPER="$(cat "$PEPPER_FILE")"
export HBOX_AUTH_API_KEY_PEPPER

set_env HBOX_OPTIONS_ALLOW_REGISTRATION allow_registration
set_env HBOX_OPTIONS_AUTO_INCREMENT_ASSET_ID auto_increment_asset_id
set_env HBOX_WEB_MAX_UPLOAD_SIZE max_upload_size_mb
set_env HBOX_OPTIONS_TRUST_PROXY trust_proxy
set_env HBOX_LOG_LEVEL log_level

echo "[homebox-app] registration open: ${HBOX_OPTIONS_ALLOW_REGISTRATION:-default}"

exec /app/api "$@"
