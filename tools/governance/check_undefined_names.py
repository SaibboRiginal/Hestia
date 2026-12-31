#!/usr/bin/env python3
"""No Python file uses a name it never defined or imported (ruff F821).

In 1.2.0 a missing import broke the last step of every model download: the model was there and the page said
«failed». Compiling does not see it and no test reached that line; this does, in a second, over the whole repo.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    if importlib.util.find_spec("ruff") is None:
        print("ModuleNotFoundError: ruff is not installed (pip install ruff)")
        return 1
    res = subprocess.run([sys.executable, "-m", "ruff", "check", "--isolated", "--quiet", "--select", "F821",
                          "--output-format", "concise", "--exclude", "node_modules", "."],
                         cwd=ROOT, capture_output=True, text=True, check=False)
    if res.returncode:
        print("Names used without being defined or imported:\n" + (res.stdout or res.stderr).strip())
        return 1
    print("Undefined names: none.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
