#!/bin/sh
# Smoke check for the alpine-base image.
#   ./smoke.sh static   - lint the Dockerfile pins (no network, no build)
#   ./smoke.sh runtime  - run inside the built image: verify release and package versions
set -eu
here=$(cd "$(dirname "$0")" && pwd)
fail() { echo "FAIL: $*" >&2; exit 1; }

static() {
    df="$here/Dockerfile"
    grep -Eq '^FROM docker\.io/library/alpine:3\.24\.4@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf$' "$df" \
        || fail "base is not the pinned official alpine:3.24.4 index digest"
    [ "$(grep -c '^FROM ' "$df")" -eq 1 ] || fail "expected exactly one FROM"
    ! grep -Eq 'apk upgrade' "$df" || fail "unbounded apk upgrade present"
    for pin in libcrypto3=3.5.9-r1 libssl3=3.5.9-r1 zlib=1.4-r0; do
        grep -qF "$pin" "$df" || fail "missing pin $pin"
    done
    echo "PASS static"
}

package_version() {
    installed=$(apk info -e -v "$1") || fail "$1 not installed"
    [ "$installed" = "$1-$2" ] || fail "expected $1-$2, got $installed"
    echo "ok $installed"
}

runtime() {
    grep -q '^3\.24\.' /etc/alpine-release || fail "not alpine 3.24: $(cat /etc/alpine-release)"
    package_version libcrypto3 3.5.9-r1
    package_version libssl3 3.5.9-r1
    package_version zlib 1.4-r0
    [ -e /lib/libz.so.1 ] || [ -e /usr/lib/libz.so.1 ] || fail "libz.so.1 missing"
    echo hello | sh -c 'read x; [ "$x" = hello ]' || fail "busybox sh"
    echo "PASS runtime"
}

case "${1:-static}" in
    static) static ;;
    runtime) runtime ;;
    *) fail "usage: $0 [static|runtime]" ;;
esac
