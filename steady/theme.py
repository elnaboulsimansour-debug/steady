"""Steady visual identity: two themes (DARK - graphite and signal green; LIGHT - paper white, ink and a deeper green),
mono type, hairlines, dot-matrix readouts.

Colours are module-level names so every widget can write `T.BG`; `apply(name)` rebinds them and bumps
`VERSION`, which custom-painted widgets watch to repaint. Call `apply()` before the first widget is built."""
import os

from PySide6.QtGui import QFont, QFontDatabase

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")

THEMES = {
    # DARK (7.0): graphite surfaces in four steps, the picture is the brightest thing on screen; Steady green marks
    # only what is active - the main action, the playhead, the selection.
    "dark":  dict(BG="#121316", PANEL="#191a1e", PANEL2="#212227", LINE="#27282e", LINE2="#36373e", TEXT="#ededef",
                  MUTED="#a3a4ab", FAINT="#6e6f76", GREEN="#3fcb82", GREEN_DIM="#1d5a3b", TRACK="#2a2b31", SHADOW=90,
                  OVER="#2a2b31", SEL="#1a3326", WARN="#f5a524", ACCENT2="#5cc8ff", ON="#04150c", HOV="#26272c",
                  VIEW="#0c0d0f", RED="#ef5350", GREEN_HI="#5fdc9a"),
    # LIGHT: cool paper white, near-black ink, the green deepened so it still reads on white. The stage stays a
    # neutral mid-light grey so colour judgements are not thrown by a glaring white frame around the picture.
    "light": dict(BG="#f2f3f5", PANEL="#ffffff", PANEL2="#eceef1", LINE="#e0e2e7", LINE2="#cdd0d7", TEXT="#121316",
                  MUTED="#5b5e66", FAINT="#999ca4", GREEN="#0d8350", GREEN_DIM="#a9dfc2", TRACK="#e2e4e8", SHADOW=40,
                  OVER="#e5e7eb", SEL="#ddf3e7", WARN="#c46f00", ACCENT2="#1a86c8", ON="#ffffff", HOV="#eaecef",
                  VIEW="#dcdee3", RED="#d23c3c", GREEN_HI="#0a6f43"),
}
THEME_LABELS = {"dark": "Dark theme", "light": "Light theme"}

NAME = "dark"
VERSION = 0
FAMILY = "Space Mono"
DISPLAY = "Space Mono"          # headline family (set by load_fonts if a display font is bundled)

# live colour names (rebound by apply)
BG = PANEL = PANEL2 = LINE = LINE2 = TEXT = MUTED = FAINT = GREEN = GREEN_DIM = TRACK = OVER = SEL = WARN = ACCENT2 = ON = HOV = ""
VIEW = RED = GREEN_HI = ""
RADIUS = 6            # controls; panels 10, dialogs 14
SHADOW = 90


def apply(name="dark"):
    """Switch palette. Returns the theme name actually applied."""
    global NAME, VERSION
    if name not in THEMES:                    # "ember" (retired in Beta 1.0 (2)) and anything unknown land on Dark
        name = "dark"
    t = THEMES.get(name, THEMES["dark"])
    g = globals()
    for k, v in t.items():
        g[k] = v
    NAME = name if name in THEMES else "dark"
    VERSION += 1
    return NAME


def motion():
    """UI animation on? Off in the ECO profile (springs=False), so slow PCs stay snappy."""
    try:
        from . import motion as _m
        from . import perf
        return bool(_m.ENABLED and perf.profile().get("springs", True))
    except Exception:
        return True


def is_light():
    return NAME == "light"


apply("dark")


def load_fonts():
    """Bundled fonts: Space Mono for UI, and any display family in assets/fonts/display."""
    global FAMILY, DISPLAY
    ok = False
    d = os.path.join(ASSETS, "fonts")
    fams = {}
    for root, _dirs, files in os.walk(d) if os.path.isdir(d) else []:
        if os.path.basename(root) == "library":          # the big title-font library loads lazily (fonts.py)
            continue
        for f in files:
            if f.lower().endswith((".ttf", ".otf")):
                i = QFontDatabase.addApplicationFont(os.path.join(root, f))
                if i >= 0:
                    ok = True
                    for fam in QFontDatabase.applicationFontFamilies(i):
                        fams[fam] = os.path.basename(root)
    if not ok:
        FAMILY = "Consolas"
    for fam, folder in fams.items():
        if folder == "display":
            DISPLAY = fam
            break
    return FAMILY


