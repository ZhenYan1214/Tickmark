#!/usr/bin/env bash
# One round for each of the three testnet validators, one after another. Safe to run any time:
# a validator that already set weights this round (about 72 minutes long) is skipped.
#   bash scripts/run_validators.sh
cd "$(dirname "$0")/.." || exit 1
mkdir -p logs state receipts
PY=${TICKMARK_PYTHON:-$HOME/venvs/tickmark/bin/python}
NETUID=${NETUID:-751}
export TICKMARK_LLM_MODEL=${TICKMARK_LLM_MODEL:-claude-haiku-5-5}
for v in owner:default validators:v1 validators:v2; do
  wallet=${v%%:*}; hotkey=${v#*:}; name=$hotkey; [ "$wallet" = owner ] && name=owner
  echo "=== $name"
  for try in 1 2; do
    "$PY" -m neurons.validator --wallet "$wallet" --hotkey "$hotkey" --netuid "$NETUID" --network test \
      --once --tasks 12 --state "state/arena_${NETUID}_$name.json" --log "logs/validator_$name.jsonl" \
      --receipts "receipts/$name" 2>&1 > /dev/null | tee -a "logs/validator_$name.out" >&2
    [ "${PIPESTATUS[0]}" -eq 0 ] && break
    echo "!!! $name failed (details in logs/validator_$name.out)"
    [ "$try" = 1 ] && { echo "    trying once more in 20 seconds"; sleep 20; }
  done
done
