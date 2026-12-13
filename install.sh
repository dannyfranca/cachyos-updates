#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID != 0 ]] || { echo "Run as a desktop user." >&2; exit 1; }
for tool in git pacman vercmp makepkg paru flatpak notify-send konsole python3; do command -v "$tool" >/dev/null; done
/usr/bin/python3 -c 'import cryptography'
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
install -Dm755 bin/cachyos-ledger "$HOME/.local/bin/cachyos-ledger"
install -Dm644 bin/cachyos_history.py "$HOME/.local/bin/cachyos_history.py"
install -d "$HOME/.config/systemd/user"
install -m644 systemd/user/* "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
timers=(cachyos-observe.timer cachyos-review.timer cachyos-health.timer cachyos-flatpak.timer cachyos-ledger.timer)
systemd-analyze --user verify "${timers[@]}"
systemctl --user enable --now "${timers[@]}"
systemctl --user list-timers --no-pager "${timers[@]}"
