"""Adds the Mac apps (built on a Mac by the release workflow's mac job) to the release files made by make_release.py:
their SHA-256 goes into steady-update.json (so a Mac copy of Steady can find and check its download) and into the
Checksums file.

  python tools/add_mac_to_release.py <release folder>      (the folder with steady-update.json and the two .dmg files)
"""
import glob
import hashlib
import json
import os
import sys

MAC = {"mac-arm64": "Steady-Mac-Apple-Silicon.dmg", "mac-intel": "Steady-Mac-Intel.dmg"}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(rel):
    man_p = os.path.join(rel, "steady-update.json")
    man = json.load(open(man_p, encoding="utf-8"))
    added = {}
    for role, name in MAC.items():
        p = os.path.join(rel, name)
        if not os.path.isfile(p):
            raise SystemExit(f"missing {name} in {rel}")
        added[name] = dict(sha256=sha(p), size=os.path.getsize(p))
        man.setdefault("files", {})[name] = added[name]
        man.setdefault("assets", {})[role] = name
    with open(man_p, "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1)
    sums = glob.glob(os.path.join(rel, "*-Checksums.txt"))
    if len(sums) != 1:
        raise SystemExit(f"expected one Checksums file, found {sums}")
    lines = [ln for ln in open(sums[0], encoding="utf-8").read().splitlines()
             if ln.strip() and ln.split("  ", 1)[-1] not in list(added) + ["steady-update.json"]]
    lines += [f"{v['sha256']}  {k}" for k, v in added.items()]
    lines.append(f"{sha(man_p)}  steady-update.json")
    lines.sort(key=lambda ln: ln.split("  ", 1)[-1])
    with open(sums[0], "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    for k, v in added.items():
        print(f"  {k:34s} {v['size'] / 1e6:8.1f} MB  {v['sha256'][:16]}...")
    print("mac roles:", {r: man["assets"][r] for r in MAC})


if __name__ == "__main__":
    main(sys.argv[1])
