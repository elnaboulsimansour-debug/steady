"""Beta 1.0 round 2: guided Simple, Back / Save and quit, green screen, picture in picture, remove silences,
voice-over, and the Max extras (brand kits, export queue, subtitle files, handover pack, client notes, thumbnail).

  QT_QPA_PLATFORM=offscreen python tests_v3.py   ->  V3 PASS
Everything runs on the real window (offscreen) with files made here; dialogs are driven in code."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from ui_shots import boot, pump, wait_idle  # noqa: E402

VIDEO = os.path.join(ROOT, "assets", "samples", "sample_video.mp4")
ok = []


def check(cond, what):
    if not cond:
        raise AssertionError(what)


def wait_job(app, w, timeout=400):
    t = time.time()
    pump(app, 0.2)
    while w.busy and time.time() - t < timeout:
        pump(app, 0.1)
    check(not w.busy, "job did not finish")
    pump(app, 0.3)


def frame_at(path, sec):
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_MSEC, sec * 1000)
    okf, f = cap.read()
    cap.release()
    return f if okf else None


def fixtures(d):
    from steady.core import ffmpeg_path
    ff = ffmpeg_path()
    # a green-screen clip: a grey 'person' box on studio green, 2 s
    subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x22b822:s=640x360:d=2:r=30",
                    "-vf", "drawbox=x=220:y=60:w=200:h=300:color=0x8090a0:t=fill",
                    "-c:v", "libx264", "-pix_fmt", "yuv444p", "-crf", "6", os.path.join(d, "green.mp4")], check=True)
    # a talking clip: tone - silence - tone - silence - tone (6 s)
    expr = "0.3*sin(2*PI*220*t)*(lt(t,1.5)+between(t,2.6,4)+gt(t,5))"
    subprocess.run([ff, "-v", "error", "-y", "-i", VIDEO, "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d=6",
                    "-map", "0:v", "-map", "1:a", "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    os.path.join(d, "talk.mp4")], check=True)
    cv2.imwrite(os.path.join(d, "inset.png"), np.full((200, 300, 3), (0, 0, 220), np.uint8))
    cv2.imwrite(os.path.join(d, "beach.png"), np.full((360, 640, 3), (200, 120, 30), np.uint8))
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((0, 0, 199, 99), fill=(255, 255, 0, 255))
    im.save(os.path.join(d, "logo.png"))


def t_units(d):
    from steady import business as B, chroma as CK, pip as PIP, silence as SI
    img = cv2.imread(os.path.join(d, "beach.png"))
    g = np.full((360, 640, 3), (34, 184, 34), np.uint8)
    cv2.rectangle(g, (220, 60), (420, 360), (160, 144, 128), -1)
    g[60:360, 216:220] = (60, 170, 70)                            # a green-tinted edge (spill)
    key = CK.auto_key(g)
    check(abs(key[1] - 184) < 10, f"auto key {key}")
    a, _ = CK.matte(g, {})
    check(a[10, 10] < 0.05 and a[200, 320] > 0.95, f"matte {a[10, 10]} {a[200, 320]}")
    out = CK.apply(g, dict(behind="image", image=os.path.join(d, "beach.png")))
    check(np.abs(out[10, 10].astype(int) - img[10, 10]).max() < 12, f"background {out[10, 10]}")
    ds = CK.despill(np.full((4, 4, 3), (90, 170, 120), np.uint8), dict(CK.DEFAULT, spill=100), key)
    check(int(ds[0, 0, 1]) < 150, f"despill left green {ds[0, 0]}")
    p = PIP.apply(img, dict(on=True, path=os.path.join(d, "inset.png"), corner="tl", size=30, border=False, shadow=False), 0)
    x, y, bw, bh = PIP.box(640, 360, dict(PIP.DEFAULT, corner="tl", size=30), 300, 200)
    check(tuple(p[y + bh // 2, x + bw // 2]) == (0, 0, 220) and tuple(p[300, 600]) == tuple(img[300, 600]), "pip placement")
    db = SI.levels(os.path.join(d, "talk.mp4"))
    sp = SI.find(db)
    check(len(sp) == 2 and abs(sp[0][0] - 1.62) < 0.15 and abs(sp[1][1] - 4.88) < 0.15, f"silences {sp}")
    from steady.project import TextItem
    tx = [TextItem(text="Hello <b>there</b>", start=1.0, dur=1.5, words=[["Hello", 1, 1.4, 0, 5]]),
          TextItem(text="Title only", start=0, dur=1)]
    stem = os.path.join(d, "subs")
    paths = B.write_subtitles(tx, stem, offset=2.0)
    srt = open(stem + ".srt", encoding="utf-8").read()
    vtt = open(stem + ".vtt", encoding="utf-8").read()
    check(len(paths) == 2 and "00:00:03,000 --> 00:00:04,500\nHello there" in srt and "Title only" not in srt, srt)
    check(vtt.startswith("WEBVTT") and "00:00:03.000 --> 00:00:04.500" in vtt, vtt)
    ok.append("UNITS: green screen keys a studio green (auto key, clean matte, picture behind, green glow removed); "
              "picture in picture lands in its corner; silences found at the right times; SRT/VTT written (captions "
              "only, markup stripped, intro offset)")


def t_manifest(d):
    from steady import manifest as MF
    from steady.app import probe
    from steady.project import Cluster, Project, Take
    P = Project()
    c = Cluster(id="c1", takes=[Take(path=os.path.join(d, "green.mp4"), dur=2.0, in_s=0)], length=2.0)
    c.settings = dict(chroma=dict(on=True, strength=55, behind="image", image=os.path.join(d, "beach.png"), key="#22b822"),
                      pip=dict(on=True, path=os.path.join(d, "inset.png"), corner="tl", size=25))
    P.clusters.append(c)
    text = MF.export(P, dict(width=640, height=360, fps=30))
    check("green_screen:" in text and "picture_in_picture:" in text, "manifest keys missing")
    P2, errs, warns, _ = MF.parse(text, probe)
    s = P2.clusters[0].settings
    check(not errs and s["chroma"]["strength"] == 55 and s["chroma"]["behind"] == "image" and s["pip"]["corner"] == "tl", (errs, s))
    bad = text.replace("corner: tl", "corner: middle").replace("strength: 55", "strength: 900").replace(os.path.join(d, "inset.png"), "/nope/x.png")
    P3, errs3, warns3, _ = MF.parse(bad, probe)
    check(P3 is None or P3.clusters[0].settings.get("pip") is None, "missing inset file kept")
    check(any("strength" in e for e in errs3) or (P3 and P3.clusters[0].settings["chroma"]["strength"] <= 100), "strength unchecked")
    ok.append("PROJECT FILE: green screen and picture in picture save and reopen; bad values and missing files are refused")


def t_window(app, w, d):
    from steady import business as B
    from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog
    # ---------- guided Simple, Back
    w.set_mode("simple")
    w.new_project(os.path.join(d, "talk.mp4"))
    wait_idle(app, w)
    pump(app, 0.5)
    check(w.guidecard.isVisible() and not w.rail.isVisible(), "Simple is not the guided path")
    check(w.b_back.isVisible() and w.b_quit.isVisible(), "Back / Save and quit not shown")
    gc = w.guidecard
    seen = []
    for i in range(6):
        gc.go(i)
        pump(app, 0.15)
        seen.append(gc.key())
    check(seen == ["open", "fix", "style", "text", "music", "export"], seen)
    gc.go(1)
    w.guide_action("stab")
    pump(app, 0.3)
    check(w.stab_on.isChecked() and gc.marks.get("stab"), "Fix > Stabilize did not switch on")
    w.guide_action("stab")                                  # a second click keeps it on
    w.set_mode("pro")
    pump(app, 0.3)
    check(not w.guidecard.isVisible() and w.rail.isVisible(), "Pro shows the guide")
    w.set_mode("simple")
    pump(app, 0.3)
    w.go_back()
    pump(app, 0.5)
    check(w.stack.currentIndex() == 0 and w.project.clusters, "Back did not go Home with the edit kept")
    w.resume_edit()
    pump(app, 0.5)
    check(w.stack.currentIndex() == 1 and w.guidecard.isVisible(), "resume after Back")
    ok.append("SIMPLE: six guided steps (Open, Fix, Style, Text, Music, Export) instead of the rail; Fix > Stabilize "
              "ticks itself; Pro keeps the rail; Back goes Home and the edit resumes")

    # ---------- remove silences (one Undo)
    from steady.silence_sheet import SilenceSheet
    before = w.project.length
    sh = SilenceSheet(w)
    sh.show()
    wait_job(app, w)
    pump(app, 0.3)
    check(sh.go.isEnabled(), "silence sheet found nothing: " + sh.res.text())
    sh._cut()
    pump(app, 0.5)
    after = w.project.length
    check(before - after > 1.0 and len(w.project.clusters) >= 3, f"silences not cut {before} -> {after}")
    w.undo()
    pump(app, 0.5)
    check(abs(w.project.length - before) < 0.05, "undo after silences")
    ok.append(f"SILENCES: {before:.1f} s -> {after:.1f} s in one step, Undo brings it back")

    # ---------- green screen + picture in picture, live and in an export
    w.new_project(os.path.join(d, "green.mp4"))
    wait_idle(app, w)
    pump(app, 0.4)
    from steady.keying_sheet import GreenScreenSheet, PipSheet
    gs = GreenScreenSheet(w)
    gs.show()
    gs.set("behind", "image")
    gs.set("image", os.path.join(d, "beach.png"))
    pump(app, 0.3)
    gs.accept()
    pump(app, 0.4)
    check((w.cl.settings.get("chroma") or {}).get("on"), "green screen not on the clip")
    real_open = QFileDialog.getOpenFileName
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (os.path.join(d, "inset.png"), ""))
    try:
        ps = PipSheet(w)
        ps.show()
        pump(app, 0.4)
        ps.set("corner", "tl")
        ps.set("border", False)
        ps.set("shadow", False)
        ps.accept()
    finally:
        QFileDialog.getOpenFileName = real_open
    pump(app, 0.4)
    check((w.cl.settings.get("pip") or {}).get("path", "").endswith("inset.png"), "pip not on the clip")
    out = os.path.join(d, "keyed.mp4")
    w.run_export(out, [])
    wait_job(app, w)
    f = frame_at(out, 1.0)
    check(f is not None, "no keyed export")
    bg = f[180, 600].astype(int)
    check(abs(bg[0] - 200) < 30 and abs(bg[1] - 120) < 30 and bg[2] < 70, f"export background not replaced: {bg}")
    tl = f[40, 60].astype(int)
    check(tl[2] > 170 and tl[0] < 60 and tl[1] < 60, f"export inset missing: {tl}")
    ok.append("GREEN SCREEN + PIP: the screen is replaced by the picture and the inset sits top left in the exported "
              "video, as in the preview")

    # ---------- voice-over (a fake microphone)
    import steady.voiceover as VO

    class FakeRec:
        def __init__(self, device=None):
            self.level = -20.0

        def start(self):
            pass

        def stop(self):
            return (0.2 * np.sin(np.arange(VO.SR) * 2 * np.pi * 200 / VO.SR)).astype(np.float32)
    VO.inputs = lambda: [(0, "Test microphone")]
    VO.Recorder = FakeRec
    VO.FOLDER = os.path.join(d, "voice")
    vs = VO.VoiceOverSheet(w)
    vs.show()
    vs.clean.setChecked(False)
    vs.t0 = time.perf_counter()
    vs.r = FakeRec()
    vs.finish()
    wait_job(app, w)
    pump(app, 0.3)
    snd = [s for s in w.project.sounds if s["path"].startswith(VO.FOLDER)]
    check(snd and os.path.getsize(snd[0]["path"]) > 90000, f"voice-over not added: {w.project.sounds}")
    vs.close()
    ok.append("VOICE-OVER: a take is saved as WAV in Videos > Steady > Voice-overs and lands on the timeline at the playhead")

    # ---------- Save and quit (quit is caught)
    quits = []
    real_save, real_quit = QFileDialog.getSaveFileName, QApplication.quit
    pth = os.path.join(d, "saved.steady.yaml")
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (pth, ""))
    app.quit = lambda: quits.append(1)
    try:
        w.save_and_quit()
        check(os.path.isfile(pth) and quits, "Save and quit did not save, or did not quit")
        os.remove(pth)
        quits.clear()
        w.save_and_quit()                                   # second time: same file, no question
        check(os.path.isfile(pth) and quits and w.project_file == pth, "second Save and quit")
    finally:
        QFileDialog.getSaveFileName = real_save
        app.quit = real_quit
    from steady import manifest as MF
    from steady.app import probe
    P, errs, _w, _m = MF.parse(open(pth, encoding="utf-8").read(), probe)
    check(P is not None and not errs and P.clusters[0].settings["chroma"]["on"], f"saved project {errs}")
    ok.append("SAVE AND QUIT: asks where the first time, then saves to the same file and closes; the file reopens with "
              "the green screen")

    # ---------- Max: brand kits
    w.set_mode("max")
    pump(app, 0.3)
    w.store.set("brands", "")
    w.store.set("brand", json.dumps(dict(B.BRAND_DEFAULT, logo=os.path.join(d, "logo.png"))))
    a, ks = B.kits(w.store)
    check(a == B.FIRST_KIT and B.brand_ready(ks[a]), "old brand kit not kept")
    ks["Client B"] = dict(B.BRAND_DEFAULT, logo=os.path.join(d, "logo.png"), corner="tl", size=20)
    B.save_kits(w.store, a, ks)
    from steady.business_sheet import BusinessSheet
    bs = BusinessSheet(w, 0)
    check(bs.kit_box.count() == 2, "kit list")
    bs.kit_box.setCurrentText("Client B")
    pump(app, 0.2)
    check(bs.brand["corner"] == "tl" and B.kits(w.store)[0] == "Client B", "kit switch")
    bs.kit_box.setCurrentText(B.FIRST_KIT)
    bs.reject()
    ok.append("BRAND KITS: the old single kit becomes 'My brand'; several kits, switched in Business")

    # ---------- Max: notes, thumbnail
    key = w.project_key()[0]
    B.save_notes(w.store, key, [dict(t=0.5, text="Logo bigger", done=False)])
    bs = BusinessSheet(w, 3)
    check(len(bs.notes) == 1 and bs.nlist.count() == 1, "notes tab")
    bs.nedit.setText("Cut the end")
    bs._nadd()
    check(len(B.notes_of(w.store, key)) == 2, "note not saved")
    bs.reject()
    thumb = os.path.join(d, "thumb.jpg")
    QInputDialog.getText = staticmethod(lambda *a, **k: ("NEW VIDEO", True))
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (thumb, ""))
    try:
        w.save_thumbnail()
        wait_job(app, w)
    finally:
        QFileDialog.getSaveFileName = real_save
    im = cv2.imread(thumb)
    check(im is not None and im.shape[:2] == (720, 1280), "thumbnail")
    ok.append("NOTES + THUMBNAIL: timecoded client notes per project; a 1280 x 720 thumbnail with a title")

    # ---------- Max: export queue (two edits) with brand kit + subtitle files
    from steady.project import TextItem
    w.project.texts.append(TextItem(text="Hi there", start=0.2, dur=1.0, words=[["Hi", 0.2, 0.5, 0, 2]]))
    post = dict(platforms=[], brand=True, kit="Client B", loud=False, review=False, subs=True)
    q1, q2 = os.path.join(d, "q1.mp4"), os.path.join(d, "q2.mp4")
    w.queue_add(q1, [], "Draft", post)
    w.project.texts[-1].text = "Second"
    w.queue_add(q2, [], "Draft", post)
    from steady.queue_sheet import QueueSheet
    qs = QueueSheet(w)
    qs.show()
    check(qs.list.count() == 2 and qs.go.isEnabled(), "queue list")
    qs._start()
    t0 = time.time()
    while any(j["state"] in ("waiting", "running") for j in w.export_queue) and time.time() - t0 < 600:
        pump(app, 0.2)
    states = [j["state"] for j in w.export_queue]
    check(states == ["done", "done"], f"queue states {states}")
    check(os.path.isfile(q1) and os.path.isfile(q2), "queue outputs")
    s1, s2 = open(os.path.splitext(q1)[0] + ".srt", encoding="utf-8").read(), open(os.path.splitext(q2)[0] + ".srt", encoding="utf-8").read()
    check("Hi there" in s1 and "Second" in s2, "each queued edit kept its own text")
    lf = frame_at(q1, 1.5)
    check(lf is not None and lf[60, 60, 2] > 200 and lf[60, 60, 1] > 200, f"Client B logo not top left: {lf[60, 60] if lf is not None else None}")
    qs.close()
    ok.append("EXPORT QUEUE: two edits kept with their settings, exported one after another with Client B's logo and "
              "subtitle files")

    # ---------- Max: handover pack (folder and zip)
    w.recent_out = [q1]
    secret = os.path.join(d, "private-notes.txt")              # a path written in a title is not media: never packed
    open(secret, "w").write("private")
    w.project.texts.append(TextItem(text=secret, start=0, dur=0.5))
    w.make_handover(d, False)
    wait_job(app, w)
    root = [os.path.join(d, x) for x in os.listdir(d) if x.endswith("handover")]
    check(len(root) == 1, f"handover folder {os.listdir(d)}")
    root = root[0]
    media = os.listdir(os.path.join(root, "Media"))
    check("green.mp4" in media and "inset.png" in media and "beach.png" in media, f"media {media}")
    check(not any("private" in m for r_, _d, fs in os.walk(root) for m in fs), "a non-media file was packed")
    check("q1.mp4" in os.listdir(os.path.join(root, "Exports")), "exports")
    yml = [x for x in os.listdir(os.path.join(root, "Project")) if x.endswith(".yaml")][0]
    text = open(os.path.join(root, "Project", yml), encoding="utf-8").read()
    check(os.path.join(root, "Media", "green.mp4") in text and os.path.join(d, "green.mp4") not in text, "project not pointed at copies")
    P, errs, _w, _m = MF.parse(text, probe)
    check(P is not None and not errs and P.clusters[0].settings["pip"]["path"].startswith(root), f"pack project {errs}")
    check("Logo bigger" in open(os.path.join(root, "Notes.txt"), encoding="utf-8").read(), "notes in pack")
    w.make_handover(d, True)
    wait_job(app, w)
    zips = [x for x in os.listdir(d) if x.endswith(".zip")]
    check(len(zips) == 1, f"zip {os.listdir(d)}")
    names = zipfile.ZipFile(os.path.join(d, zips[0])).namelist()
    check(any(n.endswith("Media/green.mp4") for n in names) and any(n.endswith("Notes.txt") for n in names), names[:8])
    ok.append("HANDOVER: project + every file it uses + finished video + subtitles + notes in one folder (or zip); "
              "the copied project opens from the pack")


def main():
    d = tempfile.mkdtemp(prefix="steady_v3_")
    fixtures(d)
    t_units(d)
    t_manifest(d)
    app, w = boot((1440, 900), mode="simple")
    pump(app, 0.5)
    w._hours_timer.stop() if hasattr(w, "_hours_timer") else None
    t_window(app, w, d)
    for line in ok:
        print("ok  ", line)
    print("V3 PASS")
    shutil.rmtree(d, ignore_errors=True)
    sys.stdout.flush()      # os._exit skips Python's buffers: without this, piped output (CI's tee) loses "V3 PASS"
    sys.stderr.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
