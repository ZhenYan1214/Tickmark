"""`python -m tickmark audit model.xlsx` — what a customer runs.

Runs an agent (by default the reference champion) on the workbook locally, applies each
suggested fix, and reports in money: which output changes, from what to what. The file
never leaves the machine; only the LLM call (if configured) sends a compact text view.
"""
from __future__ import annotations

import argparse
import html
import math
import os
import sys
import tempfile
import time

from .fixcheck import apply_fix
from .recalc import Calc
from .refs import Book
from .sandbox import run_agent

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_AGENT = os.path.join(ROOT, "agents", "tickmark_agent.py")


def explain(path: str, findings: list[dict]) -> list[dict]:
    """For each finding: the outputs its fix moves, before -> after."""
    from .agentkit import run_of
    book = Book.load(path)
    outs = book.outputs
    base = Calc(path).run(outs)
    rows = []
    for f in findings:
        cell, fix = f.get("cell"), f.get("fix")
        item = {"cell": cell, "label": book.label_for(cell) if cell else "", "reason": f.get("reason", ""),
                "current": book.formulas.get(cell, book.constants.get(cell)), "fix": fix, "moves": [], "fill": None}
        if cell and fix not in (None, ""):
            run = run_of(book, cell) if str(fix).startswith("=") else None
            item["fill"] = run
            fd, tmp = tempfile.mkstemp(suffix=".xlsx")
            os.close(fd)
            try:
                apply_fix(path, tmp, cell, fix, run)
                after = Calc(tmp).run(outs)
                for k in outs:
                    a, b = base[k], after[k]
                    if math.isfinite(a) and math.isfinite(b) and abs(a - b) > 1e-9 * max(1.0, abs(a)):
                        item["moves"].append({"cell": k, "label": book.label_for(k), "now": a, "fixed": b,
                                              "pct": (a - b) / abs(b) if b else float("inf")})
            except Exception as e:
                item["error"] = f"fix could not be applied: {type(e).__name__}"
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        item["moves"].sort(key=lambda m: -abs(m["pct"]) if math.isfinite(m["pct"]) else -1e18)
        rows.append(item)
    return rows


def _money(x: float) -> str:
    return f"{x:,.2f}" if abs(x) < 1e6 else f"{x:,.0f}"


def headline(m: dict) -> str:
    direction = "overstated" if m["now"] > m["fixed"] else "understated"
    pct = abs(m["pct"])
    p = f"{pct:.0%}" if math.isfinite(pct) and pct < 100 else "many times"
    return f"{m['label'] or m['cell']} is {direction} by {p}: {_money(m['now'])} now, {_money(m['fixed'])} once fixed"


def to_text(path: str, rows: list[dict]) -> str:
    out = [f"Tickmark audit: {os.path.basename(path)}", ""]
    if not rows:
        out.append("No material issues found.")
    for i, r in enumerate(rows, 1):
        span = f"{r['cell']} (fix copied to all {len(r['fill'])} cells of its run)" if r.get("fill") else r["cell"]
        out.append(f"{i}. {span}  {r['label']}")
        out.append(f"   now:   {r['current']}")
        out.append(f"   fix:   {r['fix']}")
        if r.get("reason"):
            out.append(f"   why:   {r['reason']}")
        for m in r["moves"][:3]:
            out.append(f"   => {headline(m)}")
        if not r["moves"] and r["fix"]:
            out.append("   => no bottom-line output moves with this fix")
        out.append("")
    return "\n".join(out)


