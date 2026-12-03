"""Headless run of the REAL app through the studio features (also a regression test)."""
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, R); sys.path.insert(0, os.path.join(R, "tools"))
import cv2
from ui_shots import boot, pump, wait_idle
from make_demo import make_demo
from steady import transcript as TR
d = tempfile.mkdtemp(); a, b = os.path.join(d, "a.mp4"), os.path.join(d, "b.mp4")
make_demo(a, 6.0, seed=5); make_demo(b, 4.0, seed=9, shake=1.5)
shots = os.environ.get("SHOTS", "/home/claude")
app, w = boot(); ok = lambda m: print("PASS", m)
w.new_project(a); wait_idle(app, w); w.on_files([b], -1); pump(app, 0.4)
w.tl.setValue(60); pump(app, 0.8); w.grab().save(f"{shots}/st_main.png")
n0 = len(w.project.clusters); w.split_here(); wait_idle(app, w); assert len(w.project.clusters) == n0 + 1; ok(f"split ({n0} -> {len(w.project.clusters)} clips)")
w.undo(); wait_idle(app, w); assert len(w.project.clusters) == n0; w.redo(); wait_idle(app, w); assert len(w.project.clusters) == n0 + 1; ok("undo / redo")
w.b_pace.setChecked(True); wait_idle(app, w); wait_idle(app, w); assert w.pacing is not None; ok(f"pacing heatmap computed ({int((w.pacing['color'] == 0).sum() * 0.5)} s red)")
words = [("So", 0.2, 0.5), ("um", 0.6, 0.9), ("today", 1.0, 1.5), ("we", 1.55, 1.7), ("uh", 1.8, 2.1), ("build", 2.15, 2.6), ("this", 2.65, 2.9), ("thing", 4.4, 4.9)]
w.transcripts[a] = TR.ScriptTranscriber({a: words})(a); w.open_transcript(); pump(app, 0.6); w.grab().save(f"{shots}/st_transcript.png")
L0 = w.project.length; items = w.transcript_p.flow.items; keys = [it["key"] for it in items if it and it["text"] in ("um", "uh")]
w.delete_words(keys); wait_idle(app, w); assert w.project.length < L0 - 0.4; ok(f"ghost-cut: deleted 'um' + 'uh' -> timeline {L0:.2f}s -> {w.project.length:.2f}s")
w.undo(); wait_idle(app, w); assert abs(w.project.length - L0) < 1e-6; ok("undo restores the cut video and the words")
w.do_purge(); wait_idle(app, w); ok(f"purge fillers -> {w.project.length:.2f}s")
w.open_manifest(); pump(app, 0.8); txt = w.manifest_p.edit.toPlainText(); assert "INSTRUCTIONS FOR AN AI ASSISTANT" in txt and "steady_manifest: 1" in txt
w.manifest_p.edit.setPlainText(txt.replace("smoothness: 55", "smoothness: 33", 1)); pump(app, 0.9); assert "VALID" in w.manifest_p.stat.text()
w.grab().save(f"{shots}/st_manifest.png"); w.apply_manifest(); wait_idle(app, w); assert w.project.clusters[0].settings["smooth"] == 33; ok("manifest edited as text -> applied -> timeline rebuilt")
w.manifest_p.edit.setPlainText(txt.replace("out_s:", "outt_s:", 1)); pump(app, 0.9); n = len(w.project.clusters); w.apply_manifest(); assert len(w.project.clusters) == n; ok("invalid manifest rejected, nothing changed")
w.open_multiverse(); pump(app, 0.6); w.mv_fork(); w.project.ripple_trim(0, "out", -1.0); w.mv.save(w.project); w.mv_view.graph.sel = "b1"; pump(app, 0.3); w.mv_compare(); pump(app, 0.8)
w.grab().save(f"{shots}/st_multiverse.png"); ok(f"multiverse: {len(w.mv.nodes)} branches, compare views render")
w.mv_view.graph.sel = "b1"; w.mv_merge_range(0.0, 2.0); pump(app, 0.5); ok(f"merged branch cuts for 0-2 s, timeline now {w.project.length:.2f}s")
w.close_multiverse(); pump(app, 0.6); w.tlw.select("video", 0); w.on_selected("video", 0); pump(app, 0.8)
for acc in w.accs[5:]:
    if not acc.open: acc.toggle()
pump(app, 1.0); w.grab().save(f"{shots}/st_clip.png"); w.engine.stop(); print("STUDIO SMOKE PASS")
