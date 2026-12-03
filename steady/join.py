"""Join exported segments with real transitions (FFmpeg xfade + acrossfade). A 'cut' becomes a 1-frame fade (invisible)."""
import os
import shutil
import subprocess

from .core import _enc_args, _NOWIN, detect_encoder, ffmpeg_path

# Steady's transition name -> FFmpeg xfade name (all are built into FFmpeg's xfade filter)
XF = {"cut": "fade", "fade": "fade", "dissolve": "dissolve", "fadeblack": "fadeblack", "fadewhite": "fadewhite",
      "wipeleft": "wipeleft", "wiperight": "wiperight", "wipeup": "wipeup", "wipedown": "wipedown",
      "slideleft": "slideleft", "slideright": "slideright", "slideup": "slideup", "slidedown": "slidedown",
      "circleopen": "circleopen", "circleclose": "circleclose", "radial": "radial", "pixelize": "pixelize",
      "smoothleft": "smoothleft", "smoothright": "smoothright", "smoothup": "smoothup", "smoothdown": "smoothdown",
      "distance": "distance", "diagtl": "diagtl", "diagbr": "diagbr", "hblur": "hblur", "squeezev": "squeezev",
      "zoomin": "zoomin", "fadegrays": "fadegrays", "slideup": "slideup", "slidedown": "slidedown",
      "smoothright": "smoothright", "smoothdown": "smoothdown", "circlecrop": "circlecrop", "rectcrop": "rectcrop",
      "horzopen": "horzopen", "vertopen": "vertopen", "horzclose": "horzclose", "vertclose": "vertclose",
      "hlslice": "hlslice", "vuslice": "vuslice", "hlwind": "hlwind", "hrwind": "hrwind", "squeezeh": "squeezeh",
      "coverleft": "coverleft", "coverright": "coverright", "revealleft": "revealleft", "revealright": "revealright",
      "wipetl": "wipetl", "wipebr": "wipebr", "diagtr": "diagtr", "fadefast": "fadefast", "fadeslow": "fadeslow",
      "wipetr": "wipetr", "wipebl": "wipebl", "diagbl": "diagbl", "hrslice": "hrslice", "vdslice": "vdslice",
      "coverup": "coverup", "coverdown": "coverdown"}


TRANS_TYPES = ["cut", "fade", "dissolve", "wipeleft", "wiperight", "wipeup", "wipedown",
               "slideleft", "slideright", "circleopen", "circleclose", "radial", "pixelize",
               "smoothleft", "smoothup", "fadeblack", "fadewhite", "distance", "diagtl", "hblur",
               "zoomin", "fadegrays", "slideup", "slidedown", "smoothright", "smoothdown", "circlecrop", "rectcrop",
               "horzopen", "vertopen", "horzclose", "vertclose", "hlslice", "vuslice", "hlwind", "hrwind",
               "squeezeh", "squeezev", "coverleft", "coverright", "revealleft", "revealright", "wipetl", "wipebr",
               "diagtr", "fadefast", "fadeslow", "wipetr", "wipebl", "diagbl", "hrslice", "vdslice", "coverup",
               "coverdown"]
TRANS_LABELS = ["Cut", "Fade", "Dissolve", "Wipe left", "Wipe right", "Wipe up", "Wipe down",
                "Slide left", "Slide right", "Circle open", "Circle close", "Radial", "Pixelize",
                "Smooth left", "Smooth up", "Fade to black", "Fade to white", "Distance", "Diagonal", "Blur",
                "Zoom in", "Fade through grey", "Slide up", "Slide down", "Smooth right", "Smooth down", "Iris",
                "Box", "Doors open", "Blinds open", "Doors close", "Blinds close", "Slices left", "Slices up",
                "Wind left", "Wind right", "Squeeze sideways", "Squeeze up", "Cover left", "Cover right",
                "Reveal left", "Reveal right", "Corner wipe", "Corner wipe back", "Diagonal up", "Quick fade",
                "Slow fade", "Corner wipe up", "Corner wipe down", "Diagonal down", "Slices right", "Slices down",
                "Cover up", "Cover down"]


def join(segs, lengths, trans, out, quality=18, encoder="auto", has_audio=False):
    """segs: files; lengths: seconds; trans[k]: dict(type, dur) for the join INTO segs[k+1]. -> final duration."""
    ff = ffmpeg_path()
    if len(segs) == 1:
        shutil.move(segs[0], out)
        return lengths[0]
    cmd = [ff, "-y", "-loglevel", "error"]
    for s in segs:
        cmd += ["-i", s]
    v, a, end, parts = "[0:v]", "[0:a]", lengths[0], []
    for k in range(1, len(segs)):
        t = trans[k - 1] or {}
        typ = t.get("type", "cut")
        d = 0.04 if typ == "cut" else float(min(max(0.1, t.get("dur", 0.5)), 2.0, lengths[k] * 0.9, end * 0.9))
        parts.append(f"{v}[{k}:v]xfade=transition={XF.get(typ, 'fade')}:duration={d:.3f}:offset={max(0.0, end - d):.3f}[v{k}]")
        v = f"[v{k}]"
        if has_audio:
            parts.append(f"{a}[{k}:a]acrossfade=d={d:.3f}:c1=tri:c2=tri[a{k}]")
            a = f"[a{k}]"
        end += lengths[k] - d
    enc = detect_encoder(ff) if encoder == "auto" else encoder
    cmd += ["-filter_complex", ";".join(parts), "-map", v] + (["-map", a] if has_audio else []) + _enc_args(enc, quality) + ["-pix_fmt", "yuv420p"]
    if has_audio:
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    cmd += ["-movflags", "+faststart", out]
    subprocess.run(cmd, check=True, creationflags=_NOWIN)
    return end
