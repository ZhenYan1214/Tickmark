"""Headless recalculation with the `formulas` library (no Excel, no LibreOffice)."""
from __future__ import annotations

import logging
import math
import os
import random
import warnings

import formulas

from .refs import Book, split_key

logging.getLogger("formulas").setLevel(logging.ERROR)
logging.getLogger("schedula").setLevel(logging.ERROR)
warnings.filterwarnings("ignore")
os.environ.setdefault("TQDM_DISABLE", "1")


def _num(v) -> float:
    try:
        while hasattr(v, "__len__") and not isinstance(v, str):
            v = v[0]
        return float(v)
    except (TypeError, ValueError, IndexError):
        return math.nan


class Calc:
    """Compile a workbook once, then recalculate it under any input overrides."""

    def __init__(self, path: str):
        self.path = path
        self.name = os.path.basename(path)
        self.model = formulas.ExcelModel().loads(path).finish()
        first = self.model.calculate()
        self._keys = {k.lower(): k for k in first}
        self.base = first

    def _fk(self, cell: str) -> str | None:
        sheet, coord = split_key(cell)
        return self._keys.get(f"'[{self.name}]{sheet}'!{coord}".lower())

    def run(self, cells: list[str], overrides: dict[str, float] | None = None) -> dict[str, float]:
        if overrides:
            inp = {self._fk(k): v for k, v in overrides.items() if self._fk(k)}
            sol = self.model.calculate(inputs=inp)
        else:
            sol = self.base
        out = {}
        for c in cells:
            fk = self._fk(c)
            out[c] = _num(sol[fk].value) if fk and fk in sol else math.nan
        return out


def perturbable(book: Book) -> list[str]:
    """Inputs safe to perturb: skip small integers (period indexes, counts, years)."""
    out = []
    for k in book.inputs:
        v = book.constants[k]
        if float(v).is_integer() and (abs(v) <= 100 or 1900 <= v <= 2100):
            continue
        out.append(k)
    return out


def scenarios(book: Book, n: int, seed: int, spread: float = 0.5,
              exclude: set[str] | None = None) -> list[dict[str, float]]:
    """Scenario 0 is the workbook as written; the rest scale every input by U(1-spread, 1+spread).
    `exclude`: cells never overridden (a mistyped input must stay mistyped in every scenario)."""
    rng = random.Random(seed)
    keys = [k for k in perturbable(book) if not exclude or k not in exclude]
    out: list[dict[str, float]] = [{}]
    for _ in range(n - 1):
        out.append({k: book.constants[k] * rng.uniform(1 - spread, 1 + spread) for k in keys})
    return out


def rel_dev(a: float, b: float, floor: float = 1e-12) -> float:
    """Relative move of b vs a. `floor` keeps outputs that are ~0 by design (e.g. a loan's
    final balance) from turning rounding noise into huge relative moves."""
    if math.isnan(a) and math.isnan(b):
        return 0.0
    if math.isnan(a) or math.isnan(b):
        return math.inf
    return abs(a - b) / max(abs(a), floor, 1e-12)


def max_output_dev(ref: dict[str, float], other: dict[str, float], floor: float = 1e-12) -> float:
    return max((rel_dev(ref[k], other[k], floor) for k in ref), default=0.0)
