"""Project-as-Code: the whole edit as a YAML manifest (structured + plain language) that humans or LLMs can edit and
paste back. parse() is strict and atomic: either the whole manifest is valid and applied, or nothing changes."""
import copy
import os

import yaml

from .grade import MASK_FX as MASK_FX_G, PRESET_NAMES as PRESET_NAMES_G
from .project import AudioRack, Cluster, Project, Take, TextItem

VERSION = 1
BEGIN, END = "# ===== STEADY MANIFEST BEGIN =====", "# ===== STEADY MANIFEST END ====="
from .join import TRANS_TYPES as TRANSITIONS           # single source of truth for the UI and the manifest
from .core import CLIP_ANIMS as ANIMS
EDGES = ["crop", "keep", "fill"]
from .titles import ANIMS as MOTIONS, STYLES as TEXT_STYLES
ASPECTS = ["9:16", "1:1", "16:9"]
DEFAULT_SETTINGS = dict(smooth=55, edges=0, ax=[True, True, True], level=False, rs=False, rsa=60, mz=160, lock=0, ls=100,
                        look_path="", look_s=85, look_g=50, look_k=85, fr_on=False, fr_asp=[True, True, False], fr_s=50, fr_z=100, gyro=False, ai_fill=False)

GUIDE = f"""# ====================================================================================
# STEADY PROJECT MANIFEST  -  INSTRUCTIONS FOR AN AI ASSISTANT (read before editing)
# ====================================================================================
# You are editing a video project written as YAML. Steady will parse your reply and rebuild the timeline from it.
# RULES
#  1. Return ONLY the complete YAML document (you may wrap it in one ```yaml fence). Keep `steady_manifest: {VERSION}`.
#  2. Every time value is in SECONDS (float). `in_s`/`out_s` are positions inside the SOURCE file; `start_s`/`end_s` are
#     positions on the TIMELINE (they are recomputed - clips play back-to-back in list order). Always keep in_s < out_s.
#  3. `source` must be a file that already exists. NEVER invent file paths. Reuse the ones in this document.
#  4. To CUT a clip: change in_s/out_s, or split it into two clips with adjacent ranges. To REORDER: reorder the list.
#     To DELETE: remove the clip. Keep `id` values unique (c1, c2, ...); give new clips new ids.
#  5. Allowed values:  edges: {', '.join(EDGES)} | transition_in.type: {', '.join(TRANSITIONS)} |
#     animation: {', '.join(ANIMS)} | text motion: {', '.join(MOTIONS)} | text style: {', '.join(TEXT_STYLES)} |
#     framing aspects: {', '.join(ASPECTS)} | colour.look: {', '.join(PRESET_NAMES_G)} | mask.effect: {', '.join(MASK_FX_G)}.
#  6. Ranges: smoothness 0-100, max_zoom 1.0-2.0, strength/skin_protection 0-100, gain_db -24..12, fades 0-5 s,
#     transition duration 0.1-2 s, text size_pct 2-20, text position [x, y] each 0-1.
#  7. `clone_vibe.reference` is an image file path (empty string = no look). Colour/light transfer is applied on export.
#  8. Lines starting with # and all `description` fields are for humans: you may rewrite them, they are not executed.
#  9. `pacing_notes` and `audio_notes` are generated diagnostics. Use them to decide what to tighten (red = slow/static).
# 10. Do not add keys that are not in this document. Unknown keys are reported as warnings and ignored.
# ====================================================================================
"""


def tc(sec, fps):
    f = int(round(sec * fps))
    s, ff = divmod(f, int(round(fps)))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}:{ff:02d}"


def _r(x, n=3):
    return round(float(x), n)


