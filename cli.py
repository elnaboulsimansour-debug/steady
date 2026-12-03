"""Usage:  python cli.py in.mp4 out.mp4 [smoothness 0-100] [crop|keep|fill]
          python cli.py --batch FOLDER [smoothness] [crop|keep|fill]"""
import os, sys
from steady.core import Stabilizer
def run(src, out, sm, mode):
    s = Stabilizer(src)
    s.analyze(lambda p: print(f"\r{os.path.basename(src)}: analyzing {p*100:3.0f}%", end=""))
    s.plan(sm, mode)
    s.export(out, progress=lambda p: print(f"\r{os.path.basename(src)}: exporting {p*100:3.0f}%", end=""))
    print(f"\n -> {out}")
a = sys.argv[1:]
if a and a[0] == "--batch":
    d = a[1]; sm = float(a[2]) if len(a) > 2 else 50; mode = a[3] if len(a) > 3 else "crop"
    os.makedirs(os.path.join(d, "Steady"), exist_ok=True)
    for f in sorted(os.listdir(d)):
        if f.lower().endswith((".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".mts")):
            run(os.path.join(d, f), os.path.join(d, "Steady", os.path.splitext(f)[0] + "_steady.mp4"), sm, mode)
else:
    run(a[0], a[1], float(a[2]) if len(a) > 2 else 50, a[3] if len(a) > 3 else "crop")
