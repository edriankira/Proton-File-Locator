# Proton File Locator

A desktop app for Steam Deck / SteamOS that finds where Proton games keep their save files, and
tracks changes in any other folder you add. You confirm which folders matter; it creates convenient
symlinks to them and makes real backup copies.

It is **non-destructive by default**: scanning is read-only, nothing is linked, copied, moved or deleted
without an explicit confirmation, and existing files are never overwritten.

## Features

- **Prefix discovery** — reads every Steam library from `libraryfolders.vdf` (internal storage, SD card,
  Flatpak Steam, extra folders you add) and finds each `steamapps/compatdata/<id>` prefix.
  Game names come from local `appmanifest_*.acf` files and, for non-Steam games, from
  `userdata/*/config/shortcuts.vdf`. No Steam API or network access is needed. You can rename any ID.
- **Scanner** — metadata-only scan of `drive_c/users` (or all of `drive_c` except `windows/`).
  It records symlinks without following them out of the prefix, and visits each directory once,
  so symlink loops are harmless.
- **Any folder** — besides Proton prefixes, add any folder (Documents, Downloads, emulator or
  non-Steam game folders) on the **Folders** page. It is scanned, compared, watched, linked and backed up
  exactly like a prefix. Wine/Windows-specific rules only apply inside prefixes. The app's own symlink and
  backup folders are always skipped, and system trees (`/proc`, `/usr`, ...) are refused.
- **Change detection** — compares each scan against the previous one: new files and folders, modified
  files (size or mtime), deleted files, and renames (same inode and size). Optional SHA-256 hashing,
  for changed files only.
- **Classification** — suggests save, config, database, Unity, Unreal, profile, log, cache and system
  categories from the folder structure as well as the extension, so extensionless and custom-format
  saves still get picked up. Recognises Unreal `Saved/SaveGames`, Unity `AppData/LocalLow/<Company>/<Product>`,
  `Documents/My Games/<Game>`, `Saved Games/<Game>`, and shader/DXVK caches.
  Outside game data, files are typed as documents, images, video, audio, archives, code or programs.
  Suggestions are grouped into **candidate folders** with a confidence score. In your own folders a
  folder's type is what most of its files are.
- **Managed Folders** — you mark folders as Game Save / Configuration / Profile / Files / Other.
- **Symlink Manager** — a preview dialog shows the source, destination, game, Proton ID, link type and any
  conflicts. The link is created only after you confirm. It detects broken, missing and redirected links,
  can recreate them (after confirmation again), and removing a link only ever unlinks the link itself.
- **Backup Manager** — dated copies (`backup_YYYY-MM-DD_HHMMSS`), each with a SHA-256 manifest so it can
  be validated later. Restores always make a validated safety backup of the current save first.
  It warns if the game is running, and flags a backup as *unstable* if files changed while it was copying.
  There is a retention limit, but old backups are only deleted after you confirm.
- **Monitoring**
  - *Manual*: press Scan.
  - *Automatic*: Watchdog (inotify) watches prefixes you mark as **Monitored**, debounces bursts of events,
    rescans, and runs a full reconcile scan periodically.
  - *Game sessions*: detects when a Proton game starts or exits. A process is attributed to a prefix only
    through its own `STEAM_COMPAT_DATA_PATH` environment variable. When the game exits, the app rescans and
    shows a report of everything created or changed during the session, with suggested save folders.

## Install on Steam Deck

1. Switch to **Desktop Mode**.
2. Put this folder somewhere in your home directory, e.g. `~/Applications/proton-file-locator`.
3. Open **Konsole** in that folder and run:

   ```bash
   ./install.sh
   ```

   This creates a private virtual environment in `.venv/`, installs PySide6, watchdog and psutil into it,
   and adds **Proton File Locator** to the application menu. It needs no root access, and it does not
   touch the read-only SteamOS system partition, so it survives SteamOS updates.
4. Launch it from the menu, or run `./run.sh`.

Requirements: Python 3.11 or newer (SteamOS 3.x ships it) and an internet connection for the first install.

To uninstall, delete the folder, `~/.local/share/applications/proton-file-locator.desktop`, and
optionally the app data in `~/.local/share/proton-file-locator/`.

## Typical workflow

