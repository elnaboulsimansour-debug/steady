# Publishing Steady updates (GitHub Releases)

Steady updates itself from the Releases page of one GitHub repository. Once that repository exists and Steady
knows its name, every installed copy finds new versions on its own (once a day, or at once with
**More > Check for updates**), shows an **Update** strip, downloads the update, checks it and restarts. Small updates
are a few MB.

## One-time setup

1. **Create the repository.** On github.com: sign in (or make a free account), click **New repository**, name it
   (for example `steady`) and choose **Public**. It has to be public: Steady downloads release files without
   signing in. You do not have to upload the source code - releases are enough.
2. **Tell Steady the name.** Write `your-name/steady` (owner/repository, no `https://`) on its own line in
   `steady/update_source.txt`. Every build made after that checks this repository.
   On one computer you can also set it in the app: **More > Settings > Updates and help > Update source**, then
   **Check now**. A pasted link like `https://github.com/your-name/steady` works too.
3. **Install the GitHub CLI** from <https://cli.github.com> and run `gh auth login` once.
4. **Problem reports.** More > Report a problem sends each report to a Discord channel through a webhook. In
   Discord: channel settings > Integrations > Webhooks > New Webhook > Copy Webhook URL. Encode it (PowerShell):
   `$u='PASTE-THE-LINK'; [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(-join $u[($u.Length-1)..0]))`
   and commit the printed line as `report_hook.txt` at the top of the repository (branch main). Every copy of Steady
   reads it when someone sends a report, so no new version is needed. If someone floods the channel, delete that
   webhook in Discord, make a new one and replace the line. (A line in `steady/report_hook.txt` is the fallback
   built into a copy.) Without either, reports are copied and saved to a file instead.

## Every new version

1. Raise the version in `steady/__init__.py`, for example `1.0.0-beta.2` (shown as Beta 1.0 (2)).
   - A version with a dash (`-beta.2`, `-rc.1`) is published as a **pre-release**. Only people with
     **Include beta versions** switched on get it (it is on by default during the beta).
   - `1.0.0` without a dash is a normal release that everybody gets.
   - Order: `1.0.0-beta.1 < 1.0.0-beta.2 < 1.0.0-rc.1 < 1.0.0 < 1.0.1`.
2. Write what changed in `NOTES.md` (it is shown under **What's new** in the update strip).
3. Only if the update needs a new runtime (new Python packages, a new ffmpeg): build a new installer with
   `build-installer.bat` and set `VERSION` / `VLABEL` in `installer/Steady.nsi`. Otherwise skip this step.
4. Run:

   ```
   python tools/publish_release.py
   ```

   It builds `dist/release/<version>/` and uploads it as release `v<version>`:
   - `Steady-Beta-1.0-Update.zip` - the app itself, what most updates download
   - `steady-update.json` - version, notes, which file is which and a SHA-256 checksum for every file
   - `Steady-Beta-1.0-Setup.exe` - the full installer (if one was built)

   Without the GitHub CLI: run `python tools/make_release.py`, create a release tagged `v<version>` on github.com
   (tick **Set as a pre-release** for beta versions) and upload every file from `dist/release/<version>/`.

## The release package

`python tools/make_release.py NOTES.md` (or `publish_release.py`) fills `dist/release/<version>/` with everything a
release needs - upload all of it:

| File | What it is |
|---|---|
| `Steady-Beta-1.0-Setup.exe` | the full offline installer |
| `Steady-Beta-1.0-Update.zip` | the small in-app update |
| `Steady-Beta-1.0-Source.zip` | the source |
| `Steady-Beta-1.0-Checksums.txt` | checksums of every file (`sha256sum -c`, or `certutil -hashfile <file> SHA256`) |
| `Steady-Beta-1.0-Release-Notes.md` | the notes, also shown in the update strip |
| `steady-update.json` | what the app reads: version, notes, which file is which, checksums. Keep this name - every Steady looks for it |

The names come from the version: `1.0.0-beta.1` is **Beta 1.0** (`Steady-Beta-1.0-...`), `1.0.0-beta.2` is
**Beta 1.0 (2)** (`Steady-Beta-1.0-2-...`), and `1.0.0` is **1.0** (`Steady-1.0-...`).

One version everywhere: `tools/sync_version.py` copies the version from `steady/__init__.py` into the launcher
(Steady.exe), the installer and the Mac script. The build scripts run it for you.

## Checking a release on a clean Windows PC

- **Automatically:** with the repository on GitHub, every published release runs
  `.github/workflows/release-verify.yml` on a fresh Windows machine: it downloads the Setup, checks the checksums,
  installs silently, checks that the app, Steady.exe and the tag have the same version, then exports and reopens an
  MP4 with sound, a photo and a WAV. Results are in the repository's **Actions** tab.
- **By hand on any PC:** after installing, run
  `"%LOCALAPPDATA%\Programs\Steady\runtime\python.exe" "%LOCALAPPDATA%\Programs\Steady\app\tools\verify_install.py"`
  (use your install folder if you chose another one). It ends with VERIFY PASS or VERIFY FAIL.

## What testers see

- Within a day (or straight away with **More > Check for updates**) a strip appears under the top bar:
  **Steady Beta 1.0 (2) is here** with **What's new**, **Later** and **Update**.
- **Update** downloads the files, checks the checksums, and asks to restart. The open project comes back after the
  restart.
- If a downloaded update fails to start twice, Steady goes back to the installed version by itself.
  **Settings > Updates and help > Use the installed version** does the same by hand.

## Problems reported from the app

**More > Report a problem** (and the error card's **Report** button) opens a new issue in the same repository,
already filled in with the Steady version, the Windows version and the error. User names are removed from file
paths, and nothing is sent until the tester presses **Submit** on GitHub. Turn on **Issues** in the repository
settings so this works.
