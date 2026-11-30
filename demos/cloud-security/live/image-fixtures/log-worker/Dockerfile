# log-worker release base: official Ubuntu 22.04 (jammy), pinned by OCI index digest.
# linux/amd64 resolves to sha256:b682e31336cc8e0a73ed91ab32b7a95e32591c5ff09994490a20accf9b3600f9.
FROM docker.io/library/ubuntu:jammy-20261114.1@sha256:b000e69a50ff940390233025e7a337fb8469b509e2334fa4d018ac30f3e18cdb

# The base ships krb5 1.19.2-2ubuntu0.10; jammy-security has 1.19.2-2ubuntu0.12.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --only-upgrade --no-install-recommends \
        libgssapi-krb5-2=1.19.2-2ubuntu0.12 \
        libk5crypto3=1.19.2-2ubuntu0.12 \
        libkrb5-3=1.19.2-2ubuntu0.12 \
        libkrb5support0=1.19.2-2ubuntu0.12 \
    && rm -rf /var/lib/apt/lists/*
