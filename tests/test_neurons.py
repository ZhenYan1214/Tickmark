"""Validator and miner flow against a fake chain: real tasks, real agents, real sandbox.

Agents are served from local files through a file:// override that only tests can turn on.
An "oracle" agent (it knows the answers, because the test generates the same round from the
same block hash beforehand) makes the champion deterministic.
"""
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from neurons import fetch, miner_commit, validator  # noqa: E402
from neurons.chain import Commit, Snapshot, TxResult  # noqa: E402
from tickmark.task import make_round  # noqa: E402

NETUID, HEAD, INTERVAL, N_TASKS = 7, 1000, 100, 2
BLOCK_HASH = "0x" + hashlib.sha256(b"tickmark-test-block-1000").hexdigest()


class FakeChain:
    def __init__(self, uids, commits):
        self.uids, self.commits = uids, commits
        self.weights_calls, self.commit_calls = [], []

    def head(self):
        return HEAD

    def wait_for_block(self, block):
        pass

    def block_hash(self, block):
        assert block == HEAD - HEAD % INTERVAL
        return BLOCK_HASH

    def snapshot(self, netuid):
        assert netuid == NETUID
        return Snapshot(HEAD, list(self.uids), dict(self.commits))

    def commit_reveal_enabled(self, netuid):
        return True

    def set_weights(self, netuid, weights):
        self.weights_calls.append((netuid, dict(weights)))
        return TxResult(True, "ok", "0xblock", "1000-3", None)

    def set_commitment(self, netuid, data, reveal_round=None):
        self.commit_calls.append((netuid, data, reveal_round))
        return TxResult(True, "ok", "0xblock", "1000-1", None)


def _sha(path):
    return fetch.sha256_file(str(path))


def _commit(uid, path, block, sha=None):
    return Commit(uid, f"hk{uid}", f"{Path(path).as_uri()}#{sha or _sha(path)}", block)


def _oracle_source(tmp):
    """Precompute the round the validator will build; answer by the mutant file's hash."""
    tasks = make_round(validator.derive_seed(BLOCK_HASH, None), N_TASKS, str(tmp / "precompute"))
    answers = {}
    for t in tasks:
        with open(t.mutant, "rb") as f:
            answers[hashlib.sha256(f.read()).hexdigest()] = [t.mutation["cell"], t.mutation["before"]]
    return (
        "import hashlib\n"
        f"ANSWERS = {json.dumps(answers)}\n\n\n"
        "def audit(path, k=5):\n"
        "    with open(path, 'rb') as f:\n"
        "        a = ANSWERS.get(hashlib.sha256(f.read()).hexdigest())\n"
        "    return [{'cell': a[0], 'fix': a[1], 'confidence': 1.0, 'reason': 'oracle'}] if a else []\n"
    )


