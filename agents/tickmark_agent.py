"""Reference miner (the first champion): LLM first, verified by recalculation.

1. With an LLM: show it every cell (on a large model, the compact view, where a copied row is
   one line) and ask for the error and its fix. Its findings lead.
2. self_check: apply each fix, filled down its run, recalculate; drop fixes that break the
   model, and move fixes that change nothing to the end.
3. Hand-written finance rules only break ties (a cell both flag moves up). They are not
   added as findings of their own: in the first scorecard they also fired on the clean twin,
   so they could not tell a wrong cell from a suspicious-looking right one.
Without an LLM it falls back to the rules alone.
"""
import importlib.util
import json
import os
import re
import urllib.request

from tickmark.agentkit import cell_dump, compact_view, parse_cell, self_check
from tickmark.refs import Book

PROMPT = """You audit a financial model. At most one error may have been introduced: a wrong
range, a flipped sign, a reference shifted by one row or column, a wrong function (SUM vs
AVERAGE, MAX vs MIN), a lost $ anchor, a typed number where a formula belongs, or a rate typed
as a whole number (8 instead of 0.08). It may sit in one cell or in a whole copied column that
still looks consistent row by row, so judge whether each formula is right, not only whether it
matches its neighbours. The model may also be correct: then reply [].

Lines are: cell | label | formula or value | computed value. A line "A..B | label | COPIED xN:
formula" is one formula filled from A to B; "DATA n=..." is a block of plain numbers.
Reply with JSON only, most likely first, at most {k} items:
[{{"cell": "Sheet!A1", "fix": "=corrected formula, or a number", "why": "..."}}]

{view}"""


def _rules(path):
    # Validators run this file alone from their agent cache, so the rules agent is loaded from the
    # tickmark repo the validator itself runs (always present), never from this file's folder.
    import tickmark
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(tickmark.__file__))),
                        "agents", "rules_plus_agent.py")
    if not os.path.exists(here):
        raise RuntimeError(f"rules agent not found at {here}")
    spec = importlib.util.spec_from_file_location("rules_plus_agent", here)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.audit(path, k=10)


def _view(path, max_chars=24_000):
    """Every cell when it fits the run's token budget; on a large model the compact view, where a
    copied row is one line, so the whole model still fits."""
    full = cell_dump(path, max_cells=100_000)
    return full if len(full) <= max_chars else compact_view(path)


def _llm(path, k):
    """The LLM's findings; [] if it answered that nothing is wrong; None if there is no usable
    answer (no LLM configured, network or budget failure, unreadable reply)."""
    url, key = os.environ.get("TICKMARK_LLM_URL"), os.environ.get("TICKMARK_LLM_KEY")
    if not url or not key:
        return None
    body = json.dumps({"model": os.environ.get("TICKMARK_LLM_MODEL", ""), "temperature": 0, "max_tokens": 2000,
                       "messages": [{"role": "user", "content": PROMPT.format(k=k, view=_view(path))}]}).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=150) as r:
            text = json.loads(r.read())["choices"][0]["message"]["content"]
    except Exception:
        return None
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return None
    try:
        items = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    sheets = Book.load(path).sheets
    out = []
    for i, it in enumerate(x for x in items if isinstance(x, dict)):
        cell = parse_cell(it.get("cell"), sheets)
        if cell:
            out.append({"cell": cell, "fix": it.get("fix"), "reason": it.get("why", ""), "confidence": 0.8 - 0.05 * i})
    return out


def audit(path, k=5):
    llm = _llm(path, k)
    rules = [{**c, "confidence": c.get("confidence", 0.7)} for c in _rules(path)]
    if llm is None:                               # no usable LLM answer: rules alone
        cands = rules
    else:
        ruled = {c["cell"] for c in rules}
        cands = [{**c, "confidence": c["confidence"] + (0.1 if c["cell"] in ruled else 0)} for c in llm]
    checked = self_check(path, cands)
    checked.sort(key=lambda c: (bool(c.get("latent")), -c.get("confidence", 0.5), -c.get("effect", 0)))
    out, runs_seen = [], set()
    for c in checked:
        rk = tuple(c.get("fill") or [c["cell"]])
        if rk in runs_seen:
            continue                      # one finding per copied run
        runs_seen.add(rk)
        out.append({"cell": c["cell"], "fix": c.get("fix"), "reason": c.get("reason", "")})
    return out[:k]
