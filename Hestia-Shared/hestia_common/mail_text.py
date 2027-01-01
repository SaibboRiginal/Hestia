"""An email's HTML, twice: the words a person reads (``to_text``, for the models and the rules) and a page that can be drawn
without risk (``to_page``). Standard library only: the HTML of a stranger is never run, only read.

``to_page`` is the first of two walls: what it returns is shown in a frame that runs no script and under a policy that
lets nothing in (``POLICY``).
"""
from __future__ import annotations

import html as _html
import re
from html.parser import HTMLParser

_SKIP = {"script", "style", "head", "title", "template", "noscript", "svg", "object", "iframe", "select", "button"}
_BLOCK = {"p", "div", "table", "tr", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "section", "article",
          "header", "footer", "pre", "hr", "center", "address", "dl", "dt", "dd"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|mso-hide\s*:\s*all|(?:^|;)\s*(?:max-height|opacity)\s*:\s*0(?:px|em|%)?\s*(?:;|!|$)", re.I)
_INVISIBLE = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_LOOKS_HTML = re.compile(r"<\s*(?:!doctype|html|body|table|div|p|br|span|td|a|head|style)\b[^>]*>", re.I)


def looks_html(text: str) -> bool:
    return bool(_LOOKS_HTML.search(text or ""))


class _Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[tuple[str, bool]] = []       # (tag, nothing inside it is read)
        self.off = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag == "br" and not self.off:
            self.out.append("\n")
        if tag in _BLOCK and not self.off:
            self.out.append("\n")
        if tag in _VOID:
            return
        # a mail may leave these open: the next one closes the one before
        if tag == "body":
            self._close("head")
        a = dict(attrs)
        hide = tag in _SKIP or "hidden" in a or bool(_HIDDEN.search(a.get("style") or ""))
        self.stack.append((tag, hide))
        self.off += hide

    def handle_startendtag(self, tag: str, attrs) -> None:
        if not self.off and (tag == "br" or tag in _BLOCK):
            self.out.append("\n")

    def _close(self, tag: str) -> None:
        if not any(t == tag for t, _ in self.stack):
            return
        while self.stack:
            t, hide = self.stack.pop()
            self.off -= hide
            if t == tag:
                break

    def handle_endtag(self, tag: str) -> None:
        self._close(tag)
        if self.off:
            return
        if tag in ("td", "th"):
            self.out.append(" \t ")
        elif tag in _BLOCK:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.off:
            self.out.append(re.sub(r"\s+", " ", data))


def tidy(text: str) -> str:
    """Cells of a row with « | » between them, no empty cells, at most one empty line, no invisible characters."""
    text = _INVISIBLE.sub("", text or "").replace("\xa0", " ").replace("\r", "")
    lines = []
    for raw in text.split("\n"):
        cells = [re.sub(r"[ \t]+", " ", c).strip() for c in raw.split("\t")]
        lines.append(" | ".join(c for c in cells if c and c != "|"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def to_text(html: str) -> str:
    """What a person reads in this HTML."""
    p = _Words()
    try:
        p.feed(html or "")
        p.close()
    except Exception:                                   # noqa: BLE001 - broken HTML: the words without the tags
        return tidy(_html.unescape(re.sub(r"<[^>]*>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html or ""))))
    return tidy("".join(p.out))


def read(plain: str, html: str) -> str:
    """The text of a mail from its two versions: the one the person sees; the plain one when the other says nothing."""
    if looks_html(plain) and not html:                  # code sent as plain text
        plain, html = "", plain
    seen, plain = to_text(html) if html else "", tidy(plain)
    return seen if len(seen) >= 20 or not plain else plain


# ── the page ─────────────────────────────────────────────────────────────────
_DROP = {"script", "object", "embed", "applet", "iframe", "frame", "frameset", "form", "base", "link", "meta", "title", "noscript", "template", "svg",
         "math", "audio", "video", "source", "track", "dialog", "portal"}
_KEEP_INSIDE = {"form", "noscript"}                     # the tag goes, what is written in it stays
_NO_TAG = {"html", "head", "body", "input", "button", "select", "textarea", "option"}
_ATTRS = {"align", "alt", "bgcolor", "border", "cellpadding", "cellspacing", "class", "color", "cols", "colspan", "dir", "face", "height", "id",
          "lang", "role", "rowspan", "size", "span", "start", "style", "title", "type", "valign", "width"}
_IMG_DATA = re.compile(r"^data:image/(?:png|jpe?g|gif|webp);base64,[a-z0-9+/=\s]+$", re.I)
_CSS_URL = re.compile(r"url\s*\(\s*(?:\"[^\"]*\"|'[^']*'|[^)]*)\)", re.I)
_CSS_BAD = re.compile(r"@import[^;]*;?|expression\s*\(|-moz-binding|behavior\s*:|position\s*:\s*(?:fixed|sticky)", re.I)
REMOTE = re.compile(r"^(?:https?:)?//", re.I)


def policy(pictures: bool) -> str:
    return ("default-src 'none'; style-src 'unsafe-inline'; font-src data:; form-action 'none'; base-uri 'none'; frame-src 'none'; img-src data:"
            + (" https:" if pictures else ""))


def _css(text: str, pictures: bool) -> str:
    """Styles without anything that reaches outside. CSS escapes hide words (``u\\72l(``): a style that uses them goes."""
    if re.search(r"\\[0-9a-f]", text or "", re.I):
        text = re.sub(r"[^;{}]*\\[0-9a-f][^;{}]*;?", "", text, flags=re.I)
    text = _CSS_BAD.sub("", re.sub(r"/\*.*?\*/", "", text or "", flags=re.S)).replace("</", "")
    return text if pictures else _CSS_URL.sub("none", text)


class _Page(HTMLParser):
    def __init__(self, pictures: bool, inline: dict[str, str]) -> None:
        super().__init__(convert_charrefs=True)
        self.pictures, self.inline = pictures, inline
        self.out: list[str] = []
        self.blocked = 0                                # remote pictures left out
        self.drop: list[str] = []
        self.style: list[str] | None = None
        self.background = ""
        self.leads = ""                                 # the site the open link really leads to

    def handle_starttag(self, tag: str, attrs, closed: bool = False) -> None:
        if self.drop:
            if tag == self.drop[-1] and tag not in _VOID:
                self.drop.append(tag)
            return
        if tag == "style":
            self.style = []
            return
        if tag in _DROP:
            if tag not in _KEEP_INSIDE and tag not in _VOID and not closed:
                self.drop.append(tag)
            return
        a = {k: v or "" for k, v in attrs}
        if tag == "body":
            self.background = a.get("bgcolor", "") if re.fullmatch(r"#?[\w]{3,20}", a.get("bgcolor", "")) else ""
        if tag in _NO_TAG:
            return
        keep = []
        for k, v in a.items():
            if k == "style":
                v = _css(v, self.pictures)
            elif k == "background" and self.pictures and REMOTE.match(v.strip()):
                pass
            elif k not in _ATTRS:
                continue
            keep.append(f'{k}="{_html.escape(v, quote=True)}"')
        if tag == "img":
            # a picture of one dot only tells the sender that the mail was opened: never, not even when pictures are on
            dot = any(re.fullmatch(r"[0-2](?:px)?", a.get(k, "").strip()) for k in ("width", "height"))
            src = None if dot else self._picture(a.get("src", "").strip())
            if src is None:
                return
            keep.append(f'src="{_html.escape(src, quote=True)}"' if src else 'data-off="1"')
        if tag in ("a", "area"):
            href = a.get("href", "").strip()
            self.leads = _site(href) if tag == "a" else ""
            if re.match(r"^(?:https?://|mailto:|tel:)", href, re.I):
                keep.append(f'href="{_html.escape(href, quote=True)}" target="_blank" rel="noopener noreferrer"')
        self.out.append(f"<{tag}{' ' if keep else ''}{' '.join(keep)}>")

    def _picture(self, src: str) -> str | None:
        """Address to draw; ``""`` = a remote one left out; ``None`` = nothing worth a place (a tracking dot, an unknown one)."""
        if src.lower().startswith("cid:"):
            return self.inline.get(src[4:].strip("<>")) or None
        if _IMG_DATA.match(src):
            return src
        if REMOTE.match(src):
            if self.pictures:
                return re.sub(r"^(?:https?:)?//", "https://", src, flags=re.I)        # never in the clear
            self.blocked += 1
            return ""
        return None

    def handle_startendtag(self, tag: str, attrs) -> None:
        self.handle_starttag(tag, attrs, closed=True)

    def handle_endtag(self, tag: str) -> None:
        if self.drop:
            if tag == self.drop[-1]:
                self.drop.pop()
            return
        if tag == "style" and self.style is not None:
            css = _css("".join(self.style), self.pictures)
            self.out.append(f"<style>{css.replace('<', '')}</style>")
            self.style = None
            return
        if tag == "a":
            self.leads = ""
        if tag not in _DROP and tag not in _NO_TAG and tag not in _VOID:
            self.out.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self.style is not None:
            self.style.append(data)
        elif not self.drop:
            self.out.append(_html.escape(data, quote=False))
            said = _site(data.strip()) if self.leads else ""
            if said and said != self.leads:            # it shows one address and opens another
                self.out.append(f' <b style="background:#ffe3dc;color:#8f2410;padding:0 6px;border-radius:6px">→ {_html.escape(self.leads)}</b>')


def _site(address: str) -> str:
    """«https://www.shop.example/x» → «shop.example» (the last two names; three under «co.uk» and the like). Nothing for other text."""
    m = re.match(r"^(?:https?://|www\.)([a-z0-9.-]+\.[a-z]{2,})(?:[:/?#]\S*)?$", address or "", re.I)
    names = m[1].lower().split(".") if m else []
    return ".".join(names[-3 if len(names) > 2 and len(names[-1]) == 2 and len(names[-2]) <= 3 else -2:])


_BASE = ("html{color-scheme:light;background:#fff}body{margin:0;padding:16px;font:15px/1.55 system-ui,sans-serif;color:#1d2329;overflow-wrap:anywhere}"
         "img{max-width:100%;height:auto}img[data-off]{visibility:hidden}a{color:#0b66c3}blockquote{margin:12px 0 0;padding-left:12px;border-left:3px solid #d5dbe1;color:#56616c}"
         "pre{white-space:pre-wrap}")


def to_page(html: str, pictures: bool = False, inline: dict[str, str] | None = None) -> tuple[str, int]:
    """``(document, remote pictures left out)``. ``inline`` = pictures that came with the mail (content id → data address)."""
    p = _Page(pictures, inline or {})
    p.feed(html or "")
    p.close()
    ground = f' bgcolor="{p.background}"' if p.background else ""
    return (f'<!DOCTYPE html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{policy(pictures)}">'
            f'<meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width"><style>{_BASE}</style></head>'
            f'<body{ground}>{"".join(p.out)}</body></html>'), p.blocked
