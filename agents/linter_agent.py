"""Baseline miner: the free rule engine (the Linter Floor). Earns nothing by design."""
from tickmark import linter


def audit(path, k=5):
    return linter.audit(path, k)
