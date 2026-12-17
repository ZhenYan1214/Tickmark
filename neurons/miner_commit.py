"""Commit a Tickmark agent on-chain. Miners serve nothing: this one transaction is the whole job.

    python -m neurons.miner_commit --wallet miner1 --hotkey default --netuid 123 --network test \
        --agent-file my_agent.py --agent-url https://raw.githubusercontent.com/me/repo/<commit>/my_agent.py

The local file is hashed; the URL is downloaded and must hash the same (skip with --no-verify-url);
then "<url>#<sha256>" is written with Commitments.set_commitment, signed by the hotkey.
Use a URL pinned to an immutable revision (a git commit, not a branch): validators reject the
agent the moment the served bytes stop matching the committed hash.

--seal-minutes N encrypts the commitment to a drand round N minutes ahead. Until then the chain
holds only ciphertext: nobody can fetch, copy or tune against your agent. It counts from the block
it opens at, so publish the code (the URL) no earlier than that, and an earlier sealed agent still
beats any copy made after it opens.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import sys

from neurons.fetch import MAX_AGENT_BYTES, AgentRejected, download, make_commitment, sha256_bytes


def check_agent_file(path: str) -> str:
    """Return the sha256 of a valid agent file, or raise AgentRejected."""
    size = os.path.getsize(path)
    if size > MAX_AGENT_BYTES:
        raise AgentRejected(f"{path} is {size} bytes; validators accept at most {MAX_AGENT_BYTES}")
    with open(path, "rb") as f:
        src = f.read()
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        raise AgentRejected(f"{path} does not parse: {e}") from None
    if not any(isinstance(n, ast.FunctionDef) and n.name == "audit" for n in tree.body):
        raise AgentRejected(f"{path} has no top-level `def audit(path, k)`")
    return sha256_bytes(src)


def commit(chain, netuid: int, agent_file: str, agent_url: str, verify_url: bool = True,
           dry_run: bool = False, allow_file: bool = False, seal_minutes: float = 0) -> dict:
    sha = check_agent_file(agent_file)
    data = make_commitment(agent_url, sha) if not allow_file else f"{agent_url}#{sha}"
    if verify_url:
        served = sha256_bytes(download(agent_url, allow_file=allow_file))
        if served != sha:
            raise AgentRejected(f"URL serves sha256 {served[:12]}…, local file is {sha[:12]}…")
    out = {"netuid": netuid, "commitment": data, "bytes": len(data.encode()), "sha256": sha,
           "url_verified": verify_url, "dry_run": dry_run, "sealed_minutes": seal_minutes or None}
    if dry_run:
        return out
    if seal_minutes > 0:
        out["reveal_round"] = chain.reveal_round_after(seal_minutes)
        out["tx"] = chain.set_commitment(netuid, data, reveal_round=out["reveal_round"]).as_dict()
    else:
        out["tx"] = chain.set_commitment(netuid, data).as_dict()
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Commit a Tickmark agent (URL + sha256) on-chain.")
    p.add_argument("--wallet", required=True, help="coldkey wallet name")
    p.add_argument("--hotkey", default="default", help="hotkey name (must be registered on the subnet)")
    p.add_argument("--wallet-path", default=None)
    p.add_argument("--netuid", type=int, required=True)
    p.add_argument("--network", choices=["test", "local"], default="test")
    p.add_argument("--agent-url", required=True, help="https URL serving the exact agent file")
    p.add_argument("--agent-file", required=True, help="local copy of the agent; hashed here")
    p.add_argument("--no-verify-url", action="store_true", help="do not download the URL to compare hashes")
    p.add_argument("--dry-run", action="store_true", help="build and check the commitment, send nothing")
    p.add_argument("--seal-minutes", type=float, default=0,
                   help="timelock the commitment until a drand round this many minutes ahead")
    a = p.parse_args(argv)
    try:
        chain = None
        if not a.dry_run:
            from neurons.chain import BittensorChain
            chain = BittensorChain(a.network, a.wallet, a.hotkey, a.wallet_path)
        out = commit(chain, a.netuid, a.agent_file, a.agent_url, verify_url=not a.no_verify_url,
                     dry_run=a.dry_run, seal_minutes=a.seal_minutes)
    except AgentRejected as e:
        print(json.dumps({"error": str(e)}))
        return 2
    print(json.dumps(out))
    return 0 if a.dry_run or out["tx"]["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
