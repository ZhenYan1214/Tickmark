"""The only module that touches the Bittensor chain. Everything else talks to `Chain`.

Tests swap in a fake that implements the same five methods, so the validator and miner
logic run with no network, no wallet and no bittensor install.

Verified against bittensor 11.3.11 (installed source, site-packages/bittensor):
  bt.Subtensor(network)                     _subtensor.py   blocking client; "test" | "local" | ws(s)://
  bt.Wallet(name, hotkey, path)             wallet.py
  sub.block / sub.wait_for_block(b)         sync.py
  sub.block_info(b).hash                    client.py       BlockInfo(number, hash, ...)
  sub.subnets.metagraph(netuid=, block=)    namespaces.pyi  -> metagraph.Metagraph
      .neurons[i].uid / .hotkey, .commitments {uid: NeuronCommitment}
      NeuronCommitment.value / .block (commit block) / .is_revealed / .hotkey
  sub.subnets.commit_reveal_enabled(netuid=)  namespaces.pyi
  sub.execute(bt.SetWeights(netuid=, weights={uid: w}), wallet)   intents/weights.py
      auto-picks plain set_mechanism_weights or the timelocked commit when commit-reveal is on;
      clips, normalizes and u16-quantizes; returns ExtrinsicResult (no raise)
  sub.submit_call(bt.calls.Commitments.set_commitment(netuid=, info=), wallet, signer="hotkey")
      _generated/calls.py + client.py; `info` built by intents.commitments.commitment_info(data)
  ExtrinsicResult.success/.message/.block_hash/.extrinsic_id/.explorer_url/.error   result.py
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Commit:
    uid: int
    hotkey: str
    data: str          # the visible commitment text, e.g. "https://.../agent.py#<sha256>"
    block: int         # block the commitment was published at


@dataclass
class Snapshot:
    block: int                                   # block the read was made at
    uids: list[int]
    commits: dict[int, Commit] = field(default_factory=dict)


@dataclass
class TxResult:
    success: bool
    message: str = ""
    block_hash: str | None = None
    extrinsic_id: str | None = None
    explorer_url: str | None = None
    error_code: str | None = None

    def as_dict(self) -> dict:
        return dict(success=self.success, message=self.message, block_hash=self.block_hash,
                    extrinsic_id=self.extrinsic_id, explorer_url=self.explorer_url,
                    error_code=self.error_code)


class Chain(Protocol):
    def head(self) -> int: ...
    def wait_for_block(self, block: int) -> None: ...
    def block_hash(self, block: int) -> str: ...
    def snapshot(self, netuid: int) -> Snapshot: ...
    def commit_reveal_enabled(self, netuid: int) -> bool: ...
    def set_weights(self, netuid: int, weights: dict[int, float]) -> TxResult: ...
    def set_commitment(self, netuid: int, data: str, reveal_round: int | None = None) -> TxResult: ...


def commitment_text(value: str | None) -> str | None:
    """The plaintext of a commitment as the SDK's metagraph renders it.

    bittensor 11.3.11's metagraph decodes Raw0..Raw128 fields as text but renders a BigRaw field
    (any commitment over 128 bytes, e.g. a pinned GitHub raw URL plus its sha256) as
    "bigraw:<payload>", with the payload as text or 0x-hex. Without this, every long agent URL
    reads as "bigraw:https://..." and is rejected. Found on a local chain run, 2026-12-17."""
    if value is None:
        return None
    lines = [ln for ln in str(value).split("\n") if ln]
    out = []
    for ln in lines:
        if ln.startswith("bigraw:"):
            body = ln[len("bigraw:"):]
            if body.startswith("0x"):
                try:
                    body = bytes.fromhex(body[2:]).decode("utf-8")
                except (ValueError, UnicodeDecodeError):
                    pass
            out.append(body)
        else:
            out.append(ln)
    text = "".join(out)
    # A timelocked commitment comes back one byte short: SDK 11.3.11 strips a SCALE length prefix
    # that the revealed bytes do not carry, so "https://" reads as "ttps://". The chain itself
    # stores the full URL (checked on testnet subnet 751, 2026-12-23). The sha256 in the
    # commitment still guards the file, so restoring the letter cannot admit a different agent.
    if text.startswith("ttps://"):
        text = "h" + text
    return text or None


def _tx(r) -> TxResult:
    err = getattr(r, "error", None)
    code = getattr(err, "code", None)
    return TxResult(success=bool(r.success), message=str(getattr(r, "message", "") or (err or "")),
                    block_hash=r.block_hash, extrinsic_id=r.extrinsic_id, explorer_url=r.explorer_url,
                    error_code=str(getattr(code, "name", code)) if code is not None else None)


class BittensorChain:
    """The real chain, through the bittensor v11 SDK (imported lazily)."""

    def __init__(self, network: str, wallet: str | None = None, hotkey: str = "default",
                 wallet_path: str | None = None):
        import bittensor as bt                  # needs bittensor-core: Linux/macOS wheels, or WSL on Windows
        self.bt = bt
        self.sub = bt.Subtensor(network)
        self.wallet = None
        if wallet:
            kw = {"path": wallet_path} if wallet_path else {}
            self.wallet = bt.Wallet(wallet, hotkey, **kw)

    def head(self) -> int:
        return int(self.sub.block)

    def wait_for_block(self, block: int) -> None:
        self.sub.wait_for_block(block)

    def block_hash(self, block: int) -> str:
        info = self.sub.block_info(block)
        if info is None or not info.hash:
            raise RuntimeError(f"no hash for block {block}")
        return str(info.hash)

    def snapshot(self, netuid: int) -> Snapshot:
        mg = self.sub.subnets.metagraph(netuid=netuid)
        if mg is None:
            raise RuntimeError(f"subnet {netuid} does not exist on {self.sub.network}")
        commits = {}
        for uid, c in mg.commitments.items():
            if c is None or not c.is_revealed or not c.value:
                continue                         # sealed (timelocked) or empty: nothing to fetch yet
            commits[int(uid)] = Commit(int(uid), c.hotkey, commitment_text(c.value), int(c.block))
        return Snapshot(int(mg.block), [n.uid for n in mg.neurons], commits)

    @staticmethod
    def reveal_round_after(minutes: float) -> int:
        """The drand quicknet round published `minutes` from now (computed locally)."""
        import time as _time
        from bittensor import timelock
        return timelock.round_at(_time.time() + 60 * minutes)

    def commit_reveal_enabled(self, netuid: int) -> bool:
        return bool(self.sub.subnets.commit_reveal_enabled(netuid=netuid))

    def set_weights(self, netuid: int, weights: dict[int, float]) -> TxResult:
        intent = self.bt.SetWeights(netuid=netuid, weights={int(u): float(w) for u, w in weights.items()})
        return _tx(self.sub.execute(intent, self.wallet))

    def set_commitment(self, netuid: int, data: str, reveal_round: int | None = None) -> TxResult:
        """Plain commitment, or with reveal_round a drand-timelocked one: the chain stores only
        ciphertext and decrypts it itself at that round, so nobody can read the agent URL before."""
        from bittensor.intents.commitments import commitment_info
        info, _ = commitment_info(data, reveal_round=reveal_round)   # Raw<n> up to 128 B, BigRaw 512
        call = self.bt.calls.Commitments.set_commitment(netuid=netuid, info=info)
        return _tx(self.sub.submit_call(call, self.wallet, signer="hotkey"))
