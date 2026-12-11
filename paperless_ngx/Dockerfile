# Wrap the official Paperless-ngx image as a Home Assistant app.
#
# Tracks ghcr.io/paperless-ngx/paperless-ngx:latest, pinned by digest for
# reproducible builds. The digest is a multi-arch manifest (amd64 + arm64), so
# FROM resolves to the right architecture at build time.
#
# The digest below and the app `version` are updated automatically by
# .github/workflows/update-base-image.yml when the upstream tag changes. Until
# its first run this names the tag; the workflow then pins the digest.
#
# Since Supervisor 2026.04.0 the BUILD_FROM arg is no longer injected, so we
# declare our own default here.
ARG BUILD_FROM=ghcr.io/paperless-ngx/paperless-ngx@sha256:1b19c2776eac9188d3ce2dde9795ef97260c190ba8ad5abf77a3f8a74e2125d0
FROM ${BUILD_FROM}

# Paperless needs Redis. Rather than a second app, run it in this container as
# one more s6 service (the upstream image is already built on s6-overlay).
# nginx is the front door for Home Assistant ingress and the direct port.
RUN set -eux \
    && apt-get update \
    && apt-get install --yes --quiet --no-install-recommends redis-server nginx \
    && rm -rf /var/lib/apt/lists/* /etc/nginx/sites-enabled/*

# Our s6 additions, merged into upstream's service tree:
#   init-ha-options  maps app options -> PAPERLESS_* (runs before init-env-file)
#   svc-redis        local Redis on 127.0.0.1 (init-wait-for-redis waits on it)
#   svc-nginx        ingress on 8099 and direct access on 8000, both proxied to
#                    Paperless itself, which listens on 127.0.0.1:8001 only
COPY rootfs/ /
RUN chmod 0755 \
      /etc/s6-overlay/s6-rc.d/init-ha-options/run \
      /etc/s6-overlay/s6-rc.d/svc-redis/run \
      /etc/s6-overlay/s6-rc.d/svc-nginx/run

# Storage:
#   /data                     the app's private folder (backed up): database,
#                             search index, the documents and the secret key
#   /share/paperless/consume  drop folder for scanners and the Samba share
ENV PAPERLESS_REDIS=redis://127.0.0.1:6379 \
    PAPERLESS_BIND_ADDR=127.0.0.1 \
    PAPERLESS_PORT=8001 \
    PAPERLESS_DATA_DIR=/data/paperless/data \
    PAPERLESS_MEDIA_ROOT=/data/paperless/media \
    PAPERLESS_CONSUMPTION_DIR=/share/paperless/consume

ARG BUILD_ARCH
ARG BUILD_DATE
ARG BUILD_DESCRIPTION="Paperless-ngx document management for Home Assistant"
ARG BUILD_NAME="Paperless-ngx"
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
