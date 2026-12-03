"""Steady's audio engine: load / save any audio (or a video's sound), one-click processing, analysis.

Audio lives in memory as float32 stereo at 48 kHz, shape (n, 2). Processing runs through FFmpeg's audio filters
(the same FFmpeg Steady exports with) or numpy where that sounds better (reverbs, fades, karaoke, lo-fi crackle):

  Fix        Clean voice, Remove noise, Remove hum, Remove clicks, Fix clipping, De-ess, Remove silence
  Loudness   YouTube/Instagram/TikTok -14 LUFS, Podcast -16, Broadcast -23, Peak normalise   (two-pass EBU R128)
  Voice      Podcast, Radio, Phone, Walkie-talkie, Megaphone, Deep, Chipmunk, Robot, Underwater, Vintage mic
  Space      Room, Hall, Cathedral, Plate, Echo                                              (convolution reverb)
  Music      Bass boost, Bright, Lo-fi, Slowed + reverb, Sped up, 8D, Remove vocals, Vocals only, Wide, Mono
  Edit       Fade in / out, Gain, Reverse, Silence, Speed (pitch kept), Pitch (tempo kept)

Analysis: waveform peaks, spectrogram, integrated loudness / true peak / range, tempo and beat positions.
"""
import json
import math
import os
import re
import subprocess

import numpy as np

SR = 48000
_NOWIN = 0x08000000 if os.name == "nt" else 0


def ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:          # noqa
        return "ffmpeg"


class NoAudio(RuntimeError):
    pass


