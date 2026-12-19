# The problem: financial models are easier to build than to verify

**Spreadsheets run finance. Most contain errors, AI now writes more of them, and nothing
independent checks the fixes.**

A DCF, a loan schedule or a VaR sheet is a program, but it ships with no unit tests, no CI and
no code review beyond a colleague scrolling through it. Copilots in Excel now build and edit
these models in minutes. Reviewing them still takes days.

## How often spreadsheets are wrong

- **About 84–88% of audited spreadsheets contain at least one error.** Raymond Panko's
  summary of field audits (9 studies, 163 spreadsheets) finds errors in roughly 84%, and
  an earlier summary reported 88% of 113 spreadsheets
  ([Panko audits](http://panko.com/ssr/Audits.html),
  [Journal of Accountancy](https://www.journalofaccountancy.com/issues/2015/nov/how-to-debug-excel-spreadsheets.html)).
- **Roughly 1–5% of formula cells are wrong** in development experiments
  ([Panko](http://panko.com/ssr/DevelopmentExperiments.html)). A model with 2,000 formulas
  therefore carries dozens of faulty cells.

## What it costs

| Case | The error | Cost |
|---|---|---|
| British Columbia budget, 2026 | Natural-gas royalty forecast: a formula applied incorrectly across a spreadsheet, plus figures treated as US dollars when they were Canadian | Revenue overstated by **C$1.46B** ([CTV, Sept 2026](https://www.ctvnews.ca/vancouver/article/bc-confirms-146b-in-gas-revenue-forecast-errors/)) |
| JPMorgan "London Whale", 2012 | VaR spreadsheet divided by the **sum** of two rates instead of their **average**, muting volatility about 2x | ~$6.2B trading losses ([Senate PSI report](https://www.hsgac.senate.gov/wp-content/uploads/imo/media/doc/REPORT%20-%20JPMorgan%20Chase%20Whale%20Trades%20(3-15-13).pdf), [AccountingWEB](https://www.accountingweb.co.uk/tech/excel/excel-errors-jp-morgans-whale-sized-classic)) |
| Fidelity Magellan, 1994 | A missing minus sign turned a $1.3B loss into a gain | Distribution estimate off by $2.6B ([RISKS 16.72](https://catless.ncl.ac.uk/risks/16/72)) |
| TransAlta, 2003 | Cut-and-paste error in bid spreadsheet | US$24M charge ([CIO](https://www.cio.com/article/274673/enterprise-software-eight-of-the-worst-spreadsheet-blunders.html)) |
| Reinhart–Rogoff, 2013 | AVERAGE range left out 5 countries | A paper cited in austerity debates had to be corrected ([IEEE Spectrum](https://spectrum.ieee.org/it-hiccups-of-the-week-excel-spreadsheet-error-heard-around-the-world)) |

EuSpRIG keeps a running list of 90+ such incidents
([horror stories](https://eusprig.org/research-info/horror-stories/)).

The London Whale error matters most for the mechanism. It was **consistent**: every row used
the same wrong formula. Excel's built-in checks look for a cell that differs from its
neighbours, so they saw nothing.

## Why now: verification debt

Model auditors have a name for the gap. Forvis Mazars wrote in December 2026: "Models are
getting easier to build, but more difficult to verify. We call this gap verification debt."
From 2027, its model-audit opinions under ISAE 3000 will state whether the auditor
independently reproduced the model's material outputs
([Forvis Mazars](https://www.forvismazars.com/uk/en/insights/energy-infrastructure-and-environment-insights/credible-model-audit-one-year-on)).

## Why current tools don't solve it

**Rule-based checkers** (PerfectXL, Operis OAK, Macabacus Model Check, Excel's error checking)
catch inconsistent formulas and ranges that skip a row. They cannot tell that a consistent
formula is conceptually wrong, that a tax is added instead of subtracted, or that a number typed
over a formula will go stale when an assumption changes.

**Copilots** (Claude for Excel, Copilot in Excel, ChatGPT) can now trace formulas and suggest
fixes, and they are good at proposing. But they are the author's own tool, not an independent
reviewer, and their makers say so. Anthropic's documentation lists "audit-critical calculations
without verification" among the uses Claude for Excel is not recommended for, and warns to use it
"with trusted spreadsheets" only ([docs](https://claude.com/docs/office-agents/excel)).

**Measured accuracy is still low.** On SpreadsheetBench 2 (2026), debugging accuracy is as low as
~12% ([arXiv 2606.29955](https://arxiv.org/abs/2606.29955)). On FinVerBench, 9 of 14 LLM runs
flagged errors on 95–100% of statements that were actually clean
([arXiv 2605.29586](https://arxiv.org/abs/2605.29586)). A checker that cries wolf on every model
gets switched off, which is why Tickmark scores false alarms on an untouched twin as well as hits.

## What Tickmark sells

**A located, verified spreadsheet error.** For any financial model: which cell is wrong, what
the correct formula is, and how much the error moves the bottom line ("NPV overstated by
$1.2M"). The fix is accepted only if the recalculated model matches the correct one in every
test scenario, so an AI may propose it but recalculation decides it.

**Prior art, stated plainly.** Planting errors to test error-finders is mutation testing, and
spreadsheet mutation operators were published by Abraham & Erwig in 2009
([IEEE TSE](https://web.engr.oregonstate.edu/~erwig/papers/MutationOps_TSE09.pdf)). On
Bittensor, [Proven](https://hackquest.io/en/projects/Proven-Testnet) used planted bugs in web
apps in the 2026 Subnet Ideathon. Tickmark applies mutation testing to financial models, adds an
untouched twin to measure false alarms, and weights every error by the money it moves.
