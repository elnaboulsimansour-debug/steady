"""Languages: English, العربية, Français, Español, Deutsch, Italiano, Português, Türkçe, Русский, हिन्दी, اردو
(Arabic and Urdu right-to-left).

How it works
- Every visible English string goes through t(). Most never need to be wrapped by hand: install() hooks
  Qt's text setters (labels, buttons, tooltips, combo items, list items, window titles, placeholders) and
  retranslate() walks a finished window once, so strings set in constructors are covered too.
- Our own painted widgets (rail, segmented controls, dot-matrix labels, cards, the status ticker) call t()
  where they draw.
- Tables live in steady/locales/<code>.json: {"English": "translation"}. Lookup is exact first, then
  case-insensitive (an ALL-CAPS label uses the translation of the same words in any case), then templates
  with numbers ("READY  {} FRAMES").
- Arabic: the window mirrors (Qt.RightToLeft) and Arabic glyphs come from IBM Plex Sans Arabic, set as the
  substitute for every UI family so mixed Latin/Arabic text stays in one consistent style.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
LOCALES = os.path.join(HERE, "locales")
LANGS = {"en": "English", "ar": "العربية", "fr": "Français", "es": "Español", "de": "Deutsch", "it": "Italiano",
         "pt": "Português", "tr": "Türkçe", "ru": "Русский", "hi": "हिन्दी", "ur": "اردو"}
RTL = {"ar", "ur"}
# the face that carries each script where Steady's own fonts have no glyphs (mono stays mono where it can)
SCRIPT_FONT = {"ar": "IBM Plex Sans Arabic", "ur": "IBM Plex Sans Arabic", "ru": "JetBrains Mono", "hi": "Noto Sans Devanagari"}


def ui_family(default="Space Mono"):
    """Family for UI text in the current language."""
    return SCRIPT_FONT.get(LANG, default)


def sans_family():
    """Readable sans for sentences in the current language."""
    return {"ar": "IBM Plex Sans Arabic", "ur": "IBM Plex Sans Arabic", "hi": "Noto Sans Devanagari"}.get(LANG, "Inter")

LANG = "en"
_table = {}
_ci = {}
_templates = []
_harvest = set() if os.environ.get("STEADY_I18N_HARVEST") else None
_NUM = re.compile(r"(-?\d+(?:[.,:]\d+)*%?)")
_installed = False
draw_raw = None          # QPainter.drawText before the hook (titles burned into videos must stay as typed)


def load(lang):
    """Activate a language (call before the first widget is built)."""
    global LANG, _table, _ci, _templates
    LANG = lang if lang in LANGS else "en"
    _table, _ci, _templates = {}, {}, []
    if LANG != "en":
        p = os.path.join(LOCALES, LANG + ".json")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                _table = json.load(f)
    for k, v in _table.items():
        _ci.setdefault(_norm(k), v)
        if "{}" in k:                                   # templates: "READY  {} FRAMES" -> regex
            pat = "^" + re.escape(_norm(k)).replace(r"\{\}", r"(.+?)") + "$"
            _templates.append((re.compile(pat), v))
    return LANG


def is_rtl():
    return LANG in RTL


def _norm(s):
    return re.sub(r"\s+", " ", s.strip()).lower()


def _case(src, out):
    """Keep the source's shouting: an ALL-CAPS English label stays all caps where the script has case."""
    if src.isupper() and LANG not in RTL:
        if LANG == "tr":                                # Turkish dotted / dotless i
            out = out.replace("i", "İ").replace("ı", "I")
        return out.upper()
    if LANG not in RTL and not src.isupper() and out.isupper() and sum(c.isalpha() for c in out) > 1:
        # found through the shouting key ("BOLD") for a sentence-case label ("Bold"): speak normally
        if LANG == "tr":
            out = out[:1] + out[1:].replace("I", "ı").replace("İ", "i").lower()
        else:
            out = out[:1] + out[1:].lower()
    return out


_AR = re.compile("[\u0600-\u06ff]")
_LAT = re.compile("[A-Za-z]")


def _bidi(out):
    """Arabic text that starts with a Latin word (\"STEADY 5 · تجريبي\") must still read right-to-left:
    a right-to-left mark makes the paragraph RTL wherever Qt decides direction from the first letter."""
    if LANG in RTL and isinstance(out, str) and not out.startswith("\u200f") and _AR.search(out):
        m = _LAT.search(out)
        if m and m.start() < _AR.search(out).start():
            return "\u200f" + out
    return out


