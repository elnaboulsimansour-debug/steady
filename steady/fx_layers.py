"""Effect layers (Beta 1.0 (2)), the way Edits / CapCut work: effects are added from preview tiles as a list of
layers on the clip or photo. Each layer is one effect with its own strength and settings, and can be reordered,
hidden, duplicated or deleted. On video a layer also has timing (start, end, fade in, fade out), keyframes (any
setting, the strength included, can change over time) and a target: everything, only the person, or only the
background (the person is found with the same cut-out the Background tool uses).

A layer is a plain dict, saved in the project as it is:
    {"id": "ab12", "key": "rays", "amount": 70.0, "on": True, "p": {"x": 30.0}, "t0": 0.0, "t1": None,
     "fin": 0.0, "fout": 0.0, "kf": {"amount": [[0.0, 0.0], [1.5, 90.0]]}, "target": 0}
Times are seconds from the start of the clip. Video clips keep their list in settings["fx_layers"]; photos keep
it in fx.extra["_layers"]. For older versions of Steady the same effects are also written the old way (flat
{key: strength, "key.setting": v}), which they understand; this version ignores that copy when layers exist.
"""
import math
import uuid

import cv2
import numpy as np

from . import fx_pro as PRO

TARGETS = ["Everything", "Only the person", "Only the background"]
STD = ("amount", "t0", "t1", "fin", "fout", "target")


def new_layer(key, amount=70.0):
    return {"id": uuid.uuid4().hex[:8], "key": key, "amount": float(amount), "on": True, "p": {},
            "t0": 0.0, "t1": None, "fin": 0.0, "fout": 0.0, "kf": {}, "target": 0}


def copy_layer(L):
    import copy
    d = copy.deepcopy(L)
    d["id"] = uuid.uuid4().hex[:8]
    return d


def clean(layers):
    """Only well-formed layers of effects that exist (a project from a newer version may know more effects)."""
    from . import fx as FX
    out = []
    for L in layers or []:
        if isinstance(L, dict) and L.get("key") in FX.KEYS and L.get("key") != "grain_size":
            d = new_layer(L["key"], L.get("amount", 70.0))
            d.update({k: L[k] for k in L if k in d})
            if not isinstance(d.get("p"), dict):
                d["p"] = {}
            if not isinstance(d.get("kf"), dict):
                d["kf"] = {}
            out.append(d)
    return out


# ------------------------------------------------------------------------------------------- values over time
def _interp(keys, t):
    """Value of a keyframe track at time t: holds before the first and after the last key, eases in between."""
    ks = sorted((float(a), float(b)) for a, b in keys)
    if not ks:
        return None
    if t <= ks[0][0]:
        return ks[0][1]
    if t >= ks[-1][0]:
        return ks[-1][1]
    for (ta, va), (tb, vb) in zip(ks, ks[1:]):
        if ta <= t <= tb:
            u = (t - ta) / max(1e-6, tb - ta)
            u = u * u * (3 - 2 * u)
            return va + (vb - va) * u
    return ks[-1][1]


def value(L, name, t=0.0):
    """A layer's setting (or its strength, name "amount") at time t: keyframes first, then the set value, then
    the effect's default."""
    tr = (L.get("kf") or {}).get(name)
    if tr:
        v = _interp(tr, t)
        if v is not None:
            return float(v)
    if name == "amount":
        return float(L.get("amount", 70.0))
    v = (L.get("p") or {}).get(name)
    return PRO.default(L["key"], name) if v is None else float(v)


def set_key(L, name, t, v):
    tr = [k for k in (L.setdefault("kf", {}).get(name) or []) if abs(float(k[0]) - t) > 1e-3]
    tr.append([round(float(t), 3), float(v)])
    L["kf"][name] = sorted(tr)


def drop_key(L, name, t):
    tr = [k for k in ((L.get("kf") or {}).get(name) or []) if abs(float(k[0]) - t) > 0.02]
    if tr:
        L["kf"][name] = tr
    else:
        (L.get("kf") or {}).pop(name, None)


def key_at(L, name, t):
    return any(abs(float(k[0]) - t) <= 0.02 for k in ((L.get("kf") or {}).get(name) or []))


def envelope(L, t, dur=None):
    """0..1: whether the layer is on at time t, with its fades."""
    t0 = float(L.get("t0") or 0.0)
    t1 = L.get("t1")
    t1 = float(t1) if t1 is not None else (dur if dur is not None else float("inf"))
    if t < t0 or t > t1:
        return 0.0
    e = 1.0
    fi, fo = float(L.get("fin") or 0.0), float(L.get("fout") or 0.0)
    if fi > 0:
        e = min(e, (t - t0) / fi)
    if fo > 0 and math.isfinite(t1):
        e = min(e, (t1 - t) / fo)
    return max(0.0, min(1.0, e))


