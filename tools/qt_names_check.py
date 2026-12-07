"""Find Qt names that do not exist in PySide6 (the kind of mistake that crashed the Audio studio in Beta 1.0 (2):
`e.StandardKey.Undo` on a key event). Python only finds these when the line runs, so a rarely used handler can
ship broken. Run: python tools/qt_names_check.py [files...]   -> prints suspects, exits 1 if any."""
import ast
import glob
import os
import sys

import PySide6.QtCore as C
import PySide6.QtGui as G
import PySide6.QtWidgets as W

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVENT_ATTRS = set()
for m in (C, G, W):
    for n in dir(m):
        if n.endswith("Event"):
            EVENT_ATTRS |= set(dir(getattr(m, n)))
CLASSES = {n: getattr(m, n) for m in (C, G, W) for n in dir(m) if n.startswith("Q") or n == "Qt"}


def scan(path):
    bad = []
    try:
        tree = ast.parse(open(path, encoding="utf-8").read())
    except (SyntaxError, UnicodeDecodeError):
        return bad
    for fn in ast.walk(tree):                                      # attributes of the event in event handlers
        if isinstance(fn, ast.FunctionDef) and fn.name.endswith("Event") and len(fn.args.args) > 1:
            ev = fn.args.args[1].arg
            for n in ast.walk(fn):
                if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == ev \
                        and n.attr not in EVENT_ATTRS and not n.attr.startswith("_"):
                    bad.append((n.lineno, f"{ev}.{n.attr} (event in {fn.name})"))
    for n in ast.walk(tree):                                       # Qt.X, QClass.X, QClass.Enum.X
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in CLASSES:
            if not hasattr(CLASSES[n.value.id], n.attr):
                bad.append((n.lineno, f"{n.value.id}.{n.attr}"))
        elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Attribute) and isinstance(n.value.value, ast.Name) \
                and n.value.value.id in CLASSES:
            o = getattr(CLASSES[n.value.value.id], n.value.attr, None)
            if o is not None and isinstance(o, type) and not hasattr(o, n.attr):
                bad.append((n.lineno, f"{n.value.value.id}.{n.value.attr}.{n.attr}"))
    return bad


def main(files):
    files = files or (glob.glob(os.path.join(ROOT, "steady", "*.py")) + glob.glob(os.path.join(ROOT, "*.py")))
    found = 0
    for f in files:
        for line, what in scan(f):
            print(f"{os.path.relpath(f, ROOT)}:{line}: {what}")
            found += 1
    print(f"{found} suspect(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
