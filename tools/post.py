"""Audio post for the films: synthesised SFX, a cut-synchronised effects bed, and a proper master.

This exists because the first cut of intro.mp4 measured **+5.5 dBTP** - audible clipping on any normal
playback chain - and both films sat at one loudness for their whole run. Everything here is generated,
so there are no sample licences, and the master follows EBU R128: true-peak limited to -1.0 dBTP, then
normalised to -14 LUFS integrated, which is what streaming platforms expect.
"""
import numpy as np
from scipy import signal

SR = 44100
rng = np.random.default_rng(17)


def _t(dur):
    return np.arange(int(SR * dur)) / SR


def _hp(x, f, order=2):
    b, a = signal.butter(order, f / (SR / 2), "high")
    return signal.lfilter(b, a, x).astype(np.float32)


def _lp(x, f, order=2):
    b, a = signal.butter(order, min(0.99, f / (SR / 2)), "low")
    return signal.lfilter(b, a, x).astype(np.float32)


# ------------------------------------------------------------------ the sounds
def sfx_tick():
    """8ms transient under a hard cut. Almost subliminal, but its absence is what makes cuts feel unfinished."""
    t = _t(0.03)
    x = _hp(rng.standard_normal(len(t)).astype(np.float32), 2000) * np.exp(-t * 320)
    return (x * 0.9).astype(np.float32)


def sfx_click():
    t = _t(0.02)
    x = _hp(rng.standard_normal(len(t)).astype(np.float32), 1400) * np.exp(-t * 420)
    x += np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 500) * 0.3
    return x.astype(np.float32)


def sfx_swoosh(dur=0.26, down=True):
    """Filtered noise with a falling (or rising) centre frequency - the transition whoosh."""
    t = _t(dur)
    n = rng.standard_normal(len(t)).astype(np.float32)
    k = (t / dur) if not down else (1 - t / dur)
    f = 500 + 4200 * k ** 1.6
    out = np.zeros_like(n)
    step = max(1, len(t) // 48)
    for i in range(0, len(t), step):                         # piecewise band-pass sweep
        j = min(len(t), i + step)
        c = float(np.clip(f[i], 120, SR / 2 - 400))
        b, a = signal.butter(2, [max(60, c * 0.55) / (SR / 2), min(0.98, c * 1.7 / (SR / 2))], "band")
        out[i:j] = signal.lfilter(b, a, n[i:j])
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 1.2
    return (out * env * 1.4).astype(np.float32)


def sfx_boom():
    """Sub impact for the logo hit."""
    t = _t(2.4)
    f = 62 * np.exp(-t * 1.9) + 27
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 1.5)
    cym = _hp(rng.standard_normal(len(t)).astype(np.float32), 3600) * np.exp(-t * 2.4) * 0.35
    return (x * 0.95 + cym).astype(np.float32)


def sfx_reverse(dur=0.5):
    """Reverse swell that lands on the frame it is placed at (so it is scheduled BEFORE the event)."""
    t = _t(dur)
    n = _hp(rng.standard_normal(len(t)).astype(np.float32), 700)
    env = (t / dur) ** 2.4
    sweep = np.sin(2 * np.pi * np.cumsum(220 + 2600 * (t / dur) ** 2) / SR) * (t / dur) ** 2.2
    return ((n * 0.6 + sweep * 0.4) * env).astype(np.float32)


def sfx_chime():
    """Two-note rising chime: the only melodic effect, so it reads as 'finished'."""
    out = np.zeros(int(SR * 1.1), np.float32)
    for k, (f, at) in enumerate(((784.0, 0.0), (1046.5, 0.12))):
        t = _t(0.95)
        x = (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * f * 2 * t)) * np.exp(-t * 4.2)
        i = int(at * SR)
        out[i:i + len(x)] += (x * (0.8 - 0.2 * k)).astype(np.float32)
    return out


def sfx_sweep_noise(dur=0.4):
    """Soft filtered noise for a slider drag."""
    t = _t(dur)
    n = _lp(_hp(rng.standard_normal(len(t)).astype(np.float32), 900), 5000)
    return (n * np.sin(np.pi * np.clip(t / dur, 0, 1)) * 0.8).astype(np.float32)


BANK = {"tick": sfx_tick, "click": sfx_click, "swoosh": sfx_swoosh, "boom": sfx_boom,
        "reverse": sfx_reverse, "chime": sfx_chime, "drag": sfx_sweep_noise}

# dBFS levels straight from the blueprint's SFX table
LEVEL = {"tick": -24.0, "click": -26.0, "swoosh": -18.0, "boom": -8.0,
         "reverse": -16.0, "chime": -18.0, "drag": -28.0, "press": -22.0}


def bed(events, seconds, pan_spread=0.35):
    """Render an SFX bed. events = [(time_s, kind, gain_db_offset)] - a stereo float32 (2, n)."""
    n = int(SR * seconds) + SR
    out = np.zeros((2, n), np.float32)
    cache = {}
    for ev in events:
        at, kind = ev[0], ev[1]
        off = ev[2] if len(ev) > 2 else 0.0
        if kind not in BANK:
            continue
        if kind not in cache:
            cache[kind] = BANK[kind]()
        x = cache[kind]
        g = 10 ** ((LEVEL.get(kind, -22.0) + off) / 20.0)
        i = int(at * SR)
        if i < 0 or i >= n:
            continue
        seg = x[: n - i] * g
        p = float(np.clip(np.sin(at * 2.3) * pan_spread, -1, 1))     # gentle alternating placement
        out[0, i:i + len(seg)] += seg * np.sqrt(max(0.0, 1 - p))
        out[1, i:i + len(seg)] += seg * np.sqrt(max(0.0, 1 + p))
    return out[:, : int(SR * seconds)]


