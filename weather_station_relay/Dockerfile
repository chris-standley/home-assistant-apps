# Wrap the official Caddy image as a Home Assistant app.
#
# Tracks caddy:2-alpine from Docker Hub, pinned by digest for reproducible
# builds. The digest is a multi-arch manifest, so FROM resolves to the right
# architecture.
#
# The digest below and the app `version` are updated automatically by
# .github/workflows/update-base-image.yml when the upstream tag changes. Until
# its first run this names the tag; the workflow then pins the digest.
#
# Since Supervisor 2026.04.0 the BUILD_FROM arg is no longer injected, so we
# declare our own default here.
ARG BUILD_FROM=library/caddy@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
FROM ${BUILD_FROM}

# A tiny wrapper writes the Caddyfile from the app options, then execs the
# upstream caddy binary unchanged.
COPY rootfs/ha-run.sh /ha-run.sh
RUN chmod 0755 /ha-run.sh
ENTRYPOINT ["/ha-run.sh"]

ARG BUILD_ARCH
ARG BUILD_DATE
ARG BUILD_DESCRIPTION="Weather station upload relay for Home Assistant"
ARG BUILD_NAME="Weather Station Relay"
ARG BUILD_REF
ARG BUILD_VERSION

LABEL \
  io.hass.name="${BUILD_NAME}" \
  io.hass.description="${BUILD_DESCRIPTION}" \
  io.hass.arch="${BUILD_ARCH}" \
  io.hass.type="addon" \
  io.hass.version="${BUILD_VERSION}" \
  maintainer="Chris Standley <chris@cstandley.com>" \
  org.opencontainers.image.source="https://github.com/chris-standley/home-assistant-apps"
