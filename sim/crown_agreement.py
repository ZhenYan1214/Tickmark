"""Do three validators end up crowning the same, stronger agent when agents are noisy?

    python sim/crown_agreement.py [--trials 500]

Runs the shipped `arena.settle` and `arena.runners_up`. Two LLM agents of slightly different skill
play the same tasks on three validators, with independent answers on each, as on NetUID 751 in
round 8722080, where one validator of three crowned the weaker agent. The skill numbers are
assumptions close to that round: each task is easy or hard for an agent (solve rates below).
"""
import argparse
import json
import os
import random
import sys
from dataclasses import asdict
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tickmark import arena  # noqa: E402
from tickmark.score import class_margins, round_scores  # noqa: E402

STRONG, WEAK = 3, 4                                    # uids
SKILL = {STRONG: (0.12, 0.97, 0.20), WEAK: (0.20, 0.93, 0.30)}   # P(hard), P(solve easy), P(solve hard)
CODE = {STRONG: "strong", WEAK: "weak"}
CLASSES = ["reference", "logic", "input", "filled"]
SHOW = (1, 5, 10, 20)


def simulate(rematch: bool, n_tasks: int, trials: int, seed: int = 1):
    rng, rounds = random.Random(seed), max(SHOW)
    right, agree = [0.0] * rounds, [0] * rounds
    for _ in range(trials):
        states = [arena.ArenaState() for _ in range(3)]
        for r in range(rounds):
            tasks = [(rng.uniform(0.45, 1), rng.choice(CLASSES),
                      {u: (ph if rng.random() < hard else pe) for u, (hard, pe, ph) in SKILL.items()})
                     for _ in range(n_tasks)]
            classes = [c for _, c, _ in tasks]
            floor = [SimpleNamespace(raw=0.0, weight=w) for w, _, _ in tasks]
            for v, st in enumerate(states):
                champ = st.champion_uid
                if champ is None:
                    lineup = {STRONG: "challenger", WEAK: "challenger"}
                else:
                    lineup = {champ: "champion", **{u: "rematch" for u in arena.runners_up(st, CODE) if rematch}}
                per = {u: [SimpleNamespace(raw=float(rng.random() < p[u]), weight=w) for w, _, p in tasks]
                       for u in lineup}
                meta = [{"uid": u, "sha256": CODE[u], "commit_block": u, "role": role} for u, role in lineup.items()]
                new, _, _ = arena.settle(st, CODE, meta, round_scores(per, floor),
                                         {u: class_margins(s, floor, classes) for u, s in per.items()})
                states[v] = arena.ArenaState(**json.loads(json.dumps(asdict(new))))   # as saved to disk
            crowned = [s.champion_uid for s in states]
            right[r] += crowned.count(STRONG) / 3
            agree[r] += len(set(crowned)) == 1
    return [right[i - 1] / trials for i in SHOW], [agree[i - 1] / trials for i in SHOW]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--trials", type=int, default=500)
    a = p.parse_args()
    print(f"after round:                {'  '.join(f'{r:>4}' for r in SHOW)}")
    for label, rematch, n in (("no rematch, 8 tasks", False, 8), ("rematch, 8 tasks", True, 8),
                              ("rematch, 12 tasks", True, 12)):
        right, agree = simulate(rematch, n, a.trials)
        print(f"{label:20} right  {'  '.join(f'{x:4.2f}' for x in right)}")
        print(f"{'':20} agree  {'  '.join(f'{x:4.2f}' for x in agree)}")
