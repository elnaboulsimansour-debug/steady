"""Steady Looks: one library of finished looks for video AND photos.

A look is a colour grade (grade.Grade fields) plus optional creative effects (fx.py amounts). Every look can be
applied at any strength (0-100 %): the grade values and effect amounts are scaled from neutral, so 40 % of a
look is a gentle version of it, not a blend of two pictures.

Names describe the look. Film-inspired looks are named after the kind of film they evoke, not a brand.
"""
from .grade import Grade

CATEGORIES = ["One-click", "Film", "Cinema", "Moody", "Bright", "Black & white", "Retro"]

# name: (category, description, grade fields, fx amounts)
LOOKS = {
    # ---------------------------------------------------------------- film
    "Portrait 400":   ("Film", "Warm, soft skin and creamy highlights - the wedding-film look.",
                       dict(temp=18, tint=6, contrast=-6, curve=18, highlights=-18, shadows=10, saturation=-10,
                            vibrance=10, fade=8, hi_hue=35, hi_sat=18, sh_hue=200, sh_sat=8, greens=12),
                       dict(grain=18, grain_size=26, halation=10)),
    "Vivid 100":      ("Film", "Dense, saturated slide-film colour with deep blues.",
                       dict(contrast=16, curve=30, saturation=18, vibrance=10, blacks=-10, highlights=-8,
                            sh_hue=225, sh_sat=12, greens=-10),
                       dict(grain=10, grain_size=18)),
    "Gold 200":       ("Film", "Golden, nostalgic consumer film - summer holidays.",
                       dict(temp=20, tint=6, curve=16, saturation=6, fade=10, highlights=-10, hi_hue=42, hi_sat=24,
                            greens=24),
                       dict(grain=24, grain_size=34, halation=12)),
    "Tungsten 800":   ("Film", "Cool night film with red halos around every light.",
                       dict(temp=-34, tint=-6, curve=22, contrast=8, shadows=-6, sh_hue=195, sh_sat=40,
                            hi_hue=20, hi_sat=10, greens=-30),
                       dict(grain=30, grain_size=40, halation=55, bloom=12)),
    "Everyday 400":   ("Film", "Green-tinted shadows and punchy reds of a drugstore film.",
                       dict(curve=20, contrast=6, saturation=8, sh_hue=150, sh_sat=34, hi_hue=48, hi_sat=16,
                            greens=-18, fade=6),
                       dict(grain=26, grain_size=36)),
    "Expired":        ("Film", "Old, expired stock: shifted colour, lifted blacks, heavy grain.",
                       dict(temp=8, tint=12, contrast=-10, fade=26, saturation=-14, sh_hue=170, sh_sat=24,
                            hi_hue=30, hi_sat=22, greens=30),
                       dict(grain=48, grain_size=55, leak=22, dust=18)),
    # ---------------------------------------------------------------- cinema
    "Blockbuster":    ("Cinema", "Teal shadows, warm skin, big contrast - the summer-movie grade.",
                       dict(curve=28, contrast=10, split=70, saturation=-6, vibrance=12, blacks=-8, greens=-50,
                            vignette=18),
                       dict(grain=8, bloom=10, letterbox=0)),
    "Anamorphic":     ("Cinema", "Wide-screen bars, cool blacks, glowing lights.",
                       dict(curve=24, contrast=8, sh_hue=205, sh_sat=24, hi_hue=38, hi_sat=12, saturation=-8,
                            vignette=22),
                       dict(letterbox=55, bloom=24, mist=18, grain=10, chroma=20)),
    "Moonlight":      ("Cinema", "Night blues and silver skin - moody, intimate night scenes.",
                       dict(temp=-24, tint=-6, exposure=-8, curve=20, contrast=10, saturation=-24, sh_hue=215,
                            sh_sat=34, hi_hue=190, hi_sat=10, vignette=26),
                       dict(grain=16, mist=20)),
    "Desert":         ("Cinema", "Bleached orange heat, crushed shadows - epic landscapes.",
                       dict(temp=26, tint=4, curve=26, contrast=14, saturation=-10, hi_hue=34, hi_sat=30,
                            sh_hue=25, sh_sat=12, fade=6, greens=40),
                       dict(grain=14, bloom=14)),
    "Bleach bypass":  ("Cinema", "Silver-retained print: low saturation, hard contrast, metallic.",
                       dict(contrast=26, curve=30, saturation=-46, clarity=24, blacks=-10, vignette=20),
                       dict(grain=20)),
    "Day for night":  ("Cinema", "Turns a daylight shot into moonlit night.",
                       dict(exposure=-34, temp=-38, tint=-6, contrast=16, saturation=-40, highlights=-30,
                            sh_hue=220, sh_sat=40, vignette=36),
                       dict(grain=14)),
    # ---------------------------------------------------------------- moody
    "Moody forest":   ("Moody", "Deep olive greens and dark, rich shadows.",
                       dict(exposure=-6, curve=24, contrast=6, saturation=-14, shadows=-10, greens=48,
                            sh_hue=150, sh_sat=16, hi_hue=45, hi_sat=12, vignette=24),
                       dict(grain=14, mist=10)),
    "Faded":          ("Moody", "Washed, airy and quiet - lifted blacks, soft colour.",
                       dict(contrast=-12, fade=30, saturation=-20, highlights=-10, sh_hue=200, sh_sat=12),
                       dict(grain=12)),
    "Arctic":         ("Moody", "Cold, clean and crisp - white snow, steel skies.",
                       dict(temp=-22, tint=-4, exposure=6, contrast=10, saturation=-16, highlights=-16,
                            sh_hue=210, sh_sat=20, clarity=12)),
    "Rainy city":     ("Moody", "Wet streets, cyan shadows and neon highlights.",
                       dict(temp=-18, curve=22, contrast=10, sh_hue=185, sh_sat=48, hi_hue=320, hi_sat=22, saturation=-10,
                            greens=-40, vignette=20),
                       dict(bloom=26, mist=14, grain=12)),
    # ---------------------------------------------------------------- bright
    "Clean":          ("Bright", "Crisp, honest colour - a polished version of what you shot.",
                       dict(contrast=8, curve=10, vibrance=14, clarity=10, highlights=-10, shadows=8)),
    "Pop":            ("Bright", "Bold colour and contrast for social video.",
                       dict(contrast=16, curve=18, saturation=22, vibrance=18, clarity=16, blacks=-8)),
    "Golden hour":    ("Bright", "Sunset warmth wherever you shot it.",
                       dict(temp=26, tint=8, highlights=-14, shadows=8, vibrance=14, hi_hue=38, hi_sat=26),
                       dict(bloom=16, leak=10)),
    "Pastel dream":   ("Bright", "Soft, pale, airy colour.",
                       dict(exposure=10, contrast=-14, fade=22, saturation=-18, highlights=-12, hi_hue=330,
                            hi_sat=12, sh_hue=190, sh_sat=10),
                       dict(mist=30)),
    "Tropical":       ("Bright", "Turquoise water and lush greens.",
                       dict(contrast=10, saturation=14, vibrance=22, greens=-24, sh_hue=180, sh_sat=12,
                            hi_hue=50, hi_sat=10)),
    # ---------------------------------------------------------------- black & white
    "Silver 400":     ("Black & white", "Classic black-and-white film: rich, gritty, timeless.",
                       dict(saturation=-100, curve=26, contrast=14, clarity=14, blacks=-8),
                       dict(grain=34, grain_size=38)),
    "Noir":           ("Black & white", "Hard light, deep blacks, hard-boiled drama.",
                       dict(saturation=-100, curve=40, contrast=28, exposure=-6, blacks=-16, vignette=40),
                       dict(grain=22, halation=0)),
    "Soft mono":      ("Black & white", "Gentle, luminous black and white.",
                       dict(saturation=-100, contrast=-8, fade=16, highlights=-10, hi_hue=40, hi_sat=8),
                       dict(grain=12, mist=16)),
    # ---------------------------------------------------------------- retro
    "Home video 89":  ("Retro", "A camcorder tape from 1989.",
                       dict(temp=6, contrast=-6, saturation=10, fade=10, sharpen=10),
                       dict(vhs=60, chroma=30)),
    "Super 8":        ("Retro", "Grainy, flickering home-movie film.",
                       dict(temp=18, tint=6, curve=14, contrast=8, fade=14, saturation=-6, vignette=34,
                            hi_hue=40, hi_sat=18),
                       dict(grain=60, grain_size=70, flicker=40, weave=50, dust=30, halation=18)),
    "Instant":        ("Retro", "Instant-photo colour: creamy highlights, cyan-tinted shadows.",
                       dict(contrast=-8, fade=18, curve=12, sh_hue=185, sh_sat=24, hi_hue=48, hi_sat=20,
                            saturation=-6, vignette=18),
                       dict(grain=14)),
    "Cyberpunk":      ("Retro", "Magenta and cyan night, glowing everything.",
                       dict(contrast=14, curve=18, saturation=10, sh_hue=190, sh_sat=60, hi_hue=305, hi_sat=60,
                            temp=-24, tint=34),
                       dict(bloom=40, chroma=34, glitch=0)),
}
NAMES = list(LOOKS)


