"""Beta 1.0, second round: animated captions, templates, music + sound effects + beat cuts, custom moves, history,
first run, advanced tools, licence keys. Headless:

  QT_QPA_PLATFORM=offscreen python tests_v2.py   ->  V2 PASS"""
import os
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import numpy as np  # noqa: E402

from ui_shots import boot, pump, wait_idle  # noqa: E402

VIDEO = os.path.join(ROOT, "assets", "samples", "sample_video.mp4")
ok = []


def check(c, what):
    if not c:
        raise AssertionError(what)


def wait_job(app, w, timeout=400):
    t = time.time()
    pump(app, 0.2)
    while w.busy and time.time() - t < timeout:
        pump(app, 0.1)
    check(not w.busy, "job did not finish")
    pump(app, 0.3)


def caption_checks():
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from steady.captions_fx import ACCENT, STYLES, attach_words
    from steady.project import TextItem
    from steady.titles import draw_text_item
    words = [("one", 0.0, 0.5), ("two", 0.5, 1.0), ("three", 1.0, 1.5)]
    w = attach_words("one two three", words, 0.0)
    check([x[3:] for x in w] == [[0, 3], [4, 7], [8, 13]] and w[1][1] == 0.5, f"attach_words {w}")

    def green_x(txt, ws, tm, style="highlight"):
        it = TextItem(text=txt, start=0, dur=2, y=0.5, size=0.12, color="#ffffff", family="Inter")
        it.words, it.kstyle = attach_words(txt, ws, 0), style
        img = QImage(600, 200, QImage.Format_RGB32)
        img.fill(QColor("#000000"))
        p = QPainter(img)
        draw_text_item(p, it, QRectF(0, 0, 600, 200), tm)
        p.end()
        a = np.frombuffer(img.constBits(), np.uint8).reshape(200, 600, 4)[..., :3].astype(int)   # BGRA
        g = (a[..., 1] > 150) & (a[..., 2] < 120) & (a[..., 0] < 170)
        xs = np.where(g.any(axis=0))[0]
        return xs.mean() if len(xs) else None
    left, right = green_x("one two three", words, 0.2), green_x("one two three", words, 1.2)
    check(left is not None and right is not None and left < right, f"LTR word lights left then right: {left} {right}")
    ar = [("واحد", 0, .5), ("اثنان", .5, 1.0), ("ثلاثة", 1.0, 1.5)]
    a1, a3 = green_x("واحد اثنان ثلاثة", ar, 0.2), green_x("واحد اثنان ثلاثة", ar, 1.2)
    check(a1 is not None and a3 is not None and a1 > a3, f"Arabic: first word on the right, last on the left: {a1} {a3}")
    for st in STYLES[1:]:
        green_x("one two three", words, 0.7, st)                 # every style draws without error
    check(ACCENT.startswith("#"), "accent")
    ok.append(f"CAPTIONS: word timings found in the text; the spoken word lights up left-to-right in English and "
              f"right-to-left in Arabic; all {len(STYLES) - 1} styles draw")


