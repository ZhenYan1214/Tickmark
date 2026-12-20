# Pitch kit

## One-liner

**Copilots propose, Tickmark proves. Tickmark is mutation testing for financial models: miners
compete to find and fix errors planted in real-looking models, and a fix counts only if the
recalculated model is right in every scenario.**

Shorter: *"Bitsec for financial models."* Even shorter: *"Copilots propose. Tickmark proves."*

## The numbers judges should copy

Filled in from the scorecard run; no number goes in a submission before it is measured.

| On the same tasks | Errors located | Fixes verified | False alarms on clean twins | Cost per audit |
|---|---|---|---|---|
| Free Excel-style linter | 0 of 24 synthetic (by design); real Enron: fault first in 4 of 26 | — | 0 | $0 |
| One Claude call on the whole sheet | 22–23 of 24; real Enron: 12 of 26 first | 21–22 of 24 | 0–1 | ~$0.05 per synthetic task (2 files), ~$0.06 per real workbook |
| A copilot's audit skill (Claude `audit-xls`) | not callable through the API; manual run pending | — | — | — |
| Tickmark reference agent (Claude first, fixes verified by recalculation) | 22 of 24; real Enron: 11 of 26 first, 13 in top 5 | 22 of 24 | 0 | similar |

Honest reading: on real errors, LLM agents beat the linter about 3×. On our synthetic tasks the
reference agent edges a single Claude call (0.913 vs 0.870–0.890), within noise, so the next work
is a harder task tier.

Plus three chain numbers: testnet NetUID, number of live rounds, honest vs cheating emission.

## 3-minute video script

**0:00–0:25 — Hook: a real 2026 error.**
On screen: a small revenue forecast with one formula applied wrongly across a row, the error
behind British Columbia's C$1.46B overstatement. Ask a copilot to check it, then run Tickmark.
Tickmark pins the cell, proposes the fix, and shows "revenue overstated by X%", verified across
20 scenarios.
Voice: "AI builds financial models in minutes. Checking them still takes days. Auditors call
this verification debt."

**0:25–0:50 — Why it's hard.**
The London Whale replay: every row divides by `SUM` instead of `AVERAGE`. The linter sees
nothing because every row is consistent. "The expensive errors look right. And the copilots'
own makers say not to use them for audit-critical calculations without verification."

**0:50–1:40 — The mechanism.**
- "This is mutation testing for spreadsheets." The validator generates a model, disguises it,
  plants one error the linter misses, and keeps an untouched twin.
- Miners submit agents; the validator runs them one file at a time with a metered LLM proxy.
- Scoring: flag the mutant but not the twin; the fix must survive recalculation in 20
  scenarios; weighted by how much money the error moves; minus what the free linter gets.
- On screen: the attack agents (flag everything, random guesses, reading tells from the file,
  typing the number back, copying the champion) all at zero.
- "No LLM judges anything. An LLM may propose; recalculation decides."

**1:40–2:05 — Testnet proof.**
NetUID, live rounds, metagraph with the honest and cheating miners, a `set_weights` extrinsic,
and `tickmark verify` recomputing the on-chain weights from a receipt.

**2:05–2:30 — The product.**
`tickmark audit model.xlsx` on a real model → HTML report with the fix and the money it moves.
"Your workbook never leaves your machine. Miners only ever see synthetic tasks."

**2:30–2:50 — Business.**
Model-audit firms and teams that sign off on AI-built models. Audits sold as a Bittensor Subnet
Service, paid in Gamma, which is minted by burning Tickmark alpha. Miner inference on Chutes.

**2:50–3:00 — Ask.**
"We're asking for the Bitstarter fast-track to take Tickmark to mainnet."

## 10-slide deck outline

1. **Title + one-liner.** Copilots propose. Tickmark proves.
2. **Verification debt.** AI builds models faster than anyone can check them; BC's C$1.46B.
3. **Why it's hard.** The London Whale: consistent and wrong. Linters see nothing; copilots
   disclaim audit-critical use.
4. **What we sell.** A located error, a fix proven by recalculation, and the money it moves.
5. **How a round works.** Task Bank → Disguise → plant → Observable and Linter gates → Clean Twin.
6. **Scoring.** Clean twin, chance correction, Proof-of-Fix, materiality, Linter Floor; attack
   table at zero; ablation.
7. **Champion–challenger and cost.** Code-hash dedup, margin rule, Copy Guard, measured cost per
   round.
8. **Proof.** Testnet NetUID and live rounds, receipts, and the scorecard table above.
9. **Business.** Buyers, privacy design, per-verified-fix pricing, Subnet Services + Gamma,
   Chutes.
10. **Roadmap, honest risks, ask.** Private task bank, container sandbox, pinned champion
    releases, MCP tool; Bitstarter fast-track.

## Answers to the questions judges will ask

| Question | Answer |
|---|---|
| Claude and Copilot already find spreadsheet errors. Why this? | They propose; we prove. Tickmark can use any LLM to suggest a fix, then accepts it only if recalculation matches the correct model in every scenario, and it measures false alarms on an untouched twin. Their makers don't recommend them for audit-critical calculations without verification. |
| Would a bank send its model to anonymous miners? | It never has to. Miners only see synthetic tasks. Customers run the open-source champion locally with their own LLM. |
| Does it beat a free linter on real errors? | With an LLM, yes: Claude-based agents rank the real Enron fault first in 12–13 of 26, the linter in 4. Rules alone don't. |
| Does the competition beat a single LLM call? | Not proven yet. Our reference agent scores 0.913 against 0.870–0.890 for one Claude call, with no false alarms, but that is within noise. Our hard tier (large models) shows agents separate on efficiency: within the validator's token budget the reference agent scores 1.000 and a whole-sheet call 0, but with five times the tokens the single call also solves it. Difficulty then climbs to real workbooks, where even with five times the tokens a single Claude call fixes only 7 of 12 errors, so the competition has room to improve. Miners must beat the current champion to earn. |
| Won't miners overfit synthetic errors? | Tasks are randomized from the block hash and a private salt, disguised, and the real-error scorecard on Enron is a held-out check. |
| Why burn unearned emission? | So the subnet never pays for work a free tool already does. A champion earns emission only above the quality target. |
| Who pays? | Model-audit and review teams first, per verified fix; later on-chain through Subnet Services. Interviews and a pilot are the next step. |

## Recording checklist

- Write and time the script before recording; voice-over must match the screen.
- Key claims as on-screen text, not only in images.
- Show both a pass (fix verified) and a reject (typed-in number fails).
- Only measured numbers on screen.
- Submit early; never rename the repo or URLs afterwards; click every link in an incognito
  window.
