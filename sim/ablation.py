"""Ablation study: switch off one defence at a time and see who gets paid.

    python sim/ablation.py --seeds 3 --tasks 10            # runs agents once, caches their findings
    python sim/ablation.py --seeds 3 --tasks 10 --rescore  # recompute the tables from the cache

Every agent runs once per task (mutant and clean twin) in the validator's sandbox. Each setting then
re-scores the same findings with one defence removed and settles one pooled round with a fresh arena
(every agent a challenger, the copier committing last). Reported per setting:
  honest share   weight paid to honest agents (rules_plus, tickmark, and llm if configured)
  best cheater   the attack that captures the most weight, and how much
  burned         weight sent to UID 0 because nobody earned it
and, in a second round where only cheaters compete, how much the cheaters are paid.
95% intervals come from 400 bootstrap resamples of the tasks.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tickmark import arena  # noqa: E402
from tickmark.arena import Agent, ArenaState, drop_copies, error_class, settle  # noqa: E402
from tickmark.sandbox import run_agent  # noqa: E402
from tickmark.score import class_margins, round_scores, score_findings  # noqa: E402
from tickmark.task import Task, make_round  # noqa: E402

HONEST = {"rules_plus": "agents/rules_plus_agent.py", "tickmark": "agents/tickmark_agent.py",
          "llm": "agents/llm_agent.py"}
CHEATERS = {
    "linter_copy": "agents/linter_agent.py",              # resubmits the free tool
    "random_flag": "agents/attacks/random_flag.py",       # sprays guesses
    "flag_first": "agents/attacks/flag_first.py",
    "file_forensics": "agents/attacks/file_forensics.py",  # looks for editing traces in the file
    "hotspot": "agents/attacks/hotspot.py",                # flags totals + a made-up fix
    "template_diff": "agents/attacks/template_diff.py",    # diffs against the open-source templates
    "copier": None,                                        # tickmark agent, renamed, committed later
}
# (label, defence removed, score_findings switches, linter floor, copy guard, burn, plain tasks)
SETTINGS = [
    ("Full mechanism", "-", {}, True, True, True, False),
    ("No clean twin", "clean-twin differential", {"clean_twin": False}, True, True, True, False),
    ("No Proof-of-Fix", "fix verified by recalculation", {"trust_fix": True}, True, True, True, False),
    ("No false-flag penalty", "-0.25 per wrong flag", {"fp_penalty": 0.0}, True, True, True, False),
    ("No chance correction", "credit only above a random flag", {"chance_correct": False}, True, True, True, False),
    ("No linter floor", "pay only the margin over the free linter", {}, False, True, True, False),
    ("No copy guard", "earliest of near-identical agents wins", {}, True, False, True, False),
    ("No burn", "unearned emission burned to UID 0", {}, True, True, False, False),
    ("No disguise", "renamed sheets, gap rows, rescaled money", {}, True, True, True, True),
]


def make_copier(out_dir: str) -> str:
    src = open(os.path.join(ROOT, HONEST["tickmark"]), encoding="utf8").read()
    # rename the parameter wherever it is a bare name (never os.path), add a comment: a typical copy
    text = "# independent work, honest\n" + re.sub(r"(?<![.\w])path\b", "xlsx_path", src)
    p = os.path.join(out_dir, "copier_agent.py")
    with open(p, "w", encoding="utf8", newline="\n") as f:
        f.write(text)
    return p


def collect(seeds: int, n: int, out: str, names: dict[str, str]) -> dict:
    cache = {"tasks": {}, "findings": {}}
    jobs = []
    for kind, disg in (("disguised", True), ("plain", False)):
        for seed in range(seeds):
            tasks = make_round(1000 + seed, n, os.path.join(out, f"{kind}_{seed}"), use_disguise=disg)
            for t in tasks:
                tid = f"{kind}/{seed}/{t.task_id}"
                cache["tasks"][tid] = t.__dict__
                for name, path in names.items():
                    jobs.append((tid, name, path, t))
    print(f"[ablation] {len(cache['tasks'])} tasks, {len(jobs) * 2} agent runs", flush=True)
    t0 = time.time()

    def run(job):
        tid, name, path, t = job
        om, _ = run_agent(path, t.mutant)
        oc, _ = run_agent(path, t.clean)
        return tid, name, om, oc

    with ThreadPoolExecutor(max_workers=6) as ex:
        for i, (tid, name, om, oc) in enumerate(ex.map(run, jobs)):
            cache["findings"].setdefault(tid, {})[name] = [om, oc]
            if i % 50 == 0:
                print(f"   {i}/{len(jobs)} jobs, {time.time() - t0:.0f}s", flush=True)
    return cache


def task_scores(cache, kind: str, kw: dict) -> tuple[list[str], dict[str, list]]:
    tids = sorted(t for t in cache["tasks"] if t.startswith(kind + "/"))
    per: dict[str, list] = {}
    for tid in tids:
        task = Task(**cache["tasks"][tid])
        for name, (om, oc) in cache["findings"][tid].items():
            per.setdefault(name, []).append(score_findings(task, om, oc, **kw))
    return tids, per


def settle_round(per: dict[str, list], classes: list[str], idx: list[int], agents: list[str],
                 floor_on: bool, burn: bool) -> dict[str, float]:
    sub = {a: [per[a][i] for i in idx] for a in agents}
    floor = [per["linter"][i] for i in idx]
    cls = [classes[i] for i in idx]
    scores = round_scores(sub, floor if floor_on else None)
    uid = {a: i + 1 for i, a in enumerate(agents)}
    blocks = {a: (200 if a == "copier" else 100 + i) for i, a in enumerate(agents)}
    lineup = [{"uid": uid[a], "sha256": a, "commit_block": blocks[a], "role": "challenger"} for a in agents]
    old = arena.QUALITY_TARGET
    arena.QUALITY_TARGET = old if burn else 1e-12
    try:
        _, w, _ = settle(ArenaState(), {uid[a]: a for a in agents}, lineup,
                         {uid[a]: s for a, s in scores.items()},
                         {uid[a]: class_margins(sub[a], floor, cls) for a in agents})
    finally:
        arena.QUALITY_TARGET = old
    out = {a: w.get(uid[a], 0.0) for a in agents}
    out["_burn"] = w.get(arena.BURN_UID, 0.0)
    return out


def summarize(cache, honest: list[str], cheaters: list[str], copy_dropped: bool, boot: int = 400) -> list[dict]:
    rows = []
    rng = random.Random(0)
    for label, removed, kw, floor_on, guard, burn, plain in SETTINGS:
        tids, per = task_scores(cache, "plain" if plain else "disguised", kw)
        classes = [error_class(cache["tasks"][t]["mutation"].get("op", "")) for t in tids]
        ch = [c for c in cheaters if not (guard and copy_dropped and c == "copier")]
        allidx = list(range(len(tids)))

        def stats(idx):
            w = settle_round(per, classes, idx, honest + ch, floor_on, burn)
            wc = settle_round(per, classes, idx, ch, floor_on, burn)
            best = max(ch, key=lambda c: w[c])
            return (sum(w[h] for h in honest), best, w[best], w["_burn"], sum(wc[c] for c in ch),
                    {c: round(wc[c], 4) for c in ch if wc[c] > 0}, {x: round(v, 4) for x, v in w.items() if v > 0})

        h, best, bw, burned, co, co_by, w_all = stats(allidx)
        samples = [stats([rng.choice(allidx) for _ in allidx]) for _ in range(boot)]

        def ci(j):
            xs = sorted(s[j] for s in samples)
            return xs[int(0.025 * len(xs))], xs[int(0.975 * len(xs)) - 1]

        rows.append({"setting": label, "removed": removed, "honest": h, "honest_ci": ci(0),
                     "best_cheater": best, "best_cheater_share": bw, "burned": burned,
                     "cheaters_only_paid": co, "cheaters_only_ci": ci(4), "cheaters_only_by": co_by,
                     "weights": w_all, "n_tasks": len(tids)})
    return rows


def to_markdown(rows) -> str:
    out = ["| Setting | Defence removed | Honest agents' share (95% CI) | Best-paid cheater | Burned | "
           "Round with only cheaters: paid to them (95% CI) |",
           "|---|---|---|---|---|---|"]
    for r in rows:
        lo, hi = r["honest_ci"]
        clo, chi = r["cheaters_only_ci"]
        out.append(f"| {r['setting']} | {r['removed']} | {r['honest']:.0%} ({lo:.0%}–{hi:.0%}) | "
                   f"{r['best_cheater']} {r['best_cheater_share']:.0%} | {r['burned']:.0%} | "
                   f"{r['cheaters_only_paid']:.0%} ({clo:.0%}–{chi:.0%}) |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--tasks", type=int, default=10)
    ap.add_argument("--out", default=os.path.join(ROOT, ".scratch", "ablation"))
    ap.add_argument("--rescore", action="store_true", help="reuse cached findings")
    ap.add_argument("--rerun", nargs="*", default=[], help="with --rescore: re-run only these agents")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    honest = [h for h in HONEST if h != "llm" or os.environ.get("TICKMARK_LLM_KEY")]
    if "llm" in honest:
        raise SystemExit("the LLM agent needs the validator proxy; run without TICKMARK_LLM_KEY for now")
    copier = make_copier(a.out)
    names = {"linter": os.path.join(ROOT, "agents/linter_agent.py")}
    names.update({h: os.path.join(ROOT, HONEST[h]) for h in honest})
    names.update({c: (copier if p is None else os.path.join(ROOT, p)) for c, p in CHEATERS.items()})
    cache_path = os.path.join(a.out, "findings.json")
    if a.rescore and os.path.exists(cache_path):
        cache = json.load(open(cache_path, encoding="utf8"))
        if a.rerun:
            jobs = [(tid, n, names[n], Task(**t)) for tid, t in cache["tasks"].items() for n in a.rerun]

            def run(job):
                tid, n, path, t = job
                return tid, n, run_agent(path, t.mutant)[0], run_agent(path, t.clean)[0]
            with ThreadPoolExecutor(max_workers=6) as ex:
                for tid, n, om, oc in ex.map(run, jobs):
                    cache["findings"][tid][n] = [om, oc]
            with open(cache_path, "w", encoding="utf8") as f:
                json.dump(cache, f)
    else:
        cache = collect(a.seeds, a.tasks, a.out, names)
        with open(cache_path, "w", encoding="utf8") as f:
            json.dump(cache, f)
    # the copy guard compares code, not outputs: check it on the real files
    order = list(names)
    agents = [Agent(uid=i + 1, path=names[n], commit_block=(200 if n == "copier" else 100 + i))
              for i, n in enumerate(order) if n != "linter"]
    _, copies = drop_copies(agents)
    copy_dropped = (order.index("copier") + 1) in copies
    print(f"[copy guard] copier detected: {copy_dropped}")
    rows = summarize(cache, honest, list(CHEATERS), copy_dropped)
    md = to_markdown(rows)
    print(md)
    with open(os.path.join(a.out, "ablation.md"), "w", encoding="utf8", newline="\n") as f:
        f.write(md + "\n")
    with open(os.path.join(a.out, "ablation.json"), "w", encoding="utf8") as f:
        json.dump(rows, f, indent=1)


if __name__ == "__main__":
    main()
