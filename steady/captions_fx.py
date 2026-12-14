"""Animated captions: the word being spoken lights up, pops, bounces or stands alone - the look people know from
short videos, done properly in Arabic and Urdu too.

A caption is a TextItem with `words` = [[text, start, end, char_from, char_to], ...] (times from the caption's own
start, character positions in its text) and `kstyle` (one of STYLES). Each word's place on screen comes from Qt's
own text layout (QTextLayout.cursorToX), which knows right-to-left order, so Arabic words light up in the right
place. Used by titles.draw_text_item for the preview and the export alike."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QTextLayout, QTextOption

STYLES = ["", "highlight", "box", "pop", "one", "build", "bounce", "big"]
LABELS = ["Plain", "Highlight", "Box", "Pop", "One word", "Word by word", "Bounce", "Big word"]
# "Big word": gradient pairs the big word cycles through, chunk by chunk (purple-pink, lime-yellow, teal-lime, white)
BIG_GRADIENTS = [("#a855f7", "#ec4899"), ("#d9f99d", "#facc15"), ("#5eead4", "#a3e635"), ("#ffffff", "#cbd5e1")]
ACCENT = "#3fcb82"


def _x(line, pos):
    r = line.cursorToX(pos)
    return float(r[0] if isinstance(r, tuple) else r)


def _word_boxes(text, font, rtl):
    """[(left, width)] in the line's own coordinates for every character range; the layout handles bidi."""
    lay = QTextLayout(text, font)
    opt = QTextOption()
    opt.setTextDirection(Qt.RightToLeft if rtl else Qt.LeftToRight)
    opt.setAlignment(Qt.AlignLeft | Qt.AlignAbsolute)
    opt.setWrapMode(QTextOption.NoWrap)
    lay.setTextOption(opt)
    lay.beginLayout()
    ln = lay.createLine()
    ln.setLineWidth(1e6)
    lay.endLayout()
    nat = ln.naturalTextWidth()
    lay.beginLayout()                                  # again, exactly as wide as the text, so both directions agree
    ln = lay.createLine()
    ln.setLineWidth(nat)
    lay.endLayout()
    return lay, ln                                     # the layout owns the line: keep both alive


def _ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def _back(x):
    x = max(0.0, min(1.0, x))
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def _path(text, font, x, base):
    path = QPainterPath()
    path.addText(QPointF(x, base), font, text)
    return path


