"""Why something did not work, in words (hestia_common.failures; docs/work/2026-12-31-faults-of-1-2-0, point 4)."""
import threading
import time

import pytest
import requests

from hestia_common import failures
from hestia_common.downloads import DownloadError, Downloads

pytestmark = pytest.mark.unit


def _http(status, body=None):
    resp = requests.Response()
    resp.status_code = status
    resp._content = __import__("json").dumps(body or {}).encode()
    return requests.HTTPError(f"{status} error", response=resp)


@pytest.mark.parametrize("exc,what,problem,retry", [
    (requests.ConnectionError("Failed to establish a new connection: [Errno 111] Connection refused"), "", "off", True),
    (requests.ReadTimeout("Read timed out."), "Groq", "slow", True),
    (requests.ConnectionError("NameResolutionError: Temporary failure in name resolution"), "Google", "network", True),
    (_http(503, {"detail": {"detail": "Service not registered: x", "problem": "off"}}), "", "off", True),
    (_http(404), "Ollama", "missing", False),
    (_http(401), "Gemini", "key", False),
    (_http(429), "Gemini", "limit", True),
    (_http(500), "Gemini", "broken", True),
    ("dial tcp: lookup registry.ollama.ai: no such host", "ollama.com", "network", True),
])
def test_every_kind_has_its_cause_and_never_the_raw_error(exc, what, problem, retry):
    found = failures.why(exc, what)
    assert (found.problem, found.retry) == (problem, retry)
    assert what in found.text
    assert not any(w in found.text for w in ("Errno", "Error(", "registered", "dial", "Read timed"))


def test_the_cause_below_counts():
    """A module wraps the network error in its own: the reason is the one below."""
    try:
        try:
            raise requests.ReadTimeout("Read timed out.")
        except requests.RequestException as exc:
            raise RuntimeError("status 503") from exc
    except RuntimeError as exc:
        assert failures.why(exc, archive=True).problem == "slow"


def test_who_knows_the_reason_says_it():
    exc = RuntimeError("chain x: errors")
    exc.said = "Gemini: its limit is used up."
    assert failures.why(exc).text == "Gemini: its limit is used up."


def _wait(until, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if until():
            return True
        time.sleep(0.02)
    return False


def test_a_download_that_stops_says_why_and_starts_again_by_itself(monkeypatch):
    from hestia_common import downloads as D
    monkeypatch.setattr(D, "RETRY_DELAYS", (0.3, 0.3))
    d, tries = Downloads("t"), []

    def run(job):
        tries.append(1)
        if len(tries) == 1:
            raise requests.ConnectionError("Temporary failure in name resolution")
        job.progress(100, 100)
    d.source("s", run)
    d.add("a", "Thing", "s", size_hint=100)
    assert _wait(lambda: d.get("a").get("trouble"))
    assert d.get("a")["state"] == "running" and "internet" in d.get("a")["trouble"].lower()
    assert _wait(lambda: d.get("a")["state"] == "done") and d.get("a")["trouble"] == ""


def test_a_download_with_no_bytes_is_stalled_and_can_be_started_again(monkeypatch):
    from hestia_common import downloads as D
    monkeypatch.setattr(D, "STALLED_AFTER_S", 0.1)
    d, runs, go = Downloads("t"), [], threading.Event()

    def run(job):
        runs.append(1)
        job.progress(10, 100)
        while len(runs) == 1:                 # the first run waits for nothing, but looks at its flag
            job.check()
            time.sleep(0.02)
        job.progress(100, 100)
    d.source("s", run)
    d.add("a", "Thing", "s", size_hint=100)
    assert _wait(lambda: d.get("a")["stalled"])
    d.retry("a")
    assert _wait(lambda: d.get("a")["state"] == "done") and len(runs) == 2
    assert d.get("a")["stalled"] is False


def test_a_download_that_fails_for_good_keeps_the_reason(monkeypatch):
    from hestia_common import downloads as D
    monkeypatch.setattr(D, "RETRY_DELAYS", ())
    d = Downloads("t")
    d.source("s", lambda job: (_ for _ in ()).throw(requests.ReadTimeout("Read timed out.")))
    d.add("a", "Thing", "s")
    assert _wait(lambda: d.get("a")["state"] == "error")
    assert d.get("a")["error"] and d.get("a")["error"] != "Download failed."
    d.source("z", lambda job: (_ for _ in ()).throw(DownloadError("In words", final=True)))
    d.add("b", "Thing", "z")
    assert _wait(lambda: d.get("b")["state"] == "error") and d.get("b")["error"] == "In words"


def test_a_long_job_tells_what_it_does_and_how_it_ended():
    from hestia_common.long_job import LongJob

    job = LongJob(next_at=lambda: "2027-01-01T10:00:00+00:00")
    assert not job.running and job.view()["finished_at"] is None
    with job.run():
        job.step("I read the emails", 2, 5)
        with job.run():                                   # an email arrived meanwhile: still one job
            pass
        seen = job.view()
        assert seen["running"] and (seen["done"], seen["total"], seen["step"]) == (2, 5, "I read the emails")
        job.fail("no model")
        job.result("2 new houses.")                       # the second try went well
    ended = job.view()
    assert not ended["running"] and ended["finished_at"] and ended["result"] == "2 new houses." and not ended["error"]
    assert ended["step"] == "" and ended["next_at"].startswith("2027")


def test_a_long_job_that_breaks_says_why_in_words():
    import requests
    from hestia_common.long_job import LongJob

    job = LongJob()
    with pytest.raises(requests.ConnectionError):
        with job.run():
            raise requests.ConnectionError("HTTPConnectionPool(host='x')")
    assert job.view()["error"] and "HTTPConnectionPool" not in job.view()["error"] and not job.running
