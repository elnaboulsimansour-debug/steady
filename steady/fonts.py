"""The title-font library: ~90 open-licence (OFL) Google Fonts shipped in assets/fonts/library, in categories.

Loaded lazily (registering 90 files costs ~0.3 s, so it happens the first time a font list is needed or a title
uses a library family, or a moment after the window opens). index.json lists file, family, category and the
scripts each font can write (latin, latin-ext, cyrillic, arabic, devanagari) so the picker can filter by the
language of the text being typed.
"""
import json
import os
import threading

from PySide6.QtGui import QFontDatabase

from . import theme as T

LIB = os.path.join(T.ASSETS, "fonts", "library")
CATEGORIES = ["All", "Display", "Sans", "Serif", "Script", "Tech", "Arabic", "Devanagari"]
_lock = threading.Lock()
_loaded = False
_index = []           # dicts: family, category, scripts, file, weight


def _read_index():
    try:
        with open(os.path.join(LIB, "index.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:          # noqa
        return []


def ensure_loaded():
    """Register every library font with Qt (once). Safe to call from any thread."""
    global _loaded, _index
    if _loaded:
        return
    with _lock:
        if _loaded:
            return
        idx = _read_index()
        seen = set()
        for d in idx:
            path = os.path.join(LIB, d["file"])
            if not os.path.isfile(path):
                continue
            i = QFontDatabase.addApplicationFont(path)
            fams = QFontDatabase.applicationFontFamilies(i) if i >= 0 else []
            if fams:
                d["family"] = fams[0]
            key = (d["family"], d["category"])
            if key in seen:            # two weights of one family: list it once (the heavier is picked by Bold)
                continue
            seen.add(key)
            _index.append(d)
        # the interface's own variable fonts (registered by theme.load_fonts): every weight, many languages
        have = {d["family"] for d in _index}
        bundled = [("Inter", "Sans", ["latin", "latin-ext", "cyrillic"]),
                   ("Montserrat", "Sans", ["latin", "latin-ext", "cyrillic"]),
                   ("Oswald", "Display", ["latin", "latin-ext", "cyrillic"]),
                   ("Playfair Display", "Serif", ["latin", "latin-ext", "cyrillic"]),
                   ("IBM Plex Sans Arabic", "Arabic", ["arabic", "latin"]),
                   ("Noto Sans Devanagari", "Devanagari", ["devanagari", "latin"]),
                   ("JetBrains Mono", "Tech", ["latin", "latin-ext", "cyrillic"])]
        db = set(QFontDatabase.families())
        front = [dict(file="", family=f, category=c, weight=400, scripts=sc, variable=True)
                 for f, c, sc in bundled if f in db and f not in have]
        _index[:0] = front
        _loaded = True


def entries(category="All", script=None):
    """Library fonts, optionally one category and only those that can write `script`."""
    ensure_loaded()
    out = []
    for d in _index:
        if category not in ("All", None) and d["category"] != category:
            continue
        if script and script not in d.get("scripts", []):
            continue
        out.append(d)
    return out


def families():
    ensure_loaded()
    fams = [T.FAMILY] + ([T.DISPLAY] if T.DISPLAY else [])
    for d in _index:
        if d["family"] not in fams:
            fams.append(d["family"])
    return fams


def script_of(text):
    """Which script a piece of text needs (so the picker only offers fonts that can write it)."""
    for ch in text or "":
        o = ord(ch)
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0xFB50 <= o <= 0xFEFF:
            return "arabic"
        if 0x0900 <= o <= 0x097F:
            return "devanagari"
        if 0x0400 <= o <= 0x04FF:
            return "cyrillic"
    return None


def category_of(family):
    ensure_loaded()
    for d in _index:
        if d["family"] == family:
            return d["category"]
    return None
