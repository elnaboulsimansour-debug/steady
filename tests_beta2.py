"""Beta 1.0 (2): crop tool leaves nothing behind, drop-zone sentences, loaders, light theme, AI page, video
background removal (mattes -> composite -> render), and Report a problem delivered to a (local) Discord webhook."""
import email
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "tools"))
import cv2
import numpy as np

from ui_shots import boot, pump, wait_idle, wait_photo

SAMPLES = os.path.join(ROOT, "assets", "samples")
photo = next((os.path.join(SAMPLES, f) for f in sorted(os.listdir(SAMPLES)) if f.lower().endswith((".jpg", ".png"))), None)
video = next((os.path.join(SAMPLES, f) for f in sorted(os.listdir(SAMPLES)) if f.lower().endswith(".mp4")), None)

# ---- the drop zone says exactly what a drop will do
from steady import dropzone as DZ
c = DZ.count(["a.mp4", "b.MOV", "c.jpg", "d.heic", "e.wav"])
assert c["video"] == 2 and c["photo"] == 1 and c["audio"] == 1 and c["bad"] == ["d.heic"], c
h, d, ok = DZ.sentence(c, "home")
assert ok and "2 videos" in h and "a photo" in h and "new project" in h and "media bin" in d and "d.heic" in d, (h, d)
h, d, ok = DZ.sentence(DZ.count(["x.mp3", "y.wav"]), "home")
assert ok and h == "Join 2 sound files in the Audio studio", h
h, d, ok = DZ.sentence(DZ.count(["x.heic"]), "home")
assert not ok and "can't open" in h, h
h, d, ok = DZ.sentence(DZ.count(["x.wav"]), "studio", has_sound=True)
assert ok and h.startswith("Join a sound file to the end"), h
h, d, ok = DZ.sentence(DZ.count(["x.mp4"]), "editor", has_project=True)
assert ok and h.startswith("Add a video to the end"), h
print("ok   DROP ZONE: counts and sentences for home, editor, timeline, studio; unsupported files flagged before the drop")

# ---- dot fields for the loaders
from steady.loader import dot_field
img = np.zeros((300, 400, 3), np.uint8)
img[:, 200:] = 255
f = dot_field(img, 20, 400)
assert f.shape == (300, 400, 3)
dark, bright = f[:, :200].mean(), f[:, 200:].mean()
assert bright > dark + 40, (dark, bright)
print(f"ok   LOADER: halftone dots grow with brightness (dark half {dark:.0f}, bright half {bright:.0f})")

# ---- report: a fake Discord webhook receives the embed, the details and the screenshot
got = {}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers["Content-Length"])
        data = self.rfile.read(n)
        msg = email.message_from_bytes(b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + data)
        for part in msg.walk():
            if part.get_content_maintype() == "multipart":
                continue
            name = re.search(r'name="([^"]+)"', part["Content-Disposition"]).group(1)
            got[name] = (part.get_filename(), part.get_payload(decode=True))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
from steady import feedback as F
url = f"http://127.0.0.1:{srv.server_port}/api/webhooks/1/test"
hook_backup = open(F.HOOK_FILE, encoding="utf-8").read() if os.path.exists(F.HOOK_FILE) else None
open(F.HOOK_FILE, "w").write(F.encode_hook(url) + "\n")
assert F.hook_url() == url
F.remote_hook_url = lambda timeout=8: ""            # never reach the real repository's link from a test
assert F._parse_hook(["# comment", F.encode_hook("https://discord.com/api/webhooks/42/x_y-Z")]) == \
    "https://discord.com/api/webhooks/42/x_y-Z"
assert F._parse_hook(["https://evil.example.com/api/webhooks/1/a"]) == "", "only Discord links are accepted"
real = "https://discord.com/api/webhooks/123456/abc-DEF_9"
assert F.encode_hook(real) != real and real not in F.encode_hook(real)