@pytest.fixture(scope="module")
def round_result(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("neurons")
    serve = tmp / "serve"
    serve.mkdir()
    oracle = serve / "oracle_agent.py"
    oracle.write_text(_oracle_source(tmp), encoding="utf8", newline="\n")
    rules = ROOT / "agents" / "rules_plus_agent.py"
    linter = ROOT / "agents" / "linter_agent.py"
    flag_first = ROOT / "agents" / "attacks" / "flag_first.py"
    copy = serve / "my_original_agent.py"                  # rules_plus, lightly disguised
    copy.write_text("# totally my own work\n" + rules.read_text(encoding="utf8"), encoding="utf8", newline="\n")
    big = serve / "big_agent.py"
    big.write_text("from tickmark.linter import audit\n" + "# pad\n" * 40_000, encoding="utf8", newline="\n")

    commits = {
        1: _commit(1, rules, 500),
        2: _commit(2, linter, 510),
        3: _commit(3, copy, 700),                          # later copy of uid 1
        4: _commit(4, flag_first, 520),
        5: _commit(5, linter, 530, sha="0" * 64),          # hash does not match the file
        6: _commit(6, big, 540),                           # > 200 KB
        7: _commit(7, oracle, 600),
        8: Commit(8, "hk8", "http://example.com/agent.py#" + "a" * 64, 550),   # not https
        9: _commit(9, linter, 1001),                       # committed after the round block
    }
    chain = FakeChain(list(range(11)), commits)            # uid 0 = validator, uid 10 = no commit
    line = validator.run_once(
        chain, NETUID, n_tasks=N_TASKS, interval=INTERVAL,
        state_path=str(tmp / "state" / "arena.json"), cache_dir=str(tmp / "cache"),
        log_path=str(tmp / "logs" / "validator.jsonl"), allow_file=True, network="fake",
        receipts_dir=str(tmp / "receipts"))
    rec = json.loads((tmp / "receipts" / "round_1000.json").read_text(encoding="utf8"))
    return dict(line=line, chain=chain, tmp=tmp, receipt=rec)


def test_weights_produced_over_all_uids(round_result):
    chain = round_result["chain"]
    assert len(chain.weights_calls) == 1
    netuid, w = chain.weights_calls[0]
    assert netuid == NETUID
    assert sorted(w) == list(range(11))                    # every UID present, zeros included
    assert abs(sum(w.values()) - 1.0) < 1e-9
    assert w[10] == 0                                      # an empty UID earns nothing
    assert w[0] == pytest.approx(round_result["line"]["burned_share"])   # UID 0 only receives the burn
    assert round_result["line"]["tx"]["success"] is True
    assert round_result["line"]["commit_reveal"] is True


def test_champion_chosen(round_result):
    line, (_, w) = round_result["line"], round_result["chain"].weights_calls[0]
    assert line["champion"] == 7
    assert w[7] == max(w.values()) and w[7] >= 0.7 * line["paid_share"] - 1e-9
    assert line["dethroned"] is True
    assert line["seed"] == validator.derive_seed(BLOCK_HASH, None)


def test_copies_dropped(round_result):
    line, (_, w) = round_result["line"], round_result["chain"].weights_calls[0]
    assert line["copies"] == {3: 1}
    assert 3 not in line["ran"] and w[3] == 0


def test_bad_commitments_rejected(round_result):
    rej = round_result["line"]["rejected"]
    assert "sha256 mismatch" in rej[5]
    assert "larger than" in rej[6]
    assert "https" in rej[8]
    assert "after the round block" in rej[9]
    assert set(round_result["line"]["ran"]) == {1, 2, 4, 7}


def test_log_line_and_state_written(round_result):
    tmp = round_result["tmp"]
    lines = (tmp / "logs" / "validator.jsonl").read_text(encoding="utf8").splitlines()
    rec = json.loads(lines[-1])
    assert rec["round_block"] == 1000 and rec["block_hash"] == BLOCK_HASH and rec["n_tasks"] == N_TASKS
    assert rec["salted"] is False and "tx" in rec
    state = json.loads((tmp / "state" / "arena.json").read_text(encoding="utf8"))
    assert state["champion_uid"] == 7


def test_second_round_reuses_cache_and_keeps_champion(round_result, monkeypatch):
    tmp, chain = round_result["tmp"], round_result["chain"]
    fetched = []

    def offline(url, allow_file=False):
        fetched.append(url)
        raise fetch.AgentRejected("offline")
    monkeypatch.setattr(fetch, "download", offline)
    calls_before = len(chain.weights_calls)
    line = validator.run_once(
        chain, NETUID, n_tasks=1, interval=INTERVAL, state_path=str(tmp / "state" / "arena.json"),
        cache_dir=str(tmp / "cache"), log_path=str(tmp / "logs" / "validator.jsonl"),
        allow_file=True, dry_run=True, receipts_dir=str(tmp / "receipts"))
    good = {chain.commits[u].data.rpartition("#")[0] for u in (1, 3, 4, 7)}   # uid 2 shares a URL with bad-sha uid 5
    assert not good & set(fetched)                         # verified agents come from the cache
    assert line["tx"] is None and len(chain.weights_calls) == calls_before   # dry run sends nothing
    assert line["ran"] == [7]                              # only the champion re-runs; nothing new
    assert line["champion"] == 7


def test_answer_key_committed_before_agents_and_receipt_verifies(round_result):
    from tickmark import receipt
    line, chain, tmp = round_result["line"], round_result["chain"], round_result["tmp"]
    first = chain.commit_calls[0]
    assert first[1] == receipt.commitment_text(1000, line["answer_digest"]) and first[2] is None
    rec = round_result["receipt"]
    out = receipt.verify(rec)
    assert out["ok"], out["checks"]
    assert rec["weights_u16"] == {str(u): v for u, v in receipt.to_u16(chain.weights_calls[0][1]).items()}
    # any edit is caught: a moved answer, a raised score, a hand-set weight
    for edit in (lambda r: r["answer_key"][0]["cells"].__setitem__(0, "Z!A1"),
                 lambda r: r["per_task"]["4"].__setitem__(0, [1.0, r["per_task"]["4"][0][1]]),
                 lambda r: r["weights"].__setitem__("4", 0.5)):
        bad = json.loads(json.dumps(rec))
        edit(bad)
        assert not receipt.verify(bad)["ok"]


def test_answer_commitments_are_not_agents(tmp_path):
    snap = Snapshot(HEAD, [0, 1], {0: Commit(0, "hk0", "tm-answers:900:" + "a" * 64, 900)})
    agents, rejected = validator.collect_agents(snap, 1000, str(tmp_path))
    assert agents == [] and rejected == {}


def test_a_finished_round_is_not_run_twice(tmp_path):
    f = tmp_path / "round_1000.json"
    assert not validator.already_done(str(tmp_path), 1000)
    f.write_text(json.dumps({"weights_tx": {"success": False}}), encoding="utf8")
    assert not validator.already_done(str(tmp_path), 1000)          # the weights never landed: retry
    f.write_text(json.dumps({"weights_tx": {"success": True}}), encoding="utf8")
    assert validator.already_done(str(tmp_path), 1000)


def test_salt_changes_seed():
    assert validator.derive_seed(BLOCK_HASH, "s1") != validator.derive_seed(BLOCK_HASH, None)
    assert validator.derive_seed(BLOCK_HASH, "s1") == validator.derive_seed(BLOCK_HASH, "s1")


def test_fetch_rules(tmp_path):
    with pytest.raises(fetch.AgentRejected):
        fetch.parse_commitment("https://x/agent.py")                 # no hash
    with pytest.raises(fetch.AgentRejected):
        fetch.download("file:///etc/passwd")                         # file:// off by default
    with pytest.raises(fetch.AgentRejected):
        fetch.make_commitment("http://x/a.py", "a" * 64)
    with pytest.raises(fetch.AgentRejected):
        fetch.make_commitment("https://x/" + "a" * 500 + ".py", "a" * 64)   # over 512 bytes
    ok = fetch.make_commitment("https://raw.githubusercontent.com/o/r/abc/agent.py", "b" * 64)
    assert fetch.parse_commitment(ok) == ("https://raw.githubusercontent.com/o/r/abc/agent.py", "b" * 64)


def test_miner_commit(tmp_path):
    agent = ROOT / "agents" / "rules_plus_agent.py"
    chain = FakeChain([], {})
    out = miner_commit.commit(chain, NETUID, str(agent), agent.as_uri(), dry_run=True, allow_file=True)
    assert out["sha256"] == _sha(agent) and not chain.commit_calls
    out = miner_commit.commit(chain, NETUID, str(agent), agent.as_uri(), allow_file=True)
    assert chain.commit_calls == [(NETUID, f"{agent.as_uri()}#{_sha(agent)}", None)]
    assert out["tx"]["success"]
    bad = tmp_path / "bad.py"
    bad.write_text("def not_audit(p, k):\n    return []\n", encoding="utf8")
    with pytest.raises(fetch.AgentRejected):
        miner_commit.commit(chain, NETUID, str(bad), bad.as_uri(), dry_run=True, allow_file=True)
    other = tmp_path / "other.py"
    shutil.copy(agent, other)
    with open(other, "a", encoding="utf8") as f:
        f.write("\n# changed\n")
    with pytest.raises(fetch.AgentRejected):                          # URL serves different bytes
        miner_commit.commit(chain, NETUID, str(agent), other.as_uri(), allow_file=True)


def test_long_commitments_decode_without_the_sdk_bigraw_prefix():
    from neurons.chain import commitment_text
    url = "https://raw.githubusercontent.com/someone/tickmark/" + "a" * 40 + "/agents/tickmark_agent.py#" + "b" * 64
    assert len(url) > 128                                    # stored as BigRaw on chain
    assert commitment_text("bigraw:" + url) == url
    assert commitment_text("bigraw:0x" + url.encode().hex()) == url
    assert commitment_text("https://x/a.py#" + "c" * 64) == "https://x/a.py#" + "c" * 64
    assert commitment_text(None) is None
    assert commitment_text(url[1:]) == url                  # revealed timelock: the SDK drops the "h"