def fx_dict(L, t=0.0):
    """The old-style one-effect dict the effect engine understands, with every setting at time t."""
    key = L["key"]
    d = {key: value(L, "amount", t)}
    for spec in PRO.schema(key):
        d[f"{key}.{spec[0]}"] = value(L, spec[0], t)
    if key == "grain":
        d["grain_size"] = value(L, "size", t)
    return d


# ------------------------------------------------------------------------------------------- rendering
def needs_matte(layers):
    return any(L.get("on", True) and int(L.get("target") or 0) for L in layers or [])


def apply(bgr, layers, i=0, fps=30.0, t=0.0, dur=None, matte=None, photo=False):
    """Run the layers top to bottom on one frame. `matte` is a callable that returns the person matte (uint8, any
    size; 255 = person) or None - it is only called when a layer targets the person or the background."""
    from . import fx as FX
    out = bgr
    m_cache = []
    for L in layers or []:
        if not L.get("on", True) or L.get("key") not in FX.FUNCS and L.get("key") != "grain":
            continue
        if photo and L["key"] in FX.VIDEO_ONLY:
            continue
        env = 1.0 if photo else envelope(L, t, dur)
        if env <= 0:
            continue
        d = fx_dict(L, 0.0 if photo else t)
        d[L["key"]] *= env
        if d[L["key"]] <= 0:
            continue
        res = FX.apply_stack(out, d, i, fps)
        tg = int(L.get("target") or 0)
        if tg and res.shape == out.shape:
            if not m_cache:
                m_cache.append(_fit(matte() if matte else None, out.shape))
            m = m_cache[0]
            if m is not None:
                a = m if tg == 1 else 1.0 - m
                res = np.clip(out * (1 - a) + res * a + 0.5, 0, 255).astype(np.uint8)
        out = res
    return out


def _fit(m, shape):
    if m is None:
        return None
    m = np.asarray(m)
    if m.ndim == 3:
        m = m[..., 0]
    h, w = shape[:2]
    if m.shape[:2] != (h, w):
        m = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
    a = (m.astype(np.float32) / (255.0 if m.dtype == np.uint8 else 1.0))
    return a[..., None]


# ------------------------------------------------------------------------------------------- old projects
def from_fx(fx):
    """Layers from an old-style effects dict ({key: strength, "key.setting": v}), in the old stack order."""
    from . import fx as FX
    fx = fx or {}
    out = []
    for key in FX.ORDER:
        a = float(fx.get(key) or 0)
        if a <= 0:
            continue
        L = new_layer(key, a)
        for spec in PRO.schema(key):
            v = fx.get(f"{key}.{spec[0]}")
            if v is not None:
                L["p"][spec[0]] = float(v)
        if key == "grain" and fx.get("grain_size") is not None:
            L["p"]["size"] = float(fx["grain_size"])
        out.append(L)
    return out


def flat(layers):
    """The old-style dict for older versions of Steady: each effect once (strengths of duplicates added, max
    100), with the first layer's settings. Hidden layers are left out."""
    d = {}
    for L in layers or []:
        if not L.get("on", True):
            continue
        key = L["key"]
        a = value(L, "amount", 0.0)
        if a <= 0:
            continue
        if key not in d:
            for spec in PRO.schema(key):
                d[f"{key}.{spec[0]}"] = value(L, spec[0], 0.0)
            if key == "grain":
                d["grain_size"] = value(L, "size", 0.0)
        d[key] = min(100.0, d.get(key, 0.0) + a)
    return d


# ------------------------------------------------------------------------------------------- photo person matte
_PHOTO_MATTE = {}


def photo_matte(img):
    """The person matte for a photo, from the background remover (None when it isn't downloaded). Cached by the
    photo's shapes, so brightness or colour edits don't recompute it."""
    from . import bgremove as BG
    if not BG.available():
        return None
    small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (24, 24), interpolation=cv2.INTER_AREA).astype(np.float32)
    small = (small - small.mean()) / (small.std() + 1e-3)
    sig = (img.shape[:2], np.clip(np.round(small * 1.5), -3, 3).astype(np.int8).tobytes())
    m = _PHOTO_MATTE.get(sig)
    if m is None:
        h, w = img.shape[:2]
        s = min(1.0, 1024.0 / max(h, w))
        work = cv2.resize(img, (max(8, int(w * s)), max(8, int(h * s))), interpolation=cv2.INTER_AREA) if s < 1 else img
        a = BG.alpha(work)
        m = (np.clip(a, 0, 1) * 255).astype(np.uint8) if a.dtype != np.uint8 else a
        if len(_PHOTO_MATTE) > 6:
            _PHOTO_MATTE.clear()
        _PHOTO_MATTE[sig] = m
    return m
