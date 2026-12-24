"""Bank statements (Hype monthly PDF and similar) → preview → commit → undo.

Hype sends no summary by email; its app exports the movement list as PDF. Plutus reads the text (``pypdf``, no model),
finds the movement rows with a layout-tolerant parser (a date, a description, an amount), and asks Oracle only when no
row is recognised. Every row gets a stable ``external_ref`` (re-uploading the same PDF adds nothing). The user sees a
preview (new / already there / linked to a PayPal payment) and confirms; an import can be undone.
No real statements in the repo: tests use synthetic text and a generated PDF.
"""
from __future__ import annotations

import base64
import hashlib
import io
import logging
import re
from collections import Counter
from datetime import date

from . import catalog
from .service import Invalid, NotFound, Plutus, _d, _id, _json_from
from .store import now_iso
from hestia_common.i18n import t as tr, word_regex, word_set  # owner language; owner words per language

logger = logging.getLogger("hestia_plutus.statements")

def _month_abbr(name: str) -> int | None:
    """Month number of a short or long month name in any language (``date.month_abbr.<n>``)."""
    low = name[:3].lower()
    return next((n for n in range(1, 13) if low in word_set(f"date.month_abbr.{n}")), None)


_DATE_RE = re.compile(r"^\s*(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[a-zA-Z]{3,9}\.?\s+\d{4})\b")
_AMOUNT_END_RE = re.compile(r"([-+−]? ?€? ?(?<!\d)(?<!\d[.,])(?:\d{1,3}(?:[. ]\d{3}){0,5},\d{2}|\d{1,3}(?:,\d{3}){1,5}\.\d{2}|\d+[.,]\d{2})) ?(?:€|EUR)?$")
_INCOME_WORDS = word_regex("{0}", "plutus.statement.income")
_SKIP_RE = word_regex("{0}", "plutus.statement.skip")
_BALANCE_RE = word_regex(r"\b(?:{0})\b", "plutus.statement.balance")


def _date(text: str) -> date | None:
    text = text.strip()
    m = re.match(r"(\d{1,2})\s+([a-zA-Z]{3,9})\.?\s+(\d{4})", text)
    if m:
        month = _month_abbr(m.group(2))
        try:
            return date(int(m.group(3)), month, int(m.group(1))) if month else None
        except ValueError:
            return None
    return _d(text)


def pdf_text(data: bytes) -> str:
    """Text of every page (pypdf). Raises Invalid for something that is not a readable PDF."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:
        raise Invalid(tr("PDF not readable: {0}", exc)) from exc


def _signed(amount: str) -> bool:
    return amount.strip()[:1] in ("-", "+", "−")


def _drop_balance(rows: list[dict], header: bool, opening: float | None, closing: float | None) -> None:
    """Rows that end with two numbers: when the last one is the balance, the movement is the number before it. Proof is
    the sum (previous balance + movement = this balance), or the title of the column when every row has the two numbers.
    The sum also says whether money came or went, where the bank writes no sign."""
    pairs = [r.pop("_pair", None) for r in rows]
    balances = [r["amount"] if p else None for r, p in zip(rows, pairs)]

    def moved(i: int, step: int) -> float | None:
        """What the balance changed by with row ``i`` (rows go forward in time, ``step`` -1, or backward, ``step`` 1),
        only when it is that row's amount."""
        j = i + step
        other = balances[j] if 0 <= j < len(rows) else opening if j < 0 else closing
        if not pairs[i] or other is None:
            return None
        change = round(balances[i] - other, 2)
        return change if abs(abs(change) - abs(pairs[i]["amount"])) < 0.005 else None

    proofs = {step: sum(moved(i, step) is not None for i in range(len(rows))) for step in (-1, 1)}
    if not any(proofs.values()) and not (header and rows and all(pairs)):
        return
    step = max(proofs, key=lambda s: proofs[s])
    for i, (r, p) in enumerate(zip(rows, pairs)):
        if not p:
            continue
        change = moved(i, step) if p["sign_guessed"] else None
        r.update(p, **({"amount": change, "sign_guessed": False} if change is not None else {}))


