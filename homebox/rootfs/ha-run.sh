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

set_env HBOX_OPTIONS_ALLOW_REGISTRATION allow_registration
set_env HBOX_OPTIONS_AUTO_INCREMENT_ASSET_ID auto_increment_asset_id
set_env HBOX_WEB_MAX_UPLOAD_SIZE max_upload_size_mb
set_env HBOX_OPTIONS_TRUST_PROXY trust_proxy
set_env HBOX_LOG_LEVEL log_level

echo "[homebox-app] registration open: ${HBOX_OPTIONS_ALLOW_REGISTRATION:-default}"

exec /app/api "$@"
