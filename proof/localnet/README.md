# Local chain run (2026-12-17)

The full Tickmark flow on a real Subtensor node. We ran `ghcr.io/opentensor/subtensor-localnet:v3.4.9-424`
in Docker with fast blocks, then ran `scripts/localnet_e2e.py --rounds 2 --tasks 6`. The validator
is the same `neurons/validator.py` that runs on testnet. Agents were fetched from `file://` URLs,
which only this script allows. Every extrinsic below is in `run.jsonl`.

## What happened

| Step | Extrinsic | Result |
|---|---|---|
| Owner (//Alice) creates subnet 7 and starts it | `2517-0002`, `2525-0002` | ok |
| Validator (//Bob) and 6 miners (//Charlie, a different coldkey) register | `2535-0002` to `2596-0002` | UIDs 1–7 |
| Validator stakes 1000 TAO | `2605-0002` | ok |
| Owner switches weight commit-reveal off (localnet only, see below) | `2840-0002` | ok |
| 6 miners commit agents. m6's commitment is drand-timelocked. | `2856-0002` to `2995-0002` | all on chain |
| Round 1: validator commits `tm-answers:3000:eacd5358…` **before** agents run | `3178-0002` | ok |
| Round 1: `set_weights` | `3239-0002` | ok |
| Round 2: validator commits `tm-answers:3360:df6708cc…` | `3515-0003` | ok |
| Round 2: `set_weights` | `3570-0002` | ok |

## The six miners

| UID | Miner | Round 1 score | Outcome |
|---|---|---|---|
| 2 | m1, honest rules agent | 0.167 | takes the crown (it committed earlier than m2, at the same score) |
| 3 | m2, reference agent | 0.167 | challenger share |
| 4 | m3, resubmits the free linter | 0.000 | nothing |
| 5 | m4, random flags | 0.000 | nothing |
| 6 | m5, renamed copy of m1, committed later | — | caught by Copy Guard (`copies: {6: 2}`) |
| 7 | m6, flags totals, timelocked commitment | — | never visible to the validator (see below) |

**Round 1.**

- The champion scored 0.167 against the `QUALITY_TARGET` of 0.5, so a third of emissions was paid.
- 0.667 went to burn UID 0.
- The rest was split 0.233 to the champion and 0.100 to m2.

**Round 2.**

- Only the champion is re-run. Challengers whose file did not change keep their past score, decayed.
- The champion scored 0.5, so nothing was burned. The split was 0.7 to the champion and 0.3 to m2.

## Read back from the chain

- **Weights.** Validator UID 1's on-chain weight row is `{2: 0.7000032, 3: 0.2999968}`. The receipt
  says the u16 vector `{2: 65535, 3: 28086}` was sent, and 65535 / 93621 = 0.7000032. The two match
  exactly (`max_diff_vs_receipt: 0.0`).
- **Emission.** The chain's next epoch paid m1 0.1987η and m2 0.0852η, a ratio of 2.33, which is
  0.7 / 0.3. m3, m4, m5 and m6 got 0.
- **Receipts.** `python -m tickmark verify receipts/v1/round_3000.json` (and `round_3360.json`)
  prints VERIFIED. It recomputes the crown and the u16 vector from the receipt and checks the answer
  key against the digest committed on chain before the round.

## What the local chain could not show

- **The timelock reveal.** m6's sealed commitment landed with status `sealed` and reveal round
  34894891. The node pulled drand pulses past that round, and at the reveal round it dropped the
  commitment without writing a revealed value. It did the same to all four sealed commitments from
  our test runs. The validator never saw m6, so m6 earned nothing. That is the safe outcome, but it
  is not the intended one.
  - Likely cause: SDK 11.3.11 writes the ciphertext for the testnet runtime (spec 508), and the
    newest public localnet image is spec 424. We will prove the reveal on testnet.
- **Commit-reveal for weights.** The same runtime gap breaks the SDK's `SetWeights` preflight. On
  this subnet the owner switched commit-reveal off and the validator sent a plain `set_weights`
  with the identical u16 vector. On testnet the SDK path with commit-reveal is used unchanged.
- **Registration path.** Registration and staking went through the SDK's offline-signing path
  (`prepare_call` + `submit_signature`) as raw `register_limit` and `add_stake` calls. The SDK's
  default sends registrations through MEV Shield, and the encrypted carrier could not land on
  fast blocks.

## A bug this run found

On a real chain, any commitment over 128 bytes is stored as a `BigRaw` field. SDK 11.3.11's
metagraph renders such a commitment as `bigraw:<url>#<sha>`. A pinned GitHub raw URL plus its
sha256 is about 170 bytes, so every real miner would have been rejected with "agent URL must be
https://".

`neurons/chain.py: commitment_text` now strips the prefix. The fix is covered by a test.

## Files

- `run.jsonl`: every step, with extrinsic ids and block hashes.
- `validator_v1.jsonl`: the validator's own log, one line per round.
- `receipts/v1/round_*.json`: the round receipts.
- `state/arena_v1.json`: champion state after round 2.
- `metagraph_registered.json`, `metagraph_final.json`: snapshots, including commitment status.

All keys are Substrate dev keys (//Alice, //Bob, //Charlie). They exist only on this throwaway chain.
