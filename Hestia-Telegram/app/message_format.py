import re
from html import escape as html_escape
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlparse
from hestia_common.i18n import t as tr  # fixed texts in the owner's language


_ALLOWED_TELEGRAM_HTML_TAGS = {"b", "i", "u", "s", "code", "pre", "a", "br", "blockquote"}
_TELEGRAM_HTML_TAG_ALIASES = {
    "strong": "b",
    "em": "i",
    "ins": "u",
    "strike": "s",
    "del": "s",
}


class _TelegramHTMLSanitizer(HTMLParser):
    """Normalize lightweight HTML to Telegram-compatible tags and nesting."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._stack: list[str] = []

    def _normalize_tag(self, tag: str) -> str:
        normalized = str(tag or "").strip().lower()
        return _TELEGRAM_HTML_TAG_ALIASES.get(normalized, normalized)

    def _push_start_tag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = ""
            for key, value in attrs:
                if str(key or "").strip().lower() != "href":
                    continue
                candidate = str(value or "").strip()
                if candidate.startswith("http://") or candidate.startswith("https://"):
                    href = candidate
                    break
            if not href:
                return
            self._parts.append(f'<a href="{html_escape(href, quote=True)}">')
            self._stack.append("a")
            return

        if tag == "br":
            self._parts.append("\n")          # Telegram has no <br>: with one in it the whole message is refused
            return

        self._parts.append(f"<{tag}>")
        self._stack.append(tag)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized = self._normalize_tag(tag)
        if normalized not in _ALLOWED_TELEGRAM_HTML_TAGS:
            return
        self._push_start_tag(normalized, attrs)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized = self._normalize_tag(tag)
        if normalized == "br":
            self._parts.append("\n")          # Telegram has no <br>: with one in it the whole message is refused
            return
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        normalized = self._normalize_tag(tag)
        if normalized not in _ALLOWED_TELEGRAM_HTML_TAGS or normalized == "br":
            return
        if normalized not in self._stack:
            return

        # Close any nested tags first so the final output has valid nesting.
        while self._stack:
            top = self._stack.pop()
            self._parts.append(f"</{top}>")
            if top == normalized:
                break

    def handle_data(self, data: str) -> None:
        self._parts.append(html_escape(data or "", quote=False))

    def close_and_render(self) -> str:
        self.close()
        while self._stack:
            self._parts.append(f"</{self._stack.pop()}>")
        return "".join(self._parts)


# "•item" is a bullet even without a space (prompts ask for • directly); "-"/"*"
# need a space, otherwise "**Note**" or "-5°C" were split off and reordered.
_BULLET_RE = r"^(?:[-*]\s+|•\s*)"


def normalize_telegram_html(text: str) -> str:
    """Return HTML that is safe for Telegram parse_mode=HTML."""
    raw = str(text or "")
    if not raw.strip():
        return ""

    sanitizer = _TelegramHTMLSanitizer()
    try:
        sanitizer.feed(raw)
        return sanitizer.close_and_render().strip()
    except Exception:
        # Safety net: minimal alias normalization if parser unexpectedly fails.
        fallback = raw.replace("<strong>", "<b>").replace("</strong>", "</b>")
        fallback = fallback.replace("<em>", "<i>").replace("</em>", "</i>")
        return fallback.strip()


def html_to_plain_text(text: str) -> str:
    """Convert HTML-ish content to plain text fallback for resilient delivery."""
    raw = str(text or "")
    if not raw.strip():
        return ""
    normalized = re.sub(r"<br\s*/?>", "\n", raw, flags=re.IGNORECASE)
    normalized = re.sub(r"</(p|div|li)>", "\n",
                        normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"<[^>]+>", "", normalized)
    normalized = unescape(normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def prettify_link_label(label: str, url: str) -> str:
    clean_label = (label or "").strip()
    if clean_label and len(clean_label) <= 80 and not clean_label.startswith("http"):
        return clean_label

    try:
        parsed = urlparse(url)
        domain = parsed.netloc.replace("www.", "").strip() or "link"
        path_parts = [part for part in parsed.path.split("/") if part]
        if path_parts:
            return f"{domain} / {' / '.join(path_parts[:2])}"
        return domain
    except Exception:
        return tr("Open link")


def sanitize_telegram_html(text: str) -> str:
    """Strip or fix common LLM HTML mistakes that Telegram rejects.

    Telegram only supports: <b>, <i>, <u>, <s>, <code>, <pre>, <a href=\"...\">.
    Everything else (style attrs, self-closing tags, <br/>, <div>, etc.) is stripped.
    """
    # Remove inline style attributes (Telegram ignores them and they break parsing)
    text = re.sub(r'(?<!\s)\s*style\s*=\s*"[^"]*"', '', text)
    text = re.sub(r"(?<!\s)\s*style\s*=\s*'[^']*'", '', text)
    # Fix self-closing tags: <b/> → remove, <i/> → remove, etc.
    text = re.sub(r'<(b|i|u|s|code|pre)\s*/>', '', text, flags=re.IGNORECASE)
    # <br/> and <br> are not valid in Telegram: a new line is
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
    # Remove invalid tags: <div>, <span>, <p>, <h1>-<h6>, <ul>, <ol>, <li>
    for tag in ('div', 'span', 'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li'):
        text = re.sub(rf'<{tag}\b[^>]*>', '• ' if tag == 'li' else '', text, flags=re.IGNORECASE)
        text = re.sub(rf'</{tag}>', '' if tag == 'span' else '\n', text, flags=re.IGNORECASE)
    return re.sub(r'\n{3,}', '\n\n', text)


# *italics*, never the multiplications of «5 * 3 * 2»
_ITALIC_STAR = r'(?<!\*)\*(?![\*\s])(.*?)(?<![\*\s])\*(?!\*)'


def format_for_telegram(text: str) -> str:
    def convert_markdown_link(match: re.Match) -> str:
        label = match.group(1)
        url = match.group(2).split()[0].replace('"', "&quot;")     # [text](address "title"): only the address
        aside.append(f'<a href="{url}">')                           # a * or _ of the address is not italics
        return f"\x00{len(aside) - 1}\x00{prettify_link_label(label, url)}</a>"

    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    # Code stays as written: put aside, so that a * inside it is not taken for italics.
    aside: list[str] = []

    def keep(tag: str):
        def put(match: re.Match) -> str:
            aside.append(f"<{tag}>{match.group(1)}</{tag}>")
            return f"\x00{len(aside) - 1}\x00"
        return put

    text = re.sub(r'```(.*?)```', keep("pre"), text, flags=re.DOTALL)
    text = re.sub(r'`([^`\n]+)`', keep("code"), text)
    # Bullets first: the * that opens a line is not the start of an italic.
    text = re.sub(r'^[*\-]\s+', '• ', text, flags=re.MULTILINE)
    text = re.sub(r'\[([^\[\]]+)\]\((https?://[^\)]+)\)',
                  convert_markdown_link, text)
    text = re.sub(r'^#+\s+(.*)', r'<b>\1</b>', text, flags=re.MULTILINE)
    text = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', text)
    text = re.sub(_ITALIC_STAR, r'<i>\1</i>', text)
    return re.sub(r'\x00(\d+)\x00', lambda m: aside[int(m.group(1))], text)


_TAG = re.compile(r"<(/?)([a-zA-Z][a-zA-Z-]*)[^<>]*>")


def balanced(parts: list[str]) -> list[str]:
    """Pieces of one HTML text, each a message of its own: what a piece leaves open is closed at its end and opened
    again in the next (Telegram refuses a message with an open tag)."""
    out: list[str] = []
    still_open: list[tuple[str, str]] = []
    for part in parts:
        text = "".join(tag for _, tag in still_open) + part
        for match in _TAG.finditer(part):
            name = match.group(2).lower()
            if not match.group(1):
                if name != "br" and not match.group(0).endswith("/>"):
                    still_open.append((name, match.group(0)))
            elif any(n == name for n, _ in still_open):
                while still_open.pop()[0] != name:
                    pass
        out.append(text + "".join(f"</{name}>" for name, _ in reversed(still_open)))
    return out


def split_long_message(text: str, max_length: int = 4000) -> list[str]:
    """At line ends when there are some, else at ``max_length``, never inside a tag or an entity."""
    if len(text) <= max_length:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_length:
        split_point = remaining.rfind("\n", 1, max_length)
        if split_point <= 0 or not remaining[:split_point].strip():
            split_point = max_length
            tag, entity = remaining.rfind("<", 0, split_point), remaining.rfind("&", 0, split_point)
            if tag > remaining.rfind(">", 0, split_point) and 0 < tag and split_point - tag < 1000:
                split_point = tag
            elif 0 < entity and split_point - entity < 10 and ";" not in remaining[entity:split_point]:
                split_point = entity
        chunks.append(remaining[:split_point])
        remaining = remaining[split_point:].lstrip("\n")
    if remaining.strip():
        chunks.append(remaining)
    return balanced([c for c in chunks if c.strip()])


def _split_html_link_bullets(html_text: str) -> list[str]:
    """Split HTML content so that each block containing a link becomes its own message.

    Handles both:
    - Bullet lists where each bullet has a link (one message per bullet-link)
    - Block-separated content (double newline) where blocks contain links
    """
    text = normalize_telegram_html(str(html_text or "")).strip()
    if not text:
        return []

    def has_link(segment: str) -> bool:
        return bool(re.search(r"<a\s+href=", segment, flags=re.IGNORECASE))

    # Split into blocks by double newline (property cards, paragraphs)
    blocks = re.split(r"\n\s*\n", text)

    # If there are multiple blocks and at least one has a link, split per block
    link_blocks = [b for b in blocks if has_link(b.strip())]
    if len(blocks) > 1 and link_blocks:
        messages: list[str] = []
        for block in blocks:
            stripped = block.strip()
            if not stripped:
                continue
            messages.extend(split_long_message(stripped))
        return balanced([m for m in messages if m.strip()])

    # Fallback: check for bullet-per-line splitting
    # Check for bullet lists - split each bullet into its own message
    lines = [line.rstrip() for line in text.splitlines()]

    def is_bullet_line(line: str) -> bool:
        stripped = line.strip()
        stripped_lower = stripped.lower()
        # Check for various bullet indicators
        return bool(
            stripped.startswith(("•", "- ", "* ", "*", "-"))
            or stripped_lower.startswith(("<li", "&bull;"))
            or stripped.startswith("•")
        )

    bullet_lines = [line for line in lines if is_bullet_line(line)]

    # Only a list of links (listings, results) becomes one message per bullet; a plain list (a summary, a card)
    # stays ONE message, otherwise every line arrives as its own bubble.
    if bullet_lines and any(has_link(line) for line in bullet_lines):
        messages = []
        intro_lines = [line for line in lines if line not in bullet_lines and line.strip()]
        intro_text = "\n".join(intro_lines).strip()
        if intro_text:
            messages.extend(split_long_message(intro_text))
        for bullet_line in bullet_lines:
            rendered = bullet_line.strip()
            if rendered:
                messages.extend(split_long_message(rendered))
        return [m for m in messages if m.strip()]
    
    return split_long_message(text)
def render_answer_html(raw: str) -> str:
    """One Telegram-safe HTML string for an assistant answer (HTML or Markdown input).

    Unlike build_chat_messages it does NOT split paragraphs/bullets into separate
    messages (Claude-like single reply); size splitting is done by the caller.
    """
    text = (raw or "").strip()
    if not text:
        return ""
    if re.search(r'<(?:b|i|u|s|code|pre|br|blockquote)[\s/>]|<a[\s>]', text, re.IGNORECASE):
        return normalize_telegram_html(_convert_markdown_in_html(text))
    return format_for_telegram(text)


def build_chat_messages(raw_markdown: str) -> list[str]:
    text = (raw_markdown or "").strip()
    if not text:
        return []

    # If the LLM already output HTML, use the HTML-aware splitter.
    # Also convert any leaked markdown (*italic*, **bold**, _italic_)
    # that may be mixed with HTML tags — the LLM doesn't always follow
    # the "no mixed formats" rule.
    if re.search(r'<(?:b|i|code|pre|br)[\s/>]|<a[\s>]', text, re.IGNORECASE):
        text = _convert_markdown_in_html(text)
        parts = _split_html_link_bullets(text)
        return parts if parts else split_long_message(text)

    # Legacy Markdown path (kept for backward compatibility / fallback models).
    # Protect code fence blocks from being split at paragraph (\n\n) boundaries.
    # Replace them with null-byte placeholders, split, then restore.
    _fence_re = re.compile(r'```.*?```', re.DOTALL)
    _fences: dict[str, str] = {}

    def _protect(m: re.Match) -> str:
        key = f"\x00FENCE{len(_fences)}\x00"
        _fences[key] = m.group(0)
        return key

    text_safe = _fence_re.sub(_protect, text)

    link_pattern = re.compile(r'\[([^\[\]]+)\]\((https?://[^\)]+)\)')
    paragraphs = [
        part.strip()
        for part in re.split(r'\n\s*\n+', text_safe)
        if part and part.strip()
    ]

    messages: list[str] = []
    for paragraph in paragraphs:
        # Restore any fences in this paragraph before processing
        for key, fence in _fences.items():
            paragraph = paragraph.replace(key, fence)

        links = link_pattern.findall(paragraph)
        if not links:
            # A plain list stays in its message (one bubble per line only for lists of links).
            rendered = format_for_telegram(paragraph).strip()
            if rendered:
                messages.extend(split_long_message(rendered))
            continue

        lines = [line.strip()
                 for line in paragraph.splitlines() if line.strip()]
        bullet_lines = [line for line in lines if re.match(_BULLET_RE, line)]
        bullet_lines_with_links = [
            line for line in bullet_lines if link_pattern.search(line)
        ]

        if bullet_lines_with_links:
            intro_lines = [
                line for line in lines if line not in bullet_lines
            ]
            if intro_lines:
                intro_rendered = format_for_telegram(
                    "\n".join(intro_lines)).strip()
                if intro_rendered:
                    messages.extend(split_long_message(intro_rendered))

            # Process all bullet lines in original order to preserve sequence
            current_non_link_group: list[str] = []
            for bullet_line in bullet_lines:
                if bullet_line in bullet_lines_with_links:
                    # Flush any accumulated non-link bullets before this link bullet
                    if current_non_link_group:
                        rendered_non_link = format_for_telegram(
                            "\n".join(current_non_link_group)).strip()
                        if rendered_non_link:
                            messages.extend(
                                split_long_message(rendered_non_link))
                        current_non_link_group = []
                    rendered_bullet = format_for_telegram(bullet_line).strip()
                    if rendered_bullet:
                        messages.extend(split_long_message(rendered_bullet))
                else:
                    current_non_link_group.append(bullet_line)
            # Flush non-link bullets individually
            for non_link_bullet in current_non_link_group:
                rendered = format_for_telegram(non_link_bullet).strip()
                if rendered:
                    messages.extend(split_long_message(rendered))
            current_non_link_group.clear()
            continue

        paragraph_without_links = link_pattern.sub(
            lambda match: prettify_link_label(match.group(1), match.group(2)),
            paragraph,
        ).strip()
        if paragraph_without_links:
            rendered = format_for_telegram(paragraph_without_links).strip()
            if rendered:
                messages.extend(split_long_message(rendered))

        seen_urls = set()
        for label, url in links:
            normalized_url = str(url).strip()
            if not normalized_url or normalized_url in seen_urls:
                continue
            seen_urls.add(normalized_url)
            pretty_label = prettify_link_label(label, normalized_url)
            messages.append(f'• <a href="{normalized_url}">{pretty_label}</a>')

    return messages


def _convert_markdown_in_html(text: str) -> str:
    """Convert Markdown patterns inside HTML text WITHOUT escaping existing HTML tags.

    format_for_telegram() calls replace('<', '&lt;') which destroys valid
    <a href>, <b>, <i> tags. This function only applies markdown-to-HTML
    conversions while preserving existing HTML markup.
    """
    # Code and tags stay as they are: a _ or * in a link's address or in code is not formatting.
    aside: list[str] = []

    def keep(match: re.Match) -> str:
        aside.append(match.group(0))
        return f"\x00{len(aside) - 1}\x00"

    text = re.sub(r'<(pre|code)\b[^<>]*>.*?</\1>', keep, text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r'</?[a-zA-Z][^<>]*>', keep, text)
    # Line-start - or * bullets first: that * is not the start of an italic.
    text = re.sub(r'^[ \t]*[-*][ \t]+', '• ', text, flags=re.MULTILINE)
    # Convert **bold** to <b>bold</b> (before single-* to avoid conflict)
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    # Convert _italic_ to <i>italic</i>
    text = re.sub(r'(?<!\w)_(?![_\s])(.+?)(?<![_\s])_(?!\w)', r'<i>\1</i>', text)
    # Convert *italic* to <i>italic</i> (single *, not at line start, not inside **)
    text = re.sub(_ITALIC_STAR, r'<i>\1</i>', text)
    return re.sub(r'\x00(\d+)\x00', lambda m: aside[int(m.group(1))], text)


def build_delivery_messages(raw_text: str, parse_mode: str = "HTML") -> tuple[list[str], str | None]:
    """Build Telegram-ready messages and normalized parse mode for all outbound flows."""
    text = str(raw_text or "").strip()
    if not text:
        return [], None

    mode = str(parse_mode or "").strip().lower()

    if mode == "markdown":
        messages = build_chat_messages(text)
        if messages:
            return messages, "HTML"
        return [format_for_telegram(text)], "HTML"

    if mode == "html":
        # Sanitize invalid HTML (LLM mistakes like <b/>, style="", <br/>)
        text = sanitize_telegram_html(text)
        # Always convert leaked markdown in HTML text — the LLM often mixes
        # *italic*, **bold**, _italic_ with HTML tags despite the contract.
        # _convert_markdown_in_html is safe: it never escapes existing HTML.
        text = _convert_markdown_in_html(text)
        return _split_html_link_bullets(text), "HTML"

    return split_long_message(text), None


def strip_markdown(text: str) -> str:
    text = text.replace("**", "").replace("*", "•")
    text = re.sub(r'^#+\s+', '', text, flags=re.MULTILINE)
    text = text.replace("`", "")
    return text