def by_category():
    out = {c: [] for c in CATEGORIES}
    for n, (cat, *_rest) in LOOKS.items():
        out[cat].append(n)
    return out


def grade_for(name, strength=100.0, base=None):
    """The look's grade at `strength` %, on top of `base` (another Grade's non-look values are kept)."""
    _cat, _desc, gd, _fx = LOOKS[name]
    g = Grade() if base is None else Grade(**{k: v for k, v in base.dict().items()})
    neutral = Grade()
    k = max(0.0, min(1.0, strength / 100.0))
    for key, v in gd.items():
        nv = getattr(neutral, key)
        if key in ("sh_hue", "hi_hue"):
            setattr(g, key, float(v))                     # a hue is not scaled, its strength is
        else:
            setattr(g, key, float(nv + (v - nv) * k))
    g.preset = name
    return g


def fx_for(name, strength=100.0, video=True):
    _cat, _desc, _gd, fx = LOOKS[name] if len(LOOKS[name]) == 4 else (*LOOKS[name], {})
    k = max(0.0, min(1.0, strength / 100.0))
    from . import fx as FX
    out = {}
    for key, v in (fx or {}).items():
        if not video and key in FX.VIDEO_ONLY:
            continue
        out[key] = float(v) if key == "grain_size" else float(v) * k
    return out


