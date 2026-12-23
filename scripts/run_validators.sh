#!/usr/bin/env bash
# One round for each of the three testnet validators, one after another. Safe to run any time:
# a validator that already set weights this round (about 72 minutes long) is skipped.
#   bash scripts/run_validators.sh
cd "$(dirname "$0")/.." || exit 1
PY=${TICKMARK_PYTHON:-$HOME/venvs/tickmark/bin/python}
NETUID=${NETUID:-751}
export TICKMARK_LLM_MODEL=${TICKMARK_LLM_MODEL:-claude-haiku-5-5}
for v in owner:default validators:v1 validators:v2; do
  wallet=${v%%:*}; hotkey=${v#*:}; name=$hotkey; [ "$wallet" = owner ] && name=owner
  echo "=== $name"
  "$PY" -m neurons.validator --wallet "$wallet" --hotkey "$hotkey" --netuid "$NETUID" --network test \
    --once --tasks 12 --state "state/arena_${NETUID}_$name.json" --log "logs/validator_$name.jsonl" \
    --receipts "receipts/$name" > /dev/null || echo "!!! $name failed; run this script again"
done