# 7.0 speaks in sentence case. Old labels were written in ALL CAPS ("EXPORT VIDEO", "+ CLIP"); every string that
# reaches the screen through t() is quietened here, in every language, so no label shouts. Acronyms and units stay.
QUIET = True
ACRONYMS = {"AI", "FPS", "HDR", "SDR", "LUT", "LUTS", "MP4", "MOV", "MKV", "GPU", "CPU", "ONNX", "ND", "ISO", "RGB",
            "HSL", "UI", "OK", "TV", "RAW", "JPEG", "JPG", "PNG", "WAV", "MP3", "EXR", "PDF", "HD", "UHD", "LUFS", "EQ",
            "ID", "URL", "USB", "AAC", "HEVC", "GIF", "SRT", "VFX", "WEBM", "FLAC", "AVI", "TIFF", "HEIC", "DNG", "RIFE",
            "ESRGAN", "LAMA", "IMU", "GPMF", "CAMM", "NCNN", "ALT", "CTRL", "ESC", "SHIFT", "GB", "MB",
            "KB", "TB", "ASMR", "BPM", "S-LOG", "V-LOG", "ACES", "DCI", "NTSC", "PAL", "CRF", "MSAA",
            "API", "QR", "VR", "XR", "ETA", "FAQ", "TTS", "STT", "B&W", "RTL", "LTR", "HDMI", "VHS", "CCTV", "UV",
            "8MM", "16MM", "35MM", "M4A", "OGG", "OPUS", "X4PLUS", "NVIDIA", "AMD", "GITHUB"}
_KEEP_UNIT = {"K", "MB", "GB", "KB", "TB", "D", "HDR", "MM"}
_UNIT = {"DB": "dB", "LUFS": "LUFS"}
_WORD = re.compile(r"([^\W\d_][\w'’.+&/-]*|\d[\w.,'’+&/-]*)", re.UNICODE)


_qcache = {}


def _lower(w):
    if LANG == "tr":
        w = w.replace("I", "ı").replace("İ", "i")
    return w.lower()


def quiet(s):
    """ALL-CAPS -> Sentence case, keeping acronyms (AI, HDR, MP4), units (4K, 24 fps, -3 dB) and Alt+K keys."""
    if not QUIET or not isinstance(s, str) or s.upper() != s:          # fast exit: anything with a lower-case letter
        return s
    hit = _qcache.get(s)
    if hit is not None:
        return hit
    letters = [c for c in s if c.isalpha() and c.lower() != c.upper()]
    if len(letters) < 3:                       # "AA", "OK", "4K": too short to be shouting
        return s
    out, first = [], True

    def fix(m):
        nonlocal first
        w = m.group(0)
        core = w.strip(".,:;!?'’+-&/")
        if core.upper() == "DB":
            res = w.replace(core, "dB")
        elif core.upper() in ACRONYMS or (len(core) == 1 and core.isalpha() and not first and core != "A"):
            res = w if core.upper() != "A" else _lower(w)
        elif any(c.isdigit() for c in w):
            res = re.sub(r"[^\W\d_]+", lambda u: _UNIT.get(u.group(0), u.group(0) if u.group(0) in _KEEP_UNIT
                                                              else _lower(u.group(0))), w)
        elif "/" in w and all(p.upper() in ACRONYMS for p in w.split("/") if p):
            res = w
        else:
            res = _lower(w)
            if first:
                res = res[:1].upper() + res[1:] if LANG != "tr" or res[:1] != "i" else "İ" + res[1:]
        first = False
        return res
    out = _WORD.sub(fix, s)
    if len(_qcache) > 4000:
        _qcache.clear()
    _qcache[s] = out
    return out


def t(s):
    return quiet(_bidi(_t(s)))


def _tr(s):
    """Translation without the sentence-case pass (for text measured or painted that may be the user's own)."""
    return _bidi(_t(s)) if LANG != "en" else s


def _t(s):
    if not s or not isinstance(s, str):
        return s
    if _harvest is not None and LANG == "en" and any(c.isalpha() for c in s):
        _harvest.add(s)
    if LANG == "en":
        return s
    v = _table.get(s)
    if v is not None:
        return _case(s, v)
    n = _norm(s)
    v = _ci.get(n)
    if v is not None:
        lead = s[: len(s) - len(s.lstrip())]
        trail = s[len(s.rstrip()):]
        return lead + _case(s.strip(), v) + trail
    if _NUM.search(s):
        for rx, v in _templates:
            m = rx.match(n)
            if m:
                out = v
                for g in m.groups():
                    out = out.replace("{}", g, 1)
                return _case(s.strip(), out)
    # multi-line text: translate line by line
    if "\n" in s:
        parts = s.split("\n")
        tr = [t(p) for p in parts]
        if tr != parts:
            return "\n".join(tr)
    return s


def save_harvest(path=None):
    path = path or os.environ.get("STEADY_I18N_HARVEST")
    if _harvest is None or not path:
        return
    old = set()
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            old = set(json.load(f))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sorted(old | _harvest), f, ensure_ascii=False, indent=0)


