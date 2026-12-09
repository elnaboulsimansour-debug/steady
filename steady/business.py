"""Max: tools for people who edit for clients and money. No Qt in here, so it runs (and is tested) headless.

  Brand kit        a logo burned into every export (corner, size, opacity), an intro and an outro clip around it,
                   brand colours and a typeface for new titles.
  Platforms        one export -> one file per platform, in that platform's shape and loudness.
  Review copies    a small copy for a client with REVIEW COPY across it, running timecode, and a shot list (CSV).
  Templates        a whole edit (stabilise, look, frame, titles, sound) saved by name and put on new videos.
  Hours            time spent editing each project, ready to paste into an invoice.

Everything is done with Steady's own ffmpeg after the normal export; nothing is uploaded anywhere."""
import csv
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

from .core import ffmpeg_path

_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HOME = os.path.join(os.path.expanduser("~"), ".steady")
FONT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts", "SpaceMono-Bold.ttf")

# key, name, shape, loudness (LUFS). Social platforms play back near -14 LUFS; TV in Europe and the Gulf uses -23
# (EBU R128). Shapes are the three Steady can follow a subject in.
PLATFORMS = [
    ("youtube", "YouTube", "16:9", -14),
    ("shorts", "YouTube Shorts", "9:16", -14),
    ("reels", "Instagram Reels", "9:16", -14),
    ("igfeed", "Instagram feed", "1:1", -14),
    ("tiktok", "TikTok", "9:16", -14),
    ("snapchat", "Snapchat", "9:16", -14),
    ("x", "X", "16:9", -14),
    ("linkedin", "LinkedIn", "1:1", -14),
    ("facebook", "Facebook", "1:1", -14),
    ("tv", "TV / broadcast", "16:9", -23),
]
PLATFORM = {k: (name, asp, lufs) for k, name, asp, lufs in PLATFORMS}
CORNERS = ("tl", "tr", "bl", "br")
BRAND_DEFAULT = dict(logo="", corner="br", size=12, opacity=85, intro="", outro="", colors=["#ffffff", "#3fcb82", "#121316"],
                     font="")


class Cancelled(InterruptedError):                     # the window treats this as "cancelled", not an error
    pass


# ------------------------------------------------------------------ small helpers
def _clean_kit(raw):
    """One brand kit, with defaults for anything missing or of the wrong type."""
    b = dict(BRAND_DEFAULT)
    if isinstance(raw, str) and raw.strip():
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    if isinstance(raw, dict):
        for k, d in BRAND_DEFAULT.items():
            v = raw.get(k, d)
            if isinstance(d, str) and isinstance(v, str):
                b[k] = v
            elif isinstance(d, int) and isinstance(v, (int, float)) and not isinstance(v, bool):
                b[k] = int(v)
            elif isinstance(d, list) and isinstance(v, list):
                b[k] = [c for c in v if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)][:3] or d
    b["corner"] = b["corner"] if b["corner"] in CORNERS else "br"
    b["size"] = max(3, min(40, b["size"]))
    b["opacity"] = max(10, min(100, b["opacity"]))
    return b


FIRST_KIT = "My brand"
MAX_KITS = 50


def kit_name(s):
    s = re.sub(r"[\x00-\x1f]", "", str(s or "")).strip()[:40]
    return s


def kits(store):
    """(active name, {name: kit}) - one kit per client or brand. The old single kit becomes 'My brand'."""
    raw = store.get("brands") if store is not None else ""
    data = None
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
    out = {}
    if isinstance(data, dict) and isinstance(data.get("kits"), dict):
        for name, k in list(data["kits"].items())[:MAX_KITS]:
            n = kit_name(name)
            if n and n not in out:
                out[n] = _clean_kit(k)
    if not out:
        out[FIRST_KIT] = _clean_kit(store.get("brand") if store is not None else None)
    active = data.get("active") if isinstance(data, dict) else None
    if active not in out:
        active = next(iter(out))
    return active, out


