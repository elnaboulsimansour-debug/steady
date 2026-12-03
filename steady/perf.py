"""Performance profiles. ECO mode makes Steady run well on weak laptops:
smaller preview, capped preview frame rate, fewer analysis pixels, fewer
threads, no springs / glass / intro, and the pacing strip computes lazily."""
import os

_PROFILES = {
    "quality": dict(preview_cap=1280, fps_cap=60, analysis_w=960, threads=0,   # 0 = library default
                    springs=True, intro=True, pacing_live=True, scene_fx=True),
    "balanced": dict(preview_cap=960, fps_cap=30, analysis_w=720, threads=0,
                     springs=True, intro=True, pacing_live=True, scene_fx=True),
    "eco": dict(preview_cap=640, fps_cap=24, analysis_w=540, threads=2,
                springs=False, intro=False, pacing_live=False, scene_fx=False),
}
_active = dict(_PROFILES["balanced"], name="balanced", auto=True)


def weak_hardware():
    """True when this machine will struggle: few cores or little RAM."""
    try:
        cores = os.cpu_count() or 4
    except Exception:
        cores = 4
    ram_gb = 16.0
    try:
        if os.name == "nt":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + \
                           [(n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile",
                                                              "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]
            m = MEMORYSTATUSEX(); m.dwLength = ctypes.sizeof(m)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            ram_gb = m.ullTotalPhys / 2 ** 30
        else:
            ram_gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except Exception:
        pass
    return cores <= 4 or ram_gb < 7.5


def resolve(mode):
    """mode: auto | quality | balanced | eco  ->  activates a profile and returns it."""
    auto = mode == "auto"
    name = ("eco" if weak_hardware() else "balanced") if auto else mode
    if name not in _PROFILES:
        name = "balanced"
    global _active
    _active = dict(_PROFILES[name], name=name, auto=auto)
    try:
        import cv2
        if _active["threads"]:
            cv2.setNumThreads(_active["threads"])
    except Exception:
        pass
    return _active


def profile():
    return _active


def eco():
    return _active["name"] == "eco"
