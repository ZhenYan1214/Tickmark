"""Claims about the product, the validator's economics and its defences, as tests."""
import json
import os
import random
import shutil
import urllib.request

import pytest

from tickmark import arena
from tickmark.agentkit import compact_view
from tickmark.disguise import disguise
from tickmark.fixcheck import proof_of_fix
from tickmark.llm_proxy import LLMProxy
from tickmark.models import GENERATORS
from tickmark.mutate import measure, plant, runs, write_mutant
from tickmark.recalc import Calc
from tickmark.refs import Book
from tickmark.report import explain

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AG = os.path.join(ROOT, "agents")


@pytest.fixture
def whale(tmp_path):
    clean, mut = str(tmp_path / "var.xlsx"), str(tmp_path / "whale.xlsx")
    GENERATORS["var"](random.Random(2012), clean)
    b = Book.load(clean)
    run = next(r for r in runs(b) if "AVERAGE(" in b.formulas[r[0]])
    write_mutant(clean, mut, {k: b.formulas[k].replace("AVERAGE(", "SUM(") for k in run})
    return clean, mut, run


# ---- product ---------------------------------------------------------------

def test_compact_view_shows_a_copied_column_as_one_line(whale):
    clean, mut, run = whale
    view = compact_view(mut)
    lines = [l for l in view.splitlines() if l.startswith(run[0])]
    assert len(lines) == 1 and f"COPIED x{len(run)}" in lines[0] and "SUM(" in lines[0]


def test_report_states_the_error_in_money(whale):
    clean, mut, run = whale
    b = Book.load(clean)
    rows = explain(mut, [{"cell": run[0], "fix": b.formulas[run[0]]}])
    top = rows[0]["moves"][0]
    assert top["fixed"] == pytest.approx(2 * top["now"], rel=0.01)     # VaR doubles once fixed
    assert rows[0]["fill"] == run                                       # the fix is copied down the run


# ---- task realism ----------------------------------------------------------

@pytest.mark.parametrize("name", sorted(GENERATORS))
def test_blank_rows_and_columns_keep_the_logic(name, tmp_path):
    p, q = str(tmp_path / "a.xlsx"), str(tmp_path / "b.xlsx")
    GENERATORS[name](random.Random(5), p)
    info = disguise(p, q, random.Random(9))
    assert info["gap_rows"] or info["gap_cols"]
    b0, b1 = Book.load(p), Book.load(q)
    assert sorted(map(len, runs(b0))) == sorted(map(len, runs(b1)))     # no copied run broken
    assert len(b0.outputs) == len(b1.outputs)
    assert all(x == x for x in Calc(q).run(b1.outputs).values())     # still recalculates


def test_unit_slip_is_planted_and_only_the_right_value_fixes_it(tmp_path):
    p, m = str(tmp_path / "loan.xlsx"), str(tmp_path / "m.xlsx")
    GENERATORS["loan"](random.Random(5), p)
    mu = plant(p, m, random.Random(3), ops=["input_unit_slip"])
    assert mu and mu.after == pytest.approx(mu.before * 100)
    assert proof_of_fix(p, m, mu.cell, mu.before)[0]
    assert not proof_of_fix(p, m, mu.cell, mu.before * 10)[0]


# ---- validator economics and defences --------------------------------------

def _agent(tmp_path, uid, src, block, rename=False):
    dst = str(tmp_path / f"a{uid}.py")
    text = open(os.path.join(AG, src), encoding="utf8").read()
    if rename:                                       # a copier renames things and adds comments
        text = "# my own original work\n" + text.replace("audit(path, k=5)", "audit(xlsx_path, k=5)") \
            .replace("path", "xlsx_path")
    open(dst, "w", encoding="utf8").write(text)
    return arena.Agent(uid, dst, block)


def test_a_renamed_copy_is_detected_and_the_earlier_commit_wins(tmp_path):
    a = _agent(tmp_path, 1, "rules_plus_agent.py", 100)
    b = _agent(tmp_path, 2, "rules_plus_agent.py", 200, rename=True)
    c = _agent(tmp_path, 3, "attacks/random_flag.py", 150)
    kept, copies = arena.drop_copies([b, a, c])
    assert copies == {2: 1} and {x.uid for x in kept} == {1, 3}


