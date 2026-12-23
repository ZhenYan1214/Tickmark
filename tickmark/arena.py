"""Champion–challenger evaluation: how a validator spends compute and sets weights.

Running every miner's LLM agent on every task every round would cost validators more than
the subnet earns. Instead:
  * an agent is identified by the sha256 of its code; unchanged code is not re-run;
  * each round, the reigning champion and up to MAX_CHALLENGERS new agents run on the same
    fresh tasks;
  * a challenger takes the crown only if it beats the champion by MARGIN on those tasks
    (the OpenRoboto/SOMA rule: the next base must beat the current one);
  * a challenger must also not fall behind the champion on any error class (tail gate), so it
    cannot win by trading whole-column errors for easy single-cell ones;
  * a champion that no longer beats the free linter on fresh tasks loses the crown (no rent);
  * near-copies of an earlier agent are ignored (earliest commit wins).
Weights: only skill above the free linter is paid. The paid fraction is
min(1, champion score / QUALITY_TARGET); the rest goes to BURN_UID (the owner's UID 0, whose
emission is burned), and when nobody beats the linter everything is burned. Of the paid part the
champion takes CHAMPION_SHARE; the rest is shared by other agents that beat the linter, in
proportion to (score * DECAY^age)^3, where age counts rounds since the agent was last run.

`settle` is pure: given the scores, it decides the crown and the weights. `tickmark verify`
re-runs it on a published receipt to show the weights were not chosen by hand.
"""
from __future__ import annotations

import difflib
import hashlib
import io
import json
import os
import re
import tokenize
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field

from .sandbox import run_agent
from .score import TaskScore, class_margins, round_scores, score_findings

MAX_CHALLENGERS = 8
MARGIN = 0.05            # challenger must score >= champion * (1 + MARGIN) + MIN_GAP
MIN_GAP = 0.01
CHAMPION_SHARE = 0.7
QUALITY_TARGET = 0.5     # a champion scoring this far above the linter releases the full emission
BURN_UID = 0             # subnet owner's UID: weight set here is burned, not paid to a miner
DECAY = 0.97             # per round, for non-champion agents' standing credit
TAIL_TOL = 0.05          # a challenger may trail the champion by at most this on any error class
TAIL_MIN_TASKS = 2       # classes with fewer tasks in the round are too noisy to gate on
CLASSES = {
    "range_truncation": "reference", "shift_reference": "reference",
    "sign_flip": "logic", "wrong_aggregate": "logic",
    "stale_hardcode": "input", "input_unit_slip": "input",
}


def error_class(op: str) -> str:
    """Coarse error family; every filled_* (whole-column, London-Whale-type) error is 'filled'."""
    return "filled" if op.startswith("filled_") else CLASSES.get(op, "other")
COPY_THRESHOLD = 0.92    # token-sequence similarity above which a later agent is a copy
LINTER_AGENT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agents", "linter_agent.py")


@dataclass
class Agent:
    uid: int
    path: str
    commit_block: int
    sha256: str = ""

    def __post_init__(self):
        if not self.sha256:
            self.sha256 = code_hash(self.path)


@dataclass
class ArenaState:
    champion_uid: int | None = None
    champion_sha: str | None = None
    evaluated: dict = field(default_factory=dict)     # sha -> {"uid", "score", "block", "round"}
    round: int = 0
    tier: str = "standard"                            # task tier of the next round (tiers.py)
    tier_streak: int = 0                              # rounds in a row the champion saturated it

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf8") as f:
            json.dump(asdict(self), f, indent=1)

    @classmethod
    def load(cls, path: str) -> "ArenaState":
        if not os.path.exists(path):
            return cls()
        with open(path, encoding="utf8") as f:
            return cls(**json.load(f))


def code_hash(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _token_stream(path: str) -> list[str]:
    """Code tokens with names, comments and literals erased, so renaming hides nothing."""
    with open(path, "rb") as f:
        src = f.read()
    out = []
    try:
        for t in tokenize.tokenize(io.BytesIO(src).readline):
            if t.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT,
                          tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER):
                continue
            if t.type == tokenize.NAME and not re.match(r"^(def|class|return|if|else|elif|for|while|in|import|from|try|except|with|lambda|and|or|not|is|None|True|False)$", t.string):
                out.append("N")
            elif t.type in (tokenize.STRING, tokenize.NUMBER):
                out.append("L")
            else:
                out.append(t.string)
    except (tokenize.TokenError, SyntaxError):
        out = re.findall(r"\S+", src.decode("utf8", "ignore"))
    return out


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _token_stream(a), _token_stream(b), autojunk=False).ratio()