def description(name):
    return LOOKS[name][1]


def apply_preview(bgr, name, strength=100.0, video=False):
    """Render a look on a frame (used by the preset browser thumbnails)."""
    from .grade import apply_grade
    from . import fx as FX
    out = apply_grade(bgr, grade_for(name, strength))
    f = fx_for(name, strength, video)
    f.pop("shake", None)
    f.pop("weave", None)
    return FX.apply_stack(out, f, 0) if f else out


# looks without an fx dict have 3 entries: normalise them to 4
for _n, _v in list(LOOKS.items()):
    if len(_v) == 3:
        LOOKS[_n] = (*_v, {})

# ---- one-click recipes: what tutorials build from many nodes, effects and masks, as a single tile
LOOKS.update({
    "Shining lights": ("One-click", "Every light in the shot sparkles with star rays and a soft bloom - night streets, candles, jewellery.",
                       dict(contrast=8, blacks=-6, vibrance=10), dict(star=70, bloom=30, halation=15)),
    "Anamorphic":     ("One-click", "Blue anamorphic streaks, cinema bars and a teal-orange grade - the sci-fi blockbuster look.",
                       dict(curve=22, split=60, contrast=8, saturation=-4, vignette=16), dict(streak=75, letterbox=60, bloom=15, grain=8)),
    "Dreamy":         ("One-click", "The Orton glow with soft diffusion and warmth - dreamy landscapes and weddings.",
                       dict(temp=10, fade=12, saturation=6), dict(orton=55, mist=35, bloom=20)),
    "HDR pop":        ("One-click", "Snapseed's HDR Scape: shadows open, skies hold, every detail pops.",
                       dict(vibrance=18, highlights=-20, shadows=22), dict(hdr=70, tonal=25)),
    "Drama":          ("One-click", "Gritty local contrast, muted colour and dark edges - sports, street and storm shots.",
                       dict(contrast=12, saturation=-10), dict(drama=70, grain=12)),
    "Glamour":        ("One-click", "Glowing skin and highlights with gentle warmth - portraits and beauty.",
                       dict(temp=6, highlights=-8, vibrance=6), dict(glamour=65, bloom=12)),
    "Golden rays":    ("One-click", "Shafts of warm light pouring out of the sun or a window.",
                       dict(temp=18, tint=4, contrast=6, vibrance=10), dict(rays=70, bloom=25, halation=10)),
    "Lens flare":     ("One-click", "A real-lens flare from the brightest light, with a warm glow.",
                       dict(temp=8, contrast=6), dict(flare=75, bloom=18)),
    "Neon edges":     ("One-click", "Outlines light up in their own colours over a dark frame - music videos and edits.",
                       dict(contrast=14, saturation=20), dict(edge_glow=70, chroma=25)),
    "Day for night":  ("One-click", "Turns daylight into moonlit night, the way films have done it for 90 years.",
                       dict(contrast=10), dict(day_night=80, grain=10)),
    "Bleach bypass":  ("One-click", "Silvery, low-colour, high-contrast - war films and thrillers.",
                       dict(contrast=8, blacks=-6), dict(bleach=75, grain=14)),
    "Old cinema":     ("One-click", "A worn projected print: grain, dust, scratches, flicker and weave.",
                       dict(saturation=-35, fade=18, temp=12, contrast=6, vignette=30),
                       dict(grain=45, grain_size=55, dust=45, scratches=55, flicker=40, weave=35, halation=10)),
    "Music video":    ("One-click", "Colour fringes, glitches, shake and bloom - instant energy for an edit.",
                       dict(contrast=14, saturation=16, curve=20), dict(chroma=45, glitch=25, shake=25, bloom=20)),
    "Impact zoom":    ("One-click", "CapCut's zoom-blur rush with a punchy grade.",
                       dict(contrast=12, vibrance=12), dict(zoom_blur=60, chroma=20)),
})

NAMES[:] = list(LOOKS)