def test_champion_holds_unless_a_challenger_clearly_beats_it(tmp_path, monkeypatch):
    champ = _agent(tmp_path, 1, "rules_plus_agent.py", 100)
    chal = _agent(tmp_path, 2, "attacks/random_flag.py", 200)
    st = arena.ArenaState(champion_uid=1, champion_sha=champ.sha256)
    fake = {"1": 0.30, "2": 0.31}                    # +3%: not enough
    monkeypatch.setattr(arena, "evaluate", lambda paths, tasks, k=5, proxy=None, progress=None: {n: [] for n in list(paths) + ["linter"]})
    monkeypatch.setattr(arena, "round_scores", lambda per, floor: {n: fake[n] for n in per})
    new, w, rep = arena.run_round(st, [champ, chal], tasks=[])
    assert new.champion_uid == 1 and not rep["dethroned"]
    paid = 0.30 / arena.QUALITY_TARGET               # only skill above the linter is paid
    assert w[1] == pytest.approx(paid * arena.CHAMPION_SHARE)
    assert w[2] == pytest.approx(paid * (1 - arena.CHAMPION_SHARE))
    assert w[arena.BURN_UID] == pytest.approx(1 - paid)
    # next round: the champion and the runner-up, nobody else who was already evaluated
    new2, _, rep2 = arena.run_round(new, [champ, chal], tasks=[])
    assert rep2["ran"] == [1, 2] and [m["role"] for m in rep2["lineup"]] == ["champion", "rematch"]
    # a better new agent takes the crown
    chal2 = _agent(tmp_path, 3, "llm_agent.py", 300)
    fake.update({"1": 0.30, "3": 0.40})
    new3, w3, rep3 = arena.run_round(new2, [champ, chal, chal2], tasks=[])
    assert new3.champion_uid == 3 and rep3["dethroned"]


def test_validator_cost_per_round_is_small():
    # 12 tasks, champion + 8 challengers, 12k tokens per run at $0.30 per million tokens
    assert arena.cost_per_round(12, 9) == pytest.approx(0.78, abs=0.01)


