import io
import json
from unittest.mock import Mock, patch

import pytest

from agent.clients.medical_api import MedicalAPI
from agent.geocoding import geocode_suburb
from agent.gp_appointments import find_clinics
from agent.sydney import nearby_turn, resolve


def payload(data):
    return io.BytesIO(json.dumps(data).encode())


def test_switch_from_waterloo_to_broadway(monkeypatch):
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)
    assert find_clinics("2017")["clinics"][0]["name"] == "Green Square Health"
    for location in ("Broadway", "Broadway（悉尼）", "Sydney Broadway", "百老汇", "Broadway, NSW"):
        result = find_clinics(location, "tomorrow afternoon")
        assert result["status"] == "booking_links_only"
        assert [c["name"] for c in result["clinics"]] == [
            "Myhealth Broadway Medical Centre", "Broadway General Practice"]
        assert all(c["availability"] == "check_booking_page" for c in result["clinics"])
    assert len(find_clinics("Broadway", consultation_language="Mandarin")["clinics"]) == 1


def test_suburb_directory(monkeypatch):
    monkeypatch.setenv("GEOAPIFY_API_KEY", "offline")
    location = {"suburb": "Zetland", "result_type": "suburb", "lat": -33.907, "lon": 151.208}
    def clinic(i, lat):
        return {"properties": {"name": f"Clinic {i}", "lat": lat, "lon": 151.208,
                "datasource": {"raw": {"osm_id": i, "osm_type": "n", "addr:housenumber": 3}}}}
    with patch("agent.geocoding.urlopen", side_effect=[
        payload({"results": [location]}),
        payload({"features": [clinic(1, -33.92), clinic(2, -33.908)]}),
    ]):
        result = find_clinics("Zetland")
    assert result["status"] == "directory_candidates"
    assert [c["name"] for c in result["clinics"]] == ["Clinic 2", "Clinic 1"]
    assert result["clinics"][0]["availability"] == "unverified"


def test_reject_invalid_location(monkeypatch):
    monkeypatch.setenv("GEOAPIFY_API_KEY", "offline")
    with patch("agent.geocoding.urlopen") as fetch:
        assert geocode_suburb("42 Example Street")["status"] == "place_not_found"
        fetch.assert_not_called()
        fetch.return_value = payload({"results": [{"suburb": "Test", "result_type": "suburb",
                                                    "lat": -37.81, "lon": 144.96}]})
        assert geocode_suburb("Test")["status"] == "place_not_found"
        fetch.side_effect = TimeoutError
        assert find_clinics("Test")["status"] == "geocoding_unavailable"


@pytest.mark.parametrize("query", ["换到Zetland附近", "GP near Zetland tomorrow", "帮我找Zetland的GP"])
def test_logged_in_location_switch(query):
    client = MedicalAPI("http://localhost/api/v1", "offline")
    run = Mock(return_value={"status": "success", "data": []})
    try:
        nearby_turn(client, "2017附近的GP", True, run)
        client.booking.remember([{"id": 12}])
        nearby_turn(client, "换到Broadway", True, run)
        assert client.location == resolve("Broadway")[1] and not client.booking.candidates
        with patch("agent.sydney.geocode_suburb", return_value={
            "name": "Zetland", "origin": (-33.907, 151.208), "status": "success",
        }) as geo:
            nearby_turn(client, query, True, run)
            geo.assert_called_once_with("Zetland")
        assert client.location == (-33.907, 151.208)
        with patch("agent.sydney.geocode_suburb", return_value={"status": "place_not_found"}):
            nearby_turn(client, "换到UnknownTown附近", True, run)
        assert client.location is None and run.call_count == 3
    finally:
        client.close()
