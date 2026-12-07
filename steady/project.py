"""Project model: narrative clusters (a primary clip + stacked alternate takes), intent-driven trims, text, audio.

Time is in seconds on the project timeline. A cluster has a fixed `length`; switching takes never changes it.
Trim rules (what the timeline cursor picks by itself from where it hovers):
  EDGE of a cluster  -> ripple trim : the clip gets shorter/longer and everything after moves with it
  CUT between two    -> roll edit   : the cut slides; one clip gains exactly what its neighbour loses (total length constant)
  GAP between two    -> close gap   : everything after the gap moves left
"""
from dataclasses import dataclass, field

MIN_LEN = 0.2


@dataclass
class Take:
    path: str
    dur: float                  # media duration (s)
    in_s: float = 0.0           # in-point inside the media
    label: str = ""
    photo: str = ""             # original image file when this clip is a photo ("" for video)


@dataclass
class AudioRack:
    gain_db: float = 0.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    mute: bool = False
    normalize: bool = False
    chain: list = field(default_factory=list)     # one-click audio tools (audio_fx.CATALOGUE keys) applied on export
    replace: str = ""                             # a WAV from the Audio studio that replaces the clip's own sound


@dataclass
class TextItem:
    text: str = "Your title"
    start: float = 0.0
    dur: float = 2.5
    x: float = 0.5              # centre, 0..1 of the frame
    y: float = 0.82
    size: float = 0.07          # fraction of frame height
    color: str = "#ffffff"
    bold: bool = True
    family: str = "Inter"
    anim: str = "fade"          # see titles.ANIMS
    shadow: bool = True
    style: str = "plain"        # plain | box | underline | bar | shadow_hard | outline
    depth: int = 0              # 3D extrusion 0..100 (0 = flat text), see text3d.py
    look3d: str = "block"       # text3d.LOOKS
    angle3d: int = 45           # direction the depth goes, degrees (45 = down-right)
    pin: dict = field(default_factory=dict)   # pinned to a moving object: t, dx, dy, rot, sc, follow (see pin.py)
    words: list = field(default_factory=list) # captions: [text, start, end, char_from, char_to] (captions_fx.py)
    kstyle: str = ""                          # captions: how the spoken word shows (captions_fx.STYLES)
    kcolor: str = ""                          # captions: the colour of the spoken word ("" = Steady green)
    # full typography (titles.STYLE_DEFAULTS documents each); None = the default
    weight: int = 0             # 100..900, 0 = from `bold`
    italic: bool = False
    tracking: float = 0.02      # letter spacing, fraction of the text size
    line_h: float = 1.12        # line height, multiple of the font height
    align: str = "center"       # left | center | right
    caps: str = "none"          # none | upper | lower | title
    opacity: float = 1.0
    rot: float = 0.0            # degrees
    color2: str = ""            # gradient end colour ("" = solid)
    grad_angle: int = 90
    stroke: float = 0.0         # outline width, fraction of the text size
    stroke_color: str = "#000000"
    shadow_blur: float = 0.25
    shadow_dist: float = 0.035
    shadow_angle: float = 45.0
    shadow_color: str = "#000000"
    shadow_op: float = 0.55
    box_color: str = ""         # box / bar colour ("" = black box, or the text colour for a bar)
    box_op: float = 0.62
    box_pad: float = 0.35
    box_radius: float = 0.18
    glow: float = 0.0
    glow_color: str = ""
    preset: str = ""


def _avg(c):
    """Source seconds per timeline second for a clip (1 unless it has a speed or a ramp)."""
    sp, rp = getattr(c, "speed", 1.0), getattr(c, "ramp", "none")
    if abs(sp - 1.0) < 1e-6 and rp in ("none", "", None):
        return 1.0
    from .speed import average
    return average(sp, rp)


@dataclass
class Cluster:
    takes: list
    active: int = 0
    start: float = 0.0
    length: float = 1.0
    audio: AudioRack = field(default_factory=AudioRack)
    settings: dict = field(default_factory=dict)
    id: str = ""
    transition: dict = field(default_factory=lambda: dict(type="cut", dur=0.5))   # join INTO this clip (export)
    anim: str = "none"                                                              # none | slow_zoom | punch_in | drift
    speed: float = 1.0                                                              # playback speed (speed.py)
    ramp: str = "none"                                                              # speed curve, speed.RAMPS
    move: dict = field(default_factory=lambda: dict(z0=100, x0=0, y0=0, z1=125, x1=0, y1=0))  # anim "move": start -> end

    @property
    def end(self):
        return self.start + self.length

    @property
    def take(self):
        return self.takes[self.active]


