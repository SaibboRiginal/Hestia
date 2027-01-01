"""What the pay-per-use services ask for their models (dollars per million tokens), read on their own price pages.

Two uses (dossier ``docs/work/2027-01-01-models-and-voice`` §3.10): the cost of a call whose provider does not tell it, and «What it
would have cost» in Usage, where the same tokens are priced on each service. The setting «Model prices» (``oracle.pricing``) wins over
this list, so a price that changed can be corrected without a new version. Only published prices: a service that does not show its own
is not here.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

READ_ON = "2027-01-01"
# service → (name, price page, [(model, name, in, cached, out)]): from the lightest to the strongest.
SERVICES: dict[str, tuple[str, str, list[tuple[str, str, float, float, float]]]] = {
    "gemini": ("Google Gemini", "https://aistudio.google.com/docs/pricing", [
        ("gemini-2.5-flash-lite", "Gemini 2.5 Flash Lite", 0.10, 0.01, 0.40), ("gemini-3.1-flash-lite", "Gemini 3.1 Flash Lite", 0.25, 0.025, 1.50),
        ("gemini-3.5-flash-lite", "Gemini 3.5 Flash Lite", 0.30, 0.03, 2.50), ("gemini-3.8-flash", "Gemini 3.8 Flash", 1.50, 0.15, 7.50),
        ("gemini-helium", "Gemini Helium", 1.50, 0.075, 7.50), ("gemini-4-hydrogen", "Gemini 4 Hydrogen", 1.50, 0.075, 7.50),
        ("gemini-3.1-pro", "Gemini 3.1 Pro", 2.00, 0.20, 12.00), ("gemini-4-neon", "Gemini 4 Neon", 3.00, 0.15, 15.00),
        ("gemini-4-carbon", "Gemini 4 Carbon", 4.00, 0.20, 20.00)]),
    "claude": ("Claude", "https://platform.claude.com/docs/en/about-claude/pricing", [
        ("claude-haiku-5-5", "Haiku 5.5", 0.10, 0.01, 0.50), ("claude-haiku-4-5", "Haiku 4.5", 1.00, 0.10, 5.00),
        ("claude-sonnet-5-6", "Sonnet 5.6", 2.00, 0.10, 10.00), ("claude-sonnet-5", "Sonnet 5", 2.00, 0.20, 10.00),
        ("claude-opus-5-6", "Opus 5.6", 4.00, 0.20, 20.00), ("claude-opus-5", "Opus 5", 5.00, 0.50, 25.00),
        ("claude-fable-5-2", "Fable 5.2", 8.00, 0.20, 40.00)]),
    "openai": ("OpenAI", "https://developers.openai.com/api/docs/pricing", [
        ("gpt-6-luna", "GPT-6 Luna", 0.10, 0.01, 0.50), ("gpt-5.6-luna", "GPT-5.6 Luna", 0.20, 0.02, 1.20), ("gpt-5.4-mini", "GPT-5.4 mini", 0.75, 0.075, 4.50),
        ("gpt-6.1-terra", "GPT-6.1 Terra", 1.00, 0.05, 5.00), ("gpt-5.6-terra", "GPT-5.6 Terra", 2.00, 0.20, 12.00),
        ("gpt-6.2-sol", "GPT-6.2 Sol", 2.00, 0.10, 10.00), ("gpt-5.6-sol", "GPT-5.6 Sol", 5.00, 0.50, 30.00), ("gpt-6.3-astra", "GPT-6.3 Astra", 8.00, 0.40, 40.00)]),
    # Outside the peak hours (night and early morning in Europe, working days), when it asks the double.
    "deepseek": ("DeepSeek", "https://api-docs.deepseek.com/quick_start/pricing", [
        ("deepseek-flash", "DeepSeek Flash", 0.15, 0.003, 0.60), ("deepseek-v4-pro", "DeepSeek V4 Pro", 0.66, 0.022, 1.98)]),
    "mistral": ("Mistral", "https://docs.mistral.ai/inference/pricing", [
        ("mistral-5-nano", "Mistral 5 Nano", 0.105, 0.0125, 0.30), ("mistral-small-4", "Mistral Small 4", 0.15, 0.15, 0.60),
        ("mistral-5-flash", "Mistral 5 Flash", 0.21, 0.025, 0.60), ("mistral-large-4", "Mistral Large 4", 0.70, 0.07, 2.10),
        ("magistral-medium", "Magistral Medium", 2.00, 2.00, 5.00)]),
}
# Compared on the page: a light one, a middle one and a strong one of each service, among those on sale now.
COMPARED = {"gemini": ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-carbon"), "claude": ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"),
            "openai": ("gpt-6-luna", "gpt-6.2-sol", "gpt-6.3-astra"), "deepseek": ("deepseek-flash", "deepseek-v4-pro"),
            "mistral": ("mistral-5-nano", "mistral-5-flash", "mistral-large-4")}
MONTH = 30


def _corrected() -> dict:
    from core.services import oracle_settings
    table = oracle_settings.settings.get(oracle_settings.PRICING_KEY, {}) or {}
    return table if isinstance(table, dict) else {}


def _rates(entry: Any) -> tuple[float, float, float] | None:
    """(in, cached, out) of an entry of the setting; None when it is not one."""
    if not isinstance(entry, dict):
        return None
    try:
        rate_in, out = float(entry.get("in") or 0), float(entry.get("out") or 0)
        return rate_in, float(entry.get("cached", rate_in) or 0), out
    except (TypeError, ValueError):
        return None


def rates(provider: str, model: str) -> tuple[float, float, float] | None:
    """(in, cached, out) per million tokens of a model: the owner's price first, then this list (also of a dated or «-preview» name)."""
    table, model = _corrected(), str(model or "")
    own = table.get(f"{provider}/{model}") or table.get(model)
    if own is not None:
        return _rates(own)
    name = model.split("/")[-1].lower().replace("_", "-")
    for _, _, models in SERVICES.values():
        for known, _, rate_in, cached, out in models:
            if re.fullmatch(re.escape(known) + r"(-preview|-latest|-\d{6,8}|-\d{2}-\d{2,4})*", name):
                return rate_in, cached, out
    return None


