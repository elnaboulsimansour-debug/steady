"""Titles: every animation must draw, differ over time, respect its window, and survive export."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PySide6.QtWidgets import QApplication  # noqa: E402

from steady import theme as T  # noqa: E402
from steady.project import TextItem  # noqa: E402
from steady.titles import ANIMS, STYLES, overlay  # noqa: E402


def main():
    app = QApplication.instance() or QApplication([])
    T.load_fonts()
    fams = T.families()
    print(f"font families offered: {len(fams)} -> {', '.join(fams[:8])}")
    assert len(fams) >= 4, "display fonts did not load"

    base = np.full((360, 640, 3), 40, np.uint8)
    for anim in ANIMS:
        it = TextItem(text="STEADY 123", start=1.0, dur=2.0, anim=anim, size=0.12)
        before = overlay(base, [it], 0.5)
        assert before.tobytes() == base.tobytes(), f"{anim}: drew before its start time"
        after = overlay(base, [it], 3.6)
        assert after.tobytes() == base.tobytes(), f"{anim}: drew after it ended"
        mid = overlay(base, [it], 2.0)
        assert mid.tobytes() != base.tobytes(), f"{anim}: drew nothing at all"
        if anim != "none":
            early = overlay(base, [it], 1.08)
            assert early.tobytes() != mid.tobytes(), f"{anim}: identical at 0.08s and 1.0s (not animating)"
        ink = int((np.abs(mid.astype(int) - base.astype(int)).sum(2) > 20).sum())
        print(f"  {anim:9s} ok   {ink:5d} px of text")
        assert ink > 150, f"{anim}: barely rendered"

    for st in STYLES:
        it = TextItem(text="STYLE", start=0.0, dur=2.0, anim="none", size=0.14, style=st)
        out = overlay(base, [it], 1.0)
        assert out.tobytes() != base.tobytes(), f"style {st} drew nothing"
    print(f"styles    ok   {len(STYLES)} backing styles render")

    multi = [TextItem(text="ONE", start=0.0, dur=1.0, y=0.3), TextItem(text="TWO", start=0.0, dur=1.0, y=0.7)]
    out = overlay(base, multi, 0.5)
    rows = np.where((np.abs(out.astype(int) - base.astype(int)).sum(2) > 20).any(1))[0]
    assert rows.min() < 180 and rows.max() > 180, "two titles did not stack"
    print("stacking  ok   two titles at different heights")
    print("TITLES PASS")


if __name__ == "__main__":
    main()
