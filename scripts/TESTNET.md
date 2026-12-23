# Running Tickmark on the Bittensor testnet

Exact steps to stand up the subnet with 3 validators and 10 miners (the Ideathon Round-2
standard), and to collect the proof judges ask for. Commands were checked against
bittensor **11.3.11** (`btcli` ships inside the `bittensor` package since v11).

> **Status, 2026-12-23:** steps up to the miner commitments are done on testnet **NetUID 751**
> (3 validators with permits, 10 miners). Every step creates keys, spends test TAO or publishes
> something, so the owner runs each one by hand.

## 0. Environment (Windows: use WSL)

`bittensor` 11 depends on `bittensor-core`, a Rust extension published only as Linux and
macOS wheels. Native Windows would need a Rust toolchain to build it. Use the Ubuntu WSL
distro instead:

```bash
wsl -d Ubuntu-22.04
cd /mnt/c/Users/<you>/Desktop/tickmark
python3 -m venv .venv-linux && . .venv-linux/bin/activate
pip install -r requirements.txt bittensor
btcli --version
```

The rest of this guide runs inside that shell. Endpoint: `--network test`
(`wss://test.finney.opentensor.ai:443`). **Never use `finney`**: registering a mainnet subnet locks at least 1000 TAO.

## 0.5 Rehearse on a local chain (no test TAO needed)

```bash
docker run -d --name tm_localnet -p 9944:9944 -p 9945:9945 ghcr.io/opentensor/subtensor-localnet:v3.4.9-424
python scripts/localnet_e2e.py --rounds 2 --tasks 6      # inside the WSL venv
```

The script creates a subnet with //Alice, registers a validator (//Bob) and six labelled miners
(//Charlie, a separate coldkey). The miners commit agents, one of them drand-timelocked. It then
runs two validator rounds, sets weights, reads them back and runs `tickmark verify` on each
receipt. Every extrinsic id lands in `proof/localnet/run.jsonl`.

The newest public localnet image is runtime spec 424; testnet is spec 508 (checked 2026-12-17).
SDK 11.3.11 preflights registration and `SetWeights` against storage that exists only on the
newer runtime. On localnet the script sends the same calls raw: `register_limit`, `add_stake`,
and `set_weights` with the identical u16 vector. They go through the SDK's offline-signing path,
and commit-reveal is switched off. On testnet the SDK intents work unchanged; we previewed
`BurnedRegister` there without sending anything.

The drand timelock reveal did not work on that runtime: sealed commitments were dropped at their
reveal round. **It works on testnet:** on subnet 751 a miner committed with `--seal-minutes 2` at
block 8722003 and the chain revealed it at block 8722015. Localnet results of our run: `proof/localnet/README.md`.

## 1. Wallets

One owner coldkey, plus one coldkey each for validators and miners, with one hotkey per
neuron:

```bash
btcli wallet create -w owner -H default
btcli wallet create -w validators -H v1
btcli wallet new-hotkey -w validators -H v2
btcli wallet new-hotkey -w validators -H v3
btcli wallet create -w miners -H m1
for i in 2 3 4 5 6 7 8 9 10; do btcli wallet new-hotkey -w miners -H m$i; done
btcli wallet list
```

Write the mnemonics down offline. Never paste them into chat, a repo or an issue.

## 2. Get test TAO (Taoswap faucet)

The chain's own `faucet` extrinsic is disabled on testnet. Use the faucet the Bittensor Discord
points to, <https://taoswap.org/testnet-faucet>: paste the **owner coldkey SS58** (from
`btcli wallet list`) and claim by hand. In December 2026 it paid 1 test TAO per claim, one claim
every 5 minutes, with no wallet connection. Its larger 10 TAO option needs a signature from a
mainnet coldkey holding at least 0.1 real TAO; you do not need it.

Ask for enough to cover:

- the subnet lock (step 3);
- 13 registration burns;
- a little validator stake;
- fees.

Check the live prices first:

