"""Hard tier: large operating models and semantic errors that stay consistent along a row."""
import math
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tickmark import linter, refs  # noqa: E402
from tickmark.agentkit import compact_view  # noqa: E402
from tickmark.fixcheck import proof_of_fix  # noqa: E402
from tickmark.models import GENERATORS, HARD_GENERATORS, operating_model  # noqa: E402
from tickmark.mutate import ALL_OPS, HARD_OPS, SEMANTIC  # noqa: E402
from tickmark.normalize import differing_cells  # noqa: E402
from tickmark.recalc import Calc  # noqa: E402
from tickmark.refs import Book  # noqa: E402
from tickmark.task import make_round  # noqa: E402


@pytest.fixture(scope="module")
def op_wb(tmp_path_factory):
    p = str(tmp_path_factory.mktemp("op") / "op.xlsx")
    operating_model(random.Random(1), p)
    return p


def test_operating_model_is_large_and_recalculates(op_wb):
    b = Book.load(op_wb)
    assert len(b.formulas) + len(b.constants) >= 800       # too big to read cell by cell on 12k tokens
    vals = Calc(op_wb).run(b.outputs)
    assert len(vals) >= 5 and all(math.isfinite(v) for v in vals.values())


def test_hard_tier_leaves_standard_rounds_alone():
    assert "operating" not in GENERATORS and set(HARD_GENERATORS) == {"operating"}
    assert not set(SEMANTIC) & set(ALL_OPS)                 # published standard rounds stay identical


@pytest.mark.parametrize("op, before, sheet, expect", [
    ("drop_annualization", "=C6*Inputs!$B$16/12", "P&L", "=C6*Inputs!$B$16"),
    ("drop_annualization", "=B8*(1+Inputs!$B$4)^(1/12)", "Segments", "=B8*(1+Inputs!$B$4)^(1)"),
    ("omit_term", "=C9+C15+C21", "Segments", None),
])
def test_semantic_operators_make_the_intended_change(op_wb, op, before, sheet, expect):
    b = Book.load(op_wb)
    after = SEMANTIC[op](before, sheet, f"{sheet}!C30", b, random.Random(0))
    if expect is not None:
        assert after == expect
    else:
        assert after in ("=C9+C21", "=C9+C15")             # one block dropped, never the first


def test_wrong_driver_swaps_for_an_input_of_the_same_kind(op_wb):
    b = Book.load(op_wb)
    k = next(k for k, f in b.formulas.items() if "MAX(0," in f)        # tax: profit * tax rate
    after = SEMANTIC["wrong_driver"](b.formulas[k], refs.split_key(k)[0], k, b, random.Random(2))
    assert after and after != b.formulas[k]
    new = [t for t in refs.tokens(after) if "$" in t.value][0].value
    v = b.constants[refs.key("Inputs", new.split("!")[1].replace("$", ""))]
    assert 0 < v < 1                                        # a rate replaced by another rate


@pytest.fixture(scope="module")
def hard_round(tmp_path_factory):
    return make_round(5, 2, str(tmp_path_factory.mktemp("hard")), tier="hard")


def test_hard_round_passes_every_gate(hard_round):
    assert len(hard_round) == 2
    for t in hard_round:
        m = t.mutation
        assert m["op"] in HARD_OPS and m["impact"] > 1e-4                   # observable gate
        cells = set(m["cells"])
        on_clean = {f["cell"] for f in linter.audit(t.clean)}
        assert not any(f["cell"] in cells and f["cell"] not in on_clean     # linter gate
                       for f in linter.audit(t.mutant))
        diff = differing_cells(t.clean, t.mutant)                          # clean twin: no other tell
        assert sum(len(v) for v in diff.values()) == len(cells)


def test_hard_task_is_fixable(hard_round):
    t = hard_round[0]
    m = t.mutation
    run = sorted(m["cells"]) if len(m["cells"]) > 1 else None
    ok, _ = proof_of_fix(t.clean, t.mutant, m["cell"], m["before"], fill=run)
    assert ok                                               # restoring the formula passes Proof-of-Fix


def test_compact_view_keeps_input_labels_and_fits(op_wb):
    view = compact_view(op_wb)
    assert "Annual salary per head" in view and "Tax rate" in view
    assert len(view) // 4 < 4000                            # fits a 12k-token run with room to answer


# --- tier ladder ------------------------------------------------------------------------------

from tickmark import tiers  # noqa: E402
from tickmark.arena import ArenaState  # noqa: E402
from tickmark.models import loan, var_model  # noqa: E402


def test_tier_climbs_only_after_a_saturated_streak():
    t, s = "standard", 0
    for _ in range(tiers.STREAK - 1):
        t, s, up = tiers.update(t, s, 1.0, has_pool=True)
        assert t == "standard" and not up
    t, s, up = tiers.update(t, s, 1.0, has_pool=True)
    assert (t, s, up) == ("hard", 0, True)


def test_one_unsaturated_round_resets_the_streak():
    t, s, _ = tiers.update("standard", tiers.STREAK - 1, 0.5, has_pool=False)
    assert (t, s) == ("standard", 0)


def test_tier_never_passes_the_top_or_needs_a_missing_pool():
    assert tiers.update("hard", tiers.STREAK, 1.0, has_pool=False)[0] == "hard"     # no pool: hard is the top
    assert tiers.update("real", tiers.STREAK, 1.0, has_pool=True)[0] == "real"


def test_solved_share_counts_fully_solved_tasks():
    assert tiers.solved_share([[1.0, 1], [0.95, 1], [0.4, 1], [0.0, 1]]) == 0.5
    assert tiers.solved_share([]) == 0.0


def test_old_state_files_load_at_the_standard_tier(tmp_path):
    p = tmp_path / "state.json"
    p.write_text('{"champion_uid": 3, "champion_sha": "ab", "evaluated": {}, "round": 7}')
    st = ArenaState.load(str(p))
    assert (st.tier, st.tier_streak, st.round) == ("standard", 0, 7)


def test_real_tier_needs_a_pool(tmp_path):
    with pytest.raises(ValueError):
        make_round(1, 1, str(tmp_path), tier="real")


def test_real_tier_builds_every_task_from_the_pool(tmp_path):
    pool = []
    for i, gen in enumerate([loan, var_model]):
        p = str(tmp_path / f"pool{i}.xlsx")
        gen(random.Random(i), p)
        pool.append(p)
    ts = make_round(4, 2, str(tmp_path / "round"), tier="real", pool=pool)
    assert ts and all(t.model.startswith("pool:") for t in ts)
    for t in ts:
        assert t.mutation["impact"] > 1e-4
