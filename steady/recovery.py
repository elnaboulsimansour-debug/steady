"""Never lose work (1.0): while a video project is open, a copy is written every 45 seconds. If Steady closes
without saying goodbye (a crash, a power cut), the next start offers it back with one click."""
import os
import time

from PySide6.QtCore import QTimer

HOME = os.path.join(os.path.expanduser("~"), ".steady")
COPY = os.path.join(HOME, "recovery.steady.yaml")
LOCK = os.path.join(HOME, "running.lock")
LAST = os.path.join(HOME, "last.steady.yaml")        # the project that was open when Steady was closed
_win = None
_last = {"text": ""}
_state = {"restoring": False}


def _write(win):
    if win is None or not win.project.clusters or win.is_photo() or _state["restoring"]:
        return False
    from . import manifest as MF
    if win.cl is not None:
        win.cl.settings = win.capture()
    text = MF.export(win.project, win.project_meta())
    if text == _last["text"] and os.path.isfile(COPY):
        return True
    os.makedirs(HOME, exist_ok=True)
    tmp = COPY + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, COPY)
    _last["text"] = text
    return True


def save_now():
    try:
        return _write(_win)
    except Exception:                                     # noqa - recovery must never break anything
        return False


def attach(win):
    """Start the 45 s safety copy; remember whether the last run ended cleanly."""
    global _win
    _win = win
    win._crashed_before = os.path.isfile(LOCK) and os.path.isfile(COPY)
    try:
        os.makedirs(HOME, exist_ok=True)
        with open(LOCK, "w") as f:
            f.write(f"{os.getpid()} {time.time():.0f}")
    except OSError:
        pass
    t = QTimer(win)
    t.setInterval(45000)
    t.timeout.connect(lambda: None if getattr(win, "busy", None) else save_now())
    t.start()
    win._recovery_timer = t


def last_name():
    """File name of the last project's first clip, or '' if there is none to continue."""
    try:
        import re
        t = open(LAST, encoding="utf-8").read(4000)
        m = re.search(r"source:\s*['\"]?([^'\"\n]+)", t)
        return os.path.basename(m.group(1).strip()) if m else os.path.basename(LAST)
    except OSError:
        return ""


def clean_exit(win=None):
    """Closed normally: keep the open project to continue next time; the crash copy is not needed."""
    try:
        if win is not None and win.project.clusters and not win.is_photo():
            from . import manifest as MF
            if win.cl is not None:
                win.cl.settings = win.capture()
            os.makedirs(HOME, exist_ok=True)
            with open(LAST, "w", encoding="utf-8") as f:
                f.write(MF.export(win.project, win.project_meta()))
    except Exception:                                     # noqa
        pass
    for p in (LOCK, COPY):
        try:
            os.remove(p)
        except OSError:
            pass


def offer(win):
    """After an unexpected close: a toast with one button that brings the project back."""
    if not getattr(win, "_crashed_before", False) or not os.path.isfile(COPY) or win.project.clusters:
        return
    win._crashed_before = False
    win.toast.say("Steady closed unexpectedly last time. Your project was kept.", "info",
                  ("Restore", lambda: win.restore_session(COPY)), ms=12000)


# ---------------------------------------------------------------------------------------------- missing media
def _doc(text):
    import yaml

    from . import manifest as MF
    try:
        d = yaml.safe_load(MF.extract_yaml(text))
        return d if isinstance(d, dict) else None
    except Exception:                                     # noqa
        return None


def _refs(doc):
    """(path, required) for every file the project uses: clips and their alternate takes are required, a Clone vibe
    reference picture is optional (the project opens without it)."""
    out = []
    for tr in doc.get("tracks") or []:
        if not isinstance(tr, dict) or tr.get("type") != "video":
            continue
        for cd in tr.get("clips") or []:
            if not isinstance(cd, dict):
                continue
            if isinstance(cd.get("source"), str):
                out.append((cd["source"], True))
            for alt in cd.get("alternates") or []:
                if isinstance(alt, dict) and isinstance(alt.get("source"), str):
                    out.append((alt["source"], True))
            ref = (cd.get("clone_vibe") or {}).get("reference") if isinstance(cd.get("clone_vibe"), dict) else ""
            if isinstance(ref, str) and ref:
                out.append((ref, False))
    seen, uniq = set(), []
    for pth, req in out:
        if pth not in seen:
            seen.add(pth)
            uniq.append((pth, req))
    return uniq


def missing(text):
    """Files the project needs that are not where it expects them: [(path, required)]."""
    doc = _doc(text)
    return [] if doc is None else [(p, r) for p, r in _refs(doc) if not os.path.isfile(p)]


def relink(text, mapping):
    """The project text with every old path replaced by its new one (mapping old -> new; '' drops an optional ref)."""
    import yaml
    doc = _doc(text)
    if doc is None or not mapping:
        return text

    def fix(v):
        return mapping.get(v, v) if isinstance(v, str) else v
    for tr in doc.get("tracks") or []:
        if not isinstance(tr, dict) or tr.get("type") != "video":
            continue
        for cd in tr.get("clips") or []:
            if not isinstance(cd, dict):
                continue
            cd["source"] = fix(cd.get("source"))
            for alt in cd.get("alternates") or []:
                if isinstance(alt, dict):
                    alt["source"] = fix(alt.get("source"))
            if isinstance(cd.get("clone_vibe"), dict):
                cd["clone_vibe"]["reference"] = fix(cd["clone_vibe"].get("reference") or "")
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


