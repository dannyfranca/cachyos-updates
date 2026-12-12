#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID != 0 ]] || { echo "Run as a desktop user." >&2; exit 1; }
for tool in paru flatpak notify-send konsole python3; do command -v "$tool" >/dev/null; done
flatpak info it.mijorus.gearlever >/dev/null
paru --help | grep -- --minimumreleaseage >/dev/null
if pgrep -u "$UID" -x 'shelly-ui|shelly|gearlever' >/dev/null; then
    echo 'Close Shelly and Gear Lever first.' >&2
    exit 1
fi
if [[ $* != --user-only ]]; then
    sudo ./system-setup.sh install
fi
python3 config/preferences.py install
install -Dm755 bin/cachyos-updates "$HOME/.local/bin/cachyos-updates"
install -d "$HOME/.config/systemd/user"
install -m644 systemd/user/* "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemd-analyze --user verify cachyos-review.timer cachyos-health.timer cachyos-flatpak.timer
systemctl --user enable --now cachyos-review.timer cachyos-health.timer cachyos-flatpak.timer
systemctl --user list-timers --no-pager cachyos-review.timer cachyos-health.timer cachyos-flatpak.timer