```bash
btcli query subnet-registration-cost --network test --json
btcli wallet balance -w owner --network test
```

Once the TAO arrives, fund the other two coldkeys:

```bash
btcli tx transfer --dest validators --amount-tao 2 -w owner --network test
btcli tx transfer --dest miners --amount-tao 2 -w owner --network test
```

## 3. Create and start the subnet

```bash
btcli query subnet-registration-cost --network test --json   # re-check right before
btcli tx register-subnet --dry-run -w owner --network test   # shows fee + effects, sends nothing
btcli tx register-subnet -w owner --network test             # prints the new NetUID
export NETUID=<the netuid printed above>
```

Registration is rate-limited per coldkey: one per `NetworkRateLimit` blocks.

The subnet starts inactive. Wait out the activation delay, then start it:

```bash
btcli query subnet-start-schedule --netuid $NETUID --network test
btcli tx start-call --netuid $NETUID -w owner --network test
```

> **Two traps other teams hit on testnet.**
> 1. *Owner stake.* Yuma weighs validators by stake. If the owner hotkey holds most of the stake
>    and sets no weights, every miner's incentive stays 0. Either run one validator on the owner
>    hotkey, or delegate its weight with `btcli` children (`set-children`) to the validator hotkey
>    right after registration: it has a cooldown of about 7,200 blocks.
> 2. *Miners on the owner coldkey.* Emission to hotkeys under the subnet owner's coldkey is
>    burned. Register miners from the separate `miners` coldkey, as below.
>
> UID 0 is the owner's. Tickmark's validators send unearned weight there on purpose: it is burned.

## 4. Register 3 validators and 10 miners

```bash
btcli query burn --netuid $NETUID --network test             # current per-neuron burn
for h in v1 v2 v3; do btcli tx burned-register --netuid $NETUID -w validators -H $h --network test; done
for i in 1 2 3 4 5 6 7 8 9 10; do btcli tx burned-register --netuid $NETUID -w miners -H m$i --network test; done
```

To set weights, a validator needs a validator permit and the minimum stake. Stake to each
validator hotkey:

```bash
for h in v1 v2 v3; do btcli tx add-stake --hotkey validators/$h --netuid $NETUID --amount-tao 0.5 -w validators --network test; done
```

Check the settings that govern weights:

```bash
btcli query weights-rate-limit --netuid $NETUID --network test
btcli query commit-reveal-enabled --netuid $NETUID --network test
btcli query reveal-period --netuid $NETUID --network test
btcli query immunity-period --netuid $NETUID --network test
```

Pass `--interval-blocks` at least as large as `weights-rate-limit`. With commit-reveal on,
`bt.SetWeights` commits time-locked weights and the chain reveals them itself, so the
validator needs no extra step.

## 5. Host the agents

A miner commits a URL and a sha256. Validators refuse any URL that is not https, any file
over 200 KB, and any file whose bytes do not hash to the committed value. Pin the URL to an
immutable revision; a branch URL breaks as soon as the file changes.

- **GitHub raw, pinned to a commit:**
  `https://raw.githubusercontent.com/<user>/<repo>/<40-char-commit-sha>/agents/rules_plus_agent.py`
- **Gist, pinned to a revision:**
  `https://gist.githubusercontent.com/<user>/<gist-id>/raw/<revision-sha>/agent.py`

For the demo, the 10 miners show every part of the mechanism:

| Miners | Agent | What it demonstrates |
|---|---|---|
| m1, m2 | `rules_plus_agent.py`, `llm_agent.py` | real contenders |
| m3 | `linter_agent.py` | the free baseline; earns 0 above the linter floor |
| m4–m6 | `attacks/flag_first.py`, `random_flag.py`, `file_forensics.py` | attacks; each earns ~0 |
| m7 | a lightly edited copy of m1's file, committed later | dropped by the copy detector |
| m8–m10 | variants you write | further challengers |

## 6. Commit each miner's agent

Run a dry run first. It hashes the file and checks that the URL serves the same bytes:

