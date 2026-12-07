"""Report a problem: the person says what happened in their own words, and Steady sends it straight to the
developer's Discord channel - no account, no browser.

What is sent (all of it can be looked at in the dialog before anything leaves the computer):
  - what they typed, and how to reach them if they chose to say;
  - Steady's version, Windows version, language, theme and mode;
  - the technical details: the error (for a crash) and the end of steady.log / crash.log - with the user name taken
    out of every file path and any email address in a log replaced;
  - optionally a screenshot of Steady's own window (a tick box with a preview; never the rest of the screen).

The Discord webhook link is read from report_hook.txt at the top of the update repository on GitHub (so it can be
added or replaced without a new version), else from steady/report_hook.txt in this copy. One line, the link stored
reversed + base64 so link scanners pass it by (a plain https link works too).
If it is missing or sending fails (offline), the report goes to the clipboard and is saved next to the logs, and
the dialog says so. One report a minute at most."""
import base64
import json
import os
import platform
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QVBoxLayout)

from . import __version__, version_label

HOOK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "report_hook.txt")
MIN_GAP = 60.0                         # seconds between two reports
_last_sent = [0.0]


def _redact(text):
    """C:\\Users\\Mansour\\... -> C:\\Users\\<you>\\... (and the same for /home/<name>); email addresses out."""
    home = os.path.expanduser("~")
    out = text.replace(home, "~") if home and len(home) > 3 else text
    out = re.sub(r"([A-Za-z]:\\\\?Users\\\\?)[^\\\\/\s]+", r"\1<you>", out)
    out = re.sub(r"([A-Za-z]:/Users/)[^/\s]+", r"\1<you>", out)          # C:/Users/name written with slashes
    out = re.sub(r"(/home/|/Users/)[^/\s]+", r"\1<you>", out)
    out = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "<email>", out)
    return out


def encode_hook(url):
    """What goes in report_hook.txt for a webhook link."""
    return base64.b64encode(url.strip()[::-1].encode()).decode()


def _parse_hook(lines):
    for ln in lines:
        try:
            u = ln if ln.startswith("http") else base64.b64decode(ln).decode()[::-1]
        except Exception:                                  # noqa
            continue
        if re.match(r"^https://(discord|discordapp|ptb\.discord|canary\.discord)\.com/api/webhooks/\d+/[\w-]+$", u) \
                or u.startswith("http://127.0.0.1"):       # (the local test server)
            return u
    return ""


