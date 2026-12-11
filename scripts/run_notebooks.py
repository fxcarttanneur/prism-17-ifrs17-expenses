"""Execute every notebook in notebooks/ with a local kernel; exit 1 if any cell fails.

    pip install -e ".[notebooks]" && python scripts/run_notebooks.py

The same notebooks run in the browser through JupyterLite (see lite/build.sh).
"""
import sys
from pathlib import Path

import nbformat
from nbclient import NotebookClient

folder = Path(__file__).resolve().parent.parent / "notebooks"
failed = 0
for path in sorted(folder.glob("*.ipynb")):
    nb = nbformat.read(path, as_version=4)
    try:
        NotebookClient(nb, timeout=600, kernel_name="python3", resources={"metadata": {"path": str(folder)}}).execute()
        print(f"ok    {path.name}")
    except Exception as err:  # CellExecutionError carries the traceback
        failed += 1
        print(f"FAIL  {path.name}\n{err}")
sys.exit(1 if failed else 0)