# ---------------------------------------------------------------------------------------- Qt hooks
def install(app):
    """Hook Qt's text setters once; set direction and the Arabic font substitution."""
    global _installed
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import (QAbstractButton, QComboBox, QLabel, QLineEdit, QListWidget, QTabWidget,
                                   QWidget)
    app.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
    if LANG != "en":
        sub_fam = SCRIPT_FONT.get(LANG, "IBM Plex Sans Arabic")
        for fam in ("Space Mono", "Archivo Black", "Anton", "Bebas Neue", "Inter", "Consolas", "Segoe UI"):
            QFont.insertSubstitution(fam, sub_fam)
    if _installed:
        return
    if LANG == "en" and _harvest is None and not QUIET:
        return                                          # nothing to hook yet; a later language switch installs it
    _installed = True

    def wrap(cls, name, arg=0):
        orig = getattr(cls, name)

        def f(self, *a):
            a = list(a)
            if len(a) > arg and isinstance(a[arg], str):
                a[arg] = t(a[arg])
            return orig(self, *a)
        setattr(cls, name, f)

    wrap(QLabel, "setText")
    wrap(QAbstractButton, "setText")
    wrap(QWidget, "setToolTip")
    wrap(QWidget, "setWindowTitle")
    wrap(QLineEdit, "setPlaceholderText")
    wrap(QComboBox, "setItemText", 1)
    wrap(QTabWidget, "setTabText", 1)
    orig_add = QComboBox.addItem

    def add_item(self, *a):
        a = list(a)
        for i, x in enumerate(a):
            if isinstance(x, str):
                a[i] = t(x)
                break
        return orig_add(self, *a)
    QComboBox.addItem = add_item
    orig_items = QComboBox.addItems
    QComboBox.addItems = lambda self, items: orig_items(self, [t(x) for x in items])
    # painted widgets: any string a QPainter draws goes through t() (exact table hits only change it)
    global draw_raw
    from PySide6.QtGui import QPainter
    draw_raw = QPainter.drawText

    def draw_text(self, *a):
        a = [_tr(x) if isinstance(x, str) else x for x in a]      # translate only: painted text may be user content
        return draw_raw(self, *a)
    QPainter.drawText = draw_text
    # measuring and eliding must see the translated text too, or painted labels get cut in English
    from PySide6.QtGui import QFontMetrics, QFontMetricsF
    for cls in (QFontMetrics, QFontMetricsF):
        for name in ("elidedText", "horizontalAdvance"):
            def mk(orig):
                def f(self, *a):
                    if a and isinstance(a[0], str):
                        a = (_tr(a[0]),) + tuple(a[1:])
                    return orig(self, *a)
                return f
            setattr(cls, name, mk(getattr(cls, name)))
    orig_li = QListWidget.addItem
    QListWidget.addItem = lambda self, x: orig_li(self, t(x) if isinstance(x, str) else x)


def retranslate(root):
    """Translate everything already built under `root` (constructor texts never pass through the hooks)."""
    if LANG == "en" and _harvest is None and not QUIET:
        return
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel, QLineEdit, QListWidget, QWidget
    for w in [root] + root.findChildren(QWidget):
        try:
            if w.property("i18n_done"):
                continue
            if isinstance(w, (QLabel, QAbstractButton)) and w.text():
                w.setText(w.text())
            if w.toolTip():
                w.setToolTip(w.toolTip())
            if isinstance(w, QLineEdit) and w.placeholderText():
                w.setPlaceholderText(w.placeholderText())
            if isinstance(w, QComboBox):
                for i in range(w.count()):
                    w.setItemText(i, w.itemText(i))
            if isinstance(w, QListWidget):
                for i in range(w.count()):
                    it = w.item(i)
                    it.setText(t(it.text()))
            if w.isWindow() and w.windowTitle():
                w.setWindowTitle(w.windowTitle())
            w.setProperty("i18n_done", True)
        except RuntimeError:
            pass


def system_lang():
    """The Windows display language, if Steady speaks it."""
    try:
        from PySide6.QtCore import QLocale
        code = QLocale.system().name()[:2]
        return code if code in LANGS else "en"
    except Exception:
        return "en"


def watch_windows(app):
    """Translate every dialog / pop-up the first time it is shown."""
    from PySide6.QtCore import QEvent, QObject

    from PySide6.QtWidgets import QAbstractButton, QLabel

    SHOW = QEvent.Show

    class _F(QObject):
        busy = False

        def eventFilter(self, obj, ev):
            if _F.busy:                                   # never re-enter (Qt can nest events inside a handler)
                return False
            try:
                if ev.type() != SHOW:
                    return False
            except Exception:
                return False
            _F.busy = True
            try:
                self._shown(obj)
            except Exception:
                pass
            finally:
                _F.busy = False
            return False

        def _shown(self, obj):
            if True:
                if getattr(obj, "isWindow", None) and obj.isWindow():
                    retranslate(obj)
                elif isinstance(obj, (QLabel, QAbstractButton)) and not obj.property("i18n_done"):
                    # widgets built after the window was shown (lazy panels): their constructor text too
                    try:
                        if obj.text():
                            obj.setText(obj.text())
                        if obj.toolTip():
                            obj.setToolTip(obj.toolTip())
                        obj.setProperty("i18n_done", True)
                    except RuntimeError:
                        pass
    app._i18n_filter = _F(app)
    app.installEventFilter(app._i18n_filter)
    try:                                                  # leave quietly: no filter while the app tears down
        app.aboutToQuit.connect(lambda: app.removeEventFilter(app._i18n_filter))
    except Exception:
        pass
