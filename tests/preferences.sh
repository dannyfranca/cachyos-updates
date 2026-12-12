#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export HOME="$work"
export PATH="$work:$PATH"
mkdir -p "$HOME/.config/"{shelly,paru}
printf '[options]\nProvides\n' > "$HOME/.config/paru/paru.conf"
printf '{"AurEnabled":true,"Other":10}\n' > "$HOME/.config/shelly/settings.json"
printf '#!/bin/sh\necho true\n' > "$work/flatpak"
chmod +x "$work/flatpak"
python3 config/preferences.py install
python3 config/preferences.py install
grep -q '"AurEnabled": false' "$HOME/.config/shelly/settings.json"
grep -q 'MinimumReleaseAge = 7d' "$HOME/.config/paru/paru.conf"
sed -i 's/10/20/' "$HOME/.config/shelly/settings.json"
python3 config/preferences.py uninstall
grep -q '"AurEnabled": true' "$HOME/.config/shelly/settings.json"
grep -q '"Other": 20' "$HOME/.config/shelly/settings.json"
test "$(wc -l < "$HOME/.config/paru/paru.conf")" = 2
