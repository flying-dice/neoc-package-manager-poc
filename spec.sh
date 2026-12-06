#!/usr/bin/env bash
# Runs the executable spec (features/) against the reference implementation, with line coverage through the features.
#   ./spec.sh                 every scenario, then the coverage report (fails below 100%)
#   ./spec.sh features/x.feature   one feature file
#   PYTHON=python3.11 ./spec.sh    under a given interpreter (default python3)
set -euo pipefail
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python3}"
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
rm -f .coverage .coverage.*
export COVERAGE_FILE="$PWD/.coverage"
export SPEC_NEOC="$PYTHON -m coverage run --parallel-mode --source=$PWD/neoc_resolver -m neoc_resolver"
"$PYTHON" -m behave --format progress "$@"
"$PYTHON" -m coverage combine -q
if [ "$#" -eq 0 ]; then
  "$PYTHON" -m coverage report --show-missing --fail-under=100
else
  "$PYTHON" -m coverage report --show-missing
fi
