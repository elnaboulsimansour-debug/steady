"""python tools/tune.py clip.mp4 [more clips]  -> measures shake, recommends settings, shows before/after stability."""
import os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
from steady.core import Stabilizer
from steady import autotune
from steady.metrics import report
for p in sys.argv[1:]:
    st = Stabilizer(p); st.analyze(); r = autotune.recommend(st)
    plan = st.plan(r["smooth"], ("crop", "keep", "fill")[r["edges"]], level=r["level"], rolling=r["rs"], max_zoom=r["mz"] / 100)
    tmp = os.path.join(tempfile.mkdtemp(), "o.mp4"); st.export(tmp, plan=plan); m = report(st, tmp, plan)
    lines = [f"{os.path.basename(p)}", *["  - " + x for x in r["reasons"]],
             f"  RECOMMENDED: smoothness {r['smooth']}, edges {('crop', 'keep', 'fill')[r['edges']]}, level horizon {r['level']}, wobble fix {r['rs']}, max zoom {r['mz']}",
             f"  MEASURED: stability {m['stability_before']:.2f} -> {m['stability_after']:.2f}, jitter {m['jitter_before']:.1f}px -> {m['jitter_after']:.1f}px, crop kept {m['crop_ratio'] * 100:.0f}%"]
    txt = "\n".join(lines); print(txt); open(p + ".tune.txt", "w").write(txt + "\n")
