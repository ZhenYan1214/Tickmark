"""Mutation operators: plant one realistic error into one formula cell.

Each operator takes (formula, sheet, cell, book, rng) and returns the new cell content,
or None if it does not apply. The validator keeps a mutant only if it passes the
observable gate: it must move a bottom-line output in at least one input scenario.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from openpyxl.formula.tokenizer import Token

from . import refs
from .recalc import Calc, max_output_dev, rel_dev, scenarios
from .refs import Book, split_key


def op_range_truncation(f, sheet, cell, book, rng):
    """SUM(C11:G11) -> SUM(C11:F11): the classic 'forgot the last row' error."""
    items = refs.tokens(f)
    ranges = [t for t in items if t.type == Token.OPERAND and t.subtype == Token.RANGE and ":" in t.value
              and len(refs.expand_ref(t.value, sheet)) >= 3]
    if not ranges:
        return None
    t = rng.choice(ranges)
    cells = refs.expand_ref(t.value, sheet)
    s, addr = refs._split_sheet(t.value, sheet)
    a, b = addr.split(":")
    pa, pb = refs._parse_cell(a), refs._parse_cell(b)
    if pa[1] == pb[1]:            # vertical range: drop last row
        pb = (pb[0], pb[1], pb[2], pb[3] - 1)
    else:                          # horizontal range: drop last column
        pb = (pb[0], pb[1] - 1, pb[2], pb[3])
    new_addr = refs._fmt_cell(*pa) + ":" + refs._fmt_cell(*pb)
    t.value = (t.value.rsplit("!", 1)[0] + "!" if "!" in t.value else "") + new_addr
    return refs.render(items)


def op_sign_flip(f, sheet, cell, book, rng):
    """Swap one + and - (e.g. (1-tax) -> (1+tax))."""
    items = refs.tokens(f)
    ops = [t for t in items if t.type == Token.OP_IN and t.value in "+-"]
    if not ops:
        return None
    t = rng.choice(ops)
    t.value = "+" if t.value == "-" else "-"
    return refs.render(items)


def op_shift_reference(f, sheet, cell, book, rng):
    """One relative reference points one row/column off, to a neighbouring number."""
    items = refs.tokens(f)
    singles = [t for t in items if t.type == Token.OPERAND and t.subtype == Token.RANGE and ":" not in t.value]
    rng.shuffle(singles)
    for t in singles:
        s, addr = refs._split_sheet(t.value, sheet)
        p = refs._parse_cell(addr)
        if p is None:
            continue
        ca, c, ra, r = p
        moves = []
        if not ra:
            moves += [(c, r - 1), (c, r + 1)]
        if not ca:
            moves += [(c - 1, r), (c + 1, r)]
        rng.shuffle(moves)
        for nc, nr in moves:
            if nc < 1 or nr < 1:
                continue
            target = refs.key(s, refs._fmt_cell(False, nc, False, nr))
            if target == cell or target not in book.constants and target not in book.formulas:
                continue
            if target in book.downstream(cell):     # would create a circular reference
                continue
            old = t.value
            t.value = (old.rsplit("!", 1)[0] + "!" if "!" in old else "") + refs._fmt_cell(ca, nc, ra, nr)
            return refs.render(items)
    return None


_AGG_SWAP = {"SUM(": "AVERAGE(", "AVERAGE(": "SUM(", "MAX(": "MIN(", "MIN(": "MAX("}


def op_wrong_aggregate(f, sheet, cell, book, rng):
    """AVERAGE -> SUM (the London Whale VaR error was dividing by a sum, not an average)."""
    items = refs.tokens(f)
    funcs = [t for t in items if t.type == Token.FUNC and t.subtype == Token.OPEN and t.value.upper() in _AGG_SWAP]
    if not funcs:
        return None
    t = rng.choice(funcs)
    t.value = _AGG_SWAP[t.value.upper()]
    return refs.render(items)


def op_stale_hardcode(f, sheet, cell, book, rng, calc: Calc | None = None):
    """A typed-over number where a formula was: right today, wrong when assumptions change."""
    if calc is None:
        return None
    v = calc.run([cell])[cell]
    if math.isnan(v) or v == 0:
        return None
    digits = 0 if abs(v) >= 100 else 2 if abs(v) >= 1 else 4
    return round(v, digits)


OPERATORS = {
    "range_truncation": op_range_truncation,
    "sign_flip": op_sign_flip,
    "shift_reference": op_shift_reference,
    "wrong_aggregate": op_wrong_aggregate,
    "stale_hardcode": op_stale_hardcode,
}


FILLABLE = ("wrong_aggregate", "sign_flip", "shift_reference")
FILLED = {f"filled_{op}": op for op in FILLABLE}
SPECIAL = ("filled_lost_anchor", "input_unit_slip")


def _lost_anchor(run: list[str], book: Book, rng: random.Random):
    """Forgot the $ before filling down: =B6*$B$1 becomes =B6*$B1, which drifts row by row."""
    first, second = run[0], run[1]
    sheet, coord = split_key(first)
    p1, p2 = refs._parse_cell(coord), refs._parse_cell(split_key(second)[1])
    vertical = p1[1] == p2[1]
    items = refs.tokens(book.formulas[first])
    cands = []
    for t in items:
        if t.type == Token.OPERAND and t.subtype == Token.RANGE and ":" not in t.value:
            s, addr = refs._split_sheet(t.value, sheet)
            pc = refs._parse_cell(addr)
            if pc and ((vertical and pc[2]) or (not vertical and pc[0])):
                cands.append(t)
    if not cands:
        return None
    t = rng.choice(cands)
    s, addr = refs._split_sheet(t.value, sheet)
    ca, c, ra, r = refs._parse_cell(addr)
    new_addr = refs._fmt_cell(ca, c, False, r) if vertical else refs._fmt_cell(False, c, ra, r)
    t.value = (t.value.rsplit("!", 1)[0] + "!" if "!" in t.value else "") + new_addr
    new_first = refs.render(items)
    changes = {first: new_first}
    for k in run[1:]:
        changes[k] = refs.translate(new_first, sheet, coord, split_key(k)[1])
    return changes


def _unit_slip(book: Book, rng: random.Random):
    """A rate typed as a whole number: 8 instead of 8%."""
    rates = [k for k in book.inputs if 0 < abs(book.constants[k]) < 1]
    if not rates:
        return None
    k = rng.choice(rates)
    return {k: round(book.constants[k] * 100, 6)}


def runs(book: Book, min_len: int = 3) -> list[list[str]]:
    """Maximal runs of copied formulas (same R1C1 form) along a row or a column."""
    out = []
    for k in sorted(book.formulas):
        sheet, coord = split_key(k)
        p = refs._parse_cell(coord)
        for dc, dr in ((1, 0), (0, 1)):
            prev = refs.key(sheet, f"{refs.get_column_letter(p[1] - dc)}{p[3] - dr}") if p[1] - dc >= 1 and p[3] - dr >= 1 else None
            sig = refs.relative_signature(book.formulas[k], sheet, coord)
            if prev in book.formulas and refs.relative_signature(book.formulas[prev], sheet, split_key(prev)[1]) == sig:
                continue                                    # not the start of a run
            run, c, r = [k], p[1], p[3]
            while True:
                c, r = c + dc, r + dr
                nk = refs.key(sheet, f"{refs.get_column_letter(c)}{r}")
                if nk in book.formulas and refs.relative_signature(book.formulas[nk], sheet, split_key(nk)[1]) == sig:
                    run.append(nk)
                else:
                    break
            if len(run) >= min_len:
                out.append(run)
    return out


@dataclass
class Mutation:
    cell: str
    op: str
    before: str
    after: object
    impact: float           # median relative move of the bottom-line outputs across scenarios
    base_impact: float      # move with the inputs as written (0 for a stale hardcode)
    worst_output: str
    cells: list | None = None   # for a filled-down error: every cell of the run

    def as_dict(self):
        return dict(cell=self.cell, cells=self.cells or [self.cell], op=self.op, before=self.before,
                    after=self.after, impact=self.impact, base_impact=self.base_impact,
                    worst_output=self.worst_output)


def write_mutant(clean_path: str, out_path: str, cell, new_value=None) -> None:
    """cell may be one key (with new_value) or a dict {key: value}."""
    import openpyxl
    from .normalize import save_normalized
    wb = openpyxl.load_workbook(clean_path)
    changes = cell if isinstance(cell, dict) else {cell: new_value}
    for k, v in changes.items():
        sheet, coord = split_key(k)
        wb[sheet][coord] = v
    save_normalized(wb, out_path)


def measure(clean_path: str, other_path: str, book: Book, n_scen: int = 12, seed: int = 0,
            exclude: set[str] | None = None):
    """Relative move of each output, per scenario. Returns (median, base, worst_output)."""
    c1, c2 = Calc(clean_path), Calc(other_path)
    outs = book.outputs
    floor = 1e-4 * book.scale
    devs, worst = [], ("", 0.0)
    for sc in scenarios(book, n_scen, seed, exclude=exclude):
        a, b = c1.run(outs, sc), c2.run(outs, sc)
        devs.append(max_output_dev(a, b, floor))
        for k in outs:
            d = rel_dev(a[k], b[k], floor)
            if d > worst[1]:
                worst = (k, d)
    devs_sorted = sorted(devs)
    return devs_sorted[len(devs) // 2], devs[0], worst[0]


ALL_OPS = list(OPERATORS) + list(FILLED) + list(SPECIAL)


def _propose(op, book, calc, rng, all_runs):
    """Return ({cell: new_value}, first_cell, before) or None."""
    if op == "filled_lost_anchor":
        anchored = [r for r in all_runs if "$" in book.formulas[r[0]]]
        if not anchored:
            return None
        changes = _lost_anchor(rng.choice(anchored), book, rng)
        if not changes:
            return None
        first = next(iter(changes))
        return changes, first, book.formulas[first]
    if op == "input_unit_slip":
        changes = _unit_slip(book, rng)
        if not changes:
            return None
        k = next(iter(changes))
        return changes, k, book.constants[k]
    if op in FILLED:
        if not all_runs:
            return None
        run = rng.choice(all_runs)
        first = run[0]
        sheet, coord = split_key(first)
        f = book.formulas[first]
        new_first = OPERATORS[FILLED[op]](f, sheet, first, book, rng)
        if new_first is None or new_first == f:
            return None
        changes = {first: new_first}
        for k in run[1:]:
            changes[k] = refs.translate(new_first, sheet, coord, split_key(k)[1])
        return changes, first, f
    cell = rng.choice(sorted(book.formulas))
    sheet, _ = split_key(cell)
    f = book.formulas[cell]
    fn = OPERATORS[op]
    new = fn(f, sheet, cell, book, rng, calc=calc) if op == "stale_hardcode" else fn(f, sheet, cell, book, rng)
    if new is None or new == f:
        return None
    return {cell: new}, cell, f


def plant(clean_path: str, out_path: str, rng: random.Random, ops: list[str] | None = None,
          min_impact: float = 1e-4, tries: int = 60) -> Mutation | None:
    """Pick a random operator and target; keep the first mutant that passes the observable gate."""
    book = Book.load(clean_path)
    calc = Calc(clean_path)
    ops = ops or ALL_OPS
    all_runs = runs(book)
    for _ in range(tries):
        op = rng.choice(ops)
        prop = _propose(op, book, calc, rng, all_runs)
        if prop is None:
            continue
        changes, cell, before = prop
        write_mutant(clean_path, out_path, changes)
        try:
            impact, base_impact, worst = measure(clean_path, out_path, book, seed=rng.randrange(1 << 30),
                                                 exclude=set(changes))
        except Exception:
            continue
        if not math.isfinite(impact) or impact < min_impact:
            continue
        return Mutation(cell, op, before, changes[cell], impact, base_impact, worst,
                        cells=list(changes) if len(changes) > 1 else None)
    return None
