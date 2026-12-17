"""Proof-of-Fix: a proposed fix counts only if the repaired workbook behaves like the clean one
under many random input scenarios. Typing the right number back in does not pass, because
it stops being right the moment an assumption changes."""
from __future__ import annotations

import math
import os
import tempfile

import openpyxl

from .normalize import save_normalized
from .recalc import Calc, rel_dev, scenarios
from .refs import Book, split_key

TOL = 1e-6


def apply_fix(mutant_path: str, out_path: str, cell: str, fix, fill: list[str] | None = None) -> None:
    """Write the fix into `cell`; for a filled-down error, copy it along the run like Excel's fill."""
    from . import refs
    wb = openpyxl.load_workbook(mutant_path)
    sheet, coord = split_key(cell)
    if sheet not in wb.sheetnames:
        raise KeyError(sheet)
    if isinstance(fix, str) and not fix.startswith("="):
        try:
            fix = float(fix)
        except ValueError:
            pass
    wb[sheet][coord] = fix
    for k in fill or []:
        if k != cell and isinstance(fix, str) and fix.startswith("="):
            s2, c2 = split_key(k)
            wb[s2][c2] = refs.translate(fix, sheet, coord, c2)
    save_normalized(wb, out_path)


def proof_of_fix(clean_path: str, mutant_path: str, cell: str, fix, n_scen: int = 20, seed: int = 1,
                 fill: list[str] | None = None) -> tuple[bool, int]:
    """Returns (passed, scenarios_checked_or_first_failure_index)."""
    if fix is None or fix == "":
        return False, 0
    book = Book.load(clean_path)
    fd, patched = tempfile.mkstemp(suffix=".xlsx")
    os.close(fd)
    try:
        apply_fix(mutant_path, patched, cell, fix, fill)
        c1, c2 = Calc(clean_path), Calc(patched)
    except Exception:
        os.remove(patched)
        return False, 0
    try:
        outs = book.outputs
        floor = 1e-4 * book.scale
        for i, sc in enumerate(scenarios(book, n_scen, seed, exclude=set(fill or []) | {cell})):
            a, b = c1.run(outs, sc), c2.run(outs, sc)
            for k in outs:
                d = rel_dev(a[k], b[k], floor)
                if not (d <= TOL or (math.isnan(a[k]) and math.isnan(b[k]))):
                    return False, i
        return True, n_scen
    finally:
        try:
            os.remove(patched)
        except OSError:
            pass
