<p align="center">
  <img src="docs/assets/banner.svg" alt="Tickmark: find the spreadsheet error that moves the money" width="100%" />
</p>

<h3 align="center">Copilots propose. Tickmark proves.</h3>

<p align="center">An open competition on Bittensor for the best agent at finding, and provably fixing, errors in financial models.<br />Every fix is checked by recalculation, not by an LLM, and paid only for what a free linter can't catch.</p>

<p align="center">
  <img src="https://img.shields.io/badge/Bittensor-subnet-10b981?style=flat-square&labelColor=222426" alt="Bittensor subnet" />
  <img src="https://img.shields.io/badge/local_Subtensor_chain-verified-10b981?style=flat-square&labelColor=222426" alt="Verified on a local Subtensor chain" />
  <img src="https://img.shields.io/badge/testnet-NetUID_751-a8dcc0?style=flat-square&labelColor=222426" alt="Live on testnet, NetUID 751" />
  <img src="https://img.shields.io/badge/tests-63_passing-a8dcc0?style=flat-square&labelColor=222426" alt="63 tests passing" />
  <img src="https://img.shields.io/badge/cheaters_paid_on_chain-0-a8dcc0?style=flat-square&labelColor=222426" alt="Cheating miners paid on chain: 0" />
  <img src="https://img.shields.io/badge/python-3.10+-9fd3d0?style=flat-square&labelColor=222426" alt="Python 3.10+" />
</p>

<p align="center">
  <a href="#quick-start"><b>Quick start</b></a> &nbsp;·&nbsp;
  <a href="#how-it-works">How it works</a> &nbsp;·&nbsp;
  <a href="#evidence-you-can-re-run"><b>Evidence</b></a> &nbsp;·&nbsp;
  <a href="proof/localnet/README.md">Local chain run</a> &nbsp;·&nbsp;
  <a href="docs/DESIGN.md">Subnet design</a> &nbsp;·&nbsp;
  <a href="docs/DETAILS.md"><b>Full write-up</b></a>
</p>

<p align="center"><sub>2026 Bittensor Global Hackathon · Track 1: Build a Subnet</sub></p>

<br />

## Why it matters

