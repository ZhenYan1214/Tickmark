# Tickmark subnet design

**One sentence:** given a financial model, can the miner point to the cell whose error
changes the bottom line, and give a fix that keeps the model right under any assumptions?

The validator controls the truth because it planted the error. Nothing is judged by an
LLM, so nothing can be prompt-injected. In testing terms this is **mutation testing for
financial models**, with an untouched twin to measure false alarms and every error weighted by
the money it moves.

**Track 1 asks, and where Tickmark answers:**

| Track 1 asks for | Tickmark |
|---|---|
| Data collection and validation, "filtering out duplicate or poisoned data" | The validator generates every task and keeps its truth; Observable and Linter gates drop tasks that move no output or that a rule engine already solves; real-world workbooks join only if they recalculate |
| Consensus that resists "collusion, Sybil attacks, and weight-copying" | Answer hash committed on chain before agents run; receipts that re-derive the weights; per-validator salts; Copy Guard for renamed agents; drand-timelocked agent commitments (the reveal is proven on testnet) |
| A prototype consistent with the proposed mechanism | The same `score.py` and `arena.py` run in the simulation, on the local chain and in `tickmark verify` |

## 1. Incentive mechanism (30%)

### A round

1. **Task Bank.** Generators build realistic models (DCF, loan schedule, VaR, cash plan,
   portfolio) with random size, layout and numbers, mixed with a validator's **private
   pack** or a real-world corpus (`tickmark/corpus.py`: a workbook joins only if it
   recalculates). A per-validator **secret salt** (`round_seed(..., salt)`) means no miner
   can precompute a round from the public chain. *Roadmap:* LLM-generated model structures.
2. **Disguise.** Sheets renamed, labels swapped for synonyms, each sheet offset, money
   inputs rescaled, and **blank rows and columns inserted between blocks** with every
   reference rewritten, accepted only if every copied run stays intact (so the disguise adds
   no linter tells). Logic unchanged; tested on all five generators.
3. **Plant one error.** Operators: `range_truncation`, `sign_flip`, `shift_reference`,
   `wrong_aggregate`, `stale_hardcode`, and **filled** variants where the whole column is
   wrong, which is the London Whale pattern and invisible to consistency checks;
   `filled_lost_anchor` (forgot the `$` when filling down) and `input_unit_slip` (typed
   8 for 8%). A mistyped input stays mistyped in every scenario.
4. **Observable Gate.** Keep a mutant only if it moves a bottom-line output in at least
   one of 12 input scenarios.
5. **Linter Gate.** Keep it only if our free Excel-style linter misses it. Tasks a rule
   engine can solve would waste everyone's compute.
6. **Clean Twin.** The unmodified copy goes through the same writer and normalizer, so the
   two files differ **only** at the planted cells: no timestamps, zip order or metadata
   tells. Tested in `tests/test_mechanism.py`.

### Agents, not endpoints

Miners commit a hash of their agent code on-chain. The validator runs the agent in a
sandbox on **one file at a time**: it never sees a mutant next to its twin, so it cannot
diff them. Its only network is the **LLM Proxy** (`tickmark/llm_proxy.py`): the agent
gets a one-time token, never the validator's key, with a 12k-token budget per run,
revoked when the run ends. The proxy's ledger is the validator's cost record.

### Scoring (`tickmark/score.py`)

| Rule | What it stops |
|---|---|
| **Clean Twin differential:** a flag counts only if it is on the mutant and not on the twin | flag-everything |
| **Chance correction:** location earns only what beats a random flag | guessing on large column errors |
| 0.25 penalty per wrong flag | spraying guesses |
| **Proof-of-Fix:** the fix is applied (filled down the run for column errors) and the model must match the clean one in 20 random input scenarios | typing the right number back in |
| **Materiality Weighting:** weight = 0.25 + 0.75 × min(1, impact / 5%) | effort on errors nobody pays to find |
| **Linter Floor:** score = miner minus linter | paying for what a script does |

A located error without a fix earns half. A verified fix earns the rest.

### Champion–Challenger (`tickmark/arena.py`)

- An agent is identified by the sha256 of its code. Unchanged code is not re-run, except for the
  two agents the crown is between.
- Each round the champion, the **runner-up** and up to **8** new challengers run on the same fresh
  tasks.
- A challenger is crowned only if it beats the champion by **5% + 0.01**: the next
  champion must beat the current one. The comparison uses the mean of every round the two have
  shared, so a rematch can undo a lucky crown and one lucky round cannot undo the rematch.
