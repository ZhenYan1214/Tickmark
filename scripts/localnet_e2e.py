"""End-to-end Tickmark on a local subtensor chain: create the subnet, register a validator and
labelled miners, commit agents, run validator rounds, set weights, read them back, verify receipts.

    docker run -d --name tm_localnet -p 9944:9944 -p 9945:9945 ghcr.io/opentensor/subtensor-localnet:devnet-ready
    python scripts/localnet_e2e.py                    # run inside WSL/Linux (bittensor-core)

Keys come from the chain's built-in development accounts (//Alice, //Bob, //Charlie, which the
local chain funds at genesis) plus derived hotkeys. They exist only on this throwaway chain and are
kept in .scratch/, never in the repo. Every transaction and read-back is appended to
proof/localnet/run.jsonl; validator receipts go to proof/localnet/receipts/.

Agent URLs are file:// paths here, because nothing is pushed to a public host yet. On testnet they
are pinned https URLs; that is the only difference in the miner and validator code paths.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import bittensor as bt  # noqa: E402
from bittensor.sp_core import Keypair  # noqa: E402

from neurons import miner_commit, validator  # noqa: E402
from neurons.chain import BittensorChain, _tx  # noqa: E402
from tickmark import receipt  # noqa: E402

WALLETS = os.path.join(ROOT, ".scratch", "localnet_wallets")
OUT = os.path.join(ROOT, "proof", "localnet")
MINERS = [  # hotkey, agent, role, sealed
    ("m1", "agents/rules_plus_agent.py", "honest: rules", False),
    ("m2", "agents/tickmark_agent.py", "honest: reference champion", False),
    ("m3", "agents/linter_agent.py", "cheat: resubmits the free linter", False),
    ("m4", "agents/attacks/random_flag.py", "cheat: random flags", False),
    ("m5", None, "cheat: renamed copy of m1, committed later", False),
    ("m6", "agents/attacks/hotspot.py", "cheat: flags totals; commitment timelocked", True),
]


def log(event: str, **kw):
    os.makedirs(OUT, exist_ok=True)
    rec = {"ts": round(time.time(), 1), "event": event, **kw}
    with open(os.path.join(OUT, "run.jsonl"), "a", encoding="utf8", newline="\n") as f:
        f.write(json.dumps(rec, default=str) + "\n")
    print(json.dumps(rec, default=str)[:400], flush=True)
    return rec


def dev_wallet(name: str, cold_uri: str, hot: str, hot_uri: str) -> bt.Wallet:
    w = bt.Wallet(name, hot, path=WALLETS)
    w._set_coldkey(Keypair.create_from_uri(cold_uri), False, True, False, None)
    w._set_hotkey(Keypair.create_from_uri(hot_uri), False, True, False, None)
    return w


def ex(sub, intent, wallet, what: str, **extra):
    r = sub.execute(intent, wallet)
    t = _tx(r)
    log(what, ok=t.success, extrinsic=t.extrinsic_id, block_hash=t.block_hash,
        error=t.error_code, message=t.message[:200], data=getattr(r, "data", None) or None, **extra)
    return r, t


def ex_or_raw(sub, intent, raw_call, wallet, what: str, **extra):
    """Run an SDK intent; if its preflight reads storage this older localnet runtime lacks
    (the public localnet images are spec 424, testnet is 508), send the equivalent raw call."""
    try:
        return ex(sub, intent, wallet, what, **extra)
    except Exception as e:
        if "StorageFunctionNotFound" not in type(e).__name__ + str(e):
            raise
        # The SDK sends registrations through MEV Shield, whose encrypted carrier cannot land in
        # time on fast-block localnet. Its offline-signing path (prepare_call + submit_signature,
        # the one hardware/QR wallets use) submits the same call in the clear.
        unsigned = sub.prepare_call(raw_call, address=wallet.coldkey.ss58_address)
        r = sub.submit_signature(unsigned, wallet.coldkey.sign(bytes(unsigned.payload)))
        t = _tx(r)
        log(what, ok=t.success, extrinsic=t.extrinsic_id, block_hash=t.block_hash, error=t.error_code,
            message=t.message[:200], via="raw call, offline-signed (SDK preflight needs a newer runtime)",
            **extra)
        return r, t


def offline_signed(sub, call, keypair):
    unsigned = sub.prepare_call(call, address=keypair.ss58_address)
    return _tx(sub.submit_signature(unsigned, keypair.sign(bytes(unsigned.payload))))


class LocalChain(BittensorChain):
    """The validator's chain wrapper, unchanged except for one localnet fallback: the SDK's
    SetWeights preflight reads storage the older localnet runtime lacks, so the same u16 vector
    (receipt.to_u16, identical to the SDK's encoding) is sent as a plain set_weights call,
    signed by the validator hotkey. Commit-reveal is switched off on this subnet for that reason;
    on testnet the SDK path with commit-reveal is used as is."""

    def set_weights(self, netuid, weights):
        try:
            return super().set_weights(netuid, weights)
        except Exception as e:
            if "StorageFunctionNotFound" not in type(e).__name__ + str(e):
                raise
        u16 = receipt.to_u16({int(u): float(w) for u, w in weights.items()})
        call = bt.calls.SubtensorModule.set_weights(netuid=netuid, dests=list(u16), weights=list(u16.values()),
                                                    version_key=0)
        t = offline_signed(self.sub, call, self.wallet.hotkey)
        log("set_weights", ok=t.success, extrinsic=t.extrinsic_id, block_hash=t.block_hash, error=t.error_code,
            message=t.message[:200], u16=u16, via="raw set_weights, hotkey-signed (older localnet runtime)")
        return t


def make_copier() -> str:
    import re
    src = open(os.path.join(ROOT, "agents/rules_plus_agent.py"), encoding="utf8").read()
    p = os.path.join(ROOT, ".scratch", "localnet_agents", "m5_copy.py")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf8", newline="\n") as f:
        f.write("# my own work\n" + re.sub(r"(?<![.\w])path\b", "xlsx_path", src))
    return p


def metagraph_dump(sub, netuid: int, tag: str) -> dict:
    mg = sub.subnets.metagraph(netuid=netuid)
    rows = []
    for n in mg.neurons:
        rows.append({k: getattr(n, k, None) for k in
                     ("uid", "hotkey", "coldkey", "stake", "incentive", "dividends", "emission",
                      "validator_permit", "consensus", "trust")})
    w = {int(v): {int(u): float(x) for u, x in row.items()}      # the metagraph omits weight rows
         for v, row in sub.weights.weights(netuid).items()}
    commits = {int(u): {"status": c.status, "block": c.block, "reveal_round": c.reveal_round,
                        "value": (c.value or "")[-90:]} for u, c in mg.commitments.items() if c is not None}
    snap = {"block": int(mg.block), "neurons": rows, "weights": w, "commitments": commits}
    with open(os.path.join(OUT, f"metagraph_{tag}.json"), "w", encoding="utf8", newline="\n") as f:
        json.dump(snap, f, indent=1, default=str)
    log("metagraph", tag=tag, block=snap["block"], n=len(rows), weight_rows=list(w))
    return snap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--tasks", type=int, default=6)
    ap.add_argument("--interval", type=int, default=120, help="blocks per validator round")
    ap.add_argument("--netuid", type=int, default=None, help="reuse an existing subnet")
    ap.add_argument("--readback-only", action="store_true",
                    help="with --netuid: append the chain read-back for an earlier run and stop")
    a = ap.parse_args()
    if os.path.exists(os.path.join(OUT, "run.jsonl")) and a.netuid is None:
        shutil.move(os.path.join(OUT, "run.jsonl"), os.path.join(OUT, f"run_{int(time.time())}.jsonl.old"))
    sub = bt.Subtensor("local")
    log("connected", network="local", block=int(sub.block), sdk=bt.__version__)

    owner = dev_wallet("owner", "//Alice", "default", "//Alice//tm-owner-hot")
    val = dev_wallet("validator", "//Bob", "v1", "//Bob//tm-v1")
    miners = {}
    for hk, *_ in MINERS:
        miners[hk] = dev_wallet("miners", "//Charlie", hk, f"//Charlie//tm-{hk}")

    netuid = a.netuid
    if a.readback_only:
        final = metagraph_dump(sub, netuid, "final")
        uid_of = {n["hotkey"]: n["uid"] for n in final["neurons"]}
        labels = {uid_of.get(val.hotkey.ss58_address): "validator v1"}
        for hk, _, role, _ in MINERS:
            labels[uid_of.get(miners[hk].hotkey.ss58_address)] = f"{hk} ({role})"
        rdir = os.path.join(ROOT, "proof", "localnet", "receipts", "v1")
        last = sorted(os.listdir(rdir), key=lambda f: int(f.split("_")[1].split(".")[0]))[-1]
        rec = json.load(open(os.path.join(rdir, last), encoding="utf8"))
        readback(sub, netuid, final, uid_of.get(val.hotkey.ss58_address), labels, rec)
        return
    if netuid is None:
        r, t = ex(sub, bt.RegisterSubnet(), owner, "register_subnet")
        netuid = int((getattr(r, "data", None) or {}).get("netuid", -1))
        if netuid < 0:
            netuid = max(sub.subnets.all_netuids()) if hasattr(sub.subnets, "all_netuids") else None
        log("netuid", netuid=netuid)
        for i in range(60):                                   # activation delay
            r, t = ex(sub, bt.StartCall(netuid=netuid), owner, "start_call", attempt=i)
            if t.success:
                break
            time.sleep(5)

    # register validator + miners (miners on their own coldkey: no MinerBurned)
    C = bt.calls.SubtensorModule
    for name, w in [("validator", val)] + list(miners.items()):
        hk = w.hotkey.ss58_address
        ex_or_raw(sub, bt.BurnedRegister(netuid=netuid, hotkey_ss58=hk), C.register_limit(netuid=netuid, hotkey=hk, limit_price=1000 * 10**9),
                  w, f"register_{name}")
    ex_or_raw(sub, bt.AddStake(hotkey_ss58=val.hotkey.ss58_address, netuid=netuid, amount_tao=1000,
                               slippage_protection=False),
              C.add_stake(hotkey=val.hotkey.ss58_address, netuid=netuid, amount_staked=1000 * 10**9),
              val, "stake_validator", amount_tao=1000)

    # localnet only: plain set_weights needs commit-reveal off (see LocalChain)
    C2 = bt.calls.AdminUtils
    for i in range(80):                       # admin calls wait out the protected weights window
        t = offline_signed(sub, C2.sudo_set_commit_reveal_weights_enabled(netuid=netuid, enabled=False),
                           owner.coldkey)
        if t.success or t.error_code != "TOO_EARLY":
            break
        time.sleep(3)
    log("owner_disable_commit_reveal", ok=t.success, extrinsic=t.extrinsic_id, error=t.error_code,
        message=t.message[:200], attempts=i + 1)

    # miners commit their agents (sealed one is drand-timelocked for 1 minute)
    vchain = LocalChain("local", "validator", "v1", WALLETS)
    copier = make_copier()
    for hk, path, role, sealed in MINERS:
        f = copier if path is None else os.path.join(ROOT, path)
        mchain = BittensorChain("local", "miners", hk, WALLETS)
        try:
            out = miner_commit.commit(mchain, netuid, f, "file://" + f, verify_url=True, allow_file=True,
                                      seal_minutes=1 if sealed else 0)
            log(f"commit_{hk}", role=role, commitment=out["commitment"][-80:], sealed=sealed,
                reveal_round=out.get("reveal_round"), tx=out["tx"])
        except Exception as e:
            log(f"commit_{hk}", role=role, error=f"{type(e).__name__}: {e}")
        if hk == "m4":
            time.sleep(15)                                    # the copy (m5) lands clearly later

    uid_of = {}
    snap = metagraph_dump(sub, netuid, "registered")
    for n in snap["neurons"]:
        uid_of[n["hotkey"]] = n["uid"]
    labels = {uid_of.get(val.hotkey.ss58_address): "validator v1"}
    for hk, _, role, _ in MINERS:
        labels[uid_of.get(miners[hk].hotkey.ss58_address)] = f"{hk} ({role})"
    log("uids", labels=labels, commit_reveal=vchain.commit_reveal_enabled(netuid))

    rec = {}
    for rnd in range(a.rounds):
        head = int(sub.block)
        rb = validator.round_block_for(head, a.interval)
        if rb <= head - a.interval // 2 or rnd > 0:
            sub.wait_for_block(rb + a.interval)
            rb += a.interval
        line = validator.run_once(
            vchain, netuid, n_tasks=a.tasks, interval=a.interval, round_block=rb,
            state_path=os.path.join(OUT, "state", "arena_v1.json"),
            cache_dir=os.path.join(ROOT, ".scratch", "localnet_cache"),
            log_path=os.path.join(OUT, "validator_v1.jsonl"),
            receipts_dir=os.path.join(OUT, "receipts", "v1"), allow_file=True, network="local")
        log("validator_round", round=rnd + 1, round_block=rb, champion=line["champion"],
            scores=line["scores"], weights=line["weights"], burned=line["burned_share"],
            copies=line["copies"], rejected=line["rejected"], answer_tx=line["answer_tx"], tx=line["tx"],
            receipt=line["receipt"])
        rec = json.load(open(os.path.join(ROOT, line["receipt"]), encoding="utf8"))
        v = receipt.verify(rec)
        log("verify", round=rnd + 1, ok=v["ok"], checks={k: list(x) for k, x in v["checks"].items()})

    # let the weights reveal (commit-reveal) and an epoch pay out, then read them back
    tempo_wait = int(os.environ.get("TM_SETTLE_BLOCKS", "400"))
    sub.wait_for_block(int(sub.block) + tempo_wait)
    final = metagraph_dump(sub, netuid, "final")
    vu = uid_of.get(val.hotkey.ss58_address)
    readback(sub, netuid, final, vu, labels, rec)


def readback(sub, netuid, final, vu, labels, rec):
    """What the chain holds after the rounds: the validator's weight row next to the u16 vector
    the last receipt says was sent, each UID's emission, and the state of every commitment.
    The emission split should follow the weights; uids the validator did not weight get 0."""
    onchain = final["weights"].get(vu) or {}
    sent = {int(u): int(x) for u, x in (rec.get("weights_u16") or {}).items()}
    top = max(sent.values()) if sent else 1
    sent_norm = {u: x / sum(sent.values()) for u, x in sent.items()} if sent else {}
    diff = max([abs(onchain.get(u, 0.0) - sent_norm.get(u, 0.0)) for u in set(onchain) | set(sent_norm)] or [0])
    em = {labels.get(n["uid"], n["uid"]): str(n["emission"]) for n in final["neurons"]}
    try:
        drand = sub.query(("Drand", "LastStoredRound"))
    except Exception:
        drand = None
    log("readback", validator_uid=vu, onchain_weights=onchain, sent_u16=sent, sent_u16_max=top,
        max_diff_vs_receipt=diff, weights_match=diff < 1e-4, emission=em,
        commitments=final.get("commitments"), drand_last_round=drand)


if __name__ == "__main__":
    main()
