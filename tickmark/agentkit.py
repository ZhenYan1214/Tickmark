"""Starter kit every miner's agent can import (it ships with the validator's sandbox).

compact_view(path)  a token-cheap text view of a workbook: copied-formula runs collapse to
                    one line in R1C1 form, data columns to a summary. A whole column written
                    wrong (the London Whale) becomes one visible line instead of 30 lookalikes.
cell_dump(path)     every non-empty cell as "cell | label | content | value", in sheet order.
run_of(book, cell)  the run of copied formulas a cell belongs to.
self_check(...)     apply each candidate fix (filled down its run); drop fixes that do not
                    recalculate or break the model; measure how far each moves the outputs.
"""
from __future__ import annotations

import math
import os
import re
import tempfile

from . import refs
from .fixcheck import apply_fix
from .recalc import Calc, rel_dev
from .refs import Book


def _runs(book: Book):
    from .mutate import runs
    return runs(book)


def run_of(book: Book, cell: str, all_runs=None) -> list[str] | None:
    for r in all_runs if all_runs is not None else _runs(book):
        if cell in r:
            return r
    return None


def _row_col(k: str):
    _, coord = refs.split_key(k)
    p = refs._parse_cell(coord)
    return p[3], p[1]


def _fmt(v) -> str:
    return f"{v:.6g}" if isinstance(v, float) else str(v)


def compact_view(path: str, max_lines: int = 400) -> str:
    book = Book.load(path)
    vals = Calc(path).run(sorted(book.formulas))
    all_runs = _runs(book)
    in_run = {}
    for r in all_runs:
        for k in r:
            in_run.setdefault(k, r)
    lines = []
    for s in book.sheets:
        keys = sorted((k for k in list(book.formulas) + list(book.constants) if k.startswith(s + "!")),
                      key=lambda k: _row_col(k))
        done = set()
        for k in keys:
            if k in done:
                continue
            if k in in_run and in_run[k][0] == k:
                r = in_run[k]
                done.update(r)
                sig = refs.relative_signature(book.formulas[k], s, refs.split_key(k)[1])
                sample = ", ".join(_fmt(vals.get(x)) for x in r[:3])
                lines.append(f"{k}..{refs.split_key(r[-1])[1]} | {book.label_for(k)} | COPIED x{len(r)}: "
                             f"{book.formulas[k]}  (R1C1 {sig}) | {sample}, ...")
            elif k in in_run:
                continue
            elif k in book.formulas:
                lines.append(f"{k} | {book.label_for(k)} | {book.formulas[k]} | {_fmt(vals.get(k))}")
            else:
                # Collapse a block of numbers under one label into one line: a data column under
                # a header, or a row of constants (months, headcount). Inputs that each carry
                # their own label stay one per line: the label is what an auditor needs.
                row, col = _row_col(k)
                lbl = book.label_for(k)
                block = [k]
                for dr, dc in ((1, 0), (0, 1)):
                    block = [k]
                    while True:
                        nxt = refs.key(s, f"{refs.get_column_letter(col + dc * len(block))}{row + dr * len(block)}")
                        if nxt in book.constants and nxt not in book.formulas and nxt not in done \
                                and book.label_for(nxt) == lbl:
                            block.append(nxt)
                        else:
                            break
                    if len(block) >= 4:
                        break
                if len(block) >= 4:
                    done.update(block)
                    nums = [book.constants[b] for b in block if isinstance(book.constants[b], (int, float))]
                    lines.append(f"{k}..{refs.split_key(block[-1])[1]} | {book.label_for(k)} | DATA n={len(block)} "
                                 f"min={_fmt(float(min(nums)))} max={_fmt(float(max(nums)))} first={_fmt(nums[0])}"
                                 if nums else f"{k}.. | DATA")
                else:
                    lines.append(f"{k} | {book.label_for(k)} | {book.constants[k]} | input")
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... {len(lines) - max_lines} more lines cut"]
    return "\n".join(lines)


def cell_dump(path: str, max_cells: int = 600) -> str:
    """Every non-empty cell, one per line: cell | label | content | computed value."""
    b = Book.load(path)
    try:
        vals = Calc(path).run(sorted(b.formulas))
    except Exception:
        vals = {}
    lines = []
    for s in b.sheets:
        cells = sorted((k for k in list(b.formulas) + list(b.constants) if k.startswith(s + "!")),
                       key=lambda k: (int(re.sub(r"\D", "", k.split("!")[1]) or 0), k))
        for k in cells:
            content = b.formulas.get(k, b.constants.get(k))
            lines.append(f"{k} | {b.label_for(k)} | {content} | {_fmt(vals.get(k, b.constants.get(k)))}")
    return "\n".join(lines[:max_cells])


def self_check(path: str, candidates: list[dict], n_scen: int = 0) -> list[dict]:
    """Keep candidates whose fix (filled down its run) recalculates and moves an output.
    Each kept item gains 'effect' (largest relative move of an output) and 'fill'."""
    book = Book.load(path)
    outs = book.outputs
    try:
        base = Calc(path).run(outs)
    except Exception:
        base = {}
    if not any(math.isfinite(v) for v in base.values()):
        # Real workbooks often use functions the recalc engine lacks: then we cannot verify,
        # so keep every candidate rather than throw away good findings.
        return [{**c, "effect": 0.0} for c in candidates if c.get("cell")]
    floor = 1e-4 * book.scale
    all_runs = _runs(book)
    kept, seen = [], set()
    for c in candidates:
        cell, fix = c.get("cell"), c.get("fix")
        if not cell or cell in seen or cell not in book.formulas and cell not in book.constants:
            continue
        seen.add(cell)
        if fix in (None, ""):
            kept.append({**c, "effect": 0.0})
            continue
        run = run_of(book, cell, all_runs) if isinstance(fix, str) and str(fix).startswith("=") else None
        fd, tmp = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        try:
            apply_fix(path, tmp, cell, fix, run)
            after = Calc(tmp).run(outs)
        except Exception:
            continue                                  # the fix itself does not parse or recalc
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if not any(math.isfinite(v) for v in after.values()):
            continue                                  # the fix breaks the model
        devs = [rel_dev(base[k], after[k], floor) for k in outs
                if math.isfinite(base[k]) and math.isfinite(after[k])]
        effect = max(devs, default=float("nan"))
        # A fix that moves nothing today may still be right: a range that skips cells that are
        # empty now is a latent error. Keep it, marked, and let the caller rank it lower.
        latent = math.isfinite(effect) and effect < 1e-6
        effect = effect if math.isfinite(effect) and not latent else 0.0
        kept.append({**c, "effect": effect, "fill": run, "latent": latent})
    return kept


def parse_cell(text: str, sheets: list[str]) -> str | None:
    """Accept 'Sheet!A1', "'My Sheet'!$A$1", or a range 'Sheet!A1..A9' (first cell)."""
    if not text:
        return None
    m = re.match(r"^'?(.+?)'?!\$?([A-Z]{1,3})\$?(\d+)", str(text).strip())
    if not m:
        return None
    sheet = next((s for s in sheets if s.lower() == m.group(1).lower()), None)
    return refs.key(sheet, f"{m.group(2)}{m.group(3)}") if sheet else None
