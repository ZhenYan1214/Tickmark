"""Disguise a base workbook before planting errors, so a miner cannot look up the original.

Every transform preserves the model's logic: the disguised workbook computes the same
relationships, it just looks different (sheet names, labels, position, input values).
"""
from __future__ import annotations

import random

import openpyxl
from openpyxl.utils.cell import get_column_letter

from . import refs
from .normalize import save_normalized
from .refs import Book, split_key

SHEET_NAMES = ["Inputs", "Assumptions", "Drivers", "Model", "Calc", "Workings", "Forecast", "Projections",
               "Schedule", "Summary", "Output", "Analysis", "Plan", "Base Case", "FY Model", "Sheet A"]

SYNONYMS = {
    "revenue": ["Revenue", "Sales", "Net revenue", "Turnover", "Total sales"],
    "ebit": ["EBIT", "Operating profit", "Operating income"],
    "tax rate": ["Tax rate", "Effective tax rate", "Tax %"],
    "discount rate": ["Discount rate", "WACC", "Cost of capital"],
    "growth": ["Growth", "Growth rate", "YoY growth", "Annual growth"],
    "interest": ["Interest", "Interest expense", "Finance cost"],
    "principal": ["Principal", "Capital repaid", "Principal repayment"],
    "balance": ["Balance", "Closing balance", "Outstanding"],
    "total": ["Total", "Sum", "Grand total"],
    "cash": ["Cash", "Cash balance", "Closing cash"],
    "volatility": ["Volatility", "Vol", "Std dev of returns"],
    "price": ["Price", "Mark", "Close"],
}


def _pick_label(text: str, rng: random.Random) -> str:
    low = text.strip().lower()
    for k, alts in SYNONYMS.items():
        if low == k or low == alts[0].lower():
            return rng.choice(alts)
    return text


def _scale_value(v: float, money_k: float, rng: random.Random) -> float:
    if float(v).is_integer() and (abs(v) <= 100 or 1900 <= v <= 2100):
        return v                                   # periods, counts, years: keep
    if 0 < abs(v) < 1:
        return round(v * rng.uniform(0.85, 1.15), 4)  # rates: jitter
    return round(v * money_k, 2)                    # money: rescale


def _make_mapper(rename, shift, gaps_r, gaps_c):
    """gaps_r[sheet] = sorted source rows before which one blank row is inserted (same for columns)."""
    def move(s, c, r):
        dr, dc = shift.get(s, (0, 0))
        r2 = r + dr + sum(1 for g in gaps_r.get(s, ()) if r >= g)
        c2 = c + dc + sum(1 for g in gaps_c.get(s, ()) if c >= g)
        return c2, r2

    def fn(s, ca, c, ra, r):
        c2, r2 = move(s, c, r)
        return rename.get(s, s), ca, c2, ra, r2
    return fn, move


def _gaps_keep_logic(book: Book, fn, move, rename) -> bool:
    """A blank row/column is safe only if every copied-formula run stays contiguous and copied
    (same R1C1 form), and no range is split, so the disguise adds no linter tells."""
    from .mutate import runs
    for run in runs(book):
        sigs, pos = set(), []
        for k in run:
            sh, coord = split_key(k)
            _, col, _, row = refs._parse_cell(coord)[0:4]
            c2, r2 = move(sh, col, row)
            pos.append((c2, r2))
            dest = f"{get_column_letter(c2)}{r2}"
            sigs.add(refs.relative_signature(refs.map_refs(book.formulas[k], sh, fn), rename.get(sh, sh), dest))
        if len(sigs) > 1:
            return False
        steps = {(b[0] - a[0], b[1] - a[1]) for a, b in zip(pos, pos[1:])}
        if len(steps) > 1 or steps - {(1, 0), (0, 1)}:
            return False
    for k, f in book.formulas.items():
        sh, _ = split_key(k)
        for t in refs.tokens(f):
            if t.type == "OPERAND" and t.subtype == "RANGE" and ":" in t.value:
                rs, addr = refs._split_sheet(t.value, sh)
                a, b = addr.split(":")[0:2]
                pa, pb = refs._parse_cell(a), refs._parse_cell(b)
                if not pa or not pb:
                    continue
                ma, mb = move(rs, pa[1], pa[3]), move(rs, pb[1], pb[3])
                if (mb[0] - ma[0], mb[1] - ma[1]) != (pb[1] - pa[1], pb[3] - pa[3]):
                    return False                     # a blank line would land inside a range
    return True


def disguise(src: str, dst: str, rng: random.Random, offset: bool = True, gaps: bool = True) -> dict:
    """Write a disguised copy of src to dst. Returns a description of what was changed."""
    book = Book.load(src)
    wb = openpyxl.load_workbook(src)
    names = rng.sample(SHEET_NAMES, len(wb.sheetnames)) if len(wb.sheetnames) <= len(SHEET_NAMES) else wb.sheetnames
    rename = dict(zip(wb.sheetnames, names))
    shift = {s: ((rng.randint(0, 3), rng.randint(0, 2)) if offset else (0, 0)) for s in wb.sheetnames}
    money_k = rng.choice([0.25, 0.4, 0.5, 2, 2.5, 3, 4, 10])

    # Insert blank rows/columns between blocks, so a miner holding a public base model cannot
    # align it cell by cell with the task and diff.
    gaps_r: dict[str, list[int]] = {}
    gaps_c: dict[str, list[int]] = {}
    if gaps:
        for sname in wb.sheetnames:
            ws = wb[sname]
            for axis, store, hi in (("r", gaps_r, ws.max_row), ("c", gaps_c, ws.max_column)):
                cands = list(range(2, hi + 1))
                rng.shuffle(cands)
                want = rng.randint(1, 2)
                for g in cands[:12]:
                    if len(store.get(sname, [])) >= want:
                        break
                    trial = {**store, sname: sorted(store.get(sname, []) + [g])}
                    tr, tc = (trial, gaps_c) if axis == "r" else (gaps_r, trial)
                    f_, m_ = _make_mapper(rename, shift, tr, tc)
                    if _gaps_keep_logic(book, f_, m_, rename):
                        store[sname] = trial[sname]
    fn, move = _make_mapper(rename, shift, gaps_r, gaps_c)

    out = openpyxl.Workbook()
    out.remove(out.active)
    for old in wb.sheetnames:
        src_ws, ws = wb[old], out.create_sheet(rename[old])
        for row in src_ws.iter_rows():
            for c in row:
                v = c.value
                if v is None:
                    continue
                k = refs.key(old, c.coordinate)
                if isinstance(v, str) and v.startswith("="):
                    v = refs.map_refs(v, old, fn)
                elif k in book.inputs and isinstance(v, (int, float)) and not isinstance(v, bool):
                    v = _scale_value(float(v), money_k, rng)
                elif isinstance(v, str):
                    v = _pick_label(v, rng)
                c2, r2 = move(old, c.column, c.row)
                dest = ws.cell(row=r2, column=c2, value=v)
                dest.number_format = c.number_format
        for col, dim in src_ws.column_dimensions.items():
            if dim.width:
                c2, _ = move(old, openpyxl.utils.column_index_from_string(col), 1)
                ws.column_dimensions[get_column_letter(c2)].width = dim.width
    save_normalized(out, dst)
    return {"rename": rename, "shift": shift, "money_k": money_k, "gap_rows": gaps_r, "gap_cols": gaps_c}
