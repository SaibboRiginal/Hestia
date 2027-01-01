"""Tests — intermediate builds (tools/release/builds.py, docs/work/2027-01-01-a-build-for-every-change)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
SCRIPT = Path(__file__).resolve().parents[2] / "tools/release/builds.py"
if not SCRIPT.exists():
    pytest.skip("runs in the repository", allow_module_level=True)
spec = importlib.util.spec_from_file_location("builds", SCRIPT)
builds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builds)

TAGS = ["v1.0.3", "v1.1.1", "v1.2.0", "v1.2.1", "v1.2.10", "v1.2.2"]


def test_the_next_build_follows_the_newest_number():
    assert builds.next_build(TAGS) == "1.2.11" and builds.next_build(TAGS + ["v1.3.0"]) == "1.3.1"


def test_only_an_official_version_ends_the_builds_and_old_official_ones_stay():
    assert builds.finished(TAGS) == []
    assert builds.finished(TAGS + ["v1.3.0", "v1.3.1"]) == [(1, 2, 1), (1, 2, 2), (1, 2, 10)]


@pytest.mark.parametrize("names, goes", [
    (["hub-1.2.1-arm64"], True), (["hub-1.2.1"], True), (["hub-1.2.1", "hub-latest"], False), (["hub-1.1.1"], False),
    (["hub-1.2.0"], False), (["hub-1.3.1"], False), (["ollama-cpu-arm64"], False), (["hub-test"], False), ([], False)])
def test_images_deleted(names, goes):
    assert builds.only_finished(names, (1, 3, 0)) is goes


def test_docs_and_tests_alone_make_no_build():
    assert not builds.matters(["docs/a.md", "Hestia-Hub/tests/test_a.py", "tools/x.py", ".github/workflows/a.yml", "CHANGELOG.md"])
    assert builds.matters(["docs/a.md", "Hestia-Hub/src/main.py"]) and builds.matters(["install.sh"])
