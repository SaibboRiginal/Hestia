"""What kind of file is this, and can the assistant read it (one answer for chat, documents page and Telegram).

Browsers and phones declare odd types: a ``.md`` arrives without one, a CSV from Windows as an Excel sheet, a voice
memo as ``audio/x-m4a``. ``mime_of`` trusts the file's extension where the declared type says too little."""
from __future__ import annotations

_OFFICE = "application/vnd.openxmlformats-officedocument."
_ODF = "application/vnd.oasis.opendocument."
_BY_EXTENSION = {
    "pdf": "application/pdf", "json": "application/json", "xml": "application/xml",
    "yaml": "application/yaml", "yml": "application/yaml",
    "docx": _OFFICE + "wordprocessingml.document", "doc": "application/msword",
    "xlsx": _OFFICE + "spreadsheetml.sheet", "xls": "application/vnd.ms-excel",
    "pptx": _OFFICE + "presentationml.presentation",
    "odt": _ODF + "text", "ods": _ODF + "spreadsheet", "odp": _ODF + "presentation",
    "csv": "text/csv", "tsv": "text/tab-separated-values", "md": "text/markdown", "markdown": "text/markdown",
    "html": "text/html", "htm": "text/html",
    **{e: "text/plain" for e in ("txt", "log", "ini", "cfg", "conf", "toml", "sql", "py", "js", "ts", "tsx", "jsx",
                                 "css", "scss", "cs", "java", "c", "h", "cpp", "go", "rs", "sh", "bat", "ps1", "rb",
                                 "php", "kt", "swift", "tex", "srt", "vtt", "ics", "vcf", "eml")},
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif",
    "heic": "image/heic", "heif": "image/heif", "bmp": "image/bmp", "tif": "image/tiff", "tiff": "image/tiff",
    "svg": "image/svg+xml",
    "mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg", "opus": "audio/ogg", "oga": "audio/ogg",
    "flac": "audio/flac", "aac": "audio/aac", "m4a": "audio/mp4",
    "mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "webm": "video/webm", "avi": "video/x-msvideo",
    "mpeg": "video/mpeg", "mpg": "video/mpeg", "mkv": "video/x-matroska",
}
_READ = {m for m in _BY_EXTENSION.values() if m.startswith("application/")} | {"application/x-yaml"}
_PREFIXES = ("image/", "audio/", "video/", "text/")


def readable(mime: str) -> bool:
    """The assistant can do something with a file of this type."""
    return mime.startswith(_PREFIXES) or mime in _READ


def mime_of(name: str | None, declared: str | None) -> str:
    """The type to treat the file as: the declared one, or the one of its extension when that says more."""
    mime = str(declared or "").split(";")[0].strip().lower()
    stem, dot, ext = str(name or "").strip().rpartition(".")
    by_name = _BY_EXTENSION.get(ext.lower(), "") if dot and stem else ""
    # Windows calls a CSV an Excel sheet and a TypeScript file a video.
    odd = by_name.startswith("text/") and (mime == "application/vnd.ms-excel" or mime.startswith("video/"))
    if by_name and (odd or not readable(mime)):
        return by_name
    return mime or "application/octet-stream"
