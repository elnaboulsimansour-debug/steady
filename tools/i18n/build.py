"""Build steady/locales/{ar,fr,es}.json from source.json (English strings) + tr_*.py (index -> (ar, fr, es)).

Run:  python tools/i18n/build.py
Names that stay as they are (fonts, brands, file formats, language self-names) simply have no entry.
"""
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "steady", "locales")
LANGS = ("ar", "fr", "es")
# strings changed in the source after the harvest: new English -> index of the translation to reuse
ALIASES = {
    "Appearance (dark/ember), simple or pro interface, performance profile, preview quality, encoder, "
    "export quality, tracking precision, AI device and more.": 803,
    "Keep the selected mask highlighted while you work (M).": 682,
}


def main():
    src = json.load(open(os.path.join(HERE, "source.json"), encoding="utf-8"))
    tr = {}
    for f in sorted(os.listdir(HERE)):
        if re.match(r"tr_\d+\.py$", f):
            spec = importlib.util.spec_from_file_location(f[:-3], os.path.join(HERE, f))
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            dup = set(tr) & set(m.T)
            assert not dup, f"duplicate indices in {f}: {sorted(dup)[:5]}"
            tr.update(m.T)
    spec = importlib.util.spec_from_file_location("tr_extra", os.path.join(HERE, "tr_extra.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    extra = dict(m.S)
    spec = importlib.util.spec_from_file_location("tr_v6", os.path.join(HERE, "tr_v6.py"))
    m6 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m6)
    extra.update(m6.S)
    bad = []
    for i, v in tr.items():
        assert 0 <= i < len(src), i
        assert len(v) == 3, i
        n = src[i].count("{}")
        for lang, s in zip(LANGS, v):
            if s.count("{}") != n:
                bad.append((i, lang, src[i], s))
    for b in bad:
        print("placeholder mismatch:", b)
    if bad:
        sys.exit(1)
    os.makedirs(OUT, exist_ok=True)
    for k, lang in enumerate(LANGS):
        table = {src[i].replace("\\n", "\n"): v[k] for i, v in sorted(tr.items())}
        for eng, v in extra.items():
            table[eng] = v[k]
        for eng, i in ALIASES.items():
            if i in tr:
                table[eng] = tr[i][k]
        with open(os.path.join(OUT, lang + ".json"), "w", encoding="utf-8") as f:
            json.dump(table, f, ensure_ascii=False, indent=1, sort_keys=True)
        print(lang, len(table), "strings")
    missing = [i for i in range(len(src)) if i not in tr]
    print("untranslated (kept in English):", len(missing))
    for i in missing:
        print("  ", i, repr(src[i])[:70])


if __name__ == "__main__":
    main()
