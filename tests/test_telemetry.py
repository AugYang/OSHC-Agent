import json
from unittest.mock import Mock, patch

import pytest
from langchain_core.messages import AIMessage

from agent.clients.medical_api import MedicalAPI
from agent.react_agent import ReactAgent
from test_support_demo import ScriptedSupportModel, call_tool


@pytest.mark.parametrize("tool,params", [
    ("create_appointment", {"schedule_id": -1}),
    ("search_nearby_clinics", {"radius_km": 0}),
    ("get_available_slots", {"doctor_id": 1, "day": "not-a-date"}),
    ("get_claim_status", {"claim_number": ""}),
])
def test_reject_invalid_tool_arguments(tool, params):
    api = MedicalAPI("http://localhost", "test")
    try:
        agent = ReactAgent(model=ScriptedSupportModel(responses=[]), insurance_api=api, rag=Mock())
        selected = next(t for t in agent.tools if t.name == tool)
        with patch.object(api._http, "request") as http:
            assert json.loads(selected.invoke(params))["status"] == "insufficient_data"
            http.assert_not_called()
        assert api.confirmation.pending is None
    finally:
        api.close()


def test_llm_and_tool_metadata():
    model = ScriptedSupportModel(responses=[
        call_tool("search_policy", query="private-query", plan="plus"),
        AIMessage(content="private-answer", usage_metadata={
            "input_tokens": 5, "output_tokens": 3, "total_tokens": 8,
        }),
    ])
    rag = Mock()
    rag.rag_summarize.return_value = "private-context"
    agent = ReactAgent(model=model, rag=rag)
    with patch("agent.telemetry.logger.info") as output:
        list(agent.execute_stream("private-input"))
    events = [json.loads(call.args[1]) for call in output.call_args_list]
    assert [e["event"] for e in events] == ["llm", "tool", "llm"]
    assert events[1]["name"] == "search_policy"
    assert len({e["request_id"] for e in events}) == 1
    assert events[-1]["total_tokens"] == 8
    assert "total_tokens" not in events[0]
    assert all(e["duration_ms"] >= 0 for e in events)
    assert "private" not in str(events)