app, w = boot((1400, 860), lang="en")
pump(app, 0.5)
try:
    dlg = F.ReportDialog(w, error='Traceback\n  File "C:\\Users\\Someone\\x.py"\nValueError: boom')
    dlg.what.setPlainText("Export stopped at 40 percent.")
    dlg.contact.setText("someone#1")
    dlg.go()
    t = time.time()
    while not dlg.sent and time.time() - t < 15:
        pump(app, 0.1)
    assert dlg.sent, "report not sent"
    p = json.loads(got["payload_json"][1])
    e = p["embeds"][0]
    assert e["description"] == "Export stopped at 40 percent." and any(f_["value"] == "someone#1" for f_ in e["fields"])
    tech = got["files[0]"][1].decode()
    assert "Someone" not in tech and "<you>" in tech, "user name not taken out"
    assert got["files[1]"][1][:3] == b"\xff\xd8\xff", "screenshot is not a JPEG"
    d2 = F.ReportDialog(w)
    d2.what.setPlainText("again")
    d2._sync()
    assert not d2.b_send.isEnabled(), "a second report within a minute was allowed"
    print("ok   REPORT: description, contact, error, redacted details and a JPEG screenshot reach the webhook; one a minute")
finally:
    if hook_backup is not None:
        open(F.HOOK_FILE, "w", encoding="utf-8").write(hook_backup)
    else:
        os.remove(F.HOOK_FILE)
    F._last_sent[0] = 0.0

# ---- crop: open it, leave without touching -> no frame left, no crop stored
if photo:
    w.open_paths([photo], "home")
    wait_photo(app, w)
    pump(app, 1.2)
    from steady.photo_panel import TABS
    pp = w.photo_p
    pp.show_tab(TABS.index("GEOM"))
    pp.b_crop.setChecked(True)
    pump(app, 0.2)
    assert w.pv.crop == (0.0, 0.0, 1.0, 1.0), w.pv.crop
    pp.show_tab(TABS.index("LIGHT"))
    pump(app, 0.2)
    assert w.pv.crop is None and not pp.b_crop.isChecked(), "crop frame stayed after leaving the tab"
    assert not w.photo_edit().geom.crop, "a crop was stored without any change"
    # Esc puts back the crop that was there
    pp.show_tab(TABS.index("GEOM"))
    pp.b_crop.setChecked(True)
    w._photo_crop_changed(0.1, 0.1, 0.8, 0.8)
    w.pv.cropCancel.emit()
    pump(app, 0.2)
    assert w.pv.crop is None and not w.photo_edit().geom.crop, "Esc did not cancel the crop"
    print("ok   CROP: leaving the tool untouched leaves no frame and no crop; Esc cancels a drag")
    # the AI page for photos
    w.set_mode("pro")                    # Pro shows every AI card (Simple shows the everyday ones: tests_beta3)
    w.rail_picked("ai")
    pump(app, 0.5)
    assert {"cutout", "portrait", "remove", "select", "autolight"} <= set(w.ai_p.cards), list(w.ai_p.cards)
    w.go_home()
    pump(app, 0.5)

# ---- video background removal: mattes made once, then composite in the render path
from steady import video_bg as VB
if video:
    w.open_paths([video], "home")
    wait_idle(app, w)
    pump(app, 1.0)
    st = w.st
    n = st.n
    fake = np.zeros((n, 90, 160), np.uint8)
    fake[:, 20:70, 50:110] = 255                     # a "subject" box in the middle
    np.save(VB.matte_path(st.path), fake)
    VB._open.clear()
    w.set_mode("pro")                    # Pro shows every AI card (Simple shows the everyday ones: tests_beta3)
    w.store.set("adv_tools", True)       # branch + astext live behind Settings > Advanced tools (Beta 1.0)
    w.rail_picked("ai")
    pump(app, 0.5)
    assert {"ghost", "pacing", "vibe", "formats", "branch", "astext", "bg_video", "captions", "voice"} <= set(w.ai_p.cards)
    w.ai_bg_changed(dict(mode="colour", colour="#00b140", amount=70, image=""))
    pump(app, 0.5)
    plan = w.st.plan_ if w.st.plan_ is not None else None
    from steady.app import plan_from_settings
    from steady.core import FrameSource
    pl = plan_from_settings(st, dict(w.capture()), None)
    assert pl.bg is not None and pl.bg[1] == "colour"
    fs = FrameSource(st.read_path)
    fr = st.render(3, fs, pl)
    hh, ww = fr.shape[:2]
    corner = fr[int(hh * 0.05), int(ww * 0.05)].astype(int)
    assert abs(corner[1] - 0xb1) < 25 and abs(corner[0] - 0x40) < 25 and corner[2] < 40, f"background not green: {corner}"
    w.ai_bg_changed(dict(mode="off"))
    pl = plan_from_settings(st, dict(w.capture()), None)
    assert pl.bg is None
    VB.forget(st.path)
    print("ok   VIDEO BACKGROUND: stored mattes replace the background in the render path; Off puts it back")
    w.go_home()
    pump(app, 0.3)

