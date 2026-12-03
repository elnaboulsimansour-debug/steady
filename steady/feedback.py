"""Report a problem (beta): opens a new GitHub issue in the browser, already filled in with the version, Windows
version and (for a crash) the error. Nothing is sent by Steady itself - the person reads it, can edit it, and presses
Submit on GitHub. Their user name is taken out of file paths first. With no update source set, the report goes to
the clipboard instead."""
import os
import platform
import sys
import urllib.parse

from . import __version__, version_label


def _redact(text):
    """C:\\Users\\Mansour\\... -> C:\\Users\\<you>\\... (and the same for /home/<name>)."""
    home = os.path.expanduser("~")
    out = text.replace(home, "~") if home and len(home) > 3 else text
    import re
    out = re.sub(r"([A-Za-z]:\\\\?Users\\\\?)[^\\\\/\s]+", r"\1<you>", out)
    out = re.sub(r"(/home/|/Users/)[^/\s]+", r"\1<you>", out)
    return out


def system_info():
    try:
        from PySide6 import __version__ as qt
    except Exception:                              # noqa
        qt = "?"
    return (f"- Steady: {version_label()} ({__version__})\n"
            f"- System: {platform.system()} {platform.release()} ({platform.version()}), {platform.machine()}\n"
            f"- Python {platform.python_version()}, Qt {qt}")


def body(error=None, what=""):
    b = ("**What happened?**\n" + (what or "<!-- What were you doing, and what went wrong? -->") + "\n\n"
         "**What did you expect?**\n\n\n"
         "**Steady and computer**\n" + system_info() + "\n")
    if error:
        e = _redact(error)
        if len(e) > 5000:
            e = "...\n" + e[-5000:]
        b += "\n**Error**\n```\n" + e + "\n```\n"
    return b


def issue_url(repo, error=None, title=""):
    t = title or ("Crash: " + _redact(error.strip().splitlines()[-1])[:90] if error else "")
    q = urllib.parse.urlencode(dict(title=t, body=body(error), labels="beta" if "-" in __version__ else ""))
    return f"https://github.com/{repo}/issues/new?{q}"


def report(parent=None, error=None, title=""):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices, QGuiApplication

    from . import i18n
    from . import updater as U
    store = getattr(parent, "store", None) or getattr(parent, "s", None)
    if store is None and parent is not None and parent.parent() is not None:
        store = getattr(parent.parent(), "store", None)
    repo = U.source(store)
    if repo:
        QDesktopServices.openUrl(QUrl(issue_url(repo, error, title)))
        return True
    QGuiApplication.clipboard().setText(body(error))
    win = parent.window() if parent is not None else None
    toast = getattr(win, "toast", None) or getattr(getattr(win, "parent", lambda: None)(), "toast", None)
    msg = i18n.t("The report is copied - paste it in an email or message to the Steady team.")
    if toast is not None:
        toast.say(msg, "info")
    else:
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(parent, "Steady", msg)
    return False
