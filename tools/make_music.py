"""Steady's own music and sound effects, composed in code (so they are Steady's to give away: no licence, no
attribution needed). Writes assets/music/*.m4a and assets/sfx/*.m4a.

  python tools/make_music.py

Each track is a short loopable piece (about 64 s) in one mood. They are simple on purpose: beds under a voice or a
montage, not songs. Change a recipe below and run again to make new ones."""
import json
import os
import subprocess
import sys
import tempfile
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
SR = 44100
RNG = np.random.default_rng(11)


def midi(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def env(n, a=0.01, d=0.2, s=0.6, r=0.3, length=None):
    length = length or n
    t = np.arange(n) / SR
    e = np.ones(n) * s
    ai, di = int(a * SR), int(d * SR)
    e[:ai] = np.linspace(0, 1, ai, endpoint=False) if ai else e[:ai]
    if di:
        e[ai:ai + di] = np.linspace(1, s, min(di, max(0, n - ai)) or 1)[:max(0, min(di, n - ai))]
    ri = int(r * SR)
    if ri and n > ri:
        e[-ri:] *= np.linspace(1, 0, ri)
    return e


def lowpass(x, cut):
    """One-pole low-pass, run twice (12 dB/octave): soft and cheap."""
    a = np.exp(-2 * np.pi * cut / SR)
    from scipy.signal import lfilter
    y = lfilter([1 - a], [1, -a], x)
    return lfilter([1 - a], [1, -a], y)


def highpass(x, cut):
    return x - lowpass(x, cut)


def osc(kind, f, n, detune=0.0):
    t = np.arange(n) / SR
    ph = 2 * np.pi * f * (1 + detune) * t
    if kind == "sine":
        return np.sin(ph)
    if kind == "tri":
        return 2 / np.pi * np.arcsin(np.sin(ph))
    if kind == "saw":
        return 2 * ((f * (1 + detune) * t) % 1.0) - 1
    if kind == "square":
        return np.sign(np.sin(ph)) * 0.6
    raise ValueError(kind)


def note(kind, f, dur, vel=0.5, a=0.01, d=0.25, s=0.5, r=0.25, cut=None, detune=0.004):
    n = int(dur * SR)
    x = osc(kind, f, n) + (osc(kind, f, n, detune) if kind in ("saw", "square") else 0)
    if cut:
        x = lowpass(x, cut)
    return x * env(n, a, d, s, r) * vel


def pluck(f, dur, vel=0.5, bright=3000):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = (osc("saw", f, n) * 0.6 + osc("tri", f * 2, n) * 0.3) * np.exp(-t * 5.5)
    return lowpass(x, bright) * vel


def piano(f, dur, vel=0.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = sum(np.sin(2 * np.pi * f * k * t) / k ** 1.6 * np.exp(-t * (1.6 + k * 0.9)) for k in range(1, 7))
    return x * vel * np.minimum(1, t * 300)


def kick(vel=1.0):
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = 48 + 110 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7.5) * vel


def snare(vel=0.6):
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    noise = highpass(RNG.standard_normal(n), 1200) * np.exp(-t * 16)
    tone = np.sin(2 * np.pi * 190 * t) * np.exp(-t * 22)
    return (noise * 0.7 + tone * 0.5) * vel


def clap(vel=0.5):
    n = int(0.25 * SR)
    t = np.arange(n) / SR
    e = sum(np.exp(-np.maximum(0, t - d) * 40) * (t >= d) for d in (0, 0.011, 0.022))
    return lowpass(highpass(RNG.standard_normal(n), 900), 5000) * e * vel * 0.6


def hat(vel=0.25, open_=False):
    n = int((0.25 if open_ else 0.06) * SR)
    t = np.arange(n) / SR
    return highpass(RNG.standard_normal(n), 7000) * np.exp(-t * (12 if open_ else 60)) * vel


def sub808(f, dur, vel=0.8):
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.sin(2 * np.pi * f * t + 2 * np.exp(-t * 30))
    return np.tanh(x * 1.6) * np.exp(-t * 1.3) * vel


def place(buf, x, t, pan=0.0):
    i = int(t * SR)
    if i >= len(buf):
        return
    x = x[:len(buf) - i]
    buf[i:i + len(x), 0] += x * (1 - max(0, pan))
    buf[i:i + len(x), 1] += x * (1 + min(0, pan))


def reverb(buf, mix=0.25, length=2.2):
    from scipy.signal import fftconvolve
    n = int(length * SR)
    t = np.arange(n) / SR
    out = buf.copy()
    for ch in range(2):
        ir = RNG.standard_normal(n) * np.exp(-t * 3.2 / length)
        ir = lowpass(ir, 5000)
        ir /= np.sqrt((ir ** 2).sum()) + 1e-9
        out[:, ch] = buf[:, ch] + fftconvolve(buf[:, ch], ir)[:len(buf)] * mix * 4
    return out


CHORDS = {"I": 0, "ii": 2, "iii": 4, "IV": 5, "V": 7, "vi": 9}


def triad(root, deg, minor=None):
    r = root + CHORDS[deg]
    m = deg in ("ii", "iii", "vi") if minor is None else minor
    return [r, r + (3 if m else 4), r + 7]


def track(bpm, bars, prog, root, parts, seconds=64):
    """parts: names of the layers to play. Returns a stereo float buffer."""
    beat = 60 / bpm
    total = int(seconds * SR)
    buf = np.zeros((total, 2))
    bar_len = beat * 4
    nbars = int(seconds / bar_len)
    for b in range(nbars):
        t0 = b * bar_len
        ch = triad(root, prog[b % len(prog)])
        sec = b / max(1, nbars - 1)
        build = b >= 4                                    # the first 4 bars are the intro: fewer layers
        if "pad" in parts:
            for k, m in enumerate(ch):
                place(buf, note("saw", midi(m), bar_len + 0.3, 0.06, a=0.6, d=0.5, s=0.8, r=0.6, cut=1400), t0, (k - 1) * 0.5)
        if "piano" in parts:
            for k in range(8 if build else 4):
                m = ch[(k * 2) % 3] + (12 if k % 4 == 3 else 0)
                place(buf, piano(midi(m + 12), beat * 1.8, 0.16), t0 + k * beat / (2 if build else 1), 0.2 * ((k % 2) * 2 - 1))
        if "arp" in parts and build:
            for k in range(16):
                m = ch[k % 3] + 24 + (12 if k % 8 >= 6 else 0)
                place(buf, pluck(midi(m), beat * 0.6, 0.07, 3500), t0 + k * beat / 4, 0.35 * ((k % 2) * 2 - 1))
        if "pluck" in parts:
            for k in range(8):
                if k in (1, 3, 4, 6, 7):
                    m = ch[k % 3] + 12
                    place(buf, pluck(midi(m), beat * 0.9, 0.11, 2400), t0 + k * beat / 2, 0.25)
        if "bass" in parts:
            for k in range(4 if not build else 8):
                place(buf, note("saw", midi(ch[0] - 24), beat / (1 if not build else 2) * 0.9, 0.22, a=0.005, d=0.15, s=0.6,
                                r=0.05, cut=420), t0 + k * beat / (1 if not build else 2))
        if "808" in parts:
            for k, d in ((0, 1.5), (1.5, 1.0), (2.75, 1.25)):
                place(buf, sub808(midi(ch[0] - 24), beat * d, 0.5), t0 + k * beat)
        if "strings" in parts:
            for k, m in enumerate(ch + [ch[0] + 12]):
                vel = 0.035 + 0.05 * sec
                place(buf, note("saw", midi(m), bar_len + 0.5, vel, a=1.0, d=0.3, s=0.9, r=0.8, cut=1800 + 1500 * sec), t0,
                      (k - 1.5) * 0.35)
        if "drums" in parts and build:
            for k in range(4):
                place(buf, kick(0.9 if k in (0, 2) else 0.0), t0 + k * beat)
                if k in (1, 3):
                    place(buf, snare(0.45), t0 + k * beat)
            for k in range(8):
                place(buf, hat(0.16 if k % 2 else 0.1), t0 + k * beat / 2, 0.3)
        if "lofi_drums" in parts:
            swing = beat * 0.08
            for k in range(4):
                if k in (0, 2):
                    place(buf, kick(0.7), t0 + k * beat + (0.03 if k == 2 else 0))
                if k in (1, 3) and build:
                    place(buf, snare(0.3), t0 + k * beat)
            for k in range(8):
                place(buf, hat(0.09), t0 + k * beat / 2 + (swing if k % 2 else 0), -0.3)
        if "four" in parts and build:
            for k in range(4):
                place(buf, kick(0.95), t0 + k * beat)
                place(buf, hat(0.13, open_=True), t0 + k * beat + beat / 2, 0.2)
                if k in (1, 3):
                    place(buf, clap(0.5), t0 + k * beat)
        if "trap" in parts and build:
            place(buf, kick(0.8), t0)
            place(buf, kick(0.6), t0 + beat * 2.5)
            for k in (1, 3):
                place(buf, clap(0.55), t0 + k * beat)
            for k in range(16 if b % 2 else 12):
                step = beat / 4 if k < 12 else beat / 8
                place(buf, hat(0.11), t0 + (k * beat / 4 if k < 12 else 3 * beat + (k - 12) * step), 0.25)
        if "boom" in parts and b % 4 == 0 and b:
            n = int(2.5 * SR)
            tt = np.arange(n) / SR
            boom = np.sin(2 * np.pi * (40 + 30 * np.exp(-tt * 4)) * tt) * np.exp(-tt * 1.6) * 0.6
            place(buf, boom, t0)
    if "vinyl" in parts:
        crackle = (RNG.random(total) > 0.9993) * RNG.standard_normal(total) * 0.25
        hiss = lowpass(RNG.standard_normal(total), 3000) * 0.006
        buf[:, 0] += crackle + hiss
        buf[:, 1] += np.roll(crackle, 37) + hiss
    buf = reverb(buf, 0.22 if "pad" in parts or "strings" in parts else 0.12)
    if "lofi_drums" in parts or "vinyl" in parts:                       # warm, a bit dull
        buf = np.stack([lowpass(buf[:, 0], 4200), lowpass(buf[:, 1], 4200)], 1)
    fade = int(2.0 * SR)                                                 # gentle ends; the editor loops and fades too
    buf[:int(0.05 * SR)] *= np.linspace(0, 1, int(0.05 * SR))[:, None]
    buf[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return buf


TRACKS = [
    # file, name, mood (shown under the name), bpm, progression, root (MIDI), layers
    ("sunrise", "Sunrise", "Warm and hopeful", 92, ["I", "V", "vi", "IV"], 60, ["pad", "piano", "drums", "bass"]),
    ("drive", "Night drive", "Synthwave, steady pulse", 108, ["vi", "IV", "I", "V"], 57, ["pad", "arp", "bass", "drums"]),
    ("lofi", "Lo-fi study", "Dusty, relaxed", 78, ["ii", "V", "I", "vi"], 62, ["piano", "lofi_drums", "bass", "vinyl"]),
    ("upbeat", "Good day", "Bright pop", 120, ["I", "V", "vi", "IV"], 64, ["pluck", "four", "bass", "pad"]),
    ("epic", "Big reveal", "Cinematic build", 70, ["vi", "IV", "I", "V"], 57, ["strings", "boom", "piano"]),
    ("business", "Clean start", "Light, for products and companies", 100, ["I", "vi", "IV", "V"], 62, ["pluck", "piano", "drums", "bass"]),
    ("trap", "Street", "Trap, heavy 808", 140, ["vi", "vi", "IV", "V"], 57, ["808", "trap", "pad"]),
    ("calm", "Still water", "Calm ambient", 60, ["I", "IV", "vi", "IV"], 60, ["pad", "piano"]),
]


def sfx():
    out = {}
    n = lambda s: int(s * SR)  # noqa: E731

    def t_(s):
        return np.arange(n(s)) / SR
    t = t_(0.9)
    out["whoosh"] = lowpass(RNG.standard_normal(len(t)), 600 + 3000 * np.sin(np.pi * t / 0.9).mean()) * np.sin(np.pi * t / 0.9) ** 2 * 0.9
    t = t_(2.2)
    riser = lowpass(RNG.standard_normal(len(t)), 2500) * (t / 2.2) ** 2 + np.sin(2 * np.pi * np.cumsum(200 + 900 * (t / 2.2) ** 2) / SR) * 0.25 * (t / 2.2)
    out["riser"] = riser * 0.7
    t = t_(1.6)
    out["impact"] = (np.sin(2 * np.pi * (45 + 60 * np.exp(-t * 6)) * t) * np.exp(-t * 2.5)
                     + lowpass(RNG.standard_normal(len(t)), 1500) * np.exp(-t * 9) * 0.6)
    t = t_(0.18)
    out["pop"] = np.sin(2 * np.pi * (400 + 900 * np.exp(-t * 40)) * t) * np.exp(-t * 30) * 0.8
    t = t_(0.05)
    out["click"] = highpass(RNG.standard_normal(len(t)), 2000) * np.exp(-t * 160) * 0.7
    t = t_(1.4)
    out["ding"] = sum(np.sin(2 * np.pi * 1320 * k * t) / k ** 2 * np.exp(-t * (3 + k)) for k in (1, 2.76, 5.4)) * 0.5
    t = t_(0.35)
    shut = highpass(RNG.standard_normal(len(t)), 1500) * (np.exp(-t * 60) + 0.8 * np.exp(-np.maximum(0, t - 0.12) * 60) * (t > 0.12))
    out["shutter"] = shut * 0.6
    t = t_(0.5)
    out["notify"] = (np.sin(2 * np.pi * 880 * t) * (t < 0.2) + np.sin(2 * np.pi * 1320 * t) * (t >= 0.2)) * np.exp(-((t % 0.2) * 12)) * 0.4
    t = t_(0.45)
    out["swipe"] = highpass(RNG.standard_normal(len(t)), 2500) * np.sin(np.pi * t / 0.45) ** 3 * 0.5
    t = t_(0.6)
    g = np.sign(np.sin(2 * np.pi * 220 * t)) * (RNG.random(len(t)) > 0.5)
    out["glitch"] = g * ((t * 20).astype(int) % 2) * 0.25
    clicks = np.zeros(n(1.2))
    for k in range(9):
        i = int((0.04 + k * 0.12 + RNG.random() * 0.03) * SR)
        c = highpass(RNG.standard_normal(n(0.03)), 2500) * np.exp(-np.arange(n(0.03)) / SR * 140)
        clicks[i:i + len(c)] += c[:len(clicks) - i]
    out["typing"] = clicks * 0.6
    t = t_(0.7)
    out["swoosh_down"] = lowpass(RNG.standard_normal(len(t)), 3000) * np.exp(-t * 4) * np.minimum(1, t * 40) * 0.6
    return out


SFX_NAMES = {"whoosh": "Whoosh", "riser": "Riser", "impact": "Impact", "pop": "Pop", "click": "Click", "ding": "Ding",
             "shutter": "Camera shutter", "notify": "Notification", "swipe": "Swipe", "glitch": "Glitch", "typing": "Typing",
             "swoosh_down": "Drop"}


def write_m4a(buf, path, kbps=128):
    buf = buf / max(1e-6, np.abs(buf).max()) * 0.89
    from steady.core import ffmpeg_path
    with tempfile.TemporaryDirectory() as d:
        wp = os.path.join(d, "x.wav")
        with wave.open(wp, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((np.clip(buf, -1, 1) * 32767).astype("<i2").tobytes())
        subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-i", wp, "-c:a", "aac", "-b:a", f"{kbps}k", path], check=True)


def main():
    mdir, sdir = os.path.join(ROOT, "assets", "music"), os.path.join(ROOT, "assets", "sfx")
    os.makedirs(mdir, exist_ok=True)
    os.makedirs(sdir, exist_ok=True)
    index = []
    for key, name, mood, bpm, prog, root, parts in TRACKS:
        buf = track(bpm, 0, prog, root, parts)
        write_m4a(buf, os.path.join(mdir, key + ".m4a"))
        index.append(dict(key=key, name=name, mood=mood, bpm=bpm))
        print("music", key)
    json.dump(index, open(os.path.join(mdir, "index.json"), "w"), indent=1)
    sx = []
    for key, x in sfx().items():
        x = np.asarray(x, float)
        write_m4a(np.stack([x, x], 1), os.path.join(sdir, key + ".m4a"), 96)
        sx.append(dict(key=key, name=SFX_NAMES[key]))
    json.dump(sx, open(os.path.join(sdir, "index.json"), "w"), indent=1)
    print("sfx", len(sx))


if __name__ == "__main__":
    main()