def families():
    """Font families offered for text overlays: the library (fonts.py) first, then bundled and system faces."""
    from . import fonts
    lib = fonts.families()
    if lib:
        return lib
    have = set(QFontDatabase.families())
    pref = [FAMILY, DISPLAY, "Anton", "Bebas Neue", "Oswald", "Archivo Black", "Playfair Display", "Inter",
            "Montserrat", "Lora", "Caveat", "Arial", "Impact", "Georgia", "Verdana", "Courier New"]
    out = []
    for f in pref:
        if f and f in have and f not in out:
            out.append(f)
    return out or [FAMILY]


def sans():
    """The interface family: Inter (IBM Plex Sans Arabic for Arabic and Urdu, Noto Sans Devanagari for Hindi)."""
    from . import i18n
    return i18n.sans_family()


def mono(px=12, bold=False, spacing=0.0):
    """Small interface labels. Historically monospace; now the interface sans at a medium weight, with the
    tracking scaled for it, which reads cleaner in every language. Numbers stay aligned (tabular figures)."""
    f = QFont(sans())
    f.setPixelSize(px)
    f.setWeight(QFont.DemiBold if bold else QFont.Medium)
    if spacing and not _rtl():
        f.setLetterSpacing(QFont.AbsoluteSpacing, min(0.3, spacing * 0.2))
    try:
        f.setFeature(QFont.Tag("tnum"), 1)
    except Exception:                                   # noqa  (older Qt)
        pass
    return f


def code(px=12, bold=False):
    """True monospace, for code and the project-as-code view."""
    f = QFont(FAMILY)
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def _rtl():
    """Arabic letters must join and Devanagari letters form clusters: no letter spacing in those interfaces."""
    from . import i18n
    return i18n.is_rtl() or i18n.LANG in ("hi",)


def ui_font(px=12, bold=False):
    """Readable sans for sentences (help text, the tour, sheets): Inter, or IBM Plex Sans Arabic for Arabic."""
    from . import i18n
    f = QFont(i18n.sans_family())
    f.setPixelSize(px)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def disp(px=20, bold=True, spacing=0.0):
    f = QFont(DISPLAY or FAMILY)
    f.setPixelSize(px)
    f.setBold(bold)
    if spacing and not _rtl():
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def qss():
    out = _qss()
    if _rtl():
        import re
        out = re.sub(r"letter-spacing:\s*[\d.]+px;", "", out)
    return out


