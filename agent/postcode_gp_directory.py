"""Discover mapped GP practices near an Australian postcode."""

import json
import re
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


HEALTHDIRECT_URL = "https://www.healthdirect.gov.au"


def read_json(url: str, data: bytes | None = None) -> dict:
    request = Request(url, data=data, headers={"User-Agent": "OSHC-GP-Directory/1.0"})
    with urlopen(request, timeout=8) as response:
        return json.load(response)


def lookup_postcode(postcode: str) -> dict:
    if not re.fullmatch(r"[0-9]{4}", postcode):
        raise ValueError("Expected a four-digit postcode")

    for _ in range(3):
        try:
            postcode_data = read_json(f"https://api.zippopotam.us/au/{postcode}")
            break
        except HTTPError as exc:
            return {"status": "postcode_not_found" if exc.code == 404 else "directory_unavailable"}
        except (URLError, TimeoutError, ValueError):
            continue
    else:
        return {"status": "directory_unavailable"}

    try:
        place = postcode_data["places"][0]
        if not isinstance(place["place name"], str) or not place["place name"].strip():
            return {"status": "directory_unavailable"}
        origin = (float(place["latitude"]), float(place["longitude"]))
        lat, lon = origin
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return {"status": "directory_unavailable"}
    except (ValueError, TypeError, KeyError, IndexError):
        return {"status": "directory_unavailable"}

    return lookup_nearby(origin, place["place name"], postcode, place.get("state abbreviation"))


def lookup_nearby(origin, name, postcode="", state="NSW"):
    lat, lon = origin
    query = f"""
[out:json][timeout:6];
(
  nwr["amenity"="doctors"](around:3500,{lat},{lon});
  nwr["healthcare"="doctor"](around:3500,{lat},{lon});
  nwr["healthcare"="clinic"]["healthcare:speciality"~"(^|;)general(;|$)"](around:3500,{lat},{lon});
);
out center 80;
"""
    data = urlencode({"data": query}).encode()
    try:
        entries = read_json("https://overpass-api.de/api/interpreter", data)["elements"]
    except (URLError, TimeoutError, ValueError, TypeError, KeyError):
        entries = []
    if not entries:
        try:
            directory = search_healthdirect(postcode, {"place name": name, "state abbreviation": state}) if postcode else {}
        except (KeyError, AttributeError, TypeError):
            return {"status": "directory_unavailable"}
        return {
            **directory,
            "status": "directory_candidates" if directory.get("clinics") else "directory_unavailable",
        }

    return {
        "status": "directory_candidates",
        "origin": origin,
        "reference": f"Approximate straight-line distance from {name} {postcode}".strip(),
        "entries": entries,
    }


class ClinicLinks(HTMLParser):
    """Read clinic names and links from Healthdirect's public search results."""

    def __init__(self):
        super().__init__()
        self.clinics = {}
        self.path = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        path = dict(attrs).get("href", "").split("?", 1)[0]
        if path.startswith("/australian-health-services/healthcare-service/") and "/gp-general-practice/" in path:
            self.path = path
            self.label = []

    def handle_data(self, data):
        if self.path:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.path:
            name = " ".join("".join(self.label).split()).removeprefix("View details for ").strip()
            if name:
                self.clinics[self.path] = {
                    "name": name,
                    "source_url": HEALTHDIRECT_URL + self.path,
                    "direct_billing": "confirm_with_clinic",
                    "availability": "unverified",
                }
            self.path = None


def search_healthdirect(postcode: str, place: dict) -> dict:
    locality = re.sub(r"[^a-z0-9]+", "-", place["place name"].lower()).strip("-")
    state = place["state abbreviation"].lower()
    if not locality or not re.fullmatch(r"[a-z]{2,3}", state):
        return {}
    url = (
        f"{HEALTHDIRECT_URL}/australian-health-services/search/"
        f"{locality}-{postcode}-{state}/gp-general-practice/788007007"
    )
    for _ in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": "OSHC-GP-Directory/1.0"}), timeout=4) as response:
                parser = ClinicLinks()
                parser.feed(response.read(2_000_000).decode("utf-8", errors="replace"))
            if parser.clinics:
                return {"directory_url": url, "clinics": list(parser.clinics.values())[:6]}
            break
        except (URLError, TimeoutError):
            continue
    return {"directory_url": url}