def parse_rows(text: str) -> list[dict]:
    """Movement rows ``{date, description, amount, sign_guessed}`` from statement text. A line with a date at the
    start and an amount at the end is a row; lines in between continue the previous description. Some banks write the
    balance after every movement («12/10 Supermarket -25,40 1.230,15»): that last column is not the amount."""
    rows: list[dict] = []
    header = False                            # a line without numbers that names the balance: the title of its column
    opening: float | None = None              # balances written before the first row and after the last one
    closing: float | None = None
    for raw in (text or "").splitlines():
        line = " ".join(raw.split())          # single spaces: the patterns stay simple and fast
        if not line:
            continue
        am = _AMOUNT_END_RE.search(line)
        if _BALANCE_RE.search(line):
            header = header or not any(ch.isdigit() for ch in line)
            if am and not rows:
                opening = catalog.parse_amount(am.group(1))
            elif am:
                closing = catalog.parse_amount(am.group(1))
        if _SKIP_RE.search(line):
            continue
        dm = _DATE_RE.match(line)
        if dm and am:
            when = _date(dm.group(1))
            amount = catalog.parse_amount(am.group(1))
            if not when or amount is None:
                continue
            middle = line[dm.end():am.start()].strip()
            # a second date (value date) right after the first one is not part of the description
            middle = _DATE_RE.sub("", middle, count=1).strip(" -|·")
            rows.append({"date": when.isoformat(), "description": middle[:200],
                         "amount": amount, "sign_guessed": not _signed(am.group(1))})
            before = _AMOUNT_END_RE.search(middle)
            value = catalog.parse_amount(before.group(1)) if before else None
            if value:
                rows[-1]["_pair"] = {"description": middle[:before.start()].strip(" -|·")[:200], "amount": value,
                                     "sign_guessed": not _signed(before.group(1))}
        elif rows and not dm and len(line) < 120 and not _AMOUNT_END_RE.search(line):
            for r in filter(None, (rows[-1], rows[-1].get("_pair"))):
                r["description"] = f"{r['description']} {line}".strip()[:200]
    _drop_balance(rows, header, opening, closing)
    rows = [r for r in rows if r["amount"]]
    for r in rows:
        if r["sign_guessed"]:
            r["amount"] = abs(r["amount"]) if _INCOME_WORDS.search(r["description"]) else -abs(r["amount"])
    return rows


def merchant_of(description: str) -> str:
    """Readable merchant from a bank line («CARD PAYMENT TESCO LONDON 12/10» → «Tesco London»)."""
    d = word_regex(r"^(?:{0})\s+(?:{1})?\s*", "plutus.statement.payment_prefix",
                   "plutus.statement.payment_channel").sub("", description.strip())
    d = word_regex(r"\b(?:{0})\s*\*+\s*\d+|\b\d{{2}}[/.]\d{{2}}(?:[/.]\d{{2,4}})?\b|\b(?:{1})\s+\d{{1,2}}[:.]\d{{2}}\b",
                   "plutus.statement.card", "plutus.statement.time_word").sub("", d)
    d = re.sub(r"\s{2,}", " ", d).strip(" -*")
    return d.title()[:80] if d.isupper() else d[:80]


def _row_refs(account: str, rows: list[dict]) -> list[str]:
    """Stable ids: same date, amount and text twice in one statement (two coffees) stay two rows."""
    seen: Counter = Counter()
    refs = []
    for r in rows:
        base = f"{account}|{r['date']}|{r['amount']:.2f}|{catalog.slug(r['description'])[:60]}"
        seen[base] += 1
        refs.append("stmt:" + hashlib.sha256(f"{base}|{seen[base]}".encode()).hexdigest()[:20])
    return refs


