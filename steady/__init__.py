"""Steady - offline video, photo and audio editor."""
__version__ = "1.0.0-beta.1"
# The numbering started again at Beta 1.0 on 2026-12-07 (the earlier betas were withdrawn). EPOCH counts those
# restarts: an update or a release from an earlier epoch is never used, even when its number looks higher
# (Beta 1.0 (3) of epoch 1 must not win over Beta 1.0 of epoch 2). Raise it only when the numbering restarts.
EPOCH = 2


def _parts(v=None):
    import re
    m = re.match(r"v?(\d+)\.(\d+)(?:\.(\d+))?(?:-(alpha|beta|rc)\.?(\d+)?)?", str(v or __version__))
    return m.groups() if m else None


def version_number(v=None):
    """'1.0.0-beta.1' -> '1.0', '1.2.1' -> '1.2.1'."""
    g = _parts(v)
    if not g:
        return str(v or __version__)
    maj, mi, pa, _pre, _n = g
    return f"{maj}.{mi}" + (f".{pa}" if pa and pa != "0" else "")


def channel(v=None):
    """'Beta', 'Alpha', 'RC' or '' for a final release."""
    g = _parts(v)
    return {"rc": "RC"}.get(g[3], g[3].capitalize()) if g and g[3] else ""


def version_label(v=None):
    """What people see: '1.0.0-beta.1' -> 'Beta 1.0', '1.0.0-beta.2' -> 'Beta 1.0 (2)', '1.2.1' -> '1.2.1'."""
    g = _parts(v)
    if not g:
        return str(v or __version__)
    n = g[4]
    ch = channel(v)
    return (f"{ch} {version_number(v)}" + (f" ({n})" if n and n != "1" else "")) if ch else version_number(v)


def file_stem(v=None):
    """The start of every release file name: 'Steady-Beta-1.0', 'Steady-Beta-1.0-2', 'Steady-1.2.1'."""
    g = _parts(v)
    if not g:
        return "Steady-" + str(v or __version__)
    n = g[4]
    ch = channel(v)
    return f"Steady-{ch}-{version_number(v)}" + (f"-{n}" if n and n != "1" else "") if ch else f"Steady-{version_number(v)}"
