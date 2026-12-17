"""Honest miner without an LLM: the linter plus hand-written finance knowledge.

It shows the kind of semantic checks the linter cannot do (a tax added instead of
subtracted, a SUM where an average belongs). An LLM miner should beat it.
"""
import re

from openpyxl.formula.tokenizer import Token

from tickmark import refs
from tickmark.linter import check
from tickmark.refs import Book

COSTS = ("tax", "debt", "capex", "cogs", "payment", "rent", "salar", "interest", "change in nwc", "cost")
NET_CONCEPTS = ("nopat", "free cash", "net", "equity", "closing", "principal", "after tax", "profit")


def _label(book, k):
    return (book.label_for(k) or "").lower()


def semantic(book: Book) -> list[dict]:
    out = []
    for k, f in book.formulas.items():
        s, _ = refs.split_key(k)
        me = _label(book, k)
        items = refs.tokens(f)
        up = f.upper()
        # 1) a relative change divided by SUM(old,new): should be AVERAGE (London Whale)
        if re.search(r"\)/SUM\([^:()]+,[^:()]+\)", up):
            out.append({"cell": k, "confidence": 0.95, "reason": "change divided by SUM of two levels",
                        "fix": re.sub(r"/SUM\(", "/AVERAGE(", f, flags=re.I)})
        # 2) label says average/total/lowest but the function disagrees
        for word, wrong, right in (("average", "SUM(", "AVERAGE("), ("mean", "SUM(", "AVERAGE("),
                                   ("total", "AVERAGE(", "SUM("), ("lowest", "MAX(", "MIN("),
                                   ("highest", "MIN(", "MAX(")):
            if word in me and wrong in up and right not in up:
                out.append({"cell": k, "confidence": 0.85, "reason": f"label says {word}",
                            "fix": re.sub(re.escape(wrong), right, f, flags=re.I)})
        # 3) a cost added into a 'net' quantity, or (1+tax)
        for i, t in enumerate(items):
            if t.type == Token.OP_IN and t.value == "+" and i + 1 < len(items):
                nxt = items[i + 1]
                if nxt.type == Token.OPERAND and nxt.subtype == Token.RANGE:
                    cells = refs.expand_ref(nxt.value, s)
                    lab = _label(book, cells[0]) if cells else ""
                    if any(c in lab for c in COSTS) and any(n in me for n in NET_CONCEPTS):
                        fixed = list(items)
                        fixed[i] = Token("-", Token.OP_IN)
                        out.append({"cell": k, "confidence": 0.8, "reason": f"adds a cost ({lab}) into {me}",
                                    "fix": refs.render(fixed)})
            if (t.type == Token.OPERAND and t.subtype == Token.NUMBER and t.value == "1" and i + 2 < len(items)
                    and items[i + 1].value == "+" and items[i + 2].subtype == Token.RANGE):
                lab = _label(book, (refs.expand_ref(items[i + 2].value, s) or [""])[0]) if items[i + 2].value else ""
                if "tax" in lab:
                    fixed = list(items)
                    fixed[i + 1] = Token("-", Token.OP_IN)
                    out.append({"cell": k, "confidence": 0.85, "reason": "(1 + tax rate)", "fix": refs.render(fixed)})
    # 4) a typed number inside a block of formulas in a calculation sheet
    for k in book.constants:
        s, coord = refs.split_key(k)
        if s.lower() in ("inputs", "assumptions", "drivers"):
            continue
        p = refs._parse_cell(coord)
        up = refs.key(s, f"{refs.get_column_letter(p[1])}{p[3] - 1}") if p[3] > 1 else None
        down = refs.key(s, f"{refs.get_column_letter(p[1])}{p[3] + 1}")
        if up in book.formulas and down in book.formulas and k in book.dep:
            out.append({"cell": k, "confidence": 0.7, "reason": "typed number among formulas", "fix": None})
    return out


def audit(path, k=5):
    book = Book.load(path)
    found = {}
    for f in check(book) + semantic(book):
        if f["cell"] not in found or found[f["cell"]]["confidence"] < f["confidence"]:
            found[f["cell"]] = f
    return sorted(found.values(), key=lambda d: -d["confidence"])[:k]
