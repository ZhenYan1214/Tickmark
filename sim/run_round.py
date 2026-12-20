"""Simulate one validator round locally, with no chain: tasks -> agents -> scores -> weights.

  python sim/run_round.py --tasks 12 --seed 7
  python sim/run_round.py --tasks 12 --agents linter rules_plus flag_first   (subset)

The LLM miner runs only if TICKMARK_LLM_URL/KEY/MODEL are set.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tickmark.sandbox import run_agent  # noqa: E402
from tickmark.score import round_scores, score_findings, weights_from_scores  # noqa: E402
from tickmark.task import make_round  # noqa: E402

AGENTS = {
    "linter": "agents/linter_agent.py",
    "rules_plus": "agents/rules_plus_agent.py",
    "llm": "agents/llm_agent.py",
    "tickmark": "agents/tickmark_agent.py",
    "flag_first": "agents/attacks/flag_first.py",
    "random_flag": "agents/attacks/random_flag.py",
    "file_forensics": "agents/attacks/file_forensics.py",
}


def _pct(x: float) -> str:
    return f"{x:7.1%}" if x < 10 else "  >999%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", type=int, default=10)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--agents", nargs="*", default=None)
    ap.add_argument("--ops", nargs="*", default=None)
    ap.add_argument("--models", nargs="*", default=None)
    ap.add_argument("--no-disguise", action="store_true")
    ap.add_argument("--tier", default="standard", choices=["standard", "hard", "real"])
    ap.add_argument("--pool", default=None, help="directory of private/real-world base workbooks")
    ap.add_argument("--out", default=os.path.join(ROOT, ".scratch", "round"))
    ap.add_argument("--budget", type=int, default=None, help="LLM tokens per agent run (default: the validator's)")
    a = ap.parse_args()

    from tickmark.llm_proxy import LLMProxy, llm_configured
    names = a.agents or [n for n in AGENTS if n != "llm" or llm_configured()]
    if "linter" not in names:
        names.insert(0, "linter")
    t0 = time.time()
    pool = None
    if a.pool:
        from tickmark.corpus import load_pool
        pool = load_pool(a.pool)
        print(f"[pool] {len(pool)} usable workbooks in {a.pool}")
    tasks = make_round(a.seed, a.tasks, a.out, models=a.models, ops=a.ops, use_disguise=not a.no_disguise,
                       pool=pool, tier=a.tier)
    print(f"[round] {len(tasks)} tasks in {time.time() - t0:.0f}s")
    for t in tasks:
        m = t.mutation
        print(f"   {t.task_id:4} {t.model:10} {m['op']:17} {m['cell']:16} impact {_pct(m['impact'])}")

    # The LLM agent never sees the real key: it gets a one-time token for a local proxy.
    proxy = None
    if "llm" in names or ("tickmark" in names and llm_configured()):
        proxy = LLMProxy.from_env(**({"budget": a.budget} if a.budget else {}))
        if proxy is None:
            raise SystemExit("the llm agent needs an LLM: fill in .env (see .env.example)")
        proxy.__enter__()

    def run(name, path):
        return run_agent(os.path.join(ROOT, AGENTS[name]), path, proxy=proxy if name in ("llm", "tickmark") else None)

    per = {n: [] for n in names}
    log = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for t in tasks:
            futs = {n: (ex.submit(run, n, t.mutant), ex.submit(run, n, t.clean)) for n in names}
            for n, (fm, fc) in futs.items():
                (fm_out, em), (fc_out, ec) = fm.result(), fc.result()
                s = score_findings(t, fm_out, fc_out)
                per[n].append(s)
                log.append({"task": t.task_id, "agent": n, "score": s.as_dict(), "err": em or ec,
                            "flags": [f.get("cell") for f in fm_out]})

    floor = per["linter"]
    scores = round_scores(per, floor)
    weights = weights_from_scores(scores)
    print(f"\n{'agent':15} {'found':>6} {'exact':>6} {'fixed':>6} {'FP':>4} {'raw':>6} {'score':>7} {'weight':>7}")
    for n in names:
        ss = per[n]
        print(f"{n:15} {sum(s.hit for s in ss):6} {sum(s.exact for s in ss):6} {sum(s.fixed for s in ss):6} "
              f"{sum(s.false_positives for s in ss):4} {sum(s.raw for s in ss) / len(ss):6.2f} "
              f"{scores[n]:7.3f} {weights[n]:7.1%}")
    errs = [l for l in log if l["err"]]
    if errs:
        print(f"\n[warn] {len(errs)} agent runs reported errors, e.g. {errs[0]['agent']}: {errs[0]['err'][:200]}")
    with open(os.path.join(a.out, "results.json"), "w", encoding="utf8") as f:
        json.dump({"scores": scores, "weights": weights, "log": log}, f, indent=1)
    if proxy is not None:
        print(f"[llm] {proxy.model}: {proxy.usage_summary()}")
    print(f"\n[done] {time.time() - t0:.0f}s, details in {os.path.join(a.out, 'results.json')}")


if __name__ == "__main__":
    main()
