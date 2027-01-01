"""Immobiliare.it listing enrichment handler.

Extracts structured data from Immobiliare.it pages using:
- The page's own data (``__NEXT_DATA__``): everything the site knows of the house; it wins over what is drawn
- OpenGraph / meta tags
- Main overview cards
- Feature grids (dt/dd)
- Price/cost/energy sections
"""

import json
import re
from typing import Optional

from bs4 import BeautifulSoup

from domain.listing_url import normalize_listing_url
from worker.sites.base import BaseSiteHandler, money_in, number_in
from worker.sites.labels import has, label_is, none_value, word_regex, yes_value
from hestia_common.i18n import words



def _page_data(soup: BeautifulSoup) -> dict:
    """``realEstate`` of the page's own data, ``{}`` when the page has none (or has another shape)."""
    node = soup.find("script", id="__NEXT_DATA__")
    try:
        house = json.loads(node.string)["props"]["pageProps"]["detailData"]["realEstate"]
        return house if isinstance(house, dict) and house.get("properties") else {}
    except (AttributeError, KeyError, TypeError, ValueError):
        return {}


def _known(fields: dict) -> dict:
    return {k: v for k, v in fields.items() if v not in (None, "", [], {})}


def _links(items: list | None) -> list[str]:
    """The largest picture of each item (``urls``), or its address (videos, tours)."""
    found = []
    for item in items or []:
        urls = item.get("urls") or {}
        found.append(urls.get("large") or urls.get("medium") or item.get("url"))
    return [url for url in found if url]