# ============================================================== to dict
def clip_to_dict(c, fps):
    s = dict(DEFAULT_SETTINGS, **(c.settings or {}))
    t = c.take
    d = dict(
        id=c.id, description="", source=t.path, in_s=_r(t.in_s), out_s=_r(t.in_s + c.length * _avg(c)), start_s=_r(c.start), end_s=_r(c.end),
        duration_s=_r(c.length), timecode=dict(start=tc(c.start, fps), end=tc(c.end, fps)),
        take=c.active + 1,
        photo=getattr(c.take, "photo", "") or None,
        alternates=[dict(source=k.path, in_s=_r(k.in_s)) for i, k in enumerate(c.takes) if i != c.active],
        stabilize=dict(smoothness=int(s["smooth"]), edges=EDGES[int(s["edges"])], axes=dict(x=bool(s["ax"][0]), y=bool(s["ax"][1]), roll=bool(s["ax"][2])),
                       level_horizon=bool(s["level"]), fix_wobble=bool(s["rs"]), wobble_strength=int(s["rsa"]), max_zoom=_r(s["mz"] / 100, 2),
                       subject_lock=("center" if s["lock"] else "follow"), subject_strength=int(s["ls"]), use_gyro=bool(s["gyro"]), ai_edge_fill=bool(s["ai_fill"])),
        clone_vibe=dict(reference=s["look_path"], strength=int(s["look_s"]), light_geometry=int(s["look_g"]), skin_protection=int(s["look_k"])),
        framing=dict(enabled=bool(s["fr_on"]), aspects=[a for a, on in zip(ASPECTS, s["fr_asp"]) if on], glide=int(s["fr_s"]), tighten=int(s["fr_z"])),
        colour=dict(_grade_dict(s.get("grade")), **({"strength": int(s.get("lk_s") or 100)} if s.get("lk") else {})),
        mask=_mask_dict(s.get("mask")),
        animation=c.anim,
        **({"move": {k: int(v) for k, v in getattr(c, "move", {}).items()}} if c.anim == "move" else {}),
        transition_in=dict(type=c.transition.get("type", "cut"), duration_s=_r(c.transition.get("dur", 0.5), 2)),
        audio=dict(gain_db=_r(c.audio.gain_db, 1), fade_in_s=_r(c.audio.fade_in, 2), fade_out_s=_r(c.audio.fade_out, 2),
                   mute=bool(c.audio.mute), normalize=bool(c.audio.normalize), one_click=list(getattr(c.audio, "chain", []) or []),
                   replaced_by=getattr(c.audio, "replace", "") or ""),
        speed=_r(getattr(c, "speed", 1.0), 3), speed_ramp=getattr(c, "ramp", "none"),
    )
    ck = s.get("chroma") or {}
    if ck.get("on"):
        d["green_screen"] = {k: ck[k] for k in _CK_KEYS if k in ck}
    pp = s.get("pip") or {}
    if pp.get("on") and pp.get("path"):
        d["picture_in_picture"] = {k: pp[k] for k in _PIP_KEYS if k in pp}
    d["description"] = describe(d)
    return d


_CK_KEYS = ("key", "strength", "soft", "spill", "detail", "wrap", "behind", "colour", "image")
_PIP_KEYS = ("path", "corner", "size", "margin", "round", "border", "shadow", "chroma", "start")
_HEX = __import__("re").compile(r"^#[0-9a-fA-F]{6}$")


def _green_screen(g, pth, errs, warns):
    """Validated green-screen settings from a manifest (unknown keys dropped, numbers clamped, files must exist)."""
    from .chroma import DEFAULT as D
    out = dict(D, on=True)
    for k in ("strength", "soft", "spill", "detail", "wrap"):
        if k in g:
            out[k] = int(_num(g[k], 0, 100, f"{pth}.green_screen.{k}", errs, warns, D[k]))
    for k in ("key", "colour"):
        v = str(g.get(k, out[k]) or "")
        out[k] = v if (v == "" and k == "key") or _HEX.match(v) else D[k]
    out["behind"] = _choice(g.get("behind", "colour"), ("colour", "image", "video", "blur"), f"{pth}.green_screen.behind", errs, "colour")
    im = str(g.get("image", "") or "")
    out["image"] = os.path.abspath(im) if im and os.path.isfile(im) else ""
    if im and not out["image"]:
        warns.append(f"{pth}.green_screen.image: file not found: {im}")
    return out


def _pip(g, pth, errs, warns):
    from .pip import CORNERS, DEFAULT as D
    path = str(g.get("path", "") or "")
    if not path or not os.path.isfile(path):
        warns.append(f"{pth}.picture_in_picture.path: file not found: {path}")
        return None
    out = dict(D, on=True, path=os.path.abspath(path))
    out["corner"] = _choice(g.get("corner", "br"), CORNERS, f"{pth}.picture_in_picture.corner", errs, "br")
    for k, lo, hi in (("size", 10, 70), ("margin", 0, 15), ("round", 0, 50)):
        if k in g:
            out[k] = int(_num(g[k], lo, hi, f"{pth}.picture_in_picture.{k}", errs, warns, D[k]))
    out["start"] = float(_num(g.get("start", 0.0), 0, 1e6, f"{pth}.picture_in_picture.start", errs, warns, 0.0))
    for k in ("border", "shadow", "chroma"):
        out[k] = bool(g.get(k, D[k]))
    return out


