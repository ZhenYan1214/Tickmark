"""Cell references: parse formulas, build the dependency graph, rewrite references.

A cell key is always "Sheet!A1" (sheet name as written in the workbook, no quotes).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import openpyxl
from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.utils.cell import column_index_from_string, get_column_letter

_CELL = re.compile(r"^(\$?)([A-Za-z]{1,3})(\$?)(\d+)$")
MAX_RANGE_CELLS = 5000


def key(sheet: str, coord: str) -> str:
    return f"{sheet}!{coord.replace('$', '').upper()}"


def split_key(k: str) -> tuple[str, str]:
    sheet, coord = k.rsplit("!", 1)
    return sheet, coord


def _split_sheet(ref: str, default_sheet: str) -> tuple[str, str]:
    if "!" in ref:
        sheet, addr = ref.rsplit("!", 1)
        if sheet.startswith("'") and sheet.endswith("'"):
            sheet = sheet[1:-1].replace("''", "'")
        return sheet, addr
    return default_sheet, ref


def _quote_sheet(sheet: str) -> str:
    return f"'{sheet}'" if re.search(r"[^A-Za-z0-9_]", sheet) else sheet


def _parse_cell(addr: str):
    m = _CELL.match(addr)
    if not m:
        return None
    cabs, col, rabs, row = m.groups()
    return bool(cabs), column_index_from_string(col.upper()), bool(rabs), int(row)


def _fmt_cell(cabs: bool, col: int, rabs: bool, row: int) -> str:
    return f"{'$' if cabs else ''}{get_column_letter(col)}{'$' if rabs else ''}{row}"


def expand_ref(ref: str, default_sheet: str) -> list[str]:
    """'Sheet'!A1:B3 -> list of cell keys. Whole-column/row refs are ignored."""
    sheet, addr = _split_sheet(ref, default_sheet)
    parts = addr.split(":")
    cells = [_parse_cell(p) for p in parts]
    if any(c is None for c in cells):
        return []
    if len(cells) == 1:
        _, col, _, row = cells[0]
        return [key(sheet, _fmt_cell(False, col, False, row))]
    (_, c1, _, r1), (_, c2, _, r2) = cells
    c1, c2 = sorted((c1, c2))
    r1, r2 = sorted((r1, r2))
    if (c2 - c1 + 1) * (r2 - r1 + 1) > MAX_RANGE_CELLS:
        return []
    return [key(sheet, f"{get_column_letter(c)}{r}") for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]


def tokens(formula: str) -> list[Token]:
    return Tokenizer(formula).items


def render(items: list[Token]) -> str:
    return "=" + "".join(t.value for t in items)


def precedents(formula: str, sheet: str) -> set[str]:
    out: set[str] = set()
    for t in tokens(formula):
        if t.type == Token.OPERAND and t.subtype == Token.RANGE:
            out.update(expand_ref(t.value, sheet))
    return out


def map_refs(formula: str, sheet: str, fn) -> str:
    """Rewrite every cell reference. fn(sheet, cabs, col, rabs, row) -> (sheet, cabs, col, rabs, row)."""
    items = tokens(formula)
    for t in items:
        if t.type != Token.OPERAND or t.subtype != Token.RANGE:
            continue
        explicit = "!" in t.value
        s, addr = _split_sheet(t.value, sheet)
        parts = addr.split(":")
        parsed = [_parse_cell(p) for p in parts]
        if any(p is None for p in parsed):
            continue
        new_sheet = s
        new_parts = []
        for p in parsed:
            new_sheet, ca, c, ra, r = fn(s, *p)
            new_parts.append(_fmt_cell(ca, c, ra, r))
        prefix = f"{_quote_sheet(new_sheet)}!" if (explicit or new_sheet != sheet) else ""
        t.value = prefix + ":".join(new_parts)
    return render(items)


def relative_signature(formula: str, sheet: str, coord: str) -> str:
    """R1C1-style form, used to compare formulas copied along a row or column."""
    _, col0, _, row0 = _parse_cell(coord)
    items = tokens(formula)
    out = []
    for t in items:
        if t.type == Token.OPERAND and t.subtype == Token.RANGE:
            s, addr = _split_sheet(t.value, sheet)
            parsed = [_parse_cell(p) for p in addr.split(":")]
            if any(p is None for p in parsed):
                out.append(t.value)
                continue
            segs = []
            for ca, c, ra, r in parsed:
                cs = f"C{c}" if ca else f"C[{c - col0}]"
                rs = f"R{r}" if ra else f"R[{r - row0}]"
                segs.append(rs + cs)
            out.append(("" if s == sheet else s + "!") + ":".join(segs))
        else:
            out.append(t.value)
    return "".join(out)


def translate(formula: str, sheet: str, origin: str, dest: str) -> str:
    """Copy a formula from origin to dest the way Excel's fill-right/fill-down does."""
    _, oc, _, orow = _parse_cell(origin)
    _, dc, _, drow = _parse_cell(dest)

    def fn(s, ca, c, ra, r):
        return s, ca, c if ca else c + (dc - oc), ra, r if ra else r + (drow - orow)

    return map_refs(formula, sheet, fn)


@dataclass
class Book:
    """A static view of a workbook: values, formulas and the dependency graph."""
    path: str
    sheets: list[str] = field(default_factory=list)
    formulas: dict[str, str] = field(default_factory=dict)
    constants: dict[str, float] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    prec: dict[str, set[str]] = field(default_factory=dict)
    dep: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str) -> "Book":
        wb = openpyxl.load_workbook(path)
        b = cls(path=path, sheets=list(wb.sheetnames))
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    v = c.value
                    if v is None:
                        continue
                    k = key(ws.title, c.coordinate)
                    if isinstance(v, str) and v.startswith("="):
                        b.formulas[k] = v
                    elif isinstance(v, bool):
                        continue
                    elif isinstance(v, (int, float)):
                        b.constants[k] = float(v)
                    elif isinstance(v, str):
                        b.labels[k] = v
        for k, f in b.formulas.items():
            s, _ = split_key(k)
            p = precedents(f, s)
            b.prec[k] = p
            for q in p:
                b.dep.setdefault(q, set()).add(k)
        return b

    @property
    def inputs(self) -> list[str]:
        """Numeric constants that some formula reads."""
        return sorted(k for k in self.constants if k in self.dep)

    @property
    def scale(self) -> float:
        """Typical magnitude of the model: the largest input. Used as a noise floor."""
        return max((abs(self.constants[k]) for k in self.inputs), default=1.0) or 1.0

    @property
    def outputs(self) -> list[str]:
        """Formula cells that nothing else reads: the model's bottom lines."""
        return sorted(k for k in self.formulas if not self.dep.get(k))

    def downstream(self, k: str) -> set[str]:
        seen, stack = set(), [k]
        while stack:
            for d in self.dep.get(stack.pop(), ()):
                if d not in seen:
                    seen.add(d)
                    stack.append(d)
        return seen

    def label_for(self, k: str) -> str:
        """Nearest text label to the left in the same row, else above in the same column."""
        s, coord = split_key(k)
        _, col, _, row = _parse_cell(coord)
        for c in range(col - 1, 0, -1):
            lk = key(s, f"{get_column_letter(c)}{row}")
            if lk in self.labels:
                return self.labels[lk]
        for r in range(row - 1, 0, -1):
            lk = key(s, f"{get_column_letter(col)}{r}")
            if lk in self.labels:
                return self.labels[lk]
        return ""
