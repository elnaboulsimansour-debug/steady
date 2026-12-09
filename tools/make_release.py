"""Build the files for an in-app update and print the command that publishes them on GitHub.

  python tools/make_release.py                 -> dist/release/<version>/
      Steady-app-<version>.zip     the app (code + assets without AI models), what most updates download
      steady-update.json           version, notes, SHA-256 of every file, modules the code needs
      (+ Steady-<version>-Setup.exe and the Mac zips if they are in dist/, for releases that need a new runtime)

Then:  gh release create v<version> dist/release/<version>/* --title "Steady <version>" --notes-file NOTES.md
Every Steady with "Check for updates" on sees it within a day (or at once with Settings > Check now).
The repository it checks is Settings > Updates > Source (default in steady/settings.py: update_repo)."""
import hashlib
import json
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(notes_file=None):
    ver = re.search(r'__version__\s*=\s*"([^"]+)"', open(os.path.join(ROOT, "steady", "__init__.py")).read()).group(1)
    from steady.updater import REQUIRES, SETUP_MARKERS
    from steady import file_stem, version_label
    stem = file_stem(ver)                                        # Steady-Beta-1.0
    out = os.path.join(ROOT, "dist", "release", ver)
    os.makedirs(out, exist_ok=True)
    zp = os.path.join(out, f"{stem}-Update.zip")
    skip_dirs = {"__pycache__", "models"}
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in ("run.py", "cli.py", "README.md"):
            z.write(os.path.join(ROOT, f), f)
        for top in ("steady", "assets"):
            for d, dirs, files in os.walk(os.path.join(ROOT, top)):
                dirs[:] = [x for x in dirs if x not in skip_dirs]
                for f in files:
                    if f.endswith((".pyc", ".pyo")):
                        continue
                    full = os.path.join(d, f)
                    z.write(full, os.path.relpath(full, ROOT))
        for f in ("selftest.py", "post.py", "make_demo.py", "ui_shots.py", "verify_install.py"):
            p = os.path.join(ROOT, "tools", f)
            if os.path.isfile(p):
                z.write(p, "tools/" + f)
    files = {os.path.basename(zp): dict(sha256=sha(zp), size=os.path.getsize(zp))}
    dist = os.path.join(ROOT, "dist")
    setup_name = f"{stem}-Setup.exe"
    plain = os.path.join(dist, "Steady-Setup.exe")             # the installer build.sh writes, named for this version
    dst = os.path.join(out, setup_name)
    if os.path.isfile(plain) and (not os.path.isfile(dst) or os.path.getmtime(plain) > os.path.getmtime(dst)):
        import shutil
        shutil.copy2(plain, os.path.join(out, setup_name))
    for name in (setup_name, f"{stem}-Mac-AppleSilicon.zip", f"{stem}-Mac-Intel.zip"):
        for cand in (os.path.join(dist, name), os.path.join(out, name)):
            if os.path.isfile(cand):
                if os.path.dirname(cand) != out:
                    import shutil
                    shutil.copy2(cand, os.path.join(out, name))
                files[name] = dict(sha256=sha(cand), size=os.path.getsize(cand))
                break
    notes = open(notes_file, encoding="utf-8").read() if notes_file else f"Steady {ver}"
    # the source, for anyone who wants to build or check it (no build output, caches or big model files)
    src = os.path.join(out, f"{stem}-Source.zip")
    skip = ("dist", "installer/cache", "tools/film/work", "tools/film")
    with zipfile.ZipFile(src, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for d, dirs, fs in os.walk(ROOT):
            rel = os.path.relpath(d, ROOT).replace("\\", "/")
            rel = "" if rel == "." else rel + "/"
            dirs[:] = [x for x in dirs if x not in ("__pycache__", ".git", ".ruff_cache") and not any(
                (rel + x) == k or (rel + x).startswith(k + "/") for k in skip)]
            for f in fs:
                r = rel + f
                if f.endswith((".pyc", ".pdb")) or r.startswith("assets/models/") and f.endswith(".onnx") and (
                        "lama" in f or "sam" in r or os.path.getsize(os.path.join(d, f)) > 50e6):
                    continue
                z.write(os.path.join(d, f), "Steady/" + r)
    files_all = dict(files)
    files_all[os.path.basename(src)] = dict(sha256=sha(src), size=os.path.getsize(src))
    if setup_name in files:          # the same installer under a name that never changes, for the permanent link
        import shutil                # .../releases/latest/download/Steady-Setup.exe
        stable = os.path.join(out, "Steady-Setup.exe")
        shutil.copy2(os.path.join(out, setup_name), stable)
        files_all["Steady-Setup.exe"] = dict(sha256=sha(stable), size=os.path.getsize(stable))
    roles = dict(app=os.path.basename(zp))
    if setup_name in files:
        roles["setup"] = setup_name
    from steady import EPOCH
    man = dict(version=ver, epoch=EPOCH, label=version_label(ver), notes=notes, requires=REQUIRES + SETUP_MARKERS, files=files,
               assets=roles)
    with open(os.path.join(out, "steady-update.json"), "w") as f:
        json.dump(man, f, indent=1)
    files_all["steady-update.json"] = dict(sha256=sha(os.path.join(out, "steady-update.json")),
                                           size=os.path.getsize(os.path.join(out, "steady-update.json")))
    notes_name = f"{stem}-Release-Notes.md"
    with open(os.path.join(out, notes_name), "w", encoding="utf-8") as f:
        f.write(notes.strip() + "\n")
    files_all[notes_name] = dict(sha256=sha(os.path.join(out, notes_name)), size=os.path.getsize(os.path.join(out, notes_name)))
    with open(os.path.join(out, f"{stem}-Checksums.txt"), "w", encoding="utf-8") as f:   # sha256sum -c / certutil
        for k in sorted(files_all):
            f.write(f"{files_all[k]['sha256']}  {k}\n")
    files = files_all
    print(f"release {ver}: {out}")
    for k, v in files.items():
        print(f"  {k:34s} {v['size'] / 1e6:8.1f} MB  {v['sha256'][:16]}...")
    print(f'\npublish:  gh release create v{ver} "{out}"/* --title "Steady {version_label(ver)}" --latest --notes-file NOTES.md')
    print("   or:    python tools/publish_release.py   (does both steps)")
    return out


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else (os.path.join(ROOT, "NOTES.md")
                                                 if os.path.isfile(os.path.join(ROOT, "NOTES.md")) else None))
