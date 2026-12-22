import unittest
from unittest.mock import Mock, patch

from agent.tools.walking_route import get_clinic_walking_route


class WalkingRouteTest(unittest.TestCase):
    @patch.dict("os.environ", {"GOOGLE_ROUTES_API_KEY": "test", "GEOAPIFY_API_KEY": ""})
    @patch("agent.tools.walking_route.httpx.post")
    def test_route_and_partial_address(self, post):
        place = {"type": ["street_address"]}
        data = {"geocodingResults": {"origin": place, "destination": place},
                "routes": [{"distanceMeters": 850, "duration": "601s"}]}
        post.return_value = Mock()
        post.return_value.json.return_value = data
        args = {"origin_address": "starting address", "clinic_address": "clinic address"}
        result = get_clinic_walking_route.invoke(args)
        self.assertEqual((result["distance_m"], result["estimated_minutes"]), (850, 11))
        self.assertEqual(post.call_args.kwargs["json"]["travelMode"], "WALK")
        data["geocodingResults"]["origin"] = {"partialMatch": True, "type": ["route"]}
        self.assertEqual(get_clinic_walking_route.invoke(args),
                         {"status": "address_unconfirmed", "endpoint": "origin"})

    @patch.dict("os.environ", {"GEOAPIFY_API_KEY": "test"})
    @patch("agent.tools.walking_route.httpx.Client")
    def test_geoapify_route(self, client):
        get = client.return_value.__enter__.return_value.get
        place = {"housenumber": "16", "result_type": "building", "lat": -33.9, "lon": 151.2}
        building = Mock()
        building.json.return_value = {"results": [place]}
        route = Mock()
        route.json.return_value = {"features": [{"properties": {"distance": 900, "time": 620}}]}
        get.side_effect = [building, building, route]
        args = {"origin_address": "origin", "clinic_address": "clinic"}
        result = get_clinic_walking_route.invoke(args)
        self.assertEqual((result["distance_m"], result["estimated_minutes"]), (900, 11))
        self.assertEqual(get.call_args.kwargs["params"]["mode"], "walk")
        place["result_type"] = "street"
        get.side_effect = [building]
        self.assertEqual(get_clinic_walking_route.invoke(args)["status"], "address_unconfirmed")
