"""The three workspaces. One place says what each one shows, so the rest of the app only asks these helpers.

  SIMPLE  the essentials, big and clear: stabilise, looks, frame, a few AI tools, titles, clip, four export presets.
  PRO     every editing tool: subject tracking, effects, track headers, takes, studio panels, every AI card,
          every export preset, batch-stabilise a folder.
  MAX     Pro + work for clients and money: brand kit, export for many platforms at once with the right loudness,
          client review copies with timecode, templates, batch with the whole edit, hours for invoices.
          Free for a limited time.
"""
MODES = ("simple", "pro", "max")
LABELS = {"simple": "Simple", "pro": "Pro", "max": "Max"}
MAX_NOTE = "Free for a limited time"


def norm(mode):
    """Any stored value -> one of MODES (old installs only knew simple / pro)."""
    m = str(mode or "").strip().lower()
    return m if m in MODES else "simple"


def index(mode):
    return MODES.index(norm(mode))


def is_simple(mode):
    return norm(mode) == "simple"


def has_pro(mode):
    """Pro and Max both show every editing tool."""
    return norm(mode) in ("pro", "max")


def is_max(mode):
    return norm(mode) == "max"


def shows(level, mode):
    """A control tagged 'simple' (everyone), 'pro' (Pro and Max) or 'max' (Max only) - is it visible in `mode`?"""
    if level in (None, False, "", "simple"):
        return True
    if level in (True, "pro"):
        return has_pro(mode)
    return is_max(mode)