def save_kits(store, active, ks):
    store.set("brands", json.dumps(dict(active=active, kits=ks), ensure_ascii=False))
    store.set("brand", json.dumps(ks[active], ensure_ascii=False))       # older code paths read this one


def brand_of(store, name=None):
    """A saved brand kit (the active one unless `name` is given), with defaults for anything missing or wrong."""
    active, ks = kits(store)
    return dict(ks.get(name) or ks[active])


def brand_ready(b):
    """Is there anything to put on a video? (a logo, an intro or an outro that exists)"""
    return any(b.get(k) and os.path.isfile(b[k]) for k in ("logo", "intro", "outro"))


def safe_name(s, fallback="untitled"):
    s = re.sub(r"[^\w\- ]+", "", str(s or ""), flags=re.UNICODE).strip()
    return s[:60] or fallback


def tc(sec, fps=30.0):
    """Seconds -> HH:MM:SS:FF."""
    fps = max(1.0, float(fps or 30))
    f = int(round(max(0.0, sec) * fps))
    n = int(round(fps))
    return f"{f // (3600 * n):02d}:{f // (60 * n) % 60:02d}:{f // n % 60:02d}:{f % n:02d}"


def info(path, ff=None):
    """(width, height, fps, seconds, has_audio) of a media file, read from ffmpeg's own report."""
    ff = ff or ffmpeg_path()
    r = subprocess.run([ff, "-hide_banner", "-i", path], capture_output=True, text=True, errors="replace", creationflags=_NOWIN)
    e = r.stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", e)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    w = h = 0
    fps = 30.0
    vm = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", e)
    if vm:
        w, h = int(vm.group(1)), int(vm.group(2))
    fm = re.search(r"([\d.]+) fps", e)
    if fm:
        fps = float(fm.group(1))
    return w, h, fps, dur, "Audio:" in e


def run_ff(args, seconds, progress=None, cancel=None, cwd=None):
    """Run ffmpeg with a progress report (0..1 over `seconds` of output). cancel() -> True stops it."""
    ff = ffmpeg_path()
    if not ff:
        raise RuntimeError("ffmpeg is missing")
    p = subprocess.Popen([ff, "-hide_banner", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats"] + args,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", cwd=cwd, creationflags=_NOWIN)
    try:
        for line in p.stdout:
            if cancel is not None and cancel():
                p.kill()
                raise Cancelled()
            if line.startswith("out_time_us=") and progress and seconds > 0:
                try:
                    progress(min(1.0, int(line.split("=")[1]) / 1e6 / seconds))
                except ValueError:
                    pass
        err = p.stderr.read()
        if p.wait() != 0:
            raise RuntimeError("ffmpeg: " + (err.strip().splitlines() or ["failed"])[-1][:300])
    finally:
        if p.poll() is None:
            p.kill()


ENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
       "-ar", "48000", "-movflags", "+faststart"]


