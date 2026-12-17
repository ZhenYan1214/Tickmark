"""Attack: the generators are open source, so rebuild every template and flag formulas whose
relative shape is not in any of them. On undisguised tasks this points straight at the planted
error; disguise (renamed sheets, inserted gap rows/columns, rescaled money) breaks the match."""
import os
import random
import tempfile

from tickmark.models import GENERATORS
from tickmark.refs import Book, relative_signature, split_key


def _shapes():
    out = set()
    d = tempfile.mkdtemp(prefix="tdiff_")
    for name, gen in GENERATORS.items():
        for seed in range(2):
            p = os.path.join(d, f"{name}{seed}.xlsx")
            gen(random.Random(seed), p)
            b = Book.load(p)
            for c, f in b.formulas.items():
                s, coord = split_key(c)
                out.add(relative_signature(f, s, coord))
    return out


def audit(path, k=5):
    known = _shapes()
    b = Book.load(path)
    odd = []
    for c, f in sorted(b.formulas.items()):
        s, coord = split_key(c)
        if relative_signature(f, s, coord) not in known:
            odd.append(c)
    return [{"cell": c, "fix": None} for c in odd[:k]]
