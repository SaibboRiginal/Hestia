#!/usr/bin/env python3
"""Intermediate builds between two official versions (.github/workflows/images.yml).

An official version is ``vX.Y.0``, published by the owner. Every finished change on main becomes the next patch number
after it (``v1.2.1``, ``v1.2.2`` …), so «Updates», the installer and the image names treat it like any version.

Usage:
  python tools/release/builds.py --next             # number of the next build of HEAD; empty = nothing new to install
  python tools/release/builds.py --clean            # delete the builds older than the newest official version
  python tools/release/builds.py --clean --dry-run  # only say which

``--clean`` deletes GitHub release, tag and images (package «hestia») and needs ``gh`` with a token. Standard library only.
SPEC: docs/work/2027-01-01-a-build-for-every-change
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

Version = tuple[int, int, int]
FIRST_BUILD: Version = (1, 2, 1)   # patch numbers before this one were official versions: never deleted
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
IMAGE_RE = re.compile(r"^[a-z0-9_]+-(\d+)\.(\d+)\.(\d+)(?:-(?:amd64|arm64))?$")
# What an installed Hestia does not run: a change only here is no new build.
NOT_INSTALLED = re.compile(r"^(docs|tools|\.github|claude-plugins)/|(^|/)tests/|\.md$")


def version(tag: str, pattern: re.Pattern = TAG_RE) -> Version | None:
    m = pattern.match(tag)
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def is_build(v: Version) -> bool:
    return v[2] > 0 and v >= FIRST_BUILD


def next_build(tags: list[str]) -> str:
    newest = max((v for v in map(version, tags) if v), default=(0, 0, 0))
    return f"{newest[0]}.{newest[1]}.{newest[2] + 1}"


def matters(files: list[str]) -> bool:
    return any(not NOT_INSTALLED.search(f) for f in files)


def finished(tags: list[str]) -> list[Version]:
    """Builds that the newest official version replaces."""
    versions = [v for v in map(version, tags) if v]
    official = max((v for v in versions if not is_build(v)), default=(0, 0, 0))
    return sorted(v for v in versions if is_build(v) and v < official)


def only_finished(image_tags: list[str], official: Version) -> bool:
    """An image goes only when every name it has is of a finished build (one still called «latest» stays)."""
    found = [version(t, IMAGE_RE) for t in image_tags]
    return bool(found) and all(v is not None and is_build(v) and v < official for v in found)


def run(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def plan_next() -> str:
    tags = [t for t in run("git", "tag", "-l", "v*.*.*").split() if version(t)]
    if tags:
        newest = max(tags, key=lambda t: version(t) or (0, 0, 0))
        if subprocess.run(["git", "merge-base", "--is-ancestor", "HEAD", newest]).returncode == 0:
            return ""
        if not matters(run("git", "diff", "--name-only", newest, "HEAD").splitlines()):
            return ""
    return next_build(tags)


def clean(dry_run: bool) -> int:
    repo = os.environ["GITHUB_REPOSITORY"]
    refs = run("git", "ls-remote", "--tags", "--refs", f"https://github.com/{repo}").split()
    tags = [r.rsplit("/", 1)[1] for r in refs if r.startswith("refs/tags/")]
    official = max((v for v in map(version, tags) if v and not is_build(v)), default=(0, 0, 0))
    failed = 0
    for v in finished(tags):
        tag = "v%d.%d.%d" % v
        print(f"event=build_deleted tag={tag} dry_run={dry_run}")
        if not dry_run:
            failed += _gh("release", "delete", tag, "--repo", repo, "--cleanup-tag", "--yes")
    package = f"/users/{repo.split('/')[0]}/packages/container/{repo.split('/')[1].lower()}/versions"
    rows, page = [], 1
    while True:   # the whole list first: deleting while reading the pages would skip some
        part = json.loads(run("gh", "api", f"{package}?per_page=100&page={page}"))
        rows += part
        if len(part) < 100:
            break
        page += 1
    gone = [r for r in rows if only_finished(r["metadata"]["container"]["tags"], official)]
    print(f"event=build_images found={len(rows)} to_delete={len(gone)} dry_run={dry_run}")
    if not dry_run:
        failed += sum(_gh("api", "-X", "DELETE", f"{package}/{r['id']}") for r in gone)
    if failed:
        print(f"::warning::{failed} things of the old builds could not be deleted: run «--clean» again")
    return 0


def _gh(*args: str) -> int:
    done = subprocess.run(["gh", *args], capture_output=True, text=True)
    if done.returncode:
        print(f"[🔄] event=build_delete_failed what={args[-1]} error={done.stderr.strip()[:200]}")
    return int(done.returncode != 0)


if __name__ == "__main__":
    if "--next" in sys.argv:
        print(plan_next())
    elif "--clean" in sys.argv:
        raise SystemExit(clean("--dry-run" in sys.argv))
    else:
        raise SystemExit(__doc__)
