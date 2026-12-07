"""Steady's built-in templates (assets/templates/*.json): a whole look for a kind of video - colour, motion,
transitions, titles in a matching style, and one of Steady's own music tracks. Same format as the templates people
save in Max (business.save_template), plus 'blurb' and 'music'.

  python tools/make_templates.py"""
import dataclasses
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from steady import looks as LOOKS  # noqa: E402
from steady.project import TextItem  # noqa: E402
from steady.titles import PRESETS, apply_style  # noqa: E402

L = 15.0                                  # templates are written for a 15 s video; titles keep their place on any length

# key, name, what it is for, look (strength), stabilise, clip move, transition, music, titles [(text, preset, start, dur, y)]
T = [
    ("vlog", "Vlog intro", "Warm colour, a slow push in, your title up front", ("Golden hour", 80), True, "slow_zoom", "fade",
     "sunrise", [("My day", "cinematic", 0.3, 2.8, 0.5)]),
    ("product", "Product ad", "Clean and bright, punchy moves, a call to action at the end", ("Clean", 90), False, "punch_in",
     "dissolve", "business", [("New", "headline", 0.2, 2.2, 0.5), ("Order now", "tag", L - 2.6, 2.4, 0.82)]),
    ("hook", "Reels hook", "Grab attention in the first second", ("HDR pop", 85), True, "crash_zoom", "cut", "upbeat",
     [("Wait for it", "headline", 0.1, 2.0, 0.3)]),
    ("podcast", "Podcast clip", "Natural colour, a name card; add captions after", ("Clean", 60), False, "none", "fade", "",
     [("Guest name", "lower", 0.6, 4.0, 0.8)]),
    ("travel", "Travel", "Bright holiday colour and a gentle drift", ("Tropical", 80), True, "ken_burns", "dissolve", "drive",
     [("Somewhere new", "poster", 0.4, 3.0, 0.45)]),
    ("realestate", "Property tour", "Clean light, slow steady moves, the details on screen", ("Clean", 85), True, "slow_zoom",
     "fade", "calm", [("3 bedrooms · 2 baths", "lower", 1.0, 4.0, 0.82)]),
    ("food", "Food", "Rich colour and quick cuts", ("Vivid 100", 75), False, "punch_in", "cut", "lofi",
     [("Today's special", "script", 0.3, 2.8, 0.5)]),
    ("event", "Event recap", "Film colour and a beat pulse, cut to the music", ("Blockbuster", 75), True, "beat_pulse", "cut",
     "epic", [("The night", "cinematic", 0.4, 3.0, 0.5)]),
    ("fitness", "Fitness", "Hard contrast and energy", ("Drama", 80), True, "zoom_bounce", "cut", "trap",
     [("No days off", "headline", 0.2, 2.4, 0.5)]),
    ("tutorial", "How-to", "Calm and clear, with step labels", ("Clean", 60), False, "none", "fade", "business",
     [("Step 1", "tag", 0.3, 3.0, 0.14)]),
    ("memories", "Memories", "Soft and dreamy, slow moves", ("Dreamy", 80), True, "ken_burns", "dissolve", "calm",
     [("Remember this", "script", 0.5, 3.2, 0.5)]),
    ("retro", "Retro", "Home video colour and a little sway", ("Home video 89", 85), False, "sway", "fade", "lofi",
     [("Summer 89", "retro3d", 0.4, 2.8, 0.5)]),
    ("news", "Announcement", "A news-style bar for big news", ("Clean", 70), False, "none", "wipeleft", "business",
     [("Big news", "news", 0.5, 4.0, 0.82)]),
    ("gaming", "Gaming", "Neon colour and glitchy titles", ("Cyberpunk", 80), False, "whip_in", "cut", "trap",
     [("GG", "neon", 0.2, 2.2, 0.5)]),
    ("ramadan", "Ramadan greeting", "Golden light and Arabic calligraphy", ("Golden rays", 75), True, "slow_zoom", "fade", "calm",
     [("رمضان كريم", "kufi", 0.5, 4.0, 0.5)]),
    ("quote", "Quote", "Black and white, one strong line", ("Noir", 80), False, "drift", "fade", "calm",
     [("Say less. Do more.", "editorial", 0.5, 4.5, 0.5)]),
]


def main():
    out = os.path.join(ROOT, "assets", "templates")
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):
        if f.endswith(".json"):
            os.remove(os.path.join(out, f))
    styles = {k: d for k, _n, d in PRESETS}
    for key, name, blurb, (look, strength), stab, anim, trans, music, titles in T:
        assert look in LOOKS.LOOKS, look
        g = LOOKS.grade_for(look, strength)
        settings = dict(stab=stab, smooth=55, grade=g.dict(), fx_look=LOOKS.fx_for(look, strength, video=True), lk=look, lk_s=strength)
        texts = []
        for text, preset, start, dur, y in titles:
            it = TextItem(text=text, start=start, dur=dur, y=y)
            apply_style(it, dict(styles[preset]))
            it.preset = preset
            if any("؀" <= c <= "ۿ" for c in text):
                it.family = it.family if preset == "kufi" else "Ibm Plex Sans Arabic"
            texts.append({k: v for k, v in dataclasses.asdict(it).items()})
        d = dict(steady_template=1, name=name, blurb=blurb, builtin=True, saved="", settings=settings, texts=texts, length=L,
                 extras=dict(anim=anim, transition=dict(type=trans, dur=0.5), audio={}, music=music))
        json.dump(d, open(os.path.join(out, key + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("templates", len(T))


if __name__ == "__main__":
    main()
