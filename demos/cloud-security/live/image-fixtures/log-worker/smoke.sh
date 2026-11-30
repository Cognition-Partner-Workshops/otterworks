#!/usr/bin/env sh
# Usage: smoke.sh static   - check the Dockerfile pins (no network, no build)
#        smoke.sh runtime  - run inside the built image to check installed versions
set -eu
DIR=$(cd "$(dirname "$0")" && pwd)
KRB5=1.19.2-2ubuntu0.12
PKGS="libgssapi-krb5-2 libk5crypto3 libkrb5-3 libkrb5support0"
fail=0

case "${1:-static}" in
  static)
    f="$DIR/Dockerfile"
    grep -Eq '^FROM docker\.io/library/ubuntu:jammy-[0-9.]+@sha256:[0-9a-f]{64}$' "$f" \
      || { echo "FAIL base is not an official jammy tag pinned by digest"; fail=1; }
    for p in $PKGS; do
      grep -Fq " $p=$KRB5 " "$f" && echo "ok   pin $p=$KRB5" || { echo "FAIL missing pin $p=$KRB5"; fail=1; }
    done
    ;;
  runtime)
    grep -qxF 'VERSION_ID="22.04"' /etc/os-release && echo "ok   ubuntu 22.04" || { echo "FAIL not ubuntu 22.04"; fail=1; }
    for p in $PKGS; do
      v=$(dpkg-query -W -f='${Version}' "$p" 2>/dev/null || true)
      [ "$v" = "$KRB5" ] && echo "ok   $p $v" || { echo "FAIL $p '$v' != $KRB5"; fail=1; }
    done
    ;;
  *) echo "usage: $0 [static|runtime]" >&2; exit 2 ;;
esac
exit $fail