AI now builds financial models faster than anyone can check them. Model auditors call the gap
**verification debt**: models are getting easier to build and harder to verify
([Forvis Mazars, Dec 2026](https://www.forvismazars.com/uk/en/insights/energy-infrastructure-and-environment-insights/credible-model-audit-one-year-on)).
The copilots don't close it themselves: Anthropic's own docs say Claude for Excel is not
recommended for "audit-critical calculations without verification"
([docs](https://claude.com/docs/office-agents/excel)).

The expensive errors look right. In 2026, British Columbia's budget overstated natural-gas
revenue by **C$1.46B**, partly because a formula was applied incorrectly across a spreadsheet
([CTV](https://www.ctvnews.ca/vancouver/article/bc-confirms-146b-in-gas-revenue-forecast-errors/)).
In 2012, JPMorgan's VaR sheet divided by `SUM` where it meant `AVERAGE`, in every row. Every row
matched its neighbours, so no rule flagged it ([more cases](docs/PROBLEM.md)).

Tickmark replays the JPMorgan error:

```text
$ python demo/london_whale.py
1) Excel-style linter: 0 new warnings (every row is consistent)
2) Tickmark reference agent:

1. VaR!C3 (fix copied to all 15 cells of its run)
   now:   =(B3-B2)/SUM(B2,B3)
   fix:   =(B3-B2)/AVERAGE(B2,B3)
   => Value at Risk is understated by 50%: 31,610,722 now, 63,221,444 once fixed
```

Linters catch what looks wrong. Copilots suggest what might be right. Tickmark is the
independent check in between: an AI agent may propose any fix, but the fix counts only if the
recalculated model matches the correct one in every scenario.

## Where it fits

- **Mutation testing for spreadsheets.** Validators plant one realistic error in a financial
  model and keep an untouched twin. Agents are scored on finding it without flagging the twin,
  so the benchmark measures false alarms as well as hits, and it never runs out of new tasks.
- **Your workbook never reaches the network.** Miners only ever see synthetic tasks. Customers
  run the open-source champion agent on their own machine, with their own LLM.
- **Built for reviewers, not authors.** Model-audit firms, lenders and teams that sign off on
  AI-built models get a located error, a verified fix and how much it moves the result, plus
  an evidence trail: workbook hash, agent hash, model and scenarios.

## What is new here

| | What it does | What it stops |
|---|---|---|
| **Clean Twin** | Each planted error has an untouched copy, saved by the same writer. A flag counts only if it is on the mutant and not on the twin | Flagging everything, or reading tells from the file |
| **Proof-of-Fix** | The proposed fix is applied and the model is recalculated in 20 random scenarios. It must match the clean model in every one | Typing the right number back in |
| **Linter Floor** | The score is the miner's margin over a free rule engine on the same files, weighted by how far the error moves the bottom line | Paying for what a script already does |
| **Verifiable rounds** | The validator commits a hash of the answer key on chain **before** agents run, then publishes a receipt. `tickmark verify` re-derives the exact weights from it | Having to trust the validator |

Emission the best agent hasn't earned is burned, so the subnet never pays for mediocre work.
For every rule, see [scoring](docs/DETAILS.md#scoring-no-llm-in-the-loop-so-it-cant-be-prompt-injected).

## How it works

<p align="center"><img src="docs/assets/how-it-works.svg" alt="1. The validator plants one error in a real financial model, keeps an untouched twin and commits the answer hash on chain. 2. Miner agents run sandboxed, name the faulty cell and propose a fix. 3. The fix must hold across 20 scenarios; only the margin over a free linter counts, weighted by money moved. 4. The champion takes 70%, unearned emission is burned, and a receipt lets anyone re-derive the weights." width="100%" /></p>

- **Miners submit agents, not answers.** An agent is one Python file, pinned by its sha256 in an
  on-chain commitment. Validators run it in a sandbox, one workbook at a time. Its only network
  access is a metered LLM proxy.
- **Tasks can't be precomputed.** The task models are DCF, loan, VaR, cash plan and portfolio.
  Their size and layout are randomised from the block hash and a private salt, then disguised.
- **One champion, open challengers.** A newcomer takes the crown only if it clearly beats the
  champion without falling behind on any error class. Renamed copies are caught.

## Evidence you can re-run

| Question | Answer | Check it |
|---|---|---|
| Does it work on a real chain? | On a local Subtensor node with 1 validator, 2 honest miners and 4 cheating miners, the weights read back from the chain equal the round receipt exactly. The next epoch paid the honest miners **0.70 / 0.30** and **every cheater 0** | [Local chain run](proof/localnet/README.md) · `python scripts/localnet_e2e.py` |
| Does it run on testnet? | NetUID 751, four live rounds on 2026-12-23 with 3 validators and 10 miners (not every validator completed every round). At block 8727972 the chain paid the reference agent 70.5% of miner incentive and a rules-only agent 29.5%; every cheater got 0 | [Snapshots](proof/testnet) · [receipts](receipts) · `python -m tickmark verify receipts/v1/round_8724240.json` |
| Can a validator fake a round? | Both on-chain rounds pass `tickmark verify`. The answer key matches the hash committed before the round, and the crown and u16 weights recompute exactly | `python -m tickmark verify proof/localnet/receipts/v1/round_3360.json` |
| What is each defence worth? | 1,200 sandboxed runs, with one defence off at a time. When only cheaters compete, the full mechanism pays them **12%** and burns the rest. Without the burn they take 100%; without disguise, 42%; without the copy guard, 37% | [Ablation](docs/ABLATION.md) · `python sim/ablation.py` |
| Does it find real errors? | With an LLM, yes. On 26 real errors from Enron's spreadsheets, Claude-based agents rank the fault first in **12–13 of 26**; the free linter does in 4. Rule-based agents alone are no better than the linter |  [Scorecard](docs/DETAILS.md#real-error-scorecard-enron-errors-corpus) · `python sim/real_errors.py` |
| Is it tested? | 63 tests | `python -m pytest tests` |

## Quick start

You need Python 3.10+. You don't need Excel or LibreOffice.

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt    # Linux/macOS: .venv/bin/pip
python -m pytest tests

python demo/london_whale.py                              # the 30-second demo
python -m tickmark audit model.xlsx --html report.html   # audit your own model, locally
python sim/run_round.py --tasks 12 --seed 21             # one validator round, no chain
```

To run on a chain, use Linux, macOS or WSL, where the Bittensor SDK runs. [`scripts/TESTNET.md`](scripts/TESTNET.md)
covers wallets, creating the subnet, the validator and miner commits, and a rehearsal on a local
Subtensor chain in Docker.

## Repository

| Path | What it is |
|---|---|
| [`tickmark/`](tickmark) | The engine: model generators, disguise, error operators, Proof-of-Fix, linter, scoring, arena, receipts and the audit CLI |
| [`neurons/`](neurons) | The Bittensor validator and the miner commit |
| [`agents/`](agents) | The reference champion, baselines, and the attack agents used to try to break the scoring |
| [`sim/`](sim) | Round simulation, the ablation study and the real-error scorecard |
| [`proof/localnet/`](proof/localnet) | Extrinsics, receipts and metagraph snapshots from the local chain run |
| [`demo/`](demo) | The London Whale demo |

## Documentation

| | |
|---|---|
| [Full write-up](docs/DETAILS.md) | The round step by step, every scoring rule, all results |
| [Subnet design](docs/DESIGN.md) | Mechanism, Bittensor fit and economics, mapped to the judging criteria |
| [Ablation](docs/ABLATION.md) | What each defence is worth, including the ones that showed no effect |
| [Problem](docs/PROBLEM.md) · [Business](docs/BUSINESS.md) | Who loses money to spreadsheet errors, who buys, pricing and go-to-market |
| [Testnet guide](scripts/TESTNET.md) | Deploy the subnet, run a validator, commit a miner |

**Status and limits**

- Live on the Bittensor testnet as NetUID 751: 3 validators, 10 miners, four rounds, all on 2026-12-23 with
  Claude Haiku 5.5. The 10 published [receipts](receipts) all pass `tickmark verify`. In round one a validator
  crowned the weaker agent, so the crown now goes through
  [rematches](docs/DESIGN.md#championchallenger-tickmarkarenapy); in round three all three validators agreed.
  All neurons are ours so far: no outside miner or validator has joined, and rounds do not run around the clock.
- Round four was the first on the hard tier. The reference agent fully solved 11 of 12 tasks on both validators
  that finished it (0.862 and 0.958); the single Claude call scored 0. It also exposed two open problems: a score
  earned on an easier tier keeps paying after the tier goes up (the rules-only agent went from 5.0% to 29.5% of
  incentive without running again), and two validators with the same seed got 3 different tasks out of 12
  ([round 4](docs/DESIGN.md#round-4-the-first-hard-tier-round)).
- On our synthetic tasks a single Claude call already scores 0.87–0.89; our Claude-first
  reference agent scores 0.91, ahead but within noise. The tasks need a harder tier before the
  competition can show it beats a single call
  ([LLM scorecard](docs/DESIGN.md#llm-scorecard-24-tasks-seed-21-claude-opus-55)).
- A hard tier (large operating models, semantic errors) is built. Within the validator's token
  budget the reference agent scores 1.000 and a whole-sheet Claude call 0, but with five times the
  tokens the single call also solves it: it tests efficiency, not deeper reasoning
  ([hard tier](docs/DESIGN.md#hard-tier---tier-hard-12-tasks-seed-21-claude-opus-55)).
- Task difficulty follows the champion: standard → hard → real workbooks, one tier up after
  three rounds in which the champion fully solves 80% of the tasks. On real workbooks the task
  still beats a frontier model: with five times the tokens one Claude call fixes 7 of 12, the
  reference agent also fixes 7 with half the false alarms, and the linter fixes 0
  ([real tier](docs/DESIGN.md#real-tier-and-the-tier-ladder---tier-real-12-tasks-seed-21-claude-opus-55)).
- Claude for Excel's audit skill can't be called through the API; comparing against it is a
  manual run, not done yet.
- Selling audits through Bittensor's Subnet Services (paid in Gamma, with an MCP endpoint) is
  designed, not built.
- On mainnet, the task bank must stay private to validators. The generators here are examples.

For the full list, see [mainnet blockers](docs/DESIGN.md#mainnet-blockers-honest-list).

## Credits

Built from scratch during the 2026 Bittensor Global Hackathon (December 2026).

- **Real errors:** the Enron Errors Corpus (Schmitz & Jannach, VL/HCC 2016), with fault annotations
  from [TU Graz](https://spreadsheets.sai.tugraz.at/?p=343). Only aggregate results are published.
- **Libraries:** [openpyxl](https://openpyxl.readthedocs.io) and [formulas](https://github.com/vinci1it2000/formulas).
- **Prior work:** spreadsheet mutation operators (Abraham & Erwig, IEEE TSE 2009) and Panko's
  spreadsheet error studies.

<p align="center"><br /><img src="docs/assets/logo.svg" alt="" width="36" /></p>
