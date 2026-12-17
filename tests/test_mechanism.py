"""The properties the incentive mechanism depends on. Each test is a claim we make to judges."""
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tickmark import refs  # noqa: E402
from tickmark.disguise import disguise  # noqa: E402
from tickmark.fixcheck import proof_of_fix  # noqa: E402
from tickmark.models import GENERATORS, var_model  # noqa: E402
from tickmark.mutate import measure, runs, write_mutant
from tickmark import linter  # noqa: E402
from tickmark.normalize import differing_cells  # noqa: E402
from tickmark.recalc import Calc  # noqa: E402
from tickmark.refs import Book  # noqa: E402
from tickmark.score import score_findings  # noqa: E402
from tickmark.task import Task  # noqa: E402


@pytest.fixture()
def var_wb(tmp_path):
    p = str(tmp_path / "var.xlsx")
    var_model(random.Random(3), p)
    return p


def _whale(var_wb, tmp_path):
    """Plant the London Whale error the way it happened: the whole column divides by SUM
    instead of AVERAGE, so every row is consistent and Excel-style checks see nothing."""
    b = Book.load(var_wb)
    run = next(r for r in runs(b) if "AVERAGE(" in b.formulas[r[0]])
    changes = {k: b.formulas[k].replace("AVERAGE(", "SUM(") for k in run}
    mut = str(tmp_path / "whale.xlsx")
    write_mutant(var_wb, mut, changes)
    return b, run, changes, mut


@pytest.mark.parametrize("name", sorted(GENERATORS))
def test_every_model_recalculates_to_finite_outputs(name, tmp_path):
    p = str(tmp_path / f"{name}.xlsx")
    GENERATORS[name](random.Random(5), p)
    b = Book.load(p)
    vals = Calc(p).run(b.outputs)
    assert b.outputs and all(v == v and abs(v) < 1e15 for v in vals.values())


def test_twins_differ_only_at_the_planted_cells(var_wb, tmp_path):
    b, run, changes, mut = _whale(var_wb, tmp_path)
    diff = differing_cells(var_wb, mut)
    assert list(diff) == ["xl/worksheets/sheet2.xml"]           # no metadata/timestamp tell
    assert diff["xl/worksheets/sheet2.xml"] == sorted(refs.split_key(k)[1] for k in run)


def test_linter_misses_the_whale(var_wb, tmp_path):
    b, run, changes, mut = _whale(var_wb, tmp_path)
    clean_flags = {f["cell"] for f in linter.audit(var_wb, k=50)}
    new_flags = {f["cell"] for f in linter.audit(mut, k=50)} - clean_flags
    assert not (new_flags & set(run))


def test_whale_understates_var_by_about_half(var_wb, tmp_path):
    b, run, changes, mut = _whale(var_wb, tmp_path)
    impact, base_impact, worst = measure(var_wb, mut, b)
    assert 0.4 < base_impact < 0.6                               # VaR roughly halved, as at JPMorgan


def test_proof_of_fix_accepts_the_real_fix_and_rejects_a_typed_number(var_wb, tmp_path):
    b, run, changes, mut = _whale(var_wb, tmp_path)
    ok, _ = proof_of_fix(var_wb, mut, run[0], b.formulas[run[0]], fill=run)
    assert ok                                                    # fix one cell, filled down the column
    ok, _ = proof_of_fix(var_wb, mut, run[0], b.formulas[run[0]])
    assert not ok                                                # fixing one row of the column is not enough


def test_a_typed_in_number_fails_proof_of_fix(tmp_path):
    p, m = str(tmp_path / "dcf.xlsx"), str(tmp_path / "m.xlsx")
    GENERATORS["dcf"](random.Random(2), p)
    b = Book.load(p)
    cell = b.outputs[0]
    typed = Calc(p).run([cell])[cell]
    write_mutant(p, m, cell, typed)                              # stale hardcode: right today
    ok, _ = proof_of_fix(p, m, cell, b.formulas[cell])
    assert ok
    ok, failed_at = proof_of_fix(p, m, cell, typed)              # "fix" by typing the number back
    assert not ok and failed_at >= 1                             # passes as written, fails once inputs move


def test_flagging_everything_earns_nothing(var_wb, tmp_path):
    b, run, changes, mut = _whale(var_wb, tmp_path)
    impact, base_impact, worst = measure(var_wb, mut, b)
    t = Task("t", "var", var_wb, mut, {"cell": run[0], "cells": run, "impact": impact}, {})
    every = [{"cell": c} for c in sorted(b.formulas)]
    s = score_findings(t, every, every, k=len(every))            # same flags on both twins: all neutral
    assert s.raw == 0 and not s.hit


def test_exact_hit_with_verified_fix_scores_full(var_wb, tmp_path):
    b, run, changes, mut = _whale(var_wb, tmp_path)
    impact, base_impact, worst = measure(var_wb, mut, b)
    t = Task("t", "var", var_wb, mut, {"cell": run[0], "cells": run, "impact": impact}, {})
    cell = run[3]
    s = score_findings(t, [{"cell": cell, "fix": b.formulas[cell]}], [])
    assert s.exact and s.fixed and s.raw == pytest.approx(1.0)
    s2 = score_findings(t, [{"cell": cell, "fix": None}], [])
    assert s2.exact and not s2.fixed and s2.raw == pytest.approx(0.5)


def test_disguise_keeps_the_logic(tmp_path):
    base, clean = str(tmp_path / "b.xlsx"), str(tmp_path / "c.xlsx")
    GENERATORS["loan"](random.Random(9), base)
    info = disguise(base, clean, random.Random(4))
    b0, b1 = Book.load(base), Book.load(clean)
    assert set(b1.sheets).isdisjoint({"Inputs", "Schedule"}) or info["rename"]
    assert len(b0.formulas) == len(b1.formulas)
    # final balance of an amortising loan is ~0 whatever the inputs: still true after disguise
    final = [k for k in b1.outputs if abs(Calc(clean).run([k])[k]) < 1e-3]
    assert final