- **Copy Guard:** code token similarity ≥ 0.92 to an earlier commit is ignored; the
  earliest commit wins.
- **Tail gate:** the challenger must also be within 0.05 of the champion on every error
  class (reference, logic, input, filled/whole-column) that has at least 2 tasks in their
  shared rounds, so it cannot win by trading the hard, expensive errors for easy ones.
- **No rent:** the champion re-runs every round on fresh tasks. If it no longer beats the
  linter, the crown is vacated.
- **Burn:** only skill above the linter is paid. Paid share = min(1, champion score / 0.5);
  the rest goes to the owner's UID 0 and is burned. If nobody beats the linter, everything is
  burned. Of the paid share the champion gets **70%**; the rest is shared
  ∝ (score × 0.97^age)³ among other agents that beat the floor, where age is rounds since
  the agent last ran, so old scores fade.
- The decision is a pure function (`arena.settle`). Each round the validator publishes a
  receipt, and `python -m tickmark verify` re-runs `settle` on it and diffs the result with
  the u16 vector that was sent.

### Commitments that cannot be gamed

- **Answer key first.** Before any agent runs, the validator commits
  `tm-answers:<round block>:sha256(answer key + nonce)` from its hotkey. The answer key lists
  every planted cell plus the sha256 of each mutant and clean workbook. The nonce is published
  in the receipt afterwards, so a validator cannot move an error after seeing the outputs.
- **Sealed agents.** `miner_commit --seal-minutes N` encrypts the `URL#sha256` commitment to a
  drand round N minutes ahead (`set_commitment` with a TimelockEncrypted field). The chain
  decrypts it itself; until then nobody can fetch or tune against the agent. A sealed agent
  counts from the block it opens at.

### Attacks we ran (local simulation, 16 tasks, seed 21)

| Agent | Found | Verified fix | Score |
|---|---|---|---|
| Linter (Excel-style rules) | 0 | 0 | 0.000 |
| Rules + finance knowledge (no LLM) | 7 | 7 | 0.450 |
| Reference agent, rules only (no LLM key yet) | 7 | 7 | 0.450 |
| Attack: flag first cells | 0 | 0 | 0.000 |
| Attack: random flags | 9 (1 exact by luck, 54 wrong) | 0 | 0.000 |
| Attack: file forensics | 0 | 0 | 0.000 |
| LLM agents | see the LLM scorecard below | | |

### LLM scorecard (24 tasks, seed 21, Claude Opus 5.5)

`python sim/run_round.py --tasks 24 --seed 21 --agents linter rules_plus llm tickmark --budget 30000`

| Agent | Exact cell found | Verified fix | False alarms | Score |
|---|---|---|---|---|
| Linter (Excel-style rules) | 0 | 0 | 0 | 0.000 |
| Rules + finance knowledge (no LLM) | 11 | 11 | 0 | 0.464 |
| One Claude call on the whole sheet (`agents/llm_agent.py`) | 22–23 | 21–22 | 0–1 | 0.870–0.890 |
| First reference agent: rules + Claude + self-check | 17 | 17 | 3 | 0.680 |
| **Reference agent now: Claude first, rules only break ties** (`agents/tickmark_agent.py`) | 22 | 22 | 0 | **0.913** |

The single call's range is two runs on the same tasks: the same model gives slightly different
answers each time.

What this says:

- **The synthetic tasks are too easy for a frontier model.** One call locates 23 of 24 planted
  errors and fixes 22, so these tasks barely separate strong agents. A harder task tier
  (larger models, subtler errors) is the next mechanism change.
- **The first reference agent lost to a single call, and we fixed why.** On five of its seven
  misses it flagged the right cell on the clean twin as well, so the flag counted as neutral: its
  rule candidates fire whether or not the cell is wrong. The clean twin did its job. The reference
  agent now leads with the LLM, uses rules only to break ties, and verifies each fix by
  recalculation. It scores 0.913 with no false alarms, slightly ahead of the single call; one task
  apart is within run-to-run noise.
- **Cost:** about $2.2–2.5 per 96-call run (278k–433k input and 39k–56k output tokens).

### Hard tier (`--tier hard`, 12 tasks, seed 21, Claude Opus 5.5)