# ============================================================================ load / save
def load(path, start=None, dur=None):
    """Any file FFmpeg can read (audio, or the sound of a video) -> float32 (n, 2) at 48 kHz."""
    cmd = [ffmpeg(), "-v", "error"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-i", path, "-vn", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    out = subprocess.run(cmd, capture_output=True, creationflags=_NOWIN)
    if out.returncode != 0 and not out.stdout:
        if b"does not contain any stream" in out.stderr or b"matches no streams" in out.stderr:
            raise NoAudio("This file has no sound.")
        raise RuntimeError(out.stderr.decode("utf-8", "replace").strip()[-300:] or "could not read the audio")
    a = np.frombuffer(out.stdout, np.float32)
    return a[: len(a) // 2 * 2].reshape(-1, 2).copy()


FORMATS = {"wav": ["-c:a", "pcm_s16le"], "flac": ["-c:a", "flac"], "mp3": ["-c:a", "libmp3lame", "-b:a", "256k"],
           "m4a": ["-c:a", "aac", "-b:a", "256k"]}


def save(path, buf):
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "wav"
    args = FORMATS.get(ext, FORMATS["wav"])
    cmd = [ffmpeg(), "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-"] + args + [path]
    p = subprocess.run(cmd, input=np.ascontiguousarray(buf, np.float32).tobytes(), capture_output=True,
                       creationflags=_NOWIN)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode("utf-8", "replace").strip()[-300:])
    return path


def run_chain(buf, chain):
    """Pass audio through an FFmpeg -af chain; returns new audio (its length may differ)."""
    if not chain:
        return buf
    cmd = [ffmpeg(), "-v", "error", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-", "-af", chain,
           "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    p = subprocess.run(cmd, input=np.ascontiguousarray(buf, np.float32).tobytes(), capture_output=True,
                       creationflags=_NOWIN)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode("utf-8", "replace").strip()[-300:] or "audio filter failed")
    a = np.frombuffer(p.stdout, np.float32)
    return a[: len(a) // 2 * 2].reshape(-1, 2).copy()


# ============================================================================ analysis
def loudness(buf):
    """Integrated loudness (LUFS), loudness range (LU) and true peak (dBTP), measured with EBU R128."""
    if len(buf) < SR // 2:
        return dict(lufs=float("nan"), lra=float("nan"), peak=float("nan"))
    cmd = [ffmpeg(), "-v", "info", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-",
           "-af", "loudnorm=print_format=json", "-f", "null", "-"]
    p = subprocess.run(cmd, input=np.ascontiguousarray(buf, np.float32).tobytes(), capture_output=True,
                       creationflags=_NOWIN)
    txt = p.stderr.decode("utf-8", "replace")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", txt, re.S)
    if not m:
        return dict(lufs=float("nan"), lra=float("nan"), peak=float("nan"))
    d = json.loads(m.group(0))
    f = lambda k: float(d.get(k, "nan")) if d.get(k) not in ("-inf", "inf") else float("-inf")   # noqa: E731
    return dict(lufs=f("input_i"), lra=f("input_lra"), peak=f("input_tp"), thresh=f("input_thresh"), raw=d)


def normalize_lufs(buf, target=-14.0, tp=-1.0, lra=11.0):
    """Two-pass loudness normalisation (measure, then apply exactly) - what platforms ask for."""
    m = loudness(buf)
    if not math.isfinite(m.get("lufs", float("nan"))):
        return buf
    d = m["raw"]
    chain = (f"loudnorm=I={target}:TP={tp}:LRA={lra}:measured_I={d['input_i']}:measured_TP={d['input_tp']}:"
             f"measured_LRA={d['input_lra']}:measured_thresh={d['input_thresh']}:offset={d.get('target_offset', 0)}:"
             f"linear=true,aresample={SR}")
    out = run_chain(buf, chain)
    return out[: len(buf)] if len(out) >= len(buf) else np.pad(out, ((0, len(buf) - len(out)), (0, 0)))


def peaks(buf, a, b, cols):
    """(lo, hi, rms) per column for drawing the waveform between samples a and b."""
    a, b = max(0, int(a)), min(len(buf), int(b))
    cols = max(1, int(cols))
    if b <= a:
        z = np.zeros(cols, np.float32)
        return z, z, z
    mono = buf[a:b].mean(axis=1)
    n = len(mono)
    edges = np.linspace(0, n, cols + 1).astype(np.int64)
    lo, hi, rms = np.zeros(cols, np.float32), np.zeros(cols, np.float32), np.zeros(cols, np.float32)
    if n >= cols:
        step = n // cols
        m = mono[: step * cols].reshape(cols, step)
        lo, hi = m.min(axis=1), m.max(axis=1)
        rms = np.sqrt((m * m).mean(axis=1))
    else:
        idx = np.clip(((edges[:-1] + edges[1:]) // 2), 0, n - 1)
        lo = hi = mono[idx]
        rms = np.abs(mono[idx])
    return lo, hi, rms


def spectrogram(buf, a, b, cols, rows=160):
    """A log-frequency, dB-scaled spectrogram image (rows x cols, 0..1) of samples a..b."""
    a, b = max(0, int(a)), min(len(buf), int(b))
    if b - a < 2048:
        return np.zeros((rows, max(1, cols)), np.float32)
    mono = buf[a:b].mean(axis=1)
    nfft = 2048
    hop = max(64, (len(mono) - nfft) // max(1, cols))
    frames = np.lib.stride_tricks.sliding_window_view(mono, nfft)[::hop][:cols]
    spec = np.abs(np.fft.rfft(frames * np.hanning(nfft), axis=1)).T             # (bins, cols)
    freqs = np.fft.rfftfreq(nfft, 1 / SR)
    edges = np.geomspace(40, SR / 2, rows + 1)
    bins = np.searchsorted(freqs, edges)
    img = np.stack([spec[bins[i]:max(bins[i] + 1, bins[i + 1])].mean(axis=0) for i in range(rows)])[::-1]
    db = 20 * np.log10(img + 1e-9)
    db -= max(db.max(), -40.0)                      # loudest bin = 0 dB; show 72 dB below it
    return np.clip((db + 72) / 72, 0, 1).astype(np.float32)


def beats(buf):
    """Tempo (BPM) and beat times (s): spectral-flux onsets, autocorrelated tempo, beats snapped to the grid."""
    if len(buf) < SR * 3:
        return 0.0, []
    mono = buf.mean(axis=1)
    hop, nfft = 512, 1024
    frames = np.lib.stride_tricks.sliding_window_view(mono, nfft)[::hop]
    spec = np.abs(np.fft.rfft(frames * np.hanning(nfft), axis=1))
    mag = np.log1p(spec[:, :200] * 10)
    low = np.log1p(spec[:, 1:6] * 10)                                           # 47..280 Hz: kicks and bass
    flux = np.maximum(0, np.diff(mag, axis=0)).sum(axis=1) * 0.4 + np.maximum(0, np.diff(low, axis=0)).sum(axis=1) * 3
    flux = flux - np.convolve(flux, np.ones(16) / 16, mode="same")
    flux = np.maximum(flux, 0)
    fps = SR / hop
    ac = np.correlate(flux, flux, mode="full")[len(flux) - 1:]
    lo, hi = int(fps * 60 / 190), int(fps * 60 / 60)                              # 60..190 BPM
    if 2 * hi >= len(ac):
        return 0.0, []
    best_s, lag = -1.0, lo
    for L in range(lo, hi + 1):
        bpm_l = 60 * fps / L
        prior = math.exp(-0.5 * (math.log2(bpm_l / 120.0) / 0.7) ** 2)          # most music sits near 120
        sc = (ac[L] + 0.5 * ac[2 * L]) * prior
        if sc > best_s:
            best_s, lag = sc, L
    bpm = 60 * fps / lag
    # phase: the offset that collects the most onset energy on the grid
    best, phase = -1, 0
    for ph in range(lag):
        s = flux[ph::lag].sum()
        if s > best:
            best, phase = s, ph
    times = [(phase + k * lag) / fps for k in range(int((len(flux) - phase) / lag) + 1)]
    return round(bpm, 1), [t for t in times if t * SR < len(mono)]


def level(buf, a, b):
    """Peak and RMS (dBFS) of samples a..b, per channel - for the meters."""
    seg = buf[max(0, a):max(0, b)]
    if len(seg) == 0:
        return (-90.0, -90.0), (-90.0, -90.0)
    pk = 20 * np.log10(np.abs(seg).max(axis=0) + 1e-9)
    rm = 20 * np.log10(np.sqrt((seg * seg).mean(axis=0)) + 1e-9)
    return tuple(pk), tuple(rm)


# ============================================================================ numpy DSP
def _ir(secs, predelay=0.02, damp=6000.0, seed=1, early=()):
    """A stereo synthetic room impulse: early reflections + decorrelated exponentially-decaying noise."""
    n = int(secs * SR)
    rng = np.random.default_rng(seed)
    t = np.arange(n) / SR
    out = np.zeros((n, 2), np.float32)
    for ch in range(2):
        x = rng.standard_normal(n).astype(np.float32) * np.exp(-t * 6.9 / secs)
        # darker tail: a moving average that grows with time (high frequencies die first)
        k = max(1, int(SR / damp))
        x = np.convolve(x, np.ones(k) / k, mode="same").astype(np.float32)
        x[: int(predelay * SR)] = 0
        for dt, g in early:
            i = int((predelay + dt * (1 + 0.07 * ch)) * SR)
            if i < n:
                x[i] += g
        out[:, ch] = x / (np.sqrt((x * x).sum()) + 1e-9)
    return out


def reverb(buf, secs=1.6, wet=0.3, predelay=0.02, damp=6000.0, early=()):
    from scipy.signal import fftconvolve
    ir = _ir(secs, predelay, damp, early=early)
    tail = int(secs * SR * 0.6)
    padded = np.pad(buf, ((0, tail), (0, 0)))
    w = np.stack([fftconvolve(padded[:, c], ir[:, c])[: len(padded)] for c in range(2)], axis=1).astype(np.float32)
    w *= np.sqrt((buf * buf).mean() + 1e-12) / (np.sqrt((w * w).mean()) + 1e-12)
    return (padded * (1 - wet * 0.5) + w * wet * 1.2).astype(np.float32)


def fade(buf, a, b, kind="in", curve="smooth"):
    out = buf.copy()
    n = max(1, b - a)
    x = np.linspace(0, 1, n, dtype=np.float32)
    g = x * x * (3 - 2 * x) if curve == "smooth" else x
    if kind == "out":
        g = g[::-1]
    out[a:b] *= g[:, None]
    return out


def gain(buf, db):
    return (buf * (10 ** (db / 20))).astype(np.float32)


def peak_normalize(buf, target_db=-1.0):
    pk = float(np.abs(buf).max()) + 1e-9
    return (buf * (10 ** (target_db / 20) / pk)).astype(np.float32)


def remove_vocals(buf):
    """Karaoke: take away what is in the middle of the stereo image, but keep the bass (also in the middle)."""
    from scipy.signal import butter, sosfilt
    mid, side = (buf[:, 0] + buf[:, 1]) / 2, (buf[:, 0] - buf[:, 1]) / 2
    low = sosfilt(butter(4, 140, fs=SR, output="sos"), mid).astype(np.float32)
    return np.stack([side + low, -side + low], axis=1).astype(np.float32)


def vocals_only(buf):
    """The centre of the stereo image, band-limited to the voice range."""
    from scipy.signal import butter, sosfilt
    mid, side = (buf[:, 0] + buf[:, 1]) / 2, (buf[:, 0] - buf[:, 1]) / 2
    v = sosfilt(butter(4, [150, 8000], btype="band", fs=SR, output="sos"), mid - 0.6 * np.abs(side) * np.sign(mid))
    return np.stack([v, v], axis=1).astype(np.float32)


def crackle(buf, amount=0.5, seed=3):
    """Vinyl crackle and hiss."""
    rng = np.random.default_rng(seed)
    n = len(buf)
    hiss = rng.standard_normal((n, 2)).astype(np.float32) * 0.004 * amount
    clicks = (rng.random(n) < 0.0009 * amount).astype(np.float32) * rng.uniform(-0.25, 0.25, n).astype(np.float32)
    clicks = np.convolve(clicks, np.exp(-np.arange(40) / 6), mode="same").astype(np.float32)
    return (buf + hiss + clicks[:, None]).astype(np.float32)


# ============================================================================ the one-click catalogue
HUM = ",".join(f"bandreject=f={f}:width_type=q:w=25" for f in (50, 100, 150, 200, 250, 300, 350,
                                                                  60, 120, 180, 240, 300, 360, 420))
CLEAN = ("highpass=f=80,afftdn=nr=14:nf=-42:tn=1,deesser=i=0.35,equalizer=f=220:t=q:w=1:g=-2,"
         "equalizer=f=3500:t=q:w=1.2:g=3,acompressor=threshold=0.08:ratio=3:attack=8:release=140:makeup=2,"
         "alimiter=limit=0.95")


def _chain(c):
    return lambda buf: run_chain(buf, c)


def noise_floor_db(buf):
    """The recording's noise floor: the quietest 10 % of 20 ms windows, in dBFS."""
    w = int(0.02 * SR)
    m = buf.mean(axis=1) if buf.ndim == 2 else buf
    if len(m) < w * 10:
        return -60.0
    r = np.sqrt((m[:len(m) // w * w].reshape(-1, w) ** 2).mean(axis=1))
    return float(20 * np.log10(np.percentile(r, 10) + 1e-9))


def _denoise_chain(buf, nr=24, gate=True):
    """afftdn tuned to THIS recording's measured noise floor (a fixed floor misses loud hiss), then a soft
    expander that pushes what is left down between words."""
    fl = noise_floor_db(buf)
    nf = int(np.clip(fl + 2, -80, -20))
    c = f"afftdn=nr={nr}:nf={nf}:tn=1"
    if gate and fl > -62:
        thr = min(0.5, 10 ** ((fl + 9) / 20))
        c += f",agate=threshold={thr:.5f}:ratio=2.5:range=0.25:attack=4:release=160"
    return c


def denoise(buf):
    return run_chain(buf, _denoise_chain(buf, 24))


def hum_chain(buf):
    """Notches for the mains hum THIS recording has: finds 50 or 60 Hz and every harmonic (up to 1 kHz) that
    stands out of the spectrum, so a 250 Hz buzz goes too, while clean recordings are left untouched."""
    m = buf.mean(axis=1) if buf.ndim == 2 else buf
    n = SR                                              # 1 Hz bins
    if len(m) < n:
        return HUM
    segs = m[: len(m) // n * n].reshape(-1, n)[:60]
    spec = np.sqrt((np.abs(np.fft.rfft(segs * np.hanning(n), axis=1)) ** 2).mean(axis=0)) + 1e-12
    db = 20 * np.log10(spec)

    def prom(f):
        f = int(round(f))
        if f + 22 >= len(db):
            return 0.0
        peak = db[f - 1:f + 2].max()
        ring = np.r_[db[f - 22:f - 6], db[f + 7:f + 23]]
        return float(peak - np.median(ring))

    best = None
    for base in (50, 60):
        hits = [(k * base, prom(k * base)) for k in range(1, 21) if k * base <= 1000]
        hits = [(f, p) for f, p in hits if p > 8.0]
        score = sum(p for _f, p in hits)
        if hits and (best is None or score > best[0]):
            best = (score, hits)
    if not best:
        return "anull"
    out = []
    for f, p in best[1]:                                # a very loud line gets a second, wider notch
        out.append(f"bandreject=f={f}:width_type=q:w={30 if f < 400 else 45}")
        if p > 22:
            out.append(f"bandreject=f={f}:width_type=q:w=12")
    return ",".join(out)


def remove_hum(buf):
    return run_chain(buf, hum_chain(buf))


def clean_voice(buf):
    """Hum notches, adaptive noise removal, de-ess, warmth, presence, compression, then -16 LUFS."""
    pre = run_chain(buf, hum_chain(buf) + ",highpass=f=80")
    out = run_chain(pre, _denoise_chain(pre, 26) + ",deesser=i=0.35,equalizer=f=220:t=q:w=1:g=-2,"
                    "equalizer=f=3500:t=q:w=1.2:g=3,acompressor=threshold=0.08:ratio=3:attack=8:release=140:makeup=2,"
                    "alimiter=limit=0.95")
    return normalize_lufs(out, -16)


def _lufs(t, tp=-1.0):
    return lambda buf: normalize_lufs(buf, t, tp)


def ai_voice(buf):
    """AI voice clean-up (voice_ai.py): a neural speech enhancer, then the usual gentle loudness."""
    from . import voice_ai
    return voice_ai.clean(buf, SR)


# key: (label, group, help, function(buf)->buf, keeps_length, ffmpeg chain usable on video export or None)
CATALOGUE = {
    "ai_voice":  ("AI voice clean-up", "Fix", "A small neural network on this computer separates the voice from "
                  "everything else - wind, traffic, fans, crowds, room noise - and keeps only the voice.",
                  ai_voice, True, None),
    "clean":     ("Clean voice", "Fix", "Noise reduction, de-ess, warmth, presence, compression and loudness in one click.",
                  clean_voice, True, HUM + "," + CLEAN.replace("nf=-42", "nf=-30") + ",loudnorm=I=-16:TP=-1.5:LRA=11"),
    "denoise":   ("Remove noise", "Fix", "Takes out steady background noise: fans, air-con, hiss, traffic rumble.",
                  denoise, True, "afftdn=nr=22:nf=-32:tn=1"),
    "hum":       ("Remove hum", "Fix", "Removes electrical hum at 50/60 Hz and its harmonics.", remove_hum, True, HUM),
    "clicks":    ("Remove clicks", "Fix", "Clicks, pops and mouth noises.", _chain("adeclick"), True, "adeclick"),
    "declip":    ("Fix clipping", "Fix", "Rebuilds peaks that were recorded too loud.", _chain("adeclip"), True, "adeclip"),
    "deess":     ("De-ess", "Fix", "Softens harsh S and SH sounds.", _chain("deesser=i=0.6:m=0.5"), True, "deesser=i=0.6:m=0.5"),
    "silence":   ("Remove silence", "Fix", "Cuts every pause longer than half a second (keeps a natural breath).",
                  _chain("silenceremove=start_periods=1:start_threshold=-45dB:stop_periods=-1:stop_duration=0.5:"
                         "stop_threshold=-45dB:stop_silence=0.18"), False, None),
    "yt":        ("YouTube / Spotify", "Loudness", "-14 LUFS, -1 dB true peak: what YouTube and Spotify play back at.", _lufs(-14), True, "loudnorm=I=-14:TP=-1:LRA=11"),
    "ig":        ("Instagram / TikTok", "Loudness", "-14 LUFS: loud and clean on phones.", _lufs(-14), True, "loudnorm=I=-14:TP=-1:LRA=11"),
    "podcast_l": ("Podcast", "Loudness", "-16 LUFS, the podcast standard (Apple, Spotify).", _lufs(-16, -1.5), True, "loudnorm=I=-16:TP=-1.5:LRA=11"),
    "broadcast": ("Broadcast TV", "Loudness", "-23 LUFS (EBU R128) for TV and festivals.", _lufs(-23, -2), True, "loudnorm=I=-23:TP=-2:LRA=15"),
    "peak":      ("Peak -1 dB", "Loudness", "Raises the loudest peak to -1 dBFS, nothing else.", lambda b: peak_normalize(b, -1), True, None),
    "podcast":   ("Podcast voice", "Voice", "Warm, close and even - the studio podcast sound.",
                  lambda b: normalize_lufs(run_chain(b, "highpass=f=70,afftdn=nr=10:nf=-45:tn=1,equalizer=f=150:t=q:w=1:g=2,"
                                                       "equalizer=f=4000:t=q:w=1:g=3,deesser=i=0.4,"
                                                       "acompressor=threshold=0.06:ratio=4:attack=5:release=120:makeup=3"), -16), True,
                  "highpass=f=70,equalizer=f=150:t=q:w=1:g=2,equalizer=f=4000:t=q:w=1:g=3,deesser=i=0.4,"
                  "acompressor=threshold=0.06:ratio=4:attack=5:release=120:makeup=3,loudnorm=I=-16:TP=-1.5"),
    "radio":     ("Radio", "Voice", "AM-radio presenter: narrow, punchy and compressed.",
                  _chain("highpass=f=300,lowpass=f=4000,equalizer=f=1500:t=q:w=1:g=4,acompressor=threshold=0.05:ratio=8:makeup=4,alimiter"), True,
                  "highpass=f=300,lowpass=f=4000,equalizer=f=1500:t=q:w=1:g=4,acompressor=threshold=0.05:ratio=8:makeup=4,alimiter"),
    "phone":     ("Phone call", "Voice", "A voice through a phone line.",
                  _chain("highpass=f=400,lowpass=f=3200,acrusher=bits=10:mode=log:aa=1:samples=2,volume=2,alimiter"), True,
                  "highpass=f=400,lowpass=f=3200,acrusher=bits=10:mode=log:aa=1:samples=2,volume=2,alimiter"),
    "walkie":    ("Walkie-talkie", "Voice", "Crunchy, narrow, radio-chatter voice.",
                  _chain("highpass=f=500,lowpass=f=2800,acrusher=bits=6:samples=3:mix=0.6,volume=3,alimiter"), True,
                  "highpass=f=500,lowpass=f=2800,acrusher=bits=6:samples=3:mix=0.6,volume=3,alimiter"),
    "megaphone": ("Megaphone", "Voice", "Loud, honky and distorted.",
                  _chain("highpass=f=600,lowpass=f=3500,asoftclip=type=atan:param=3,acompressor=ratio=10:threshold=0.03:makeup=6,alimiter"), True,
                  "highpass=f=600,lowpass=f=3500,asoftclip=type=atan:param=3,acompressor=ratio=10:threshold=0.03:makeup=6,alimiter"),
    "deep":      ("Deep voice", "Voice", "Lower and bigger, still natural (pitch down, timing kept).", _chain("rubberband=pitch=0.8"), True, "rubberband=pitch=0.8"),
    "chipmunk":  ("Chipmunk", "Voice", "High and squeaky.", _chain("rubberband=pitch=1.6"), True, "rubberband=pitch=1.6"),
    "robot":     ("Robot", "Voice", "A metallic, robotic voice.",
                  _chain("afftfilt=real='hypot(re,im)':imag='0':win_size=512:overlap=0.75,aecho=0.8:0.7:12:0.4"), True,
                  "afftfilt=real='hypot(re,im)':imag='0':win_size=512:overlap=0.75,aecho=0.8:0.7:12:0.4"),
    "underwater": ("Underwater", "Voice", "Muffled and wobbling, as if under water.",
                   _chain("lowpass=f=450,vibrato=f=4:d=0.25,aecho=0.8:0.8:40:0.4"), True, "lowpass=f=450,vibrato=f=4:d=0.25,aecho=0.8:0.8:40:0.4"),
    "vintage":   ("Vintage mic", "Voice", "A 1940s ribbon microphone.",
                  _chain("highpass=f=200,lowpass=f=5000,asoftclip=type=tanh,acompressor=threshold=0.1:ratio=3:makeup=2"), True,
                  "highpass=f=200,lowpass=f=5000,asoftclip=type=tanh,acompressor=threshold=0.1:ratio=3:makeup=2"),
    "room":      ("Room", "Space", "A small, natural room.", lambda b: reverb(b, 0.6, 0.22, 0.008, 7000, ((0.004, 0.3), (0.009, 0.2))), False, "aecho=0.8:0.6:15|28:0.25|0.18"),
    "hall":      ("Hall", "Space", "A concert hall: long, smooth and warm.", lambda b: reverb(b, 2.2, 0.32, 0.025, 5000), False, "aecho=0.8:0.7:60|120|180:0.35|0.25|0.18"),
    "cathedral": ("Cathedral", "Space", "Huge stone space, a 5-second tail.", lambda b: reverb(b, 5.0, 0.42, 0.04, 3500), False, "aecho=0.8:0.8:90|180|270|360:0.4|0.3|0.22|0.16"),
    "plate":     ("Plate", "Space", "The bright, dense studio plate reverb on classic vocals.", lambda b: reverb(b, 1.4, 0.28, 0.005, 9000), False, "aecho=0.8:0.6:20|35|50:0.3|0.22|0.15"),
    "echo":      ("Echo", "Space", "Clear repeats, like shouting across a valley.", _chain("aecho=0.8:0.6:350|700:0.4|0.22"), False, "aecho=0.8:0.6:350|700:0.4|0.22"),
    "bass":      ("Bass boost", "Music", "More low end.", _chain("bass=g=8:f=110:w=0.6,alimiter"), True, "bass=g=8:f=110:w=0.6,alimiter"),
    "bright":    ("Bright", "Music", "More air and sparkle.", _chain("treble=g=5:f=6000,alimiter"), True, "treble=g=5:f=6000,alimiter"),
    "lofi":      ("Lo-fi", "Music", "Old tape: warm, dusty, slightly wobbly, with vinyl crackle.",
                  lambda b: crackle(run_chain(b, "lowpass=f=3800,highpass=f=120,vibrato=f=0.7:d=0.12,acrusher=bits=12:samples=1:mix=0.25"), 0.6), True, None),
    "slowed":    ("Slowed + reverb", "Music", "The trending slowed-down, dreamy version.",
                  lambda b: reverb(run_chain(b, f"asetrate={int(SR * 0.85)},aresample={SR}"), 2.0, 0.35, 0.02, 5000), False, None),
    "spedup":    ("Sped up", "Music", "Faster and higher - nightcore.", _chain(f"asetrate={int(SR * 1.25)},aresample={SR}"), False, None),
    "8d":        ("8D audio", "Music", "The sound circles around your head (use headphones).",
                  _chain("apulsator=hz=0.125:amount=0.85,aecho=0.8:0.5:25:0.2"), True, "apulsator=hz=0.125:amount=0.85"),
    "karaoke":   ("Remove vocals", "Music", "Takes the voice out of most songs (keeps the bass).", remove_vocals, True, "pan=stereo|c0=c0-c1|c1=c1-c0"),
    "vocals":    ("Vocals only", "Music", "Keeps the centre voice, drops the band.", vocals_only, True, None),
    "wide":      ("Wide stereo", "Music", "A wider stereo image.", _chain("extrastereo=m=1.8,alimiter"), True, "extrastereo=m=1.8,alimiter"),
    "mono":      ("Mono", "Music", "Both channels the same.", lambda b: np.repeat(b.mean(axis=1, keepdims=True), 2, axis=1), True, "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1"),
}
GROUPS = ["Fix", "Loudness", "Voice", "Space", "Music"]


def apply(key, buf):
    return CATALOGUE[key][3](buf).astype(np.float32)


def export_chain(keys):
    """FFmpeg -af text for a list of one-click keys chosen on a video clip (only the ones that work on export)."""
    parts = [CATALOGUE[k][5] for k in keys if k in CATALOGUE and CATALOGUE[k][5]]
    return ",".join(parts)


def speed(buf, factor):
    """Tempo change with pitch kept (FFmpeg atempo takes 0.5..2 per stage)."""
    stages, f = [], float(factor)
    while f > 2.0:
        stages.append("atempo=2.0")
        f /= 2.0
    while f < 0.5:
        stages.append("atempo=0.5")
        f /= 0.5
    stages.append(f"atempo={f:.4f}")
    return run_chain(buf, ",".join(stages))


def pitch(buf, semitones):
    return run_chain(buf, f"rubberband=pitch={2 ** (semitones / 12):.5f}")
