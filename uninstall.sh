#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID != 0 ]]
if [[ $* != --user-only ]]; then
    sudo ./system-setup.sh uninstall
fi
systemctl --user disable --now cachyos-review.timer cachyos-health.timer cachyos-flatpak.timer
rm -f "$HOME/.local/bin/cachyos-updates"
for file in systemd/user/*; do
    rm -f "$HOME/.config/systemd/user/$(basename "$file")"
done
systemctl --user daemon-reload
python3 config/preferences.py uninstall
