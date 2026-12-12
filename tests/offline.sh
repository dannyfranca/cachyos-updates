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
mkdir commands
export PATH="$work/commands:$PATH"
ln -s /usr/bin/true commands/pacman
bash helper staged
test -s state/prepared
test -f state/pending
touch -d '4 days ago' state/pending
before=$(stat -c %Y state/pending)
bash helper staged
test "$(stat -c %Y state/pending)" == "$before"
cp state/prepared expected
echo obsolete > state/prepared
bash helper apply
grep -qx old live/core.db
mv expected state/prepared
rm applying
bash helper removal
bash helper apply
grep -qx staged live/core.db
grep -qx old state/sync/core.db
if bash helper removal; then exit 1; fi
SERVICE_RESULT=exit-code bash helper result pacman-offline
test -f state/pacman-offline.failed
test ! -f state/pending
bash helper removal
SERVICE_RESULT=success bash helper result pacman-offline
test ! -f state/pacman-offline.failed
bash helper apply
grep -qx staged live/core.db
