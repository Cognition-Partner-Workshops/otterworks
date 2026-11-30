# alpine-base release image.
# Base: official docker.io/library/alpine:3.24.4, pinned to the multi-arch
# OCI index digest (linux/amd64 child sha256:0f49f331d921...).
FROM docker.io/library/alpine:3.24.4@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

# Targeted upgrades from the official v3.24 main repository
# (the 3.24.4 rootfs ships libcrypto3/libssl3 3.5.9-r0 and zlib 1.3.2-r1).
#   openssl 3.5.9-r1: CVE-2026-88822 CVE-2026-88823 CVE-2026-95691 CVE-2026-95692 CVE-2026-107496
#   zlib 1.4-r0:      CVE-2026-4738 (soname so:libz.so.1 unchanged)
RUN apk add --no-cache --upgrade \
        libcrypto3=3.5.9-r1 libssl3=3.5.9-r1 zlib=1.4-r0