def drop_copies(agents: list[Agent]) -> tuple[list[Agent], dict[int, int]]:
    """Keep the earliest-committed of any group of near-identical agents."""
    kept, copies = [], {}
    for a in sorted(agents, key=lambda x: (x.commit_block, x.uid)):
        orig = next((k for k in kept if k.sha256 == a.sha256 or similarity(k.path, a.path) >= COPY_THRESHOLD), None)
        if orig is None:
            kept.append(a)
        else:
            copies[a.uid] = orig.uid
    return kept, copies


def evaluate(agent_paths: dict[str, str], tasks, k: int = 5, workers: int = 6,
             proxy=None, progress=None) -> dict[str, list[TaskScore]]:
    """Run each agent on each task's mutant and clean twin; score. Always includes 'linter'.
    progress(done, total) is called after each task."""
    paths = dict(agent_paths)
    paths.setdefault("linter", LINTER_AGENT)
    per = {n: [] for n in paths}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i, t in enumerate(tasks, 1):
            futs = {n: (ex.submit(run_agent, p, t.mutant, k, 180.0, proxy), ex.submit(run_agent, p, t.clean, k, 180.0, proxy))
                    for n, p in paths.items()}
            for n, (fm, fc) in futs.items():
                (om, _), (oc, _) = fm.result(), fc.result()
                per[n].append(score_findings(t, om, oc, k=k))
            if progress:
                progress(i, len(tasks))
    return per


def tail_ok(challenger: dict, champion: dict) -> tuple[bool, list[str]]:
    """Per-class gate: the challenger may not trail the champion by more than TAIL_TOL on any
    error class that has at least TAIL_MIN_TASKS tasks this round. Returns (ok, failing classes)."""
    bad = [c for c, (m, n) in sorted(champion.items())
           if n >= TAIL_MIN_TASKS and c in challenger and challenger[c][0] < m - TAIL_TOL]
    return not bad, bad


def settle(state: ArenaState, current: dict[int, str], lineup: list[dict],
           scores: dict[int, float], by_class: dict[int, dict]) -> tuple[ArenaState, dict[int, float], dict]:
    """Decide the crown and the weights from one round's scores. Pure and deterministic.

    current:  uid -> code sha256 of every eligible (non-copy) agent this round
    lineup:   [{"uid", "sha256", "commit_block", "role": "champion" | "challenger"}] that ran
    scores:   uid -> round score (margin over the linter, >= 0)
    by_class: uid -> {error class: [mean margin, n tasks]}
    """
    rnd = state.round + 1
    new = ArenaState(state.champion_uid, state.champion_sha, {k: dict(v) for k, v in state.evaluated.items()}, rnd)
    new.tier, new.tier_streak = state.tier, state.tier_streak
    for a in lineup:
        new.evaluated[a["sha256"]] = {"uid": a["uid"], "score": scores.get(a["uid"], 0.0),
                                      "block": a["commit_block"], "round": rnd}
    champ = next((a for a in lineup if a["role"] == "champion"), None)
    champ_score = scores.get(champ["uid"], 0.0) if champ else 0.0
    reasons = {}
    lost = False
    if champ and champ_score <= 0:
        new.champion_uid = new.champion_sha = None          # no rent: it must keep beating the linter
        lost, champ = True, None
        reasons["champion"] = "no longer beats the linter on fresh tasks: crown vacated"
    dethroned = False
    challengers = sorted((a for a in lineup if a["role"] == "challenger"),
                         key=lambda a: (-scores.get(a["uid"], 0.0), a["commit_block"], a["uid"]))
    for a in challengers:
        s = scores.get(a["uid"], 0.0)
        if s <= 0:
            reasons[a["uid"]] = "does not beat the linter"
            continue
        if champ is not None:
            need = champ_score * (1 + MARGIN) + MIN_GAP
            if s < need:
                reasons[a["uid"]] = f"score {s:.4f} below the {need:.4f} needed to dethrone"
                continue
            ok, bad = tail_ok(by_class.get(a["uid"], {}), by_class.get(champ["uid"], {}))
            if not ok:
                reasons[a["uid"]] = "tail gate: behind the champion on " + ", ".join(bad)
                continue
        new.champion_uid, new.champion_sha, dethroned = a["uid"], a["sha256"], True
        reasons[a["uid"]] = "takes the crown"
        break
    if new.champion_uid is not None and current.get(new.champion_uid) != new.champion_sha:
        new.champion_uid = new.champion_sha = None

    # standing credit: the latest score of each agent's current code, decayed by age
    known = {}
    for sha, rec in new.evaluated.items():
        u = rec["uid"]
        if u != BURN_UID and current.get(u) == sha:
            known[u] = rec["score"] * DECAY ** (rnd - rec.get("round", rnd))
    top = known.get(new.champion_uid, 0.0) if new.champion_uid is not None else max(known.values(), default=0.0)
    paid = min(1.0, max(0.0, top) / QUALITY_TARGET)
    weights: dict[int, float] = {}
    others = {u: s ** 3 for u, s in known.items() if s > 0 and u != new.champion_uid}
    z = sum(others.values())
    if new.champion_uid is not None and paid > 0:
        weights[new.champion_uid] = paid * (CHAMPION_SHARE if others else 1.0)
    rest = paid - sum(weights.values())
    for u, v in others.items():
        weights[u] = rest * v / z
    burn = max(0.0, 1.0 - sum(weights.values()))
    if burn > 1e-12:
        weights[BURN_UID] = weights.get(BURN_UID, 0.0) + burn
    decision = {"round": rnd, "champion": new.champion_uid, "dethroned": dethroned,
                "champion_lost": lost, "paid_share": round(paid, 6), "burned_share": round(burn, 6),
                "reasons": {str(k): v for k, v in reasons.items()}}
    return new, weights, decision