# ------------------------------------------------------------------ dynamics
def duck(music, trigger, depth_db=3.0, attack=0.012, release=0.18):
    """Pull the music down under each SFX hit, so the hits stay sharp without a voice to hang them on."""
    env = np.abs(trigger).max(0)
    # one-pole follower, fast down / slow up
    a_att = np.exp(-1.0 / (SR * attack))
    a_rel = np.exp(-1.0 / (SR * release))
    y = np.zeros_like(env)
    prev = 0.0
    for i in range(0, len(env), 64):                       # 64-sample blocks: inaudible, 64x faster
        v = float(env[i:i + 64].max())
        prev = (a_att if v > prev else a_rel) * prev + (1 - (a_att if v > prev else a_rel)) * v
        y[i:i + 64] = prev
    y /= max(1e-6, y.max())
    gain = 10 ** (-depth_db * y / 20.0)
    return music * gain[None, :len(music[0])]


def true_peak(x, oversample=4):
    """Inter-sample peak in dBTP - the number a sample-peak meter misses."""
    up = signal.resample_poly(x, oversample, 1, axis=-1)
    return 20 * np.log10(max(1e-9, float(np.abs(up).max())))


def limit(x, ceiling_db=-1.0, oversample=4, release=0.05):
    """Look-ahead true-peak limiter. Works on the oversampled signal so inter-sample peaks are caught."""
    ceil = 10 ** (ceiling_db / 20.0)
    up = signal.resample_poly(x, oversample, 1, axis=-1)
    env = np.abs(up).max(0)
    over = np.maximum(1.0, env / ceil)
    # smooth the gain curve so it never distorts: dilate, then one-pole release
    w = int(SR * oversample * 0.002) | 1
    over = signal.maximum_filter1d(over, w) if hasattr(signal, "maximum_filter1d") else over
    a = np.exp(-1.0 / (SR * oversample * release))
    g = np.ones_like(over)
    prev = 1.0
    for i in range(0, len(over), 128):
        v = float(over[i:i + 128].max())
        prev = v if v > prev else a * prev + (1 - a) * v
        g[i:i + 128] = prev
    up = up / g[None, :]
    out = signal.resample_poly(up, 1, oversample, axis=-1)[:, : x.shape[1]]
    return out.astype(np.float32)


def k_weight(x):
    """ITU-R BS.1770 K-weighting: a shelf plus a high-pass, before the loudness measurement."""
    b1 = np.array([1.53512485958697, -2.69169618940638, 1.19839281085285])
    a1 = np.array([1.0, -1.69065929318241, 0.73248077421585])
    b2 = np.array([1.0, -2.0, 1.0])
    a2 = np.array([1.0, -1.99004745483398, 0.99007225036621])
    y = signal.lfilter(b1, a1, x, axis=-1)
    return signal.lfilter(b2, a2, y, axis=-1)


def lufs(x):
    """Integrated loudness with the BS.1770 gating, in LUFS."""
    y = k_weight(x)
    block = int(SR * 0.4)
    hop = block // 4
    if y.shape[1] < block:
        return -70.0
    ls = []
    for i in range(0, y.shape[1] - block, hop):
        m = float((y[:, i:i + block] ** 2).mean(1).sum())
        ls.append(-0.691 + 10 * np.log10(max(1e-12, m)))
    ls = np.array(ls)
    ls = ls[ls > -70.0]
    if not len(ls):
        return -70.0
    gate = ls.mean() - 10.0                                  # relative gate
    keep = ls[ls > gate]
    return float(keep.mean() if len(keep) else ls.mean())


def master(stems, seconds, target_lufs=-14.0, ceiling_db=-1.0, duck_db=3.0):
    """Mix, duck the music under the effects, limit to a true-peak ceiling, then hit the loudness target.

    stems: {"music": (2,n), "sfx": (2,n)} - any may be missing."""
    n = int(SR * seconds)

    def fit(a):
        if a is None:
            return np.zeros((2, n), np.float32)
        if a.shape[1] < n:
            a = np.pad(a, ((0, 0), (0, n - a.shape[1])))
        return a[:, :n].astype(np.float32)

    music, sfx = fit(stems.get("music")), fit(stems.get("sfx"))
    if np.abs(sfx).max() > 1e-6 and duck_db > 0:
        music = duck(music, sfx, duck_db)
    mix = music + sfx
    before_tp = true_peak(mix)
    mix = limit(mix, ceiling_db)
    cur = lufs(mix)
    if cur > -70:
        mix = mix * (10 ** ((target_lufs - cur) / 20.0))
        mix = limit(mix, ceiling_db)                          # catch anything the gain raised
    return mix.astype(np.float32), dict(before_true_peak=before_tp, true_peak=true_peak(mix), lufs=lufs(mix))
