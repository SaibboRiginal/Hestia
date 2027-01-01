"""The name of a shop, as a person says it and as two writings of it are compared (expenses, mails about a purchase)."""
from __future__ import annotations

import re
import unicodedata

from hestia_common.i18n import word_regex


def unaccented(text: str | None) -> str:
    """Lowercase without accents, in every alphabet (dropping what is not ASCII left other scripts empty)."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(text or "")) if not unicodedata.combining(ch)).lower()


# what a company is called in the register: not part of the name a person says
_COMPANY = re.compile(r"(?<!\w)(?:s\.?\s?r\.?\s?l\.?(?:\s?s\.?)?|s\.?\s?p\.?\s?a\.?|s\.?\s?a\.?\s?s\.?|s\.?n\.?c\.?|s\.?c\.?a\.?|s\.?a\.?\s?r\.?l\.?"
                      r"|ltd|inc|llc|corp|gmbh(?:\s*&\s*co\.?(?:\s*kg)?)?|ag|se|sa|sas|b\.?\s?v\.?|n\.?v\.?|plc|oy|ab)\.?(?!\w)", re.I)


def shop_name(text: str | None) -> str:
    """The name of a shop as a person writes it: without the words of the sentence around it, the card's prefix and the company form;
    shouted names in small letters."""
    t = re.sub(r"\s+", " ", str(text or "")).strip(" .,:;|\"'…*-")
    t = re.sub(r"^(?:paypal\s*\*|pp\*|sumup\s*\*)\s*", "", t, flags=re.I)
    t = word_regex(r"^(?:{0})\s+", "plutus.merchant_lead").sub("", t)
    short = _COMPANY.sub("", t)
    short = re.sub(r"\s{2,}", " ", short).strip(" .,:;|\"'…*-&")
    t = short if len(short) >= 2 else t
    letters = [c for c in t if c.isalpha()]
    if len(letters) > 4 and all(c.isupper() for c in letters):
        t = " ".join(w if len(w) < 4 and i == 0 else w.lower() if len(w) < 4 else w.capitalize() for i, w in enumerate(t.split(" ")))
    return t[:80].strip()


def same_shop(a: str | None, b: str | None) -> bool:
    """«Zalando SE» and «Zalando Payments GmbH», «DECIEM Netherlands B…» and «Deciem»: the same one."""
    x, y = (re.findall(r"[^\W_]+", norm_merchant(shop_name(v))) for v in (a, b))
    if not x or not y:
        return False
    return x == y or x[0] == y[0] and len(x[0]) >= 4 or "".join(x) == "".join(y)


def norm_merchant(text: str | None) -> str:
    """Comparable merchant name: lowercase, no accents, no PayPal/card prefixes or trailing codes."""
    t = unaccented(text)
    t = re.sub(r"^(paypal\s*\*|pp\*|sumup\s*\*|sq\s*\*|zettle_\*)", "", t.strip())
    t = word_regex(r"^(?:{0})", "plutus.merchant_prefix").sub("", t)
    t = _COMPANY.sub("", t)
    t = re.sub(r"[#*]\s*\w*\d\w*", "", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip(" .-,")