def to_html(path: str, rows: list[dict], seconds: float) -> str:
    e = html.escape
    cards = []
    for i, r in enumerate(rows, 1):
        moves = "".join(f"<li><b>{e(headline(m))}</b></li>" for m in r["moves"][:3]) or \
            "<li class=muted>No bottom-line output moves with this fix.</li>"
        span = f" + {len(r['fill']) - 1} copied cells" if r.get("fill") else ""
        cards.append(f"""<section class=card><div class=hd><span class=n>{i}</span>
<code class=cell>{e(str(r['cell']))}</code><span class=span>{e(span)}</span><span class=lab>{e(str(r['label'] or ''))}</span></div>
<table><tr><th>Now</th><td><code>{e(str(r['current']))}</code></td></tr>
<tr><th>Fix</th><td><code class=fix>{e(str(r['fix']))}</code></td></tr>
{f"<tr><th>Why</th><td>{e(r['reason'])}</td></tr>" if r.get('reason') else ''}</table>
<ul>{moves}</ul></section>""")
    body = "".join(cards) or "<p>No material issues found.</p>"
    return f"""<!DOCTYPE html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Tickmark audit: {e(os.path.basename(path))}</title>
<style>
body{{font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;max-width:860px;margin:32px auto;padding:0 20px;color:#1d1d1f;background:#fafaf8}}
h1{{font-size:22px;margin:0}} .sub{{color:#6b6b6b;margin:4px 0 24px}}
.card{{background:#fff;border:1px solid #e4e2dc;border-radius:10px;padding:16px 18px;margin:14px 0}}
.hd{{display:flex;gap:10px;align-items:baseline;flex-wrap:wrap;margin-bottom:8px}}
.n{{background:#1d1d1f;color:#fff;border-radius:50%;width:22px;height:22px;display:inline-grid;place-items:center;font-size:12px}}
.cell{{font-weight:600}} .span,.lab,.muted{{color:#6b6b6b}}
table{{border-collapse:collapse;width:100%}} th{{text-align:left;width:56px;color:#6b6b6b;font-weight:500;vertical-align:top;padding:2px 0}}
td{{padding:2px 0}} code{{font:13px ui-monospace,Consolas,monospace;word-break:break-all}} .fix{{color:#0a6b3d}}
ul{{margin:10px 0 0;padding-left:18px}} li b{{color:#9b2c1f;font-weight:600}}
footer{{color:#6b6b6b;font-size:13px;margin-top:28px}}
</style>
<h1>Tickmark audit</h1><p class=sub>{e(os.path.basename(path))} · {len(rows)} finding(s) · {seconds:.0f}s · the file stayed on this machine</p>
{body}
<footer>Each fix was applied (copied down its run where the formula is copied) and the model recalculated.
Figures show how each bottom-line output changes. Review before acting.</footer></html>"""


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m tickmark")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="audit a workbook")
    a.add_argument("workbook")
    a.add_argument("--agent", default=DEFAULT_AGENT)
    a.add_argument("-k", type=int, default=5)
    a.add_argument("--html", default=None, help="write an HTML report here")
    v = sub.add_parser("verify", help="recompute a validator round receipt (no wallet needed)")
    v.add_argument("receipt")
    args = ap.parse_args(argv)
    if args.cmd == "verify":
        from .receipt import main as verify_main
        return verify_main(args.receipt)
    t0 = time.time()
    proxy = None
    if os.environ.get("TICKMARK_LLM_KEY") and os.environ.get("TICKMARK_LLM_URL"):
        from .llm_proxy import LLMProxy
        proxy = LLMProxy(os.environ["TICKMARK_LLM_URL"], os.environ["TICKMARK_LLM_KEY"],
                         os.environ.get("TICKMARK_LLM_MODEL", ""), budget=50_000).__enter__()
    findings, err = run_agent(args.agent, args.workbook, args.k, timeout=600, proxy=proxy)
    if err:
        print(f"[agent] {err}", file=sys.stderr)
    rows = explain(args.workbook, findings)
    sys.stdout.buffer.write(to_text(args.workbook, rows).encode("utf8") + b"\n")
    if args.html:
        with open(args.html, "w", encoding="utf8") as f:
            f.write(to_html(args.workbook, rows, time.time() - t0))
        print(f"[report] {args.html}")
    return 0
