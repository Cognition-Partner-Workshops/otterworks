# apt-worker release image: official Debian 12.15 slim, pinned by multi-arch index digest.
# Index sha256:e67eee... includes linux/amd64 manifest sha256:311f7a19... (prior candidate base).
FROM docker.io/library/debian:12.15-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e

# Security updates from bookworm-security (Debian PAM, zlib, zstd advisories).
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --only-upgrade --no-install-recommends \
        libpam0g=1.5.2-6+deb12u3 \
        libpam-modules=1.5.2-6+deb12u3 \
        libpam-modules-bin=1.5.2-6+deb12u3 \
        libpam-runtime=1.5.2-6+deb12u3 \
        zlib1g=1:1.2.13.dfsg-1+deb12u1 \
        libzstd1=1.5.4+dfsg2-5+deb12u1 \
    && rm -rf /var/lib/apt/lists/*