def test_proxy_hides_the_key_and_enforces_the_budget():
    seen = []

    def upstream(payload):
        seen.append(payload)
        return {"choices": [{"message": {"content": "[]"}}], "usage": {"total_tokens": 700}}

    with LLMProxy("https://upstream.invalid", "REAL-SECRET", "m", budget=1000, transport=upstream) as px:
        tok = px.issue()
        assert "REAL-SECRET" not in tok

        def call(t):
            req = urllib.request.Request(px.url, json.dumps({"messages": [{"role": "user", "content": "hi"}]}).encode(),
                                         {"Authorization": f"Bearer {t}", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                return e.code

        assert call(tok) == 200
        assert call(tok) == 200          # 700 used, 300 left: still allowed
        assert call(tok) == 429          # budget spent
        assert call("guessed-token") == 401
        assert px.revoke(tok) == 1400
        assert call(tok) == 401          # revoked when the run ends
    assert all(p["model"] == "m" for p in seen)


def _meta(uid, role, block=100):
    return {"uid": uid, "sha256": f"s{uid}", "commit_block": block, "role": role}


def test_nobody_beats_the_linter_so_everything_is_burned():
    st, w, d = arena.settle(arena.ArenaState(), {1: "s1", 2: "s2"},
                            [_meta(1, "challenger"), _meta(2, "challenger")], {1: 0.0, 2: 0.0}, {})
    assert st.champion_uid is None and w == {arena.BURN_UID: 1.0} and d["burned_share"] == 1.0


def test_a_champion_that_stops_beating_the_linter_loses_the_crown():
    st = arena.ArenaState(champion_uid=1, champion_sha="s1", round=3)
    new, w, d = arena.settle(st, {1: "s1"}, [_meta(1, "champion")], {1: 0.0}, {})
    assert new.champion_uid is None and d["champion_lost"] and w == {arena.BURN_UID: 1.0}


def _play(st, scores, current, roles, by_class=None):
    lineup = [_meta(u, r, 100 + u) for u, r in roles.items()]
    return arena.settle(st, current, lineup, scores, by_class or {})


def test_a_crown_won_by_luck_goes_back_after_rematches():
    """NetUID 751, round 8722080: one validator crowned the weaker agent because an LLM answer
    differed on one task. Rematches must undo that, on the mean of the shared rounds."""
    cur = {3: "s3", 4: "s4"}
    st, _, _ = _play(arena.ArenaState(), {3: 0.77, 4: 0.89}, cur, {3: "challenger", 4: "challenger"})
    assert st.champion_uid == 4 and st.record["s3"]["n"] == 1        # the first meeting already counts
    assert arena.runners_up(st, cur) == [3]
    st, _, d = _play(st, {3: 0.95, 4: 0.80}, cur, {4: "champion", 3: "rematch"})
    assert st.champion_uid == 4 and "2 shared rounds" in d["reasons"]["3"]   # 0.86 vs 0.845: not clear yet
    st, _, d = _play(st, {3: 0.97, 4: 0.72}, cur, {4: "champion", 3: "rematch"})
    assert st.champion_uid == 3 and d["dethroned"]
    # the old champion keeps its record, seen from the other side
    assert st.record["s4"]["n"] == 3 and st.record["s4"]["champ"] == pytest.approx(0.77 + 0.95 + 0.97)
    # one lucky round does not take it back
    st, _, _ = _play(st, {3: 0.80, 4: 0.95}, cur, {3: "champion", 4: "rematch"})
    assert st.champion_uid == 3


def test_rematch_goes_to_the_best_standing_agent_only():
    cur = {1: "s1", 2: "s2", 3: "s3", 4: "s4"}
    st, _, _ = _play(arena.ArenaState(), {1: 0.9, 2: 0.4, 3: 0.7, 4: 0.0}, cur, {u: "challenger" for u in cur})
    assert st.champion_uid == 1 and arena.runners_up(st, cur) == [3]
    assert arena.runners_up(st, {**cur, 3: "new code"}) == [2]       # changed code re-qualifies as a new agent
    assert arena.runners_up(st, {1: "s1", 4: "s4"}) == []            # a zero score earns no rematch


def test_the_record_restarts_when_somebody_else_takes_the_crown():
    cur = {1: "s1", 2: "s2", 3: "s3"}
    st, _, _ = _play(arena.ArenaState(), {1: 0.6, 2: 0.5}, cur, {1: "challenger", 2: "challenger"})
    st, _, _ = _play(st, {1: 0.6, 2: 0.5, 3: 0.9}, cur, {1: "champion", 2: "rematch", 3: "challenger"})
    assert st.champion_uid == 3
    assert {s: r["n"] for s, r in st.record.items()} == {"s1": 1, "s2": 1}   # rounds shared with the new champion


def test_tail_gate_blocks_a_challenger_that_trades_one_error_class_for_another():
    st = arena.ArenaState(champion_uid=1, champion_sha="s1")
    by_class = {1: {"filled": [0.40, 3], "logic": [0.10, 3]},
                2: {"filled": [0.05, 3], "logic": [0.90, 3]}}        # far better overall, gave up whole-column errors
    new, _, d = arena.settle(st, {1: "s1", 2: "s2"}, [_meta(1, "champion"), _meta(2, "challenger", 200)],
                             {1: 0.25, 2: 0.47}, by_class)
    assert new.champion_uid == 1 and "filled" in d["reasons"]["2"]
    by_class[2]["filled"] = [0.38, 3]                                # within TAIL_TOL: allowed
    new, _, d = arena.settle(st, {1: "s1", 2: "s2"}, [_meta(1, "champion"), _meta(2, "challenger", 200)],
                             {1: 0.25, 2: 0.47}, by_class)
    assert new.champion_uid == 2 and d["dethroned"]


def test_standing_credit_of_non_champions_decays():
    st = arena.ArenaState(champion_uid=1, champion_sha="s1", round=10,
                          evaluated={"s2": {"uid": 2, "score": 0.3, "block": 50, "round": 1}})
    _, w_old, _ = arena.settle(st, {1: "s1", 2: "s2"}, [_meta(1, "champion")], {1: 0.5}, {})
    st.evaluated["s2"]["round"] = 10
    _, w_new, _ = arena.settle(st, {1: "s1", 2: "s2"}, [_meta(1, "champion")], {1: 0.5}, {})
    assert w_old[2] == pytest.approx(w_new[2])                       # sole other agent: share unchanged...
    st.evaluated["s2"]["round"] = 1
    st.evaluated["s3"] = {"uid": 3, "score": 0.3, "block": 60, "round": 10}
    _, w, _ = arena.settle(st, {1: "s1", 2: "s2", 3: "s3"}, [_meta(1, "champion")], {1: 0.5}, {})
    assert w[3] > w[2]                                               # ...but a stale score loses to a fresh one


def test_reference_agent_runs_alone_from_the_validator_cache(tmp_path):
    """Validators download one file into a cache folder: the agent must not need its neighbours."""
    from tickmark.sandbox import run_agent
    from tickmark.task import make_round
    lonely = tmp_path / "cache" / "abc123.py"
    lonely.parent.mkdir()
    lonely.write_text(open(os.path.join(AG, "tickmark_agent.py"), encoding="utf8").read(), encoding="utf8")
    tasks = make_round(3, 3, str(tmp_path / "round"), ops=["wrong_aggregate", "sign_flip"])
    for t in tasks:
        a, err_a = run_agent(os.path.join(AG, "tickmark_agent.py"), t.mutant)
        b, err_b = run_agent(str(lonely), t.mutant)
        assert not err_b and a == b


def test_claude_upstream_keeps_the_agent_protocol_and_hides_the_key(monkeypatch, tmp_path):
    """The proxy forwards to Claude with the Anthropic SDK but still answers agents in chat format,
    and .env values never reach the sandboxed agent (only a fixed whitelist of variables does)."""
    import types
    import anthropic
    from tickmark import llm_proxy, sandbox

    sent = {}

    class FakeMessages:
        def create(self, **kw):
            sent.update(kw)
            return types.SimpleNamespace(
                model=kw["model"], stop_reason="end_turn",
                content=[types.SimpleNamespace(type="thinking", thinking=""),
                         types.SimpleNamespace(type="text", text='[{"cell": "A1"}]')],
                usage=types.SimpleNamespace(input_tokens=40, output_tokens=60))

    class FakeClient:
        def __init__(self, *a, **k):
            self.beta = types.SimpleNamespace(messages=FakeMessages())

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    env = tmp_path / ".env"
    env.write_text("TICKMARK_LLM_PROVIDER=anthropic\nANTHROPIC_API_KEY=sk-ant-SECRET\n", encoding="utf8")
    for k in ("TICKMARK_LLM_PROVIDER", "ANTHROPIC_API_KEY", "TICKMARK_LLM_MODEL", "TICKMARK_LLM_URL",
              "TICKMARK_LLM_EFFORT"):
        monkeypatch.setenv(k, "")          # registers the original state, restored after the test
        monkeypatch.delenv(k)
    monkeypatch.setattr(llm_proxy, "ROOT", str(tmp_path))
    assert llm_proxy.provider() == "anthropic"

    px = llm_proxy.LLMProxy.from_env(budget=20_000)
    tok = px.issue()
    code, out = px.handle(tok, json.dumps({"messages": [{"role": "system", "content": "be brief"},
                                                        {"role": "user", "content": "find it"}],
                                           "temperature": 0, "max_tokens": 1200}).encode())
    assert code == 200
    assert out["choices"][0]["message"]["content"] == '[{"cell": "A1"}]'
    assert px.budget - px.tokens[tok] == 100                     # charged from real usage
    assert sent["model"] == "claude-opus-5-5" and sent["system"] == "be brief"
    assert sent["messages"] == [{"role": "user", "content": "find it"}]
    assert "temperature" not in sent and sent["max_tokens"] >= 8000   # room for thinking
    assert sent["fallbacks"] == "default"
    assert "ANTHROPIC_API_KEY" not in sandbox.PASS_ENV
