"""Benchmark on YOUR footage: python bench.py clip1.mp4 clip2.mp4 ... [--smooth 50] [--mode crop|keep|fill]
Prints stability score (1.0 = perfectly smooth path), residual jitter and cropping ratio (1.0 = nothing cropped).
Use it on public sets (NUS, DeepStab) to compare Steady against other stabilizers."""
import os, sys, tempfile
from steady.core import Stabilizer
from steady.metrics import report
args = [a for a in sys.argv[1:]]
sm = float(args[args.index("--smooth") + 1]) if "--smooth" in args else 50
mode = args[args.index("--mode") + 1] if "--mode" in args else "crop"
files = [a for i, a in enumerate(args) if os.path.isfile(a)]
print(f"{'video':28} {'stability':>17} {'jitter px':>15} {'crop':>6}")
for f in files:
    s = Stabilizer(f); s.analyze(); p = s.plan(sm, mode)
    tmp = os.path.join(tempfile.mkdtemp(), "o.mp4"); s.export(tmp)
    r = report(s, tmp, p)
    print(f"{os.path.basename(f)[:28]:28} {r['stability_before']:.2f} -> {r['stability_after']:.2f}   "
          f"{r['jitter_before']:5.1f} -> {r['jitter_after']:4.1f}   {r['crop_ratio']:.2f}")
