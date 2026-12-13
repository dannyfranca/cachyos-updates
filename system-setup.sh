#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH=/usr/bin LC_ALL=C
[[ $EUID == 0 ]] || { echo "Run this script with sudo." >&2; exit 1; }
state=/var/lib/cachyos-updates
helper=/usr/local/lib/cachyos-updates/offline-state
prepare=/etc/systemd/system/pacman-offline-prepare.service.d/cachyos-updates.conf
apply=/etc/systemd/system/pacman-offline.service.d/cachyos-updates.conf
hook=/etc/pacman.d/hooks/01-cachyos-updates.hook
timers=(pacman-offline-prepare.timer)

if [[ $1 == uninstall ]]; then
    [[ -e $state/installed ]]
    systemctl disable --now "${timers[@]}"
    systemctl stop pacman-offline-prepare.service
    if [[ $(readlink /system-update) == /var/cache/pacman/pkg ]]; then
        pacman-offline -a
    fi
    rm -f "$prepare" "$apply" "$hook" "$helper" "$state/installed" "$state/prepared" "$state/pending"
    systemctl daemon-reload
    exit 0
fi

if [[ $1 == recover ]]; then
    [[ -f $state/pacman-offline.failed ]]
    pacman -Syu
    remaining=$(pacman -Sup)
    [[ -z $remaining ]]
    rm -f "$state/pacman-offline.failed"
    exit 0
fi

[[ $1 == install ]]
[[ -e /sys/firmware/efi/efivars ]]
secure_boot=$(od -An -j4 -tu1 /sys/firmware/efi/efivars/SecureBoot-* | tr -d ' ')
if [[ $secure_boot == 1 ]]; then
    command -v sbverify >/dev/null
    [[ -r /var/lib/sbctl/keys/db/db.pem ]]
fi
[[ $(findmnt -no FSTYPE /) == btrfs && $(findmnt -no FSROOT /) == /@ ]]
[[ $(findmnt -no FSTYPE /boot) == vfat ]]
[[ $(stat -c %d /var/lib) == "$(stat -c %d /var/lib/pacman/sync)" ]]
[[ ! -e /var/lib/pacman/db.lck && ! -e /etc/system-update ]]
for timer in pacman-offline-reboot.timer pacman-offline-clean-prepare.timer; do
    if systemctl is-active -q "$timer" || systemctl is-enabled -q "$timer" 2>/dev/null; then
        echo "Disable $timer before installation." >&2
        exit 1
    fi
done
if [[ ! -e $state/installed ]]; then
    [[ ! -L /system-update && ! -e /system-update ]]
    for file in "$prepare" "$apply" "$helper" "$hook"; do
        [[ ! -e $file ]] || { echo "Existing file $file" >&2; exit 1; }
    done
fi

# Keep the installed system and the sync databases at the same revision.
if ! pacman -Qq cachyos-snapper-support cachyos-recovery pacman-offline >/dev/null 2>&1; then
    if [[ -n $(pacman -Qu) ]]; then
        echo 'Finish the pending full system upgrade first.' >&2
        exit 1
    fi
    pacman -S --needed --noconfirm cachyos-snapper-support
    snapper --no-dbus -c root list
    pacman -S --needed --noconfirm cachyos-recovery pacman-offline
fi
pacman -Q cachyos-snapper-support snapper snap-pac cachyos-recovery pacman-offline
systemctl enable --now snapper-cleanup.timer
snapper --no-dbus -c root list
[[ -s /usr/share/libalpm/hooks/05-snap-pac-pre.hook ]]
image=/boot/EFI/Linux/cachyos-recovery.efi
for file in "$image" "$image.extra.d/root.addon.efi"; do
    [[ -s $file ]] || { echo "Missing $file" >&2; exit 1; }
    if [[ $secure_boot == 1 ]]; then
        sbverify --cert /var/lib/sbctl/keys/db/db.pem "$file"
    fi
done

install -d -m755 "$state/sync" "$state/candidate"
touch "$state/installed"
install -Dm755 bin/offline-state "$helper"
install -Dm644 config/01-cachyos-updates.hook "$hook"
install -Dm644 systemd/system/prepare.conf "$prepare"
install -Dm644 systemd/system/apply.conf "$apply"
systemctl daemon-reload
systemd-analyze verify pacman-offline-prepare.service pacman-offline.service
systemctl enable --now "${timers[@]}"
systemctl is-enabled "${timers[@]}"
systemctl list-timers --no-pager "${timers[@]}"
