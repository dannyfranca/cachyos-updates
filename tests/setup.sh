#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID != 0 ]]
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
export FIXTURE=$root
mkdir -p "$root"/{commands,sys/firmware/efi/efivars,var/lib/{pacman/sync,sbctl/keys/db},usr/share/libalpm/hooks}
cp -r bin config systemd "$root"
printf '\0\0\0\0\1' > "$root/sys/firmware/efi/efivars/SecureBoot-test"
touch "$root/var/lib/sbctl/keys/db/db.pem"
echo hook > "$root/usr/share/libalpm/hooks/05-snap-pac-pre.hook"
image=$root/boot/EFI/Linux/cachyos-recovery.efi
state=$root/var/lib/cachyos-updates
mkdir -p "$image.extra.d"
sed -e 's/\$EUID == 0/1 == 1/' \
    -e "s|PATH=/usr/bin|PATH=$root/commands:/usr/bin|" \
    -e "s@/var/lib@$root/var/lib@g; s@/usr/local@$root/usr/local@g; s@/usr/share@$root/usr/share@g" \
    -e "s@/etc/@$root/etc/@g; s@/sys/firmware@$root/sys/firmware@g; s@/boot/EFI@$root/boot/EFI@g" \
    -e "s@ /system-update@ $root/system-update@g" system-setup.sh > "$root/setup"
cat > "$root/commands/stub" <<'STUB'
#!/usr/bin/bash
echo "${0##*/} $*" >> "$FIXTURE/log"
case "${0##*/} $*" in
    'findmnt -no FSTYPE /') echo btrfs ;;
    'findmnt -no FSROOT /') echo /@ ;;
    'findmnt -no FSTYPE /boot') echo vfat ;;
    'systemctl is-active '*|'systemctl is-enabled -q '*) grep -Fxq "$*" "$FIXTURE/timer" ;;
    'pacman -Qq '*) [[ ! -e "$FIXTURE/bootstrap" ]] ;;
    'pacman -Qu') if [[ -e "$FIXTURE/pending" ]]; then echo pending; fi ;;
    'sbverify '*) [[ ! -e "$FIXTURE/invalid" ]] ;;
    'pacman-offline -a') rm "$FIXTURE/system-update" ;;
    'pacman -Syu') [[ ! -e "$FIXTURE/fail" ]] ;;
esac
STUB
chmod +x "$root/commands/stub"
for name in systemctl findmnt pacman pacman-offline snapper sbverify systemd-analyze; do
    ln -s stub "$root/commands/$name"
done
touch "$root/bootstrap"
for timer in pacman-offline-reboot.timer pacman-offline-clean-prepare.timer; do
    for mode in is-active is-enabled; do
        echo "$mode -q $timer" > "$root/timer"
        if bash "$root/setup" install; then exit 1; fi
    done
done
: > "$root/timer"
touch "$root/pending"
if bash "$root/setup" install; then exit 1; fi
if grep -Eq '^pacman -S |enable --now pacman-offline-prepare.timer' "$root/log"; then exit 1; fi
rm "$root/pending"
if bash "$root/setup" install; then exit 1; fi
grep -E '^(pacman -S |snapper )' "$root/log" > "$root/bootstrap-log"
head -3 "$root/bootstrap-log" | diff -u - <(printf '%s\n' \
    'pacman -S --needed --noconfirm cachyos-snapper-support' \
    'snapper --no-dbus -c root list' \
    'pacman -S --needed --noconfirm cachyos-recovery pacman-offline')
rm "$root/bootstrap"
echo image > "$image"
echo addon > "$image.extra.d/root.addon.efi"
touch "$root/invalid"
if bash "$root/setup" install; then exit 1; fi
! grep -q 'enable --now pacman-offline-prepare.timer' "$root/log" || exit 1
rm "$root/invalid"
bash "$root/setup" install
grep -q 'enable --now pacman-offline-prepare.timer' "$root/log"
grep -q 'sbverify .*root.addon.efi' "$root/log"
test -x "$root/usr/local/lib/cachyos-updates/offline-state"
touch "$state/pacman-offline.failed" "$root/fail"
if bash "$root/setup" recover; then exit 1; fi
test -f "$state/pacman-offline.failed"
rm "$root/fail"
bash "$root/setup" recover
test ! -e "$state/pacman-offline.failed"
ln -s /var/cache/pacman/pkg "$root/system-update"
bash "$root/setup" uninstall
grep -q 'stop pacman-offline-prepare.service' "$root/log"
test ! -L "$root/system-update"
test ! -e "$state/installed"
test -s "$image"
