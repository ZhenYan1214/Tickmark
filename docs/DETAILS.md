# Tickmark: full write-up

[← Back to the README](../README.md)

**Copilots propose, Tickmark proves.** Financial models are now easier to build than to
verify. Tickmark is a Bittensor subnet where miners compete to find, and provably fix, errors
planted in real financial models: mutation testing for spreadsheets. They are paid only for what a free linter can't catch,
in proportion to how much money the error moves.

> Status: mechanism and product run end to end (63 tests), including on a local Subtensor chain
> ([proof/localnet](../proof/localnet/README.md)). Testnet: live as NetUID 751; four rounds on 2026-12-23
> ([what they showed](DESIGN.md#round-4-the-first-hard-tier-round)).

## See it in 30 seconds: the London Whale

```
python demo/london_whale.py
```

JPMorgan's 2012 VaR sheet divided each price change by `SUM(old, new)` instead of
`AVERAGE(old, new)`, in every row. Every row is consistent, so an Excel-style linter
reports **0 warnings**. Tickmark's reference agent flags the column, copies the fix down
all 15 rows, and reports: *"Value at Risk is understated by 50%: 31.6M now, 63.2M once
fixed."*

## For users: audit your own model

```
python -m tickmark audit model.xlsx --html report.html
```

Runs the current champion agent on your machine, applies each suggested fix, recalculates,
and states every finding in money. Your file stays local; only the LLM call (if configured)
sends a compact text view of the formulas.

## What we measure (one sentence)

Given a financial model, can the miner point to the cell whose error changes the bottom
line, and give a fix that makes the model behave correctly under any assumptions?

## How a round works

1. **Task bank.** Realistic models (DCF, loan schedule, VaR, cash plan, portfolio) with
   randomised size, layout and numbers, mixed with the validator's private pack or a
   real-world corpus. The seed comes from the block hash plus a private validator salt,
   so no miner can precompute a round.
2. **Disguise.** Sheets renamed, labels swapped for synonyms, sheets shifted, blank rows
   and columns inserted between blocks, money inputs rescaled. Logic unchanged.
3. **Plant one error** from 10 operators, including errors filled down a whole column
   (the London Whale pattern), a lost `$` anchor, and a rate typed as 8 instead of 8%.
4. **Observable gate.** Keep the mutant only if it moves a bottom-line output in at least
   one input scenario. **Linter gate:** keep it only if the free linter misses it.
5. **Clean Twin.** The unmodified copy goes through the same writer and normalizer, so
   the two files differ only at the planted cells, with no metadata or timestamp tells.
6. **Agents, not endpoints.** Miners commit agent code; the validator runs it in a
   sandbox on one file at a time, so an agent never sees a mutant next to its twin. Its
   only network is an LLM proxy with a one-time token and a 12k-token budget: the
   validator's API key never enters the sandbox.
7. **Champion–challenger.** Each round the champion, the runner-up and up to 8 new agents
   face the same fresh tasks; other unchanged code is not re-run. A challenger takes the crown only
   by beating the champion by 5% + 0.01, on the mean of the rounds they shared, **and** without falling behind it on any error class. Renamed
   copies are caught (earliest commit wins). Validator LLM cost, measured with Claude Opus 5.5: about $0.023 per agent run, about $5 for a full 12-task round with 9 agents.
8. **Only skill above the free linter is paid; the rest is burned.** The champion's margin
   over the linter decides how much emission is released (full at 0.5); the remainder goes
   to UID 0 and is burned. A champion that stops beating the linter loses the crown.
9. **Nothing to take on trust.** Before agents run, the validator writes
   sha256(answer key + nonce) on chain. Afterwards it publishes a receipt, and
   `python -m tickmark verify receipts/round_<block>.json` recomputes the crown and the
   exact u16 weight vector from it, with no wallet. Miners can timelock their commitment
   (`--seal-minutes`) so nobody can read or copy their agent before it opens.

## Scoring (no LLM in the loop, so it can't be prompt-injected)

| Rule | What it stops |
|---|---|
| A flag counts only if it is **on the mutant and not on the clean twin** | flagging everything |
| Location credit is **chance-corrected** | blind guessing on large filled-down errors |
| Each extra wrong flag costs 0.25 | spraying guesses |
| **Proof-of-Fix**: the fix is applied (and filled down) and the model must match the clean one across 20 random input scenarios | typing the right number back in |
| **Materiality weighting**: full weight once an error moves an output by 5%+ | effort on errors nobody pays to find |
| **Linter Floor**: score = mean of (miner − free rule engine) on the same workbooks, floored at 0 only after averaging | paying for what a script can do |
| **Burn**: paid share = min(1, champion score / 0.5); the rest to UID 0 | paying out emission nobody earned |
| Champion 70% of the paid share, the rest ∝ (score × 0.97^age)³ | mediocre copies, stale agents collecting forever |
| **Tail gate**: a challenger may not trail the champion by > 0.05 on any error class | winning on easy errors while dropping whole-column ones |
| Copy Guard: token similarity ≥ 0.92 to an earlier agent is ignored | renaming someone else's agent |

## Results so far (local simulation, 16 tasks, seed 21)

| Agent | Found | Verified fix | Score |
|---|---|---|---|
| Linter (Excel-style rules) | 0 | 0 | 0.000 |
| Rules + finance knowledge (no LLM) | 7 | 7 | 0.450 |
| Reference agent, rules only (no LLM key yet) | 7 | 7 | 0.450 |
| Attack: flag first cells | 0 | 0 | 0.000 |
| Attack: random flags | 9 (1 exact by luck, 54 wrong) | 0 | 0.000 |
| Attack: file forensics | 0 | 0 | 0.000 |

The LLM miner (`agents/llm_agent.py`) runs when an LLM is set in `.env`. With Claude Opus 5.5 on 24 tasks it scores 0.870–0.890 over two runs; the Claude-first reference agent scores 0.913 with no false alarms. See the LLM scorecard in [DESIGN.md](DESIGN.md).

## What each defence is worth (ablation, 30 tasks, 9 agents)

Switch one defence off, re-score the same outputs, and see who gets paid. Full table, method
and the defences that showed *no* effect: [docs/ABLATION.md](ABLATION.md).

| Setting | Round with only cheaters: paid to them (95% CI) |
|---|---|
| Full mechanism | 12% (4–24%), the rest burned |
| No burn | 100% |
| No disguise | 42% (26–57%) |
| No copy guard | 37% (11–70%); a renamed copy also halves the original author's pay |
| No false-flag penalty | 20% (13–31%) |

The ablation found a real bug: the reference agent silently returned nothing when run as a single
file, as validators run it. It is fixed and covered by a test.

## On a real chain (local Subtensor node)

We ran `scripts/localnet_e2e.py` against the official localnet Docker image. The cast:

- an owner;
- a validator on a separate coldkey;
- two honest miners;
- four cheaters: a resubmitted free linter, random flags, a renamed copy, and a timelocked
  commitment.

The validator ran two rounds. It committed the answer digest before each round.

| | Result |
|---|---|
| Weight row read back from the chain | `{m1: 0.7000032, m2: 0.2999968}`, identical to the receipt's u16 vector |
| Emission in the next epoch | m1 0.1987η, m2 0.0852η (0.70 / 0.30); all four cheaters 0 |
| Renamed copy | caught by Copy Guard |
| `tickmark verify` on both receipts | VERIFIED |

Extrinsic ids, receipts and metagraph snapshots are in [`proof/localnet/`](../proof/localnet/README.md).
That page also says what the local runtime (spec 424, older than testnet) could not show.

## Real-error scorecard (Enron Errors Corpus)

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
so differences of one or two workbooks between the LLM agents are noise. The data stays private (it contains Enron business content); only these
aggregates are published.

## Run it

```
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python -m pytest tests
.venv/Scripts/python sim/run_round.py --tasks 12 --seed 21
.venv/Scripts/python sim/ablation.py --seeds 3 --tasks 10          # the ablation table
.venv/Scripts/python -m tickmark verify receipts/<v>/round_<block>.json   # check a validator round
python scripts/localnet_e2e.py --rounds 2 --tasks 6                    # full flow on a local chain (see scripts/TESTNET.md)
```

## Layout

```
tickmark/   refs (formula graph), recalc, models, disguise, mutate, normalize,
            fixcheck (Proof-of-Fix), linter (floor), score, task, corpus (private pool),
            sandbox, llm_proxy, arena (champion-challenger, burn, tail gate), receipt (verify),
            agentkit, report (audit CLI)
agents/     tickmark_agent (reference champion), rules_plus_agent, llm_agent, linter_agent,
            attacks/*
neurons/    Bittensor validator and miner commit (testnet)
demo/       london_whale.py
sim/        run_round.py: one validator round with no chain; real_errors.py: Enron scorecard;
            ablation.py: one defence off at a time
docs/       PROBLEM, DESIGN, ABLATION, BUSINESS, PITCH
tests/      the claims above, as tests
```

## Known limitations (mainnet blockers)

- The task bank must stay private to validators. The generators in this repo are examples;
  with them public, a miner could try to rebuild a clean original.
- Blank-line insertion and rescaling make aligning a public base workbook with a task
  harder, not impossible: measured, a template-diff attack still finds the planted cell in
  5 of 30 disguised tasks. Mainnet base models must come from private packs.
- The sandbox is a subprocess here; on a validator it must be a container with no network
  except the LLM proxy.
- Recalculation uses the `formulas` library; workbooks with unsupported functions are skipped.

## Prior work

Spreadsheet mutation operators: Abraham & Erwig, IEEE TSE 2009. Spreadsheet error rates:
Panko (about 84–88% of audited spreadsheets contain errors). LLMs on spreadsheet debugging:
SpreadsheetBench 2 (2026), FinVerBench (2026).
