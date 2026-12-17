"""The Linter Floor: a free, rule-based checker modelled on Excel's own error checks.

Miners are paid only for what they find beyond this. If a rule engine can catch an
error, catching it is not intelligence and earns nothing.
"""
from __future__ import annotations

from openpyxl.formula.tokenizer import Token
from openpyxl.utils.cell import get_column_letter

from . import refs
from .refs import Book, split_key


def _neighbour(k: str, dc: int, dr: int) -> str | None:
    s, coord = split_key(k)
    p = refs._parse_cell(coord)
    c, r = p[1] + dc, p[3] + dr
    if c < 1 or r < 1:
        return None
    return refs.key(s, f"{get_column_letter(c)}{r}")


def _sig(book: Book, k: str) -> str | None:
    f = book.formulas.get(k)
    if f is None:
        return None
    s, coord = split_key(k)
    return refs.relative_signature(f, s, coord)


def _translated(book: Book, src: str, dst: str) -> str:
    s, so = split_key(src)
    _, do = split_key(dst)
    return refs.translate(book.formulas[src], s, so, do)


def check(book: Book) -> list[dict]:
    found: dict[str, dict] = {}

    def add(cell, conf, reason, fix=None):
        if cell not in found or found[cell]["confidence"] < conf:
            found[cell] = {"cell": cell, "confidence": conf, "reason": reason, "fix": fix}

    cells = set(book.formulas) | set(book.constants)
    for k in cells:
        for dc, dr in ((1, 0), (0, 1)):
            a, b = _neighbour(k, -dc, -dr), _neighbour(k, dc, dr)
            sa, sb = (_sig(book, a) if a else None), (_sig(book, b) if b else None)
            mine = _sig(book, k)
            # 1. inconsistent with both neighbours, which agree with each other
            if sa and sb and sa == sb and mine != sa:
                kind = "number where the row/column has formulas" if mine is None else "formula inconsistent with neighbours"
                add(k, 0.9, kind, _translated(book, a, k))
            # 2. at the end of a run: inconsistent with the two cells before it
            elif mine and sa and not sb:
                a2 = _neighbour(a, -dc, -dr)
                s2 = _sig(book, a2) if a2 else None
                if s2 and s2 == sa and mine != sa:
                    add(k, 0.6, "formula inconsistent with neighbours", _translated(book, a, k))

    # 3. formula omits adjacent cells (SUM(C1:C4) next to a number in C5)
    for k, f in book.formulas.items():
        s, _ = split_key(k)
        for t in refs.tokens(f):
            if not (t.type == Token.OPERAND and t.subtype == Token.RANGE and ":" in t.value):
                continue
            rs, addr = refs._split_sheet(t.value, s)
            a, b = addr.split(":")
            pa, pb = refs._parse_cell(a), refs._parse_cell(b)
            if pa is None or pb is None:
                continue
            if pa[1] == pb[1]:
                nxt = refs.key(rs, f"{get_column_letter(pb[1])}{pb[3] + 1}")
                new_b = refs._fmt_cell(pb[0], pb[1], pb[2], pb[3] + 1)
            elif pa[3] == pb[3]:
                nxt = refs.key(rs, f"{get_column_letter(pb[1] + 1)}{pb[3]}")
                new_b = refs._fmt_cell(pb[0], pb[1] + 1, pb[2], pb[3])
            else:
                continue
            if nxt != k and (nxt in book.constants or nxt in book.formulas):
                fix = f.replace(t.value, t.value.rsplit(":", 1)[0] + ":" + new_b, 1)
                add(k, 0.8, "formula omits adjacent cells", fix)

    # 4. reference to an empty cell
    for k, ps in book.prec.items():
        for p in ps:
            if p not in book.formulas and p not in book.constants and p not in book.labels:
                add(k, 0.5, f"refers to empty cell {p}")
    return sorted(found.values(), key=lambda d: -d["confidence"])


def audit(path: str, k: int = 5) -> list[dict]:
    return check(Book.load(path))[:k]
