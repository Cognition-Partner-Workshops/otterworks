#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dockerfile="$script_dir/Dockerfile"

expected_tag="2023.12.20261120.0"
expected_digest="sha256:edd3297df7d444ab9a7896b763d5305d4bab57d2fb3943e831c1713b97d32d9d"
expected_base="docker.io/library/amazonlinux:${expected_tag}@${expected_digest}"

if [[ ! -f "$dockerfile" ]]; then
    printf 'FAIL: Dockerfile not found at %s\n' "$dockerfile" >&2
    exit 1
fi

from_lines="$(grep -E '^FROM ' "$dockerfile")"
from_count="$(printf '%s\n' "$from_lines" | wc -l | tr -d ' ')"
if [[ "$from_count" != "1" ]]; then
    printf 'FAIL: expected exactly 1 FROM instruction, found %s\n' "$from_count" >&2
    exit 1
fi

if [[ "$from_lines" != "FROM ${expected_base}" ]]; then
    printf 'FAIL: unexpected FROM line: %s\n' "$from_lines" >&2
    exit 1
fi

if ! grep -Fq "org.opencontainers.image.base.digest=\"${expected_digest}\"" "$dockerfile"; then
    printf 'FAIL: OCI base digest label does not match FROM digest\n' >&2
    exit 1
fi

if ! grep -Fq 'CMD ["/bin/bash"]' "$dockerfile"; then
    printf 'FAIL: expected default CMD ["/bin/bash"]\n' >&2
    exit 1
fi

if grep -Eq '^[[:space:]]*RUN[[:space:]]' "$dockerfile"; then
    printf 'FAIL: unexpected RUN mutation in minimal pinned base Dockerfile\n' >&2
    exit 1
fi

printf 'PASS: static Dockerfile contract verified (%s)\n' "$expected_base"

image="${1:-}"
if [[ -z "$image" ]]; then
    printf 'SKIP: runtime container check (pass a built image tag to run)\n'
    exit 0
fi

docker run --rm --network=none "$image" /bin/bash -euo pipefail -c '
    . /etc/os-release
    test "$ID" = "amzn"
    test "$VERSION_ID" = "2023"
    grep -q "Amazon Linux release 2023" /etc/system-release
    rpm -q system-release >/dev/null
    printf "PASS: runtime container check verified (%s %s, arch=%s)\n" "$ID" "$VERSION_ID" "$(uname -m)"
'