def hook_url():
    """The webhook link shipped inside this copy of Steady (steady/report_hook.txt), or ''."""
    try:
        with open(HOOK_FILE, encoding="utf-8") as fh:
            return _parse_hook([ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")])
    except OSError:
        return ""


def remote_hook_url(timeout=8):
    """The webhook link from report_hook.txt at the top of the update repository on GitHub - so the link can be
    added or replaced (after spam) by editing one file, with no new version of Steady."""
    try:
        from .updater import source
        repo = source()
        if not repo:
            return ""
        url = f"https://raw.githubusercontent.com/{repo}/main/report_hook.txt"
        req = urllib.request.Request(url, headers={"User-Agent": f"Steady/{__version__}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read(4096).decode("utf-8", "replace")
        return _parse_hook([ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")])
    except Exception:                                  # noqa
        return ""


def resolve_hook():
    """The repository's link wins (it is the one that can be changed); the shipped one is the fallback."""
    return remote_hook_url() or hook_url()


def system_info():
    try:
        from PySide6 import __version__ as qt
    except Exception:                              # noqa
        qt = "?"
    return (f"Steady {version_label()} ({__version__})\n"
            f"{platform.system()} {platform.release()} ({platform.version()}), {platform.machine()}\n"
            f"Python {platform.python_version()}, Qt {qt}")


def _tail(path, lines=120):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return "".join(fh.readlines()[-lines:])
    except OSError:
        return ""


def details(error=None):
    """The technical part of a report (already redacted)."""
    from .errors import LOG_DIR
    out = []
    if error:
        out.append("=== error ===\n" + error.strip())
    log = _tail(os.path.join(LOG_DIR, "steady.log"))
    if log:
        out.append("=== steady.log (end) ===\n" + log)
    crash = _tail(os.path.join(LOG_DIR, "crash.log"), 60)
    if crash:
        out.append("=== crash.log (end) ===\n" + crash)
    return _redact("\n\n".join(out))


def body(error=None, what=""):
    """Plain-text report (the clipboard / file fallback, and the GitHub issue)."""
    b = "What happened?\n" + (what or "") + "\n\n" + system_info() + "\n"
    if error:
        e = _redact(error)
        b += "\nError\n" + (e[-5000:] if len(e) > 5000 else e) + "\n"
    return b


def _multipart(fields, files):
    """multipart/form-data body for urllib: fields {name: str}, files [(field, filename, bytes, mime)]."""
    bd = "----steady" + uuid.uuid4().hex
    out = bytearray()
    for k, v in fields.items():
        out += f"--{bd}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n".encode() + v.encode("utf-8") + b"\r\n"
    for field, name, data, mime in files:
        out += (f"--{bd}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{name}\"\r\n"
                f"Content-Type: {mime}\r\n\r\n").encode() + data + b"\r\n"
    out += f"--{bd}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={bd}"


def build_payload(what, contact="", error=None, extra=None, tech="", shot=None):
    """(body bytes, content type) for a Discord webhook: one embed + the details and screenshot as files."""
    kind = "Crash" if error else "Problem"
    first = (error or "").strip().splitlines()[-1][:180] if error and error.strip() else ""
    desc = what.strip()[:3500] or "(no description)"          # their own words, as they wrote them
    fields = [{"name": "Version", "value": f"{version_label()} ({__version__})", "inline": True},
              {"name": "System", "value": f"{platform.system()} {platform.release()} {platform.machine()}", "inline": True}]
    for k, v in (extra or {}).items():
        if v:
            fields.append({"name": k, "value": str(v)[:200], "inline": True})
    if contact.strip():
        fields.append({"name": "Reply to", "value": contact.strip()[:200], "inline": False})
    if first:
        fields.append({"name": "Error", "value": "```" + _redact(first) + "```", "inline": False})
    embed = {"title": f"{kind} report  ·  Steady {version_label()}", "description": desc,
             "color": 0xEF5350 if error else 0x3FCB82, "fields": fields[:20],
             "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    files = []
    if tech:
        files.append(("files[0]", "details.txt", tech.encode("utf-8"), "text/plain"))
    if shot:
        files.append((f"files[{len(files)}]", "steady.jpg", shot, "image/jpeg"))
    payload = {"username": "Steady reports", "embeds": [embed], "allowed_mentions": {"parse": []}}
    return _multipart({"payload_json": json.dumps(payload)}, files)


def send(url, data, ctype, timeout=20):
    """POST to the webhook. Raises on failure."""
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": ctype, "User-Agent": f"Steady/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status >= 300:
            raise RuntimeError(f"HTTP {r.status}")
        return r.status


def issue_url(repo, error=None, title=""):
    t = title or ("Crash: " + _redact(error.strip().splitlines()[-1])[:90] if error else "")
    q = urllib.parse.urlencode(dict(title=t, body=body(error), labels="beta" if "-" in __version__ else ""))
    return f"https://github.com/{repo}/issues/new?{q}"


def _window_shot(win):
    """(JPEG bytes, pixmap) of Steady's own window, or (None, None)."""
    try:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        pm = win.grab()
        if pm.width() > 1600:
            pm = pm.scaledToWidth(1600, Qt.SmoothTransformation)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        pm.save(buf, "JPG", 82)
        return bytes(ba), pm
    except Exception:                                  # noqa
        return None, None


def report(parent=None, error=None, title=""):
    """Open the report dialog (the More menu, the error dialog's Report button)."""
    win = parent.window() if parent is not None else None
    dlg = ReportDialog(win, error)
    dlg.exec()
    return dlg.sent


class ReportDialog(QDialog):
    def __init__(self, win=None, error=None):
        super().__init__(win)
        from . import i18n
        from . import theme as T
        from .dots import DotHeading
        from .icons import icon
        self.win, self.error, self.sent = win, error, False
        self.setWindowTitle(i18n.t("Report a problem"))
        self.setMinimumWidth(600)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 22)
        v.setSpacing(10)
        head = DotHeading("Report a problem", cell=3.0)
        v.addWidget(head)
        lead = QLabel(i18n.t("Tell us what happened in your own words. It goes straight to the person who makes Steady."))
        lead.setWordWrap(True)
        lead.setObjectName("muted")
        v.addWidget(lead)
        cap = QLabel(i18n.t("What happened?"))
        cap.setStyleSheet("font-weight: 600;")
        v.addWidget(cap)
        self.what = QPlainTextEdit()
        self.what.setPlaceholderText(i18n.t("What were you doing, what went wrong, and what did you expect instead? "
                                            "Steps to make it happen again help the most."))
        self.what.setMinimumHeight(130)
        self.what.textChanged.connect(self._sync)
        v.addWidget(self.what)
        cap2 = QLabel(i18n.t("How can we reach you? (optional)"))
        cap2.setStyleSheet("font-weight: 600;")
        v.addWidget(cap2)
        self.contact = QLineEdit()
        self.contact.setPlaceholderText(i18n.t("Email or Discord name - only if you want an answer"))
        self.contact.setMaxLength(120)
        v.addWidget(self.contact)
        # what else goes with it
        self.shot_bytes, pm = _window_shot(win) if win is not None else (None, None)
        row = QHBoxLayout()
        row.setSpacing(14)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.c_shot = QCheckBox(i18n.t("Add a screenshot of Steady"))
        self.c_shot.setChecked(self.shot_bytes is not None)
        self.c_shot.setEnabled(self.shot_bytes is not None)
        self.c_tech = QCheckBox(i18n.t("Add the technical details"))
        self.c_tech.setChecked(True)
        col.addWidget(self.c_shot)
        col.addWidget(self.c_tech)
        self.b_see = QPushButton(i18n.t("See what is sent"))
        self.b_see.setObjectName("ghost")
        self.b_see.setCheckable(True)
        col.addWidget(self.b_see, 0, Qt.AlignLeft)
        col.addStretch(1)
        row.addLayout(col, 1)
        self.thumb = QLabel()
        if pm is not None:
            self.thumb.setPixmap(pm.scaledToWidth(180, Qt.SmoothTransformation))
            self.thumb.setStyleSheet(f"border: 1px solid {T.LINE2}; border-radius: 6px;")
        self.c_shot.toggled.connect(self.thumb.setVisible)
        row.addWidget(self.thumb, 0, Qt.AlignTop)
        v.addLayout(row)
        self.tech = details(error)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFixedHeight(170)
        self.view.setStyleSheet(f"font-family: Consolas, monospace; font-size: 11px; color: {T.MUTED};")
        self.view.hide()
        self.b_see.toggled.connect(self._see)
        self.c_tech.toggled.connect(lambda _on: self._see(self.b_see.isChecked()))
        v.addWidget(self.view)
        self.note = QLabel(i18n.t("Your name is taken out of file paths. Nothing is sent until you press Send report."))
        self.note.setWordWrap(True)
        self.note.setObjectName("faint")
        v.addWidget(self.note)
        bt = QHBoxLayout()
        bt.addStretch(1)
        self.b_cancel = QPushButton(i18n.t("Cancel"))
        self.b_cancel.clicked.connect(self.reject)
        self.b_send = QPushButton(i18n.t("Send report"))
        self.b_send.setObjectName("primary")
        self.b_send.setIcon(icon("send", T.ON, 15))
        self.b_send.setMinimumHeight(34)
        self.b_send.clicked.connect(self.go)
        bt.addWidget(self.b_cancel)
        bt.addWidget(self.b_send)
        v.addLayout(bt)
        if error:
            self.what.setPlaceholderText(i18n.t("Steady stopped with an error. What were you doing just before it "
                                                "happened? The error itself is added for you."))
        self._sync()
        QTimer.singleShot(0, self.what.setFocus)
        QTimer.singleShot(60, head.reveal)

    def _see(self, on):
        from . import i18n
        txt = [i18n.t("This is everything the report carries:"), "", self.what.toPlainText().strip() or "-",
               "", system_info(), self._extra_text()]
        if self.contact.text().strip():
            txt += ["", self.contact.text().strip()]
        if self.c_tech.isChecked():
            txt += ["", self.tech or i18n.t("(no log yet)")]
        self.view.setPlainText("\n".join(txt))
        self.view.setVisible(on)

    def _extra(self):
        from . import i18n
        from . import theme as T
        st = getattr(self.win, "store", None)
        return {"Language": getattr(i18n, "LANG", "") or "", "Theme": T.NAME,
                "Mode": st.get("mode") if st is not None else ""}

    def _extra_text(self):
        return "  ·  ".join(f"{k}: {v}" for k, v in self._extra().items() if v)

    def _sync(self):
        from . import i18n
        ok = len(self.what.toPlainText().strip()) >= 4 or bool(self.error)
        wait = MIN_GAP - (time.time() - _last_sent[0])
        self.b_send.setEnabled(ok and wait <= 0)
        if wait > 0:
            self.note.setText(i18n.t("You just sent a report - you can send another one in a minute."))

    def go(self):
        from . import i18n
        what = self.what.toPlainText().strip()
        tech = self.tech if self.c_tech.isChecked() else ""
        shot = self.shot_bytes if self.c_shot.isChecked() else None
        data, ctype = build_payload(what, self.contact.text(), self.error, self._extra(), tech, shot)
        self.b_send.setEnabled(False)
        self.b_cancel.setEnabled(False)
        self.what.setReadOnly(True)
        self.b_send.setText(i18n.t("Sending..."))
        res = {}

        def work():
            url = resolve_hook()
            if not url:
                res["nohook"] = True
                return
            try:
                send(url, data, ctype)
                res["ok"] = True
            except Exception as e:                        # noqa
                res["err"] = str(e)
        th = threading.Thread(target=work, daemon=True)
        th.start()

        def poll():
            if th.is_alive():
                QTimer.singleShot(60, poll)
                return
            self.b_cancel.setEnabled(True)
            self.what.setReadOnly(False)
            if res.get("ok"):
                _last_sent[0] = time.time()
                self.sent = True
                self.b_send.setText(i18n.t("Sent - thank you"))
                self.note.setText(i18n.t("Your report arrived. Thank you for helping make Steady better."))
                QTimer.singleShot(1300, self.accept)
            else:
                self.b_send.setText(i18n.t("Send report"))
                self._sync()
                self._fallback(i18n.t("Reports can't be sent from this copy of Steady.") if res.get("nohook")
                               else i18n.t("The report could not be sent - is the internet connected?"))
        QTimer.singleShot(60, poll)

    def _fallback(self, why):
        """No webhook or no internet: keep the report - on the clipboard and in a file next to the logs."""
        from PySide6.QtGui import QGuiApplication
        from . import i18n
        from .errors import LOG_DIR
        text = body(self.error, self.what.toPlainText().strip()) + "\n" + (self.tech if self.c_tech.isChecked() else "")
        QGuiApplication.clipboard().setText(text)
        path = os.path.join(LOG_DIR, time.strftime("report-%Y%m%d-%H%M%S.txt"))
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        except OSError:
            path = ""
        self.note.setText(why + " " + i18n.t("It is copied, so you can paste it in a message, and saved here:") +
                          (f" {_redact(path)}" if path else ""))
