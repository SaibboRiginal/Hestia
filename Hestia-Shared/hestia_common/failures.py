"""Why something did not work, in words (Marko 2026-12-25: a plain «try again» told of any fault hides the real one).

One reading of every failure, for all modules:

    except Exception as exc:
        raise HTTPException(503, detail=failures.why(exc, "Hugging Face").text)

    @app.exception_handler(StoreUnavailable)
    async def _down(_, exc): return failures.answer(exc, archive=True)      # {"detail", "problem", "retry"}

``problem`` says the kind to the pages (they choose the button, and ask again by themselves when ``retry``):

========  ===================================================================================  =======
off       nobody listens there: stopped, or still starting                                      retry
slow      it was asked and did not answer in time                                               retry
network   the name on the internet is not found: this computer has no internet                   retry
broken    it answered with a fault of its own (5xx)                                             retry
limit     too many requests, or the quota is used up                                            retry
key       it refuses the key                                                                    no
missing   what was asked is not there (404)                                                     no
refused   any other «no»                                                                        no
========  ===================================================================================  =======

``what`` = the name people know of an outside service («Google», «Ollama»); empty = a part of the assistant itself, whose
name is never told. An exception that carries ``said`` brings its own sentence. The caller logs the exception.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hestia_common.i18n import t as tr

RETRY = ("off", "slow", "network", "broken", "limit")
_NO_NAME = ("name or service not known", "name resolution", "nameresolution", "getaddrinfo", "nodename nor servname",
            "no address associated", "network is unreachable", "no such host")
_SLOW = ("timed out", "timeout", "deadline exceeded")
_OFF = ("connection refused", "connectionerror", "failed to establish", "connection aborted", "connection reset",
        "remotedisconnected", "max retries exceeded", "not registered", "no available instance", "all connection attempts failed",
        "cannot connect")
_KEY = ("api key", "api_key", "unauthorized", "unauthenticated", "permission denied", "permission_denied", "invalid x-api-key",
        "authentication")
_LIMIT = ("too many requests", "resource_exhausted", "rate limit", "quota")


@dataclass(frozen=True)
class Failure:
    problem: str
    text: str
    status: int = 0

    @property
    def retry(self) -> bool:
        """Waiting helps: who asks may ask again by itself."""
        return self.problem in RETRY

    def body(self) -> dict[str, Any]:
        return {"detail": self.text, "problem": self.problem, "retry": self.retry}


def _of_status(status: int) -> str:
    if status in (401, 403):
        return "key"
    if status == 404:
        return "missing"
    if status == 429:
        return "limit"
    if status in (408, 504):
        return "slow"
    return "broken" if status >= 500 else "refused"


def _told(payload: Any) -> str:
    """The kind already read by who was closer to the fault (the Hub, another module)."""
    while isinstance(payload, dict):
        if payload.get("problem"):
            return str(payload["problem"])
        payload = payload.get("detail")
    return ""


def _chain(exc: BaseException | None):
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def problem_of(exc: BaseException | str) -> tuple[str, int]:
    """(kind, status) of an error, whatever library raised it; ``("", 0)`` = not a failure of a connection."""
    if isinstance(exc, str):
        return _of_words(exc), 0
    for one in _chain(exc):
        resp = getattr(one, "response", None)
        status = getattr(resp, "status_code", None) or getattr(one, "status_code", None) or getattr(one, "code", None) \
            or getattr(one, "status", None)
        payload = getattr(one, "payload", None)
        if payload is None and resp is not None:
            try:
                payload = resp.json()
            except Exception:  # noqa: BLE001 - not JSON: the status says enough
                payload = None
        told = _told(payload)
        name = type(one).__name__.lower()
        words = _of_words(f"{name} {one} {payload or ''}")
        if told:
            return told, int(status) if isinstance(status, int) else 0
        if words in ("network", "slow", "off") and (not isinstance(status, int) or status >= 500):
            return words, 0
        if isinstance(status, int) and 400 <= status < 600:
            return _of_status(status), status
        if words:
            return words, 0
    return "", 0


def _of_words(text: str) -> str:
    low = text.lower()
    for kind, words in (("network", _NO_NAME), ("slow", _SLOW), ("off", _OFF), ("limit", _LIMIT), ("key", _KEY)):
        if any(w in low for w in words):
            return kind
    return ""


def say(problem: str, what: str = "", *, archive: bool = False, local: bool = False, status: int = 0) -> str:
    """The sentence for one kind. ``local``: a program on a computer of the owner, that the owner can open."""
    if archive and problem != "broken":
        return tr("The archive takes too long to answer: the computer is busy.") if problem == "slow" \
            else tr("The archive with your data is starting, or it stopped.")
    if archive or not what:
        return {"off": tr("This part of {assistant} is starting, or it stopped."),
                "slow": tr("This part of {assistant} takes too long to answer: the computer is busy."),
                "network": tr("There is no internet connection on the computer {assistant} runs on."),
                }.get(problem) or tr("Something broke while doing it: the reason is in the log of System health.")
    return {"off": tr("{0} is off: open it on its computer.", what) if local else tr("I cannot reach {0}: the connection is refused.", what),
            "slow": tr("{0} takes too long to answer.", what),
            "network": tr("I cannot reach {0}: there is no internet on the computer {assistant} runs on.", what),
            "broken": tr("{0} has a fault of its own now.", what) if not status else tr("{0} has a fault of its own now (error {1}).", what, status),
            "limit": tr("{0} accepts no more requests for now: the limit is reached.", what),
            "key": tr("{0} does not accept the key.", what),
            "missing": tr("{0} does not have it.", what),
            }.get(problem) or (tr("{0} refused (error {1}).", what, status) if status else tr("{0} did not do it.", what))


def why(exc: BaseException | str, what: str = "", *, archive: bool = False, local: bool = False) -> Failure:
    """What happened, from the exception (or the text of an error)."""
    for one in _chain(exc if isinstance(exc, BaseException) else None):
        if getattr(one, "said", ""):                 # who raised it already wrote the sentence for the owner
            return Failure(str(getattr(one, "problem", "") or "off"), str(one.said))
    problem, status = problem_of(exc)
    if problem in ("", "broken"):
        problem = "off" if status in (502, 503) and not what else "broken"
    return Failure(problem, say(problem, what, archive=archive, local=local, status=status), status)


def of_answer(status: int, payload: Any = None, what: str = "", *, archive: bool = False, local: bool = False) -> Failure:
    """The same for an answer that arrived with an error status."""
    told = _told(payload)
    problem = told or ("off" if status in (502, 503) and not what else _of_status(status))
    return Failure(problem, say(problem, what, archive=archive, local=local, status=status), status)


def answer(exc: BaseException, what: str = "", *, archive: bool = False, note: str = "", status: int = 503):
    """The JSON of an endpoint that could not reach who it needs. ``note`` = one more sentence for the reader."""
    from fastapi.responses import JSONResponse
    found = why(exc, what, archive=archive)
    if not archive and not what and found.problem in ("missing", "refused", "key", "limit"):     # who was reached said no: a fault between parts, not of the owner
        found = Failure("broken", say("broken"), found.status)
    body = found.body()
    if note:
        body["detail"] += f" {note}"
    return JSONResponse(status_code=status, content=body)
