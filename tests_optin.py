"""Stabilization must be opt-in: Steady never changes footage geometry until the user asks it to.

This guards the promise in both places that matter - the live preview and the exported file."""
import os
import sys
import tempfile

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools"))

from steady.app import DEFAULT, plan_from_settings  # noqa: E402
from steady.core import Stabilizer  # noqa: E402


def main():
    d = tempfile.mkdtemp(prefix="steady_optin_")
    src = os.path.join(d, "shaky.mp4")
    from make_demo import make_demo as _mk
    _mk(src, 4.0, seed=3, shake=1.6)

    st = Stabilizer(src)
    st.analyze()

    # ---------- preview
    off = plan_from_settings(st, dict(DEFAULT, stab=False), None, None, 0, st.n)
    on = plan_from_settings(st, dict(DEFAULT, stab=True), None, None, 0, st.n)
    assert float(np.abs(off.corr).max()) == 0.0, "correction applied while stabilization is OFF"
    assert float(np.abs(off.zoom - 1.0).max()) == 0.0, "zoom applied while stabilization is OFF"
    assert float(np.abs(on.corr).max()) > 0.5, "stabilization OFF and ON produce the same plan"
    a, b = st.preview_frame(30, 480, off)
    assert np.array_equal(a, b), "preview before/after differ while stabilization is OFF"
    a2, b2 = st.preview_frame(30, 480, on)
    assert float(np.abs(a2.astype(int) - b2.astype(int)).mean()) > 1.0, "preview unchanged while ON"
    print("preview ok   OFF: before == after, bit-identical | ON: frames differ")

    # ---------- export
    res = {}
    for stab in (False, True):
        out = os.path.join(d, f"e_{stab}.mp4")
        st.export(out, quality=20, plan=plan_from_settings(st, dict(DEFAULT, stab=stab), None, None, 0, st.n))
        cap = cv2.VideoCapture(src)
        cap.set(cv2.CAP_PROP_POS_FRAMES, 30)
        _ok, fa = cap.read()
        cap.release()
        cap = cv2.VideoCapture(out)
        cap.set(cv2.CAP_PROP_POS_FRAMES, 30)
        _ok, fb = cap.read()
        cap.release()
        fb = cv2.resize(fb, (fa.shape[1], fa.shape[0]))
        res[stab] = float(np.abs(fa.astype(int) - fb.astype(int)).mean())
    # OFF should only differ by codec noise; ON should differ a lot more
    assert res[False] < 6.0, f"export altered the picture while OFF (mean diff {res[False]:.1f})"
    assert res[True] > res[False] * 3, f"export ignored stabilization while ON ({res[True]:.1f} vs {res[False]:.1f})"
    print(f"export  ok   OFF {res[False]:.2f} (codec noise only) | ON {res[True]:.2f}")
    print("OPT-IN PASS")


if __name__ == "__main__":
    main()
