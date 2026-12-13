#!/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export HOME="$work"
export PATH="$work:$PATH"
mkdir -p "$HOME/.config/"{shelly,paru}
paru_file=$HOME/.config/paru/paru.conf
shelly=$HOME/.config/shelly/settings.json
printf '[options]\nProvides\n' > "$work/base"
cp "$work/base" "$paru_file"
printf '{"AurEnabled":true,"TrayEnabled":true,"Other":10}\n' > "$shelly"
cat > "$work/flatpak" <<'STUB'
#!/usr/bin/bash
set -eu
case "$*" in
    "info it.mijorus.gearlever") exit 0 ;;
    "run --command=gsettings it.mijorus.gearlever get it.mijorus.gearlever fetch-updates-in-background") cat "$HOME/gear" ;;
    "run --command=gsettings it.mijorus.gearlever set it.mijorus.gearlever fetch-updates-in-background "*) echo "$7" > "$HOME/gear" ;;
    *) exit 1 ;;
esac
STUB
cat > "$work/systemctl" <<'STUB'
#!/usr/bin/bash
echo "$*" >> "$HOME/log"
if [[ $2 == show ]]; then echo inactive; fi
STUB
printf '#!/bin/sh\necho --minimumreleaseage\n' > "$work/paru"
printf '#!/bin/sh\ntouch "$HOME/used-sudo"\nexit 1\n' > "$work/sudo"
chmod +x "$work"/{flatpak,systemctl,paru,sudo}
ln -s /usr/bin/true "$work/systemd-analyze"
ln -s /usr/bin/false "$work/pgrep"
echo true > "$work/gear"
./install.sh --user-only
./install.sh --user-only
grep -qx false "$work/gear"
grep -q '"AurEnabled": false' "$shelly"
grep -q 'MinimumReleaseAge = 72h' "$paru_file"
sed -i -e 's/10/20/' -e 's/"TrayEnabled": false/"TrayEnabled": null/' "$shelly"
for file in systemd/user/*; do
    cmp "$file" "$HOME/.config/systemd/user/${file##*/}"
    if [[ $file == *.timer ]]; then grep -q "enable --now .*\b${file##*/}" "$work/log"; fi
done
for file in bin/cachyos*; do cmp "$file" "$HOME/.local/bin/${file##*/}"; done
touch "$HOME/.config/systemd/user/keep"
./uninstall.sh --user-only
test ! -e "$work/used-sudo"
test -f "$HOME/.config/systemd/user/keep"
for file in systemd/user/*; do
    test ! -e "$HOME/.config/systemd/user/${file##*/}"
    if [[ $file == *.timer ]]; then grep -q "disable --now .*\b${file##*/}" "$work/log"; fi
done
for file in bin/cachyos*; do test ! -e "$HOME/.local/bin/${file##*/}"; done
grep -qx true "$work/gear"
grep -q '"AurEnabled": true' "$shelly"
grep -q '"TrayEnabled": null' "$shelly"
grep -q '"Other": 20' "$shelly"
cmp "$work/base" "$paru_file"
echo false > "$work/gear"
python3 config/preferences.py install
echo 'Devel' >> "$paru_file"
python3 config/preferences.py uninstall
grep -qx Devel "$paru_file"
grep -qx false "$work/gear"
rm "$paru_file"
sed "s|/etc/paru.conf|$work/system-paru|" config/preferences.py > "$work/preferences.py"
printf '[options]\nMinimumReleaseAgeExclude = *\n' > "$work/system-paru"
if python3 "$work/preferences.py" install 2>/dev/null; then exit 1; fi
test ! -e "$paru_file"
cp "$work/base" "$work/system-paru"
python3 "$work/preferences.py" install
test -s "$paru_file"
python3 config/preferences.py uninstall
test ! -e "$paru_file"
test -s "$HOME/.local/state/cachyos-updates/preferences.previous"
cat > "$work/sudo" <<'STUB'
#!/usr/bin/bash
echo "$*" >> "$HOME/setup-log"
[[ ! -e "$HOME/fail" ]]
STUB
touch "$work/fail"
if ./install.sh; then exit 1; fi
test ! -e "$HOME/.local/bin/cachyos-updates"
test ! -e "$paru_file"
rm "$work/fail"
cp "$work/base" "$paru_file"
./install.sh
./uninstall.sh
diff -u "$work/setup-log" <(printf './system-setup.sh install\n./system-setup.sh install\n./system-setup.sh uninstall\n')
