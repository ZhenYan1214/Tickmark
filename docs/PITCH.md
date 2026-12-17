# Pitch kit

## One-liner

**Excel is the world's most-used programming language, and it has no test suite.
Tickmark miners compete to find and provably fix errors planted in real financial models,
paid only for what a free linter can't catch.**

## The three numbers judges should copy

On the same tasks:

| Checker | Errors found and fixed |
|---|---|
| Free Excel-style linter | [TBD] (0 of 12 in local runs, by design) |
| One call to a frontier LLM | [TBD] |
| Tickmark champion agent | [TBD] |

## 3-minute video script

**0:00–0:30 — Hook: the London Whale, replayed.**
On screen: a small VaR model. Every row computes the spread change divided by the
**sum** of two levels instead of their **average**, the error in JPMorgan's 2012 VaR
spreadsheet. Run three checkers live:
- The linter: nothing. Every row is consistent.
- One GPT call: misses it, or buries it among a dozen false flags.
- Tickmark: pins the column, proposes `AVERAGE`, and shows "VaR understated by ~50%".
  The fix is verified across 20 random scenarios.
Voice: "This error preceded about six billion dollars of losses. Excel's own checks
can't see it. Tickmark can."

**0:30–0:55 — The problem.**
"About 84 to 88% of audited spreadsheets contain errors. A missing minus sign cost
Fidelity $2.6 billion. And LLMs aren't the answer yet: on SpreadsheetBench 2 they fix
about 12% of bugs, and most flag errors on statements that are perfectly clean."

**0:55–1:40 — The mechanism.**
- The validator generates a model, disguises it, plants one error the linter misses,
  and keeps a clean twin.
- Miners submit agents; the validator runs them one file at a time.
- Scoring: flag on the mutant but not the twin; fix verified by Proof-of-Fix; weighted
  by how much money the error moves; minus what the linter gets.
- On screen: three attacks (flag everything, random guesses, file forensics) all score
  zero.
- "No LLM judges anything. You can't talk your way to a reward."

**1:40–2:00 — Testnet proof.**
NetUID [TBD], metagraph, `set_weights` extrinsic hash, validator logs scrolling.

**2:00–2:30 — The product.**
`tickmark audit model.xlsx` on a real model → HTML report: three findings, each with
the fix and "NPV overstated by $X". "Your file never leaves your machine."

**2:30–2:50 — Business.**
Boutique valuation and FP&A teams first. Revenue buys back alpha. Inference runs on
Chutes. "Proven proved the mechanism. We aim it at a market where a missing minus sign
cost $2.6 billion."

**2:50–3:00 — Ask.**
"We're asking for the Bitstarter fast-track to take Tickmark to mainnet."

## 10-slide deck outline

1. **Title + one-liner.** Tickmark: the test suite Excel never had.
2. **The London Whale.** One consistent formula, ~$6.2B. Why rule checkers missed it.
3. **The problem in numbers.** 84–88% of spreadsheets; 1–5% of cells; LLMs ~12% on
   debugging.
4. **What we sell.** A located, verified, money-weighted error.
5. **How a round works.** Task Bank → Disguise → plant → Observable and Linter gates →
   Clean Twin.
6. **Scoring.** Differential, chance correction, Proof-of-Fix, materiality, Linter Floor;
   attack table at zero.
7. **Champion–challenger and cost.** Code-hash dedup, 5% margin, Copy Guard, ~$0.78 per
   round.
8. **Testnet proof + the three numbers.** [TBD].
9. **Business.** ICP, pricing hypothesis, competitors, revenue → buyback, Chutes and
   Targon composability.
10. **Roadmap, honest blockers, ask.** Private task bank, container sandbox, add-in;
    Bitstarter fast-track.

## Recording checklist

- Write and time the script before recording; voice-over must match the screen.
- Key claims as on-screen text, not only in images.
- Show both a pass (fix verified) and a reject (typed-in number fails).
- Submit early; never rename the repo or URLs afterwards; click every link in an
  incognito window.
