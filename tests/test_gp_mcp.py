import sys
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from agent.tools.agent_tools import build_tools


class GPServerTest(unittest.IsolatedAsyncioTestCase):
    async def test_shared_skill_and_followup_over_stdio(self):
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "agent.gp_mcp_server"],
            cwd=str(Path(__file__).resolve().parents[1]),
        )
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
            await client.initialize()
            name = "find_oshc_gp_appointments"
            tool = next(t for t in (await client.list_tools()).tools if t.name == name)
            self.assertIn("excluded_doctors", tool.inputSchema["properties"])
            prompt = await client.get_prompt("gp-booking-followup")
            chat_loader = next(t for t in build_tools(None, None) if t.name == "load_gp_booking_followup")
            self.assertEqual(prompt.messages[0].content.text, chat_loader.invoke({}))

            args = {"location": "2017", "consultation_language": "Mandarin",
                    "clinical_focus": "mental health", "time_preference": "Friday"}
            first = await client.call_tool(name, args)
            self.assertFalse(first.isError)
            doctor = first.structuredContent["clinics"][0]["doctors"][0]["name"]
            second = await client.call_tool(name, {**args, "excluded_doctors": [doctor]})
            self.assertFalse(second.isError)
            self.assertEqual(second.structuredContent["status"], "no_matching_doctors")
            self.assertEqual(second.structuredContent["requested_time"], "Friday")

            invalid = await client.call_tool(name, {"location": "2017", "patient_type": "invalid"})
            self.assertTrue(invalid.isError)