GRADE_KEYS = ("exposure", "contrast", "saturation", "vibrance", "temp", "tint", "highlights", "shadows",
              "whites", "blacks", "clarity", "sharpen", "fade", "vignette", "split")


def _grade_dict(g):
    """Only the controls that are actually doing something, so the manifest stays readable."""
    if not g:
        return dict(look="none")
    if not isinstance(g, dict):
        g = g.dict()
    out = dict(look=g.get("preset", "none"))
    for k in GRADE_KEYS:
        v = g.get(k, 0) or 0
        if abs(v) > 1e-6:
            out[k] = int(round(v))
    return out


def _mask_dict(m):
    if not m:
        return dict(enabled=False)
    if not isinstance(m, dict):
        m = m.dict()
    if not m.get("on"):
        return dict(enabled=False)
    return dict(enabled=True, shape=m.get("shape", "ellipse"), effect=m.get("fx", "grade"),
                centre=[_r(m.get("cx", 0.5), 2), _r(m.get("cy", 0.5), 2)],
                size=[_r(m.get("rx", 0.3), 2), _r(m.get("ry", 0.3), 2)],
                feather_pct=int(m.get("feather", 25)), strength_pct=int(m.get("amount", 60)),
                invert=bool(m.get("invert", False)))


def _avg(c):
    from .project import _avg as a
    return a(c)


def describe(d):
    st, v, au = d["stabilize"], d["clone_vibe"], d["audio"]
    base = os.path.basename(d["source"].replace("\\", "/"))
    bits = [f"Clip {d['id']} plays '{base}' from {d['in_s']}s to {d['out_s']}s of the source ({d['duration_s']}s), "
            f"sitting at {d['start_s']}s-{d['end_s']}s on the timeline."]
    bits.append(f"Stabilized with smoothness {st['smoothness']} using {st['edges']} edges" + (", horizon levelled" if st["level_horizon"] else "") +
                (", wobble fixed" if st["fix_wobble"] else "") + ".")
    if v["reference"]:
        bits.append(f"Colour/light cloned from '{os.path.basename(v['reference'].replace(chr(92), '/'))}' at {v['strength']}% (skin protection {v['skin_protection']}%).")
    col = d.get("colour") or {}
    tweaks = [k for k in GRADE_KEYS if k in col]
    if col.get("look", "none") != "none" or tweaks:
        bits.append("Colour: look '" + str(col.get("look", "none")) + "'" +
                    (", " + ", ".join(f"{k} {col[k]:+d}" for k in tweaks) if tweaks else "") + ".")
    mk = d.get("mask") or {}
    if mk.get("enabled"):
        bits.append(f"A {mk['shape']} mask ({'outside' if mk['invert'] else 'inside'}) applies {mk['effect']} "
                    f"at {mk['strength_pct']}% with {mk['feather_pct']}% feather.")
    if d.get("photo"):
        bits.append("This clip is a photo (" + os.path.basename(str(d["photo"]).replace(chr(92), "/")) + ") shown as a still.")
    if d["animation"] != "none":
        bits.append(f"Animation: {d['animation'].replace('_', ' ')}.")
    if d["transition_in"]["type"] != "cut":
        bits.append(f"Enters with a {d['transition_in']['type']} transition of {d['transition_in']['duration_s']}s.")
    bits.append("Audio muted." if au["mute"] else f"Audio {au['gain_db']:+.0f} dB" + (", loudness-normalized" if au["normalize"] else "") +
                (f", fade in {au['fade_in_s']}s" if au["fade_in_s"] else "") + (f", fade out {au['fade_out_s']}s" if au["fade_out_s"] else "") + ".")
    if d["alternates"]:
        bits.append(f"{len(d['alternates'])} alternate take(s) are stacked behind it.")
    return " ".join(bits)


def _design(t):
    """The full typography of a title (only what differs from the defaults, so simple titles stay simple)."""
    from .titles import STYLE_DEFAULTS
    out = {}
    for k, d in STYLE_DEFAULTS.items():
        v = getattr(t, k, d)
        if v is not None and v != d:
            out[k] = round(v, 4) if isinstance(v, float) else v
    if getattr(t, "preset", ""):
        out["preset"] = t.preset
    return out


