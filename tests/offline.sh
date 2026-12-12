#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work"/{state,live}
mkdir "$work/state/sync"
sed -e "s|/var/lib/cachyos-updates|$work/state|g" \
    -e "s|/var/lib/pacman/sync|$work/live|g" \
    -e "s|/system-update|$work/marker|g" \
    -e "s|/run/cachyos-updates-applying|$work/applying|g" \
    bin/offline-state > "$work/helper"
cd "$work"
echo old > live/core.db
echo staged > state/sync/core.db
echo staged > state/sync/extra.db
ln -s /var/cache/pacman/pkg marker
TZ=UTC LC_ALL=C stat -c '%i %y' marker > state/prepared
bash helper removal
bash helper apply
grep -qx staged live/core.db
grep -qx old state/sync/core.db
if bash helper removal; then exit 1; fi
SERVICE_RESULT=exit-code bash helper result pacman-offline
test -f state/pacman-offline.failed
bash helper removal
SERVICE_RESULT=success bash helper result pacman-offline
test ! -f state/pacman-offline.failed
bash helper apply
grep -qx staged live/core.db
