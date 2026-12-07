"""Music and sound effects under the whole video.

  project.music   dict(path, vol 0..100, duck, fade, start) - one track under everything, looped to the end
  project.sounds  [dict(path, t, vol)] - short sound effects at project times

The preview mixes them into the clip's sound as it plays; the export mixes them into the finished file with
Steady's own ffmpeg (the picture is copied, not re-encoded). 'duck' lowers the music while someone speaks
(sidechain compression keyed by the video's own sound). Built-in tracks live in assets/music, effects in assets/sfx,
both made by tools/make_music.py (Steady's own, free to use anywhere)."""
import json
import os
import subprocess

import numpy as np


ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEFAULT = dict(path="", vol=70, duck=True, fade=True, start=0.0)


def library(kind="music"):
    """[(key, name, mood or '', path)] of the built-in music ('music') or sound effects ('sfx')."""
    d = os.path.join(ASSETS, kind)
    try:
        idx = json.load(open(os.path.join(d, "index.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [(e["key"], e["name"], e.get("mood", ""), os.path.join(d, e["key"] + ".m4a")) for e in idx
            if os.path.isfile(os.path.join(d, e["key"] + ".m4a"))]


def builtin(key, kind="music"):
    for k, _n, _m, p in library(kind):
        if k == key:
            return p
    return ""


def name_of(path):
    for kind in ("music", "sfx"):
        for _k, n, _m, p in library(kind):
            if os.path.normcase(p) == os.path.normcase(path or ""):
                return n
    return os.path.splitext(os.path.basename(path or ""))[0]


def settings(project):
    m = dict(DEFAULT, **(getattr(project, "music", None) or {}))
    return m if m["path"] and os.path.isfile(m["path"]) else None


# ------------------------------------------------------------------ preview
_cache = {}


def buffer(path):
    from . import audio_fx as AF
    b = _cache.get(path)
    if b is None:
        b = _cache[path] = AF.load(path)
    return b


def preview_mix(clip_buf, pos, project, proj_t0, length):
    """The clip's sound from sample `pos` with the music and effects for project time proj_t0.. mixed in.
    Returns (buffer, 0) to hand to the player."""
    from . import audio_fx as AF
    SR = AF.SR
    n = max(1, int(length * SR))
    out = np.zeros((n, 2), np.float32)
    if clip_buf is not None and len(clip_buf) > 1:
        seg = clip_buf[pos:pos + n]
        out[:len(seg)] += seg
    m = settings(project)
    if m:
        mb = buffer(m["path"])
        if len(mb) > 1:
            off = int((proj_t0 - m["start"]) * SR)
            idx = (np.arange(n) + off) % len(mb)
            mus = mb[idx] * (m["vol"] / 100.0)
            if off < 0:
                mus[:min(n, -off)] = 0
            if m["duck"] and clip_buf is not None:
                env = np.abs(out).max(axis=1)
                k = int(0.25 * SR)
                env = np.convolve(env, np.ones(k) / k, mode="same")
                mus *= (1 - np.clip((env - 0.02) * 8, 0, 0.7))[:, None]
            out += mus
    for s in getattr(project, "sounds", []) or []:
        if not os.path.isfile(s.get("path", "")):
            continue
        sb = buffer(s["path"])
        a = int((s["t"] - proj_t0) * SR)
        if a + len(sb) <= 0 or a >= n:
            continue
        lo, hi = max(0, a), min(n, a + len(sb))
        out[lo:hi] += sb[lo - a:hi - a] * (s.get("vol", 100) / 100.0)
    np.clip(out, -1, 1, out=out)
    return out


# ------------------------------------------------------------------ export
def mix_into(src, dst, project, seconds, progress=None, cancel=None):
    """src (finished video) -> dst with the music and effects mixed under its sound. Returns dst, or src unchanged
    when there is nothing to mix."""
    from .business import info, run_ff
    m = settings(project)
    sounds = [s for s in (getattr(project, "sounds", []) or []) if os.path.isfile(s.get("path", ""))]
    if not m and not sounds:
        return src
    _w, _h, _f, dur, has_a = info(src)
    dur = dur or seconds
    args, chains, mixes = ["-i", os.path.abspath(src)], [], []
    if has_a:
        chains.append("[0:a]aresample=48000,aformat=channel_layouts=stereo[main]")
    else:
        chains.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={dur:.3f}[main]")
    k = 1
    if m:
        args += ["-stream_loop", "-1", "-i", os.path.abspath(m["path"])]       # a local file, never an option or URL
        st = max(0.0, float(m.get("start", 0)))
        f = f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,volume={m['vol'] / 100:.3f}"
        if st:
            f += f",adelay={int(st * 1000)}|{int(st * 1000)}"
        f += f",atrim=duration={dur:.3f}"
        if m.get("fade", True) and dur > 3:
            f += f",afade=t=out:st={dur - 2.5:.3f}:d=2.5"
        chains.append(f + "[mus]")
        if m.get("duck", True) and has_a:
            chains.append("[main]asplit=2[main][key]")
            chains.append("[mus][key]sidechaincompress=threshold=0.04:ratio=6:attack=30:release=450:makeup=1[mus]")
        mixes.append("[mus]")
        k += 1
    for i, s in enumerate(sounds):
        args += ["-i", os.path.abspath(s["path"])]
        ms = int(max(0.0, s["t"]) * 1000)
        chains.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,volume={s.get('vol', 100) / 100:.3f},"
                      f"adelay={ms}|{ms}[s{i}]")
        mixes.append(f"[s{i}]")
        k += 1
    chains.append("[main]" + "".join(mixes) + f"amix=inputs={1 + len(mixes)}:duration=first:normalize=0,alimiter=limit=0.95[a]")
    run_ff(args + ["-filter_complex", ";".join(chains), "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
                   "-b:a", "192k", "-t", f"{dur:.3f}", "-movflags", "+faststart", os.path.abspath(dst)], dur, progress, cancel)
    return dst


# ------------------------------------------------------------------ cut to the beat
def beat_times(path):
    from . import audio_fx as AF
    _bpm, bt = AF.beats(buffer(path))
    return list(bt)


def beat_cut(project, beats, min_len=1.0):
    """Make every cut land on a beat: each clip ends on the beat nearest its current end (never shorter than
    min_len, never longer than its footage). Returns how many clips changed."""
    if not beats or len(project.clusters) < 2:
        return 0
    off = float((getattr(project, "music", None) or {}).get("start", 0))
    bt = np.asarray(beats, float) + off
    changed, t = 0, 0.0
    for c in project.clusters:
        avail = c.length + project.media_room(c, "out")         # never past the end of the footage
        want = t + c.length
        ok = bt[(bt >= t + min_len) & (bt <= t + avail + 1e-6)]
        if len(ok):
            end = float(ok[np.argmin(np.abs(ok - want))])
            if abs((end - t) - c.length) > 1e-3:
                c.length = end - t
                changed += 1
        c.start = t
        t = c.start + c.length
    return changed