def _ink(p, path, fill, px, alpha, outline=True):
    if outline:
        p.setPen(QPen(QColor(0, 0, 0, int(200 * alpha)), max(1.0, px * 0.09), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    c = QColor(fill)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawPath(path)


def draw(p: QPainter, it, rect: QRectF, t: float, lay):
    """Draw caption `it` with its word style at project time t. `lay` is titles.Layout(it, rect)."""
    from .titles import _decorate, script_of
    words = it.words
    local = t - it.start
    left = it.start + it.dur - t
    alpha = min(1.0, local / 0.12, left / 0.12)
    if alpha <= 0:
        return
    style = it.kstyle
    accent = getattr(it, "kcolor", "") or ACCENT
    base_col = it.color or "#ffffff"
    px = lay.px
    font = lay.f
    rtl = script_of(it.text) in ("arabic", "hebrew", "urdu") or any("֐" <= ch <= "ࣿ" for ch in it.text)
    now = None
    for k, w in enumerate(words):
        if w[1] <= local < w[2]:
            now = k
    if now is None:                                    # between words: the last one spoken stays lit
        spoken = [k for k, w in enumerate(words) if w[2] <= local]
        now = spoken[-1] if spoken else None
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    if style == "one":
        if now is None:
            p.restore()
            return
        txt, s = words[now][0], words[now][1]
        f2 = type(font)(font)
        f2.setPixelSize(max(4, int(px * 1.55)))
        from PySide6.QtGui import QFontMetricsF
        fm = QFontMetricsF(f2)
        k = _back((local - s) / 0.16)
        p.translate(lay.cx, lay.cy)
        p.scale(0.6 + 0.4 * k, 0.6 + 0.4 * k)
        _ink(p, _path(txt, f2, -fm.horizontalAdvance(txt) / 2, fm.ascent() / 2 - fm.descent() / 2), accent, f2.pixelSize(), alpha)
        p.restore()
        return
    if style == "big":
        _draw_big(p, it, rect, lay, local, alpha, now)
        p.restore()
        return
    _decorate(p, it, lay, alpha)
    lines = lay.lines
    starts, pos = [], 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln) + 1
    for i, ln in enumerate(lines):
        if not ln:
            continue
        _keep, tl = _word_boxes(ln, font, rtl)
        x0, base = lay.line_x(i), lay.baseline(i)
        a0, a1 = starts[i], starts[i] + len(ln)
        for k, w in enumerate(words):
            c0, c1 = int(w[3]), int(w[4])
            if c1 <= a0 or c0 >= a1:
                continue
            c0, c1 = max(c0, a0) - a0, min(c1, a1) - a0
            xa, xb = _x(tl, c0), _x(tl, c1)
            wl, ww = x0 + min(xa, xb), abs(xb - xa)
            seg = ln[c0:c1]
            state = "now" if k == now else ("past" if w[2] <= local else "future")
            if style == "build" and state == "future":
                continue
            fill, sc, dy, a = base_col, 1.0, 0.0, alpha
            if state == "now":
                prog = (local - w[1]) / max(0.05, w[2] - w[1])
                if style in ("highlight", "pop", "bounce"):
                    fill = accent
                if style == "pop":
                    sc = 1.0 + 0.16 * (1 - _ease((local - w[1]) / 0.18))
                elif style == "highlight":
                    sc = 1.06
                elif style == "bounce":
                    dy = -px * 0.2 * math.sin(math.pi * min(1.0, prog))
                elif style == "build":
                    sc = 0.75 + 0.25 * _back((local - w[1]) / 0.16)
                    a = alpha * min(1.0, (local - w[1]) / 0.08 + 0.2)
                if style == "box":
                    pad_x, pad_y = px * 0.14, px * 0.08
                    box = QRectF(wl - pad_x, base - lay.asc - pad_y, ww + 2 * pad_x, lay.fm.height() + 2 * pad_y)
                    bc = QColor(accent)
                    bc.setAlphaF(alpha)
                    p.setPen(Qt.NoPen)
                    p.setBrush(bc)
                    p.drawRoundedRect(box, px * 0.18, px * 0.18)
                    lum = 0.299 * bc.redF() + 0.587 * bc.greenF() + 0.114 * bc.blueF()
                    fill = "#121316" if lum > 0.55 else "#ffffff"
            path = _path(seg, font, wl, base)
            if sc != 1.0 or dy:
                cxw, cyw = wl + ww / 2, base - lay.asc / 2
                p.save()
                p.translate(cxw, cyw + dy)
                p.scale(sc, sc)
                p.translate(-cxw, -cyw)
                _ink(p, path, fill, px, a, outline=not (style == "box" and state == "now"))
                p.restore()
            else:
                _ink(p, path, fill, px, a, outline=not (style == "box" and state == "now"))
    p.restore()


def _clean(w):
    return "".join(ch for ch in w if ch.isalnum())


def _draw_big(p, it, rect, lay, local, alpha, now):
    """"Big word": the caption is shown in chunks of up to three words. In each chunk the longest word is the big one
    - set about twice the size in a two-colour gradient that changes every chunk - and the small words sit above
    and below it, appearing as they are spoken. The look of the trending talking-head edits."""
    from PySide6.QtGui import QFontMetricsF, QLinearGradient
    words = it.words
    if now is None or not words:
        return
    c0 = (now // 3) * 3
    chunk = list(range(c0, min(len(words), c0 + 3)))
    key = max(chunk, key=lambda k: (len(_clean(words[k][0])), -k))
    accent = getattr(it, "kcolor", "") or ""
    if accent:
        ca = QColor(accent)
        g0, g1 = ca.name(), ca.lighter(150).name()
    else:
        g0, g1 = BIG_GRADIENTS[(c0 // 3) % len(BIG_GRADIENTS)]
    px = lay.px
    fs, fb = type(lay.f)(lay.f), type(lay.f)(lay.f)
    fs.setPixelSize(max(4, int(px * 0.82)))
    fb.setPixelSize(max(4, int(px * 1.95)))
    fb.setWeight(QFont.Weight.Black)
    fms, fmb = QFontMetricsF(fs), QFontMetricsF(fb)
    big_w = fmb.horizontalAdvance(words[key][0])
    if big_w > rect.width() * 0.9:                     # long word: shrink it to fit the frame
        fb.setPixelSize(max(4, int(fb.pixelSize() * rect.width() * 0.9 / big_w)))
        fmb = QFontMetricsF(fb)
    shown = [k for k in chunk if k <= now]
    above = " ".join(words[k][0] for k in shown if k < key)
    below = " ".join(words[k][0] for k in shown if k > key)
    cx, cy = lay.cx, lay.cy
    rows = []                                          # (text, font, metrics, is_big, first word index)
    if above:
        rows.append((above, fs, fms, False, min(k for k in shown if k < key)))
    if key in shown:
        rows.append((words[key][0], fb, fmb, True, key))
    if below:
        rows.append((below, fs, fms, False, min(k for k in shown if k > key)))
    if not rows:
        return
    heights = [m.ascent() * (0.92 if big else 1.05) + m.descent() * 0.3 for _t, _f, m, big, _k in rows]
    y = cy - sum(heights) / 2
    for (txt, f, m, big, k0), hgt in zip(rows, heights):
        base = y + m.ascent() * (0.92 if big else 1.0)
        tw = m.horizontalAdvance(txt)
        path = _path(txt, f, cx - tw / 2, base)
        appear = max(0.0, local - words[k0][1])
        if big:
            sc = 0.7 + 0.3 * _back(appear / 0.18)
            br = path.boundingRect()
            grad = QLinearGradient(br.topLeft(), br.bottomRight())
            grad.setColorAt(0.0, QColor(g0))
            grad.setColorAt(1.0, QColor(g1))
            p.save()
            p.translate(cx, base - m.ascent() / 2)
            p.scale(sc, sc)
            p.translate(-cx, -(base - m.ascent() / 2))
            p.setPen(QPen(QColor(0, 0, 0, int(150 * alpha)), max(1.0, f.pixelSize() * 0.05), Qt.SolidLine,
                          Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.setPen(Qt.NoPen)
            p.setOpacity(alpha)
            p.setBrush(grad)
            p.drawPath(path)
            p.restore()
        else:
            a = alpha * min(1.0, appear / 0.1 + 0.15)
            p.save()
            p.translate(0, (1 - min(1.0, appear / 0.12)) * px * 0.15)
            _ink(p, path, it.color or "#ffffff", f.pixelSize(), a)
            p.restore()
        y += hgt


def attach_words(text, words, start):
    """words: [(text, abs_start, abs_end)] spoken in this caption -> the `words` field (times from `start`,
    character ranges found in order in `text`). Words that cannot be found are left out."""
    out, cur = [], 0
    for w, a, b in words:
        w = w.strip()
        if not w:
            continue
        i = text.find(w, cur)
        if i < 0:
            continue
        out.append([w, round(max(0.0, a - start), 3), round(max(0.0, b - start), 3), i, i + len(w)])
        cur = i + len(w)
    return out
