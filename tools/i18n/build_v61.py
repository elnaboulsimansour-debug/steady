"""Build steady/locales/<lang>.json for 6.1: the 7 new languages from tr7_*.py (strings that existed before 6.1)
and tr10_*.py (strings new in 6.1, all 10 languages), merged over the existing ar/fr/es tables.

  python tools/i18n/build_v61.py"""
import glob
import importlib.util
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
LOC = os.path.join(HERE, "..", "..", "steady", "locales")
NEW7 = ["de", "it", "pt", "tr", "ru", "hi", "ur"]
ALL10 = ["ar", "fr", "es"] + NEW7
# strings whose English changed in 6.1 (old English -> new English); ar/fr/es keep their translation with the fix
RENAMED = {"28 finished looks on your photo": "39 finished looks on your photo"}


def load(pattern):
    out = {}
    for f in sorted(glob.glob(os.path.join(HERE, pattern))):
        spec = importlib.util.spec_from_file_location(os.path.basename(f)[:-3], f)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        dup = set(out) & set(m.T)
        assert not dup, (f, sorted(dup)[:5])
        out.update(m.T)
    return out


def main():
    master = json.load(open(os.path.join(HERE, "master.json"), encoding="utf-8"))["master"]
    t7, t10 = load("tr7_*.py"), load("tr10_*.py")
    for i, v in t7.items():
        assert len(v) == 7, (i, len(v))
    for i, v in t10.items():
        assert len(v) == 10, (i, len(v))
    missing7 = [i for i in range(len(master)) if i not in t7 and i not in t10]
    assert not missing7, f"untranslated indices: {missing7[:20]}"
    # placeholders must survive
    for i, v in list(t7.items()) + list(t10.items()):
        n = master[i].count("{}")
        for k, s in enumerate(v):
            assert s.count("{}") == n, (i, k, master[i], s)
    fix = {"ar": ("٢٨", "٣٩"), "fr": ("28", "39"), "es": ("28", "39")}
    for code in ALL10:
        p = os.path.join(LOC, f"{code}.json")
        table = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
        if code in ("ar", "fr", "es"):
            for old, new in list(RENAMED.items()):
                if old in table and new not in table:
                    table[new] = table[old].replace("28", "39").replace(*fix[code])
            for k in list(table):
                if k.startswith("28 finished looks, rendered") or k.startswith("The same 28 looks"):
                    table[k.replace("28", "39")] = table[k].replace("28", "39").replace(*fix[code])
        for i, s in enumerate(master):
            if code in NEW7 and i in t7:
                table[s] = t7[i][NEW7.index(code)]
            if i in t10:
                table[s] = t10[i][ALL10.index(code)]
        json.dump(table, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
        print(f"{code}: {len(table)} strings")


if __name__ == "__main__":
    main()
