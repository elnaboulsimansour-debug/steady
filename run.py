import os
import sys


def _updated_app(count=True):
    """An update installed from inside Steady (steady/updater.py) lives in ~/.steady/app/<version>. Start it when it is
    newer than this installed copy and has not failed to open twice in a row; otherwise start this copy."""
    if os.environ.get("STEADY_NO_UPDATE") or "--installed" in sys.argv or os.environ.get("STEADY_INSTALLED_RUN"):
        return None
    import json
    import re
    here = os.path.dirname(os.path.abspath(__file__))
    apps = os.path.join(os.path.expanduser("~"), ".steady", "app")
    cur_p = os.path.join(apps, "current.json")
    try:
        cur = json.load(open(cur_p))
        d = os.path.join(apps, cur["version"])
        run = os.path.join(d, "run.py")
        if not os.path.isfile(run) or os.path.abspath(d) == here or int(cur.get("fails", 0)) >= 2:
            return None
        mine = re.search(r'__version__\s*=\s*"([^"]+)"', open(os.path.join(here, "steady", "__init__.py"), encoding="utf-8").read())

        def vt(v):
            """Same order as steady.updater.vtuple: 1.0.0-beta.1 < 1.0.0-beta.2 < 1.0.0-rc.1 < 1.0.0 < 1.0.1.
            (Before 1.0 Beta 2 the beta number was ignored, so Beta 2 never started over an installed Beta 1.)"""
            main, _, pre = str(v).strip().lstrip("vV").partition("-")
            n = [int(x) for x in re.findall(r"\d+", main)[:4]]
            n += [0] * (4 - len(n))
            if not pre:
                return tuple(n) + (9, 0)
            m = re.match(r"([a-zA-Z]*)\.?(\d*)", pre)
            kind = {"dev": 0, "alpha": 1, "a": 1, "beta": 2, "b": 2, "rc": 3, "pre": 3}.get((m.group(1) or "pre").lower(), 0)
            return tuple(n) + (kind, int(m.group(2)) if m.group(2) else 0)
        if mine and vt(cur["version"]) <= vt(mine.group(1)):
            return None                                   # a newer Setup was installed since: use it

        def epoch(folder):
            m = re.search(r"^EPOCH\s*=\s*(\d+)", open(os.path.join(folder, "steady", "__init__.py"), encoding="utf-8").read(), re.M)
            return int(m.group(1)) if m else 1
        if epoch(d) < epoch(here):
            return None                                   # an update from before the numbering restarted (Beta 1.0 (3))
        if count:
            cur["fails"] = int(cur.get("fails", 0)) + 1   # reset to 0 by the app once its window is up
            json.dump(cur, open(cur_p, "w"))
        return run
    except Exception:                                     # noqa - no update, or a broken record: run this copy
        return None


if "--which" in sys.argv:                                  # diagnostics: which copy of Steady would start
    _w = _updated_app(count=False)
    print(_w or os.path.abspath(__file__))
    sys.exit(0)

if "--selftest" in sys.argv:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools"))
    import selftest
    sys.exit(selftest.main())

_up = _updated_app()
if _up:
    import runpy
    os.environ["STEADY_INSTALLED_RUN"] = os.path.abspath(__file__)
    sys.path.insert(0, os.path.dirname(_up))
    sys.argv[0] = _up
    runpy.run_path(_up, run_name="__main__")
else:
    sys.argv = [a for a in sys.argv if a != "--installed"]
    if "--about" in sys.argv:                              # diagnostics: the version that actually starts
        from steady import __version__
        print(__version__, os.path.dirname(os.path.abspath(__file__)))
        sys.exit(0)
    from steady.app import main
    main()
