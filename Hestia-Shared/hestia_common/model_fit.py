"""Does a local model suit this computer (Oracle's and Echo's searches, docs/work/2026-12-24-any-local-model).

``fit(size_gb, hardware)`` → ``ok`` · ``slow`` · ``heavy`` · ``disk`` · ``''``; ``hardware(hub)`` = memory, graphics card
and free disk read from Hephaestus, kept for a minute.
"""
from __future__ import annotations

import logging
import time
from typing import Any

logger = logging.getLogger("hestia_common.model_fit")

#: Memory kept for the system and Hestia's own modules (measured on a 4 GB Raspberry Pi: about 2 GB).
RESERVED_GB = 2.2
#: Disk that must stay free after a download.
DISK_MARGIN_GB = 1.5
#: From the best to the worst.
FIT_ORDER = ("ok", "", "slow", "heavy", "disk")

_hardware: tuple[float, dict] = (0.0, {})


def fit(size_gb: float, hardware: dict | None) -> str:
    """``ok`` · ``slow`` (does not fit the graphics card, it runs partly on the processor) · ``heavy`` (more than the
    memory left beside Hestia) · ``disk`` (more than the free disk) · ``''`` = computer unknown."""
    hw = hardware or {}
    ram, vram, free = (float(hw.get(k) or 0) for k in ("ram_gb", "vram_gb", "free_gb"))
    if free and size_gb + DISK_MARGIN_GB > free:
        return "disk"
    if not ram and not vram:
        return ""
    need = size_gb * 1.2 + 0.3                         # the file plus what it is working on
    if vram and need <= vram:
        return "ok"
    left = max(0.0, ram - RESERVED_GB)
    if not vram and need <= left:
        return "ok"
    return "slow" if vram and need <= vram + left else "heavy"


def hardware(hub: Any) -> dict[str, Any]:
    """This computer's ``{ram_gb, vram_gb, free_gb…}`` from Hephaestus (*hub*: a ``module_kit.Hub``); {} when it does
    not answer."""
    global _hardware
    now = time.monotonic()
    if _hardware[1] and now - _hardware[0] < 60:
        return _hardware[1]
    try:
        state = hub.ok("hephaestus", "GET", "api/setup/state", timeout=5)
    except Exception as exc:
        logger.info("[🔄] event=model_hardware_unknown error=%s", str(exc)[:160])
        return _hardware[1]
    _hardware = (now, dict((state or {}).get("hardware") or {}))
    return _hardware[1]
