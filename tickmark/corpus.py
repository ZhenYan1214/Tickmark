"""Base models from outside the generators: a validator's private template pack and/or a
real-world corpus (e.g. the FUSE or Enron spreadsheet corpora).

The public generators are examples. On mainnet each validator keeps its own pack private
and mixes in a secret salt, so no miner can rebuild the clean original of a task.
A workbook joins the pool only if Tickmark can recalculate it and plant errors in it:
enough formulas, finite outputs, no unsupported functions.
"""
from __future__ import annotations

import hashlib
import math
import os

from .recalc import Calc
from .refs import Book

MIN_FORMULAS = 15
MAX_FORMULAS = 4000


def usable(path: str) -> tuple[bool, str]:
    try:
        book = Book.load(path)
    except Exception as e:
        return False, f"unreadable: {type(e).__name__}"
    n = len(book.formulas)
    if n < MIN_FORMULAS:
        return False, f"only {n} formulas"
    if n > MAX_FORMULAS:
        return False, f"{n} formulas (too big)"
    if not book.outputs or not book.inputs:
        return False, "no inputs or outputs"
    try:
        vals = Calc(path).run(book.outputs)
    except Exception as e:
        return False, f"recalc failed: {type(e).__name__}"
    if not any(math.isfinite(v) for v in vals.values()):
        return False, "no finite output"
    return True, "ok"


def load_pool(directory: str, cache: str | None = None) -> list[str]:
    """Usable .xlsx files under directory (sorted, so every validator with the same pack
    sees the same order). Results are cached by file hash."""
    import json
    cache = cache or os.path.join(directory, ".tickmark_pool.json")
    seen = {}
    if os.path.exists(cache):
        with open(cache, encoding="utf8") as f:
            seen = json.load(f)
    out = []
    for root, _, files in os.walk(directory):
        for fn in sorted(files):
            if not fn.lower().endswith(".xlsx") or fn.startswith("~$"):
                continue
            p = os.path.join(root, fn)
            with open(p, "rb") as f:
                h = hashlib.sha256(f.read()).hexdigest()
            if h not in seen:
                seen[h] = usable(p)[0]
            if seen[h]:
                out.append(p)
    try:
        with open(cache, "w", encoding="utf8") as f:
            json.dump(seen, f)
    except OSError:
        pass
    return sorted(out)