1. **Proton Library → Scan selected** (or *Scan all*). The first scan of a prefix records a *baseline*.
2. Play the game and save in-game.
3. Scan again (or turn on game-session monitoring in Settings, which does it automatically when the game exits).
4. **Detected Files → Candidate Folders**: folders marked **NEW** appeared after the baseline.
   Select one and choose **Manage folder…**.
5. **Save Manager**: choose **Create symlink…**, review the preview, then confirm.
   Choose **Create backup** to make a real copy.

You can also browse a prefix directly (**Proton Library → Browse…**) and manage any folder by hand.

## Default locations

| What | Default | Configurable |
|------|---------|--------------|
| Symlinks | `~/ProtonSaves/<Game>/<Label>` | Settings, and per link in the dialog |
| Backups | `~/ProtonSaveBackups/<Game>/<Label>/backup_<date>_<time>` | Settings |
| Database | `~/.local/share/proton-file-locator/proton-file-locator.sqlite3` | `--data-dir` |
| Log | `~/.local/share/proton-file-locator/logs/proton-file-locator.log` | `--data-dir` |

The symlink and backup folders are deliberately separate. If backups were written beneath a symlink,
they would land inside the game's prefix, so the app refuses any backup folder that overlaps the
symlink folder or that resolves inside a prefix.

## Command line

Useful over SSH or for checking results without the GUI:

```bash
./run.sh --cli prefixes                  # list detected prefixes and names
./run.sh --cli scan [--prefix 1313140]   # scan and print NEW/MODIFIED/DELETED
./run.sh --cli candidates                # list suggested save/config folders
```

## Safety model

- Scanning only calls `stat`/`scandir`. Files are opened only to hash them, and only if you enable hashing.
- Symlink creation and removal, backup restores and backup deletion all require an explicit confirmation
  in the UI, and the manager functions refuse to act without `confirmed=True`.
- Before writing, the symlink manager re-validates the plan. It refuses to overwrite files or directories,
  only replaces an existing symlink if you tick "Replace", rejects destinations inside the source or the
  prefix, and only ever `unlink`s a path that is still a symlink.
- Backups are copied to a hidden `.partial_*` folder first and renamed into place only when complete.
  Deletion refuses any folder without the app's manifest.
- Restores copy into a staging folder next to the save folder, swap it in with a rename, and roll back
  if the swap fails. The previous contents are only removed after a validated safety backup exists.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

The tests build fake Steam libraries and prefixes in temporary directories. They never touch your real
Steam folder. The GUI tests run with `QT_QPA_PLATFORM=offscreen`.

```
core/        detection, scanning, change detection, classification, process monitoring
managers/    scan, save-location, symlink and backup logic (no Qt)
database/    SQLite access + numbered SQL migrations (PRAGMA user_version)
monitoring/  watchdog watcher, debouncing, game-session service
ui/          PySide6 views, dialogs, background workers
utils/       filesystem helpers, path validation, logging
tests/       pytest suite
```

To change the schema, add `database/migrations/000N_description.sql`. It is applied automatically on
the next start.

## Known limitations

- **Testing so far:** the core has been run read-only against real prefixes on a Steam Deck, and the GUI
  has been exercised offscreen. Symlink, backup and restore have only been tested in temporary directories.
  Try them on a save you have backed up elsewhere before trusting them with an important one.
- **Unity PlayerPrefs** and some other settings live in the Wine registry (`user.reg` at the prefix root),
  outside `drive_c`. They are not scanned.
- **Game-session detection** relies on `STEAM_COMPAT_DATA_PATH`, which Steam sets. Games started through
  Heroic, Lutris or plain Wine are not detected. Use manual or automatic scanning for those.
- **Saves inside a game's install folder** (`drive_c/Program Files/...`, or the Steam `common/` folder)
  are only found with the *All of drive_c* scope. The Steam `common/` folder is never scanned.
- **Renames** are detected for files on the same filesystem only. A renamed folder shows up as deleted
  plus new.
- **Changing the scan scope** makes the next scan report every newly in-scope file as new.
- **Very large prefixes** under automatic monitoring can hit the inotify watch limit
  (`fs.inotify.max_user_watches`). The app logs this and keeps working with manual scans.
- Symlinks require a Linux filesystem at the destination (ext4, btrfs). exFAT/FAT SD cards cannot hold them.
