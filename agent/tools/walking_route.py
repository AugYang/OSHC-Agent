import logging
import math
import os

import httpx
from langchain.tools import tool


def _geoapify_route(key, origin_address, clinic_address):
    points = []
    with httpx.Client(base_url="https://api.geoapify.com/v1/", timeout=10) as client:
        for endpoint, address in (("origin", origin_address), ("destination", clinic_address)):
            response = client.get("geocode/search", params={
                "text": address, "filter": "countrycode:au", "limit": 1,
                "format": "json", "apiKey": key,
            })
            response.raise_for_status()
            matches = response.json()["results"]
            if not matches:
                return {"status": "address_unconfirmed", "endpoint": endpoint}
            place = matches[0]
            if (place.get("result_type") not in {"building", "amenity"}
                    or not place.get("housenumber")
                    or place.get("rank", {}).get("match_type") in {"match_by_street", "match_by_city_or_disrict"}):
                return {"status": "address_unconfirmed", "endpoint": endpoint}
            points.append(f"{place['lat']},{place['lon']}")

        response = client.get("routing", params={
            "waypoints": "|".join(points), "mode": "walk", "apiKey": key,
        })
        response.raise_for_status()
        routes = response.json()["features"]
        if not routes:
            return {"status": "no_walking_route"}
        route = routes[0]["properties"]
        return {"status": "ok", "clinic_address": clinic_address,
                "distance_m": route["distance"], "estimated_minutes": math.ceil(route["time"] / 60),
                "source": "[Powered by Geoapify](https://www.geoapify.com/) · [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)"}


@tool
def get_clinic_walking_route(origin_address: str, clinic_address: str) -> dict:
    """Compute a walking route from a supplied Australian address to a verified clinic address."""
    key = os.getenv("GOOGLE_ROUTES_API_KEY")
    geoapify_key = os.getenv("GEOAPIFY_API_KEY")
    provider = "Geoapify" if geoapify_key else "Google Routes"
    if not (geoapify_key or key):
        return {"status": "routes_api_key_missing"}

    try:
        if geoapify_key:
            return _geoapify_route(geoapify_key, origin_address, clinic_address)
        response = httpx.post(
            "https://routes.googleapis.com/directions/v2:computeRoutes",
            headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask":
                     "routes.distanceMeters,routes.duration,routes.warnings,geocodingResults"},
            json={"origin": {"address": origin_address}, "destination": {"address": clinic_address},
                  "travelMode": "WALK", "regionCode": "au"},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
        places = data.get("geocodingResults", {})
        for endpoint in ("origin", "destination"):
            place = places.get(endpoint, {})
            precise = {"street_address", "premise", "subpremise", "establishment", "point_of_interest"}
            if place.get("partialMatch") or not precise.intersection(place.get("type", [])):
                return {"status": "address_unconfirmed", "endpoint": endpoint}
        if not data.get("routes"):
            return {"status": "no_walking_route"}
        route = data["routes"][0]
        return {"status": "ok", "clinic_address": clinic_address,
                "distance_m": route["distanceMeters"],
                "estimated_minutes": math.ceil(float(route["duration"].removesuffix("s")) / 60),
                "warnings": route.get("warnings", []), "source": "Google Maps"}
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        logging.getLogger(__name__).warning("%s returned HTTP %s", provider, code)
        return {"status": "route_request_rejected", "http_status": code}
    except httpx.RequestError as exc:
        logging.getLogger(__name__).warning("%s connection failed (%s)", provider, type(exc).__name__)
        return {"status": "route_connection_failed", "reason": type(exc).__name__}
    except (ValueError, KeyError):
        return {"status": "route_service_unavailable"}
