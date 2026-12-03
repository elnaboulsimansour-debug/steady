"""Timeline logic tests: ripple, roll, gap-close, take cycling."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from steady.project import Project

def approx(a, b): return abs(a - b) < 1e-9

p = Project()
for n, d in (("a.mp4", 10.0), ("b.mp4", 8.0), ("c.mp4", 6.0)): p.add_cluster(n, d)
p.add_take(0, "a_alt1.mp4", 12.0); p.add_take(0, "a_alt2.mp4", 3.0)
total = p.length                                                    # 24
# --- takes: cycling never changes timeline length
for _ in range(5): p.cycle_take(0, 1)
assert approx(p.length, total) and p.clusters[0].active == 2
p.cycle_take(0, 1); assert p.clusters[0].active == 0
# --- ripple trim out (shorten a by 2): followers move left by 2
p.clusters[0].take.in_s = 1.0; p.clusters[0].length = 9.0; p.clusters[1].start -= 1; p.clusters[2].start -= 1
L0 = p.length; d = p.ripple_trim(0, "out", -2.0)
assert approx(d, -2.0) and approx(p.clusters[0].length, 7.0) and approx(p.length, L0 - 2.0) and approx(p.clusters[1].start, 7.0)
# --- ripple limited by media: cannot extend past the end of the file
d = p.ripple_trim(0, "out", +50.0); assert approx(p.clusters[0].take.in_s + p.clusters[0].length, 10.0)
# --- roll edit: total length constant, A gains what B loses
p.clusters[0].length = 7.0; p.clusters[1].start = 7.0; p.clusters[2].start = 15.0
p.clusters[1].take.in_s = 2.0; p.clusters[1].length = 6.0; p.clusters[2].start = 13.0
L1 = p.length; d = p.roll_edit(0, 1.5)
assert approx(d, 1.5) and approx(p.length, L1) and approx(p.clusters[0].length, 8.5) and approx(p.clusters[1].take.in_s, 3.5) and approx(p.clusters[1].length, 4.5) and approx(p.clusters[1].start, 8.5)
d = p.roll_edit(0, -99.0); assert d > -8.4 and p.clusters[0].length >= 0.2           # clamped, never negative
# --- gap closing
p.clusters[2].start += 3.0; assert approx(p.gap_after(1), 3.0)
g = p.close_gap(1); assert approx(g, 3.0) and approx(p.gap_after(1), 0.0)
# --- head trim moves the in-point and ripples
L2 = p.length; d = p.ripple_trim(1, "in", 1.0); assert approx(p.length, L2 - 1.0)
# --- colour + mask survive the manifest round-trip
from steady import manifest as M
from steady.grade import Grade, Mask
src_real = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "footage", "bbb1080.mp4")
if os.path.isfile(src_real):
    P = Project()
    P.add_cluster(src_real, 5.0)
    g = Grade.from_preset("cinema"); g.exposure, g.temp = 12, -20
    mk = Mask(on=True, shape="rect", fx="blur", cx=0.4, cy=0.6, rx=0.25, ry=0.2, feather=40, amount=75, invert=True)
    P.clusters[0].settings = dict(M.DEFAULT_SETTINGS, grade=g.dict(), mask=mk.dict())
    text = M.export(P, dict(fps=30, width=1920, height=1080))
    assert "colour:" in text and "mask:" in text, "colour/mask missing from the manifest"
    P2, errs, warns, _meta = M.parse(text, probe=lambda _p: 5.0)
    assert not errs, errs
    s2 = P2.clusters[0].settings
    g2, m2 = Grade(**s2["grade"]), Mask(**s2["mask"])
    assert (g2.exposure, g2.temp, g2.preset) == (12, -20, "cinema"), (g2.exposure, g2.temp, g2.preset)
    assert g2.vignette == g.vignette and g2.contrast == g.contrast, "preset values lost in the round-trip"
    assert (m2.on, m2.shape, m2.fx, m2.invert) == (True, "rect", "blur", True)
    assert abs(m2.cx - 0.4) < 0.01 and abs(m2.rx - 0.25) < 0.01 and m2.feather == 40
    print("colour round-trip ok  (look 'cinema' + exposure/temp + inverted rect blur mask)")
else:
    print("colour round-trip skipped (no footage)")
print("PROJECT LOGIC PASS (ripple / roll / gap-close / take cycling, colour round-trip)")

# --- full title typography survives the manifest round-trip (6.1)
from steady.project import TextItem
from steady import manifest as M2
P3 = Project()
P3.add_cluster("/nonexistent/clip.mp4", 5.0)
P3.texts.append(TextItem(text="Golden hour\nline two", weight=300, italic=True, tracking=0.3, caps="upper", align="left",
                         color2="#ffd23f", stroke=0.03, stroke_color="#112233", shadow_blur=0.5, box_color="#ff0000",
                         style="box", glow=0.4, rot=-12.5, opacity=0.8, preset="cinematic"))
txt = M2.export(P3, dict(fps=30, width=1920, height=1080))
P4, errs, warns, _m = M2.parse(txt, probe=lambda _p: 5.0, require_files=False)
assert not errs, errs
t4 = P4.texts[0]
for k in ("weight", "italic", "tracking", "caps", "align", "color2", "stroke", "stroke_color", "shadow_blur",
          "box_color", "style", "glow", "rot", "opacity", "preset", "text"):
    assert getattr(t4, k) == getattr(P3.texts[0], k), (k, getattr(t4, k), getattr(P3.texts[0], k))
print("TITLE DESIGN ROUND-TRIP PASS")
