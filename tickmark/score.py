"""Scoring: Clean Twin differential, Proof-of-Fix, Materiality Weighting, Linter Floor.

No LLM judges anything here, so scoring cannot be prompt-injected.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import refs
from .fixcheck import proof_of_fix
from .refs import Book

RANK_DISCOUNT = [1.0, 0.8, 0.6, 0.5, 0.4]
FP_PENALTY = 0.25          # 4 wrong flags cancel a top-ranked hit: spraying guesses earns 0
MATERIALITY = 0.05          # an error moving a bottom line by >= 5% gets full weight


def materiality_weight(impact: float) -> float:
    return 0.25 + 0.75 * min(1.0, impact / MATERIALITY)


def _norm_cell(cell: str, sheets: list[str]) -> str | None:
    if not isinstance(cell, str) or "!" not in cell:
        return None
    s, coord = cell.rsplit("!", 1)
    s = s.strip("'")
    match = next((x for x in sheets if x.lower() == s.lower()), None)
    if match is None:
        return None
    try:
        return refs.key(match, coord.strip())
    except Exception:
        return None


@dataclass
class TaskScore:
    hit: bool
    exact: bool
    fixed: bool
    rank: int | None
    false_positives: int
    raw: float               # 0..1 before materiality and the linter floor
    weight: float

    def as_dict(self):
        return self.__dict__.copy()


def score_findings(task, on_mutant: list[dict], on_clean: list[dict], k: int = 5,
                   verify_fix: bool = True, fp_penalty: float = FP_PENALTY,
                   clean_twin: bool = True, chance_correct: bool = True,
                   trust_fix: bool = False) -> TaskScore:
    """Score one agent on one task. The keyword switches exist for the ablation study
    (sim/ablation.py): each turns one defence off. Validators always use the defaults."""
    mut = task.mutation
    book = Book.load(task.mutant)
    sheets = book.sheets
    targets = set(mut.get("cells") or [mut["cell"]])
    near = set()
    for t_ in targets:
        near |= book.prec.get(t_, set()) | book.dep.get(t_, set())
    near -= targets

    clean_flags = {c for c in (_norm_cell(f.get("cell"), sheets) for f in on_clean[:k]) if c} if clean_twin else set()
    hit = exact = fixed = False
    rank = None
    credit = 0.0
    fps = 0
    for i, f in enumerate(on_mutant[:k]):
        c = _norm_cell(f.get("cell"), sheets)
        if c is None or c in clean_flags:
            continue                               # also flagged on the clean twin: neutral
        if not hit and (c in targets or c in near):
            hit, exact, rank = True, c in targets, i
            credit = (1.0 if exact else 0.5) * RANK_DISCOUNT[min(i, len(RANK_DISCOUNT) - 1)]
            if exact and trust_fix and f.get("fix") not in (None, ""):
                fixed = True                         # ablation only: any fix text counts
            elif exact and verify_fix and f.get("fix") not in (None, ""):
                run = sorted(targets) if len(targets) > 1 else None
                fixed, _ = proof_of_fix(task.clean, task.mutant, c, f["fix"], fill=run)
        elif c not in targets and c not in near:
            fps += 1
    # Chance correction: a filled-down error covers many cells, so a blind guess often lands
    # in it. Location earns only what beats a random flag; a verified fix is never luck.
    n_cells = max(1, len(book.formulas) + len(book.constants))
    p_rand = min(0.95, (len(targets) + 0.5 * len(near)) / n_cells) if chance_correct else 0.0
    loc = max(0.0, (credit - p_rand) / (1 - p_rand))
    fix_part = RANK_DISCOUNT[min(rank, len(RANK_DISCOUNT) - 1)] if fixed else 0.0
    raw = max(0.0, 0.5 * loc + 0.5 * fix_part - fp_penalty * fps)
    return TaskScore(hit, exact, fixed, rank, fps, raw, materiality_weight(mut["impact"]))


def round_scores(per_task: dict[str, list[TaskScore]], floor: list[TaskScore] | None) -> dict[str, float]:
    """Score per miner: the materiality-weighted mean of (miner raw - linter raw) on the same
    tasks, floored at 0 only after averaging. Losing to the free linter on one workbook cancels
    winning on another, so an agent that is no better than the linter overall earns exactly 0.
    floor=None scores against nothing (ablation only)."""
    out = {}
    for miner, scores in per_task.items():
        ref = floor if floor is not None else [None] * len(scores)
        total_w = sum(t.weight for t in scores) or 1.0
        s = sum(t.weight * (t.raw - (f.raw if f is not None else 0.0)) for t, f in zip(scores, ref))
        out[miner] = max(0.0, s / total_w)
    return out


def class_margins(scores: list[TaskScore], floor: list[TaskScore], classes: list[str]) -> dict[str, list[float]]:
    """Per error class: [weighted mean margin over the linter, number of tasks]. The arena's tail
    gate uses it so a challenger cannot win by trading one class of error for another."""
    acc: dict[str, list[float]] = {}
    for t, f, c in zip(scores, floor, classes):
        a = acc.setdefault(c, [0.0, 0.0, 0])
        a[0] += t.weight * (t.raw - f.raw)
        a[1] += t.weight
        a[2] += 1
    return {c: [a[0] / (a[1] or 1.0), a[2]] for c, a in acc.items()}


def weights_from_scores(scores: dict[str, float], power: float = 3.0) -> dict[str, float]:
    """Winner-takes-most: weights proportional to score^power."""
    p = {m: max(0.0, s) ** power for m, s in scores.items()}
    z = sum(p.values())
    return {m: (v / z if z else 0.0) for m, v in p.items()}
