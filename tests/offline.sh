#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work"/{state/{candidate,sync},live,commands}
sed -e "s|/var/lib/cachyos-updates|$work/state|g" \
    -e "s|/var/lib/pacman/sync|$work/live|g" \
    -e "s|/system-update|$work/marker|g" \
    -e "s|/run/cachyos-updates-applying|$work/applying|g" \
    -e "s|/run/systemd/system|$work|g" -e "s|/run/pacman-offline-poweroff|$work/poweroff|g" \
    bin/offline-state > "$work/helper"
cp systemd/system/*.conf config/*.hook "$work"
cd "$work"
export PATH="$work/commands:$PATH" FIXTURE="$work"
ln -s /usr/bin/true commands/mountpoint
ln -s /usr/bin/true commands/systemctl
cat > commands/snapper <<'STUB'
#!/usr/bin/bash
[[ $* == "--no-dbus -c root create --cleanup-algorithm number --description Before CachyOS offline update" ]] || exit 1
[[ ! -e "$FIXTURE/no-space" ]] || exit 1
grep -qx old "$FIXTURE/live/core.db" && touch "$FIXTURE/snapshot"
STUB
cat > commands/pacman <<'STUB'
#!/usr/bin/bash
case "$*" in
    *--print*) [[ ! -e "$FIXTURE/fail" ]] || exit 1; [[ ! -f "$FIXTURE/empty" ]] || exit 0; echo package ;;
    *-Syuw*) echo refreshed > candidate/core.db; echo extra > candidate/extra.db ;;
    *) exit 1 ;;
esac
STUB
cat > commands/pacman-offline <<'STUB'
#!/usr/bin/bash
set -eu
case $1 in
    -a) rm "$FIXTURE/marker";;
    -y) echo staged > candidate/core.db
        echo extra > candidate/extra.db
        [[ ! -e "$FIXTURE/empty" ]] || exit 0
        ln -s /var/cache/pacman/pkg "$FIXTURE/marker" ;;
    *) exit 1 ;;
esac
STUB
chmod +x commands/{pacman,pacman-offline,snapper}
directive() {
    sed -n "s|^$2=/usr/local/lib/cachyos-updates/offline-state ||p" "$1" | sed "s/%N/${3-}/"
}
prepare_update() {
    local bind
    bind=$(sed -n 's|^BindPaths=/var/lib/cachyos-updates/\([^:]*\):/var/lib/pacman/sync$|\1|p' prepare.conf)
    [[ $bind == candidate ]] || return 1
    mv live original
    ln -s "state/$bind" live
    local result=success
    bash helper "$(directive prepare.conf ExecStart)" || result=exit-code
    rm live
    mv original live
    SERVICE_RESULT=$result bash helper $(directive prepare.conf ExecStopPost pacman-offline-prepare)
    [[ $result == success ]]
}
echo old > live/core.db
for mode in fresh previous; do
    if [[ $mode == previous ]]; then prepare_update; fi
    touch empty
    prepare_update
    for file in state/{pending,prepared,preparing} marker; do
        [[ ! -e $file && ! -L $file ]]
    done
    grep -qx old live/core.db
    rm empty
done
touch fail
if prepare_update; then exit 1; fi
test ! -L marker
test -f state/pacman-offline-prepare.failed
test ! -f state/prepared
rm fail
prepare_update
test ! -f state/pacman-offline-prepare.failed
grep -qx old live/core.db
test -s state/prepared
test -f state/pending
touch -d '4 days ago' state/pending
before=$(stat -Lc %Y state/pending)
touch fail
if prepare_update; then exit 1; fi
test -L marker
grep -qx staged state/sync/core.db
rm fail
prepare_update
test "$(stat -Lc %Y state/pending)" == "$before"
grep -qx refreshed state/sync/core.db
cp state/prepared expected
echo obsolete > state/prepared
bash helper "$(directive apply.conf ExecStartPre)"
grep -qx old live/core.db
mv expected state/prepared
rm applying
touch no-space poweroff
if bash helper "$(directive apply.conf ExecStartPre)"; then exit 1; fi
test "$(readlink pacman-offline-failure.target)" == /usr/lib/systemd/system/poweroff.target
test ! -f applying
test ! -e snapshot
grep -qx old live/core.db
rm no-space poweroff
hook=01-cachyos-updates.hook
for line in 'Operation = Remove' 'Type = Package' 'Target = *' 'When = PreTransaction' AbortOnFail; do
    grep -Fxq "$line" "$hook"
done
action=$(sed -n 's|^Exec = /usr/local/lib/cachyos-updates/offline-state ||p' "$hook")
bash helper "$action"
bash helper "$(directive apply.conf ExecStartPre)"
test -e snapshot
test "$(readlink pacman-offline-failure.target)" == /usr/lib/systemd/system/reboot.target
grep -qx refreshed live/core.db
grep -qx old state/sync/core.db
if bash helper "$action"; then exit 1; fi
SERVICE_RESULT=exit-code bash helper $(directive apply.conf ExecStopPost pacman-offline)
test -f state/pacman-offline.failed
test ! -f state/pending
bash helper "$action"
SERVICE_RESULT=success bash helper $(directive apply.conf ExecStopPost pacman-offline)
test ! -f state/pacman-offline.failed
