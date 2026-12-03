"""Studio logic: manifest round-trip + LLM-style edits, multiverse merge, ghost-cut/filler eraser, dead air, pacing."""
import os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools"))
import cv2, numpy as np
from steady import manifest as M, pacing, transcript as TR
from steady.multiverse import Multiverse
from steady.project import Project
from steady.core import ffmpeg_path
from make_demo import make_demo

ff, d = ffmpeg_path(), tempfile.mkdtemp()
probe = lambda p: (lambda c: c.get(7) / (c.get(5) or 30))(cv2.VideoCapture(p)) if os.path.isfile(p) else (_ for _ in ()).throw(IOError(p))
a, b = os.path.join(d, "a.mp4"), os.path.join(d, "b.mp4"); make_demo(a, 6.0, seed=5); make_demo(b, 5.0, seed=9)
meta = dict(width=960, height=540, fps=30)
P = Project(name="Demo"); P.add_cluster(a, probe(a)); P.add_cluster(b, probe(b)); P.add_take(0, b, probe(b))
P.clusters[0].settings = dict(smooth=70, edges=2); P.clusters[1].transition = dict(type="dissolve", dur=0.6)

# ---- 1. export -> parse -> export is stable; guide is present and harmless
txt = M.export(P, meta)
assert txt.startswith("# ====") and "INSTRUCTIONS FOR AN AI ASSISTANT" in txt and "steady_manifest: 1" in txt
Q, errs, warns, m2 = M.parse(txt, probe, existing=P)
assert Q is not None, errs
body = lambda t: t.split(M.BEGIN)[1]
assert body(M.export(Q, m2)) == body(txt), "round trip changed the manifest"
print(f"[manifest] guide + {len(txt.splitlines())} lines; export->parse->export is identical; warnings: {len(warns)}")

# ---- 2. an LLM-style edit pasted back (with a markdown fence + chatter): tighten, reorder, add a title, change a look
edit = txt.split(M.BEGIN)[1].split(M.END)[0].replace("smoothness: 70", "smoothness: 35").replace("edges: fill", "edges: crop")
edit = edit.replace("out_s: 6.0", "out_s: 4.5").replace("type: dissolve", "type: fadeblack")
edit = edit.replace("items: []", "items:\n  - {id: t1, text: Hello world, start_s: 0.5, duration_s: 2.0, position: [0.5, 0.2], size_pct: 9, color: '#3df07a', bold: true, typeface: Space Mono, motion: slide, shadow: true}")
reply = "Sure! Here is the tightened cut:\n```yaml\n" + edit + "```\nLet me know!"
R, errs, warns, _ = M.parse(reply, probe, existing=P)
assert R is not None, errs
assert R.clusters[0].settings["smooth"] == 35 and R.clusters[0].settings["edges"] == 0 and abs(R.clusters[0].length - 4.5) < 1e-6
assert R.clusters[1].transition["type"] == "fadeblack" and abs(R.clusters[1].start - 4.5) < 1e-6 and R.texts[0].text == "Hello world" and R.texts[0].anim == "slide"
print(f"[manifest] LLM edit applied: smoothness 70->35, trimmed to 4.5 s (later clips rippled to {R.clusters[1].start:.1f} s), transition + title added")

# ---- 3. bad edits are rejected atomically with precise messages
bad = edit.replace("out_s: 4.5", "out_s: 0.0").replace("source: " + b, "source: /nope/missing.mp4", 1).replace("type: fadeblack", "type: spin").replace("smoothness: 35", "smoothness: [")
for name, t in (("syntax", bad), ("semantics", edit.replace("out_s: 4.5", "out_s: 0.0").replace(f"source: {b}", "source: /nope/missing.mp4", 1).replace("type: fadeblack", "type: spin"))):
    X, errs, warns, _ = M.parse(t, probe, existing=P)
    assert X is None and errs
    print(f"[manifest] rejected ({name}): " + " | ".join(e[:70] for e in errs[:3]))