def find_in(folder, names):
    """Look for files by name in a folder and the folders inside it (two levels): {name: path}."""
    found = {}
    want = {n.lower(): n for n in names}
    for root, dirs, files in os.walk(folder):
        if root[len(folder):].count(os.sep) >= 2:
            dirs[:] = []
        for f in files:
            if f.lower() in want and want[f.lower()] not in found:
                found[want[f.lower()]] = os.path.join(root, f)
        if len(found) == len(want):
            break
    return found


def discard(path):
    """The project reopened: its backup is no longer needed."""
    try:
        os.remove(path)
    except OSError:
        pass


class RelinkDialog:
    """'Find the missing files': each missing file with Locate..., Retry (after reconnecting a drive) and Not now.
    Locating one file also finds the others with the same names in that folder."""

    @staticmethod
    def run(parent, text):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                                       QVBoxLayout, QWidget)

        from . import i18n
        from . import theme as T
        from .icons import icon
        from .widgets import pop_in
        miss = missing(text)
        if not miss:
            return text
        mapping = {}
        d = QDialog(parent)
        pop_in(d)
        d.setWindowTitle(i18n.t("Find the missing files"))
        d.setMinimumWidth(600)
        d.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        v = QVBoxLayout(d)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(12)
        head = QLabel(i18n.t("Find the missing files"))
        head.setStyleSheet("font-size: 19px; font-weight: 700;")
        v.addWidget(head)
        lead = QLabel(i18n.t("Your project is safe, but some of its files are not where they were. Point Steady to "
                             "them, or reconnect the drive they are on and press Retry."))
        lead.setWordWrap(True)
        lead.setObjectName("muted")
        v.addWidget(lead)
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(6)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setWidget(box)
        sc.setMaximumHeight(300)
        v.addWidget(sc)
        rows = {}

        def now(pth):
            return mapping.get(pth, pth)

        def ok(pth):
            q = now(pth)
            return q == "" or os.path.isfile(q)

        def refresh():
            for pth, (st, btn, sub) in rows.items():
                good = ok(pth)
                st.setPixmap(icon("check" if good else "circle-alert", T.GREEN if good else T.RED, 16).pixmap(16, 16))
                sub.setText(i18n.t("Found") + ": " + now(pth) if good and now(pth) != pth and now(pth)
                            else (i18n.t("Left out") if now(pth) == "" else os.path.dirname(pth)))
                btn.setText(i18n.t("Change...") if good else i18n.t("Locate..."))
            need = [pth for pth, req in miss if req and not ok(pth)]
            go.setEnabled(not need)
            left.setText(i18n.t("All files found.") if not need else
                         i18n.t("Still missing") + f": {len(need)}")

        def auto_from(folder):
            names = {os.path.basename(pth.replace("\\", "/")): pth for pth, _r in miss if not ok(pth)}
            for name, newp in find_in(folder, list(names)).items():
                mapping[names[name]] = newp

        def locate(pth):
            name = os.path.basename(pth.replace("\\", "/"))
            ext = os.path.splitext(name)[1]
            start = os.path.dirname(now(pth)) if os.path.isdir(os.path.dirname(now(pth))) else ""
            q, _ = QFileDialog.getOpenFileName(d, i18n.t("Where is") + f" {name}?", start,
                                               f"{name} (*{ext});;" + i18n.t("All files") + " (*)")
            if q:
                mapping[pth] = q
                auto_from(os.path.dirname(q))           # the others are often in the same folder
                refresh()

        for pth, req in miss:
            r = QWidget()
            r.setStyleSheet(f"background: {T.PANEL2}; border-radius: 8px;")
            h = QHBoxLayout(r)
            h.setContentsMargins(10, 8, 10, 8)
            st = QLabel()
            st.setFixedSize(18, 18)
            col = QVBoxLayout()
            col.setSpacing(1)
            nm = QLabel(os.path.basename(pth.replace("\\", "/")) + ("" if req else "  ·  " + i18n.t("optional")))
            nm.setStyleSheet("font-weight: 600; background: transparent;")
            sub = QLabel("")
            sub.setObjectName("faint")
            sub.setStyleSheet("background: transparent;")
            col.addWidget(nm)
            col.addWidget(sub)
            btn = QPushButton(i18n.t("Locate..."))
            btn.setObjectName("chip")
            btn.clicked.connect(lambda _=False, q=pth: locate(q))
            h.addWidget(st)
            h.addLayout(col, 1)
            if not req:
                skip = QPushButton(i18n.t("Leave out"))
                skip.setObjectName("ghost")
                skip.clicked.connect(lambda _=False, q=pth: (mapping.__setitem__(q, ""), refresh()))
                h.addWidget(skip)
            h.addWidget(btn)
            bl.addWidget(r)
            rows[pth] = (st, btn, sub)
        bot = QHBoxLayout()
        left = QLabel("")
        left.setObjectName("muted")
        bot.addWidget(left, 1)
        later = QPushButton(i18n.t("Not now"))
        later.clicked.connect(d.reject)
        retry = QPushButton(i18n.t("Retry"))
        retry.setIcon(icon("refresh-cw", T.TEXT, 15))
        retry.clicked.connect(refresh)
        go = QPushButton(i18n.t("Open the project"))
        go.setObjectName("primary")
        go.clicked.connect(d.accept)
        for b in (later, retry, go):
            bot.addWidget(b)
        v.addLayout(bot)
        refresh()
        if d.exec() != QDialog.Accepted:
            return None
        return relink(text, {k: v_ for k, v_ in mapping.items() if v_ != k})