class Statements:
    def __init__(self, plutus: Plutus, hub=None):
        self.p = plutus
        self.hub = hub

    def _llm_rows(self, text: str) -> list[dict]:
        if not self.p.llm:
            return []
        out: list[dict] = []
        chunk = 6000
        for i in range(0, min(len(text), 60000), chunk):
            prompt = ("Bank statement. List the transactions. ONLY JSON [{\"date\": \"YYYY-MM-DD\", "
                      "\"description\": text, \"amount\": signed number (outgoing negative)}]. No balances or totals.\n"
                      + text[i:i + chunk])
            data = _json_from(self.p.llm(prompt))
            for r in data if isinstance(data, list) else []:
                when, amount = _d(r.get("date")), catalog.parse_amount(r.get("amount"))
                if when and amount:
                    out.append({"date": when.isoformat(), "description": str(r.get("description") or "")[:200],
                                "amount": amount, "sign_guessed": False})
        return out

    # ── preview ──────────────────────────────────────────────────────────────
    def preview(self, *, data_b64: str = "", text: str = "", name: str = "", account: str = "hype",
                blob_id: str = "", source: str = "webui") -> dict:
        raw = b""
        if data_b64:
            try:
                raw = base64.b64decode(data_b64)
            except Exception as exc:
                raise Invalid(tr("invalid file: {0}", exc)) from exc
        elif blob_id:
            raw = self._blob(blob_id)
        if raw:
            if not raw[:5].startswith(b"%PDF"):
                raise Invalid(tr("the PDF of the transactions is needed (transaction list exported from the app)"))
            text = pdf_text(raw)
        if not text.strip():
            raise Invalid(tr("no text in the file (scanned PDF?)"))
        rows, how = parse_rows(text), "parser"
        if not rows:
            rows, how = self._llm_rows(text), "oracle"
        if not rows:
            raise Invalid(tr("I found no transactions in this file"))
        account = self.p.resolve_account(account or "hype")
        refs = _row_refs(account, rows)
        imported = [t for t in self.p._tx_rows() if str(t.get("external_ref") or "").startswith("stmt:")]
        existing = {t["external_ref"] for t in imported}
        # rows imported before 2026-12-23 have an id made another way: found again by what they say
        existing |= set(_row_refs(account, [t for t in imported if t.get("account") == account]))
        paypal_rows = [t for t in self.p._tx_rows() if t.get("account") == "paypal"]
        out_rows = []
        for r, ref in zip(rows, refs):
            merchant = merchant_of(r["description"])
            state = "duplicate" if ref in existing else "new"
            if state == "new" and "paypal" in r["description"].lower():
                if any(not self.p.foreign(p) and abs(abs(p["amount"]) - abs(r["amount"])) <= 0.01 and abs((_d(p["date"]) - _d(r["date"])).days) <= 3
                       for p in paypal_rows):
                    state = "link"
            out_rows.append({**r, "merchant": merchant, "external_ref": ref, "state": state,
                             "category": self.p.categorize(merchant, r["description"])})
        dates = sorted(r["date"] for r in out_rows)
        iid = _id("imp")
        if raw and self.hub is not None and not blob_id:
            blob_id = self._save_blob(raw, name)
        data = {"name": name or tr("bank statement"), "account": account, "status": "preview", "how": how,
                "source": source, "blob_id": blob_id or None, "period": [dates[0], dates[-1]],
                "rows": out_rows, "counts": dict(Counter(r["state"] for r in out_rows)), "created_at": now_iso()}
        self.p.store.upsert("import", iid, data)
        logger.info("event=plutus_statement_preview import=%s rows=%d how=%s", iid, len(out_rows), how)
        return self.view(iid)

    def view(self, iid: str) -> dict:
        imp = self.p.get("import", iid)
        rows = imp.get("rows") or []
        spent = round(-sum(r["amount"] for r in rows if r["amount"] < 0 and r["state"] == "new"), 2)
        return {**imp, "total_new_spent": spent, "currency": self.p.currency()}

    def imports(self) -> list[dict]:
        self.p.store.refresh()
        items = [{k: v for k, v in i.items() if k != "rows"} for i in self.p.store.items("import")]
        return sorted(items, key=lambda i: i.get("created_at") or "", reverse=True)

    # ── commit / undo ────────────────────────────────────────────────────────
    def commit(self, iid: str) -> dict:
        imp = self.p.get("import", iid)
        if imp.get("status") == "committed":
            return self.view(iid)
        rows = [r for r in imp.get("rows") or [] if r["state"] != "duplicate"]
        unknown = sorted({r["merchant"] for r in rows if not r.get("category")})
        guessed = self.p.guess_categories(unknown)
        added = 0
        for r in rows:
            cat = r.get("category") or guessed.get(r["merchant"])
            out = self.p.add_tx({"date": r["date"], "amount": r["amount"], "merchant": r["merchant"],
                                 "description": r["description"], "account": imp["account"], "category": cat,
                                 "external_ref": r["external_ref"], "import_id": iid,
                                 "status": "confirmed" if cat else "to_review"}, source="statement", link=False)
            added += 0 if out.get("duplicate") else 1
        linked = self.p.link_pass()
        self.p.detect_recurring()
        data = {**{k: v for k, v in imp.items() if k != "id"}, "status": "committed", "committed_at": now_iso(),
                "added": added, "linked": linked}
        self.p.store.upsert("import", iid, data)
        logger.info("event=plutus_statement_committed import=%s added=%d linked=%d", iid, added, linked)
        return self.view(iid)

    def undo(self, iid: str) -> dict:
        imp = self.p.get("import", iid)
        removed = 0
        for t in self.p._tx_rows():
            if t.get("import_id") == iid:
                self.p.delete_tx(t["id"])
                removed += 1
        self.p.store.upsert("import", iid, {**{k: v for k, v in imp.items() if k != "id"}, "status": "undone",
                                            "undone_at": now_iso(), "removed": removed})
        return {"id": iid, "status": "undone", "removed": removed}

    def covers_month(self, start: date, end: date) -> bool:
        """Is there a committed import of any bank for [start, end)? Its first and last movement can be some days inside."""
        last_days = date.fromordinal(end.toordinal() - 12).isoformat()
        first_days = date.fromordinal(start.toordinal() + 12).isoformat()
        return any(i.get("status") == "committed" and i.get("period")
                   and i["period"][1] >= last_days and i["period"][0] <= first_days for i in self.imports())

    # ── blobs (Archive) ──────────────────────────────────────────────────────
    def _save_blob(self, raw: bytes, name: str) -> str | None:
        try:
            meta = self.hub.ok("archive", "POST", "api/blobs", body={
                "owner_module": "plutus", "content_type": "application/pdf",
                "data_base64": base64.b64encode(raw).decode(), "meta": {"name": name[:120], "kind": "statement"}},
                timeout=20) or {}
            return meta.get("blob_id")
        except Exception as exc:
            logger.warning("[🔄] event=plutus_blob_save_failed error=%s fallback=no_copy", exc)
            return None

    def _blob(self, blob_id: str) -> bytes:
        if self.hub is None:
            raise NotFound(tr("archive not configured"))
        try:
            data = self.hub.ok("archive", "GET", f"api/blobs/{blob_id}/base64", timeout=20) or {}
            return base64.b64decode(data.get("data_b64") or "")
        except Exception as exc:
            raise NotFound(tr("file '{0}' not found: {1}", blob_id, exc)) from exc

