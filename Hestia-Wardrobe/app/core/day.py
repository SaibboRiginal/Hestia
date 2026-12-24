"""The wardrobe in the owner's day: its living card on the home and its step on the path
(docs/work/2026-12-24-day-in-one-tap). The three ideas of today are kept while nothing they depend on changes."""
from __future__ import annotations

import threading
from datetime import date, datetime
from typing import Any

from hestia_common import tiles
from hestia_common.day_steps import step
from hestia_common.i18n import t as tr


class WardrobeDay:
    def __init__(self, wardrobe, api: str):
        self.w = wardrobe
        self.api = api
        self._kept: tuple[Any, dict] | None = None
        self._lock = threading.Lock()

    def ideas(self) -> dict:
        """The suggestions of today with a picture each, asked again when the hour, the clothes or the marks change."""
        w = self.w
        key = (w.today().isoformat(), datetime.now(w.tz).hour, hash(str([w.store.items(k) for k in ("piece", "outfit", "wear")])))
        with self._lock:
            if not self._kept or self._kept[0] != key:
                out = w.suggest()
                outfits = {o["id"]: o for o in w.store.items("outfit")}
                pieces = {p["id"]: p for p in w.store.items("piece")}
                for i in out["items"]:
                    i["photo"] = w._outfit_cover(outfits.get(i.get("outfit_id") or "") or {"slots": i["slots"]}, pieces)
                    i["key"] = i.get("outfit_id") or "s:" + ",".join(sorted(s["piece_id"] for s in i["slots"]))
                self._kept = (key, out)
            return self._kept[1]

    def worn(self, day: date) -> dict | None:
        """What the owner said they wore that day, the last mark."""
        rows = [x for x in self.w._wears() if x["date"] == day.isoformat()]
        if not rows:
            return None
        row = max(rows, key=lambda x: str(x.get("created_at") or ""))
        outfits = {o["id"]: o for o in self.w.store.items("outfit")}
        pieces = {p["id"]: p for p in self.w._pieces_raw()}
        o = outfits.get(row.get("outfit_id") or "")
        slots = [{"slot": pieces[p]["_slot"], "piece_id": p} for p in row.get("piece_ids") or [] if p in pieces]
        return {**row, "label": self.w._wear_label(row, outfits, pieces), "outfit_name": (o or {}).get("name") or "",
                "photo": self.w._outfit_cover(o or {"slots": slots}, pieces)}

    def _picture(self, photo: str | None) -> str:
        return f"{self.api}/files/{photo}?size=medium" if photo else ""

    def tile(self) -> dict:
        on = self.worn(self.w.today())
        if on:
            return tiles.tile(on["label"], photo=self._picture(on["photo"]), done=True)
        best = next(iter(self.ideas()["items"]), None)
        if best:
            return tiles.tile(tr("My idea for today"), photo=self._picture(best["photo"]))
        return tiles.tile(tr("Add your clothes to get ideas"))

    @staticmethod
    def degrees(weather: dict | None) -> str:
        """«2-7 degrees, rain», '' without a forecast."""
        w = weather or {}
        if w.get("temp_c") is None:
            return ""
        low, high = w.get("min_c"), round(w["temp_c"])
        text = tr("{0} degrees", f"{round(low)}-{high}" if low is not None and round(low) != high and low >= 0 else high)
        return f"{text}, {tr('rain')}" if w.get("rain") else text

    def steps(self, day: date) -> list[dict]:
        on = self.worn(day)
        if on:
            return [step("wear", tr("Dressed"), detail=on["label"], icon="shirt", page="today", at=str(on.get("created_at") or ""),
                         slot="morning", rank=20, state="done",
                         undo={"method": "DELETE", "path": f"{self.api}/wears/{on['id']}", "body": {}})]
        if day != self.w.today():
            return []
        ideas = self.ideas()
        n = len(ideas["items"])
        if not n:
            return []
        degrees = self.degrees(ideas.get("weather"))
        what = tr("one idea") if n == 1 else tr("{0} ideas", n)
        return [step("wear", tr("Get dressed"), detail=tr("{0} for {1}", what, degrees) if degrees else what, icon="shirt",
                     page="today", slot="morning", rank=20)]
