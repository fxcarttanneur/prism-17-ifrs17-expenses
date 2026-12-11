#!/usr/bin/env bash
# Print the input-data folder for a year. The committed demo data covers one year;
# any other year is regenerated deterministically (same seed -> identical files).
set -euo pipefail
YEAR="$1"
COMMITTED_YEAR=$(python -c 'import json; print(json.load(open("data/synthetic/manifest.json"))["year"])')
if [ "$YEAR" = "$COMMITTED_YEAR" ]; then
  echo "data/synthetic"
else
  python -m prism17.data_generator --year "$YEAR" --seed 17 --out "data/generated/$YEAR" > /dev/null
  echo "data/generated/$YEAR"
fi
