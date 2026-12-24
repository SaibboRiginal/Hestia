"""A date or a number that cannot exist, sent by a caller, answers 422 in plain words instead of «Internal Server Error».

Routes read dates with ``date.fromisoformat`` and count days with ``timedelta``: a wrong value there is the caller's
mistake, not a fault of the module, so it must not reach the health checks as one; the same for words where a number goes. ``accept(app)`` is called once, right
after ``FastAPI(...)``. Every other ``ValueError`` stays a 500 with its traceback: a real fault is never hidden here.
"""
from __future__ import annotations

import logging
import re

from .i18n import t as tr

logger = logging.getLogger("hestia_common.input_errors")

#: what Python says when a text is not a date or a date does not exist
_DATE = re.compile(r"Invalid isoformat string|Invalid (?:date|time)|Isoformat |day \d* ?is out of range|"
                   r"day (?:is out of range|must be in)|"
                   r"(?:year|month|hour|minute|second|microsecond)(?: -?\d+)? (?:must be in|is out of range)", re.I)


_NUMBER = re.compile(r"could not convert string to float|invalid literal for int\(\)|cannot convert float (?:NaN|infinity)", re.I)


def is_bad_number(exc: BaseException) -> bool:
    return isinstance(exc, ValueError) and bool(_NUMBER.match(str(exc)))


def is_bad_date(exc: BaseException) -> bool:
    return isinstance(exc, ValueError) and bool(_DATE.match(str(exc)))


def accept(app):
    from fastapi import Request
    from fastapi.responses import JSONResponse

    def refuse(request: Request, exc: Exception, text: str):
        at = exc.__traceback__
        while at and at.tb_next:
            at = at.tb_next
        logger.warning("event=input_refused method=%s path=%s kind=%s where=%s", request.method, request.url.path,
                       type(exc).__name__, f"{at.tb_frame.f_code.co_name}:{at.tb_lineno}" if at else "-")
        return JSONResponse(status_code=422, content={"detail": text})

    @app.exception_handler(ValueError)
    async def _value(request: Request, exc: ValueError):
        if is_bad_number(exc):
            return refuse(request, exc, tr("a number is needed where there are words"))
        if not is_bad_date(exc):
            raise exc
        return refuse(request, exc, tr("this date does not exist or is not written as YYYY-MM-DD"))

    @app.exception_handler(OverflowError)
    async def _overflow(request: Request, exc: OverflowError):
        return refuse(request, exc, tr("this number is too large"))

    return app