class ImmobiliareSiteHandler(BaseSiteHandler):
    @property
    def site_name(self) -> str:
        return "immobiliare"

    def can_handle(self, url: str) -> bool:
        lowered = str(url or "").lower()
        return "immobiliare.it" in lowered and "/annunci/" in lowered  # external-name: the site's own address

    def normalize_url(self, url: str) -> str:
        return normalize_listing_url(url)

    def enrich(self, soup: BeautifulSoup, payload: dict) -> dict:
        enriched = dict(payload)
        enriched["source_site"] = self.site_name
        specs = dict(enriched.get("specs") or {})
        extras = dict(enriched.get("extras") or {})

        enriched = self._extract_meta(soup, enriched)
        enriched, specs, extras = self._extract_overview(
            soup, enriched, specs, extras)
        enriched, specs, extras = self._extract_feature_grids(
            soup, enriched, specs, extras)
        enriched, extras = self._extract_price_and_costs(
            soup, enriched, extras)
        enriched, extras = self._extract_energy_block(soup, enriched, specs, extras)
        enriched, extras = self._extract_reference_and_people(
            soup, enriched, extras)
        enriched, extras = self._extract_structured_characteristics(
            soup, enriched, extras)
        enriched, extras = self._extract_surface_details(soup, enriched, extras)
        enriched, extras = self._extract_additional_features(soup, enriched, extras)
        enriched, extras = self._extract_listing_context(soup, enriched, extras)
        enriched = self._extract_description(soup, enriched)
        house = _page_data(soup)
        if house:
            enriched, specs = self._apply_page_data(house, enriched, specs, extras)

        if specs:
            enriched["specs"] = specs
        if extras:
            enriched["extras"] = extras
        return enriched

    def _apply_page_data(self, house: dict, enriched: dict, specs: dict, extras: dict) -> tuple[dict, dict]:
        """The page's own data over what the drawn page gave. New builds have one listing for many homes: the first
        property is the building, the others its homes."""
        main, homes = house["properties"][0], house["properties"][1:]
        price, costs, energy = house.get("price") or {}, main.get("costs") or {}, main.get("energy") or {}
        floor, place, media = main.get("floor") or {}, main.get("location") or {}, main.get("multimedia") or {}
        has_it = {f.get("type") for f in main.get("mainFeatures") or []}
        named = [f.get("name") for f in main.get("primaryFeatures") or [] if f.get("isVisible")]
        # «Three rooms | Average class of property»: the kind, then something else the listing says.
        kind, *also = [p.strip() for p in str(main.get("typologyValue") or (main.get("typology") or {}).get("name") or "").split("|")]
        features = list(dict.fromkeys(str(n)[:1].upper() + str(n)[1:] for n in [*named, *(main.get("features") or []), *also] if n))

        specs = {**specs, **_known({
            "surface_m2": number_in(main.get("surface")) if main.get("surface") else None,
            "rooms": self._extract_int(main.get("rooms")), "bedrooms": self._extract_int(main.get("bedRoomsNumber")),
            "bathrooms": self._extract_int(main.get("bathrooms")), "floor": floor.get("value"),
            "total_floors": self._extract_int(main.get("floors")), "elevator": main.get("elevator"),
            "balcony_or_terrace": True if has_it & {"balcony", "terrace"} else None,
            "garage_or_parking": True if main.get("garage") else None,
            "heating": energy.get("heatingType"), "kitchen": main.get("kitchenStatus"),
            "property_type": kind or None,
            "availability": main.get("availability"), "land_m2": number_in(main.get("land")) if main.get("land") else None,
        })}
        extras.update(_known({"parking_details": main.get("garage"), "city": place.get("city"),
                              "area": ", ".join(_known({"a": place.get("microzone"), "b": place.get("macrozone")}).values()),
                              "listing_id": str(house.get("id") or "")}))
        street = " ".join(str(x) for x in (place.get("address"), place.get("streetNumber")) if x)
        address = [street, place.get("microzone"), place.get("city"), place.get("province"), place.get("region")]
        enriched.update(_known({
            "title": house.get("title"), "price": self._extract_int(price.get("value")),
            "address": ", ".join(dict.fromkeys(str(a) for a in address if a)),
            "summary": str(main.get("description") or "").strip(), "additional_features": features,
        }))
        for block, fields in {
            "pricing": {"price": enriched.get("price"), "price_per_m2": money_in(price.get("pricePerSquareMeter")),
                        "price_max": money_in(price.get("maxValue")), "condo_fees": costs.get("condominiumExpenses"),
                        "condo_fees_monthly_eur": money_in(costs.get("condominiumExpenses")),
                        "heating_expenses": costs.get("heatingExpenses")},
            "energy": {"energy_class": (energy.get("class") or {}).get("name"), "certificate": energy.get("energyStatus"),
                       "consumption_kwh_m2": number_in(energy.get("epi")) if energy.get("epi") else None,
                       "heating": energy.get("heatingType"), "climatization": energy.get("airConditioning"),
                       "year_built": main.get("buildingYear"), "property_state": main.get("condition")},
            "contact": self._people(house),
            "media": {"images": _links(media.get("photos")), "plans": _links(media.get("floorplans")),
                      "videos": _links([*(media.get("videos") or []), *(media.get("virtualTours") or [])])},
        }.items():
            enriched[block] = {**(enriched.get(block) or {}), **_known(fields)}
        if place.get("latitude") is not None and place.get("longitude") is not None:
            enriched["location"] = {"lat": place["latitude"], "lon": place["longitude"], "source": self.site_name}
        if homes:
            enriched["surfaces"] = [{"name": " · ".join(_known({"a": h.get("typologyValue") or h.get("caption"),
                                                                "b": (h.get("price") or {}).get("formattedValue")}).values()),
                                     "surface_m2": number_in(h.get("surface")) if h.get("surface") else None,
                                     "floor": (h.get("floor") or {}).get("value")} for h in homes]
        return enriched, specs

    @staticmethod
    def _people(house: dict) -> dict:
        advertiser = house.get("advertiser") or {}
        agency, agent = advertiser.get("agency") or {}, advertiser.get("supervisor") or {}
        name = str(agent.get("displayName") or "")
        phones = [p.get("value") for p in [*(agency.get("phones") or []), *(agent.get("phones") or [])] if p.get("value")]
        return {"reference_id": (house.get("reference") or {}).get("code"), "agency_name": agency.get("displayName"),
                "agent_name": name if any(c.isalpha() for c in name) else None, "phone": phones[0] if phones else None,
                "updated_text": house["properties"][0].get("lastUpdate")}

    def _extract_meta(self, soup: BeautifulSoup, enriched: dict) -> dict:
        og_title = soup.find("meta", attrs={"property": "og:title"})
        if og_title and og_title.get("content") and not enriched.get("title"):
            enriched["title"] = str(og_title.get("content")).strip()

        og_desc = soup.find("meta", attrs={"property": "og:description"})
        if og_desc and og_desc.get("content"):
            enriched["summary"] = self._prefer_summary(
                enriched.get("summary", ""),
                str(og_desc.get("content")).strip(),
            )

        meta_desc = soup.find("meta", attrs={"name": "description"})
        if meta_desc and meta_desc.get("content"):
            enriched["summary"] = self._prefer_summary(
                enriched.get("summary", ""),
                str(meta_desc.get("content")).strip(),
            )

        og_image = soup.find("meta", attrs={"property": "og:image"})
        if og_image and og_image.get("content") and not enriched.get("image"):
            enriched["image"] = str(og_image.get("content")).strip()

        og_url = soup.find("meta", attrs={"property": "og:url"})
        if og_url and og_url.get("content"):
            normalized = self.normalize_url(str(og_url.get("content")).strip())
            enriched["url"] = normalized
            match = re.search(r"/annunci/(\d+)", normalized)  # external-name: the site's own address
            if match:
                enriched["extras"] = {**(enriched.get("extras") or {}), "listing_id": match.group(1)}

        if not enriched.get("price"):
            for candidate in [
                str(og_title.get("content") or "") if og_title else "",
                str(og_desc.get("content") or "") if og_desc else "",
                str(meta_desc.get("content") or "") if meta_desc else "",
            ]:
                value = self._extract_money_int(candidate)
                if value is not None:
                    enriched["price"] = value
                    break

        return enriched

    def _extract_overview(
        self,
        soup: BeautifulSoup,
        enriched: dict,
        specs: dict,
        extras: dict,
    ) -> tuple[dict, dict, dict]:
        title_h1 = soup.select_one("h1[class*='Title_title']")
        if title_h1:
            text = title_h1.get_text(" ", strip=True)
            if text:
                enriched["title"] = text

        if not enriched.get("price"):
            price_node = soup.select_one("div[class*='Price_price'] span") or soup.select_one(
                "div[class*='Price_price']"
            )
            if price_node:
                value = self._extract_money_int(
                    price_node.get_text(" ", strip=True))
                if value is not None:
                    enriched["price"] = value

        location_parts = [
            span.get_text(" ", strip=True)
            for span in soup.select("button[class*='BlockTitle_link'] span[class*='LocationInfo_location']")
            if span.get_text(" ", strip=True)
        ]
        if location_parts:
            enriched["address"] = ", ".join(location_parts)
            extras.setdefault("city", location_parts[0])
            if len(location_parts) > 1:
                extras.setdefault("street", location_parts[1])
            if len(location_parts) > 2:
                extras.setdefault("area", ", ".join(location_parts[2:]))

        # Top badges like "2 rooms", "56 m²", "1 bathroom", "No lift", "Balcony" (the site's language).
        for item in soup.select("div[class*='MainFeatures_item'] span[class*='MainFeatures_text']"):
            self._apply_feature_text(item.get_text(
                " ", strip=True), specs, extras)

        return enriched, specs, extras

    def _extract_feature_grids(
        self,
        soup: BeautifulSoup,
        enriched: dict,
        specs: dict,
        extras: dict,
    ) -> tuple[dict, dict, dict]:
        for row in soup.select("dl[class*='FeaturesGrid_list'] div[class*='Item_item']"):
            dt = row.select_one("dt")
            dd = row.select_one("dd")
            if not dt or not dd:
                continue
            key = dt.get_text(" ", strip=True).lower()
            value = dd.get_text(" ", strip=True)
            if not key or not value:
                continue

            if has("floor", key) and "floor" not in specs:
                specs["floor"] = value
            elif has("surface", key) and "surface_m2" not in specs:
                number = self._extract_number(value)
                if number is not None:
                    specs["surface_m2"] = number
            elif has("rooms", key) and "rooms" not in specs:
                number = self._extract_int(value)
                if number is not None:
                    specs["rooms"] = number
            elif has("bedrooms", key) and "bedrooms" not in specs:
                number = self._extract_int(value)
                if number is not None:
                    specs["bedrooms"] = number
            elif has("bathrooms", key) and "bathrooms" not in specs:
                number = self._extract_int(value)
                if number is not None:
                    specs["bathrooms"] = number
            elif has("elevator", key):
                specs["elevator"] = not none_value(value)
            elif has("balcony", key):
                specs["balcony_or_terrace"] = yes_value(value)
            elif has("terrace", key) and not specs.get("balcony_or_terrace"):
                specs["balcony_or_terrace"] = yes_value(value)
            elif has("parking", key):
                specs["garage_or_parking"] = not none_value(value)
                extras["parking_details"] = value
            elif has("heating", key) and "heating" not in specs:
                specs["heating"] = value
            elif has("property_type", key):
                extras["property_type"] = value
            elif has("contract", key):
                extras["contract"] = value
            elif has("kitchen", key):
                extras["kitchen"] = value
            elif has("furnished", key):
                extras["furnished"] = value
            elif has("air_conditioning", key):
                extras["climatization"] = value

        return enriched, specs, extras

    def _extract_price_and_costs(
        self,
        soup: BeautifulSoup,
        enriched: dict,
        extras: dict,
    ) -> tuple[dict, dict]:
        for row in soup.select("div[class*='ListingDetail_divider'] dl[class*='FeaturesGrid_list'] div[class*='Item_item']"):
            dt = row.select_one("dt")
            dd = row.select_one("dd")
            if not dt or not dd:
                continue
            key = dt.get_text(" ", strip=True).lower()
            value = dd.get_text(" ", strip=True)

            if has("price", key) and not has("price_per_m2", key) and not enriched.get("price"):
                money = self._extract_money_int(value)
                if money is not None:
                    enriched["price"] = money
            elif has("price_per_m2", key):
                money = self._extract_money_int(value)
                if money is not None:
                    extras["price_per_m2"] = money
                    enriched.setdefault("pricing", {})["price_per_m2"] = money
            elif has("condo_fees", key):
                extras["condo_fees"] = value
                monthly = self._extract_money_int(value)
                if monthly is not None:
                    extras["condo_fees_monthly_eur"] = monthly
                    enriched.setdefault("pricing", {})["condo_fees_monthly_eur"] = monthly

        if enriched.get("price") is not None:
            enriched.setdefault("pricing", {})["price"] = enriched.get("price")
        if extras.get("condo_fees"):
            enriched.setdefault("pricing", {})["condo_fees"] = extras.get("condo_fees")

        return enriched, extras

    def _extract_energy_block(
        self,
        soup: BeautifulSoup,
        enriched: dict,
        specs: dict,
        extras: dict,
    ) -> tuple[dict, dict]:
        for li in soup.select("ul[class*='Energy_wrapper'] li"):
            label = li.select_one("p")
            value = li.select_one("span")
            if not label or not value:
                continue
            key = label.get_text(" ", strip=True).lower()
            val = value.get_text(" ", strip=True)
            if not key or not val:
                continue

            if has("year_built", key):
                year = self._extract_int(val)
                if year is not None:
                    extras["year_built"] = year
                    enriched.setdefault("energy", {})["year_built"] = year
            elif label_is("state", key):
                extras["property_state"] = val
                enriched.setdefault("energy", {})["property_state"] = val
            elif has("heating", key):
                if not specs.get("heating"):
                    specs["heating"] = val
                enriched.setdefault("energy", {})["heating"] = val
            elif has("air_conditioning", key):
                extras["climatization"] = val
                enriched.setdefault("energy", {})["climatization"] = val

        return enriched, extras

    def _extract_reference_and_people(
        self,
        soup: BeautifulSoup,
        enriched: dict,
        extras: dict,
    ) -> tuple[dict, dict]:
        # Last update text.
        update_block = soup.select_one("div[class*='LastUpdate_wrapper']")
        if update_block:
            extras["updated_text"] = update_block.get_text(" ", strip=True)

        # Listing reference.
        ref_node = soup.select_one("p[class*='Heading_reference']")
        if ref_node:
            ref_text = ref_node.get_text(" ", strip=True)
            extras["reference"] = ref_text
            ref_val = word_regex(r"(?:{0})\s*:?\s*(\S+)", "scout.label.reference").search(ref_text)
            if ref_val:
                extras["reference_id"] = ref_val.group(1)

        # Agent / agency labels.
        manager = soup.select_one("p[class*='Manager_text']")
        if manager and any(c.isalpha() for c in manager.get_text()):       # some agencies write «. .»
            extras["agent_name"] = manager.get_text(" ", strip=True)
            enriched.setdefault("contact", {})["agent_name"] = extras["agent_name"]

        agency = soup.select_one("div[class*='Referent_referent'] p")
        if agency:
            extras["agency_name"] = agency.get_text(" ", strip=True)
            enriched.setdefault("contact", {})["agency_name"] = extras["agency_name"]

        if extras.get("reference_id"):
            enriched.setdefault("contact", {})["reference_id"] = extras["reference_id"]
        if extras.get("updated_text"):
            enriched.setdefault("contact", {})["updated_text"] = extras["updated_text"]

        return enriched, extras

    def _extract_structured_characteristics(
        self,
        soup: BeautifulSoup,
        enriched: dict,
        extras: dict,
    ) -> tuple[dict, dict]:
        characteristics: dict[str, str] = {}

        anchor = soup.select_one("span[id='caratteristiche']")  # external-name: the site's own address
        if anchor:
            block = anchor.find_parent("div")
            if block:
                listing_divider = block.find_parent("div")
                if listing_divider:
                    rows = listing_divider.select(
                        "dl[class*='FeaturesGrid_list'] div[class*='Item_item']"
                    )
                    for row in rows:
                        dt = row.select_one("dt")
                        dd = row.select_one("dd")
                        if not dt or not dd:
                            continue
                        key = dt.get_text(" ", strip=True)
                        value = dd.get_text(" ", strip=True)
                        if key and value:
                            characteristics[key] = value

        if characteristics:
            enriched["characteristics"] = characteristics
            extras["characteristics_count"] = len(characteristics)

        return enriched, extras

    def _extract_surface_details(
        self,
        soup: BeautifulSoup,
        enriched: dict,
        extras: dict,
    ) -> tuple[dict, dict]:
        surfaces: list[dict] = []
        for block in soup.select("div[class*='SurfaceElement_element']"):
            title_node = block.select_one("p[class*='SurfaceElement_title']")
            details = {
                "name": title_node.get_text(" ", strip=True) if title_node else None,
            }

            dts = block.select("dl dt")
            dds = block.select("dl dd")
            for dt, dd in zip(dts, dds):
                key = dt.get_text(" ", strip=True).lower()
                value = dd.get_text(" ", strip=True)
                if not key or not value:
                    continue
                if key == "piano":  # external-name: the site's own text
                    details["floor"] = value
                elif label_is("surface", key):
                    details["surface_m2"] = self._extract_number(value)
                elif key == "coefficiente":  # external-name: the site's own text
                    details["coefficient_pct"] = self._extract_int(value)
                elif label_is("surface_type", key):
                    details["surface_type"] = value
                elif "sup. commerciale" in key:  # external-name: the site's own text
                    details["commercial_surface_m2"] = self._extract_number(value)

            if details.get("name"):
                surfaces.append(details)

        if surfaces:
            enriched["surfaces"] = surfaces
            extras["surface_breakdown_count"] = len(surfaces)
            total_commercial = sum(
                float(item.get("commercial_surface_m2"))
                for item in surfaces
                if isinstance(item.get("commercial_surface_m2"), (int, float))
            )
            if total_commercial > 0:
                extras["surface_commercial_total_m2"] = total_commercial
        return enriched, extras

    def _extract_additional_features(
        self,
        soup: BeautifulSoup,
        enriched: dict,
        extras: dict,
    ) -> tuple[dict, dict]:
        badges = [
            node.get_text(" ", strip=True)
            for node in soup.select("div[class*='FeaturesBadges_badges'] li span")
            if node.get_text(" ", strip=True)
        ]
        if badges:
            enriched["additional_features"] = badges
            extras["additional_features_count"] = len(badges)
        return enriched, extras

    def _extract_listing_context(
        self,
        soup: BeautifulSoup,
        enriched: dict,
        extras: dict,
    ) -> tuple[dict, dict]:
        listing = dict(enriched.get("listing") or {})

        nav_count = soup.select_one("span[class*='ListingsNav_count']")
        if nav_count:
            text = nav_count.get_text(" ", strip=True)
            listing["nav_position"] = text
            m = word_regex(r"(?<!\d)(\d+)\s+(?:{0})\s+(\d+)", "scout.label.of").search(text.lower())
            if m:
                listing["position"] = int(m.group(1))
                listing["total_results"] = int(m.group(2))

        motive = soup.select_one("div[class*='nd-select__value']")
        if motive:
            listing["contact_reason_default"] = motive.get_text(" ", strip=True)

        if listing:
            enriched["listing"] = listing

        return enriched, extras

    def _extract_description(self, soup: BeautifulSoup, enriched: dict) -> dict:
        # Prefer the long description in the dedicated block.
        for selector in [
            "div[class*='ReadAll_readAll'] > div",
            "div[class*='ReadAll_readAll']",
            "section[id='descrizione']",  # external-name: the site's own address
        ]:
            node = soup.select_one(selector)
            if not node:
                continue
            text = node.get_text(" ", strip=True)
            if text and len(text) > 80:
                enriched["summary"] = self._prefer_summary(
                    enriched.get("summary", ""),
                    text,
                    min_len=80,
                )
                break
        return enriched

    def _apply_feature_text(self, text: str, specs: dict, extras: dict) -> None:
        lowered = text.lower()
        if not lowered:
            return

        if has("rooms", lowered) and "rooms" not in specs:
            value = self._extract_int(text)
            if value is not None:
                specs["rooms"] = value

        if ("m²" in lowered or "m2" in lowered) and "surface_m2" not in specs:
            value = self._extract_number(text)
            if value is not None:
                specs["surface_m2"] = value

        if has("bathrooms", lowered) and "bathrooms" not in specs:
            value = self._extract_int(text)
            if value is not None:
                specs["bathrooms"] = value

        if has("floor", lowered) and "floor" not in specs:
            specs["floor"] = text

        if has("no_elevator", lowered):
            specs["elevator"] = False
        elif has("elevator", lowered):
            specs["elevator"] = True

        if has("balcony", lowered) or has("terrace", lowered):
            specs["balcony_or_terrace"] = True

        if has("partly_furnished", lowered):
            extras.setdefault("furnished", text)

    _extract_money_int = staticmethod(money_in)
    _extract_number = staticmethod(number_in)

    @staticmethod
    def _extract_int(text: str) -> Optional[int]:
        match = re.search(r"\d+", str(text or ""))
        return int(match.group(0)) if match else None

    @staticmethod
    def _prefer_summary(current: str, candidate: str, min_len: int = 80) -> str:
        cur = str(current or "").strip()
        cand = str(candidate or "").strip()
        if not cand or len(cand) < min_len:
            return cur

        def _score(text: str) -> int:
            score = len(text)
            if text.endswith("...") or text.endswith("\u2026"):
                score -= 300
            return score

        return cand if _score(cand) > _score(cur) else cur