# ---- light theme: every colour token exists and text reads on the surfaces
from steady import theme as T
T.apply("light")
assert T.is_light() and T.NAME == "light"


def lum(hx):
    q = [int(hx[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    q = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in q]
    return 0.2126 * q[0] + 0.7152 * q[1] + 0.0722 * q[2]


def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


assert contrast(T.TEXT, T.BG) > 12 and contrast(T.MUTED, T.PANEL) > 4.5 and contrast(T.ON, T.GREEN) > 3.0, \
    (contrast(T.TEXT, T.BG), contrast(T.MUTED, T.PANEL), contrast(T.ON, T.GREEN))
msg = (f"ok   LIGHT THEME: text {contrast(T.TEXT, T.BG):.1f}:1, muted {contrast(T.MUTED, T.PANEL):.1f}:1, "
       f"on green {contrast(T.ON, T.GREEN):.1f}:1; old 'ember' settings open in Dark")
assert T.apply("ember") == "dark"                   # the retired theme lands on Dark
print(msg)

# ---- updates install by themselves; the restart waits when work is open
from steady import updater as U
store = w.store
store.set("update_check", True)
store.set("update_last", time.time() - 20 * 60)
assert U.due(store), "a start 20 minutes after the last check should check again"
store.set("update_last", time.time() - 60)
assert not U.due(store), "two checks within a minute"
calls = {"restart": 0, "install": 0}
real = (U.download, U.install_app, U.restart, U.plan)
U.download = lambda item, prog=None, cancel=None: (prog and prog(1.0), "/tmp/fake.zip")[1]
U.install_app = lambda path, ver: calls.__setitem__("install", calls["install"] + 1)
U.restart = lambda: calls.__setitem__("restart", calls["restart"] + 1)
U.plan = lambda info: "app"
try:
    info = dict(version="1.0.0-beta.9", notes="x", page="", requires=[], app=dict(name="a.zip", url="u", size=1, sha256="0"),
                setup=None, mac=None)
    bar = w.update_bar
    w.go_home(); pump(app, 0.3)
    bar.manual, bar.report = False, None
    bar._on_found(info, "")
    t0 = time.time()
    while calls["restart"] == 0 and time.time() - t0 < 12:
        pump(app, 0.2)
    assert calls["install"] == 1, "the update was not installed by itself"
    assert calls["restart"] == 1, "nothing was open, but Steady did not restart into the update"
    # with a video open, it installs but does not restart by itself
    calls.update(restart=0, install=0)
    from steady.update_ui import UpdateBar
    bar2 = UpdateBar(w)
    if video:
        w.open_paths([video], "home"); wait_idle(app, w); pump(app, 0.5)
    else:
        w.stack.setCurrentIndex(1)
    bar2._on_found(info, "")
    t0 = time.time()
    while calls["install"] == 0 and time.time() - t0 < 8:
        pump(app, 0.2)
    pump(app, 6.5)
    assert calls["install"] == 1 and calls["restart"] == 0, calls
    assert "next time" in bar2.text.text(), bar2.text.text()
    print("ok   UPDATES: checked at every start, installed by themselves, restart on its own only when nothing is open")
finally:
    U.download, U.install_app, U.restart, U.plan = real

w.shutdown()
print("BETA 2 PASS")
