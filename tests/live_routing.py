"""Explicit optional probe with synthetic questions and synthetic tool stubs only."""
import os

import pytest
from dotenv import load_dotenv

from model.factory import ChatModelFactory


# This independent probe never loads application prompts, records or tools.
CASES = [
    ("模拟 Plus 的 GP 理赔要哪些材料？", "search_insurance_knowledge", "Look up insurance rules."),
    ("What is my policy number?", "get_my_policy", "Look up my policy."),
    ("查询模拟理赔 DEMO-001 的进度", "get_claim_status", "Track a claim."),
    ("Find a nearby GP tomorrow.", "find_gp_options", "Find GP slots using the signed-in session location. This tool checks location consent itself and reports missing authorization."),
    ("Show my current appointments.", "get_my_appointments", "List my appointments."),
]


@pytest.fixture(scope="module")
def probe():
    load_dotenv()
    if not os.getenv("DASHSCOPE_API_KEY"):
        pytest.skip("No model key")
    tools = [{"name": name, "description": desc, "parameters": {"type": "object", "properties": {}}}
             for _, name, desc in CASES]
    return ChatModelFactory().generator().bind_tools(tools)


@pytest.mark.parametrize("question,expected", [(q, name) for q, name, _ in CASES])
def test_route(probe, question, expected):
    try:
        response = probe.invoke(question)
    except Exception as exc:
        pytest.fail(f"Model unavailable: {type(exc).__name__}", pytrace=False)
    selected = [call["name"] for call in response.tool_calls]
    assert selected[:1] == [expected]
