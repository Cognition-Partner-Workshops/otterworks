#!/bin/sh
set -eu

expect() {
    if [ "$2" != "$3" ]; then
        printf '%s: expected %s, got %s\n' "$1" "$2" "$3" >&2
        exit 1
    fi
}

expect Node v22.23.5 "$(node --version)"
expect npm 11.21.3 "$(npm --version)"
node - "$(npm root --global)" <<'JS'
const assert = require('node:assert/strict');
const { createRequire } = require('node:module');
const { join } = require('node:path');
const load = createRequire(join(process.argv[2], 'npm/node_modules/tinyglobby/package.json'));
assert.equal(load('picomatch/package.json').version, '4.0.4');
const matches = load('picomatch')('*.js');
assert.equal(matches('fixture.js'), true);
assert.equal(matches('fixture.txt'), false);
console.log('Node v22.23.5, npm 11.21.3, picomatch 4.0.4: smoke passed');
JS

case "${1:-}" in
    --node-only) exit 0 ;;
    '') ;;
    *) printf 'Usage: %s [--node-only]\n' "$0" >&2; exit 2 ;;
esac

package_version() {
    expect "$1" "install ok installed $2" "$(dpkg-query -W -f='${Status} ${Version}' "$1")"
}

package_version libpam0g 1.5.2-6+deb12u3
package_version libpam-modules 1.5.2-6+deb12u3
package_version libpam-modules-bin 1.5.2-6+deb12u3
package_version libpam-runtime 1.5.2-6+deb12u3
package_version zlib1g 1:1.2.13.dfsg-1+deb12u1
package_version libzstd1 1.5.4+dfsg2-5+deb12u1
printf '%s\n' 'Debian package pins: smoke passed'
