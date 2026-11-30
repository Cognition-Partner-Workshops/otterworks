# syntax=docker/dockerfile:1
FROM docker.io/library/node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --only-upgrade --no-install-recommends \
        libpam0g=1.5.2-6+deb12u3 \
        libpam-modules=1.5.2-6+deb12u3 \
        libpam-modules-bin=1.5.2-6+deb12u3 \
        libpam-runtime=1.5.2-6+deb12u3 \
        zlib1g=1:1.2.13.dfsg-1+deb12u1 \
        libzstd1=1.5.4+dfsg2-5+deb12u1 \
    && rm -rf /var/lib/apt/lists/*

RUN <<'EOF'
set -eu
tmp=$(mktemp -d)
node --input-type=module - "$tmp/npm.tgz" <<'JS'
import { createHash } from 'node:crypto';
import { writeFileSync } from 'node:fs';

const response = await fetch('https://registry.npmjs.org/npm/-/npm-11.21.3.tgz', {
  redirect: 'error', signal: AbortSignal.timeout(60_000),
});
if (!response.ok) throw new Error(`npm tarball download failed: HTTP ${response.status}`);
const tarball = Buffer.from(await response.arrayBuffer());
const integrity = 'sha512-' + createHash('sha512').update(tarball).digest('base64');
if (integrity !== 'sha512-5Cf+jE+XctbhH/zjOOqXC+ity7eec/Tkk4Ql38tf6w+1htp2wYPHmE4c1R1Es3DY227Ac14+SLrlYJwkBicbTg==') {
  throw new Error('npm tarball integrity mismatch');
}
writeFileSync(process.argv[2], tarball);
JS
npm install --global --offline --ignore-scripts --no-audit --no-fund --update-notifier=false \
    --cache "$tmp/cache" "$tmp/npm.tgz"
rm -rf "$tmp"
EOF

COPY --chmod=0755 smoke.sh /usr/local/bin/node-worker-smoke
RUN node-worker-smoke
