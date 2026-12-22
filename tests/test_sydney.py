from unittest.mock import Mock, patch

import httpx
import pytest

from agent.clients.medical_api import MedicalAPI
from agent.sydney import nearby_turn, resolve, in_area


@pytest.fixture
def api():
    client = MedicalAPI("http://localhost/api/v1", "old")
    yield client
    client.close()


def test_places():
    assert resolve("2067附近") == resolve("车士活") == resolve("Chatswood")
    assert resolve("USYD") == resolve("悉尼大学")
    assert not resolve("2026年12月14日")
    assert not in_area(-37.8, 145)


def test_switch(api, monkeypatch):
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)
    run = Mock(return_value={"status": "success", "data": []})
    nearby_turn(api, "找Chatswood附近2026年12月14日下午会说中文的医生", True, run)
    assert api.location == (-33.797, 151.182)
    assert api.booking.language == "Mandarin"
    assert run.call_args.args[0].isoformat() == "2026-12-14"
    api.booking.remember([{"id": 42}])
    nearby_turn(api, "换到悉尼大学附近，不限语言", True, run)
    assert api.location == resolve("USYD")[1]
    assert not api.booking.candidates and not api.booking.language
    assert "未识别" in nearby_turn(api, "找UnknownTown附近的GP", True, run)
    assert not api.location
    assert "授权" in nearby_turn(api, "我附近的GP", True, run)
    assert run.call_count == 2


def test_missing_day_and_401(api):
    run = Mock(side_effect=[{"status": "insufficient_data"}, {"status": "failure", "error": "login_required"}])
    assert "登录" in nearby_turn(api, "Chatswood附近GP", True, run)
    assert run.call_count == 2
    assert api.booking.preferred_date is None


def test_refresh(api):
    api._refresh_token = "test"
    req = httpx.Request("POST", "http://localhost/auth/token/refresh/")
    with patch.object(api._http, "request", side_effect=[
        httpx.Response(401), httpx.Response(200, request=req, json={"access":"new"}),
        httpx.Response(200, json={"id":1})]) as calls:
        assert api.read("me")["data"] == {"id":1}
        assert calls.call_count == 3
        assert api._http.headers["Authorization"] == "Bearer new"
