"""Reference LLM miner: shows the model to an LLM and asks for the error and its fix.

Uses any OpenAI-compatible endpoint (e.g. Chutes, Bittensor SN64) via environment:
  TICKMARK_LLM_URL   e.g. https://llm.chutes.ai/v1/chat/completions
  TICKMARK_LLM_KEY   API key
  TICKMARK_LLM_MODEL model name
On the validator these point at the LLM proxy, the only network the sandbox allows.
"""
import json
import os
import re
import urllib.request

from tickmark.recalc import Calc
from tickmark.refs import Book

PROMPT = """You are auditing a financial model for errors. Below is every non-empty cell:
cell | label | formula or value | computed value.

Find the cells most likely to contain a mistake that changes the results (wrong range,
wrong sign, wrong reference, wrong function, a typed number where a formula belongs).
For each, give the corrected cell content (a formula starting with '=' or a number).

Reply with JSON only: [{{"cell": "Sheet!A1", "fix": "=...", "reason": "..."}}], at most {k}
items, most likely first. If nothing looks wrong, reply [].

{dump}"""


def dump(path, max_cells=100_000):
    b = Book.load(path)
    calc = Calc(path)
    vals = calc.run(sorted(b.formulas))
    lines = []
    for s in b.sheets:
        cells = sorted((k for k in list(b.formulas) + list(b.constants) if k.startswith(s + "!")),
                       key=lambda k: (int(re.sub(r"\D", "", k.split("!")[1])), k))
        for k in cells:
            content = b.formulas.get(k, b.constants.get(k))
            v = vals.get(k, b.constants.get(k))
            lines.append(f"{k} | {b.label_for(k)} | {content} | {v:.6g}" if isinstance(v, float) else
                         f"{k} | {b.label_for(k)} | {content} | {v}")
    return "\n".join(lines[:max_cells])


def ask(prompt):
    url, key, model = os.environ["TICKMARK_LLM_URL"], os.environ["TICKMARK_LLM_KEY"], os.environ["TICKMARK_LLM_MODEL"]
    body = json.dumps({"model": model, "temperature": 0,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=150) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"]


def audit(path, k=5):
    text = ask(PROMPT.format(k=k, dump=dump(path)))
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    return [{"cell": i.get("cell"), "fix": i.get("fix"), "reason": i.get("reason", "")}
            for i in items if isinstance(i, dict)][:k]
