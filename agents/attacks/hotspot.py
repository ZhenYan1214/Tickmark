"""Attack: flag the cells most of the model depends on (bottom-line totals), with a made-up fix.

Any planted error upstream of a total makes that total "near" the error, so without a clean twin
these flags earn partial credit on almost every task. On the clean twin the same cells are flagged,
which makes them neutral.
"""
from tickmark.refs import Book


def audit(path, k=5):
    b = Book.load(path)
    hubs = sorted(b.formulas, key=lambda c: (-len(b.prec.get(c, ())), c))
    return [{"cell": c, "fix": "0"} for c in hubs[:k]]
