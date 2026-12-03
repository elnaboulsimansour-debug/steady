"""Publish a Steady release on GitHub in one go, so every installed Steady can update from inside the app.

    python tools/publish_release.py                 uses NOTES.md for the release notes if it exists
    python tools/publish_release.py my-notes.md

What it does:
  1. tools/make_release.py builds dist/release/<version>/: Steady-Beta-1.0-Setup.exe (if dist/Steady-Setup.exe
     exists), -Update.zip, -Source.zip, -Checksums.txt, -Release-Notes.md and steady-update.json.
  2. `gh release create v<version> ...` uploads them. A version with a dash (1.0.0-beta.2) is published as a
     pre-release: testers with "Include beta versions" on get it, everyone else waits for the final.

Needs the GitHub CLI (https://cli.github.com) signed in once with `gh auth login`, and steady/update_source.txt
(or Settings > Updates) pointing at the same repository."""
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)


def main():
    notes = sys.argv[1] if len(sys.argv) > 1 else (os.path.join(ROOT, "NOTES.md") if os.path.isfile(os.path.join(ROOT, "NOTES.md")) else None)
    import make_release
    out = make_release.main(notes)
    ver = os.path.basename(out)
    if not shutil.which("gh"):
        print("\nThe GitHub CLI (gh) is not installed. Install it from https://cli.github.com, run `gh auth login`, "
              "then run this again - or upload every file in\n  " + out + "\nto a new release tagged v" + ver + " on github.com.")
        return 1
    from steady import updater
    repo = updater.source(None)
    args = ["gh", "release", "create", "v" + ver, *[os.path.join(out, f) for f in sorted(os.listdir(out))],
            "--title", "Steady " + __import__("steady").version_label(ver)]
    if repo:
        args += ["--repo", repo]
    if "-" in ver:
        args.append("--prerelease")
    args += ["--notes-file", notes] if notes else ["--notes", "Steady " + ver]
    print("\n" + " ".join(f'"{a}"' if " " in a else a for a in args) + "\n")
    r = subprocess.run(args)
    if r.returncode == 0:
        print(f"\nPublished. Every Steady pointed at {repo or 'this repository'} sees v{ver} within a day "
              "(or at once with More > Check for updates).")
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
