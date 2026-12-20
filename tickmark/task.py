"""One validator round: generate base models, disguise them, plant one error in each.

Every miner gets the same tasks in a round, so scores are comparable and opening many
UIDs buys no easier draws. Agents run in the validator's sandbox, so sharing the same
task does not let miners copy each other's answers.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
from dataclasses import asdict, dataclass

from .disguise import disguise
from .models import GENERATORS, HARD_GENERATORS
from .mutate import ALL_OPS, HARD_OPS, Mutation, plant
from .tiers import LADDER
from . import linter


@dataclass
class Task:
    task_id: str
    model: str
    clean: str
    mutant: str
    mutation: dict
    disguise: dict


def round_seed(block_hash: str, corpus_commit: str = "tickmark-pool-v0", salt: str = "") -> int:
    """Seed from the block hash. Without a salt every validator builds the same round; with a
    private salt (env TICKMARK_VALIDATOR_SALT) each validator's tasks are its own, so a miner
    cannot precompute them from the public chain. Honest validators still agree, because they
    measure the same skill on equally hard tasks."""
    return int(hashlib.sha256(f"{block_hash}:{corpus_commit}:{salt}".encode()).hexdigest()[:15], 16)


def make_round(seed: int, n_tasks: int, workdir: str, models: list[str] | None = None,
               ops: list[str] | None = None, use_disguise: bool = True, hard: bool = True,
               pool: list[str] | None = None, pool_share: float = 0.5, tier: str = "standard") -> list[Task]:
    """hard=True keeps only errors the free linter misses: the subnet pays for intelligence,
    so tasks a rule engine solves would only waste miners' and validators' compute.

    tier="hard" draws large monthly operating models (about 1,000-1,600 cells, more than a
    per-run LLM budget can read cell by cell) and semantic errors that stay consistent along a
    row (a dropped /12, a lookalike input, a forgotten product line, a reference to another
    line). Standard rounds are unchanged by it.

    tier="real" takes every base workbook from the pool (a validator's private pack or a
    real-world corpus) and draws from every error type, standard and semantic. Real workbooks
    bring their own decoys: odd but intended formulas, and errors of their own, which the clean
    twin keeps too, so flagging them costs nothing and earns nothing."""
    if tier not in LADDER:
        raise ValueError(f"unknown tier {tier!r}")
    if tier == "real":
        if not pool:
            raise ValueError("tier 'real' needs a pool of workbooks")
        pool_share = 1.0
    os.makedirs(workdir, exist_ok=True)
    rng = random.Random(seed)
    gens = HARD_GENERATORS if tier == "hard" else GENERATORS
    models = models or sorted(gens)
    if not ops and tier == "hard":
        ops = HARD_OPS
    elif not ops and tier == "real":
        ops = list(dict.fromkeys(ALL_OPS + HARD_OPS))
    tasks: list[Task] = []
    attempts = 0
    while len(tasks) < n_tasks and attempts < n_tasks * 5:
        attempts += 1
        i = len(tasks)
        base = os.path.join(workdir, f"t{i}_base.xlsx")
        clean = os.path.join(workdir, f"t{i}_clean.xlsx")
        mutant = os.path.join(workdir, f"t{i}_mutant.xlsx")
        if pool and rng.random() < pool_share:            # private pack / real-world corpus
            src = rng.choice(pool)
            name = "pool:" + hashlib.sha256(os.path.basename(src).encode()).hexdigest()[:8]
            shutil.copy(src, base)
        else:
            name = rng.choice(models)
            gens[name](random.Random(rng.randrange(1 << 31)), base)
        if use_disguise:
            info = disguise(base, clean, rng)
        else:
            shutil.copy(base, clean)
            info = {}
        m: Mutation | None = None
        op = rng.choice(ops or ALL_OPS)      # balance error types across the round
        for _ in range(8):
            m = plant(clean, mutant, rng, ops=[op])
            if m is None or not hard or not _linter_catches_any(clean, mutant, m.cells or [m.cell]):
                break
            m = None
        if m is None:
            continue
        tasks.append(Task(f"t{i}", name, clean, mutant, m.as_dict(), info))
    with open(os.path.join(workdir, "answer_key.json"), "w", encoding="utf8") as f:
        json.dump([asdict(t) for t in tasks], f, indent=1, default=str)
    return tasks


def _linter_catches(clean: str, mutant: str, cell: str) -> bool:
    on_clean = {f["cell"] for f in linter.audit(clean)}
    return any(f["cell"] == cell and cell not in on_clean for f in linter.audit(mutant))


def _linter_catches_any(clean: str, mutant: str, cells: list[str]) -> bool:
    on_clean = {f["cell"] for f in linter.audit(clean)}
    return any(f["cell"] in cells and f["cell"] not in on_clean for f in linter.audit(mutant))
