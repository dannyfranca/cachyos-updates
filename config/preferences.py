#!/usr/bin/python3
import json
import re
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
BACKUP = HOME / ".local/state/cachyos-updates/preferences.json"
GEAR = ["flatpak", "run", "--command=gsettings", "it.mijorus.gearlever"]
KEY = ["it.mijorus.gearlever", "fetch-updates-in-background"]
SHELLY = dict(AurEnabled=False, TrayEnabled=False, TrayAutoStart=False,
              AppImageEnabled=False, FlatPackEnabled=False)


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".cachyos-updates.tmp")
    with temp.open("x") as file:
        file.write(content)
    temp.replace(path)


def with_age(text):
    if re.search(r"(?im)^\s*MinimumReleaseAgeExclude\s*=", text):
        raise ValueError("Review the existing Paru age exclusions.")
    setting = "MinimumReleaseAge = 72h"
    if re.search(r"(?im)^\s*MinimumReleaseAge\s*=", text):
        return re.sub(r"(?im)^[ \t]*MinimumReleaseAge\s*=.*$", setting, text)
    updated, count = re.subn(r"(?im)^\[options\][ \t]*$", "[options]\n" + setting, text, count=1)
    if not count:
        raise ValueError("Missing Paru options section.")
    return updated


def configure(install):
    paru = HOME / ".config/paru/paru.conf"
    files = [HOME / ".config/shelly" / name for name in ("settings.json", "config.json")]
    if install and not BACKUP.exists():
        old = {"paru": paru.read_text() if paru.exists() else None, "shelly": {}}
        for path in files:
            if path.is_file():
                data = json.loads(path.read_text())
                old["shelly"][path.name] = {k: data[k] for k in SHELLY if k in data}
        old["gear"] = subprocess.check_output(GEAR + ["get", *KEY], text=True).strip()
        old["base"] = old["paru"] if old["paru"] is not None else Path("/etc/paru.conf").read_text()
        with_age(old["base"])
        write(BACKUP, json.dumps(old))
    old = json.loads(BACKUP.read_text())
    if install:
        current = paru.read_text() if paru.exists() else old["base"]
        write(paru, with_age(current))
    elif paru.exists() and paru.read_text() == with_age(old["base"]):
        if old["paru"] is None:
            paru.unlink()
        else:
            write(paru, old["paru"])
    elif not install:
        print("Paru settings changed. Check the backup at", BACKUP.with_suffix(".previous"))
    for path in files:
        if not path.is_file() or path.name not in old["shelly"]:
            continue
        data = json.loads(path.read_text())
        for key, value in old["shelly"][path.name].items():
            if install or data.get(key) == SHELLY[key]:
                data[key] = SHELLY[key] if install else value
        write(path, json.dumps(data, indent=2) + "\n")
    subprocess.run(GEAR + ["set", *KEY, "false" if install else old["gear"]], check=True)
    if not install:
        BACKUP.replace(BACKUP.with_suffix(".previous"))


if __name__ == "__main__":
    configure(sys.argv[1] == "install")
