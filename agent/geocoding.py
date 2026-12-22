"""Resolve public Sydney locality names without forwarding chat or street addresses."""
import json
import os
import re
from urllib.parse import urlencode
from urllib.request import urlopen


BROADWAY = (-33.883743, 151.194534)  # Broadway Shopping Centre
MASCOT = (-33.93988, 151.18213)  # approximate NSW 2020 centre


def in_area(lat, lon):
    # Prototype service window, not an administrative boundary.
    return -34.16 <= lat <= -33.55 and 150.62 <= lon <= 151.36


def geocode_suburb(name):
    """Return a validated centre, or a reason why the caller needs another location."""
    name = re.sub(r"^(?:悉尼|sydney )|(?: (?:nsw|sydney)| 悉尼)$", "", name.strip(), flags=re.I).strip()
    if (not re.fullmatch(r"[a-zA-Z][a-zA-Z'-]*(?: [a-zA-Z][a-zA-Z'-]*){0,3}", name)
            or len(name) > 48 or re.search(r"\b(street|road|avenue|lane|drive|gp|doctor|me|my)\b", name, re.I)):
        return {"status": "place_not_found"}
    if name.casefold() == "mascot":
        return {"status": "success", "name": "Mascot", "origin": MASCOT, "postcode": "2020"}
    key = os.getenv("GEOAPIFY_API_KEY")
    if not key:
        return {"status": "geocoding_unavailable"}
    query = urlencode({"text": name, "filter": "rect:150.62,-34.16,151.36,-33.55",
                       "format": "json", "type": "locality", "limit": 5, "apiKey": key})
    try:
        with urlopen("https://api.geoapify.com/v1/geocode/search?" + query, timeout=5) as response:
            results = json.load(response)["results"]
        for item in results:
            if item.get("result_type") not in {"suburb", "district", "city", "locality", "neighbourhood"}:
                continue
            if not any(name.casefold() == str(item.get(k) or "").casefold()
                       for k in ("suburb", "district", "city", "name", "address_line1", "neighbourhood")):
                continue
            point = float(item["lat"]), float(item["lon"])
            if in_area(*point):
                return {"status": "success", "name": name, "origin": point,
                        "postcode": str(item.get("postcode") or "")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"status": "geocoding_unavailable"}
    return {"status": "place_not_found"}


def gp_entries(origin):
    """Adapt Geoapify's general practice results to the existing OSM directory format."""
    key = os.getenv("GEOAPIFY_API_KEY")
    if not key:
        return []
    lat, lon = origin
    query = urlencode({"categories": "healthcare.clinic_or_praxis.general",
                       "filter": f"circle:{lon},{lat},7000", "bias": f"proximity:{lon},{lat}",
                       "limit": 20, "apiKey": key})
    entries = []
    try:
        with urlopen("https://api.geoapify.com/v2/places?" + query, timeout=6) as response:
            features = json.load(response)["features"]
        for feature in features:
            place = feature["properties"]
            tags = place["datasource"]["raw"]
            kind = {"n": "node", "w": "way", "r": "relation"}.get(tags.get("osm_type"))
            if not kind or not str(tags.get("osm_id", "")).isdigit() or not place.get("name"):
                continue
            entries.append({"type": kind, "id": tags["osm_id"], "lat": float(place["lat"]),
                            "lon": float(place["lon"]), "tags": {**tags, "name": place["name"]}})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    return entries
