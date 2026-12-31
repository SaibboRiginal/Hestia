#!/usr/bin/env python3
"""No «try again in a minute» in place of the cause (Marko 2026-12-25; docs/work/2026-12-31-faults-of-1-2-0, point 4).

A text that only asks to wait or to try again hides what is wrong. Say why (``hestia_common.failures`` for the modules,
``whyNot`` / ``r.error`` for the pages) and what solves it. When waiting is truly all there is (a blocked sign-in, a file
to send again), write why in the same text and mark the line: ``vague-ok: <reason>``.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VAGUE = re.compile(r"""(?:try|trying|retry) (?:it )?again (?:shortly|later|in a (?:moment|minute|while))|retry shortly"""
                   r"""|(?:did(?:n't|\\'t| not) work|saved|[Ff]ailed|available|available right now|happened|[Ww]rong|done)[,.:]? (?:right now, )?try again\b"""
                   r"""|not reachable, try again""", re.I)
FILES = ("*.py", "*.ts", "*.cs", "*.js")
SKIP = re.compile(r"/tests?/|\.test\.|^tools/|/locales/|/dist/|node_modules|\.min\.")
TAIL = re.compile(r"\s{2,}(?:#|//)\s.*$")      # a comment after the code is nobody's text
COMMENT = re.compile(r"^\s*(?:#|//|\*|/\*)")


def main() -> int:
    listed = subprocess.run(["git", "ls-files", "-c", "-o", "--exclude-standard", *FILES], cwd=ROOT, capture_output=True, text=True, check=True)
    files = [f for f in listed.stdout.split("\n") if f and not SKIP.search(f)]
    bad = []
    for name in files:
        path = ROOT / name
        if not path.is_file():
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if COMMENT.match(line) or "vague-ok:" in line or "logger." in line:
                continue
            if VAGUE.search(TAIL.sub("", line)):
                bad.append(f"{name}:{i}: {line.strip()[:170]}")
    if bad:
        print("check_vague_errors FAILED: say why it did not work, not only «try again»:")
        print("\n".join(f"  {b}" for b in bad))
        return 1
    print(f"check_vague_errors PASSED: {len(files)} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