`python sim/run_round.py --tier hard --tasks 12 --seed 21` (validators: `TICKMARK_TIER=hard`).
Large monthly operating models (900–1,600 cells: product lines, P&L, cash, annual summary) and
semantic errors that stay consistent along a row: a dropped `/12`, a lookalike input (Capex
driven by the wrong rate), a forgotten product line in a total, a reference to another line.
Unusual but correct formulas (tax floored with `MAX(0, ...)`) act as decoys.

| LLM budget per run | Agent | Exact cell found | Verified fix | False alarms | Score |
|---|---|---|---|---|---|
| 12k tokens (the validator's) | Linter | 1 | 1 | 38 | 0.000 |
| | Rules + finance knowledge | 0 | 0 | 36 | 0.000 |
| | One Claude call on the whole sheet | 0 | 0 | 0 | 0.000 (prompt exceeds the budget) |
| | Reference agent (compact view: a copied row is one line) | 12 | 12 | 0 | **1.000** |
| 60k tokens | One Claude call on the whole sheet | 12 | 12 | 0 | 0.947 |

What this says:

- **The hard tier rewards efficiency, not deeper reasoning.** Within the validator's budget only
  an agent that reads selectively scores. Given five times the tokens, a single call also finds
  every error, at about $0.22 per file against about $0.04 for the reference agent.
- **These semantic errors are not hard for a frontier model once it sees the model.** Real
  headroom is in real workbooks: on the Enron corpus about half the faults are still missed. The
  next tier plants errors into real-world pool workbooks (`make_round(pool=...)`), with more than
  one error and more decoys per workbook.

### Real tier and the tier ladder (`--tier real`, 12 tasks, seed 21, Claude Opus 5.5)

`python sim/run_round.py --tier real --pool <dir> --tasks 12 --seed 21 --budget 60000`.
Every base workbook comes from the pool: here the 19 Enron workbooks Tickmark can recalculate
(kept private; only these aggregates are published). Every error type is drawn, standard and
semantic. Real workbooks bring their own decoys: odd but intended formulas, and errors of their
own, which the clean twin keeps too, so flagging them earns nothing and costs nothing. To find
the ceiling, the token cap was five times the validator's.

| Agent | Exact cell found | Verified fix | False alarms | Score |
|---|---|---|---|---|
| Linter | 0 | 0 | 9 | 0.000 |
| Rules + finance knowledge | 0 | 0 | 10 | 0.000 |
| One Claude call on the whole sheet | 7 | 7 | 6 | 0.377 |
| Reference agent | 7 | 7 | 3 | **0.489** |

What this says:

- **Real workbooks still have headroom.** With five times the tokens, a frontier model fixes 7
  of 12. Four tasks beat both Claude agents: a sign flip filled down a row, a reference moved
  to the next row, a SUM replaced by an AVERAGE, and an input entered in the wrong unit.
- **The tier ranks agents.** Each Claude agent solved one task the other missed, and the
  reference agent made half the false alarms, so it leads by 0.11.

**The ladder** (`tickmark/tiers.py`): standard → hard → real.

- When the champion fully solves at least 80% of a round's tasks for 3 rounds in a row, the
  validator moves one tier up. It never moves down: easier tasks would only pay for what the
  subnet has already learned.
- `TICKMARK_TIER` pins a tier. `TICKMARK_POOL` adds real workbooks; without it, hard is the top.
- The tier, the champion's solved share and the next tier go into every round's log line.
- Cost: building a real task takes about 3 minutes, so 12 real tasks take about 35 minutes, well
  inside the 72-minute round.

### Ablation (`sim/ablation.py`, details in ABLATION.md)

With every defence on, a round where only cheaters compete pays them 12% and burns the rest.
Without the burn they get 100%; without disguise 42%; without the copy guard 37%; without the
false-flag penalty 20%. The linter floor, Proof-of-Fix, chance correction and the clean twin
show no measurable effect against these attacks, and ABLATION.md says why for each.

### Real-error scorecard (Enron Errors Corpus)

36 real errors that Enron staff found in their own spreadsheets, identified through the
company's emails (Schmitz & Jannach, VL/HCC 2016; fault annotations from
[TU Graz](https://spreadsheets.sai.tugraz.at/?p=343)). 26 workbooks carry machine-readable
fault locations. Run with `python sim/real_errors.py --convert` (needs LibreOffice to read
the legacy .xls files). Location only: the corpus has no corrected workbooks, so no Proof-of-Fix.

| Agent | Fault (or a cell next to it) ranked first | Exact faulty cell in top 5 |
|---|---|---|
| Linter (free, Excel-style rules) | 4 / 26 | 9–10 / 26 (varies with tie order) |
| Rules + finance knowledge | 4 / 26 | 9 / 26 |
| Reference agent, rules only (no LLM key yet) | 4 / 26 | 9 / 26 |
| Random flags (expected by chance: 5.3 / 26) | 3–5 / 26 | 3–5 / 26 |
| One Claude call on the whole sheet (two runs) | 12 / 26 | 12–13 / 26 |
| First reference agent: rules + Claude + self-check | 13 / 26 | 14 / 26 (110 flags) |
| Reference agent now: Claude first | 11 / 26 | 13 / 26 (49 flags) |

What this says: hand-written rules add nothing over a free linter. With Claude, both LLM agents
rank the fault first about three times as often as the linter (12–13 vs 4 of 26), on errors real
analysts made. That gap is what the subnet pays miners to close. 26 workbooks is a small sample,
so differences of one or two workbooks between the LLM agents are noise. Dropping the rules'
own findings halved the flags (110 to 49) at about the same hit rate. Cost: about $3 per run of
50 calls (about $0.06 per real workbook). The data stays private (it contains Enron business content); only these
aggregates are published.

## 2. Technical execution (25%)

- Pure Python, headless: `openpyxl` to read and write, `formulas` to recalculate. No
  Excel or LibreOffice needed by validators.
- Recalculating a model takes 0.1–1.5 s. Proof-of-Fix runs 20 scenarios on one compiled
  model.
- Seeded: tasks derive from a seed. The same seed should give the same round, but live round 4 showed
  that on the hard tier it does not always ([below](#round-4-the-first-hard-tier-round)).
- Tests (`tests/`, 63 passing) assert the claims above: twins differ only at planted
  cells; the London Whale column error halves VaR and the linter misses it; a typed-in
  number fails Proof-of-Fix; flag-everything scores zero; an exact hit with a verified fix
  scores 1.0; a renamed copy of an agent is caught; the champion keeps the crown against
  a 3% better challenger and loses it to a clearly better one; the proxy hides the key and
  enforces the budget; the audit report says the London Whale VaR doubles once fixed.
- Local chain (2026-12-17, `proof/localnet/`): a real Subtensor node (Docker localnet).
  - The run:
    - The owner created a subnet.
    - A validator on a separate coldkey from six miners registered and staked.
    - The miners committed agents.
    - The validator ran two rounds, committing the answer digest before each one, and set weights.
  - The weight row read back from the chain equals the receipt's u16 vector exactly.
  - The next epoch paid the two honest agents 0.70 / 0.30 and the four cheaters 0.
  - `tickmark verify` passes on both receipts.
  - The run found a real bug. Commitments over 128 bytes, i.e. every pinned GitHub URL, came
    back as `bigraw:…` and would all have been rejected. It is fixed and covered by a test.
  - Not proven there: the drand timelock reveal and commit-reveal weights. The public localnet
    image is runtime spec 424 and testnet is 508.
- Testnet, NetUID 751 (first live round 2026-12-23; receipts in `receipts/`, logs in `logs/`):
  - 3 validators with permits and 10 miners on a separate coldkey are registered. All three
    validators ran the first round: round block 8722080, 8 standard tasks, Claude Haiku 5.5.
  - Owner's validator: reference agent 0.912, single Claude call 0.717, rules only 0.417, free linter
    and the four attacks that ran 0 (0 on all three validators). The fifth attack waits for the next round (8 challengers per round).
  - Answer digest: extrinsic 8722096-0008, sent before any agent ran. Weights: 8722110-0006.
  - The two pieces localnet could not show work here. Commit-reveal: the weights the chain
    revealed (0.70 / 0.25 / 0.05) match the receipt. Drand timelock: a miner sealed at block
    8722003 was opened by the chain at block 8722015, then dropped as a copy of an earlier agent.
  - The run found another real bug: SDK 11.3.11 returns a revealed commitment without its first
    letter (`ttps://`), which would have rejected every sealed agent. Fixed and covered by a test.
  - **The validators did not all agree, and that changed the mechanism.** Same tasks, but Claude
    answers differently from run to run: on v1 the reference agent missed one task more, so v1
    crowned the single Claude call (0.894 against 0.771) while the owner and v2 crowned the
    reference agent. Under the old rule evaluated code never ran again, so v1 could have stayed
    split for good. The runner-up now gets a rematch every round, and a round has 12 tasks instead
    of 8. In simulation with the shipped `settle` (`python sim/crown_agreement.py`, assumed skill
    gap close to this round's), the stronger agent holds the crown after 20 rounds in 93% of cases
    instead of 69%, and all three validators agree in 84% instead of 60%.
  - **Rounds 2 and 3** (blocks 8723520 and 8723880, 12 tasks). v1's first rematch gave the crown
    back to the reference agent (0.917 against 0.832), and in round 3 all three validators crowned
    it (1.000 / 0.913 / 1.000). The owner's validator has no round 2: it stopped before settling and
    the cause was not logged; the run script now logs errors and retries. Three rounds are a small
    sample, not proof that validators always converge.
  - The fifth attack, `template_diff`, scored 0.047 in round 2 on v1 and v2 (it located errors by
    diffing the public templates, and fixed none) and 0 in round 3 on the owner's validator.
  - Miner incentive on chain at block 8724111: 69.2% / 25.8% / 5.0% for the three honest agents, 0 for
    the linter, all five attacks and the copy. Snapshots: `proof/testnet/`.
  - Known gap: each validator climbs the difficulty ladder from its own history, so one that misses
    a round can sit a tier behind the others for a round.

### Round 4: the first hard-tier round

Block 8724240, 2026-12-23, 12 hard tasks, Claude Haiku 5.5, the validator's 12k-token budget.

| | Owner's validator | v1 |
|---|---|---|
| Reference agent (UID 3) | 0.862, 11 of 12 fully solved | 0.958, 11 of 12 fully solved |
| Single Claude call (UID 4) | 0, 0 of 12 | 0, 0 of 12 |
| Weights sent | UID 3 0.70, UID 5 0.30 | UID 3 0.70, UID 5 0.2995, UID 11 0.0005 |
| Answer digest / weights extrinsic | 8724318-0006 / 8724369-0008 | 8724423-0006 / 8724474-0008 |

Miner incentive on chain at block 8727972: UID 3 70.5%, UID 5 (rules only) 29.5%, everyone else 0
(`proof/testnet/metagraph_8727972.json`).

**What went right.** The ladder moved up by itself, the reference agent held the crown, and both
receipts pass `tickmark verify`.

**What it exposed. Neither problem is fixed yet.**

1. **Scores outlive their tier.** An agent that is neither champion nor runner-up is not run again;
   it keeps its last score, decayed 3% a round. The rules-only agent earned 0.417 on easy tasks in
   round 1. When the single Claude call dropped to 0 on the hard tier, that old score took almost
   the whole challenger share, although the rules agent scores 0 on hard tasks in simulation. A
   standing score should count only on the tier it was earned on.
2. **The same seed gave different tasks.** Neither validator used a private salt, yet 3 of their 12
   tasks differ (t9, t10, t11). The likely cause: the linter gate reads the linter's top five
   warnings, and warnings of equal confidence come out in an order that changes with Python's hash
   seed. We reproduced the changing order on hard-tier workbooks, but have not yet tested a fix.
   Scores stay comparable, but nobody can rebuild such a round from its seed alone.

**Gaps in the record.**

- The owner's validator ran this round twice. The first attempt, on 12 standard tasks, finished
  scoring but the chain refused its weights: they came 95 blocks after the last set, and the limit
  is 100. The arena state had already been saved, so that attempt counts in the owner's history
  (its receipt starts from round 3) and is what moved it to the hard tier. The retry is the round
  in the receipt.
- v2 stopped while making the tasks, so it has no round 4.
- On 2026-12-24 the owner's validator started a round at block 8727120 and stopped after scoring 9
  of 12 tasks. It set no weights and has no receipt.

## 3. Market relevance (15%)

Panko finds errors in about 84–88% of audited spreadsheets; in 2026 a spreadsheet formula
error helped overstate British Columbia's gas revenue by C$1.46B. Copilots now build models
faster than anyone can review them, which model auditors call "verification debt", and the
copilots' makers do not recommend them for audit-critical calculations without verification.
On SpreadsheetBench 2, LLM debugging accuracy is ~12%. Buyers already pay for model review:
model-audit firms, lenders, valuation and FP&A teams. Tickmark is the independent check:
copilots propose, recalculation proves. See [PROBLEM.md](PROBLEM.md) and
[BUSINESS.md](BUSINESS.md).

## 4. Bittensor fit (10%)

Against Const's six filters
([TAO Daily](https://taodaily.io/putting-bittensors-top-10-subnets-through-consts-6-filter-test)):

1. **A commodity outsiders pay for:** a located, verified spreadsheet error.
2. **Productive miners:** the only way to score is to find and fix errors; attacks score zero.
3. **Real intelligence:** only linter-invisible errors are kept.
4. **Memorization fails:** every task is new, disguised and seeded.
5. **Not a ponzi:** value (a better auditing agent, open source) exists before emissions.
6. **AI-native:** replace the agent with a script and it earns zero, by construction.

**Why decentralized:** a benchmark that never saturates, because the task bank is
infinite; a champion that is always the best agent anyone has built so far; and no single
vendor's model auditing its own output.

Works under Yuma and Null consensus. With per-validator salts, honest validators see
different tasks and converge statistically; under Null the single validator decides.

## 5. Scalability & economics (10%)

- Validator cost per round is bounded by champion–challenger. Measured with Claude Opus 5.5:
  about $0.023 per agent run on one file, so a full 12-task round with 9 agents (216 runs) costs
  **about $5**, and a round that re-runs only the champion and one challenger about $1. Cheaper
  models on Chutes (SN64) would lower this; not yet measured.
- Miner agents' LLM calls can run on Chutes (SN64): another subnet's revenue.
- **Revenue beyond emissions:** audits are designed to be sold as a Bittensor
  [Subnet Service](https://www.bittensor.com/docs/guides/services) (OpenAPI and MCP endpoints,
  paid in Gamma or x402). Gamma is minted by burning the subnet's alpha
  ([docs](https://www.bittensor.com/docs/guides/gamma)), so customers who buy audits remove
  Tickmark alpha from circulation, supporting its price and emission share. Gamma must first be
  enabled network-wide and on the subnet.
- **Unearned emission is burned,** not paid to a champion that only matches the free linter.
  This keeps the subnet from paying for work a script already does; it is checked against the
  current emission rules on testnet.
- Scaling the task bank costs CPU, not LLM spend: generation, disguise, gates and Proof-of-Fix
  are deterministic recalculation.

## 6. Go-to-market (10%)

`python -m tickmark audit file.xlsx --html report.html` runs the champion agent locally, applies each
suggested fix and reports how much it moves the bottom line. The file stays on the user's
machine except for the LLM call, which can go to the customer's own LLM gateway, a local
model, or TEE-hosted models on Chutes (SN64). Miners only ever see synthetic tasks. First
buyers are model-audit firms and teams that sign off on AI-built models; later the audit is
also published as a Gamma-paid Subnet Service and an MCP tool. Details in
[BUSINESS.md](BUSINESS.md).

## Current scope vs roadmap

| Done | In progress | Roadmap |
|---|---|---|
| Generators, disguise with blank-line insertion, 10 operators, gates, Clean Twin, scoring, Proof-of-Fix, materiality, champion–challenger, Copy Guard, LLM proxy, private pool + salt, reference agent with self-check, audit CLI + HTML report, London Whale demo, attack agents, tests | Fixes for the two problems [round 4](#round-4-the-first-hard-tier-round) exposed, live rounds on more days, outside miners | Subnet Service (Gamma, MCP), pinned champion releases with evidence packs, Excel add-in, LLM-generated model structures, multilingual workbooks |

## Mainnet blockers (honest list)

- The task bank must be private to validators. The generators in this repo are examples.
- Blank-line insertion and rescaling make cell-by-cell alignment with a public base
  workbook harder, not impossible (template diffing still hits 5 of 30 disguised tasks);
  the real defence is that mainnet base models come from private packs.
- Standing scores carry over between difficulty tiers, and a seed does not always rebuild the same
  hard-tier round ([round 4](#round-4-the-first-hard-tier-round)).
- The sandbox is a subprocess locally; validators must run it in a container with no
  network except the LLM proxy.
- Workbooks using functions the `formulas` library doesn't support are skipped.
- Task difficulty: one Claude call already fixes 22 of 24 synthetic tasks. The hard tier
  (large models, semantic errors) separates agents only by efficiency within the token budget;
  given enough tokens a single call solves it too. The real tier still has headroom (a single
  call fixes 7 of 12 with five times the tokens), and the ladder moves there once a champion
  saturates the tier below.
- Reference champion: now Claude-first and slightly ahead of a single Claude call on synthetic
  tasks (0.913 vs 0.870–0.890), but the margin is within noise; a harder task tier is what will
  show whether competition adds more.