def cost(tokens: dict, price: tuple[float, float, float]) -> float:
    """Dollars of ``{input, cached, output}`` (the cached ones are part of the input)."""
    cached = min(tokens["cached"], tokens["input"])
    return ((tokens["input"] - cached) * price[0] + cached * price[1] + tokens["output"] * price[2]) / 1_000_000


def _sum(rows: list[dict]) -> dict:
    return {k: sum(int(r.get(f"{k}_tokens") or 0) for r in rows) for k in ("input", "cached", "output")}


def elsewhere(rows: list[dict], days: int, now: datetime | None = None) -> dict:
    """What the calls of ``rows`` (Archive's sums by day, client and kind of cost) would have cost on each pay-per-use service:
    in the conversations and in the background apart, in all, for a day and for a month at this pace."""
    parts = {"chat": [r for r in rows if r.get("client")], "own": [r for r in rows if not r.get("client")]}
    dates = sorted({str(r.get("day")) for r in rows if r.get("day")})
    first = min((str(r.get("first_at")) for r in rows if r.get("first_at")), default="")
    span = float(days)
    if first:
        begun = datetime.fromisoformat(first.replace("Z", "+00:00"))
        begun = begun if begun.tzinfo else begun.replace(tzinfo=timezone.utc)
        span = min(span, max(1.0, ((now or datetime.now(timezone.utc)) - begun).total_seconds() / 86400))
    tokens = {k: _sum(v) for k, v in parts.items()}
    by_day = [{k: _sum([r for r in v if str(r.get("day")) == d]) for k, v in parts.items()} for d in dates]
    out = []
    for service, models in COMPARED.items():
        label, page, known = SERVICES[service]
        for model in models:
            price = rates(service, model)
            if price is None:
                continue
            chat, own = cost(tokens["chat"], price), cost(tokens["own"], price)
            out.append({"id": f"{service}/{model}", "service": label, "label": next(n for m, n, *_ in known if m == model), "page": page,
                        "in": price[0], "cached": price[1], "out": price[2], "chat": round(chat, 4), "own": round(own, 4), "total": round(chat + own, 4),
                        "day": round((chat + own) / span, 4), "month": round((chat + own) / span * MONTH, 2),
                        "days": [{k: round(cost(d[k], price), 4) for k in ("chat", "own")} for d in by_day]})
    paid = sum(float(r.get("cost_usd") or 0) for r in rows if r.get("cost_kind") == "api")
    return {"read_on": READ_ON, "days": dates, "span": round(span, 1), "tokens": tokens, "paid": round(paid, 4),
            "paid_month": round(paid / span * MONTH, 2), "rows": sorted(out, key=lambda r: r["total"])}


