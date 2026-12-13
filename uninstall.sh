#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID != 0 ]]
timers=(cachyos-observe.timer cachyos-review.timer cachyos-health.timer cachyos-flatpak.timer cachyos-ledger.timer)
systemctl --user disable --now "${timers[@]}"
# An open notification can wait indefinitely. Do not interrupt a build or package transaction.
timeout 3h bash -ec '
    for timer do
        unit=${timer%.timer}.service
        while [[ $(systemctl --user show -p ActiveState --value "$unit") =~ ^(activating|active|deactivating|reloading)$ ]]; do
            if [[ $unit == cachyos-review.service ]]; then
                pid=$(systemctl --user show -p MainPID --value "$unit")
                if [[ $pid =~ ^[1-9][0-9]*$ ]]; then
                    pkill -P "$pid" -x notify-send || true
                fi
            fi
            sleep 2
        done
    done
' bash "${timers[@]}"
systemctl --user stop cachyos-flatpak-error.service cachyos-ledger-error.service
if [[ $* != --user-only ]]; then
    sudo ./system-setup.sh uninstall
fi
rm -f "$HOME/.local/bin/cachyos-updates" "$HOME/.local/bin/cachyos-ledger" "$HOME/.local/bin/cachyos_history.py"
for file in systemd/user/*; do
    rm -f "$HOME/.config/systemd/user/$(basename "$file")"
done
systemctl --user daemon-reload
python3 config/preferences.py uninstall
