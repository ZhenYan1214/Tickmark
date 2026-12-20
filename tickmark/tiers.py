"""Task difficulty that follows the champion.

A frontier model already solves most standard tasks (see the LLM scorecard in DESIGN.md), and
a benchmark everyone aces ranks no one. So the validator climbs a ladder of task tiers:

  standard  generated models, one planted error
  hard      large monthly operating models (900-1,600 cells), semantic errors
  real      real-world workbooks from the validator's pool, every error type

When the champion fully solves (raw score >= SOLVED) at least SATURATED of a round's tasks for
STREAK rounds in a row, the next round moves one tier up. It never moves down: the crown
already falls if the champion stops beating the free linter, and easier tasks would only
reward agents for what the subnet has already learned. "real" needs a pool (TICKMARK_POOL).
"""
from __future__ import annotations

LADDER = ("standard", "hard", "real")
SOLVED = 0.9
SATURATED = 0.8
STREAK = 3


def available(has_pool: bool) -> list[str]:
    return [t for t in LADDER if t != "real" or has_pool]


def solved_share(rows: list) -> float:
    """rows: the champion's per-task [raw, weight] pairs from the round report."""
    if not rows:
        return 0.0
    return sum(1 for raw, _ in rows if raw >= SOLVED) / len(rows)


def update(tier: str, streak: int, share: float, has_pool: bool) -> tuple[str, int, bool]:
    """Returns (next tier, saturated-round streak, moved up)."""
    ladder = available(has_pool)
    streak = streak + 1 if share >= SATURATED else 0
    i = ladder.index(tier) if tier in ladder else 0
    if streak >= STREAK and i + 1 < len(ladder):
        return ladder[i + 1], 0, True
    return ladder[i], streak, False
