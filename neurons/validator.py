"""Tickmark validator: one arena round every N blocks, then set weights.

    python -m neurons.validator --wallet validator1 --hotkey default --netuid 123 --network test

Each round:
  1. round block = the last multiple of --interval-blocks at or below the head; every honest
     validator picks the same one, so they derive the same tasks (unless they add a salt).
  2. read the metagraph; keep commitments published at or before the round block (a miner
     cannot react to a round's tasks with a new commit in the same round).
  3. download each agent (https only, 200 KB cap, timeout, sha256 checked, cached by hash).
  4. seed = round_seed(block hash of the round block), mixed with TICKMARK_VALIDATOR_SALT if set.
  5. make the tasks at the current tier (standard, hard, real: it climbs when the champion
     saturates one, see tickmark/tiers.py; TICKMARK_TIER pins it, TICKMARK_POOL adds real
     workbooks), then, before any agent runs, write sha256(answer key + nonce) on chain from the
     validator hotkey: the planted errors are fixed before anyone's output is seen.
  6. run the champion-challenger arena, save the arena state.
  7. set weights over every UID (missing UIDs get 0) via bt.SetWeights, which takes the
     commit-reveal path by itself when the subnet has it on. When no agent beats the free linter
     the whole vector goes to the owner's UID 0, i.e. the emission is burned.
  8. write receipts/round_<block>.json (answer key, nonce, per-task scores, state) so anyone can
     run `python -m tickmark verify` on it, and append one line to logs/validator.jsonl.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from contextlib import nullcontext

from neurons.chain import Chain, TxResult
from neurons.fetch import AgentRejected, fetch_agent
from tickmark import arena, receipt, tiers
from tickmark.corpus import load_pool
from tickmark.arena import Agent, ArenaState
from tickmark.receipt import ANSWER_PREFIX, full_weight_vector  # noqa: F401  (re-exported)
from tickmark.task import make_round, round_seed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALT_ENV = "TICKMARK_VALIDATOR_SALT"


def derive_seed(block_hash: str, salt: str | None) -> int:
    """Public seed from the block hash. A private salt makes this validator's tasks unpredictable
    even to someone who knows the block hash, at the cost of validators disagreeing a little more
    (Yuma averages it out); the salt itself is never logged."""
    seed = round_seed(block_hash)
    if not salt:
        return seed
    return int(hashlib.sha256(f"{seed}:{salt}".encode()).hexdigest()[:15], 16)


def round_block_for(head: int, interval: int) -> int:
    return head - head % interval


def llm_proxy_from_env():
    """Hook for the validator-side LLM proxy (tickmark.llm_proxy). Agents never see the real key:
    each sandboxed run gets a one-time, budgeted token for a local proxy instead. Configured from
    .env or the environment: TICKMARK_LLM_PROVIDER=anthropic with ANTHROPIC_API_KEY (Claude), or
    TICKMARK_LLM_UPSTREAM_URL / TICKMARK_LLM_UPSTREAM_KEY for an OpenAI-compatible endpoint.
    Otherwise agents get no LLM."""
    from tickmark.llm_proxy import DEFAULT_BUDGET, LLMProxy, provider
    budget = int(os.environ.get("TICKMARK_LLM_BUDGET", DEFAULT_BUDGET))
    if provider() == "anthropic":
        return LLMProxy.from_env(budget=budget)
    url, key = os.environ.get("TICKMARK_LLM_UPSTREAM_URL"), os.environ.get("TICKMARK_LLM_UPSTREAM_KEY")
    if not (url and key):
        return nullcontext(None)
    return LLMProxy(url, key, os.environ.get("TICKMARK_LLM_MODEL", ""), budget=budget)


def say(msg: str) -> None:
    """Progress for whoever is watching; stderr, so stdout stays one JSON line per round."""
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def already_done(receipts_dir: str | None, round_block: int) -> bool:
    """True when this validator already set weights for this round. Running it again would commit a
    second answer digest and replace the receipt of the round that is on chain."""
    path = os.path.join(receipts_dir or os.path.join(ROOT, "receipts"), f"round_{round_block}.json")
    try:
        with open(path, encoding="utf8") as f:
            return bool((json.load(f).get("weights_tx") or {}).get("success"))
    except (OSError, ValueError):
        return False


def collect_agents(snap, round_block: int, cache_dir: str, allow_file: bool = False):
    agents, rejected = [], {}
    for uid, c in sorted(snap.commits.items()):
        if c.data.startswith(ANSWER_PREFIX):
            continue                                  # a validator's answer-key digest, not an agent
        if c.block > round_block:
            rejected[uid] = "committed after the round block; eligible next round"
            continue
        try:
            path, sha = fetch_agent(c.data, cache_dir, allow_file=allow_file)
        except AgentRejected as e:
            rejected[uid] = str(e)
            continue
        agents.append(Agent(uid=uid, path=path, commit_block=c.block, sha256=sha))
    return agents, rejected


def run_once(chain: Chain, netuid: int, *, n_tasks: int = 12, interval: int = 360,
             round_block: int | None = None, state_path: str | None = None,
             cache_dir: str | None = None, log_path: str | None = None, dry_run: bool = False,
             salt: str | None = None, keep_tasks: bool = False, allow_file: bool = False,
             network: str = "", receipts_dir: str | None = None) -> dict:
    """One full round. `allow_file` is for the test suite only (file:// agent URLs)."""
    t0 = time.time()
    state_path = state_path or os.path.join(ROOT, "state", f"arena_{netuid}.json")
    cache_dir = cache_dir or os.path.join(ROOT, ".agents_cache")
    log_path = log_path or os.path.join(ROOT, "logs", "validator.jsonl")
    receipts_dir = receipts_dir or os.path.join(ROOT, "receipts")
    for p in (os.path.dirname(state_path), os.path.dirname(log_path), receipts_dir):
        os.makedirs(p, exist_ok=True)

    if round_block is None:
        round_block = round_block_for(chain.head(), interval)
    block_hash = chain.block_hash(round_block)
    seed = derive_seed(block_hash, salt)
    snap = chain.snapshot(netuid)
    agents, rejected = collect_agents(snap, round_block, cache_dir, allow_file=allow_file)

    say(f"round {round_block}: {len(agents)} agents, {len(rejected)} rejected; making {n_tasks} tasks")
    workdir = tempfile.mkdtemp(prefix=f"tm_round_{round_block}_")
    try:
        # Task tier: TICKMARK_TIER pins one; otherwise it follows the champion (tickmark/tiers.py).
        pool = load_pool(os.environ["TICKMARK_POOL"]) if os.environ.get("TICKMARK_POOL") else None
        state = ArenaState.load(state_path)
        pinned = os.environ.get("TICKMARK_TIER")
        tier = pinned or (state.tier if state.tier in tiers.available(bool(pool)) else "standard")
        tasks = make_round(seed, n_tasks, workdir, tier=tier, pool=pool)
        nonce = receipt.new_nonce()
        digest = receipt.answer_digest(receipt.answer_key(tasks), nonce)
        answer_tx = None if dry_run else chain.set_commitment(
            netuid, receipt.commitment_text(round_block, digest)).as_dict()
        with llm_proxy_from_env() as proxy:
            say(f"{len(tasks)} {tier} tasks ready; running the agents")
            new_state, weights, report = arena.run_round(
                state, agents, tasks, proxy=proxy, progress=lambda i, n: say(f"  scored task {i}/{n}"))
            llm_tokens = proxy.total_tokens if proxy is not None else 0
        champ_rows = report["per_task"].get(str(report["champion"]), []) if report["champion"] is not None else []
        share = tiers.solved_share(champ_rows)
        if not pinned:
            new_state.tier, new_state.tier_streak, tier_up = tiers.update(tier, state.tier_streak, share, bool(pool))
        else:
            tier_up = False
        new_state.save(state_path)
        vec = full_weight_vector(snap.uids, weights)
        commit_reveal = None
        if dry_run:
            tx = None
        elif not any(w > 0 for w in vec.values()):
            tx = TxResult(False, "empty weight vector (the burn UID is not on this subnet); weights not set").as_dict()
        else:
            try:
                commit_reveal = chain.commit_reveal_enabled(netuid)
            except Exception as e:                   # informational only
                commit_reveal = f"unknown: {type(e).__name__}"
            say("setting weights on chain")
            tx = chain.set_weights(netuid, vec).as_dict()
        rec = receipt.build(netuid=netuid, round_block=round_block, block_hash=block_hash, tasks=tasks,
                            nonce=nonce, digest=digest, state_before=state, report=report,
                            uids=snap.uids, weights=weights, answer_tx=answer_tx, weights_tx=tx)
        receipt_path = os.path.join(receipts_dir, f"round_{round_block}.json")
        with open(receipt_path, "w", encoding="utf8", newline="\n") as f:
            json.dump(rec, f, indent=1, default=str)
    finally:
        if not keep_tasks:
            shutil.rmtree(workdir, ignore_errors=True)

    line = {
        "ts": round(t0, 1), "network": network, "netuid": netuid,
        "round_block": round_block, "block_hash": block_hash, "seed": seed, "salted": bool(salt), "tier": tier,
        "champion_solved": round(share, 3), "next_tier": new_state.tier if not pinned else tier, "tier_up": tier_up,
        "n_tasks": len(tasks), "tasks": [{"id": t.task_id, "model": t.model, "op": t.mutation.get("op")} for t in tasks],
        "agents": {a.uid: a.sha256[:16] for a in agents}, "rejected": rejected,
        "copies": report["copies"], "ran": report["ran"], "scores": report["scores"],
        "champion": report["champion"], "dethroned": report["dethroned"],
        "paid_share": report["decision"]["paid_share"], "burned_share": report["decision"]["burned_share"],
        "answer_digest": digest, "answer_tx": answer_tx, "receipt": os.path.relpath(receipt_path, ROOT),
        "weights": {u: round(w, 6) for u, w in vec.items() if w > 0},
        "commit_reveal": commit_reveal, "dry_run": dry_run, "tx": tx,
        "agent_runs": report["agent_runs"], "llm_tokens": llm_tokens,
        "est_llm_usd": round(arena.cost_per_round(len(tasks), len(report["ran"]) + 1), 4),
        "seconds": round(time.time() - t0, 1),
    }
    with open(log_path, "a", encoding="utf8", newline="\n") as f:
        f.write(json.dumps(line, default=str) + "\n")
    ranked = sorted(report["scores"].items(), key=lambda kv: -kv[1])
    say(f"done in {line['seconds']}s: champion UID {report['champion']}; "
        + ", ".join(f"UID {u} {s:.3f}" for u, s in ranked)
        + ("; dry run, nothing sent" if dry_run else f"; weights set: {bool(tx and tx.get('success'))}"))
    return line


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Tickmark validator")
    p.add_argument("--netuid", type=int, required=True)
    p.add_argument("--network", choices=["test", "local"], default="test")
    p.add_argument("--wallet", required=True)
    p.add_argument("--hotkey", default="default")
    p.add_argument("--wallet-path", default=None)
    p.add_argument("--tasks", type=int, default=12)
    p.add_argument("--interval-blocks", type=int, default=360, help="one round per this many blocks")
    p.add_argument("--once", action="store_true", help="run one round now and exit")
    p.add_argument("--dry-run", action="store_true", help="compute everything, skip set_weights")
    p.add_argument("--state", default=None, help="arena state file (default state/arena_<netuid>.json)")
    p.add_argument("--log", default=None, help="JSONL log (default logs/validator.jsonl)")
    p.add_argument("--receipts", default=None, help="receipt directory (default receipts/)")
    p.add_argument("--keep-tasks", action="store_true", help="keep the round's workbooks for inspection")
    a = p.parse_args(argv)

    from neurons.chain import BittensorChain
    chain = BittensorChain(a.network, a.wallet, a.hotkey, a.wallet_path)
    salt = os.environ.get(SALT_ENV) or None
    kw = dict(n_tasks=a.tasks, interval=a.interval_blocks, state_path=a.state, log_path=a.log,
              dry_run=a.dry_run, salt=salt, keep_tasks=a.keep_tasks, network=a.network,
              receipts_dir=a.receipts)
    if a.once:
        head = chain.head()
        rb = round_block_for(head, a.interval_blocks)
        if already_done(a.receipts, rb):
            wait = (rb + a.interval_blocks - head) * 12 // 60 + 1
            say(f"round {rb} is already on chain for this validator; next round in about {wait} minutes")
            return 0
        kw["round_block"] = rb
        print(json.dumps(run_once(chain, a.netuid, **kw), default=str), flush=True)
        return 0
    last = None
    while True:
        rb = round_block_for(chain.head(), a.interval_blocks)
        if rb == last or already_done(a.receipts, rb):
            chain.wait_for_block(rb + a.interval_blocks)
            continue
        try:
            print(json.dumps(run_once(chain, a.netuid, round_block=rb, **kw), default=str), flush=True)
        except Exception as e:                      # keep validating; the next round retries
            print(json.dumps({"round_block": rb, "error": f"{type(e).__name__}: {e}"}), flush=True)
        last = rb


if __name__ == "__main__":
    sys.exit(main())