def _read_design(d):
    """Typed, bounded design fields from a manifest (unknown keys and wrong types are dropped)."""
    from .titles import STYLE_DEFAULTS
    out = {}
    if not isinstance(d, dict):
        return out
    for k, v in d.items():
        if k == "preset" and isinstance(v, str):
            out[k] = v[:40]
            continue
        if k not in STYLE_DEFAULTS:
            continue
        ref = STYLE_DEFAULTS[k]
        if isinstance(ref, bool):
            if isinstance(v, bool):
                out[k] = v
        elif isinstance(ref, (int, float)) and isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = type(ref)(max(-1000.0, min(1000.0, float(v))))
        elif isinstance(ref, str) and isinstance(v, str):
            out[k] = v[:40]
    return out


def _read_caption(td):
    """Word timings and style of an animated caption, typed and bounded (bad entries are dropped)."""
    from .captions_fx import STYLES
    ws = td.get("caption_words")
    if not isinstance(ws, list):
        return {}
    out = []
    for w in ws[:400]:
        if (isinstance(w, list) and len(w) == 5 and isinstance(w[0], str)
                and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in w[1:])):
            out.append([w[0][:60], float(w[1]), float(w[2]), int(w[3]), int(w[4])])
    st = td.get("caption_style", "")
    col = td.get("caption_colour", "")
    return dict(words=out, kstyle=st if st in STYLES else "",
                kcolor=col if isinstance(col, str) and len(col) == 7 and col.startswith("#") else "")


def project_to_dict(p, meta, pacing_notes=None, audio_notes=None, branches=None):
    fps = meta.get("fps", 30)
    clips = [clip_to_dict(c, fps) for c in p.clusters]
    texts = [dict(id=f"t{i + 1}", text=t.text, start_s=_r(t.start), duration_s=_r(t.dur), position=[_r(t.x, 2), _r(t.y, 2)], size_pct=int(round(t.size * 100)),
                  color=t.color, bold=bool(t.bold), typeface=t.family, motion=t.anim, shadow=bool(t.shadow),
                  style=getattr(t, "style", "plain"), depth=int(getattr(t, "depth", 0) or 0), look3d=getattr(t, "look3d", "block"),
                  angle3d=int(getattr(t, "angle3d", 45)), design=_design(t),
                  **({"pinned": getattr(t, "pin")} if getattr(t, "pin", None) else {}),
                  **({"caption_words": [list(w) for w in t.words], "caption_style": t.kstyle,
                      "caption_colour": getattr(t, "kcolor", "")} if getattr(t, "words", None) else {}))
             for i, t in enumerate(p.texts)]
    out = dict(
        steady_manifest=VERSION,
        project=dict(name=p.name, branch=p.branch, resolution=[int(meta.get("width", 1920)), int(meta.get("height", 1080))], fps=_r(fps, 3),
                     duration_s=_r(p.length), duration_tc=tc(p.length, fps),
                     description=f"'{p.name}' ({p.branch}): {len(clips)} clip(s), {p.length:.1f}s, {len(texts)} text overlay(s)."),
        tracks=[dict(id="V1", type="video", description="Primary narrative track. Clips play back-to-back in this order.", clips=clips),
                dict(id="T1", type="text", description="Text overlays, positioned in timeline seconds.", items=texts)],
        pacing_notes=list(pacing_notes or []), audio_notes=list(audio_notes or []))
    if getattr(p, "music", None) and p.music.get("path"):
        out["music"] = dict(file=p.music["path"], volume=int(p.music.get("vol", 70)), lower_under_speech=bool(p.music.get("duck", True)),
                            fade_out=bool(p.music.get("fade", True)), start_s=_r(p.music.get("start", 0.0)))
    if getattr(p, "sounds", None):
        out["sound_effects"] = [dict(file=s["path"], at_s=_r(s["t"]), volume=int(s.get("vol", 100))) for s in p.sounds]
    if branches:
        out["branches"] = branches
    return out


def export(p, meta, with_guide=True, **kw):
    d = project_to_dict(p, meta, **kw)
    body = yaml.safe_dump(d, sort_keys=False, allow_unicode=True, width=110, default_flow_style=None)
    return (GUIDE if with_guide else "") + BEGIN + "\n" + body + END + "\n"


