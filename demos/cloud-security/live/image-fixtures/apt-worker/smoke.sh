#!/bin/sh
# Smoke check for the apt-worker image.
#   ./smoke.sh            static, network-free checks of the Dockerfile
#   ./smoke.sh IMAGE      also verify installed package versions inside a built IMAGE
set -eu
cd "$(dirname "$0")"
fail=0
ok()  { echo "ok   $*"; }
bad() { echo "FAIL $*"; fail=1; }

PINS="libpam0g=1.5.2-6+deb12u3
libpam-modules=1.5.2-6+deb12u3
libpam-modules-bin=1.5.2-6+deb12u3
libpam-runtime=1.5.2-6+deb12u3
zlib1g=1:1.2.13.dfsg-1+deb12u1
libzstd1=1.5.4+dfsg2-5+deb12u1"

from=$(grep -E '^FROM ' Dockerfile)
echo "$from" | grep -Eq '^FROM docker\.io/library/debian:12\.[0-9]+-slim@sha256:[0-9a-f]{64}$' \
  && ok "official debian 12 slim base pinned by tag and digest" || bad "base not pinned: $from"
[ "$(grep -c '^FROM ' Dockerfile)" -eq 1 ] && ok "single stage" || bad "unexpected stage count"
for p in $PINS; do
  grep -Fq " $p " Dockerfile && ok "pin $p" || bad "missing pin $p"
done
grep -q 'rm -rf /var/lib/apt/lists/\*' Dockerfile && ok "apt lists removed" || bad "apt lists not removed"

if [ $# -ge 1 ]; then
  img=$1
  for p in $PINS; do
    pkg=${p%%=*}; want=${p#*=}
    got=$(docker run --rm --network none --entrypoint dpkg-query "$img" -W -f='${Version}' "$pkg" 2>/dev/null || true)
    [ "$got" = "$want" ] && ok "$img $pkg $got" || bad "$img $pkg got '$got' want '$want'"
  done
  docker run --rm --network none "$img" sh -c 'grep -q "^12\." /etc/debian_version && apt-get --version >/dev/null' \
    && ok "$img runs Debian 12 with apt" || bad "$img runtime check"
fi

[ $fail -eq 0 ] && echo "PASS" || { echo "FAILED"; exit 1; }
