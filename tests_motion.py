"""Motion: speed / ramps retime picture and sound exactly; a pinned title follows a moving object; the live analysis
view receives what the tracker sees.

  python tests_motion.py      -> MOTION PASS"""
import os
import subprocess
import sys
import tempfile

R = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, R)

import numpy as np  # noqa: E402

import tests_synthetic as TS  # noqa: E402
from steady import speed as SP  # noqa: E402
from steady.core import Stabilizer, ffmpeg_path  # noqa: E402


def probe(path):
    ff = ffmpeg_path()
    r = subprocess.run([ff, "-hide_banner", "-i", path, "-map", "0:v", "-f", "null", "-"], capture_output=True, text=True)
    frames = int(r.stderr.split("frame=")[-1].split()[0])
    has_a = "Audio:" in r.stderr
    ad = None
    if has_a:
        r2 = subprocess.run([ff, "-hide_banner", "-i", path, "-map", "0:a", "-f", "null", "-"], capture_output=True, text=True)
        t = r2.stderr.split("time=")[-1].split()[0]
        h, m, s = t.split(":")
        ad = int(h) * 3600 + int(m) * 60 + float(s)
    return frames, has_a, ad


def main():
    ok = []
    # ---- the maths
    m = SP.mapping(10, 2.0, "none")
    assert np.allclose(m, np.arange(10) * 2.0)
    for k in SP.RAMP_KEYS:
        v = SP.profile(k, np.linspace(0, 1, 500))
        assert (v >= 0).all() and v.max() <= 4.01, k
        L = SP.out_length(6.0, 1.0, k)
        assert abs(SP.src_length(L, 1.0, k) - 6.0) < 1e-6
    fr = SP.profile("freeze", np.linspace(0, 1, 500))
    assert fr.min() < 0.01 and fr.max() > 0.99
    ok.append(f"MATHS: {len(SP.RAMP_KEYS)} ramps keep the source length exactly; freeze holds, 2x skips every other frame")
    # ---- a clip with sound, retimed on export
    tmp = tempfile.mkdtemp()
    ff = ffmpeg_path()
    src = os.path.join(tmp, "src.mp4")
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=6",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", src], check=True)
    st = Stabilizer(src)
    st.analyze()
    st.plan(0)
    from steady.project import AudioRack
    for speed, ramp, label in ((0.5, "none", "0.5x"), (2.0, "none", "2x"), (1.0, "bullet", "bullet time"), (1.0, "freeze", "freeze")):
        n_src = 120                                               # 4 s of source
        L = SP.out_length(n_src / 30, speed, ramp)
        rm = SP.mapping(int(round(L * 30)), speed, ramp)
        rm = rm[rm < st.n - 1]
        out = os.path.join(tmp, f"o_{label}.mp4")
        st.export_many([dict(path=out)], quality=28, encoder="libx264", frames=(30, min(st.n, 30 + int(rm[-1]) + 2)),
                       audio=AudioRack(), remap=rm, speed=speed)
        frames, has_a, ad = probe(out)
        assert abs(frames - len(rm)) <= 1, (label, frames, len(rm))
        assert has_a and abs(ad - len(rm) / 30) < 0.12, (label, ad, len(rm) / 30)
        ok.append(f"RETIME {label}: {frames} frames ({frames / 30:.2f} s) from 4 s of source, sound {ad:.2f} s")
    # ---- slow motion is blended, not stuttered: neighbouring output frames differ
    import cv2
    cap = cv2.VideoCapture(os.path.join(tmp, "o_0.5x.mp4"))
    fs = []
    for _ in range(8):
        ok_, f = cap.read()
        fs.append(f.astype(np.float32))
    cap.release()
    diffs = [float(np.abs(fs[k + 1] - fs[k]).mean()) for k in range(7)]
    assert min(diffs) > 0.3, diffs
    ok.append("BLEND: 0.5x has no duplicated frames (every output frame differs from the last)")
    # ---- pin: follow the moving sprite in the synthetic shaky clip
    clip = os.path.join(tmp, "subject.mp4")
    TS.make_shaky(clip, n=150, subject=True)
    gt = TS.GT[clip]
    st2 = Stabilizer(clip)
    st2.analyze()
    assert st2.live is not None and len(st2.live["p1"]) > 20 and "rej" in st2.live
    ok.append(f"LIVE VIEW: the analysis hands the view {len(st2.live['p1'])} followed points and the rejected ones")
    from steady import pin as PIN
    a = 40
    res = PIN.track(st2, None, a, 20, 140, gt[a][0] / TS.W, gt[a][1] / TS.H, radius=0.08)
    xs = gt[a][0] + np.array(res["dx"]) * TS.W
    ys = gt[a][1] + np.array(res["dy"]) * TS.H
    err = np.hypot(xs - gt[20:140, 0], ys - gt[20:140, 1])
    assert np.median(err) < 6 and err.max() < 25, (np.median(err), err.max())
    ok.append(f"PIN: a title follows a moving, turning object for 120 frames (median error {np.median(err):.1f} px, worst {err.max():.1f} px)")
    for line in ok:
        print("ok  ", line)
    print("MOTION PASS")


if __name__ == "__main__":
    main()
