"""Replay the London Whale spreadsheet error and audit it three ways.

JPMorgan's 2012 VaR model computed each relative change as (new - old) / SUM(old, new)
where it meant AVERAGE(old, new): the whole column was copied that way, so every row looked
consistent and volatility came out about half its true size (Senate PSI report, 2013).

  python demo/london_whale.py            -> demo/out/whale.xlsx, whale_report.html
"""
import os
import random
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tickmark import linter  # noqa: E402
from tickmark.models import GENERATORS  # noqa: E402
from tickmark.mutate import measure, runs, write_mutant  # noqa: E402
from tickmark.refs import Book  # noqa: E402

out = os.path.join(ROOT, "demo", "out")
os.makedirs(out, exist_ok=True)
clean, whale = os.path.join(out, "var_clean.xlsx"), os.path.join(out, "whale.xlsx")
GENERATORS["var"](random.Random(2012), clean)
b = Book.load(clean)
run = next(r for r in runs(b) if "AVERAGE(" in b.formulas[r[0]])
write_mutant(clean, whale, {k: b.formulas[k].replace("AVERAGE(", "SUM(") for k in run})
_, base_impact, worst = measure(clean, whale, b)

print(f"Planted: {run[0]}..{run[-1].split('!')[1]} divides by SUM instead of AVERAGE ({len(run)} rows).")
print(f"Effect:  {b.label_for(worst) or worst} understated by {base_impact:.0%}.\n")
new = [f for f in linter.audit(whale, k=20) if f["cell"] not in {g["cell"] for g in linter.audit(clean, k=20)}]
print(f"1) Excel-style linter: {len(new)} new warnings{'' if new else ' (every row is consistent)'}")
print("2) Tickmark reference agent:\n", flush=True)
subprocess.run([sys.executable, "-m", "tickmark", "audit", whale, "--html", os.path.join(out, "whale_report.html")],
               cwd=ROOT, check=False)
