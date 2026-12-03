"""Smooth slow motion (7.0): new in-between frames from optical flow, instead of cross-fading two frames.

For an output moment t between source frames A and B, both are warped toward t along the motion that DIS optical
flow (OpenCV) measures between them - A forward by t, B backward by 1 - t - and the two are blended. Moving things
glide instead of ghosting. The flow is measured once per pair of source frames at up to 960 px wide (a slow-motion
shot asks for the same pair many times), so this stays fast on a CPU."""
import cv2
import numpy as np

MAX_W = 960


class FlowInterp:
    def __init__(self):
        self._dis = None
        self._key = None
        self._flows = None

    def _flow(self, a, b):
        if self._dis is None:
            self._dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        h, w = a.shape[:2]
        s = min(1.0, MAX_W / float(w))
        ga = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)
        gb = cv2.cvtColor(b, cv2.COLOR_BGR2GRAY)
        if s < 1.0:
            sz = (max(16, int(w * s)), max(16, int(h * s)))
            ga = cv2.resize(ga, sz, interpolation=cv2.INTER_AREA)
            gb = cv2.resize(gb, sz, interpolation=cv2.INTER_AREA)
        fab = self._dis.calc(ga, gb, None)
        fba = self._dis.calc(gb, ga, None)
        if s < 1.0:
            fab = cv2.resize(fab, (w, h), interpolation=cv2.INTER_LINEAR) / s
            fba = cv2.resize(fba, (w, h), interpolation=cv2.INTER_LINEAR) / s
        return fab, fba

    def frame(self, key, a, b, t):
        """The frame a fraction t (0..1) of the way from a to b. key identifies the pair (for the flow cache)."""
        if a.shape != b.shape:
            return cv2.addWeighted(a, 1 - t, b, t, 0)
        if key != self._key:
            self._flows = self._flow(a, b)
            self._key = key
        fab, fba = self._flows
        h, w = a.shape[:2]
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        # backward warps: a pixel at x in the in-between frame came from x - t*F_ab in A and x - (1-t)*F_ba in B
        wa = cv2.remap(a, gx - t * fab[..., 0], gy - t * fab[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        wb = cv2.remap(b, gx - (1 - t) * fba[..., 0], gy - (1 - t) * fba[..., 1], cv2.INTER_LINEAR,
                       borderMode=cv2.BORDER_REPLICATE)
        # where the two warps disagree (something was hidden in one of the frames) lean on the nearer frame
        diff = cv2.absdiff(wa, wb).max(axis=2).astype(np.float32) / 255.0
        lean = np.clip((diff - 0.12) * 3.0, 0, 1)[..., None]
        wt = np.float32(t)
        mix = (1 - wt) * wa.astype(np.float32) + wt * wb.astype(np.float32)
        near = (a if t < 0.5 else b).astype(np.float32)
        near_w = wa.astype(np.float32) if t < 0.5 else wb.astype(np.float32)
        out = mix * (1 - lean) + near_w * lean
        del near
        return np.clip(out, 0, 255).astype(np.uint8)
