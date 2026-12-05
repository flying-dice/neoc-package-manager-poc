#!/usr/bin/env bash
# Runs the executable spec (features/) against the reference implementation, with line coverage through the features.
#   ./spec.sh                 every scenario, then the coverage report
#   ./spec.sh features/x.feature   one feature file
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
rm -f .coverage .coverage.*
export COVERAGE_FILE="$PWD/.coverage"
export SPEC_NEOC="python3 -m coverage run --parallel-mode --source=$PWD/neoc_resolver -m neoc_resolver"
python3 -m behave --format progress "$@"
python3 -m coverage combine -q
python3 -m coverage report --show-missing
