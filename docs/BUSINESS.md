# Business logic

**Tickmark sells the test suite Excel never had: located, verified, money-weighted
spreadsheet errors, produced by a competition that never stops getting better.**

## Who buys, in priority order

| # | Customer | Pain | Why they pay |
|---|---|---|---|
| 1 | **Boutique valuation, M&A and FP&A teams** | Models go to clients, boards and lenders; one wrong cell is reputational damage | Fast second check before a model leaves the building |
| 2 | **SME lenders and credit analysts** | Borrower models and internal credit models are reviewed by hand, if at all | Catch errors that change a credit decision |
| 3 | **Advisory teams at accounting and audit firms** | Model review is billable but labour-intensive | Cut review time; evidence trail per finding |
| 4 | **Finance educators and students** | Students build DCFs with no one checking every formula | Instant feedback; a large source of real, human-made errors |

We start with #1 because the buyer and the user are the same person, sales cycles are
short, and the cost of an error is concrete ("the valuation was wrong").

## Product

- **`tickmark audit model.xlsx`** (in progress): runs the current champion agent, applies
  each suggested fix, recalculates, and writes an HTML report: the cell, the error class,
  the proposed formula, and **how much the fix moves the bottom line** ("NPV overstated
  by $1.2M, 18%").
- **Privacy:** the workbook stays on the user's machine; only the LLM call leaves it, and
  a local LLM can replace that. Confidential mode on Targon (SN4) TEEs is on the roadmap.
- **Excel add-in:** roadmap, after the report proves demand.

## Pricing (hypothesis, to be validated with pilots)

| Tier | What | Price idea |
|---|---|---|
| Free | CLI + open-source champion agent, bring your own LLM | $0 |
| API | Hosted audit, pay per workbook | per-workbook fee |
| Team | Seats, shared history, report export | monthly per seat |
| Enterprise | On-prem or TEE, SSO, audit trail | annual contract |

We have not validated any price point yet. Incumbent pricing is mostly quote-only
(e.g., [PerfectXL](https://www.perfectxl.com/pricing/)), and we found no public per-seat
pricing for AI model-audit tools.

## Competition

| Product | Approach | Gap Tickmark fills |
|---|---|---|
| PerfectXL, Operis OAK, Macabacus Model Check | Rule-based checks | Can't see consistent-but-wrong logic (London Whale), sign errors or stale hardcodes |
| Microsoft Inquire / Spreadsheet Compare | Structure and diff tools (enterprise SKUs) | Shows differences, not errors |
| Copilot in Excel | General assistant | The author's own copilot is not an independent reviewer |
| Endex, Tracelight, Crunched ($6M seed, press-reported), Meridian | Single-vendor AI audit/add-ins | One company's model, one company's benchmark |

**Why a decentralized competition wins this market:**

1. **A benchmark that never saturates.** Every round brings new, disguised models with
   errors no one has seen. Vendors tune to fixed test sets; our miners can't.
2. **An open champion agent.** The best agent anyone has built is the one customers run,
   and it is replaced the moment someone builds a better one.
3. **No single-vendor blind spot.** Many independent teams attack the problem from
   different angles.
4. **An independent second line.** The checker is not the tool that wrote the model.

## Economics on Bittensor

- **Revenue → alpha buyback → net TAO inflow.** Under Taoflow, emissions follow net TAO
  flowing into a subnet
  ([FalconX](https://www.falconx.io/newsroom/state-of-bittensor-subnet-adoption-trends-network-mechanics-and-covenants-departure)),
  so product revenue directly supports emissions instead of burning miner incentives.
- **Bounded validator cost.** Champion–challenger evaluation: about $0.78 of LLM spend per
  round in our example (12 tasks × 9 agents × 2 twins × 12k tokens × $0.30 per M tokens).
- **Composability.** Agent inference runs on Chutes (SN64), so Tickmark is a paying
  customer of another subnet; Targon (SN4) TEEs are the path to confidential audits.

## Go-to-market plan

| Step | Action | Status |
|---|---|---|
| 1 | Open-source CLI + report, free | in progress |
| 2 | Pilot users from boutique valuation / FP&A | [TBD: names, LOIs] |
| 3 | Content: replay famous spreadsheet failures (London Whale, Fidelity) with Tickmark catching them | planned |
| 4 | Education pilot: our founder teaches a finance course; with students' consent, offer Tickmark as a homework checker and collect anonymized real errors | proposal, pending consent |
| 5 | Hosted API with per-workbook pricing | after pilots |
| 6 | Excel add-in; enterprise TEE mode | roadmap |

## What we ask for

- **Bitstarter fast-track** to fund mainnet registration and the first validator.
- Introductions to valuation and lending teams for pilots.
- Feedback from subnet operators on the champion–challenger cost model.

## Honest risks

- Pricing and demand are unvalidated until pilots run: [TBD].
- Rule-based incumbents are entrenched in large banks; we start with smaller teams.
- LLM spend per audit must stay below what a customer pays per workbook.
