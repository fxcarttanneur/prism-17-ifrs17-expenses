#!/usr/bin/env bash
# Build the JupyterLite site into _site/: the notebooks, the synthetic data and a
# prism17 wheel that the notebooks install in the browser with piplite.
#   pip install -r lite/requirements.txt && lite/build.sh
# Extra arguments go to `jupyter lite build` (e.g. --pyodide <tarball> to serve Pyodide locally).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf lite/_content lite/_wheels lite/.jupyterlite.doit.db _site
mkdir -p lite/_content/data
cp notebooks/*.ipynb lite/_content/
cp -r data/synthetic lite/_content/data/
cp lite/README.md lite/_content/README.md
python -m pip wheel --quiet --no-deps --wheel-dir lite/_wheels .
jupyter lite build --lite-dir "$PWD/lite" --contents "$PWD/lite/_content" \
  --piplite-wheels "$(ls "$PWD"/lite/_wheels/prism17-*.whl)" --output-dir "$PWD/_site" "$@"
touch _site/.nojekyll
