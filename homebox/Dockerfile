# Wrap the official Homebox image as a Home Assistant app.
#
# Tracks ghcr.io/sysadminsmedia/homebox:latest (the maintained sysadminsmedia
# fork), pinned by digest for reproducible builds. The digest is a multi-arch
# manifest (amd64 + arm64), so FROM resolves to the right architecture.
#
# The digest below and the app `version` are updated automatically by
# .github/workflows/update-base-image.yml when the upstream tag changes. Until
# its first run this names the tag; the workflow then pins the digest.
#
# Since Supervisor 2026.04.0 the BUILD_FROM arg is no longer injected, so we
# declare our own default here.
ARG BUILD_FROM=ghcr.io/sysadminsmedia/homebox@sha256:9d0b64776c694f018c0ca06faf52105a33ca376024f46bb58e6ab0e2b728bb61
FROM ${BUILD_FROM}

# A tiny wrapper maps the app options to Homebox's HBOX_* environment
# variables, then execs the upstream binary. Data stays in /data, which the
# upstream image already uses and Home Assistant persists and backs up.
COPY rootfs/ha-run.sh /ha-run.sh
RUN chmod 0755 /ha-run.sh
ENTRYPOINT ["/ha-run.sh"]
CMD ["/data/config.yml"]

ARG BUILD_ARCH
ARG BUILD_DATE
ARG BUILD_DESCRIPTION="Homebox home inventory for Home Assistant"
ARG BUILD_NAME="Homebox"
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