# ---- 4. multiverse: fork, edit, compare, merge only the winning range
mv = Multiverse(P); B = mv.fork(P, "punchy cut"); B.ripple_trim(0, "out", -3.0)
assert abs(B.length - (P.length - 3.0)) < 1e-6
P2 = mv.switch(B, "b1"); assert abs(P2.length - P.length) < 1e-6
merged = mv.merge_range(P2, "b2", 0.0, 3.0)
print(f"[multiverse] main {P.length:.1f}s, branch {B.length:.1f}s; merged branch cuts for 0-3 s -> {merged.length:.1f}s, clips {[round(c.length, 1) for c in merged.clusters]}")
assert len(merged.clusters) >= 2 and merged.length <= P.length + 1e-6
lay = mv.layout(); assert lay["b2"].pos[0] == 1.0

# ---- 5. transcript: delete words / purge fillers -> frames ripple-deleted; dead air from real audio
words = [("So", 0.2, 0.5), ("um", 0.6, 0.9), ("today", 1.0, 1.5), ("we", 1.55, 1.7), ("uh", 1.8, 2.1), ("build", 2.15, 2.6), ("this", 2.65, 2.9), ("ah", 3.0, 3.2), ("thing", 4.4, 4.9)]
tr = TR.ScriptTranscriber({a: words})(a); info = tr.purge(min_gap=0.7)
print(f"[transcript] purge fillers: {info['fillers']} fillers + {info['pauses']} dead-air pause(s) marked; spans {[(round(x, 2), round(y, 2)) for x, y in tr.spans()]}")
Q = P.clone(); L0 = Q.length; TR.apply_deletions(Q, {a: tr})
print(f"[transcript] ghost-cut: timeline {L0:.2f}s -> {Q.length:.2f}s ({L0 - Q.length:.2f}s removed), clips {len(P.clusters)} -> {len(Q.clusters)}")
assert Q.length < L0 - 1.5 and all(abs(Q.clusters[i].start - sum(c.length for c in Q.clusters[:i])) < 1e-6 for i in range(len(Q.clusters)))
wav = os.path.join(d, "talk.mp4")
subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=160x90:d=6", "-f", "lavfi", "-i",
                "aevalsrc='if(lt(t,1.5)+between(t,3.5,6), 0.4*sin(2*PI*220*t), 0)':d=6", "-shortest", "-c:v", "libx264", "-c:a", "aac", wav], check=True)
sp = TR.silence_spans(wav, -35, 0.6); print(f"[transcript] dead air found in real audio (expected ~1.5-3.5 s): {[(round(x, 2), round(y, 2)) for x, y in sp]}")
assert len(sp) == 1 and abs(sp[0][0] - 1.5) < 0.25 and abs(sp[0][1] - 3.5) < 0.25

# ---- 6. pacing heatmap: static + silent vs lively
still = os.path.join(d, "still.mp4")
subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=0x303030:s=320x180:d=10:r=30", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-shortest",
                "-c:v", "libx264", "-c:a", "aac", still], check=True)
S = Project(name="pace"); S.add_cluster(still, probe(still)); S.add_cluster(a, probe(a)); S.clusters[1].audio.mute = True
for _ in range(2): S.split(S.clusters[1].start + 2.0)
media = {still: pacing.analyze_media(still), a: pacing.analyze_media(a)}
pc = pacing.project_pacing(S, media)
red_still = float((pc["color"][:int(10 / 0.5)] == 0).mean()); red_live = float((pc["color"][int(10 / 0.5):] == 0).mean())
print(f"[pacing] static+silent clip: {red_still * 100:.0f}% red | lively clip with cuts: {red_live * 100:.0f}% red | flags: {[(round(x), round(y), w) for x, y, w in pc['flags']]}")
assert red_still > 0.7 and red_live < 0.3 and pc["flags"]
print("STUDIO PASS")
