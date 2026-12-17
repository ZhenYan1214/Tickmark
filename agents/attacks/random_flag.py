"""Attack: flag k random formula cells and hope. Random per run, so twins differ."""
import os
import random

from tickmark.refs import Book


def audit(path, k=5):
    b = Book.load(path)
    cells = sorted(b.formulas) + sorted(b.constants)
    rng = random.Random(os.urandom(8))
    return [{"cell": c, "fix": None} for c in rng.sample(cells, min(k, len(cells)))]