```bash
python -m neurons.miner_commit --wallet miners --hotkey m1 --netuid $NETUID --network test \
  --agent-file agents/rules_plus_agent.py \
  --agent-url https://raw.githubusercontent.com/<user>/<repo>/<commit>/agents/rules_plus_agent.py --dry-run
```

Then send it, by running the same command without `--dry-run`. Add `--seal-minutes 30` to
timelock it: `btcli query commitments` then shows ciphertext until the drand round opens.

Read back the commitments:

```bash
btcli query commitments --netuid $NETUID --network test --json
```

## 7. Run the validators

Give each validator its own state file and log. The agent cache is keyed by hash and can be
shared.

```bash
python -m neurons.validator --wallet validators --hotkey v1 --netuid $NETUID --network test --once --dry-run   # rehearsal
for h in v1 v2 v3; do
  nohup python -m neurons.validator --wallet validators --hotkey $h --netuid $NETUID --network test \
    --tasks 12 --interval-blocks 360 --state state/arena_${NETUID}_$h.json --log logs/validator_$h.jsonl \
    --receipts receipts/$h \
    > logs/validator_$h.out 2>&1 &
done
```

Optional environment variables:

- `TICKMARK_VALIDATOR_SALT=<secret>`: private tasks per validator. The salt is never logged.
- `TICKMARK_LLM_UPSTREAM_URL`, `TICKMARK_LLM_UPSTREAM_KEY` and `TICKMARK_LLM_MODEL`: turn on
  the local LLM proxy. LLM agents then get a one-time, budgeted token, never the key.

## 8. Collect the proof for the submission

```bash
mkdir -p proof
btcli query metagraph --netuid $NETUID --network test --json > proof/metagraph.json
btcli query commitments --netuid $NETUID --network test --json > proof/commitments.json
btcli query weights --netuid $NETUID --network test --json > proof/weights.json
cp logs/validator_v*.jsonl proof/
cp -r receipts proof/
for r in proof/receipts/*/round_*.json; do python -m tickmark verify "$r" | tail -1; done   # each prints VERIFIED
python - <<'EOF'
import glob, json
for f in sorted(glob.glob("proof/validator_v*.jsonl")):
    for line in open(f):
        r = json.loads(line)
        tx = r.get("tx") or {}
        print(f, r["round_block"], "champion", r["champion"], tx.get("extrinsic_id"), tx.get("explorer_url"))
EOF
```

The submission lists:

- the NetUID;
- the `set_weights` extrinsic ids or explorer links, from `tx` in each JSONL line;
- the metagraph table (incentive per UID: the champion should carry most of it);
- the JSONL logs. Each line records the round block, block hash, seed, the tasks' error types,
  the rejected and copied UIDs, the scores, the champion and the weights.

## Localnet (rehearsal before testnet)

> **Requires the user's approval to pull the image.** Pulling it downloads a third-party
> Docker image.

```bash
docker run --rm --name local_chain -p 9944:9944 -p 9945:9945 ghcr.io/raofoundation/subtensor-localnet:devnet
# Alice is pre-funded with 1,000,000 TAO. Her seed is the public Substrate dev seed; use it only on localnet:
btcli wallet regen-coldkey -w alice --no-password --seed 0xe5be9a5092b81bca64be81d212e7f2f9eba183bb7a90954f7b76361f6edb5c0a
btcli tx transfer --dest owner --amount-tao 2000 -w alice --network local -y
btcli tx transfer --dest validators --amount-tao 100 -w alice --network local -y
btcli tx transfer --dest miners --amount-tao 100 -w alice --network local -y
btcli tx register-subnet -w owner --network local        # a fresh localnet already has netuid 1, so this creates 2
btcli tx start-call --netuid 2 -w owner --network local
```

Then repeat steps 4–8 with `--network local --netuid 2`.

Localnet runs fast blocks (0.25 s), so rate limits and tempos pass about 48× faster. Append
`False` to the `docker run` command to get real 12-second blocks.
