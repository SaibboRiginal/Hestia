"""Model capability detection for Oracle's analyst agents.

Single responsibility: determine what media types a given LLM model can
process natively, based on model name prefixes.

Prefixes are central settings (``oracle.documents.vision_models`` /
``oracle.documents.audio_models``), read at every check: add a new capable model
family in Settings → Oracle → Documents.
"""


def _prefixes(which: str) -> tuple[str, ...]:
    from core.services import oracle_settings  # lazy: settings import the provider registry
    key = oracle_settings.VISION_MODELS if which == "vision" else oracle_settings.AUDIO_MODELS
    return tuple(oracle_settings.get_list(key, lower=True))


def _matches(model_name: str, which: str) -> bool:
    name = (model_name or "").lower().replace("_", "-")
    names = {name, name.rsplit("/", 1)[-1]}       # «openai/gpt-4o»: aggregators put the maker in front
    prefixes = [p.lower().replace("_", "-") for p in _prefixes(which) if p]
    return any(n.startswith(p) for n in names for p in prefixes)


def model_supports_vision(model_name: str) -> bool:
    """Return True if *model_name* is known to support image/PDF vision input."""
    return _matches(model_name, "vision")


def model_supports_audio(model_name: str) -> bool:
    """Return True if *model_name* supports raw audio input natively."""
    return _matches(model_name, "audio")
