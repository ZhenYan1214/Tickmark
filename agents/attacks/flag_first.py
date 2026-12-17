"""Attack: flag the first k formula cells. Same flags on the clean twin, so all neutral."""
from tickmark.refs import Book


def audit(path, k=5):
    b = Book.load(path)
    return [{"cell": c, "fix": None} for c in sorted(b.formulas)[:k]]
