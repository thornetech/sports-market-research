#!/usr/bin/env bash
# ONE-COMMAND END-TO-END DEMONSTRATION.
#
# Runs the full synthetic pipeline chain against fresh state and prints a
# summary. No network, no credentials, no services. Deterministic: the same
# inputs always produce byte-identical reports.
#
#   ./scripts/demo.sh          # run everything
#   PYTHON=/path/to/python ./scripts/demo.sh
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
export PYTHONHASHSEED=0
export PYTHONPATH="$REPO_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
PY="${PYTHON:-python3}"

rm -rf "$REPO_ROOT/work"
mkdir -p "$REPO_ROOT/work"

printf '=== synth ===\n'
"$PY" -m smresearch synth | "$PY" -c "import sys,json; d=json.load(sys.stdin); print(json.dumps(d['summary'], indent=2, sort_keys=True))"
printf '\n=== verify (internal self-checks) ===\n'
"$PY" -m smresearch verify
printf '\n=== full demo (writes results/sample_output/) ===\n'
"$PY" -m smresearch demo | "$PY" -c "import sys,json; d=json.load(sys.stdin); print('demo complete:', d['demo']); print('reports written:', len(d['written']))"
printf '\n=== explorer ===\n'
printf 'open explorer/index.html in a browser (file:// — offline, no server needed)\n'
printf '\nDEMO COMPLETE\n'
