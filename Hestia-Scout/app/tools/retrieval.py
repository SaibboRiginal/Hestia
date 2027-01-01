from datetime import datetime
from typing import Any, Optional

import requests

from domain.listing_key import listing_key
from domain.places import in_place
from core.archive_client import ArchiveDown
from domain.wish import has_all, has_words, money
from tools.geocoding import GeocodingService, extract_city_from_text, haversine_km
from tools.schemas import ModuleToolQueryRequest, RealEstateSearchRequest
from hestia_common.i18n import t as tr, words  # fixed texts in the owner's language


class ScoutRetrievalService:
    def __init__(self, archive_api_url: str, target_domain: str, geocoder: GeocodingService, hub_api_url: str | None = None):
        self.archive_api_url = archive_api_url
        self.target_domain = target_domain
        self.geocoder = geocoder
        self.hub_api_url = (hub_api_url or "").rstrip("/")

    def _to_number(self, value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            return float(value)
        except Exception:
            return None

    def _normalize_text(self, value: Any) -> str:
        return str(value or "").strip().lower()

    def _compact_entity(self, entity: dict) -> dict:
        specs = entity.get("specs") if isinstance(
            entity.get("specs"), dict) else {}
        location = entity.get("location") if isinstance(
            entity.get("location"), dict) else {}
        energy = entity.get("energy") if isinstance(entity.get("energy"), dict) else {}
        pricing = entity.get("pricing") if isinstance(entity.get("pricing"), dict) else {}
        listing_status = entity.get("listing_status") or (
            entity.get("payload", {}).get("listing_status") if isinstance(entity.get("payload"), dict) else None
        )
        media = entity.get("media") if isinstance(entity.get("media"), dict) else {}
        return {
            "id": listing_key(entity.get("entity_id") or entity.get("url") or ""),
            "image": str(entity.get("image") or next(iter(media.get("images") or []), "") or ""),
            "url": entity.get("url") or entity.get("entity_id"),
            "title": entity.get("title"),
            "price": entity.get("price"),
            "address": entity.get("address"),
            "summary": entity.get("summary"),
            "energy_class": energy.get("energy_class"),
            "condo_fees_monthly_eur": pricing.get("condo_fees_monthly_eur"),
            "listing_status": listing_status or "unknown",
            "favorite": self._normalize_text(entity.get("user_flag")) == "favorite",
            "visit_at": entity.get("visit_at"),
            "created_at": entity.get("created_at"),
            "updated_at": entity.get("updated_at"),
            "location": {
                "lat": location.get("lat"),
                "lon": location.get("lon"),
            },
            "specs": {
                "surface_m2": specs.get("surface_m2"),
                "rooms": specs.get("rooms"),
                "bedrooms": specs.get("bedrooms"),
                "bathrooms": specs.get("bathrooms"),
                "elevator": specs.get("elevator"),
                "balcony_or_terrace": specs.get("balcony_or_terrace"),
                "garage_or_parking": specs.get("garage_or_parking"),
                "floor": specs.get("floor"),
            },
        }

    def _fetch_archive_entities(self, req: RealEstateSearchRequest) -> list[dict]:
        search_url = self.archive_api_url.replace(
            "/archive", "/entities/search")

        # Archive compares strictly (> and <): half a unit keeps the bound itself in
        # («at least 3 rooms» used to drop the 3-room flats, «up to 200000» the house at 200000).
        filters_gt = {}
        filters_lt = {}
        if req.price_min is not None:
            filters_gt["price"] = req.price_min - 0.5
        if req.rooms_min is not None:
            filters_gt["rooms"] = req.rooms_min - 0.5
        if req.surface_min is not None:
            filters_gt["surface_m2"] = req.surface_min - 0.5
        if req.price_max is not None:
            filters_lt["price"] = req.price_max + 0.5
        # A city without «nearby» = houses that name it (Archive text match on the listing); with «nearby» the
        # distance filter below decides, so the towns around it stay in.
        text_filters = {"city": req.city} if req.city and not req.nearby else {}

        payload = {
            "domain": self.target_domain,
            "limit": 500,           # ranked and cut below: the city check and the discarded ones come after
            "filters": text_filters,
            "filters_gt": filters_gt or None,
            "filters_lt": filters_lt or None,
            "sort_by": "price" if req.price_max is not None else None,
            "sort_order": "asc" if req.price_max is not None else "desc",
            "query_vector": None,
        }

        if self.hub_api_url:
            response = requests.post(
                f"{self.hub_api_url}/route/archive/api/entities/search",
                json={
                    "method": "POST",
                    "headers": {},
                    "query": {},
                    "body": payload,
                    "timeout_seconds": 8,
                },
                timeout=9,
            )
            if response.status_code != 200:
                raise ArchiveDown("listing search")
            routed = response.json() or {}
            if int(routed.get("status_code", 500)) >= 400:
                raise ArchiveDown("listing search")
            rows = routed.get("payload") or []
            return rows if isinstance(rows, list) else []

        response = requests.post(search_url, json=payload, timeout=8)
        if response.status_code != 200:
            raise ArchiveDown("listing search")
        rows = response.json() or []
        return rows if isinstance(rows, list) else []

    def _score_entity(self, entity: dict, req: RealEstateSearchRequest, center_geo: Optional[tuple[float, float]]) -> float:
        score = 0.0

        q = self._normalize_text(req.query)
        if q:
            text_blob = " ".join([
                self._normalize_text(entity.get("title")),
                self._normalize_text(entity.get("summary")),
                self._normalize_text(entity.get("address")),
            ])
            for token in [t for t in q.split() if len(t) > 2][:12]:
                if token in text_blob:
                    score += 1.2

        if req.city:
            city_l = self._normalize_text(req.city)
            city_blob = " ".join([
                self._normalize_text(entity.get("title")),
                self._normalize_text(entity.get("summary")),
                self._normalize_text(entity.get("address")),
            ])
            if city_l and city_l in city_blob:
                score += 2.0

        price = self._to_number(entity.get("price"))
        specs = entity.get("specs") if isinstance(
            entity.get("specs"), dict) else {}
        rooms = self._to_number(specs.get("rooms"))
        surface = self._to_number(specs.get("surface_m2"))

        if req.price_max is not None and price is not None and price <= req.price_max:
            score += 2.0
        if req.price_min is not None and price is not None and price >= req.price_min:
            score += 1.0
        if req.rooms_min is not None and rooms is not None and rooms >= req.rooms_min:
            score += 1.5
        if req.surface_min is not None and surface is not None and surface >= req.surface_min:
            score += 1.0

        if center_geo:
            location = entity.get("location") if isinstance(
                entity.get("location"), dict) else {}
            lat = self._to_number(location.get("lat"))
            lon = self._to_number(location.get("lon"))
            if lat is not None and lon is not None:
                distance = haversine_km(center_geo[0], center_geo[1], lat, lon)
                score += max(0.0, 2.5 - (distance / max(req.radius_km, 1.0)))

        return score

    def _apply_geo_filter(self, entities: list[dict], req: RealEstateSearchRequest, center_geo: Optional[tuple[float, float]]) -> list[dict]:
        if not center_geo:
            return entities

        should_filter_by_distance = req.nearby or bool(req.city)
        if not should_filter_by_distance:
            return entities

        filtered = []
        for entity in entities:
            location = entity.get("location") if isinstance(
                entity.get("location"), dict) else {}
            lat = self._to_number(location.get("lat"))
            lon = self._to_number(location.get("lon"))
            if lat is None or lon is None:
                continue
            distance = haversine_km(center_geo[0], center_geo[1], lat, lon)
            if distance <= req.radius_km:
                entity = dict(entity)
                entity["distance_km"] = round(distance, 2)
                filtered.append(entity)
        return filtered

    def from_module_query(self, req: ModuleToolQueryRequest) -> RealEstateSearchRequest:
        pref_blob = " ".join(req.preferences)
        merged_text = f"{req.query} {pref_blob}".strip()

        city = req.filters.get("city") if isinstance(
            req.filters, dict) else None
        city = city or extract_city_from_text(merged_text)

        nearby = bool(req.filters.get("nearby", False)) if isinstance(
            req.filters, dict) else False
        if any(token in merged_text.lower() for token in words("scout.nearby")):
            nearby = True

        radius_km = 20.0
        if isinstance(req.filters, dict) and req.filters.get("radius_km") is not None:
            try:
                radius_km = float(req.filters.get("radius_km"))
            except Exception:
                radius_km = 20.0

        price_max = req.filters_lt.get("price") if isinstance(
            req.filters_lt, dict) else None
        price_min = req.filters_gt.get("price") if isinstance(
            req.filters_gt, dict) else None
        rooms_min = req.filters_gt.get("rooms") if isinstance(
            req.filters_gt, dict) else None
        surface_min = req.filters_gt.get("surface_m2") if isinstance(
            req.filters_gt, dict) else None

        return RealEstateSearchRequest(
            query=req.query,
            limit=req.limit,
            city=city,
            nearby=nearby,
            radius_km=radius_km,
            price_max=price_max,
            price_min=price_min,
            rooms_min=rooms_min,
            surface_min=surface_min,
        )

    @staticmethod
    def _fmt_price(value) -> str:
        if value is None:
            return ""
        try:
            return money(float(value))
        except (ValueError, TypeError):
            return str(value)

    @staticmethod
    def _fmt_surface(value) -> str:
        if value is None:
            return ""
        try:
            return f"{int(float(value))} m²"
        except (ValueError, TypeError):
            return ""

    @staticmethod
    def _fmt_rooms(value) -> str:
        if value is None:
            return ""
        try:
            n = int(float(value))
            return tr("{0} rooms", n) if n > 1 else tr("1 room")
        except (ValueError, TypeError):
            return ""

    @staticmethod
    def _fmt_visit(value) -> str:
        """The day the owner goes and sees it («none» = visit taken away)."""
        try:
            when = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        except ValueError:
            return ""
        return tr("visit on {0}", (when.astimezone() if when.tzinfo else when).strftime("%d/%m %H:%M"))

    def search(self, req: RealEstateSearchRequest) -> list[dict]:
        return self.search_all(req)[: req.limit]

    def search_all(self, req: RealEstateSearchRequest) -> list[dict]:
        """Every house that matches, best first: who shows fewer of them says how many there are."""
        # The houses the owner discarded and the sold ones stay out of every search (they still are on the page).
        entities = [e for e in self._fetch_archive_entities(req)
                    if str(e.get("user_flag") or "").strip().lower() != "discarded"
                    and str(e.get("listing_status") or "").strip().lower() != "sold"]

        if req.must:
            entities = [e for e in entities if has_all(e.get("specs") if isinstance(e.get("specs"), dict) else {}, req.must)]

        center_geo = None
        if req.city:
            center_geo = self.geocoder.geocode(req.city)

        if req.nearby and center_geo:
            working_set = self._apply_geo_filter(entities, req, center_geo)
        else:       # also when the map does not answer: the houses named in that town, never those of everywhere
            working_set = [e for e in entities if in_place(e, req.city)] if req.city else entities

        ranked = sorted(
            working_set,
            key=lambda entity: self._score_entity(entity, req, center_geo),
            reverse=True,
        )
        return [self._compact_entity(entity) for entity in ranked]

    def display_of(self, items: list[dict], total: int | None = None) -> dict:
        """Telegram card of a listing search (hestia_common.display): one line per house, link on the title."""
        from hestia_common.display import action, display, item, page as place
        total = max(total or 0, len(items))
        rows = []
        for it in items[:20]:
            specs = it.get("specs") if isinstance(it.get("specs"), dict) else {}
            rows.append(item(str(it.get("title") or tr("Home")).strip(),
                             [self._fmt_price(it.get("price")), self._fmt_surface(specs.get("surface_m2")),
                              self._fmt_rooms(specs.get("rooms")), str(it.get("address") or "").strip()],
                             url=str(it.get("url") or "").strip(), image=str(it.get("image") or ""),
                             open=place(f"houses/{it['id']}") if it.get("id") else None))
        return display(tr("Available houses"), subtitle=(tr("1 found") if total == 1 else tr("{0} found", total)) if items else "", items=rows,
                       lines=[] if rows else [tr("No house found.")],
                       footer=tr("alt::and {0} more", total - 20) if total > 20 else "",
                       actions=[action(tr("Search"), "scout_search", style="primary"), action(tr("Check emails"), "scout_fetch")])

    def search_formatted(self, req: RealEstateSearchRequest, items: list[dict] | None = None,
                         total: int | None = None) -> str:
        """Return pre-formatted markdown with one [title](url) bullet per listing.
        The LLM can pass this through directly without needing to format links."""
        items = self.search(req) if items is None else items
        if not items:
            return tr("No house found.")
        lines = []
        for item in items:
            title = str(item.get("title") or tr("Home")).strip()
            url = str(item.get("url") or "").strip()
            price = self._fmt_price(item.get("price"))
            address = str(item.get("address") or "").strip()
            specs = item.get("specs") if isinstance(item.get("specs"), dict) else {}
            surface = self._fmt_surface(specs.get("surface_m2"))
            rooms = self._fmt_rooms(specs.get("rooms"))

            energy = tr("energy class {0}", item["energy_class"]) if item.get("energy_class") else ""
            fees = tr("fees {0}/month", money(item["condo_fees_monthly_eur"])) if item.get("condo_fees_monthly_eur") else ""
            # what it has too: asked «which ones have a balcony», the answer must be able to say it
            detail_parts = [p for p in [price, surface, rooms, energy, fees, address, *has_words(specs),
                                         tr("among the favourites") if item.get("favorite") else "",
                                         self._fmt_visit(item.get("visit_at"))] if p]
            detail = " · ".join(detail_parts) if detail_parts else ""

            if url:
                label = f"{title}"
                if detail:
                    label += f" — {detail}"
                lines.append(f"• [{label}]({url})")
            else:
                lines.append(f"• {title} — {detail}" if detail else f"• {title}")

        shown = str(len(items)) if (total or 0) <= len(items) else tr("{0} of {1}", len(items), total)
        return tr("🏠 **Available houses** ({0})\n\n", shown) + "\n\n".join(lines)
