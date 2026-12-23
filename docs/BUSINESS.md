# Business logic

**Tickmark is the independent check for financial models in the age of AI copilots: a located
error, a fix proven by recalculation, and how much money it moves, from an agent that an open
competition keeps improving.**

## Who buys, in priority order

| # | Customer | Pain | Why they pay |
|---|---|---|---|
| 1 | **Model-audit and model-review firms** (project finance, infrastructure, lender-side review) | Review is billable but manual, and from 2027 some opinions must say whether outputs were independently reproduced ([Forvis Mazars](https://www.forvismazars.com/uk/en/insights/energy-infrastructure-and-environment-insights/credible-model-audit-one-year-on)) | A first pass that locates errors and proves fixes, with an evidence trail per finding |
| 2 | **Teams that sign off on AI-built models**: boutique valuation, M&A, FP&A, credit | Copilots build models fast; nobody independent checks them before they go to a client, board or lender | A second check that is not the tool that wrote the model |
| 3 | **AI-for-Excel vendors** | Customers ask "how accurate is it?"; vendor-run benchmarks are not independent | An outside, never-saturating scorecard their product can be measured on |
| 4 | **Finance educators and students** | Students build DCFs with no one checking every formula | Instant feedback; a large source of real, human-made errors |

We start with #1 and #2 because the buyer already pays for review, the cost of an error is
concrete, and decentralization never touches their data (see Privacy). Model-audit firms are
hiring for this work today (for example [Gridlines' model-audit roles](https://apply.workable.com/gridlines/jobs/view/71DA87E324.md)).

## Product

- **`tickmark audit model.xlsx`** (working, local): runs the current champion agent, applies
  each suggested fix, recalculates, and writes an HTML report: the cell, the error class, the
  proposed formula, and **how much the fix moves the bottom line** ("NPV overstated by $1.2M,
  18%").
- **Evidence pack** (planned): each audit records the workbook hash, the agent's code hash, the
  LLM model and the scenarios used, so a reviewer can show exactly what was checked.
- **Versioned champion releases** (planned): customers pin a champion version with a frozen
  scorecard instead of an agent that changes every round. Model-risk teams validate a fixed
  version, then upgrade on their own schedule.
- **Inside the copilots** (planned): the audit as an MCP tool and a Claude Skill, so an analyst
  can ask their copilot to have Tickmark verify the change it just made.
- **Privacy.** Miners only ever see synthetic tasks. The customer's workbook stays on the
  customer's machine; only the LLM call leaves it, through the customer's own LLM gateway or a
  local model. For teams without one, Chutes (SN64) serves TEE-hosted models.

## Pricing (hypothesis, to be validated with pilots)

| Tier | What | Price idea |
|---|---|---|
| Free | CLI + open-source champion agent, bring your own LLM | $0 |
| Per verified fix | Hosted or on-chain service; pay only when a fix passes Proof-of-Fix | per verified finding |
| Team | Seats, shared history, evidence-pack export | monthly per seat |
| Enterprise | On-prem, pinned champion versions, SSO, audit trail | annual contract |

Paying per verified fix fits the mechanism: Proof-of-Fix is already the quality gate. We have
not validated any price point. Incumbent pricing is mostly quote-only
(e.g., [PerfectXL](https://www.perfectxl.com/pricing/)).

## Competition

| Product | Approach | Gap Tickmark fills |
|---|---|---|
| PerfectXL, Operis OAK, Macabacus Model Check | Rule-based checks (Macabacus: [50+ rules](https://macabacus.com/features/model-check), now marketed for AI-generated models) | Can't see consistent-but-wrong logic (London Whale), sign errors or stale hardcodes |
| Claude for Excel, Copilot in Excel, ChatGPT | General copilots that trace formulas and suggest fixes | The author's own tool; Anthropic does not recommend Claude for Excel for "audit-critical calculations without verification" ([docs](https://claude.com/docs/office-agents/excel)). Tickmark can use any of them to propose, and proves the result by recalculation |
| Endex, Tracelight, Crunched, Meridian | Single-vendor AI audit add-ins | One company's model, one company's benchmark |
| Big 4 and boutique model audit | People | Slow and expensive; Tickmark is their first pass, not their replacement |

**Why a decentralized competition wins this market:**

1. **A benchmark that never saturates.** Every round brings new, disguised models with errors no
   one has seen. Vendors tune to fixed test sets; our miners can't.
2. **False alarms are measured.** Every task has an untouched twin, so an agent that flags
   everything scores nothing. Few spreadsheet benchmarks measure this.
3. **An open champion agent.** The best agent anyone has built is the one customers run, and it
   is replaced the moment someone builds a better one.
4. **Independent by construction.** The checker is not the tool that wrote the model.

## Economics on Bittensor

- **Selling audits on-chain.** Bittensor's
  [Subnet Services](https://www.bittensor.com/docs/guides/services) let a subnet publish an
  OpenAPI or MCP service that customers pay for in Gamma (or x402). Gamma is minted by burning
  the subnet's own alpha ([docs](https://www.bittensor.com/docs/guides/gamma)), so every customer
  who buys Tickmark audits removes Tickmark alpha from circulation. Gamma has to be enabled
  network-wide and on the subnet first. This is our planned revenue path, with `tickmark audit`
  as the service.
- **Why demand matters.** Under price-based emissions, a subnet whose alpha has little demand
  earns little. Revenue from audits, not emissions alone, is what keeps Tickmark funded.
- **Bounded validator cost.** Champion–challenger evaluation re-runs only the champion, the runner-up and new
  challengers. Measured with Claude Opus 5.5: about $0.023 of LLM spend per agent run on one
  file, so a full 12-task round with 9 agents (216 runs) costs about $5, and a round that only
  re-runs the champion and the runner-up about $1. A real customer workbook cost about $0.06.
  Cheaper models on Chutes (SN64) would lower this; not yet measured.
- **Composability.** Miner agents' LLM calls can run on Chutes (SN64), which makes Tickmark a
  paying customer of another subnet.

## Go-to-market plan

| Step | Action | Status |
|---|---|---|
| 1 | Open-source CLI + HTML report, free | working |
| 2 | Public scorecard: champion vs a single LLM call vs a linter, on synthetic tasks and real Enron errors | first run done (see DESIGN.md); a copilot's audit skill needs Claude for Excel and is run by hand next |
| 3 | Interviews with model-audit and valuation teams; first pilot | planned |
| 4 | Education pilot: our founder teaches a finance course; with students' consent, offer Tickmark as a homework checker and collect anonymized real errors | proposal, pending consent |
| 5 | Audit published as a Bittensor Subnet Service (Gamma-paid, MCP endpoint) | after testnet |
| 6 | Pinned champion releases, evidence packs, enterprise on-prem | roadmap |

## What we ask for

- **Bitstarter fast-track** to fund mainnet registration and the first validator.
- Introductions to model-audit, valuation and lending teams for pilots.
- Feedback from subnet operators on the champion–challenger cost model.

## Honest risks

- **Copilots keep improving.** Our answer is to use them, not race them: any LLM can propose a
  fix, and Tickmark's value is the independent proof and the measured false-alarm rate. If the
  champion cannot beat a single LLM call on our scorecard, we say so. Our first reference agent
  did not (0.68 vs 0.89); the Claude-first version edges it (0.913 vs 0.870–0.890), within noise.
- **Easy tasks don't rank strong agents.** One frontier-model call already fixes 21–22 of 24
  synthetic tasks. Without a harder task tier, the competition can't tell good agents apart.
- **Demand and pricing are unvalidated** until interviews and pilots run.
- **Finance buyers don't buy "decentralized".** We sell a verified audit; the competition stays
  behind it and never sees customer data.
- **A tool cannot carry liability.** Tickmark supports a reviewer's sign-off; it does not replace it.
- **LLM spend per audit must stay below what a customer pays per workbook.**