def _qss():
    return f"""
* {{ font-family: '{sans()}','Inter','Segoe UI',sans-serif; font-size: 12px; color: {TEXT}; outline: none; }}
QWidget#root, QDialog {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#faint {{ color: {FAINT}; }}
QLabel#cap {{ color: {MUTED}; font-size: 11px; font-weight: 600; }}
QLabel#rowLabel {{ color: {TEXT}; font-size: 12px; }}
QLabel#value {{ color: {TEXT}; font-size: 12px; font-weight: 500; }}
QLabel#hint {{ color: {MUTED}; font-size: 12px; background: {PANEL2}; border: none; border-radius: 8px; padding: 9px 11px; }}
QLabel#pageTitle {{ font-size: 17px; font-weight: 600; color: {TEXT}; }}
QLabel#pageDesc {{ color: {MUTED}; font-size: 12px; }}
QPlainTextEdit#titleEdit {{ font-size: 14px; padding: 8px 10px; }}
QToolButton#styleTile {{ background: transparent; border: 1px solid {LINE}; border-radius: 9px; padding: 2px; }}
QToolButton#styleTile:hover {{ border-color: {LINE2}; background: {HOV}; }}
QToolButton#styleTile:checked {{ border: 1.5px solid {GREEN}; }}
QPushButton {{ background: {PANEL2}; border: 1px solid {LINE2}; border-radius: 6px; padding: 5px 12px;
  font-size: 12px; font-weight: 500; color: {TEXT}; }}
QPushButton:hover {{ background: {OVER}; border-color: {LINE2}; }}
QPushButton:pressed {{ background: {LINE}; }}
QPushButton:checked {{ background: {SEL}; border-color: {GREEN_DIM}; color: {GREEN}; }}
QPushButton:disabled {{ color: {FAINT}; border-color: {LINE}; background: transparent; }}
QPushButton#primary {{ background: {GREEN}; color: {ON}; border: 1px solid {GREEN}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {GREEN_HI}; border-color: {GREEN_HI}; }}
QPushButton#primary:disabled {{ background: {PANEL2}; color: {FAINT}; border-color: {LINE}; }}
QPushButton#go {{ background: {GREEN}; color: {ON}; border: 1px solid {GREEN}; font-weight: 600; font-size: 13px;
  padding: 10px; border-radius: 8px; }}
QPushButton#go:hover {{ background: {GREEN_HI}; border-color: {GREEN_HI}; }}
QPushButton#go:disabled {{ background: {PANEL2}; color: {FAINT}; border-color: {LINE}; }}
QPushButton#go[busy="true"] {{ background: transparent; color: {GREEN}; border: 1px solid {GREEN_DIM}; }}
QPushButton#play {{ background: {GREEN}; border: none; border-radius: 18px; padding: 0; min-width: 36px; max-width: 36px;
  min-height: 36px; max-height: 36px; }}
QPushButton#play:hover {{ background: {GREEN_HI}; }}
QPushButton#orig {{ background: transparent; border: 1px solid {LINE2}; border-radius: 6px; color: {MUTED}; padding: 4px 10px; }}
QPushButton#orig:hover {{ color: {TEXT}; background: {HOV}; }}
QPushButton#orig:pressed, QPushButton#orig[on="true"] {{ color: {GREEN}; border-color: {GREEN_DIM}; background: {SEL}; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {MUTED}; padding: 5px 8px; }}
QPushButton#ghost:hover {{ color: {TEXT}; background: {HOV}; }}
QPushButton#ghost:checked {{ color: {GREEN}; background: {SEL}; }}
QPushButton#searchbox {{ background: {PANEL2}; border: 1px solid {LINE}; color: {FAINT}; text-align: left;
  padding: 4px 10px; font-weight: 400; }}
QPushButton#searchbox:hover {{ border-color: {LINE2}; color: {MUTED}; }}
QPushButton#tool {{ background: transparent; border: 1px solid transparent; color: {TEXT}; padding: 4px 10px; }}
QPushButton#tool:hover {{ background: {OVER}; }}
QPushButton#tool:checked {{ background: {SEL}; color: {GREEN}; border-color: {GREEN_DIM}; }}
QPushButton#chip {{ background: {PANEL2}; border: 1px solid transparent; border-radius: 8px; padding: 7px 10px;
  font-weight: 500; }}
QPushButton#chip:hover {{ background: {OVER}; border-color: {LINE2}; }}
QPushButton#chip:pressed {{ background: {LINE2}; }}
QPushButton#chip:checked {{ background: {SEL}; border-color: {GREEN_DIM}; color: {GREEN}; }}
QPushButton#chip:disabled {{ background: transparent; color: {FAINT}; border-color: {LINE}; }}
QPushButton#bar {{ background: transparent; border: 1px solid transparent; color: {TEXT}; padding: 5px 9px; }}
QPushButton#bar:hover {{ background: {OVER}; }}
QPushButton#bar:disabled {{ color: {FAINT}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ width: 10px; background: transparent; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINE2}; min-height: 30px; border-radius: 3px; }}
QScrollBar::handle:vertical:hover {{ background: {FAINT}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {LINE2}; min-width: 30px; border-radius: 3px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QProgressBar {{ background: {LINE}; border: none; max-height: 4px; min-height: 4px; color: transparent; border-radius: 2px; }}
QProgressBar::chunk {{ background: {GREEN}; border-radius: 2px; }}
QToolTip {{ background: {OVER}; color: {TEXT}; border: 1px solid {LINE2}; border-radius: 6px; padding: 6px 8px; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE2}; border-radius: 8px; padding: 5px; }}
QMenu::item {{ padding: 6px 26px 6px 10px; border-radius: 5px; color: {TEXT}; }}
QMenu::item:selected {{ background: {OVER}; }}
QMenu::item:disabled {{ color: {FAINT}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 6px; }}
QMessageBox, QFileDialog {{ background: {PANEL}; }}
QLineEdit, QPlainTextEdit, QTextEdit {{ background: {PANEL2}; border: 1px solid {LINE2}; border-radius: 6px; padding: 6px 9px;
  selection-background-color: {GREEN}; selection-color: {ON}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {GREEN}; }}
QComboBox {{ background: {PANEL2}; border: 1px solid {LINE2}; border-radius: 6px; padding: 5px 9px; }}
QComboBox:hover {{ background: {OVER}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE2}; selection-background-color: {OVER};
  selection-color: {TEXT}; outline: none; padding: 4px; }}
QCheckBox {{ spacing: 8px; }}
QListWidget {{ background: {PANEL2}; border: 1px solid {LINE}; border-radius: 6px; padding: 3px; outline: none; }}
QListWidget::item {{ padding: 5px 7px; border-radius: 4px; color: {TEXT}; }}
QListWidget::item:hover {{ background: {HOV}; }}
QListWidget::item:selected {{ background: {SEL}; color: {GREEN}; }}
QSplitter::handle {{ background: {BG}; }}
"""
