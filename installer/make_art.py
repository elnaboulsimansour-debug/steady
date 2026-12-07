"""Draw the installer's artwork with the film engine, so Setup looks like the rest of Steady.

  splash.bmp       720x300   shown for ~1.6 s with a fade when Setup starts
  hero.bmp         1520x440  welcome page header (drawn 2x, stretched into a 760x220 control)
  header.bmp       1520x240  install page header
  finish.bmp       1520x440  finish page header
"""
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools", "film"))
sys.path.insert(0, ROOT)

import engine as E  # noqa: E402

OUT = os.path.join(HERE, "art")


def canvas(w, h):
    f = np.empty((h, w, 3), np.float32)
    f[:] = E.hexc("#0b0c0d")
    return f


def grid(f, pitch, r, alpha):
    h, w = f.shape[:2]
    for y in range(pitch // 2, h, pitch):
        for x in range(pitch // 2, w, pitch):
            E.draw_disc(f, x, y, r, E.FAINT, alpha)


def glow(f, cx, cy, rx, ry, k):
    h, w = f.shape[:2]
    yy, xx = np.ogrid[0:h, 0:w]
    g = np.exp(-(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)).astype(np.float32) * k
    f += g[..., None] * E.GREEN


def fade_edges(f, bottom=True):
    """Melt into the window's background colour so the art has no hard bottom edge."""
    h = f.shape[0]
    if bottom:
        g = np.clip((np.arange(h) / h - 0.62) / 0.38, 0, 1) ** 1.5
        f[:] = f * (1 - g[:, None, None]) + E.hexc("#0b0c0d") * g[:, None, None]


def wordmark(f, text, cell, cx, cy, ratio=0.38, unlit=0.2, green_cols=()):
    lit, unl, w, h = E.dot_layout(text, cell)
    ox, oy = cx - w / 2, cy - h / 2
    for x, y in unl:
        E.draw_disc(f, ox + x, oy + y, cell * ratio * 0.62, E.FAINT, unlit)
    for x, y in lit:
        col = int(x // (cell * 6))
        E.draw_disc(f, ox + x, oy + y, cell * ratio, E.GREEN if col in green_cols else E.WHITE, 1.0)
    return ox, oy, w, h


def badge(f, x, cy, size, text=None):
    """The green channel chip after the wordmark: 'BETA' while in beta, nothing for a final release.
    (It used to say '6', left over from version 6.)"""
    if text is None:
        from steady import channel
        text = channel().upper()
    if not text:
        return
    s = int(size)
    t = E.text_sprite(text, "mono", int(s * 0.42), "#08090a", tracking=s * 0.05, pad=0)
    w = int(t.shape[1] + s * 0.7)
    spr = E.panel(w, int(s * 0.82), r=int(s * 0.41), fill=E.GREEN, border=None)
    E.place(f, spr, x + w / 2, cy)
    E.place(f, t, x + w / 2, cy + s * 0.02)


def save(f, name):
    os.makedirs(OUT, exist_ok=True)
    cv2.imwrite(os.path.join(OUT, name), (np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8))


def main():
    # ---------------- splash
    f = canvas(720, 300)
    grid(f, 18, 0.9, 0.35)
    glow(f, 360, 140, 320, 110, 0.10)
    ox, oy, w, h = wordmark(f, "STEADY", 13, 318, 128)        # left of centre: the BETA chip balances it
    badge(f, ox + w + 22, 128, 36)
    E.place(f, E.text_sprite("VIDEO  ·  PHOTO  ·  SOUND  ·  OFFLINE", "mono", 15, "#9aa1a8", 4), 360, 214)
    E.place(f, E.text_sprite("Preparing setup", "sans", 14, "#5b626a"), 360, 262)
    E.stroke_rect(f, 0.5, 0.5, 719, 299, 0, E.hexc("#2a2f35"), 1.0)
    save(f, "splash.bmp")

    # ---------------- welcome hero (2x)
    f = canvas(1520, 440)
    grid(f, 28, 1.4, 0.32)
    glow(f, 760, 190, 640, 170, 0.11)
    ox, oy, w, h = wordmark(f, "STEADY", 30, 662, 180)
    badge(f, ox + w + 48, 180, 80)
    E.place(f, E.text_sprite("VIDEO   ·   PHOTO   ·   SOUND   ·   OFFLINE", "mono", 28, "#9aa1a8", 7), 760, 345)
    fade_edges(f)
    save(f, "hero.bmp")

    # ---------------- install header (2x)
    f = canvas(1520, 240)
    grid(f, 28, 1.4, 0.28)
    glow(f, 300, 110, 520, 120, 0.09)
    ox, oy, w, h = wordmark(f, "STEADY", 16, 96 + E.dot_layout("STEADY", 16)[2] / 2, 112)
    badge(f, ox + w + 26, 112, 44)
    fade_edges(f)
    save(f, "header.bmp")

    # ---------------- finish hero (2x): the dots all lit green, 'ready' state
    f = canvas(1520, 440)
    grid(f, 28, 1.4, 0.32)
    glow(f, 760, 190, 700, 190, 0.16)
    ox, oy, w, h = wordmark(f, "READY", 30, 760, 180, green_cols=(0, 1, 2, 3, 4))
    fade_edges(f)
    save(f, "finish.bmp")
    print("art ->", OUT)


if __name__ == "__main__":
    main()
