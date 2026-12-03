"""Gyro stabilization test: scrambled-axis, offset, noisy IMU must be calibrated automatically; GPMF parser round-trip."""
import os, struct, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2, numpy as np
from scipy.spatial.transform import Rotation as Rot, Slerp
from scipy import signal
from steady.core import Stabilizer, FrameSource
from steady import gyro as G
from steady.util import gaussian_smooth
from tests_synthetic import World, W, H

F_PX, FPS, N, RATE = 700.0, 30.0, 150, 400.0

def make(path, seed=3):
    rng = np.random.default_rng(seed)
    world = World().img                                               # (3H, 3W) planar scene
    wh, ww = world.shape[:2]
    Kw = np.array([[F_PX, 0, ww / 2], [0, F_PX, wh / 2], [0, 0, 1.0]]); K = np.array([[F_PX, 0, W / 2], [0, F_PX, H / 2], [0, 0, 1.0]])
    T = int((N / FPS + 1.0) * RATE); t = np.arange(T) / RATE - 0.5
    noise = signal.sosfiltfilt(signal.butter(2, 6, "low", fs=RATE, output="sos"), rng.standard_normal((T, 3)), axis=0)
    rv = noise / noise.std(0) * np.radians([1.1, 1.4, 0.7]) + np.stack([np.zeros(T), np.radians(6) * t, np.zeros(T)], 1)   # shake + slow pan
    R = Rot.from_rotvec(rv)
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    sl = Slerp(t, R)
    for i in range(N):
        Ri = sl(np.clip((i + 0.5) / FPS, t[0], t[-1])).as_matrix()
        Hm = Kw @ Ri @ np.linalg.inv(K)
        vw.write(cv2.warpPerspective(world, Hm, (W, H), flags=cv2.WARP_INVERSE_MAP | cv2.INTER_LINEAR))
    vw.release()
    # IMU: angular velocity in the CAMERA frame, then scrambled to a sensor order [z, x, -y], noisy, on a clock 70 ms ahead and a 0.5 s lead-in before the video starts
    w_cam = np.stack([(R[k].inv() * R[k + 1]).as_rotvec() * RATE for k in range(T - 1)])
    w_sensor = np.stack([w_cam[:, 2], w_cam[:, 0], -w_cam[:, 1]], 1) + rng.normal(0, 0.004, (T - 1, 3))
    return dict(t=t[:-1] - t[0] + 0.07, w=w_sensor, orin=None, rate=RATE)

def jitter(path):
    s = Stabilizer(path); s.analyze(); hf = s.motion[:, :2] - gaussian_smooth(s.motion[:, :2], 8)
    return float(np.sqrt((hf[10:-10] ** 2).sum(1).mean()))

def klv(key, typ, size, rep, payload):
    p = payload + b"\0" * ((-len(payload)) % 4)
    return key.encode() + typ.encode() + bytes([size]) + struct.pack(">H", rep) + p

def test_gpmf():
    rng = np.random.default_rng(1); strms = b""; all_ = []
    for c in range(4):
        n = 200; g = rng.normal(0, 3000, (n, 3)).astype(np.int16); all_.append(g)
        body = klv("STMP", "J", 8, 1, struct.pack(">Q", int(c * 0.5e6))) + klv("SCAL", "s", 2, 1, struct.pack(">h", 1000)) + klv("ORIN", "c", 1, 3, b"ZXY") + \
               klv("GYRO", "s", 6, n, b"".join(struct.pack(">3h", *r) for r in g))
        strms += klv("STRM", "\0", 1, len(body), body)
    data = klv("DEVC", "\0", 1, len(strms), strms)
    r = G.parse_gpmf(data); want = np.concatenate(all_) / 1000.0
    assert np.allclose(r["w"], want) and r["orin"] == "ZXY" and abs(r["rate"] - 400) < 5
    print(f"[gpmf] parsed {len(r['w'])} gyro samples, axis order {r['orin']}, rate {r['rate']:.0f} Hz - exact match with what was written")

def main():
    test_gpmf()
    d = tempfile.mkdtemp(); p = os.path.join(d, "g.mp4"); g = make(p)
    s = Stabilizer(p); s.analyze()
    g2 = os.path.join(d, "imu.csv")
    np.savetxt(g2, np.column_stack([g["t"], g["w"]]), delimiter=",", header="t,gx,gy,gz", comments="")
    rep = s.load_gyro(g2)
    print(f"[gyro] auto-calibration: time offset {rep['offset'] * 1000:+.0f} ms (true +500: the 0.5 s lead-in; the loader zeroes the log start), focal {rep['f_px']:.0f} px (true {F_PX:.0f}), axes {rep['perm']} signs {rep['signs']}, picture correlation {rep['score']:.2f}")
    assert abs(rep["offset"] - 0.50) < 0.02 and abs(rep["f_px"] / F_PX - 1) < 0.15 and rep["score"] > 0.8
    res = {}
    for name, kw in (("video-only (2-D)", {}), ("gyro (3-D)", dict(use_gyro=True))):
        plan = s.plan(60, "crop", **kw); out = os.path.join(d, name[:4] + ".mp4"); s.export(out, plan=plan)
        res[name] = (jitter(out), float(plan.zoom.max()))
    j0 = jitter(p)
    for k, (j, z) in res.items():
        print(f"[gyro] {k:17}: jitter {j0:.2f}px -> {j:.2f}px ({(1 - j / j0) * 100:.0f}% less), max zoom {z:.2f}")
    assert res["gyro (3-D)"][0] < j0 * 0.3
    print("GYRO PASS")

if __name__ == "__main__":
    main()
