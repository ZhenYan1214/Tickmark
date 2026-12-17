"""Reference miner (the first champion): rules + LLM, then self-verification.

1. Candidates from hand-written finance rules (no LLM needed).
2. Candidates from an LLM shown the compact view (copied runs collapsed to one R1C1 line,
   so a whole column written wrong is visible), if an LLM endpoint is configured.
3. self_check: apply every candidate fix, filled down its run, recalculate, and drop fixes
   that break the model or change nothing. Rank by rule confidence, then effect size.
Without an LLM it still runs, on rules alone.
"""
import importlib.util
import json
import os
import re
import urllib.request

from tickmark.agentkit import compact_view, parse_cell, self_check
from tickmark.refs import Book

PROMPT = """You audit financial models. Exactly one error may have been introduced: a wrong
range, a flipped sign, a reference shifted by one row/column, a wrong function (SUM vs
AVERAGE, MAX vs MIN), a lost $ anchor, a typed number where a formula belongs, or a rate
typed as a whole number (8 instead of 0.08). It may be one cell or a whole COPIED column,
which still looks consistent row by row; judge whether the copied formula itself is right.

Lines: cell | label | content | value. "A..B | COPIED xN: formula" is one formula filled
from A to B. Reply with JSON only, most likely first, at most {k} items:
[{{"cell": "Sheet!A1", "fix": "=corrected formula for that cell, or a number", "why": "..."}}]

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


def _llm(path, k):
    url, key = os.environ.get("TICKMARK_LLM_URL"), os.environ.get("TICKMARK_LLM_KEY")
    if not url or not key:
        return []
    body = json.dumps({"model": os.environ.get("TICKMARK_LLM_MODEL", ""), "temperature": 0, "max_tokens": 1200,
                       "messages": [{"role": "user", "content": PROMPT.format(k=k, view=compact_view(path))}]}).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=150) as r:
            text = json.loads(r.read())["choices"][0]["message"]["content"]
    except Exception:
        return []
    m = re.search(r"\[.*\]", text, re.S)
    try:
        items = json.loads(m.group(0)) if m else []
    except json.JSONDecodeError:
        return []
    sheets = Book.load(path).sheets
    out = []
    for i, it in enumerate(x for x in items if isinstance(x, dict)):
        cell = parse_cell(it.get("cell"), sheets)
        if cell:
            out.append({"cell": cell, "fix": it.get("fix"), "reason": it.get("why", ""), "confidence": 0.8 - 0.05 * i})
    return out


def audit(path, k=5):
    cands = [{**c, "confidence": c.get("confidence", 0.7)} for c in _rules(path)] + _llm(path, k)
    checked = self_check(path, cands)
    # agreement between rules and LLM on a cell is strong evidence
    votes = {}
    for c in cands:
        votes[c["cell"]] = votes.get(c["cell"], 0) + 1
    checked.sort(key=lambda c: (-(c.get("confidence", 0.5) + 0.2 * (votes[c["cell"]] - 1)), -c.get("effect", 0)))
    out, runs_seen = [], set()
    for c in checked:
        rk = tuple(c.get("fill") or [c["cell"]])
        if rk in runs_seen:
            continue                      # one finding per copied run
        runs_seen.add(rk)
        out.append({"cell": c["cell"], "fix": c.get("fix"), "reason": c.get("reason", "")})
    return out[:k]
