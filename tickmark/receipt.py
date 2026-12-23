"""Round receipts: what a validator publishes so anyone can check its weights without trusting it.

Before any agent runs, the validator puts sha256(answer key + nonce) on chain. The answer key lists
every planted error and the hashes of the exact workbooks. After the round it writes a receipt
with the answer key, the nonce, every agent's per-task score and the arena state it started from.

    python -m tickmark verify receipts/round_<block>.json

re-checks the answer key against the on-chain digest, then recomputes the round scores, the crown
decision and the u16 weight vector from the receipt alone and diffs them with what was sent.
What it cannot check without the workbooks is the per-task score itself; for public-pool rounds
the workbooks can be rebuilt from the seed and rescored with `score_findings`.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import asdict
from types import SimpleNamespace

from .arena import ArenaState, settle
from .score import class_margins, round_scores

U16_MAX = 65535
ANSWER_PREFIX = "tm-answers:"


def file_sha(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def answer_key(tasks) -> list[dict]:
    """The planted errors, bound to the exact bytes of each task's workbooks."""
    return [{"id": t.task_id, "op": t.mutation.get("op"),
             "cells": t.mutation.get("cells") or [t.mutation.get("cell")],
             "impact": round(float(t.mutation.get("impact", 0.0)), 9),
             "mutant_sha256": file_sha(t.mutant), "clean_sha256": file_sha(t.clean)} for t in tasks]


def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def answer_digest(key: list[dict], nonce: str) -> str:
    return hashlib.sha256(_canon(key) + nonce.encode()).hexdigest()


def new_nonce() -> str:
    return secrets.token_hex(16)


def commitment_text(round_block: int, digest: str) -> str:
    """What the validator writes on chain before the round (fits a 128-byte Raw field)."""
    return f"{ANSWER_PREFIX}{round_block}:{digest}"


def full_weight_vector(uids: list[int], weights: dict[int, float]) -> dict[int, float]:
    vec = {int(u): max(0.0, float(weights.get(u, 0.0))) for u in uids}
    s = sum(vec.values())
    return {u: (w / s if s > 0 else 0.0) for u, w in vec.items()}


def to_u16(vec: dict[int, float]) -> dict[int, int]:
    """The chain's encoding: scale so the largest weight is 65535, round, drop zeros
    (the same rule as bittensor.intents.weights.normalize)."""
    top = max(vec.values(), default=0.0)
    if top <= 0:
        return {}
    out = {u: round(w / top * U16_MAX) for u, w in sorted(vec.items())}
    return {u: v for u, v in out.items() if v}


def build(*, netuid: int, round_block: int, block_hash: str, tasks, nonce: str, digest: str,
          state_before: ArenaState, report: dict, uids: list[int], weights: dict[int, float],
          answer_tx: dict | None = None, weights_tx: dict | None = None) -> dict:
    vec = full_weight_vector(uids, weights)
    return {
        "version": 1, "netuid": netuid, "round_block": round_block, "block_hash": block_hash,
        "answer_digest": digest, "answer_nonce": nonce, "answer_commitment": commitment_text(round_block, digest),
        "answer_tx": answer_tx, "answer_key": answer_key(tasks), "classes": report["classes"],
        "state_before": asdict(state_before), "lineup": report["lineup"],
        "current": {str(u): s for u, s in report["current"].items()},
        "per_task": {str(k): v for k, v in report["per_task"].items()},
        "decision": report["decision"], "uids": list(uids),
        "weights": {str(u): w for u, w in vec.items() if w > 0},
        "weights_u16": {str(u): v for u, v in to_u16(vec).items()}, "weights_tx": weights_tx,
    }


def verify(r: dict) -> dict:
    """Recompute everything a receipt claims. Returns {"ok": bool, "checks": {name: (ok, detail)}}."""
    checks = {}
    d = answer_digest(r["answer_key"], r["answer_nonce"])
    checks["answer key matches the digest committed before the round"] = (
        d == r["answer_digest"] and r["answer_commitment"] == commitment_text(r["round_block"], d), d[:16])

    def ts(rows):
        return [SimpleNamespace(raw=float(a), weight=float(b)) for a, b in rows]

    floor = ts(r["per_task"]["linter"])
    per = {int(u): ts(v) for u, v in r["per_task"].items() if u != "linter"}
    scores = round_scores(per, floor) if per else {}
    by_class = {u: class_margins(ss, floor, r["classes"]) for u, ss in per.items()}
    sb = dict(r["state_before"])
    state = ArenaState(sb.get("champion_uid"), sb.get("champion_sha"), sb.get("evaluated", {}), sb.get("round", 0),
                       record=sb.get("record", {}))
    current = {int(u): s for u, s in r["current"].items()}
    _, weights, decision = settle(state, current, r["lineup"], scores, by_class)
    checks["crown decision"] = (decision["champion"] == r["decision"]["champion"]
                                and decision["dethroned"] == r["decision"]["dethroned"],
                                f"champion {decision['champion']}")
    vec = full_weight_vector(r["uids"], weights)
    claimed = {int(u): w for u, w in r["weights"].items()}
    diff = max((abs(vec.get(u, 0.0) - claimed.get(u, 0.0)) for u in set(vec) | set(claimed)), default=0.0)
    checks["weights"] = (diff < 1e-9, f"max_weight_diff {diff:.2e}")
    u16 = to_u16(vec)
    sent = {int(u): v for u, v in r["weights_u16"].items()}
    checks["u16 vector sent to chain"] = (u16 == sent, f"{len(u16)} non-zero entries")
    return {"ok": all(ok for ok, _ in checks.values()), "checks": checks,
            "burned_share": decision["burned_share"], "champion": decision["champion"]}


def main(path: str) -> int:
    with open(path, encoding="utf8") as f:
        r = json.load(f)
    out = verify(r)
    for name, (ok, detail) in out["checks"].items():
        print(f"{'MATCH   ' if ok else 'MISMATCH'} {name}  ({detail})")
    tx = (r.get("weights_tx") or {}).get("extrinsic_id")
    if tx:
        print(f"         weights extrinsic {tx}: compare weights_u16 with the chain's revealed weights")
    print("VERIFIED" if out["ok"] else "FAILED")
    return 0 if out["ok"] else 1