# ============================================================== parse
class ManifestError(Exception):
    pass


def extract_yaml(text):
    if BEGIN in text and END in text:
        return text.split(BEGIN, 1)[1].split(END, 1)[0]
    if "```" in text:
        parts = text.split("```")
        for blk in parts[1::2]:
            blk = blk[4:] if blk.lower().startswith("yaml") else blk
            if "steady_manifest" in blk:
                return blk
    return text


def _num(v, lo, hi, path, errs, warns, default=None):
    try:
        x = float(v)
    except (TypeError, ValueError):
        errs.append(f"{path}: expected a number, got {v!r}")
        return default
    if x < lo or x > hi:
        warns.append(f"{path}: {x} outside {lo}..{hi}, clamped")
        x = min(hi, max(lo, x))
    return x


def _choice(v, allowed, path, errs, default):
    if v is None:
        return default
    if v not in allowed:
        errs.append(f"{path}: {v!r} is not one of {allowed}")
        return default
    return v


def parse(text, probe=None, existing=None, require_files=True):
    """-> (Project or None, errors, warnings, meta). probe(path)->duration or raises. Nothing is applied on error."""
    errs, warns = [], []
    try:
        doc = yaml.safe_load(extract_yaml(text))
    except yaml.YAMLError as e:
        m = getattr(e, "problem_mark", None)
        where = f" (line {m.line + 1}, column {m.column + 1})" if m else ""
        return None, [f"YAML syntax error{where}: {getattr(e, 'problem', e)}"], [], {}
    if not isinstance(doc, dict) or "steady_manifest" not in doc:
        return None, ["Not a Steady manifest: the top-level key `steady_manifest` is missing."], [], {}
    if doc["steady_manifest"] != VERSION:
        warns.append(f"steady_manifest version {doc['steady_manifest']} (expected {VERSION})")
    pr = doc.get("project") or {}
    res = pr.get("resolution", [1920, 1080])
    meta = dict(width=int(res[0]) if isinstance(res, list) and len(res) == 2 else 1920, height=int(res[1]) if isinstance(res, list) and len(res) == 2 else 1080,
                fps=float(_num(pr.get("fps", 30), 1, 240, "project.fps", errs, warns, 30)))
    tracks = doc.get("tracks")
    if not isinstance(tracks, list):
        return None, errs + ["`tracks` must be a list."], warns, meta
    P = Project(name=str(pr.get("name", "Untitled")), branch=str(pr.get("branch", "main")))
    known = {}
    if existing is not None:
        for c in existing.clusters:
            known[c.id] = c
    video = [t for t in tracks if isinstance(t, dict) and t.get("type") == "video"]
    texts = [t for t in tracks if isinstance(t, dict) and t.get("type") == "text"]
    if not video or not isinstance(video[0].get("clips"), list) or not video[0]["clips"]:
        return None, errs + ["tracks: need one `type: video` track with at least one clip."], warns, meta
    seen, t_cursor = set(), 0.0
    for i, cd in enumerate(video[0]["clips"]):
        pth = f"tracks[V1].clips[{i}]"
        if not isinstance(cd, dict):
            errs.append(f"{pth}: must be a mapping")
            continue
        cid = str(cd.get("id", f"c{i + 1}"))
        if cid in seen:
            errs.append(f"{pth}.id: duplicate id {cid!r}")
        seen.add(cid)
        src = cd.get("source")
        if not isinstance(src, str) or not src:
            errs.append(f"{pth}.source: required")
            continue
        dur = None
        if probe is not None and (os.path.isfile(src) or require_files):
            try:
                dur = probe(src)
            except Exception:
                errs.append(f"{pth}.source: file not found or unreadable: {src}")
                continue
        a = _num(cd.get("in_s", 0), 0, 1e6, f"{pth}.in_s", errs, warns, 0.0)
        b = _num(cd.get("out_s", (dur or 1.0)), 0, 1e6, f"{pth}.out_s", errs, warns, 1.0)
        if a is None or b is None:
            continue
        if dur is not None and b > dur + 0.05:
            warns.append(f"{pth}.out_s: {b} is beyond the end of the file ({dur:.2f}s), clamped")
            b = dur
        if b - a < 0.1:
            errs.append(f"{pth}: out_s must be greater than in_s by at least 0.1 s (got in_s={a}, out_s={b})")
            continue
        old = known.get(cid)
        from .speed import RAMPS, average as _sp_avg
        sp_ = _num(cd.get("speed", 1.0), 0.05, 16, f"{pth}.speed", errs, warns, 1.0) or 1.0
        rp_ = _choice(str(cd.get("speed_ramp", "none")), list(RAMPS), f"{pth}.speed_ramp", errs, "none")
        cl = Cluster([Take(src, dur if dur is not None else b, a, os.path.basename(src.replace("\\", "/")))], 0, t_cursor,
                     (b - a) / max(1e-6, _sp_avg(sp_, rp_)), id=cid)
        cl.speed, cl.ramp = sp_, rp_
        for k, alt in enumerate(cd.get("alternates") or []):
            if isinstance(alt, dict) and isinstance(alt.get("source"), str):
                try:
                    ad = probe(alt["source"]) if probe is not None else 1e6
                except Exception:
                    errs.append(f"{pth}.alternates[{k}].source: file not found: {alt['source']}")
                    continue
                cl.takes.append(Take(alt["source"], ad, float(alt.get("in_s", 0.0)), os.path.basename(alt["source"].replace("\\", "/"))))
        tk = int(_num(cd.get("take", 1), 1, len(cl.takes), f"{pth}.take", errs, warns, 1))
        if tk > 1:
            cl.takes[0], cl.takes[tk - 1] = cl.takes[tk - 1], cl.takes[0]            # keep primary first; active = chosen
        cl.active = 0
        if old is not None:
            cl.settings = dict(old.settings)
        st = cd.get("stabilize") or {}
        s = dict(DEFAULT_SETTINGS, **cl.settings)
        s["smooth"] = int(_num(st.get("smoothness", s["smooth"]), 0, 100, f"{pth}.stabilize.smoothness", errs, warns, 55))
        s["edges"] = EDGES.index(_choice(st.get("edges"), EDGES, f"{pth}.stabilize.edges", errs, EDGES[s["edges"]]))
        ax = st.get("axes") or {}
        s["ax"] = [bool(ax.get("x", s["ax"][0])), bool(ax.get("y", s["ax"][1])), bool(ax.get("roll", s["ax"][2]))]
        s["level"], s["rs"] = bool(st.get("level_horizon", s["level"])), bool(st.get("fix_wobble", s["rs"]))
        s["rsa"] = int(_num(st.get("wobble_strength", s["rsa"]), 0, 100, f"{pth}.stabilize.wobble_strength", errs, warns, 60))
        s["mz"] = int(round(100 * _num(st.get("max_zoom", s["mz"] / 100), 1.0, 2.0, f"{pth}.stabilize.max_zoom", errs, warns, 1.6)))
        s["lock"] = 1 if st.get("subject_lock", "follow") == "center" else 0
        s["gyro"], s["ai_fill"] = bool(st.get("use_gyro", s["gyro"])), bool(st.get("ai_edge_fill", s["ai_fill"]))
        s["ls"] = int(_num(st.get("subject_strength", s["ls"]), 0, 100, f"{pth}.stabilize.subject_strength", errs, warns, 100))
        cv = cd.get("clone_vibe") or {}
        ref = cv.get("reference", s["look_path"]) or ""
        if ref and require_files and not os.path.isfile(ref):
            errs.append(f"{pth}.clone_vibe.reference: image not found: {ref}")
        s["look_path"] = ref
        s["look_s"] = int(_num(cv.get("strength", s["look_s"]), 0, 100, f"{pth}.clone_vibe.strength", errs, warns, 85))
        s["look_g"] = int(_num(cv.get("light_geometry", s["look_g"]), 0, 100, f"{pth}.clone_vibe.light_geometry", errs, warns, 50))
        s["look_k"] = int(_num(cv.get("skin_protection", s["look_k"]), 0, 100, f"{pth}.clone_vibe.skin_protection", errs, warns, 85))
        fr = cd.get("framing") or {}
        asp = fr.get("aspects", [a for a, on in zip(ASPECTS, s["fr_asp"]) if on])
        for a in asp:
            if a not in ASPECTS:
                errs.append(f"{pth}.framing.aspects: {a!r} is not one of {ASPECTS}")
        s["fr_on"], s["fr_asp"] = bool(fr.get("enabled", s["fr_on"])), [a in asp for a in ASPECTS]
        s["fr_s"] = int(_num(fr.get("glide", s["fr_s"]), 0, 100, f"{pth}.framing.glide", errs, warns, 50))
        s["fr_z"] = int(_num(fr.get("tighten", s["fr_z"]), 100, 160, f"{pth}.framing.tighten", errs, warns, 100))
        # ---- colour grading
        from .grade import MASK_FX, PRESET_NAMES, SHAPES, Grade, Mask
        col = cd.get("colour") or {}
        if col:
            from . import looks as _LK                    # one-click looks (Golden hour, Noir ...) are valid too
            look = _choice(str(col.get("look", "none")), list(PRESET_NAMES) + list(_LK.LOOKS), f"{pth}.colour.look", errs, "none")
            if look in _LK.LOOKS:
                g = Grade()
                g.preset = look
                st_ = _num(col.get("strength", 100), 0, 100, f"{pth}.colour.strength", errs, warns, 100)
                s["lk"], s["lk_s"], s["fx_look"] = look, st_, _LK.fx_for(look, st_, video=True)
            else:
                g = Grade.from_preset(look)
            for k in GRADE_KEYS:
                if k in col:
                    lo = 0 if k in ("sharpen", "fade", "vignette") else -100
                    setattr(g, k, _num(col[k], lo, 100, f"{pth}.colour.{k}", errs, warns, 0))
            for k in col:
                if k not in GRADE_KEYS and k not in ("look", "strength"):
                    warns.append(f"{pth}.colour.{k}: unknown key ignored")
            s["grade"] = g.dict()
        mkd = cd.get("mask") or {}
        if mkd.get("enabled"):
            ctr, size = mkd.get("centre") or [0.5, 0.5], mkd.get("size") or [0.3, 0.3]
            m = Mask(on=True,
                     shape=_choice(str(mkd.get("shape", "ellipse")), SHAPES, f"{pth}.mask.shape", errs, "ellipse"),
                     fx=_choice(str(mkd.get("effect", "grade")), MASK_FX, f"{pth}.mask.effect", errs, "grade"),
                     cx=_num(ctr[0], 0, 1, f"{pth}.mask.centre[0]", errs, warns, 0.5),
                     cy=_num(ctr[1] if len(ctr) > 1 else 0.5, 0, 1, f"{pth}.mask.centre[1]", errs, warns, 0.5),
                     rx=_num(size[0], 0.02, 1, f"{pth}.mask.size[0]", errs, warns, 0.3),
                     ry=_num(size[1] if len(size) > 1 else 0.3, 0.02, 1, f"{pth}.mask.size[1]", errs, warns, 0.3),
                     feather=_num(mkd.get("feather_pct", 25), 0, 100, f"{pth}.mask.feather_pct", errs, warns, 25),
                     amount=_num(mkd.get("strength_pct", 60), 0, 100, f"{pth}.mask.strength_pct", errs, warns, 60),
                     invert=bool(mkd.get("invert", False)))
            s["mask"] = m.dict()
        if isinstance(cd.get("green_screen"), dict):
            s["chroma"] = _green_screen(cd["green_screen"], pth, errs, warns)
        elif "green_screen" in cd:
            s["chroma"] = None
        if isinstance(cd.get("picture_in_picture"), dict):
            s["pip"] = _pip(cd["picture_in_picture"], pth, errs, warns)
        elif "picture_in_picture" in cd:
            s["pip"] = None
        cl.settings = s
        cl.anim = _choice(cd.get("animation", "none"), ANIMS, f"{pth}.animation", errs, "none")
        mv = cd.get("move")
        if isinstance(mv, dict):
            for k, lo, hi in (("z0", 100, 300), ("z1", 100, 300), ("x0", -50, 50), ("x1", -50, 50), ("y0", -50, 50), ("y1", -50, 50)):
                if isinstance(mv.get(k), (int, float)) and not isinstance(mv.get(k), bool):
                    cl.move[k] = int(max(lo, min(hi, mv[k])))
        ti = cd.get("transition_in") or {}
        cl.transition = dict(type=_choice(ti.get("type", "cut"), TRANSITIONS, f"{pth}.transition_in.type", errs, "cut"),
                             dur=_num(ti.get("duration_s", 0.5), 0.1, 2.0, f"{pth}.transition_in.duration_s", errs, warns, 0.5))
        au = cd.get("audio") or {}
        cl.audio = AudioRack(gain_db=_num(au.get("gain_db", 0), -24, 12, f"{pth}.audio.gain_db", errs, warns, 0.0),
                             fade_in=_num(au.get("fade_in_s", 0), 0, 5, f"{pth}.audio.fade_in_s", errs, warns, 0.0),
                             fade_out=_num(au.get("fade_out_s", 0), 0, 5, f"{pth}.audio.fade_out_s", errs, warns, 0.0),
                             mute=bool(au.get("mute", False)), normalize=bool(au.get("normalize", False)))
        from .audio_fx import CATALOGUE as _AC
        cl.audio.chain = [k for k in (au.get("one_click") or []) if k in _AC]
        rb = str(au.get("replaced_by", "") or "")
        cl.audio.replace = rb if rb and os.path.isfile(rb) else ""
        for k in cd:
            if k not in ("id", "description", "source", "in_s", "out_s", "start_s", "end_s", "duration_s", "timecode", "take", "alternates", "stabilize",
                         "clone_vibe", "framing", "colour", "mask", "photo", "animation", "move", "transition_in", "audio", "speed", "speed_ramp",
                         "green_screen", "picture_in_picture"):
                warns.append(f"{pth}.{k}: unknown key ignored")
        P.clusters.append(cl)
        t_cursor = cl.end
    if texts:
        for i, td in enumerate(texts[0].get("items") or []):
            pth = f"tracks[T1].items[{i}]"
            if not isinstance(td, dict):
                errs.append(f"{pth}: must be a mapping")
                continue
            pos = td.get("position", [0.5, 0.82])
            P.texts.append(TextItem(
                text=str(td.get("text", "")), start=_num(td.get("start_s", 0), 0, 1e6, f"{pth}.start_s", errs, warns, 0.0),
                dur=_num(td.get("duration_s", 2.5), 0.1, 600, f"{pth}.duration_s", errs, warns, 2.5),
                x=_num(pos[0] if isinstance(pos, list) and len(pos) == 2 else 0.5, 0, 1, f"{pth}.position[0]", errs, warns, 0.5),
                y=_num(pos[1] if isinstance(pos, list) and len(pos) == 2 else 0.82, 0, 1, f"{pth}.position[1]", errs, warns, 0.82),
                size=_num(td.get("size_pct", 7), 2, 20, f"{pth}.size_pct", errs, warns, 7.0) / 100, color=str(td.get("color", "#ffffff")),
                bold=bool(td.get("bold", True)), family=str(td.get("typeface", "Inter")),
                anim=_choice(td.get("motion", "fade"), MOTIONS, f"{pth}.motion", errs, "fade"), shadow=bool(td.get("shadow", True)),
                style=_choice(td.get("style", "plain"), TEXT_STYLES, f"{pth}.style", errs, "plain"),
                depth=int(_num(td.get("depth", 0), 0, 100, f"{pth}.depth", errs, warns, 0) or 0),
                look3d=str(td.get("look3d", "block")), angle3d=int(td.get("angle3d", 45) or 45),
                pin=td.get("pinned") if isinstance(td.get("pinned"), dict) else {}, **_read_design(td.get("design")),
                **_read_caption(td)))
    for k in doc:
        if k not in ("steady_manifest", "project", "tracks", "pacing_notes", "audio_notes", "branches", "music", "sound_effects"):
            warns.append(f"{k}: unknown top-level key ignored")
    mu = doc.get("music")
    if isinstance(mu, dict) and isinstance(mu.get("file"), str):
        P.music = dict(path=mu["file"], vol=int(_num(mu.get("volume", 70), 0, 200, "music.volume", errs, warns, 70)),
                       duck=bool(mu.get("lower_under_speech", True)), fade=bool(mu.get("fade_out", True)),
                       start=_num(mu.get("start_s", 0), 0, 1e5, "music.start_s", errs, warns, 0.0))
    for i, s in enumerate(doc.get("sound_effects") or [] if isinstance(doc.get("sound_effects"), list) else []):
        if isinstance(s, dict) and isinstance(s.get("file"), str):
            P.sounds.append(dict(path=s["file"], t=_num(s.get("at_s", 0), 0, 1e6, f"sound_effects[{i}].at_s", errs, warns, 0.0),
                                 vol=int(_num(s.get("volume", 100), 0, 200, f"sound_effects[{i}].volume", errs, warns, 100))))
    P._n = max([int(c.id[1:]) for c in P.clusters if c.id[1:].isdigit()] + [len(P.clusters)])
    return (None if errs else P), errs, warns, meta
