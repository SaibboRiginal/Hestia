"""What may be answered about an exception (docs/ARCHITECTURE.md «Text from outside and secrets»).

An error raised on purpose carries a message for the reader («Name the access»): it is part of the answer. An
error that comes from a library (network, driver) carries addresses, paths, internals: those stay in the log,
the answer says only which kind of error it was.

``why(exc)`` → the text for the answer. The caller logs the exception itself.
"""
from __future__ import annotations

import os
import sys

# The built-in kinds the modules raise by hand, or that say what is wrong in what was asked.
_ON_PURPOSE = (ValueError, LookupError, RuntimeError, PermissionError, TypeError)
_STDLIB = os.path.dirname(os.path.realpath(os.__file__)) + os.sep


def _ours(kind: type) -> bool:
    """A class written in Hestia (``ForgeError``, ``CoachError``…), not in Python or an installed library."""
    path = getattr(sys.modules.get(kind.__module__), "__file__", None)
    if not path:                                                         # built into Python
        return False
    path = os.path.realpath(path)
    return not path.startswith(_STDLIB) and "site-packages" not in path and "dist-packages" not in path


def why(exc: BaseException) -> str:
    """The message of an error raised on purpose; for any other the name of its kind (``ConnectionError``)."""
    kind = type(exc)
    fields = getattr(exc, "errors", None)
    if isinstance(exc, ValueError) and callable(fields):                 # pydantic: which field is wrong, and why
        return "; ".join(f"{'.'.join(str(p) for p in f['loc'])}: {f['msg']}" for f in fields())
    ours = _ours(kind)
    told = getattr(exc, "detail", None) if ours or hasattr(exc, "status_code") else None      # HTTPException too
    if isinstance(told, dict):
        told = told.get("error") or told.get("detail")
    from_system = isinstance(exc, OSError) and len(exc.args) != 1        # PermissionError(13, …, "/path")
    if not told and exc.args and (ours or (isinstance(exc, _ON_PURPOSE) and not from_system)):
        told = exc.args[0]
    return str(told) if told else kind.__name__
