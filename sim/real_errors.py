"""Real-error scorecard: run agents on real spreadsheet errors found at Enron.

Data: the Enron Errors Corpus (Schmitz & Jannach, VL/HCC 2016), with per-workbook fault
annotations from TU Graz (https://spreadsheets.sai.tugraz.at/?p=343). 36 errors were found
through Enron's own emails; 26 workbooks carry machine-readable fault locations.

The corpus has no corrected workbooks, so this measures location only (no Proof-of-Fix):
  hit@1 / hit@5  an annotated faulty cell (or a direct precedent/dependent) is among the
                 agent's first 1 / 5 flags
The workbooks are legacy .xls; convert them to .xlsx first (see --convert). The data stays in
private/ (it contains Enron business content) and only aggregate numbers are published.

  python sim/real_errors.py --data private/enron_errors/raw --xlsx private/enron_errors/xlsx
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tickmark import refs  # noqa: E402
from tickmark.refs import Book  # noqa: E402
from tickmark.sandbox import run_agent  # noqa: E402

AGENTS = {
    "linter": "agents/linter_agent.py",
    "rules_plus": "agents/rules_plus_agent.py",
    "tickmark": "agents/tickmark_agent.py",
    "random_flag": "agents/attacks/random_flag.py",
}


def read_properties(path: str) -> list[tuple[int, str]]:
    """[(sheet_index, 'A1'), ...] from a TU Graz .properties file."""
    out = []
    for line in open(path, encoding="utf8", errors="replace"):
        m = re.match(r"\s*FAULTY_CELLS_\d+\s*=\s*(\d+)!([A-Z]+)!(\d+)", line)
        if m:
            out.append((int(m.group(1)), f"{m.group(2)}{m.group(3)}"))
    return out


def find_soffice() -> str | None:
    for c in ("soffice", "soffice.exe", r"C:\Program Files\LibreOffice\program\soffice.exe",
              r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"):
        p = shutil.which(c) or (c if os.path.exists(c) else None)
        if p:
            return p
    return None


def convert(xls_dir: str, out_dir: str) -> None:
    """Legacy .xls -> .xlsx with formulas kept, via headless LibreOffice."""
    soffice = find_soffice()
    if not soffice:
        sys.exit("LibreOffice not found: install it, or convert the .xls files to .xlsx another way.")
    os.makedirs(out_dir, exist_ok=True)
    files = sorted(glob.glob(os.path.join(xls_dir, "*.xls")))
    subprocess.run([soffice, "--headless", "--convert-to", "xlsx", "--outdir", out_dir, *files],
                   check=True, capture_output=True, timeout=900)


def targets(book: Book, faults: list[tuple[int, str]]) -> tuple[set, set]:
    exact = set()
    for idx, coord in faults:
        if idx < len(book.sheets):
            exact.add(refs.key(book.sheets[idx], coord))
    near = set()
    for t in exact:
        near |= book.prec.get(t, set()) | book.dep.get(t, set())
    return exact, near - exact


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(ROOT, "private", "enron_errors", "raw"))
    ap.add_argument("--xlsx", default=os.path.join(ROOT, "private", "enron_errors", "xlsx"))
    ap.add_argument("--convert", action="store_true", help="convert .xls to .xlsx with LibreOffice first")
    ap.add_argument("--agents", nargs="*", default=None)
    ap.add_argument("-k", type=int, default=5)
    a = ap.parse_args()
    if a.convert:
        convert(os.path.join(a.data, "spreadsheets"), a.xlsx)

    from tickmark.llm_proxy import LLMProxy, llm_configured
    names = a.agents or [n for n in AGENTS] + (["llm"] if llm_configured() else [])
    proxy = None
    if "llm" in names or llm_configured():
        AGENTS["llm"] = "agents/llm_agent.py"
        proxy = LLMProxy.from_env(budget=40_000)
        if proxy is None:
            raise SystemExit("the llm agent needs an LLM: fill in .env (see .env.example)")
        proxy.__enter__()

    cases = []
    for prop in sorted(glob.glob(os.path.join(a.data, "configuration_files", "*.properties"))):
        nr = os.path.splitext(os.path.basename(prop))[0]
        x = os.path.join(a.xlsx, f"{nr}.xlsx")
        if not os.path.exists(x):
            print(f"  skip {nr}: no {x}")
            continue
        try:
            book = Book.load(x)
        except Exception as e:
            print(f"  skip {nr}: {type(e).__name__}")
            continue
        exact, near = targets(book, read_properties(prop))
        if exact:
            cases.append((nr, x, exact, near, len(book.formulas)))
    print(f"[corpus] {len(cases)} workbooks with located faults")

    res = {n: [] for n in names}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {(n, c[0]): ex.submit(run_agent, os.path.join(ROOT, AGENTS[n]), c[1], a.k, 600,
                                     proxy if n in ("llm", "tickmark") else None)
                for c in cases for n in names}
        for nr, x, exact, near, nf in cases:
            for n in names:
                flags, err = futs[(n, nr)].result()
                cells = [f.get("cell") for f in flags]
                first = next((i for i, c in enumerate(cells) if c in exact or c in near), None)
                res[n].append({"wb": nr, "rank": first, "exact": first is not None and cells[first] in exact,
                               "flags": len(cells), "err": err})

    print(f"\n{'agent':12} {'hit@1':>6} {'hit@5':>6} {'exact@5':>8} {'flags':>6}")
    summary = {}
    for n in names:
        rs = res[n]
        h1 = sum(r["rank"] == 0 for r in rs)
        h5 = sum(r["rank"] is not None for r in rs)
        ex5 = sum(r["exact"] for r in rs)
        summary[n] = {"workbooks": len(rs), "hit@1": h1, "hit@5": h5, "exact@5": ex5}
        print(f"{n:12} {h1:3}/{len(rs):<2} {h5:3}/{len(rs):<2} {ex5:5}/{len(rs):<2} {sum(r['flags'] for r in rs):6}")
    out = os.path.join(ROOT, ".scratch", "real_errors.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf8") as f:
        json.dump({"summary": summary, "per_workbook": res}, f, indent=1)
    if proxy is not None:
        print(f"[llm] {proxy.model}: {proxy.usage_summary()}")
    print(f"\n[done] details in {out}")


if __name__ == "__main__":
    main()