@dataclass
class Project:
    clusters: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    name: str = "Untitled"
    branch: str = "main"
    music: dict = field(default_factory=dict)      # music under the whole video (music.py): path, vol, duck, fade, start
    sounds: list = field(default_factory=list)     # sound effects: [dict(path, t, vol)]
    _n: int = 0

    def new_id(self):
        self._n += 1
        return f"c{self._n}"

    @property
    def length(self):
        return max([c.end for c in self.clusters], default=0.0)

    # ------------------------------------------------------------- build
    def add_cluster(self, path, dur, label="", photo=""):
        start = self.length
        c = Cluster([Take(path, dur, 0.0, label or (photo or path).replace("\\", "/").split("/")[-1], photo)], 0, start, dur, id=self.new_id())
        self.clusters.append(c)
        return len(self.clusters) - 1

    def add_take(self, ci, path, dur, label="", photo=""):
        c = self.clusters[ci]
        c.takes.append(Take(path, dur, 0.0, label or (photo or path).replace("\\", "/").split("/")[-1], photo))
        return len(c.takes) - 1

    def delete_cluster(self, ci, ripple=True):
        c = self.clusters.pop(ci)
        if ripple:
            for k in self.clusters[ci:]:
                k.start -= c.length

    # ----------------------------------------------------------- takes
    def cycle_take(self, ci, d=1):
        """Swap the primary with the next/previous alternate. Timeline length is untouched."""
        c = self.clusters[ci]
        c.active = (c.active + d) % len(c.takes)
        return c.active

    def media_room(self, c, side):
        """How far the active take can be extended on `side` ('in'/'out') without running out of media."""
        t = c.take
        avg = _avg(c)                                   # a sped-up clip uses more source per timeline second
        return t.in_s / avg if side == "in" else max(0.0, (t.dur - t.in_s) / avg - c.length)

    # ----------------------------------------------------------- trims
    def ripple_trim(self, ci, side, delta):
        """side 'out': delta>0 lengthens. side 'in': delta>0 trims the head (shorter). Followers ripple."""
        c = self.clusters[ci]
        if side == "out":
            delta = max(-(c.length - MIN_LEN), min(delta, self.media_room(c, "out")))
            c.length += delta
            shift = delta
        else:
            delta = max(-self.media_room(c, "in"), min(delta, c.length - MIN_LEN))
            c.take.in_s += delta * _avg(c)
            c.length -= delta
            shift = -delta
        for k in self.clusters[ci + 1:]:
            k.start += shift
        return delta

    def roll_edit(self, ci, delta):
        """Move the cut between cluster ci and ci+1: A gains what B loses. Needs media on both sides."""
        a, b = self.clusters[ci], self.clusters[ci + 1]
        lo = -min(a.length - MIN_LEN, self.media_room(b, "in"))
        hi = min(b.length - MIN_LEN, self.media_room(a, "out"))
        delta = max(lo, min(delta, hi))
        a.length += delta
        b.take.in_s += delta * _avg(b)
        b.length -= delta
        b.start += delta
        return delta

    def gap_after(self, ci):
        if ci + 1 >= len(self.clusters):
            return 0.0
        return max(0.0, self.clusters[ci + 1].start - self.clusters[ci].end)

    def close_gap(self, ci):
        """Close the gap after cluster ci by moving everything after it left."""
        g = self.gap_after(ci)
        for k in self.clusters[ci + 1:]:
            k.start -= g
        return g

    def locate(self, t):
        for i, c in enumerate(self.clusters):
            if c.start <= t < c.end:
                return i, t - c.start
        return (len(self.clusters) - 1, self.clusters[-1].length) if self.clusters and t >= self.length else (None, 0)

    def texts_at(self, t):
        return [x for x in self.texts if x.start <= t < x.start + x.dur]


    # ------------------------------------------------------------ editing
    def retime(self):
        """Pack clusters back-to-back (ripple) keeping their order."""
        t = self.clusters[0].start if self.clusters else 0.0
        for c in self.clusters:
            c.start, t = t, t + c.length

    def clone(self):
        import copy
        return copy.deepcopy(self)

    def split(self, t):
        """Razor: cut the cluster under project time t into two (same media, adjacent in/out). Returns new index or None."""
        ci, off = self.locate(t)
        if ci is None or off < MIN_LEN or self.clusters[ci].length - off < MIN_LEN:
            return None
        import copy
        a = self.clusters[ci]
        b = copy.deepcopy(a)
        b.id = self.new_id()
        rp = getattr(a, "ramp", "none")
        if rp in ("none", "", None):
            b.take.in_s += off * getattr(a, "speed", 1.0)
        else:                                           # a ramped clip splits into two constant-speed halves
            import numpy as np
            from .speed import average, mapping
            n = 2000
            src_off = float(np.interp(off / a.length * n, np.arange(n), mapping(n, a.speed, rp))) * a.length / n
            src_all = average(a.speed, rp) * a.length
            b.take.in_s += src_off
            a.speed, a.ramp = max(0.05, src_off / off), "none"
            b.speed, b.ramp = max(0.05, (src_all - src_off) / (a.length - off)), "none"
        b.length = a.length - off
        b.start = a.start + off
        b.transition = dict(type="cut", dur=0.5)
        a.length = off
        self.clusters.insert(ci + 1, b)
        return ci + 1

    def ripple_delete(self, ci):
        if len(self.clusters) > 1:
            self.delete_cluster(ci, ripple=True)

    def move(self, ci, to):
        c = self.clusters.pop(ci)
        self.clusters.insert(max(0, min(to, len(self.clusters))), c)
        self.retime()

    def duplicate(self, ci):
        import copy
        c = copy.deepcopy(self.clusters[ci])
        c.id = self.new_id()
        self.clusters.insert(ci + 1, c)
        self.retime()
        return ci + 1

    def cut_spans(self, ci, spans):
        """Remove source-time spans [(a,b),...] from cluster ci (ghost cut / filler eraser). Each kept piece becomes its own
        cluster; everything after ripples. Returns number of clusters now replacing ci."""
        import copy
        c = self.clusters[ci]
        lo, hi = c.take.in_s, c.take.in_s + c.length
        cuts = sorted((max(lo, a), min(hi, b)) for a, b in spans if b > lo and a < hi and b - a > 1e-3)
        merged = []
        for a, b in cuts:
            if merged and a <= merged[-1][1] + 1e-3:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        keep, cur = [], lo
        for a, b in merged:
            if a - cur >= 0.05:
                keep.append((cur, a))
            cur = b
        if hi - cur >= 0.05:
            keep.append((cur, hi))
        if not keep:
            if len(self.clusters) > 1:
                self.delete_cluster(ci)
            return 0
        pieces = []
        for k, (a, b) in enumerate(keep):
            p = copy.deepcopy(c)
            p.id = c.id if k == 0 else self.new_id()
            p.take.in_s, p.length = a, b - a
            if len(keep) > 1:
                p.audio.fade_in = max(p.audio.fade_in, 0.03) if k > 0 else p.audio.fade_in
                p.audio.fade_out = max(p.audio.fade_out, 0.03) if k < len(keep) - 1 else p.audio.fade_out
            if k > 0:
                p.transition = dict(type="cut", dur=0.5)
            pieces.append(p)
        self.clusters[ci:ci + 1] = pieces
        self.retime()
        return len(pieces)

    # ------------------------------------------------------------- branches
    def slice(self, t0, t1):
        """Copy of the clusters (trimmed) that fall inside [t0, t1) on the timeline."""
        import copy
        out = []
        for c in self.clusters:
            a, b = max(t0, c.start), min(t1, c.end)
            if b - a < MIN_LEN:
                continue
            p = copy.deepcopy(c)
            p.take.in_s += a - c.start
            p.length = b - a
            out.append(p)
        return out

    def splice(self, t0, t1, pieces):
        """Replace the part of the timeline [t0, t1) by `pieces` (the 'winning cuts' of another branch); ripple the rest."""
        import copy
        head, tail = [], []
        for c in self.clusters:
            if c.end <= t0 + 1e-6:
                head.append(c)
            elif c.start >= t1 - 1e-6:
                tail.append(c)
            else:
                if c.start < t0 - 1e-6:                                    # keep the part before t0
                    h = copy.deepcopy(c)
                    h.length = t0 - c.start
                    head.append(h)
                if c.end > t1 + 1e-6:                                      # keep the part after t1
                    t = copy.deepcopy(c)
                    t.take.in_s += t1 - c.start
                    t.length = c.end - t1
                    t.id = self.new_id()
                    tail.append(t)
        for p in pieces:
            p.id = self.new_id()
        self.clusters = head + [copy.deepcopy(p) for p in pieces] + tail
        self.retime()
