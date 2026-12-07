"""Every error is written to ~/.steady/steady.log and shown in a dialog you can copy and send."""
import datetime
import os
import sys
import traceback

LOG_DIR = os.path.join(os.path.expanduser("~"), ".steady")
LOG = os.path.join(LOG_DIR, "steady.log")


def log(msg: str):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n")
    except Exception:
        pass


_last = {"text": "", "t": 0.0, "open": False}


class CrashDialog:
    """A calm error card instead of a raw message box: what happened, that the work is safe, and three ways on."""

    @staticmethod
    def show(app, text, saved):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

        from . import i18n
        from . import theme as T
        from .icons import icon
        win = app.activeWindow()
        d = QDialog(win)
        d.setWindowTitle("Steady")
        d.setMinimumWidth(520)
        v = QVBoxLayout(d)
        v.setContentsMargins(26, 24, 26, 20)
        v.setSpacing(12)
        top = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icon("triangle-alert", T.RED, 28).pixmap(28, 28))
        head = QLabel(i18n.t("Something went wrong"))
        head.setStyleSheet("font-size: 19px; font-weight: 700;")
        top.addWidget(ic)
        top.addSpacing(6)
        top.addWidget(head, 1)
        v.addLayout(top)
        msg = (i18n.t("Steady hit an error it did not expect. Your project was saved, so nothing is lost.") if saved
               else i18n.t("Steady hit an error it did not expect. You can keep working; if it happens again, please report it."))
        lb = QLabel(msg)
        lb.setWordWrap(True)
        lb.setObjectName("muted")
        v.addWidget(lb)
        det = QPlainTextEdit(text.strip().splitlines()[-1] if text.strip() else "")
        det.setReadOnly(True)
        det.setFixedHeight(64)
        det.setStyleSheet(f"font-family: Consolas, monospace; font-size: 11px; color: {T.MUTED};")
        v.addWidget(det)
        more = QPushButton(i18n.t("Show details"))
        more.setObjectName("ghost")
        more.setCheckable(True)
        more.toggled.connect(lambda on: (det.setPlainText(text if on else text.strip().splitlines()[-1]),
                                         det.setFixedHeight(240 if on else 64),
                                         more.setText(i18n.t("Hide details") if on else i18n.t("Show details"))))
        row = QHBoxLayout()
        row.addWidget(more)
        row.addStretch(1)
        copy = QPushButton(i18n.t("Copy"))
        copy.clicked.connect(lambda: (app.clipboard().setText(text), copy.setText(i18n.t("Copied"))))
        rep = QPushButton(i18n.t("Report"))
        rep.setIcon(icon("bug", T.TEXT, 15))
        rep.clicked.connect(lambda: __import__("steady.feedback", fromlist=["x"]).report(win, text))
        ok = QPushButton(i18n.t("Keep working"))
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(d.accept)
        for b in (copy, rep, ok):
            row.addWidget(b)
        v.addLayout(row)
        d.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        det.setFocusPolicy(Qt.ClickFocus)
        ok.setFocus()
        d.exec()


def install_hook(app):
    import time

    def hook(et, ev, tb):
        text = "".join(traceback.format_exception(et, ev, tb))
        log(text)
        now = time.time()
        if _last["open"] or (text == _last["text"] and now - _last["t"] < 20):
            return                                       # the same error again, or a dialog is already up: log only
        _last.update(text=text, t=now, open=True)
        saved = False
        try:                                             # keep the work safe before anything else
            from . import recovery
            saved = recovery.save_now()
        except Exception:                                # noqa
            pass
        try:
            CrashDialog.show(app, text, saved)
        except Exception:                                # noqa - never let the error card itself crash
            pass
        finally:
            _last["open"] = False

    sys.excepthook = hook
    try:                                                 # hard crashes (a native library) leave a trace too
        import faulthandler
        os.makedirs(LOG_DIR, exist_ok=True)
        _fh = open(os.path.join(LOG_DIR, "crash.log"), "a", encoding="utf-8")
        faulthandler.enable(_fh)
        install_hook._fh = _fh
    except Exception:                                    # noqa
        pass


# ------------------------------------------------------------------------------------------ plain-language errors
# A background job (captions, upscale, background removal, export...) that fails used to show Python's own words in
# a box ("open() got an unexpected keyword argument ..."). These say what happened and what to do; the technical
# text still goes to steady.log, and a report carries it.
NET = "Steady could not reach the internet to download this. Check the connection and try again."
DISK = "The disk is full. Free some space and try again."
MEMORY = "This computer ran out of memory. Close other programs, or try a shorter clip or a smaller photo."
DENIED = "Steady is not allowed to write there. Choose another folder and try again."
MISSING = "A file Steady needs is missing. It may have been moved, renamed or deleted."
MEDIA = "Steady could not read or write this media file. It may be damaged, or in a format Steady can't open."
INCOMPLETE = "The download was not complete. Try again."
NO_SOUND = "This clip has no sound to turn into words."
AI_RUN = "The AI tool could not run on this computer. Please send a report so it can be fixed."
UNKNOWN = "Something went wrong. Your project is safe. Please send a report so it can be fixed."


def plain(exc):
    """(sentence, kind) for an exception: kind is 'retry' (worth trying again), 'report' (a bug) or 'info'."""
    import errno
    import subprocess
    import urllib.error
    t = f"{type(exc).__name__}: {exc}"
    low = t.lower()
    if type(exc).__name__ == "NoSpeechTrack":
        return NO_SOUND, "info"
    if isinstance(exc, (urllib.error.URLError, ConnectionError, TimeoutError)) or "getaddrinfo" in low \
            or "timed out" in low or "name or service not known" in low:
        return NET, "retry"
    if isinstance(exc, MemoryError) or "insufficient memory" in low or "bad_alloc" in low or "out of memory" in low:
        return MEMORY, "info"
    if isinstance(exc, OSError) and getattr(exc, "errno", None) == errno.ENOSPC or "no space left" in low:
        return DISK, "info"
    if isinstance(exc, PermissionError):
        return DENIED, "info"
    if isinstance(exc, FileNotFoundError):
        return MISSING, "info"
    if "incomplete" in low or "sha-256" in low or "checksum" in low:
        return INCOMPLETE, "retry"
    if isinstance(exc, subprocess.CalledProcessError) or "ffmpeg" in low or "invalid data found" in low:
        return MEDIA, "info"
    if "onnxruntime" in low or "directml" in low or "d3d12" in low:
        return AI_RUN, "report"
    if isinstance(exc, ValueError) and str(exc).endswith(".") and str(exc)[:1].isupper() and len(str(exc)) < 160:
        return str(exc), "info"                     # Steady's own messages are already sentences
    return UNKNOWN, "report"