def run_round(state: ArenaState, agents: list[Agent], tasks, k: int = 5,
              proxy=None, progress=None) -> tuple[ArenaState, dict[int, float], dict]:
    """One validator round. Returns (new_state, weights by uid, report)."""
    agents = [a for a in agents if a.uid != BURN_UID]           # the owner's UID never competes
    kept, copies = drop_copies(agents)
    by_uid = {a.uid: a for a in kept}
    champion = by_uid.get(state.champion_uid) if state.champion_uid is not None else None
    if champion and champion.sha256 != state.champion_sha:
        champion = None                                   # the champion changed its code: it must re-qualify
    fresh = [a for a in kept if a.sha256 not in state.evaluated and (champion is None or a.uid != champion.uid)]
    challengers = sorted(fresh, key=lambda a: (a.commit_block, a.uid))[:MAX_CHALLENGERS]
    lineup = ([champion] if champion else []) + challengers
    per = evaluate({str(a.uid): a.path for a in lineup}, tasks, k=k, proxy=proxy,
                   progress=progress) if lineup else {"linter": []}
    floor = per.pop("linter")
    classes = [error_class(t.mutation.get("op", "")) for t in tasks]
    scores = {int(u): s for u, s in round_scores(per, floor).items()} if per else {}
    by_class = {int(u): class_margins(ss, floor, classes) for u, ss in per.items()}
    meta = [{"uid": a.uid, "sha256": a.sha256, "commit_block": a.commit_block,
             "role": "champion" if champion is not None and a is champion else "challenger"} for a in lineup]
    current = {a.uid: a.sha256 for a in kept}
    new, weights, decision = settle(state, current, meta, scores, by_class)
    report = {"scores": scores, "champion": new.champion_uid, "dethroned": decision["dethroned"],
              "decision": decision, "copies": copies, "ran": [a.uid for a in lineup],
              "agent_runs": 2 * len(tasks) * (len(lineup) + 1),
              # everything `tickmark verify` needs to recompute the weights
              "lineup": meta, "current": current, "classes": classes,
              "per_task": {"linter": [[t.raw, t.weight] for t in floor],
                           **{u: [[t.raw, t.weight] for t in ss] for u, ss in per.items()}}}
    return new, weights, report


def cost_per_round(n_tasks: int, n_agents_run: int, tokens_per_run: int = 12_000,
                   usd_per_m_tokens: float = 0.30) -> float:
    """Upper bound of a validator's LLM spend for one round (two twins per task)."""
    return 2 * n_tasks * n_agents_run * tokens_per_run * usd_per_m_tokens / 1e6
