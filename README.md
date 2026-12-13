# CachyOS updates

Prepare a full system update each day. Install it at the next restart or shutdown. Update system Flatpaks and Ledger Wallet in the background. Report packages that need attention.

This is a personal setup for CachyOS with KDE Plasma. Read the scripts before you install them. Keep a separate backup of your data.

## Schedule

| Source | When | Action |
| --- | --- | --- |
| Pacman repositories | After boot and daily at 02:00, with up to 45 minutes of delay | Download the full upgrade. Apply it when you restart or shut down. |
| System Flatpaks | Daily between 03:00 and 03:30 | Install updates automatically. |
| Ledger Wallet AppImage | Daily between 04:00 and 04:30 | Verify the signed checksum. Install the newest eligible release. |
| AUR | Daily between 05:00 and 05:30 | Save the available build scripts and start the wait for each revision. |
| AUR | Sunday at 09:00 | Offer an Update button for the eligible batch. |
| Other AppImages | Sunday at 09:00 | Report pending updates that Gear Lever finds. |
| System status | Each hour | Report failures. Remind you once a day if updates have waited 72 hours. |

All times are local. The desktop timers run after login if you missed them. The system never starts a scheduled restart. Allow time for the update to finish when you shut down.

## Requirements

- Use Btrfs with the root subvolume `@`, an EFI partition at `/boot`, systemd-boot, `sdboot-manage` and mkinitcpio.
- If Secure Boot is on, use enrolled sbctl keys in the default location. Install `sbsigntools` for `sbverify`.
- Use the default pacman database and cache paths. Keep `/var/lib/pacman/sync` and `/var/lib` on the same file system. Check all enabled repositories. Each one participates in the upgrade.
- Install Git, base-devel, Python 3, `python-cryptography`, Paru with `--minimumreleaseage`, Flatpak, Konsole and `notify-send`. Install [Gear Lever](https://github.com/mijorus/gearlever) with Flatpak. Use a version that supports `--list-updates --json` and `--list-installed --json`.
- Start with a fully updated system. Check [Arch news](https://archlinux.org/news/) and [CachyOS announcements](https://discuss.cachyos.org/) for manual steps. Finish any pending offline update first.

## Install

Close Shelly and Gear Lever. Run these commands as your desktop user.

```sh
git clone https://github.com/dannyfranca/cachyos-updates.git
cd cachyos-updates
./install.sh
```

The installer uses sudo for the system files. It installs Snapper support first. Then it installs [CachyOS Recovery](https://wiki.cachyos.org/features/cachyos_recovery/) and [pacman-offline](https://github.com/eworm-de/pacman-offline). It checks the recovery files and, with Secure Boot enabled, their signatures. It enables the timers after these checks.

The installer saves the affected desktop settings in `~/.local/state/cachyos-updates/preferences.json`. It disables the Shelly tray, AUR, AppImage and Flatpak views in existing settings. It disables Gear Lever background checks. It sets `MinimumReleaseAge = 7d` in your Paru configuration. Run `./install.sh` again after you pull changes. Use `./install.sh --user-only` to install only the desktop components.

## Check the installation

```sh
systemctl list-timers pacman-offline-prepare.timer snapper-cleanup.timer
systemctl --user list-timers cachyos-observe.timer cachyos-review.timer cachyos-health.timer cachyos-flatpak.timer cachyos-ledger.timer
sudo snapper -c root list
flatpak run it.mijorus.gearlever --list-installed
~/.local/bin/cachyos-updates check
```

At a convenient restart, check that you can open CachyOS Recovery from the boot menu. Return to the normal boot entry. A signature check alone cannot prove that recovery boots on your machine.

## Review updates

The seven-day wait applies to AUR and Ledger Wallet. Repository packages and system Flatpaks do not wait. The clock starts when this computer first sees each revision or signed checksum. A later publication date extends the wait. A new version has its own clock. If a different file replaces the same version, the wait for that version starts again.

For example, assume the daily checks see version 1 on Monday and version 2 on Tuesday. On the next Monday, version 1 qualifies. On Tuesday, version 2 qualifies. Newer versions can arrive each day. The Sunday notification offers the newest eligible version. The first offer can take up to two weeks. Missed checks can increase this time.

Select **Update** in the weekly AUR notification. Konsole opens and checks the list again. The updater checks the installed version and the Git history. It builds the exact revision in the offer with makepkg. It checks the package names and versions before it runs pacman. Enter your sudo password in Konsole if requested. You do not need to type a command. Long builds and dependencies can require another password prompt.

**Update skips manual review of AUR build scripts.** These scripts run as your user and can access your files. The seven-day delay does not prove that a package is safe. For manual review, run `~/.local/bin/cachyos-updates review`. Inspect the files in the directory shown before you approve each build.

The notification expires after one day. If you dismiss an offer or a build fails, the next Sunday check offers the eligible batch again. Other AppImage notifications have no Update button. The scheduler never opens the Gear Lever window.

Run `~/.local/bin/cachyos-updates check` to list pending items. Run `~/.local/bin/cachyos-updates test-notification` to try the Update button. The test checks the real package list and shows the earliest eligible times. It never installs packages or asks for a password.

- Use Shelly to add or remove repository packages. A pacman transaction cancels a pending offline update. The next check prepares a new one.
- Use `paru -S --aur --review PACKAGE` for new AUR packages. Inspect the PKGBUILD, patches and install scripts.
- The batch can install build dependencies from the configured pacman repositories. If a build needs another offered package, the updater installs successful builds and retries the blocked builds. A failed batch can leave some updates installed. It cannot fetch a missing AUR dependency outside the offer. A missing dependency, signing key or upstream file can stop a build. Check the error in Konsole.
- The wait covers the AUR Git revision. It cannot guarantee that upstream files remain available or unchanged. The updater skips ignored packages and development packages such as `-git`. Review those separately.
- Other AppImages need a verified update source. The weekly check only lists available updates for these apps. It does not apply an age filter to them.
- Only system Flatpaks update automatically. The timer runs in your desktop session. Your account needs permission to update system Flatpaks through polkit. Restart running apps to use their new versions.

## Ledger Wallet

This job applies only to an existing Ledger Wallet AppImage in `~/AppImages` with a Gear Lever launcher. It skips a running wallet and tries again the next day. It never starts the wallet.

The job reads the version and release date from [Ledger's Linux feed](https://download.live.ledger.com/latest-linux.yml). It records each new version and signed digest, even if the wallet is open. It checks the signature again before download. It verifies [Ledger's signed checksums](https://www.ledger.com/ledger-live/lld-signatures) with the [public key in Ledger's desktop updater](https://github.com/LedgerHQ/ledger-live/blob/main/apps/ledger-live-desktop/src/main/updater/ledger-pubkey.ts). The key is part of the script. The signature covers the checksum list. It does not cover the release date.

The job checks the SHA-512 digest before it replaces the AppImage. It keeps the file path and updates the launcher version. It also checks the installed file before each update. If verification fails, check the log before you use the wallet.

## Offline updates and recovery

The preparation service uses a private copy of the repository databases. Shelly still sees the installed system's database versions. A failed refresh keeps the previous prepared update. Before the offline upgrade, the service creates a root snapshot named **Before CachyOS offline update**. It then exchanges the database directories if the pending marker matches the prepared update. Pacman verifies packages with the system signature policy. A hook stops offline transactions that require package removal. Resolve these changes manually with a full system upgrade.

Snap-pac takes root snapshots before and after package transactions. Snapper removes old snapshots. Use the **Before CachyOS offline update** snapshot for rollback. Before the first boot, mount the restored root subvolume in the recovery environment. Check the mount path. If you mounted it at `/mnt`, remove the restored trigger with `sudo rm -f /mnt/system-update`. Otherwise use your actual mount path. The offline installer can repeat the failed upgrade if you leave the trigger in place. It cannot restore files in other subvolumes or reverse the theft of credentials. See the [recovery guide](https://wiki.cachyos.org/features/cachyos_recovery/) before you restore a snapshot.

## Troubleshooting

Use these commands for a failed update. The offline installation log can be in the previous boot.

```sh
journalctl -u pacman-offline-prepare -u pacman-offline --since '7 days ago'
journalctl --user -u cachyos-observe -u cachyos-review -u cachyos-health -u cachyos-flatpak -u cachyos-ledger --since '7 days ago'
sudo systemctl start pacman-offline-prepare.service
```

If preparation fails, check the log and retry preparation. A successful retry clears the failure report.

If installation fails, the repository databases can be newer than the installed packages. Stop using Shelly and Paru until you finish a full system upgrade. Check the log and the distribution news. Resolve any dependency or package removal prompt. Run `sudo ./system-setup.sh recover` from this repository. It runs a full system upgrade and clears the failure report on success. Then restart.

## Remove the automation

Run `./uninstall.sh` from this directory. If you installed only the desktop components, run `./uninstall.sh --user-only`. The uninstaller disables the managed timers, cancels pending pacman preparation, removes the service overrides and restores desktop preferences. It keeps recovery, packages, snapshots, the cleanup timer and local state. Check `~/.local/state/cachyos-updates/preferences.previous` if you changed Paru settings after installation.

## Tests

```sh
python3 -m unittest discover -s tests
tests/preferences.sh
tests/offline.sh
tests/setup.sh
```

The tests use temporary files. They do not install packages or restart the machine.