def licence_checks():
    from steady import licence as L
    sk = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
    check(L.public_key(sk).hex() == "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "RFC 8032 key")
    pk = L.public_key(sk).hex()
    key = L.make_key(sk.hex(), "Client", "2026-12-07")
    check(L.check(key, pk) == dict(name="Client", issued="2026-12-07"), "valid key")
    i = len(L.PREFIX) + 8                                      # change one character of the signed part
    bad = key[:i] + ("A" if key[i] != "A" else "B") + key[i + 1:]
    check(L.check(bad, pk) is None and L.check("STEADY-MAX-x.y", pk) is None, "bad keys refused")
    check(L.REQUIRED is False and L.max_allowed(None), "Max must stay free")
    ok.append("LICENCE: Ed25519 matches RFC 8032; a real key passes, edited or junk keys fail; Max stays free (REQUIRED off)")


def move_checks():
    from steady.core import _kenburns
    img = np.zeros((200, 400, 3), np.uint8)
    img[:, 300:] = 255                                            # bright right side
    m = dict(z0=100, x0=0, y0=0, z1=200, x1=25, y1=0)
    a = _kenburns(img, ("move", 0, 10, m), 0)
    b = _kenburns(img, ("move", 0, 10, m), 9)
    check(abs(a.mean() - img.mean()) < 1, "move starts as the original framing")
    # 2x toward the right shows the right half of the picture: the bright quarter now fills the right half
    check(b[:, 220:].mean() > 200 and b[:, :180].mean() < 20, f"move ends zoomed toward the right: {b[:, 220:].mean()} {b[:, :180].mean()}")
    ok.append("CUSTOM MOVE: starts at 100 % and ends 2x zoomed on the right side, as set")


def main():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])           # text drawing needs the app object first
    from steady import theme as T
    T.load_fonts()
    caption_checks()
    licence_checks()
    move_checks()
    d = tempfile.mkdtemp(prefix="steady_v2_")
    app, w = boot((1440, 900), mode="pro")
    pump(app, 0.4)

    # ---- first run: three steps; Settings' "Run setup again" shows all six
    from steady.onboard import SetupWizard
    wz = SetupWizard(w.store)
    seen = [wz.stack.currentIndex()]
    for _ in range(4):
        if wz.isVisible() or True:
            before = wz.stack.currentIndex()
            if wz.ROUTE.index(before) == len(wz.ROUTE) - 1:
                break
            wz.go(1)
            seen.append(wz.stack.currentIndex())
    check(seen == [0, 2, 5] and not wz.want_tour, f"first run pages {seen}")
    check(SetupWizard(w.store, w).ROUTE == [0, 1, 2, 3, 4, 5], "full setup from Settings")
    ok.append("FIRST RUN: language, workspace, ready (3 steps, tour off); Run setup again still shows all 6")

    w.new_project(VIDEO)
    wait_idle(app, w)
    pump(app, 0.4)

    # ---- advanced tools hidden until switched on
    from steady.ai_actions import cards_for
    keys = lambda adv: {c[0] for _h, items in cards_for(False, False, adv) for c in items}  # noqa: E731
    check("branch" not in keys(False) and "astext" not in keys(False) and {"branch", "astext"} <= keys(True), "advanced cards")
    ok.append("ADVANCED: Try another version and Edit with any AI chat are hidden unless Settings > Advanced tools is on")

    # ---- templates: all 16 open and apply; titles in the app's language; one Undo
    from steady.templates_sheet import builtin_templates
    tps = builtin_templates()
    check(len(tps) == 16, f"{len(tps)} templates")
    for name, blurb, path, music in tps:
        n_hist = len(w.hist)
        check(w.apply_template(path), name)
        check(len(w.hist) == n_hist + 1, f"{name}: not one undo step")
        if music:
            check(w.project.music.get("path", "").endswith(music + ".m4a"), f"{name}: music {w.project.music}")
    check(w.project.texts and w.project.clusters[0].settings.get("lk") == "Noir", "last template (Quote) not applied")
    w.undo()
    pump(app, 0.3)
    ok.append("TEMPLATES: all 16 apply to an open video, each brings its music, each is one Undo step")

    # ---- history: steps are named; picking one goes back several steps
    w.hist.clear(); w.hist_labels = []
    for k in range(3):
        w.push_undo()
        w.say(f"STEP {k}")
    check([x[0] for x in w.hist_labels] == ["STEP 0", "STEP 1", "STEP 2"], f"labels {w.hist_labels}")
    for _ in range(2):
        w.undo()
    check([x[0] for x in w.hist_labels] == ["STEP 0"] and len(w.redo_labels) == 2, "labels follow undo")
    w.redo()
    check(len(w.hist_labels) == 2 and w.hist_labels[-1][0] == "STEP 1", f"labels follow redo {w.hist_labels}")
    check(w.b_hist.isVisible(), "history button visible in Pro")
    w.set_mode("simple")
    check(not w.b_hist.isVisible(), "history hidden in Simple")
    w.set_mode("pro")
    ok.append("HISTORY: every step named after what it did, Undo/Redo keep the list right; shown in Pro/Max, not Simple")

    # ---- music: preview mix, ducking, beat cut, sound effect, export
    from steady import music as MU
    lib, sfx = MU.library("music"), MU.library("sfx")
    check(len(lib) == 8 and len(sfx) == 12, f"library {len(lib)} {len(sfx)}")
    w.project.music = dict(MU.DEFAULT, path=MU.builtin("upbeat"), vol=80)
    from steady import audio_fx as AF
    SR = AF.SR
    speech = np.zeros((SR * 2, 2), np.float32)
    speech[SR:] = 0.5 * np.sin(np.arange(SR) / SR * 2 * np.pi * 300)[:, None]
    mix = MU.preview_mix(speech, 0, w.project, 2.0, 2.0)
    quiet, loud = np.abs(mix[:SR] - speech[:SR]).mean(), np.abs(mix[SR + SR // 4:] - speech[SR + SR // 4:]).mean()
    check(quiet > 0.01 and loud < quiet * 0.8, f"music under speech should be lower: {quiet:.3f} {loud:.3f}")
    w.open_paths([VIDEO], "editor")
    wait_idle(app, w)
    pump(app, 0.4)
    bt = MU.beat_times(w.project.music["path"])
    n = MU.beat_cut(w.project, bt)
    ends = [c.end for c in w.project.clusters[:-1]]
    check(n >= 1 and all(min(abs(np.asarray(bt) - e)) < 1e-6 for e in ends), f"cuts not on beats: {ends}")
    w.set_project(w.project)
    w.project.sounds.append(dict(path=MU.builtin("impact", "sfx"), t=3.0, vol=100))
    out = os.path.join(d, "music.mp4")
    w.cl.settings = w.capture()
    w.run_export(out, [])
    wait_job(app, w)
    from steady.core import ffmpeg_path
    check("Audio:" in subprocess.run([ffmpeg_path(), "-hide_banner", "-i", out], capture_output=True, text=True).stderr,
          "export has no sound")
    from steady import audio_fx as AF
    a = AF.load(out)
    lvl = lambda t0, t1: float(np.sqrt((a[int(t0 * AF.SR):int(t1 * AF.SR)] ** 2).mean()))  # noqa: E731
    check(lvl(0.2, 2.5) > 0.01, "music missing at the start")
    check(lvl(3.0, 3.4) > lvl(2.4, 2.9) * 1.3, f"impact not heard at 3 s: {lvl(3.0, 3.4):.3f} vs {lvl(2.4, 2.9):.3f}")
    ok.append(f"MUSIC: 8 tracks + 12 effects; music dips under speech in the preview; {n} cut(s) moved onto beats; "
              "the export carries the music and the Impact at 3 s")

    # ---- project file keeps captions, music, effects, custom move
    from steady import manifest as MF
    from steady.captions_fx import attach_words
    from steady.project import TextItem
    it = TextItem(text="hello there", start=1, dur=2)
    it.words, it.kstyle, it.kcolor = attach_words("hello there", [("hello", 1, 1.4), ("there", 1.4, 2)], 1), "box", "#ffcc00"
    w.project.texts = [it]
    w.project.clusters[0].anim = "move"
    w.project.clusters[0].move = dict(z0=110, x0=-10, y0=5, z1=180, x1=20, y1=-5)
    text = MF.export(w.project, w.project_meta())
    from steady.app import probe
    P, errs, _w, _m = MF.parse(text, probe)
    check(P is not None and not errs, errs)
    t2 = P.texts[0]
    check(t2.words == it.words and t2.kstyle == "box" and t2.kcolor == "#ffcc00", "caption words lost in the file")
    check(P.music.get("path") == w.project.music["path"] and len(P.sounds) == 1, "music lost in the file")
    check(P.clusters[0].anim == "move" and P.clusters[0].move["z1"] == 180, "custom move lost in the file")
    lk0 = w.project.clusters[0].settings.get("lk")
    check(lk0 and P.clusters[0].settings.get("lk") == lk0 and P.clusters[0].settings.get("fx_look") is not None,
          f"one-click look lost in the file: {lk0} -> {P.clusters[0].settings.get('lk')}")
    ok.append("PROJECT FILE: caption words + style, music, sound effects, the custom move and one-click looks survive save and open")

    # ---- the windows build (and in Arabic)
    from steady import i18n
    from steady.music_sheet import MusicSheet
    from steady.templates_sheet import TemplatesSheet
    for lang in ("en", "ar"):
        i18n.load(lang)
        for cls in (MusicSheet, TemplatesSheet):
            s = cls(w)
            s.show()
            pump(app, 0.3)
            s.close()
    i18n.load("en")
    # Mac is back (owner, 2026-12-12): the Mac build and its release job must be there
    check(os.path.exists(os.path.join(ROOT, "installer", "build_mac.sh")), "Mac build script missing")
    check("build_mac.sh" in open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8").read(),
          "the release does not build the Mac apps")
    ok.append("WINDOWS: Music and Templates open in English and Arabic; MAC: the build script and release job are there")
    w.shutdown()
    for line in ok:
        print("ok  ", line)
    print("V2 PASS")


if __name__ == "__main__":
    main()
