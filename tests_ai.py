"""7.0 AI features: voice clean-up (GTCRN), auto captions, smooth slow motion (optical flow), background removal.

QT_QPA_PLATFORM=offscreen python tests_ai.py"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

ok = []


def check(cond, what):
    assert cond, what
    ok.append(what)


# ------------------------------------------------------------------ voice clean-up
from scipy.io import wavfile  # noqa: E402
from steady import voice_ai as V  # noqa: E402
check(V.available(), "the voice model ships with Steady (assets/models/gtcrn_voice.onnx)")
sr, x = wavfile.read(os.path.join(HERE, "tests_data", "noisy_speech.wav"))
x = x.astype(np.float32) / (32768.0 if np.abs(x).max() > 2 else 1.0)
x48 = V._resample(x, sr, 48000)
t0 = time.time()
y = V.clean(np.stack([x48, x48], 1), 48000)
dt = time.time() - t0
check(y.shape == (len(x48), 2), "stereo in, stereo out, same length")
noise_in = float(np.sqrt(np.mean(x48[:int(0.3 * 48000)] ** 2)))
noise_out = float(np.sqrt(np.mean(y[:int(0.3 * 48000), 0] ** 2)))
check(noise_out < noise_in / 4, f"background noise before the voice drops {noise_in / max(noise_out, 1e-9):.1f}x")
speech_in = float(np.sqrt(np.mean(x48 ** 2)))
speech_out = float(np.sqrt(np.mean(y[:, 0] ** 2)))
check(speech_out > speech_in * 0.5, "the voice itself is kept")
check(dt < len(x48) / 48000, f"faster than real time ({dt:.1f} s for {len(x48) / 48000:.1f} s)")
from steady import audio_fx as A  # noqa: E402
check("ai_voice" in A.CATALOGUE and A.CATALOGUE["ai_voice"][1] == "Fix", "AI voice clean-up is in the Audio studio's Fix tools")

# ------------------------------------------------------------------ captions
from steady import transcript as TR  # noqa: E402
words = [("Hello", 0.0, 0.3), ("everyone,", 0.32, 0.7), ("welcome", 0.75, 1.1), ("to", 1.12, 1.2), ("the", 1.22, 1.3),
         ("channel.", 1.32, 1.8), ("Today", 2.9, 3.2), ("we", 3.25, 3.35), ("are", 3.4, 3.5), ("going", 3.55, 3.8),
         ("to", 3.82, 3.9), ("stabilise", 3.95, 4.5), ("a", 4.52, 4.55), ("very", 4.6, 4.8), ("shaky", 4.85, 5.2),
         ("video", 5.25, 5.6), ("in", 5.62, 5.7), ("one", 5.75, 5.9), ("click.", 5.95, 6.4)]
lines = TR.caption_lines(words)
check(len(lines) >= 3 and lines[0][0] == "Hello everyone," and lines[1][0] == "welcome to the channel.",
      f"speech splits into caption lines, breaking after a comma: {[x[0] for x in lines]}")
check(all(len(t.split()) >= 2 for t, a, b in lines), "no caption is a lone word")
check(all(len(t) <= 40 for t, a, b in lines), "no caption line is too long to read")
check(all(lines[i][2] <= lines[i + 1][1] for i in range(len(lines) - 1)), "captions never overlap")
check(any(abs(a_ - 2.9) < 1e-6 for _t, a_, _b in lines), "a pause starts a new caption")
check(TR.pick_model("auto", "en") == "base.en" and TR.pick_model("auto", "ar") == "small",
      "the speech model is multilingual whenever the interface is not English")

from PySide6.QtWidgets import QApplication  # noqa: E402
from ui_shots import boot, pump  # noqa: E402
app, w = boot((1400, 900))
pump(app, 0.5)
w.new_project(os.path.join(HERE, "assets", "samples", "sample_video.mp4"))
t0 = time.time()
while w.busy and time.time() - t0 < 180:
    QApplication.processEvents()
    time.sleep(0.02)
pump(app, 0.5)
path = w.project.clusters[0].take.path
w.transcripts[path] = TR.ScriptTranscriber({path: words})(path)
w.make_captions()
pump(app, 0.3)
caps = [t for t in w.project.texts if t.preset == "caption"]
check(len(caps) == len(lines), f"Captions adds one title per line ({len(caps)})")
check(all(t.style == "box" and abs(t.y - 0.86) < 1e-6 for t in caps), "captions get the Captions style, low in the frame")
w.make_captions()
check(len([t for t in w.project.texts if t.preset == "caption"]) == len(lines), "making captions again replaces them")
w.undo_any()
pump(app, 0.2)
check(len([t for t in w.project.texts if t.preset == "caption"]) == len(lines), "undo steps back one captions run")
w.shutdown()

# ------------------------------------------------------------------ smooth slow motion
from steady.interp import FlowInterp  # noqa: E402
rng = np.random.RandomState(1)
bg = cv2.GaussianBlur(rng.randint(0, 90, (360, 640, 3)).astype(np.uint8), (0, 0), 2)
tex = cv2.GaussianBlur(rng.randint(120, 255, (80, 80, 3)).astype(np.uint8), (0, 0), 1.5)
a, b = bg.copy(), bg.copy()
a[140:220, 280:360] = tex                      # a bright object moves 28 px between two frames
b[140:220, 308:388] = tex
mid = FlowInterp().frame(0, a, b, 0.5)
row = mid[150:210].astype(np.float32).mean(axis=(0, 2))
cols = np.where(row > 140)[0]
centre = (cols.min() + cols.max()) / 2 if len(cols) else -1
check(abs(centre - 334) < 6, f"an in-between frame puts the moving object half way (centre x {centre:.0f}, expected 334)")
blend = cv2.addWeighted(a, 0.5, b, 0.5, 0)
edge_f = np.abs(np.diff(mid[150:210, 270:400].astype(np.float32).mean(axis=(0, 2)))).max()
edge_b = np.abs(np.diff(blend[150:210, 270:400].astype(np.float32).mean(axis=(0, 2)))).max()
check(edge_f > edge_b * 1.3, "the flow frame keeps a crisp edge where a cross-fade shows a double one")

# ------------------------------------------------------------------ background removal
from steady import bgremove as BG  # noqa: E402
if BG.available():
    img = cv2.imread(os.path.join(HERE, "assets", "samples", "sample_photo.jpg"))
    al = BG.alpha(img)
    check(al.shape == img.shape[:2] and 0.0 <= al.min() and al.max() <= 1.0, "the matte is full resolution, 0..1")
    rgba = BG.cutout(img, al)
    check(rgba.shape[2] == 4, "Cut out writes an image with a transparent background")
else:
    ok.append("background remover: model not on this computer (it downloads on first use) - skipped")
check(BG.URL.startswith("https://github.com/danielgatis/rembg/releases/"), "the background model comes from rembg's releases")

for line in ok:
    print("ok  ", line)
print("AI PASS")
