# The problem: Excel has no test suite

**Spreadsheets run finance, and almost all of them contain errors that nobody tests for.**

Software engineers write tests. Financial modellers don't, because the tool they use has
none. A DCF, a loan schedule or a VaR sheet is a program, but it ships with no unit tests,
no CI and no code review beyond a colleague scrolling through it.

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
| JPMorgan "London Whale", 2012 | VaR spreadsheet divided by the **sum** of two rates instead of their **average**, muting volatility about 2x | ~$6.2B trading losses ([Senate PSI report](https://www.hsgac.senate.gov/wp-content/uploads/imo/media/doc/REPORT%20-%20JPMorgan%20Chase%20Whale%20Trades%20(3-15-13).pdf), [AccountingWEB](https://www.accountingweb.co.uk/tech/excel/excel-errors-jp-morgans-whale-sized-classic)) |
| Fidelity Magellan, 1994 | A missing minus sign turned a $1.3B loss into a gain | Distribution estimate off by $2.6B ([RISKS 16.72](https://catless.ncl.ac.uk/risks/16/72)) |
| TransAlta, 2003 | Cut-and-paste error in bid spreadsheet | US$24M charge ([CIO](https://www.cio.com/article/274673/enterprise-software-eight-of-the-worst-spreadsheet-blunders.html)) |
| Reinhart–Rogoff, 2013 | AVERAGE range left out 5 countries | A paper cited in austerity debates had to be corrected ([IEEE Spectrum](https://spectrum.ieee.org/it-hiccups-of-the-week-excel-spreadsheet-error-heard-around-the-world)) |
| Genomics, 2021 | Excel silently converted gene names | 30.9% of articles with gene lists affected ([Abeysooriya et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC8357140)) |

EuSpRIG keeps a running list of 90+ such incidents
([horror stories](https://eusprig.org/research-info/horror-stories/)).

The London Whale error is the one that matters most for us. It was **consistent**: every
row used the same wrong formula. Excel's built-in checks look for a cell that differs from
its neighbours, so they saw nothing.

## Why current tools don't solve it

**Rule-based checkers** (PerfectXL, Operis OAK, Excel's error checking) catch inconsistent
formulas and ranges that skip a row. They cannot tell that a consistent formula is
conceptually wrong, that a tax is added instead of subtracted, or that a number typed over
a formula will go stale when an assumption changes.

**LLMs alone are not reliable yet.** On SpreadsheetBench 2 (2026), debugging accuracy is
as low as ~12% ([arXiv 2606.29955](https://arxiv.org/abs/2606.29955)). On FinVerBench,
9 of 14 LLM runs flagged errors on 95–100% of statements that were actually clean
([arXiv 2605.29586](https://arxiv.org/abs/2605.29586)). A checker that cries wolf on
every model gets switched off.

**Why now.** Copilots and agents now generate whole financial models. The volume of
spreadsheet logic is growing faster than anyone can review it, and the author's own
copilot is a poor auditor of its own output.

## What Tickmark sells

**A located, verified spreadsheet error.** For any financial model: which cell is wrong,
what the correct formula is, and how much the error moves the bottom line ("NPV
overstated by $1.2M"). Tickmark is the test suite Excel never had, produced by miners
who compete to catch what a free linter cannot.

**Prior art, stated plainly.** Planting errors to test error-finders is established
research: spreadsheet mutation operators were published by Abraham & Erwig in 2009
([IEEE TSE](https://web.engr.oregonstate.edu/~erwig/papers/MutationOps_TSE09.pdf)). On
Bittensor, [Proven](https://hackquest.io/en/projects/Proven-Testnet) won the 2026 Subnet
Ideathon with planted bugs in web apps. **Proven proved the mechanism; we aim it at a
market where a missing minus sign cost $2.6B.**
