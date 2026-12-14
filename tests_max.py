"""Simple / Pro / Max, and the Max business tools, on the real window (offscreen).

  QT_QPA_PLATFORM=offscreen python tests_max.py   ->  MAX PASS
Covers: what each workspace shows (rail, AI cards, export presets, More menu), the Max export (two platforms,
logo + intro, loudness, review copy + shot list), templates (save, apply to another video, one Undo), review copies
from the Business sheet, the hours counter, Max batch with the brand, the Business sheet in Arabic, and old settings
("pro" from Beta 1.0 (3)) still opening in Pro."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from ui_shots import boot, pump, wait_idle  # noqa: E402

VIDEO = os.path.join(ROOT, "assets", "samples", "sample_video.mp4")
SHOTS = os.path.join(tempfile.gettempdir(), "steady_max_shots")
ok = []


def check(cond, what):
    if not cond:
        raise AssertionError(what)


def lufs(path):
    from steady.core import ffmpeg_path
    r = subprocess.run([ffmpeg_path(), "-hide_banner", "-i", path, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else None


def frame_at(path, sec):
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_MSEC, sec * 1000)
    okf, f = cap.read()
    return f if okf else None


def wait_job(app, w, timeout=400):
    t = time.time()
    pump(app, 0.2)
    while w.busy and time.time() - t < timeout:
        pump(app, 0.1)
    check(not w.busy, "job did not finish")
    pump(app, 0.3)


def fixtures(d):
    from steady.core import ffmpeg_path
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, 399, 199), 30, fill=(255, 0, 0, 255))
    im.save(os.path.join(d, "logo.png"))
    subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x00ff00:s=640x360:d=1.0:r=30",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", os.path.join(d, "intro.mp4")], check=True)
    os.makedirs(os.path.join(d, "folder"))
    subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-i", VIDEO, "-t", "2", "-c", "copy", os.path.join(d, "folder", "clip.mp4")], check=True)
    # a talking-volume tone, to check loudness
    subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-i", VIDEO, "-f", "lavfi", "-i", "sine=f=330:d=6,volume=0.05",
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-shortest", os.path.join(d, "talk.mp4")], check=True)


def epoch_checks():
    """The numbering restarted at Beta 1.0 (epoch 2): an old-numbering update copy on disk must not start instead of
    the new install even with a higher number, and an old release on GitHub must not be offered as an update. (The
    numbers are far above the current build so this test keeps working as Steady's own version rises.)"""
    home = tempfile.mkdtemp(prefix="steady_home_")
    apps = os.path.join(home, ".steady", "app")

    def fake(ver, epoch_line):
        dd = os.path.join(apps, ver)
        os.makedirs(os.path.join(dd, "steady"), exist_ok=True)
        open(os.path.join(dd, "run.py"), "w").write("print('old')\n")
        open(os.path.join(dd, "steady", "__init__.py"), "w").write(f'__version__ = "{ver}"\n' + epoch_line)
        json.dump(dict(version=ver, fails=0), open(os.path.join(apps, "current.json"), "w"))
        return os.path.join(dd, "run.py")

    env = dict(os.environ, HOME=home, USERPROFILE=home)
    which = lambda: subprocess.run([sys.executable, os.path.join(ROOT, "run.py"), "--which"], capture_output=True, text=True,  # noqa
                                   env=env).stdout.strip()
    fake("1.0.0-beta.100", "")
    check(os.path.abspath(which()) == os.path.join(ROOT, "run.py"), "an epoch-1 copy with a higher number would start: " + which())
    newer = fake("1.0.0-beta.99", "EPOCH = 2\n")      # newer than this build, lower than the old copy
    check(os.path.abspath(which()) == newer, "a real newer update (epoch 2) would not start: " + which())
    shutil.rmtree(home, ignore_errors=True)
    from steady import updater as U
    rels = [dict(tag_name="v1.0.0-beta.100", prerelease=True, assets=[dict(name="steady-update.json", browser_download_url="https://x/old.json")]),
            dict(tag_name="v1.0.0-beta.99", prerelease=True, assets=[dict(name="steady-update.json", browser_download_url="https://x/new.json")])]
    mans = {"https://x/old.json": dict(version="1.0.0-beta.100"), "https://x/new.json": dict(version="1.0.0-beta.99", epoch=2)}
    real = U._get
    U._get = lambda url, timeout=10: json.dumps(rels if "/releases" in url else mans[url])
    try:
        info = U.check("o/r")
    finally:
        U._get = real
    check(info and info["version"] == "1.0.0-beta.99", f"update check: {info}")
    ok.append("EPOCH: an old-numbering update copy with a higher number does not start over the new install; an old "
              "release on GitHub is skipped and the newer release of this numbering is offered")


def main():
    epoch_checks()
    os.makedirs(SHOTS, exist_ok=True)
    d = tempfile.mkdtemp(prefix="steady_max_")
    import steady.business as B
    B.TEMPLATES = os.path.join(d, "templates")             # keep the tester's own templates and hours untouched
    fixtures(d)
    app, w = boot((1440, 900), mode="pro")
    w.hours = B.Hours(os.path.join(d, "hours.json"))
    pump(app, 0.5)

    # ---------- old settings: "pro" from Beta 1.0 (3) opens in Pro; nonsense falls back to Simple
    from steady import modes as M
    check(w.mode == "pro" and w.mode_seg.index() == 1, "stored pro did not open in Pro")
    check(M.norm("PRO") == "pro" and M.norm("") == "simple" and M.norm("gold") == "simple", "modes.norm")
    ok.append("SETTINGS: a stored 'pro' opens Pro; unknown values open Simple")

    w.new_project(os.path.join(d, "talk.mp4"))
    wait_idle(app, w)
    pump(app, 0.5)

    # ---------- what each workspace shows
    seen = {}
    for mode in M.MODES:
        w.set_mode(mode)
        pump(app, 0.3)
        rail = {k for k, b in w.rail.buttons.items() if not b.isHidden()}
        guided = (w.guidecard.isVisible(), w.rail.isVisible())
        w.rail_picked("ai")
        pump(app, 0.4)
        cards = len(w.ai_p.cards)
        from steady.exportsheet import ExportSheet
        sh = ExportSheet(w, 6, 1280, 720, os.path.join(d, "x.mp4"), "master", mode=mode, store=w.store)
        presets = set(sh.cards)
        plat = len(getattr(sh, "plat", {}))
        sh.deleteLater()
        seen[mode] = (rail, cards, presets, plat)
        check(guided == ((True, False) if mode == "simple" else (False, True)), f"{mode}: guide/rail {guided}")
    s_rail, s_cards, s_pre, s_plat = seen["simple"]
    p_rail, p_cards, p_pre, p_plat = seen["pro"]
    m_rail, m_cards, m_pre, m_plat = seen["max"]
    check({"subject", "fx", "business"}.isdisjoint(s_rail) and {"stabilize", "colour", "frame", "ai", "text", "clip"} <= s_rail,
          f"simple rail {s_rail}")
    check({"subject", "fx"} <= p_rail and "business" not in p_rail, f"pro rail {p_rail}")
    check(p_rail | {"business"} == m_rail, f"max rail {m_rail}")
    check(s_cards < p_cards == m_cards, f"AI cards {s_cards} {p_cards} {m_cards}")
    check(len(s_pre) == 4 and "master" not in s_pre and len(p_pre) == 6 and m_pre == p_pre, f"presets {s_pre} {p_pre}")
    check(s_plat == p_plat == 0 and m_plat == len(B.PLATFORMS), f"platform boxes {s_plat} {p_plat} {m_plat}")
    ok.append(f"WORKSPACES: Simple rail {len(s_rail)} entries, {s_cards} AI cards, 4 export presets; Pro rail "
              f"{len(p_rail)}, {p_cards} AI cards, 6 presets; Max = Pro + Business + {m_plat} platforms")

    w.set_mode("max")
    pump(app, 0.3)

    # ---------- brand kit (as the Business sheet saves it) + an export for two platforms with review copy
    brand = dict(B.BRAND_DEFAULT, logo=os.path.join(d, "logo.png"), intro=os.path.join(d, "intro.mp4"), corner="tr", size=15, opacity=100,
                 colors=["#ffcc00", "#3fcb82", "#121316"], font="")
    w.store.set("brand", json.dumps(brand))
    w.store.set("client_name", "Al Noor Co.")
    check(B.brand_of(w.store)["logo"] == brand["logo"], "brand did not round-trip through settings")
    out = os.path.join(d, "launch.mp4")
    w.cl.settings = w.capture()
    w.run_export(out, ["16:9", "9:16"], post=dict(platforms=["youtube", "tiktok"], brand=True, loud=True, review=True))
    wait_job(app, w)
    yt, tk = os.path.join(d, "launch_YouTube.mp4"), os.path.join(d, "launch_TikTok.mp4")
    rv, csvp = os.path.join(d, "launch_YouTube_review.mp4"), os.path.join(d, "launch_YouTube_shotlist.csv")
    for p in (yt, tk, rv, csvp):
        check(os.path.isfile(p), f"missing {os.path.basename(p)}: {sorted(os.listdir(d))}")
    check(not os.path.exists(os.path.join(d, "launch_16x9.mp4")), "the in-between per-shape file was left behind")
    W, H, fps, dur, has_a = B.info(yt)
    W2, H2, *_ = B.info(tk)
    check(W > H and H2 > W2 and has_a, f"shapes {W}x{H} {W2}x{H2}")
    check(abs(dur - (w.project.length + 1.0)) < 0.25, f"intro not added: {dur} vs {w.project.length}")
    f0, f2 = frame_at(yt, 0.4), frame_at(yt, 2.5)
    check(f0 is not None and f0[..., 1].mean() > 200 and f0[..., 2].mean() < 60, "the intro (green) is not first")
    corner = f2[int(H * 0.06):int(H * 0.10), int(W * 0.88):int(W * 0.92)]
    check(corner[..., 2].mean() > 200 and corner[..., 1].mean() < 60, f"no red logo top right: {corner.mean(axis=(0, 1))}")
    L = lufs(yt)
    check(L is not None and abs(L + 14) < 1.5, f"loudness {L}")
    rW, rH, *_ = B.info(rv)
    check(rH == 720, f"review copy height {rH}")
    rows = open(csvp, encoding="utf-8-sig").read()
    check("Al Noor Co." in rows and "00:00:00:00" in rows, "shot list content")
    check(w.recent_out == [yt, tk, rv], f"recent_out {w.recent_out}")
    ok.append(f"MAX EXPORT: YouTube {W}x{H} and TikTok {W2}x{H2}, green intro first, red logo top right, {L:.1f} LUFS, "
              f"review copy {rW}x{rH} + shot list")

    # ---------- brand colour on the first new title
    w.project.texts.clear()
    w.add_text()
    check(w.project.texts[-1].color == "#ffcc00", f"brand colour not used: {w.project.texts[-1].color}")
    ok.append("BRAND: the first title starts in the brand colour")

    # ---------- templates: save here, apply to another video, Undo takes it back
    w.sm.setValue(77)
    w.touch()
    pump(app, 0.3)
    w.project.texts[-1].text = "Episode"
    w.project.texts[-1].start = w.project.length - 1.5       # near the end: stays near the end
    w.project.texts[-1].dur = 1.2
    w.cl.settings = w.capture()
    path = w.save_template("Weekly show")
    check(os.path.isfile(path) and B.list_templates()[0][0] == "Weekly show", "template not saved")
    w.new_project(os.path.join(d, "folder", "clip.mp4"))
    wait_idle(app, w)
    pump(app, 0.5)
    n_before = len(w.project.texts)
    check(w.apply_template(path), "apply_template returned False")
    pump(app, 0.5)
    tx = w.project.texts
    check(len(tx) == 1 and tx[0].text == "Episode" and abs(tx[0].start - (w.project.length - 1.5)) < 0.05,
          f"titles not placed: {[(x.text, x.start) for x in tx]} len {w.project.length}")
    check(w.project.clusters[0].settings.get("smooth") == 77 and w.sm.value() == 77, "template settings not applied")
    w.undo()
    pump(app, 0.4)
    check(len(w.project.texts) == n_before, "Undo did not take the template back")
    ok.append(f"TEMPLATES: saved, applied to a {w.project.length:.1f} s video (title kept 1.5 s from the end, smoothness 77), "
              "one Undo removes it")

    # ---------- review copy from the Business sheet path
    w.make_review(yt)
    wait_job(app, w)
    check(os.path.isfile(os.path.join(d, "launch_YouTube_review.mp4")), "make_review output")
    ok.append("REVIEW: Business > Client review makes a copy of a chosen video")

    # ---------- hours
    from PySide6.QtCore import Qt
    hours = B.Hours(os.path.join(d, "h2.json"))
    hours.add("k", "Launch", 3 * 3600 + 7 * 60)
    hours.save()
    check(B.Hours(os.path.join(d, "h2.json")).rows()[0][2] == 3 * 3600 + 7 * 60, "hours not saved")
    check(B.invoice_line("Launch", 3 * 3600 + 7 * 60, 150, "SAR") == "Launch: 3.25 h x 150 SAR = 487.50 SAR", B.invoice_line("Launch", 11220, 150, "SAR"))
    w._hours_timer.stop()                                    # only the ticks below count (the real timer is 15 s)
    w.hours.d.pop(w.project_key()[0], None)
    w._activity.last = time.monotonic()
    import steady.max_mixin as MM
    real = app.applicationState
    app.applicationState = lambda: Qt.ApplicationActive
    try:
        w._hours_tick(); w._hours_tick()
        w.set_mode("pro"); w._hours_tick(); w.set_mode("max")     # Pro does not count
        w._activity.last = time.monotonic() - 300; w._hours_tick()  # idle does not count
    finally:
        app.applicationState = real
    key, _name = w.project_key()
    check(abs(w.hours.d[key]["seconds"] - 2 * MM.MaxMixin.HOURS_TICK) < 1e-6, f"hours {w.hours.d.get(key)}")
    ok.append("HOURS: counts only in Max, only while active; 3 h 07 min bills as 3.25 h x 150 SAR = 487.50 SAR")

    # ---------- Max batch: the whole edit + the brand
    from PySide6.QtWidgets import QFileDialog
    keep = QFileDialog.getExistingDirectory
    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: os.path.join(d, "folder"))
    try:
        w.batch()
        wait_job(app, w, 600)
    finally:
        QFileDialog.getExistingDirectory = keep
    bo = os.path.join(d, "folder", "Steady", "clip_steady.mp4")
    check(os.path.isfile(bo), "batch output missing")
    bW, bH, _f, bdur, _a = B.info(bo)
    fb = frame_at(bo, 0.3)
    check(bdur > 2.6 and fb[..., 1].mean() > 200, f"batch has no intro: {bdur}")
    ok.append(f"MAX BATCH: a folder video comes out with the intro and logo ({bdur:.1f} s)")

    # ---------- Business sheet: builds in Arabic, every tab
    from steady import i18n
    from steady.business_sheet import BusinessSheet
    i18n.load("ar")
    for tab in range(4):
        sh = BusinessSheet(w, tab)
        sh.show()
        pump(app, 0.4)
        if tab == 0:
            sh.grab().save(os.path.join(SHOTS, "business_ar.png"))
        sh.close()
    i18n.load("en")
    sh = BusinessSheet(w, 1)
    check(sh.tlist.count() >= 1 and sh.tlist.item(0).data(Qt.UserRole), "template list empty in the sheet")
    sh.show(); pump(app, 0.3); sh.grab().save(os.path.join(SHOTS, "business_templates.png")); sh.close()
    from steady.exportsheet import ExportSheet
    es = ExportSheet(w, 6, 1280, 720, out, "youtube", mode="max", store=w.store)
    es.show(); pump(app, 0.4); es.grab().save(os.path.join(SHOTS, "export_max.png")); es.close()
    ok.append("SHEETS: Business (4 tabs, Arabic) and the Max export build; screenshots in " + SHOTS)

    w.shutdown()
    shutil.rmtree(d, ignore_errors=True)
    for line in ok:
        print("ok  ", line)
    print("MAX PASS")


if __name__ == "__main__":
    main()
