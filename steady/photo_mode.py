"""Glue between the Develop panel, the preview and the photo on disk.

Kept out of app.py so the window file stays readable. Mixed into Main.

State lives in the clip's settings dict, so it saves with the project:
  photo_edit   - the full PhotoEdit (as a dict)
  photo_hist   - [(label, edit-dict)], oldest first, capped
  photo_snaps  - [(name, edit-dict)]"""
import os
import copy
import time

from . import i18n

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog

from . import photo as P
from . import photo_fx as FX
from .photo_panel import FRAMES, LOCAL_KINDS, TAB_LABELS, TABS, heal_radius

HIST_MAX = 80
REGIONS = ("sh", "mid", "hi")
RATIOS = {"1:1": 1.0, "4:5": 0.8, "3:2": 1.5, "16:9": 16 / 9, "9:16": 9 / 16}


class PhotoMode:
    """Mixin for Main: owns the Develop panel's behaviour when a photo is selected."""

    # ------------------------------------------------------------ lifecycle
    def _photo_init(self):
        from .photo_panel import PhotoPanel
        pp = self.photo_p = PhotoPanel()
        pp.changed.connect(self._photo_changed)
        pp.autoTone.connect(self._photo_auto)
        pp.resetAll.connect(self._photo_reset)
        pp.savePreset.connect(self._photo_save_preset)
        pp.pickWhite.connect(self._photo_pick_white)
        pp.cropToggled.connect(self._photo_crop_toggled)
        pp.preset.currentTextChanged.connect(self._photo_preset)
        pp.toolArmed.connect(self._photo_tool)
        pp.localAdd.connect(self._photo_local_add)
        pp.localRemove.connect(self._photo_local_remove)
        pp.localSelected.connect(self._photo_local_select)
        pp.pointRemove.connect(self._photo_point_remove)
        pp.pointSelected.connect(self._photo_point_select)
        pp.healUndo.connect(self._photo_heal_undo)
        pp.healSize.connect(self._photo_heal_size)
        pp.healClear.connect(self._photo_heal_clear)
        pp.snapshot.connect(self._photo_snapshot)
        pp.restore.connect(self._photo_restore)
        pp.tabChanged.connect(self._photo_tab_changed)
        self.pv.cropCancel.connect(lambda: self._photo_crop_close(False))
        self.pv.cropDone.connect(lambda: self._photo_crop_close(True))
        pp.syncAll.connect(self._photo_sync)
        pp.lookPicked.connect(self._photo_look)
        pp.b_portrait_clear.clicked.connect(self._photo_portrait_clear)
        pp.cutOut.connect(self.photo_cutout)
        pp.looks.extra_render = lambda src, n: P.develop(src, P.apply_preset(n, src))
        self._looks_src_id = None
        pp.fx_host = _PhotoFxHost(self)
        pp.showMask.connect(lambda on: self._show_mask(on, pin=on))
        pp.bandChanged = self._photo_band_changed
        pp.regionChanged = self._photo_band_changed
        self._photo_cache = {}
        self._local_i = -1
        self._point_i = -1
        self._tool = ""
        self._stroke = None
        self._hist_t = 0.0
        self._ratio_i = 0
        # background renderer: the window never waits for a develop
        from PySide6.QtCore import QTimer
        from .photo_render import PhotoRenderer
        self._prender = PhotoRenderer()
        self._prender.done.connect(self._photo_rendered)
        self._prender.status.connect(self._photo_render_status)
        self._prender.start()
        self._pjob = 0
        self._settle = QTimer(self)                       # full-resolution render once input settles
        self._settle.setSingleShot(True)
        self._settle.setInterval(160)
        self._settle.timeout.connect(lambda: self.refresh_photo(final=True))
        self._mask_t = QTimer(self)                       # the mask overlay fades out after you stop adjusting it
        self._mask_t.setSingleShot(True)
        self._mask_t.setInterval(1400)
        self._mask_t.timeout.connect(lambda: self._show_mask(False))
        self._mask_pin = False
        return pp

    def photo_shutdown(self):
        if hasattr(self, "_prender"):
            self._prender.stop()

    def photo_idle(self):
        """True when nothing is rendering or waiting to render (tests and the tour wait on this)."""
        return (not hasattr(self, "_prender")) or (self._prender.idle() and not self._settle.isActive())

    def photo_leave(self):
        """Leaving the Develop panel (a video, a title, the project): put every photo tool away."""
        if not hasattr(self, "photo_p"):
            return
        pp = self.photo_p
        pp.disarm()
        for b in (pp.b_pick, pp.b_crop):
            if b.isChecked():
                b.blockSignals(True)
                b.setChecked(False)
                b.blockSignals(False)
        self._tool, self._stroke = "", None
        self.pv.set_paint(None)
        self.pv.set_picker(False)
        self.pv.set_crop(None)
        self.pv.set_overlays([])
        self._local_i = self._point_i = -1

    def is_photo(self):
        return self.cl is not None and bool(getattr(self.cl.take, "photo", ""))

    def photo_src(self):
        """The photo's pixels at a size that keeps the UI responsive."""
        p = self.cl.take.photo
        if p not in self._photo_cache:
            import cv2
            from .stills import read_image
            img = read_image(p)
            h, w = img.shape[:2]
            if max(h, w) > 2000:
                s = 2000 / max(h, w)
                img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
            self._photo_cache[p] = img
        return self._photo_cache[p]

    def photo_edit(self):
        ed = self.cl.settings.get("photo_edit")
        return P.PhotoEdit.from_dict(ed) if ed else P.PhotoEdit()

    # ---- effect layers (fx_browser.FxPanel in the Effects tab), stored in fx.extra["_layers"]
    def _photo_fx_layers(self):
        if self.cl is None:
            return []
        extra = self.photo_edit().fx.extra
        lay = extra.get("_layers")
        if isinstance(lay, list):
            return lay
        from . import fx_layers as FL
        return FL.from_fx({k: v for k, v in extra.items() if k not in ("grain", "grain_size")})

    def _photo_fx_set_layers(self, layers):
        if self.cl is None:
            return
        from . import fx_layers as FL
        from . import fx as FX
        ed = self.photo_edit()
        keep = {k: v for k, v in ed.fx.extra.items()            # anything else kept in extra (e.g. the angle)
                if k != "_layers" and k not in FX.KEYS and "." not in str(k)}
        ed.fx.extra = dict(keep, **FL.flat(layers), _layers=layers)   # the flat copy is for older versions
        self.store_photo_edit(ed)
        self.photo_p.changed.emit()

    def store_photo_edit(self, ed, label=None):
        d = ed.dict()
        self.cl.settings["photo_edit"] = d
        if label:
            self._push_history(label, d)

    # -------------------------------------------------------------- history
    def _push_history(self, label, d):
        """Slider drags arrive as dozens of changes; one entry per gesture (0.8 s of quiet).
        photo_hist_i points at the state on screen; a new edit after an undo drops the redo branch."""
        h = self.cl.settings.setdefault("photo_hist", [])
        i = self.cl.settings.get("photo_hist_i", len(h) - 1)
        if i < len(h) - 1:
            del h[i + 1:]
        now = time.monotonic()
        if h and h[-1][0] == label and now - self._hist_t < 0.8:
            h[-1] = (label, copy.deepcopy(d))
        else:
            if not h:                                         # the untouched photo is step 0, so undo can reach it
                h.append(("Original", P.PhotoEdit().dict()))
            h.append((label, copy.deepcopy(d)))
            del h[:-HIST_MAX]
        self.cl.settings["photo_hist_i"] = len(h) - 1
        self._hist_t = now
        self._fill_history()

    def photo_undo(self):
        return self._photo_step(-1)

    def photo_redo(self):
        return self._photo_step(+1)

    def _photo_step(self, d):
        if not self.is_photo():
            return False
        h = self.cl.settings.get("photo_hist", [])
        i = self.cl.settings.get("photo_hist_i", len(h) - 1) + d
        if not h or not 0 <= i < len(h):
            self.say("NOTHING TO UNDO" if d < 0 else "NOTHING TO REDO")
            return False
        label = h[i + 1][0] if d < 0 else h[i][0]
        self.cl.settings["photo_hist_i"] = i
        ed = P.PhotoEdit.from_dict(copy.deepcopy(h[i][1]))
        self.cl.settings["photo_edit"] = ed.dict()
        self._hist_t = 0.0
        self._local_i = min(self._local_i, len(ed.locals) - 1)
        self._point_i = min(self._point_i, len(ed.points) - 1)
        self._edit_to_panel(ed)
        self._fill_history()
        self.refresh_photo(final=True)
        self.say(("UNDO  " if d < 0 else "REDO  ") + label)
        return True

    def _fill_history(self):
        pp = self.photo_p
        h = self.cl.settings.get("photo_hist", []) if self.cl else []
        cur = self.cl.settings.get("photo_hist_i", len(h) - 1) if self.cl else -1
        pp.hist_list.blockSignals(True)
        pp.hist_list.clear()
        for i, (label, _d) in enumerate(reversed(h)):
            k = len(h) - 1 - i
            mark = "  <" if k == cur else ("   " if k < cur else "  ~")   # ~ = undone (redo-able)
            pp.hist_list.addItem(f"{k:>3}  {label}{mark}")
        pp.hist_list.blockSignals(False)
        s = self.cl.settings.get("photo_snaps", []) if self.cl else []
        pp.snap_list.clear()
        for name, _d in s:
            pp.snap_list.addItem(name)

    def _photo_snapshot(self):
        if not self.is_photo():
            return
        n = len(self.cl.settings.get("photo_snaps", [])) + 1
        name, ok = QInputDialog.getText(self, "Snapshot", "Name this version:", text=f"Version {n}")
        if ok and name.strip():
            self.cl.settings.setdefault("photo_snaps", []).append((name.strip(), copy.deepcopy(self.photo_edit().dict())))
            self._fill_history()
            self.say(f"SNAPSHOT  {name.strip()}")

    def _photo_restore(self, i):
        """i >= 0: snapshot i.  i < 0: history row (-1 - i), newest first."""
        if not self.is_photo():
            return
        if i >= 0:
            s = self.cl.settings.get("photo_snaps", [])
            if i >= len(s):
                return
            name, d = s[i]
            label = f"Restored {name}"
        else:
            h = self.cl.settings.get("photo_hist", [])
            k = len(h) - 1 - (-1 - i)
            if not 0 <= k < len(h):
                return
            name, d = h[k]
            label = None                      # stepping through history doesn't add history
            self.cl.settings["photo_hist_i"] = k
        ed = P.PhotoEdit.from_dict(copy.deepcopy(d))
        self.store_photo_edit(ed, label)
        self._edit_to_panel(ed)
        self.refresh_photo()
        self.say(f"BACK TO  {name}")

    # -------------------------------------------------------------- panel <-> edit
    def _photo_band(self):
        return P.BAND_NAMES[self.photo_p.band.index()]

    def _region(self):
        return REGIONS[self.photo_p.region.index()]

    def _panel_to_edit(self):
        """Read every control into a PhotoEdit (locals/points/heal come from the stored edit, edited in place)."""
        pp = self.photo_p
        v = pp.value
        ed = self.photo_edit()
        ed.wb = P.WhiteBalance(temp_k=v("wb_temp"), tint=v("wb_tint"))
        for key, *_ in pp.TONE + pp.PRESENCE:
            setattr(ed.grade, key, float(v("g_" + key)))
        for key, *_ in pp.CURVE:
            setattr(ed.curve, key, float(v("c_" + key)))
        ed.curve.points = [] if pp.curve.is_neutral() else [tuple(p) for p in pp.curve.pts]
        band = self._photo_band()
        for key, attr in (("m_hue", "hue"), ("m_sat", "sat"), ("m_lum", "lum")):
            d = dict(getattr(ed.mix, attr))
            if v(key):
                d[band] = float(v(key))
            else:
                d.pop(band, None)
            setattr(ed.mix, attr, d)
        rg = self._region()
        for key, *_ in pp.WHEEL:
            setattr(ed.wheels, f"{rg}_{key}", float(v("w_" + key)))
        ed.wheels.blend, ed.wheels.balance = float(v("w_blend")), float(v("w_balance"))
        ed.detail = P.Detail(sharpen=v("d_sharpen"), radius=v("d_radius") / 10.0,
                             denoise_luma=v("d_denoise_luma"), denoise_colour=v("d_denoise_colour"))
        for key, *_ in pp.FX1 + pp.FX2:
            setattr(ed.fx, key, float(v("f_" + key)))
        ed.fx.lens_blur = float(v("f_lens_blur"))
        ed.fx.blur_focus = v("f_blur_focus") / 100.0
        ed.fx.blur_band = v("f_blur_band") / 100.0
        ed.fx.blur_radial = pp.blur_radial.isChecked()
        ed.fx.bg_blur = float(v("f_bg_blur"))
        extra = dict(ed.fx.extra)
        for key in [k[2:] for k in pp.sliders if k.startswith("x_")]:
            val = float(v("x_" + key))
            if val:
                extra[key] = val
            else:
                extra.pop(key, None)
        ed.fx.extra = extra
        ed.fx.frame = FRAMES[pp.frame.currentIndex()][0]
        ed.fx.frame_colour = "#ffffff" if pp.frame_white.index() == 0 else "#0b0b0b"
        for key, *_ in pp.LENS:
            setattr(ed.lens, key, float(v("l_" + key)))
        ed.geom.angle = float(v("x_angle"))
        ed.geom.rotate90 = pp._geo["rot"]
        ed.geom.flip_h = pp._geo["fh"]
        ed.geom.flip_v = pp._geo["fv"]
        # selected local
        if 0 <= self._local_i < len(ed.locals):
            lc = ed.locals[self._local_i]
            for key, *_ in pp.LOCAL:
                setattr(lc, key, float(v("la_" + key)))
            lc.cx, lc.cy = v("lc_cx") / 100.0, v("lc_cy") / 100.0
            lc.rx, lc.ry = v("lc_rx") / 100.0, v("lc_ry") / 100.0
            lc.angle, lc.feather = float(v("lc_angle")), float(v("lc_feather"))
            lc.lo, lc.hi = v("lc_lo") / 100.0, v("lc_hi") / 100.0
            lc.hue, lc.hue_w = float(v("lc_hue")), float(v("lc_hue_w"))
            lc.soft, lc.amount = float(v("lc_soft")), float(v("lc_amount"))
            lc.invert, lc.enabled = pp.local_invert.isChecked(), pp.local_on.isChecked()
            if lc.kind == "linear":
                self._linear_ends(lc)
        if 0 <= self._point_i < len(ed.points):
            pt = ed.points[self._point_i]
            for key, *_ in pp.POINT:
                setattr(pt, key, v("pt_" + key) / (100.0 if key == "r" else 1.0))
        return ed

    @staticmethod
    def _linear_ends(lc):
        """A linear gradient is drawn from its centre, length (ry) and angle; derive the two end points."""
        import math
        a = math.radians(lc.angle)
        dx, dy = math.sin(a) * lc.ry, math.cos(a) * lc.ry
        lc.x0, lc.y0 = lc.cx - dx, lc.cy - dy
        lc.x1, lc.y1 = lc.cx + dx, lc.cy + dy

    def _edit_to_panel(self, ed):
        pp = self.photo_p
        s = pp.set_value
        pp._loading = True
        try:
            s("wb_temp", ed.wb.temp_k)
            s("wb_tint", ed.wb.tint)
            for key, *_ in pp.TONE + pp.PRESENCE:
                s("g_" + key, getattr(ed.grade, key, 0))
            for key, *_ in pp.CURVE:
                s("c_" + key, getattr(ed.curve, key, 0))
            pp.curve.set_points(ed.curve.points or None)
            band = self._photo_band()
            s("m_hue", ed.mix.hue.get(band, 0))
            s("m_sat", ed.mix.sat.get(band, 0))
            s("m_lum", ed.mix.lum.get(band, 0))
            rg = self._region()
            for key, *_ in pp.WHEEL:
                s("w_" + key, getattr(ed.wheels, f"{rg}_{key}"))
            s("w_blend", ed.wheels.blend)
            s("w_balance", ed.wheels.balance)
            s("d_sharpen", ed.detail.sharpen)
            s("d_radius", ed.detail.radius * 10)
            s("d_denoise_luma", ed.detail.denoise_luma)
            s("d_denoise_colour", ed.detail.denoise_colour)
            for key, *_ in pp.FX1 + pp.FX2:
                s("f_" + key, getattr(ed.fx, key))
            s("f_lens_blur", ed.fx.lens_blur)
            s("f_blur_focus", ed.fx.blur_focus * 100)
            s("f_blur_band", ed.fx.blur_band * 100)
            pp.blur_radial.setChecked(ed.fx.blur_radial)
            s("f_bg_blur", ed.fx.bg_blur)
            for key in [k[2:] for k in pp.sliders if k.startswith("x_")]:
                s("x_" + key, ed.fx.extra.get(key, 0))
            pp.reload_fx_boxes()
            pp.looks.set_current(ed.fx.look, ed.fx.look_s)
            src = self.photo_src() if hasattr(self, "photo_src") else None
            if src is not None and id(src) != self._looks_src_id:
                self._looks_src_id = id(src)
                pp.looks.set_source(src)
            pp.frame.setCurrentIndex(next((i for i, f in enumerate(FRAMES) if f[0] == ed.fx.frame), 0))
            pp.frame_white.setIndex(0 if ed.fx.frame_colour.lower() == "#ffffff" else 1)
            for key, *_ in pp.LENS:
                s("l_" + key, getattr(ed.lens, key))
            s("x_angle", ed.geom.angle)
            pp._geo = dict(rot=ed.geom.rotate90, fh=ed.geom.flip_h, fv=ed.geom.flip_v)
            self._fill_locals(ed)
            self._fill_points(ed)
        finally:
            pp._loading = False
        self._photo_overlays(ed)

    def _fill_locals(self, ed):
        pp = self.photo_p
        names = dict(LOCAL_KINDS)
        pp.local_list.blockSignals(True)
        pp.local_list.clear()
        for i, lc in enumerate(ed.locals):
            pp.local_list.addItem(f"{i + 1}  {names.get(lc.kind, lc.kind)}" + ("" if lc.enabled else "  (off)"))
        if not 0 <= self._local_i < len(ed.locals):
            self._local_i = len(ed.locals) - 1
        pp.local_list.setCurrentRow(self._local_i)
        pp.local_list.blockSignals(False)
        lc = ed.locals[self._local_i] if self._local_i >= 0 else FX.Local()
        s = pp.set_value
        for key, *_ in pp.LOCAL:
            s("la_" + key, getattr(lc, key))
        s("lc_cx", lc.cx * 100)
        s("lc_cy", lc.cy * 100)
        s("lc_rx", lc.rx * 100)
        s("lc_ry", lc.ry * 100)
        s("lc_angle", lc.angle)
        s("lc_feather", lc.feather)
        s("lc_lo", lc.lo * 100)
        s("lc_hi", lc.hi * 100)
        s("lc_hue", lc.hue)
        s("lc_hue_w", lc.hue_w)
        s("lc_soft", lc.soft)
        s("lc_amount", lc.amount)
        pp.local_invert.setChecked(lc.invert)
        pp.local_on.setChecked(lc.enabled)
        pp.set_local_shape_rows(lc.kind if self._local_i >= 0 else "")

    def _fill_points(self, ed):
        pp = self.photo_p
        pp.point_list.blockSignals(True)
        pp.point_list.clear()
        for i, pt in enumerate(ed.points):
            pp.point_list.addItem(f"{i + 1}  POINT  {pt.x * 100:.0f}, {pt.y * 100:.0f}")
        if not 0 <= self._point_i < len(ed.points):
            self._point_i = len(ed.points) - 1
        pp.point_list.setCurrentRow(self._point_i)
        pp.point_list.blockSignals(False)
        pt = ed.points[self._point_i] if self._point_i >= 0 else FX.Point()
        for key, *_ in pp.POINT:
            pp.set_value("pt_" + key, getattr(pt, key) * (100 if key == "r" else 1))

    def _photo_band_changed(self):
        if self.is_photo():
            self._edit_to_panel(self.photo_edit())

    # ------------------------------------------------------------ overlays in the picture
    def _photo_overlays(self, ed=None):
        """Draw outlines only for the tab that owns them, so the picture stays clean."""
        if not self.is_photo():
            self.pv.set_overlays([])
            return
        ed = ed or self.photo_edit()
        tab = self.photo_p.stack.currentIndex()
        out = []
        if TABS[tab] == "LOCAL":
            for i, lc in enumerate(ed.locals):
                sel = i == self._local_i
                if lc.kind == "radial":
                    out.append(("ellipse", lc.cx, lc.cy, lc.rx, lc.ry, lc.angle, sel))
                elif lc.kind == "linear":
                    out.append(("line", lc.x0, lc.y0, lc.x1, lc.y1, sel))
                elif lc.kind == "object" and sel:
                    for x, y, pos in lc.points:
                        out.append(("click", x, y, bool(pos), sel))
        elif TABS[tab] == "RETOUCH":
            for obj in ed.heal.objects:
                for x, y, pos in obj:
                    out.append(("click", x, y, bool(pos), False))
            for i, pt in enumerate(ed.points):
                out.append(("dot", pt.x, pt.y, i == self._point_i))
            for x, y, r in ed.heal.red_eyes:
                out.append(("ellipse", x, y, r * 0.75, r, 0.0, False))
        self.pv.set_overlays(out)

    # ------------------------------------------------------------ actions
    def _photo_changed(self):
        if self._loading or not self.is_photo():
            return
        pp = self.photo_p
        ed = self._panel_to_edit()
        if pp.ratio.currentIndex() != self._ratio_i:
            self._ratio_i = pp.ratio.currentIndex()
            if pp.ratio.currentText() != "Free":
                ed.geom.crop = self._ratio_crop(pp.ratio.currentText())
            if pp.b_crop.isChecked():
                self.pv.set_crop(ed.geom.crop or (0.0, 0.0, 1.0, 1.0))
        self.store_photo_edit(ed, f"{TAB_LABELS[pp.stack.currentIndex()].title()} edit")
        if 0 <= self._local_i < len(ed.locals):
            self._fill_locals(ed)
            if TABS[pp.stack.currentIndex()] == "LOCAL":
                self._show_mask(True)                       # see what you are changing
        self.refresh_photo()

    def _ratio_crop(self, name):
        """Largest centred crop of the given aspect ratio (in the photo's own pixels)."""
        if name not in RATIOS and name != "Original":
            return ()
        h, w = self.photo_src().shape[:2]
        target = (w / h) if name == "Original" else RATIOS[name]
        if name == "Original":
            return ()
        if w / h > target:
            cw = h * target / w
            return ((1 - cw) / 2, 0.0, (1 + cw) / 2, 1.0)
        ch = w / target / h
        return (0.0, (1 - ch) / 2, 1.0, (1 + ch) / 2)

    def _photo_auto(self):
        if not self.is_photo():
            return
        ed = self.photo_edit()
        ed.wb, ed.grade = P.auto_tone(self.photo_src())
        self.store_photo_edit(ed, "Auto tone")
        self._edit_to_panel(ed)
        self.refresh_photo()
        self.say("AUTO TONE APPLIED")

    def _photo_reset(self):
        if not self.is_photo():
            return
        ed = P.PhotoEdit()
        self._local_i = self._point_i = -1
        self.store_photo_edit(ed, "Reset")
        self._edit_to_panel(ed)
        self.photo_p.preset.blockSignals(True)
        self.photo_p.preset.setCurrentIndex(0)
        self.photo_p.preset.blockSignals(False)
        self.refresh_photo()
        self.say("RESET")

    def _photo_look(self, name, strength):
        """A Steady Look (looks.py) or one of the classic photo presets, at a strength."""
        if not self.is_photo() or self._loading:
            return
        from . import looks as L
        old = self.photo_edit()
        if name and name not in L.LOOKS:                       # a classic photo preset (Essentials)
            ed = P.apply_preset(name, self.photo_src())
        else:
            ed = P.PhotoEdit()
            if name:
                ed.grade = L.grade_for(name, strength)
                fx = L.fx_for(name, strength, video=False)
                ed.fx.grain = fx.pop("grain", 0.0)
                ed.fx.grain_size = fx.pop("grain_size", 25.0)
                ed.fx.extra = fx
        ed.fx.look, ed.fx.look_s = name, strength
        # a look replaces tone, colour and effects; retouching, crops, masks and portrait mode survive it
        ed.geom, ed.heal, ed.locals, ed.points, ed.lens = old.geom, old.heal, old.locals, old.points, old.lens
        ed.fx.bg_blur, ed.fx.bg_points, ed.fx.frame = old.fx.bg_blur, old.fx.bg_points, old.fx.frame
        self.store_photo_edit(ed, f"Look {name}" if name else "No look")
        self._edit_to_panel(ed)
        self.refresh_photo()
        self.say(f"LOOK  {name}  {int(strength)}%" if name else "NO LOOK")

    def photo_cutout(self):
        """Remove background: the developed photo with its background made transparent, saved as a PNG."""
        if self.busy or self.cl is None or not getattr(self.cl.take, "photo", ""):
            return
        from . import bgremove as BG
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        if not BG.available():
            r = QMessageBox.question(self, i18n.t("Remove background"),
                                     i18n.t("The background remover is a one-time download of about 178 MB. "
                                            "After that it works offline. Download it now?"))
            if r != QMessageBox.Yes:
                return

            def dl(pr, cancel):
                BG.download(pr, cancel)
            self.start("download", dl, i18n.t("Downloading the background remover"), then=self.photo_cutout)
            return
        self.cl.settings = self.capture()
        src, d = self.cl.take.photo, dict(self.cl.settings)
        stem = os.path.splitext(os.path.basename(src))[0]
        out, _ = QFileDialog.getSaveFileName(self, i18n.t("Save the cut-out"),
                                             os.path.join(self.store.get("out_dir") or os.path.dirname(src),
                                                          stem + "_cutout.png"), "PNG (*.png)")
        if not out:
            return
        texts = list(self.project.texts)

        def job(pr, cancel):
            import cv2
            from .stills import render_photo
            pr(0.1)
            img = render_photo(src, d, texts, 0.0, None)
            pr(0.35)
            rgba = BG.cutout(img)
            pr(0.95)
            ok, buf = cv2.imencode(".png", rgba)
            if not ok:
                raise RuntimeError("PNG")
            buf.tofile(out)
        self.start("export", job, i18n.t("Removing the background"),
                   then=lambda: self.say(i18n.t("Saved") + "  " + os.path.basename(out)))

    def _photo_portrait_clear(self):
        ed = self.photo_edit()
        ed.fx.bg_points = []
        self.store_photo_edit(ed, "Portrait cleared")
        self.refresh_photo(final=True)

    def _photo_preset(self, name):
        if not self.is_photo() or self._loading:
            return
        ed = P.apply_preset(name, self.photo_src())
        old = self.photo_edit()          # a look replaces tone and colour; retouching and crops survive it
        ed.geom, ed.heal, ed.locals, ed.points, ed.lens = old.geom, old.heal, old.locals, old.points, old.lens
        self.store_photo_edit(ed, f"Preset {name}")
        self._edit_to_panel(ed)
        self.refresh_photo()

    def _photo_save_preset(self):
        if not self.is_photo():
            return
        name, ok = QInputDialog.getText(self, "Save preset", "Name this look:")
        if ok and name.strip():
            P.save_user_preset(name.strip(), self.photo_edit())
            self.say(f"PRESET SAVED  {name.strip()}")

    def _photo_pick_white(self):
        on = self.photo_p.b_pick.isChecked()
        if on:
            self._photo_tool("")
            self.photo_p.disarm()
        self.pv.set_picker(on)
        self.say("CLICK SOMETHING THAT SHOULD BE GREY" if on else "")

    def _photo_picked(self, nx, ny):
        """The preview reports a normalised click while the eyedropper is armed."""
        if not self.is_photo():
            return
        img = self.photo_src()
        h, w = img.shape[:2]
        t, ti = P.neutral_from_patch(img, nx * w, ny * h)
        ed = self.photo_edit()
        ed.wb = P.WhiteBalance(temp_k=t, tint=ti)
        self.store_photo_edit(ed, "White balance picker")
        self._edit_to_panel(ed)
        self.photo_p.b_pick.setChecked(False)
        self.pv.set_picker(False)
        self.refresh_photo()
        if abs(t) > 95 or abs(ti) > 95:
            self.say("THAT SPOT IS STRONGLY COLOURED - PICK SOMETHING GREY OR WHITE FOR A TRUE BALANCE")
        else:
            self.say(f"WHITE BALANCE SET  {t:+.0f} / {ti:+.0f}")

    def _photo_crop_toggled(self, on):
        """Opening the crop tool only SHOWS a frame around the whole photo (or around the crop it already has);
        nothing changes until an edge is dragged. Closing it with the frame untouched leaves no crop behind."""
        if on:
            self._crop_before = self.photo_edit().geom.crop if self.is_photo() else None
            self.pv.set_crop(tuple(self._crop_before) if self._crop_before and len(self._crop_before) == 4
                             else (0.0, 0.0, 1.0, 1.0))
        else:
            self.pv.set_crop(None)
            if self.is_photo():
                ed = self.photo_edit()
                c = ed.geom.crop
                if c and len(c) == 4 and min(c[0], c[1]) < 0.002 and min(1 - c[2], 1 - c[3]) < 0.002:
                    ed.geom.crop = type(ed.geom)().crop         # a frame around everything is no crop at all
                    self.store_photo_edit(ed, "Crop")
        # the crop is drawn on the uncropped photo, so show it uncropped while the tool is open
        self.refresh_photo()

    def _photo_crop_close(self, keep):
        """Enter keeps the crop, Esc puts back what was there when the tool opened."""
        pp = getattr(self, "photo_p", None)
        if pp is None or not pp.b_crop.isChecked():
            return
        if not keep and self.is_photo():
            ed = self.photo_edit()
            if ed.geom.crop != getattr(self, "_crop_before", None):
                ed.geom.crop = getattr(self, "_crop_before", None)
                self.store_photo_edit(ed, "Crop")
        pp.b_crop.setChecked(False)

    def _photo_tab_changed(self, i):
        """Moving to another tab puts the crop tool away - its frame never lingers over other work."""
        from .photo_panel import TABS
        pp = self.photo_p
        if pp.b_crop.isChecked() and TABS[i] != "GEOM":
            pp.b_crop.setChecked(False)
        self._photo_overlays()

    def _photo_crop_changed(self, x0, y0, x1, y1):
        if not self.is_photo():
            return
        ed = self.photo_edit()
        ed.geom.crop = (float(x0), float(y0), float(x1), float(y1))
        self.store_photo_edit(ed, "Crop")

    def _photo_sync(self):
        """Lightroom's Sync: the global look goes to every photo; anything tied to a place in one picture stays."""
        if not self.is_photo():
            return
        src = self.photo_edit()
        n = 0
        for c in self.project.clusters:
            if c is self.cl or not getattr(c.take, "photo", ""):
                continue
            d = c.settings.get("photo_edit")
            ed = P.PhotoEdit.from_dict(d) if d else P.PhotoEdit()
            keep = (ed.geom, ed.heal, ed.locals, ed.points)
            ed = P.PhotoEdit.from_dict(copy.deepcopy(src.dict()))
            ed.geom, ed.heal, ed.locals, ed.points = keep
            ed.geom.angle = src.geom.angle
            c.settings["photo_edit"] = ed.dict()
            n += 1
        self.say(f"LOOK SYNCED TO {n} PHOTO{'S' if n != 1 else ''}" if n else "OPEN MORE PHOTOS TO SYNC A LOOK")

    # ------------------------------------------------------------ paint tools
    def _photo_tool(self, name):
        """One tool at a time: arming one disarms the others and the eyedropper."""
        self._tool = name
        pp = self.photo_p
        pp.disarm(keep=name)
        if name and pp.b_pick.isChecked():
            pp.b_pick.setChecked(False)
            self.pv.set_picker(False)
        r = heal_radius(pp.value("h_size")) if name == "heal" else 0.05
        ed = self.photo_edit()
        if name == "brush":
            if not (0 <= self._local_i < len(ed.locals) and ed.locals[self._local_i].kind == "brush"):
                self._photo_local_add("brush")
        if name == "select":
            if not (0 <= self._local_i < len(ed.locals) and ed.locals[self._local_i].kind == "object"):
                self._photo_local_add("object", arm=False)
        if name in ("select", "remove", "portrait"):
            self._prewarm_select()
        self.pv.set_paint(name or None, r)
        self.say({"heal": "PAINT OVER WHAT SHOULD DISAPPEAR", "brush": "PAINT WHERE THE ADJUSTMENT GOES",
                  "point": "CLICK TO DROP A CONTROL POINT", "eye": "CLICK EACH RED PUPIL",
                  "select": "CLICK THE OBJECT  -  CLICK AGAIN TO ADD A PART, ALT+CLICK TO TAKE ONE AWAY",
                  "remove": "CLICK WHAT SHOULD DISAPPEAR  -  SHIFT+CLICK ADDS TO IT, ALT+CLICK TAKES AWAY",
                  "portrait": "CLICK YOUR SUBJECT  -  CLICK AGAIN TO ADD A PART, ALT+CLICK TO TAKE ONE AWAY"}.get(name, ""))

    def _prewarm_select(self):
        """Start reading the photo for smart select in the background (the first click is then instant)."""
        from . import segment
        if not segment.available():
            self.say("SMART SELECT MODEL NOT INSTALLED  -  USING THE BASIC SELECTOR (RUN SETUP TO ADD IT)")
            return
        src = self.photo_src()
        if not segment.is_embedded(src):
            import threading
            self.pv.set_busy("READING THE PHOTO FOR SMART SELECT")
            def work():
                try:
                    segment.embed(src)
                finally:
                    from PySide6.QtCore import QMetaObject, Qt as _Qt
                    QMetaObject.invokeMethod(self.pv, "clear_busy", _Qt.QueuedConnection)
            threading.Thread(target=work, daemon=True).start()

    def _photo_painted(self, nx, ny):
        if not self.is_photo() or not self._tool:
            return
        pp = self.photo_p
        if self._tool in ("heal", "brush"):
            r = heal_radius(pp.value("h_size")) if self._tool == "heal" else self.pv.paint_r
            if self._stroke is None:
                self._stroke = []
            last = self._stroke[-1] if self._stroke else None
            if last is None or abs(last[0] - nx) + abs(last[1] - ny) > r * 0.35:
                self._stroke.append((nx, ny, r))
                if self._tool == "heal":                        # show where you painted until the heal lands
                    self.pv.heal_trail = list(self._stroke)
                    self.pv.update()
                if self._tool == "brush":                       # brush masks preview live
                    ed = self.photo_edit()
                    if 0 <= self._local_i < len(ed.locals):
                        ed.locals[self._local_i].strokes.append((nx, ny, r))
                        self.store_photo_edit(ed)
                        self.refresh_photo()
            return
        ed = self.photo_edit()
        from PySide6.QtGui import QGuiApplication
        mods = QGuiApplication.queryKeyboardModifiers()
        neg = bool(mods & Qt.AltModifier)
        add = bool(mods & Qt.ShiftModifier)
        if self._tool == "select":
            if not (0 <= self._local_i < len(ed.locals) and ed.locals[self._local_i].kind == "object"):
                ed.locals.append(FX.Local(kind="object", soft=8))
                self._local_i = len(ed.locals) - 1
            ed.locals[self._local_i].points.append((nx, ny, not neg))
            self.store_photo_edit(ed, "Select object")
            self._edit_to_panel(ed)
            self._show_mask(True)
            self.refresh_photo(final=True)
            return
        if self._tool == "portrait":
            ed.fx.bg_points.append((nx, ny, not neg))
            if ed.fx.bg_blur <= 0:
                ed.fx.bg_blur = 55.0
            self.store_photo_edit(ed, "Portrait mode")
            self._edit_to_panel(ed)
            self.refresh_photo(final=True)
            return
        if self._tool == "remove":
            if (add or neg) and ed.heal.objects:
                ed.heal.objects[-1].append((nx, ny, not neg))
            else:
                ed.heal.objects.append([(nx, ny, True)])
            self.store_photo_edit(ed, "Remove object")
            self.refresh_photo(final=True)
            return
        if self._tool == "point":
            ed.points.append(FX.Point(x=nx, y=ny, r=pp.value("pt_r") / 100.0 or 0.2))
            self._point_i = len(ed.points) - 1
            self.store_photo_edit(ed, "Control point")
            self._edit_to_panel(ed)
            pp.b_point.setChecked(False)
            self.say("POINT ADDED  -  MOVE ITS SLIDERS")
        elif self._tool == "eye":
            ed.heal.red_eyes.append((nx, ny, 0.025))
            self.store_photo_edit(ed, "Red eye")
            self._photo_overlays(ed)
            self.refresh_photo()

    def _photo_paint_end(self):
        if not self.is_photo():
            return
        st, self._stroke = self._stroke, None
        if not st:
            return
        ed = self.photo_edit()
        if self._tool == "heal":
            ed.heal.strokes.append([tuple(d) for d in st])   # one entry per stroke, so UNDO removes a whole stroke
            self.store_photo_edit(ed, "Heal")
            self.refresh_photo(final=True)                   # heals in the background; the window stays live
        elif self._tool == "brush":
            self.store_photo_edit(ed, "Brush mask")

    def _photo_heal_size(self, v):
        """The ring under the pointer follows Brush size at once, so what you see is what gets healed."""
        if self._tool == "heal":
            self.pv.paint_r = heal_radius(v)
            self.pv.update()

    def photo_brush_step(self, d):
        """[ and ]: one step smaller or bigger while the heal brush is out."""
        if not self.is_photo() or self._tool != "heal":
            return False
        pp = self.photo_p
        v = max(1, min(20, pp.value("h_size") + d))
        pp.set_value("h_size", v)
        self._photo_heal_size(v)
        return True

    def _photo_heal_undo(self):
        if not self.is_photo():
            return
        ed = self.photo_edit()
        if ed.heal.objects:
            ed.heal.objects.pop()
        elif ed.heal.strokes:
            ed.heal.strokes.pop()
        elif ed.heal.red_eyes:
            ed.heal.red_eyes.pop()
        else:
            return
        self.store_photo_edit(ed, "Undo heal")
        self._photo_overlays(ed)
        self.refresh_photo()

    def _photo_heal_clear(self):
        if not self.is_photo():
            return
        ed = self.photo_edit()
        ed.heal = FX.Heal()
        self.store_photo_edit(ed, "Clear retouching")
        self._photo_overlays(ed)
        self.refresh_photo()

    # ------------------------------------------------------------ locals + points
    def _photo_local_add(self, kind, arm=True):
        if not self.is_photo():
            return
        ed = self.photo_edit()
        lc = FX.Local(kind=kind, soft=8 if kind == "object" else 20)
        if kind == "linear":
            lc.cx, lc.cy, lc.ry, lc.angle = 0.5, 0.25, 0.25, 0.0
            self._linear_ends(lc)
        elif kind == "luma":
            lc.lo, lc.hi = 0.0, 0.35
        ed.locals.append(lc)
        self._local_i = len(ed.locals) - 1
        self.store_photo_edit(ed, f"Add {dict(LOCAL_KINDS)[kind].lower()} mask")
        self._edit_to_panel(ed)
        self.refresh_photo()
        self._show_mask(True)
        if kind == "object" and arm:
            self.photo_p.b_select.setChecked(True)          # straight into clicking
            return
        self.say({"brush": "BRUSH MASK  -  PRESS PAINT, THEN PAINT IN THE PICTURE",
                  "colour": "COLOUR RANGE  -  SET THE HUE OF WHAT TO SELECT"}.get(kind, "MASK ADDED  -  NOW MOVE ITS SLIDERS"))

    def _photo_local_remove(self):
        if not self.is_photo():
            return
        ed = self.photo_edit()
        if 0 <= self._local_i < len(ed.locals):
            ed.locals.pop(self._local_i)
            self._local_i = min(self._local_i, len(ed.locals) - 1)
            self.store_photo_edit(ed, "Remove mask")
            self._edit_to_panel(ed)
            self.refresh_photo()

    def _photo_local_select(self, i):
        if not self.is_photo() or self._loading:
            return
        self._local_i = i
        ed = self.photo_edit()
        self.photo_p._loading = True
        try:
            self._fill_locals(ed)
        finally:
            self.photo_p._loading = False
        self._photo_overlays(ed)

    def _photo_point_remove(self):
        if not self.is_photo():
            return
        ed = self.photo_edit()
        if 0 <= self._point_i < len(ed.points):
            ed.points.pop(self._point_i)
            self._point_i = min(self._point_i, len(ed.points) - 1)
            self.store_photo_edit(ed, "Remove point")
            self._edit_to_panel(ed)
            self.refresh_photo()

    def _photo_point_select(self, i):
        if not self.is_photo() or self._loading:
            return
        self._point_i = i
        ed = self.photo_edit()
        self.photo_p._loading = True
        try:
            self._fill_points(ed)
        finally:
            self.photo_p._loading = False
        self._photo_overlays(ed)

    # ------------------------------------------------------------ preview
    def refresh_photo(self, final=False):
        """Ask the background renderer for the photo at the size it is shown (screen x zoom).
        While a mouse button is down (slider drag, brush) a half-size proxy renders first; the full
        render follows 160 ms after the input settles."""
        if not self.is_photo():
            return
        from PySide6.QtWidgets import QApplication
        src = self.photo_src()
        disp = self.pv.display_width_px()
        width = int(min(src.shape[1], max(480, disp)))
        interactive = (not final) and QApplication.mouseButtons() != Qt.NoButton
        if interactive:
            width = max(480, width // 2)
            self._settle.start()
        self._pjob += 1
        self._prender.submit(self._pjob, src, self.cl.settings.get("photo_edit") or P.PhotoEdit().dict(), width,
                             crop_open=self.photo_p.b_crop.isChecked())
        self._photo_overlays()

    def _photo_rendered(self, jid, orig, out, hist, secs):
        if jid != self._pjob or not self.is_photo():
            return                                         # a newer render is on its way
        self.pv.set_pair(orig, out, None)
        if self._stroke is None and self.pv.heal_trail:   # the healed picture is here: the painted trail goes
            self.pv.heal_trail = []
        self.photo_p.hist.set_data(hist)
        self._fill_history()
        if getattr(self, "_mask_on", False) and self._mask_t.isActive():
            self._mask_t.start()                           # keep the mask up a moment after the result lands
        self._update_mask_overlay()

    def _photo_render_status(self, what):
        if what == "heal":
            self.pv.set_busy("HEALING")
        elif what == "select":
            self.pv.set_busy("READING THE PHOTO FOR SMART SELECT")
        else:
            self.pv.clear_busy()

    # ------------------------------------------------------------ the mask, made visible
    def _show_mask(self, on, pin=None):
        if pin is not None:
            self._mask_pin = pin
        if on:
            self._mask_t.start()
        self._mask_on = bool(on) or self._mask_pin
        self._update_mask_overlay()

    def _update_mask_overlay(self):
        """Green tint where the selected mask acts (its strength shows as the tint's strength)."""
        if not self.is_photo():
            self.pv.set_mask_overlay(None)
            return
        from .photo_panel import TABS as _T
        ed = self.photo_edit()
        show = getattr(self, "_mask_on", False) and _T[self.photo_p.stack.currentIndex()] == "LOCAL" \
            and 0 <= self._local_i < len(ed.locals)
        if not show:
            self.pv.set_mask_overlay(None)
            return
        import cv2
        src = self.photo_src()
        h, w = src.shape[:2]
        sc = min(1.0, 640.0 / w)
        small = cv2.resize(src, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
        lc = ed.locals[self._local_i]
        if lc.kind == "object":
            from . import segment
            if lc.points and segment.available() and not segment.is_embedded(src):
                return                                     # selection still being prepared - draw it when ready
        FX.set_object_source(src)
        a = FX.local_alpha(lc, small)
        self.pv.set_mask_overlay(a)



class _PhotoFxHost:
    """What the Effects panel needs from the window, for a photo."""

    def __init__(self, w):
        self.w = w

    def get_layers(self):
        return self.w._photo_fx_layers()

    def set_layers(self, layers):
        self.w._photo_fx_set_layers(layers)

    def frame(self):
        from .grade_panel import shown_frame
        return shown_frame(self.w)

    def time_now(self):
        return 0.0

    def duration(self):
        return None

    def show_handle(self, h):
        self.w._fx_show_handle(h)

    def person_ready(self):
        from . import bgremove as BG
        return BG.available()

    def find_person(self):
        self.w._fx_find_person()
