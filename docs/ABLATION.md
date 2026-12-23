# Ablation: what each defence is worth

Each row switches off one defence and re-scores the same agent outputs. Nothing is tuned per row.

```
python sim/ablation.py --seeds 3 --tasks 10      # ~1,200 sandboxed agent runs, about 40 minutes
python sim/ablation.py --rescore                 # re-print the tables from the cached outputs
```

**Setup.** There are 30 disguised tasks (3 seeds × 10) and the same 30 undisguised, for the
"No disguise" row. Every task keeps only errors the free linter misses.

The agents:

| Role | Agents |
|---|---|
| Honest | `rules_plus`, `tickmark` (no LLM) |
| Cheaters | `linter_copy` (resubmits the free linter) |
| | `random_flag` |
| | `flag_first` |
| | `file_forensics` (looks for editing traces in the file) |
| | `hotspot` (flags the totals and adds a made-up fix) |
| | `template_diff` (rebuilds the open-source templates and flags any formula shape they don't contain) |
| | `copier` (the tickmark agent with names changed, committed later) |

**How a round is settled.** All agents enter one pooled round against a fresh arena. The second
results column comes from a separate round in which only the cheaters compete. Intervals are 95%,
from 400 bootstrap resamples of the tasks.

| Setting | Defence removed | Honest agents' share (95% CI) | Best-paid cheater | Burned | Round with only cheaters: paid to them (95% CI) |
|---|---|---|---|---|---|
| **Full mechanism** | – | 37% (11–65%) | template_diff 0.4% | 63% | **12% (4–24%)** |
| No burn | unearned emission burned to UID 0 | 99% (87–100%) | template_diff 1% | 0% | **100% (100–100%)** |
| No disguise | renamed sheets, gap rows/columns, rescaled money | 37% (11–68%) | template_diff 6% | 57% | **42% (26–57%)** |
| No copy guard | earliest of near-identical agents wins | 32% (9–60%) | copier 6% | 63% | **37% (11–70%)** |
| No false-flag penalty | −0.25 per wrong flag | 35% (4–67%) | random_flag 2% | 63% | **20% (13–31%)** |
| No chance correction | credit only above a random flag | 37% (7–69%) | template_diff 0.4% | 63% | 13% (5–25%) |
| No Proof-of-Fix | fix verified by recalculation | 37% (10–65%) | template_diff 0.4% | 63% | 12% (5–23%) |
| No linter floor | pay only the margin over the linter | 37% (12–67%) | template_diff 0.4% | 63% | 12% (4–24%) |
| No clean twin | clean-twin differential | 37% (10–68%) | file_forensics 0% | 63% | 4% (0–14%) |

## What the numbers say

**Defences that clearly matter here**

- **Burn.** This is the largest effect. Without it, a round with only cheaters pays them all of
  the emission. With it, they get 12%, the margin `template_diff` really has over the linter on
  5 of 30 tasks (see below).
- **Disguise.** Without it, `template_diff` finds the planted cell in most tasks, and cheaters
  take 42%.
- **Copy guard.** Without it, the renamed copy earns exactly what the original earns, which
  halves the original author's share. With only cheaters it takes the crown and 26%. The guard
  caught the copy (token similarity 1.0).
- **False-flag penalty.** Without it, spraying guesses pays: `random_flag` reaches 14% when only
  cheaters compete.

**Defences with no measurable effect in this data. We say so instead of claiming them.**

- **Linter floor.** Every task already excludes errors the linter catches, so the linter scores
  about 0 and subtracting it changes nothing. In practice the task gate is the floor. The
  subtraction still matters for any task the gate lets through, such as real-world pool
  workbooks.
- **Proof-of-Fix and chance correction.** None of these attacks reaches the right cell often
  enough for the effect to show at k = 5 over 30 tasks. They are aimed at agents that locate
  errors well but fix them by guessing. An LLM miner is the realistic case; the first LLM run
  (DESIGN.md, LLM scorecard) has not yet been put through the ablation.
- **Clean twin.** Removing it *lowered* cheater pay (12% → 4%). Without the twin, a flag on a cell
  that is suspicious in both files counts as a wrong flag instead of a neutral one. So in this
  data the twin protects agents from penalties more than it stops attacks. `hotspot`, the attack
  it was meant to stop, earns little either way.

## Weaknesses this found (and what changed)

1. **The reference agent could not run on a real validator.** `tickmark_agent.py` loaded its rule
   set from its own folder. Validators run each agent as a single file from their cache, where
   that folder is empty, so the agent silently returned nothing. The broken copier exposed this.
   It now loads the rules from the tickmark repo the validator runs, and a regression test runs
   it alone from a cache folder (`test_reference_agent_runs_alone_from_the_validator_cache`).
2. **Disguise alone does not stop template diffing.** On 5 of 30 disguised tasks, `template_diff`
   still put the planted cell in its top 5, because the generators are open source. The defence
   that actually removes this is the **private pool**: real-world workbooks that no public
   generator produced (`make_round(pool=…)`, half the tasks by default). Validators should run
   with a pool. This table uses generated tasks only.
3. **`file_forensics` is partly an honest rule.** Its 2 hits were hard-coded numbers sitting in a
   row of formulas. That is a real modelling smell the linter misses, not a leak from the file.
   We checked: the mutant and the clean twin differ only in the planted cells.
4. **Honest agents release only 37% of the emission.** Without an LLM, the best agent here
   (`rules_plus`) scores about 0.19 above the linter, so 63% is burned. This is the headroom the
   subnet pays miners to close. A miner who doubles that margin releases the full emission.

## Earlier fixes that came from simulation

| Rule before | What failed | Rule now |
|---|---|---|
| Clip (miner − linter) at 0 **per task**, then average | An agent worse than the linter on half the tasks still earned from the other half; `random_flag` scored 0.019 | Average first, clip once: `random_flag` now scores 0.000 |
| The champion keeps 70% of the weight whatever its margin | A champion barely above the linter took most of the emission | Paid share = min(1, champion score / 0.5); the rest is burned |
| The crown is held until someone beats it by 5% | A champion that stops beating the linter keeps the crown | It re-runs every round; at a margin of 0 or less the crown is vacated |
| Evaluated code never runs again unless it is the champion | Found live on NetUID 751: LLM answers vary, one validator of three crowned the weaker agent, and no later round could correct it | The runner-up gets a rematch every round, judged on the mean of all shared rounds: all three validators agree after 20 simulated rounds in 84% of cases, up from 60% (`sim/crown_agreement.py`) |
| A challenger only has to win on the total | It can win on easy single-cell errors while dropping whole-column ones | Tail gate: it must stay within 0.05 of the champion on every error class |
| The validator's answer key is private | Nobody can check that the planted errors were fixed before agents answered | sha256(answer key + nonce) goes on chain first; the receipt reveals it and `tickmark verify` recomputes the weights |
| Self-check drops a finding whose fix changes nothing | It dropped correct findings in real workbooks (latent errors, unsupported functions) | Those findings are kept and marked `latent` |