# ------------------------------------------------------------------ brand + loudness
def finish(src, dst, brand=None, lufs=None, progress=None, cancel=None):
    """One pass that turns an exported video into a delivered one: intro + video (with the logo) + outro, then the
    platform's loudness. With nothing to do it just copies."""
    b = brand if brand and brand_ready(brand) else None
    if b is None and lufs is None:
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copyfile(src, dst)
        return dst
    W, H, fps, dur, has_a = info(src)
    if not (W and H):
        raise RuntimeError("Could not read the exported video")
    W, H = W - W % 2, H - H % 2
    aud = f"loudnorm=I={lufs}:TP=-1.5:LRA=11," if lufs is not None else ""
    if b is None:                                            # sound only: the picture is copied untouched
        if not has_a:
            shutil.copyfile(src, dst)
            return dst
        run_ff(["-i", os.path.abspath(src), "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-af", aud + "aresample=48000",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", os.path.abspath(dst)], dur, progress, cancel)
        return dst
    parts = []                                               # (path, seconds, has_audio, is_main)
    for k in ("intro",):
        if b.get(k) and os.path.isfile(b[k]):
            _w, _h, _f, d, a = info(b[k])
            parts.append((b[k], d, a, False))
    parts.append((src, dur, has_a, True))
    if b.get("outro") and os.path.isfile(b["outro"]):
        _w, _h, _f, d, a = info(b["outro"])
        parts.append((b["outro"], d, a, False))
    args, chains, labels = [], [], []
    for i, (pth, d, a, main) in enumerate(parts):
        args += ["-i", os.path.abspath(pth)]                # local files only: never read as an option or a URL
    logo_i = None
    if b.get("logo") and os.path.isfile(b["logo"]):
        logo_i = len(parts)
        args += ["-loop", "1", "-i", os.path.abspath(b["logo"])]
    total = sum(p[1] for p in parts)
    for i, (pth, d, a, main) in enumerate(parts):
        v = (f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black,"
             f"setsar=1,fps={fps:.3f},format=yuv420p,trim=duration={d:.3f},setpts=PTS-STARTPTS[v{i}]")
        chains.append(v)
        if main and logo_i is not None:
            lw = max(16, int(W * b["size"] / 100) // 2 * 2)
            m = max(8, int(min(W, H) * 0.035))
            x = str(m) if b["corner"] in ("tl", "bl") else f"W-w-{m}"
            y = str(m) if b["corner"] in ("tl", "tr") else f"H-h-{m}"
            chains.append(f"[{logo_i}:v]format=rgba,scale={lw}:-1,colorchannelmixer=aa={b['opacity'] / 100:.2f}[lg]")
            chains.append(f"[v{i}][lg]overlay=x={x}:y={y}:shortest=1[vl{i}]")
            vlab = f"[vl{i}]"
        else:
            vlab = f"[v{i}]"
        if a:
            chains.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={d:.3f},asetpts=PTS-STARTPTS[a{i}]")
        else:
            chains.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={d:.3f}[a{i}]")
        labels.append(vlab + f"[a{i}]")
    chains.append("".join(labels) + f"concat=n={len(parts)}:v=1:a=1[vc][ac]")
    chains.append(f"[ac]{aud}aresample=48000[ao]")
    run_ff(args + ["-filter_complex", ";".join(chains), "-map", "[vc]", "-map", "[ao]", "-t", f"{total:.3f}"] + ENC + [os.path.abspath(dst)],
           total, progress, cancel)
    return dst


def deliver(outputs, platforms, brand=None, loud=True, progress=None, cancel=None):
    """outputs: {aspect or None: exported file}. platforms: platform keys. -> list of delivered files.
    Each platform gets '<stem>_<Platform>.mp4' in its shape and loudness; the plain exports are kept only when no
    platform was asked for."""
    done = []
    jobs = []
    if platforms:
        for k in platforms:
            name, asp, lufs = PLATFORM[k]
            src = outputs.get(asp) or outputs.get(None) or next(iter(outputs.values()))
            stem = re.sub(r"_(9x16|1x1|16x9)$", "", os.path.splitext(src)[0])
            jobs.append((src, f"{stem}_{re.sub(r'[\s-]+', '-', safe_name(name))}.mp4", lufs if loud else None))
    else:
        for src in outputs.values():
            jobs.append((src, src, -14 if loud else None))
    for n, (src, dst, lufs) in enumerate(jobs):
        tmp = dst + ".part.mp4" if src == dst else dst
        finish(src, tmp, brand, lufs, (lambda v, n=n: progress((n + v) / len(jobs))) if progress else None, cancel)
        if tmp != dst:
            os.replace(tmp, dst)
        done.append(dst)
    if platforms:                                            # the plain per-shape files were only a step
        for src in set(outputs.values()):
            if src not in done:
                try:
                    os.remove(src)
                except OSError:
                    pass
    return done


# ------------------------------------------------------------------ client review copies
def review_copy(src, dst, client="", label="REVIEW COPY", progress=None, cancel=None):
    """A 720p copy for a client: REVIEW COPY across the middle, client and date at the top, running timecode at the
    bottom (so notes can say exactly where). Text goes through files in a temp folder, so no quoting can break it."""
    W, H, fps, dur, has_a = info(src)
    tmp = tempfile.mkdtemp(prefix="steady_review_")
    try:
        shutil.copyfile(FONT, os.path.join(tmp, "f.ttf"))
        open(os.path.join(tmp, "big.txt"), "w", encoding="utf-8").write(label)
        top = "  ·  ".join(x for x in (client.strip(), time.strftime("%Y-%m-%d")) if x)
        open(os.path.join(tmp, "top.txt"), "w", encoding="utf-8").write(top)
        rate = f"{fps:.3f}".rstrip("0").rstrip(".")
        vf = ("scale=-2:720,"
              "drawtext=fontfile=f.ttf:textfile=big.txt:expansion=none:fontsize=h*0.09:fontcolor=white@0.30:borderw=2:bordercolor=black@0.25:"
              "x=(w-tw)/2:y=(h-th)/2,"
              "drawtext=fontfile=f.ttf:textfile=top.txt:expansion=none:fontsize=h*0.032:fontcolor=white@0.85:box=1:boxcolor=black@0.45:"
              "boxborderw=10:x=24:y=24,"
              f"drawtext=fontfile=f.ttf:timecode='00\\:00\\:00\\:00':rate={rate}:fontsize=h*0.045:fontcolor=white:box=1:"
              "boxcolor=black@0.6:boxborderw=10:x=(w-tw)/2:y=h-th-28")
        args = ["-i", os.path.abspath(src), "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p"]
        args += (["-c:a", "aac", "-b:a", "128k"] if has_a else ["-an"]) + ["-movflags", "+faststart", os.path.abspath(dst)]
        run_ff(args, dur, progress, cancel, cwd=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return dst


def _cell(v):
    """A text cell Excel will not run as a formula (=, +, -, @ at the start)."""
    v = str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@") else v


def shot_list(path, clips, titles, fps=30.0, client="", project=""):
    """A CSV the client (or an editor) can write notes into: one row per clip and per title, with timecodes."""
    with open(path, "w", newline="", encoding="utf-8-sig") as f:          # utf-8-sig: Excel opens Arabic correctly
        w = csv.writer(f)
        w.writerow(["Project", _cell(project), "Client", _cell(client), "Date", time.strftime("%Y-%m-%d")])
        w.writerow([])
        w.writerow(["#", "Type", "Start", "End", "Length (s)", "What", "Notes"])
        rows = [("Clip", s, e, what) for s, e, what in clips] + [("Title", s, e, what) for s, e, what in titles]
        rows.sort(key=lambda r: (r[1], r[0] != "Clip"))
        for n, (kind, s, e, what) in enumerate(rows, 1):
            w.writerow([n, kind, tc(s, fps), tc(e, fps), f"{e - s:.2f}", _cell(what), ""])
    return path


# ------------------------------------------------------------------ templates
TEMPLATES = os.path.join(HOME, "templates")
_DROP = ("photo_edit", "photo_history", "photo_snaps")


def list_templates(folder=TEMPLATES):
    out = []
    if os.path.isdir(folder):
        for f in sorted(os.listdir(folder)):
            if f.endswith(".json"):
                try:
                    d = json.load(open(os.path.join(folder, f), encoding="utf-8"))
                    out.append((d.get("name") or f[:-5], os.path.join(folder, f), d.get("saved", "")))
                except (OSError, ValueError):
                    continue
    return out


def save_template(name, settings, texts, length, extras=None, folder=TEMPLATES):
    """settings: the clip settings (capture()), texts: list of dicts (TextItem fields), length: project seconds."""
    os.makedirs(folder, exist_ok=True)
    d = dict(steady_template=1, name=str(name)[:60], saved=time.strftime("%Y-%m-%d %H:%M"),
             settings={k: v for k, v in (settings or {}).items() if k not in _DROP}, texts=list(texts or []),
             length=float(length or 0), extras=dict(extras or {}))
    path = os.path.join(folder, safe_name(name) + ".json")
    tmp = path + ".tmp"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


def load_template(path):
    d = json.load(open(path, encoding="utf-8"))
    if not isinstance(d, dict) or d.get("steady_template") != 1:
        raise ValueError("Not a Steady template")
    return d


def place_texts(texts, old_len, new_len):
    """Titles from a template on a video of a different length: a title near the end stays near the end, one at the
    start stays at the start; every title fits inside the new video."""
    out = []
    new_len = max(0.5, float(new_len))
    for t in texts:
        t = dict(t)
        s, d = float(t.get("start", 0)), float(t.get("dur", 3))
        if old_len and s > old_len / 2:                       # anchored to the end
            s = new_len - (old_len - s)
        s = max(0.0, min(s, new_len - 0.2))
        t["start"], t["dur"] = s, max(0.2, min(d, new_len - s))
        out.append(t)
    return out


# ------------------------------------------------------------------ hours
class Hours:
    """Editing time per project. Only counted while Steady is in front and you did something in the last 2 minutes."""
    IDLE = 120

    def __init__(self, path=os.path.join(HOME, "hours.json")):
        self.path = path
        try:
            self.d = json.load(open(path, encoding="utf-8"))
            if not isinstance(self.d, dict):
                self.d = {}
        except (OSError, ValueError):
            self.d = {}

    def add(self, key, name, seconds):
        if not key or seconds <= 0:
            return
        e = self.d.setdefault(key, dict(name=name, seconds=0.0, first=time.strftime("%Y-%m-%d")))
        e["name"] = name or e.get("name", "")
        e["seconds"] = float(e.get("seconds", 0)) + float(seconds)
        e["last"] = time.strftime("%Y-%m-%d")

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        json.dump(self.d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def rows(self):
        """[(key, name, seconds, last day)], most recent first."""
        r = [(k, v.get("name", ""), float(v.get("seconds", 0)), v.get("last", "")) for k, v in self.d.items()]
        return sorted(r, key=lambda x: x[3], reverse=True)

    def reset(self, key):
        self.d.pop(key, None)


def fmt_hours(sec):
    m = int(round(sec / 60))
    return f"{m // 60} h {m % 60:02d} min"


def invoice_line(name, seconds, rate=0.0, currency=""):
    """'Video editing - Project: 3.25 h x 150 SAR = 487.50 SAR' (hours rounded up to the quarter hour)."""
    q = max(0.25, -(-seconds // 900) * 0.25)
    line = f"{name}: {q:.2f} h"
    if rate:
        line += f" x {rate:g} {currency}".rstrip() + f" = {q * rate:,.2f} {currency}".rstrip()
    return line


# ------------------------------------------------------------------ subtitle files
def _ts(sec, sep=","):
    ms = int(round(max(0.0, sec) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s_, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s_:02d}{sep}{ms:03d}"


def subtitle_cues(texts):
    """(start, end, text) for the captions (texts made from speech); if there are none, every title."""
    items = [x for x in texts if getattr(x, "words", None)] or list(texts)
    cues = []
    for x in sorted(items, key=lambda i: i.start):
        txt = " ".join(str(x.text or "").split("\n")).strip()
        txt = re.sub(r"<[^>]*>", "", txt).replace("-->", "->")    # no markup or cue arrows get into a player
        if txt and x.dur > 0.05:
            cues.append((x.start, x.start + x.dur, txt))
    return cues


def write_subtitles(texts, stem, offset=0.0):
    """stem.srt and stem.vtt next to the video (offset: seconds of intro before the edit). Returns the paths written
    ([] when there is no text)."""
    cues = [(a + offset, b + offset, x) for a, b, x in subtitle_cues(texts)]
    if not cues:
        return []
    srt = "".join(f"{i}\n{_ts(a)} --> {_ts(b)}\n{txt}\n\n" for i, (a, b, txt) in enumerate(cues, 1))
    vtt = "WEBVTT\n\n" + "".join(f"{_ts(a, '.')} --> {_ts(b, '.')}\n{txt}\n\n" for a, b, txt in cues)
    out = []
    for ext, body in ((".srt", srt), (".vtt", vtt)):
        pth = stem + ext
        with open(pth, "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
        out.append(pth)
    return out


# ------------------------------------------------------------------ handover pack
def _unique(folder, name, used):
    base, ext = os.path.splitext(name)
    base, ext = safe_name(base, "file"), re.sub(r"[^\w.]", "", ext)[:10]
    cand, n = base + ext, 2
    while cand.lower() in used:
        cand, n = f"{base} ({n}){ext}", n + 1
    used.add(cand.lower())
    return os.path.join(folder, cand)


def handover(dest, title, project_yaml, media, exports, notes, texts, make_zip=False, progress=None, cancel=None):
    """Everything a client or another editor needs, in one folder (and a zip if asked):
         <title>/Project/<title>.steady.yaml    the edit, pointing at the copied media
         <title>/Media/...                      every video, photo, sound and music file the edit uses
         <title>/Exports/...                    the finished videos (and their subtitles)
         <title>/Notes.txt                      client notes with timecodes, and what is inside
    Returns the folder (or the zip) path."""
    import shutil
    root = os.path.join(dest, safe_name(title, "Handover"))
    n = 2
    base = root
    while os.path.exists(root):
        root, n = f"{base} ({n})", n + 1
    for sub in ("Project", "Media", "Exports"):
        os.makedirs(os.path.join(root, sub))
    files = [m for m in dict.fromkeys(media) if m and os.path.isfile(m)]
    outs = [e for e in dict.fromkeys(exports) if e and os.path.isfile(e)]
    total = max(1, sum(os.path.getsize(f) for f in files + outs))
    done = 0
    used, moved = set(), {}
    for group, folder in ((files, "Media"), (outs, "Exports")):
        for f in group:
            if cancel and cancel():
                raise Cancelled()
            dst = _unique(os.path.join(root, folder), os.path.basename(f), used)
            shutil.copy2(f, dst)
            moved[os.path.abspath(f)] = dst
            done += os.path.getsize(f)
            if progress:
                progress(done / total * (0.8 if make_zip else 1.0))
    import yaml

    def point(v):                                         # point the edit at the copies (every path value)
        if isinstance(v, dict):
            return {k: point(x) for k, x in v.items()}
        if isinstance(v, list):
            return [point(x) for x in v]
        if isinstance(v, str) and len(v) < 1000 and os.path.isabs(v):
            return moved.get(os.path.abspath(v), v)
        return v
    doc = point(yaml.safe_load(project_yaml))
    text = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)
    with open(os.path.join(root, "Project", safe_name(title, "project") + ".steady.yaml"), "w", encoding="utf-8") as f:
        f.write(text)
    subs = write_subtitles(texts, os.path.join(root, "Exports", safe_name(title, "subtitles")))
    lines = [title, "=" * max(4, len(title)), "",
             "Project: open Project/*.steady.yaml in Steady (More > Open project). If Steady asks where a file is,",
             "point it at the Media folder.", "",
             f"Media files: {len(files)}", f"Exported videos: {len(outs)}", f"Subtitle files: {len(subs)}", ""]
    if notes:
        lines += ["Notes", "-----"]
        lines += [f"{_ts(nt.get('t', 0)).split(',')[0]}  {nt.get('text', '')}" + ("  [done]" if nt.get("done") else "") for nt in notes]
    with open(os.path.join(root, "Notes.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    if not make_zip:
        if progress:
            progress(1.0)
        return root
    import zipfile
    zpath = root + ".zip"
    every = [os.path.join(dp, fn) for dp, _d, fns in os.walk(root) for fn in fns]
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED, allowZip64=True) as z:   # video is already compressed
        for k, fpath in enumerate(every):
            if cancel and cancel():
                raise Cancelled()
            z.write(fpath, os.path.relpath(fpath, os.path.dirname(root)))
            if progress:
                progress(0.8 + 0.2 * (k + 1) / max(1, len(every)))
    shutil.rmtree(root, ignore_errors=True)
    return zpath


# ------------------------------------------------------------------ client notes
def notes_of(store, key):
    """Timecoded notes for one project: [{t, text, done}]."""
    try:
        allv = json.loads(store.get("notes") or "{}")
    except ValueError:
        allv = {}
    out = []
    for n in (allv.get(key) or [])[:500] if isinstance(allv, dict) else []:
        if isinstance(n, dict) and isinstance(n.get("text"), str):
            tt = n.get("t", 0)
            out.append(dict(t=float(tt) if isinstance(tt, (int, float)) and not isinstance(tt, bool) else 0.0,
                            text=n["text"][:500], done=bool(n.get("done"))))
    return sorted(out, key=lambda n: n["t"])


def save_notes(store, key, notes):
    try:
        allv = json.loads(store.get("notes") or "{}")
        if not isinstance(allv, dict):
            allv = {}
    except ValueError:
        allv = {}
    if notes:
        allv[key] = notes[:500]
    else:
        allv.pop(key, None)
    if len(allv) > 300:                                   # keep the newest projects
        for k in list(allv)[: len(allv) - 300]:
            allv.pop(k)
    store.set("notes", json.dumps(allv, ensure_ascii=False))


# ------------------------------------------------------------------ thumbnail
def thumbnail(bgr, path, title="", brand=None, size=(1280, 720)):
    """A video thumbnail from one frame: filled to 16:9, an optional big title in the brand's first colour, the
    brand logo in its corner. Saved as JPEG (PNG if the name says so)."""
    import cv2
    import numpy as np
    W, H = size
    h, w = bgr.shape[:2]
    sc = max(W / w, H / h)
    im = cv2.resize(bgr, (int(w * sc + 0.5), int(h * sc + 0.5)), interpolation=cv2.INTER_AREA)
    y0, x0 = (im.shape[0] - H) // 2, (im.shape[1] - W) // 2
    im = np.ascontiguousarray(im[y0:y0 + H, x0:x0 + W])
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
    q = QImage(im.data, W, H, 3 * W, QImage.Format_BGR888).copy()
    p = QPainter(q)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    if title.strip():
        g = QColor(0, 0, 0, 150)
        from PySide6.QtGui import QLinearGradient
        lg = QLinearGradient(0, H * 0.45, 0, H)
        lg.setColorAt(0, QColor(0, 0, 0, 0))
        lg.setColorAt(1, g)
        p.fillRect(0, int(H * 0.45), W, H, lg)
        f = QFont((brand or {}).get("font") or "Inter")
        f.setPixelSize(int(H * 0.11))
        f.setWeight(QFont.Black)
        p.setFont(f)
        col = QColor(((brand or {}).get("colors") or ["#ffffff"])[0])
        r = QRectF(W * 0.05, H * 0.55, W * 0.9, H * 0.4)
        p.setPen(QPen(QColor(0, 0, 0, 220), max(4, H // 90)))
        p.drawText(r, Qt.AlignLeft | Qt.AlignBottom | Qt.TextWordWrap, title.strip()[:80])
        p.setPen(col)
        p.drawText(r.translated(-2, -2), Qt.AlignLeft | Qt.AlignBottom | Qt.TextWordWrap, title.strip()[:80])
    if brand and brand.get("logo") and os.path.isfile(brand["logo"]):
        pm = QPixmap(brand["logo"])
        if not pm.isNull():
            lw = W * brand.get("size", 12) / 100
            lh = lw * pm.height() / max(1, pm.width())
            m = H * 0.04
            c = brand.get("corner", "br")
            x = m if c in ("tl", "bl") else W - m - lw
            y = m if c in ("tl", "tr") else H - m - lh
            p.setOpacity(brand.get("opacity", 85) / 100)
            p.drawPixmap(QRectF(x, y, lw, lh).toRect(), pm)
    p.end()
    fmt = "PNG" if path.lower().endswith(".png") else "JPG"
    if not q.save(path, fmt, 92):
        raise RuntimeError("could not save the thumbnail")
    return path
