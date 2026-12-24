#!/usr/bin/env python3
"""The files people start Hestia with hold together: no test runs a .bat, so a lost piece is seen only on the owner's PC.

- every label a Windows launcher jumps to (``goto :x``, ``call :x``) exists in the same file;
- every ``build:`` of a compose file points to an existing Dockerfile and to a context that holds what it copies
  (the Dockerfiles copy ``Hestia-…`` folders and ``hestia_common``, so the context is the repository).

    python tools/governance/check_launchers.py
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JUMP = re.compile(r"\b(?:goto\s+:?|call\s+:)([A-Za-z_]\w*)", re.IGNORECASE)
LABEL = re.compile(r"^\s*:([A-Za-z_]\w*)", re.MULTILINE)
BUILD = re.compile(r"^(?P<pad> +)build:[ \t]*(?P<inline>\S*)[^\n]*\n(?P<body>(?:(?P=pad) +[^\n]*\n)*)", re.MULTILINE)
COPY = re.compile(r"^COPY\s+(?!--from)(.+)$", re.MULTILINE)


def tracked(*patterns: str) -> list[Path]:
    out = subprocess.run(["git", "ls-files", *patterns], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [ROOT / line for line in out.splitlines() if (ROOT / line).is_file()]


def missing_labels(text: str) -> list[str]:
    code = "\n".join(line for line in text.splitlines() if not re.match(r"\s*(?:@?rem\b|::)", line, re.IGNORECASE))
    known = {name.lower() for name in LABEL.findall(code)} | {"eof"}
    return sorted({name for name in JUMP.findall(code) if name.lower() not in known})


def field(body: str, name: str) -> str:
    found = re.search(rf"^\s*{name}:\s*(\S+)", body, re.MULTILINE)
    return found.group(1).strip("'\"") if found else ""


def build_problems(compose: Path) -> list[str]:
    out = []
    for build in BUILD.finditer(compose.read_text(encoding="utf-8-sig") + "\n"):
        if not build["inline"] and not field(build["body"], "context") and not field(build["body"], "dockerfile"):
            continue                       # an override file that only adds arguments
        context = (compose.parent / (build["inline"] or field(build["body"], "context") or ".")).resolve()
        dockerfile = context / (field(build["body"], "dockerfile") or "Dockerfile")
        if not dockerfile.is_file():
            out.append(f"no Dockerfile at {dockerfile}")
            continue
        for line in COPY.findall(dockerfile.read_text(encoding="utf-8-sig")):
            for source in [part for part in line.split() if not part.startswith("--")][:-1]:
                if not any(char in source for char in "*?[$") and not (context / source).exists():
                    out.append(f"{dockerfile.relative_to(ROOT)} copies {source}, not in the context {context}")
    return out


def main() -> int:
    problems = []
    launchers = tracked("*.bat", "*.cmd")
    for path in launchers:
        for label in missing_labels(path.read_text(encoding="utf-8-sig", errors="replace")):
            problems.append(f"{path.relative_to(ROOT)}: jumps to «{label}», which is not in the file")
    composes = [p for p in tracked("docker-compose*.yml", "*/docker-compose*.yml") if "templates" not in p.parts]
    for path in composes:
        problems += [f"{path.relative_to(ROOT)}: {text}" for text in build_problems(path)]
    for text in problems:
        print(f"[FAIL] {text}")
    print(f"event=launchers_checked launchers={len(launchers)} composes={len(composes)} problems={len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
