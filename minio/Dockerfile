# syntax=docker/dockerfile:1
#
# MinIO stopped publishing community container images after
# RELEASE.2025-09-07T16-13-09Z, and as of 2026-12-03 has withdrawn the ones it
# had published: minio/minio and minio/mc return "pull access denied" on Docker
# Hub, and quay.io/minio/* returns "unauthorized". So there is no MinIO image to
# pull and none to layer onto either.
#
# This builds the binary from source at MINIO_TAG -- which carries the fix for
# GHSA-jjjj-jwhf-8rgr, privilege escalation via session policy bypass in service
# accounts and STS -- and assembles the runtime image the way upstream's own
# Dockerfile.release does: their entrypoint and licence files, their env
# defaults, on a Red Hat UBI base.
#
# Upstream uses ubi9/ubi-micro and copies in a statically linked curl. This uses
# ubi9/ubi-minimal, which already ships curl, so the compose healthcheck works
# without fetching a prebuilt binary from a third party. Both ship the /bin/sh
# and chroot that docker-entrypoint.sh needs.
#
# Upstream's Dockerfile expects a ./minio binary already built on the host
# (`make docker` depends on `make build`); this builds it inside Docker instead.

# Deliberately not named MINIO_RELEASE: Docker exposes ARGs as env vars to RUN,
# and gen-ldflags.go reads $MINIO_RELEASE as the release-tag *prefix* (upstream
# sets it to the literal "RELEASE"). Reusing that name doubles the version string.
ARG MINIO_TAG=RELEASE.2025-10-15T17-29-55Z
# Runtime base. Same family as upstream's release image, and still public.
# 9.9 is sha256:8f9823218c47955ba8bb32eb9840a3c0ee5c95a026f301cc96d041afa9fec411.
ARG MINIO_BASE=registry.access.redhat.com/ubi9/ubi-minimal:9.9
# Matches the `toolchain` directive in go.mod at MINIO_RELEASE.
ARG GO_VERSION=1.24.8

FROM golang:${GO_VERSION}-bookworm AS build

ARG MINIO_TAG
WORKDIR /src

# Shallow clone at the tag: gen-ldflags.go reads the commit time and commit id
# from git, so the checkout has to be a real repo, not a source tarball.
RUN git clone --depth 1 --branch "${MINIO_TAG}" \
        https://github.com/minio/minio.git . \
 && git rev-parse HEAD

RUN --mount=type=cache,target=/go/pkg/mod \
    --mount=type=cache,target=/root/.cache/go-build \
    go mod download

# Same flags as upstream `make build`, minus the lint/debugging-tool targets
# that only matter in their CI. LDFLAGS stamp Version/ReleaseTag/CommitID so
# `minio --version` reports the real release rather than DEVELOPMENT.
RUN --mount=type=cache,target=/go/pkg/mod \
    --mount=type=cache,target=/root/.cache/go-build \
    set -eux; \
    LDFLAGS="$(MINIO_RELEASE=RELEASE go run buildscripts/gen-ldflags.go)"; \
    echo "LDFLAGS: ${LDFLAGS}"; \
    CGO_ENABLED=0 go build -tags kqueue -trimpath --ldflags "${LDFLAGS}" -o /out/minio; \
    /out/minio --version


FROM ${MINIO_BASE}

ARG MINIO_TAG
LABEL org.opencontainers.image.version="${MINIO_TAG}" \
      org.opencontainers.image.source="https://github.com/minio/minio" \
      org.opencontainers.image.description="MinIO built from source at ${MINIO_TAG} (GHSA-jjjj-jwhf-8rgr fix); MinIO no longer publishes images."

# Upstream's own env defaults, so secrets-as-files behave as they do in the
# published image. MC_CONFIG_DIR is left out: mc is not installed here.
ENV MINIO_ACCESS_KEY_FILE=access_key \
    MINIO_SECRET_KEY_FILE=secret_key \
    MINIO_ROOT_USER_FILE=access_key \
    MINIO_ROOT_PASSWORD_FILE=secret_key \
    MINIO_KMS_SECRET_KEY_FILE=kms_master_key \
    MINIO_UPDATE_MINISIGN_PUBKEY="RWTx5Zr1tiHQLwG9keckT0c45M3AGeHD6IvimQHpyRywVWGbP1aVSGav" \
    MINIO_CONFIG_ENV_FILE=config.env

COPY --from=build --chmod=755 /out/minio /usr/bin/minio
COPY --from=build --chmod=755 /src/dockerscripts/docker-entrypoint.sh /usr/bin/docker-entrypoint.sh
COPY --from=build /src/CREDITS /licenses/CREDITS
COPY --from=build /src/LICENSE /licenses/LICENSE

EXPOSE 9000
ENTRYPOINT ["/usr/bin/docker-entrypoint.sh"]
VOLUME ["/data"]
CMD ["minio"]
