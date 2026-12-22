import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rag.local_embeddings import LocalPolicyEmbeddings
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from streamlit.testing.v1 import AppTest

from agent.react_agent import ReactAgent
from rag.rag_service import RagSummarizeService
from rag.vector_store import VectorStoreService


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


class ScriptedSupportModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        self.tool_schemas = {tool.name: tool.tool_call_schema.model_json_schema() for tool in tools}
        return self

    tool_schemas: dict = {}
    seen: list = []

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(messages)
        return super()._generate(messages, *args, **kwargs)


def call_tool(name, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "test-call"}])


class SupportDemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.store = VectorStoreService(LocalPolicyEmbeddings(), str(Path(directory.name) / "index"))
        cls.rag = RagSummarizeService(cls.store)

    def test_rolling_context_and_compression_retry(self):
        model = ScriptedSupportModel(responses=[AIMessage(content="客服回复")])
        compressor = ScriptedSupportModel(responses=[
            AIMessage(content=""), AIMessage(content="摘要一"), AIMessage(content="摘要二"),
        ])
        agent = ReactAgent(model=model, rag=self.rag, compression_model=compressor)
        agent.HISTORY_TURN_LIMIT = 4
        for query in ["查一下理赔", "CLM-1001", "CLM-1002", "CLM-1003"]:
            list(agent.execute_stream(query))
        self.assertEqual(compressor.seen, [])
        list(agent.execute_stream("CLM-1004"))
        self.assertEqual(len(agent.history), 10)
        list(agent.execute_stream("CLM-1005"))
        self.assertEqual(len(agent.history), 8)
        self.assertIn("摘要一", model.seen[-1][0].text)
        self.assertIn("Required reply language: Chinese", model.seen[-1][0].text)
        self.assertEqual(model.seen[-1][1].text, "CLM-1002")
        list(agent.execute_stream("CLM-1006"))
        payload = json.loads(compressor.seen[-1][-1].text)
        self.assertEqual(payload["previous_summary"], "摘要一")
        self.assertEqual([msg["text"] for msg in payload["turns"]], ["CLM-1002", "客服回复"])
        self.assertIn("摘要二", model.seen[-1][0].text)

    def test_plan_citations_and_idempotent_index(self):
        ids = self.store.vector_store.get(include=[])["ids"]
        self.store.load_document()
        self.assertCountEqual(ids, self.store.vector_store.get(include=[])["ids"])
        for plan, title, excluded in [
            ("essential", "启航计划", "远航计划"),
            ("plus", "远航计划", "启航计划"),
        ]:
            with self.subTest(plan=plan):
                evidence = self.rag.rag_summarize("GP 理赔材料", plan)
                self.assertIn(f"【南湾 OSHC {title}模拟保单 · 第 2 节 GP 门诊理赔材料】", evidence)
                self.assertNotIn(excluded, evidence)
                self.assertIn("模拟理赔指南", evidence)
                if plan == "essential":
                    self.assertIn("无需另附就诊摘要", evidence)
                else:
                    self.assertIn("诊所出具的简短就诊摘要", evidence)
        self.assertIn("人工核实", self.rag.rag_summarize("GP", "unknown"))

    def test_app_multiturn_and_claim_isolation(self):
        model = ScriptedSupportModel(responses=[
            AIMessage(content="你是启航计划还是远航计划？"),
            call_tool("search_policy", query="GP 理赔材料与提交流程", plan="plus"),
            AIMessage(content="准备发票、付款凭证和就诊摘要。出处：南湾 OSHC 远航计划模拟保单，第 2 节。"),
            AIMessage(content="请提供你的理赔编号。"),
            call_tool("get_claim_status", claim_number="clm-1001"),
            AIMessage(content="待补充材料，请在原理赔记录上传付款凭证。"),
        ])
        agent = ReactAgent(model=model, rag=self.rag)
        with patch.dict(os.environ, {"DASHSCOPE_API_KEY": "mock"}), patch("agent.react_agent.ReactAgent", return_value=agent):
            app = AppTest.from_file(str(APP_PATH)).run()
            for question, expected in [
                ("我昨天看了 GP，接下来怎么申请理赔？", "启航计划还是远航计划"),
                ("远航计划", "远航计划模拟保单"),
                ("我已经提交了，帮我查一下进度。", "理赔编号"),
                ("CLM-1001", "待补充材料"),
            ]:
                app.chat_input[0].set_value(question).run()
                self.assertFalse(app.exception)
                self.assertIn(expected, app.session_state.messages[-1]["content"])

        self.assertTrue(any(isinstance(m, HumanMessage) and "GP" in m.content for m in model.seen[1]))
        self.assertTrue(any(isinstance(m, HumanMessage) and "进度" in m.content for m in model.seen[4]))
        evidence = next(m.content for m in model.seen[2] if isinstance(m, ToolMessage))
        self.assertIn("远航计划模拟保单 · 第 2 节", evidence)
        self.assertNotIn("启航计划", evidence)
        result = next(m.content for m in model.seen[5] if isinstance(m, ToolMessage))
        self.assertIn("待补充材料", result)
        self.assertIn("上传付款凭证", result)
        self.assertEqual(set(model.tool_schemas["get_claim_status"]["properties"]), {"claim_number"})

        results = {}
        for number in ["CLM-1002", "CLM-9999", "CLM-2001"]:
            model.responses = [call_tool("get_claim_status", claim_number=number), AIMessage(content="已查询")]
            model.i = 0
            list(agent.execute_stream(f"查 {number}"))
            results[number] = next(m.content for m in model.seen[-1] if isinstance(m, ToolMessage))
        self.assertIn("处理中", results["CLM-1002"])
        self.assertIn("请核对编号", results["CLM-9999"])
        self.assertEqual(results["CLM-9999"], results["CLM-2001"])

    def test_gp_booking_tool_through_chat(self):
        model = ScriptedSupportModel(responses=[
            call_tool(
                "find_oshc_gp_appointments",
                location="Parkville, VIC 3052",
                time_preference="tomorrow afternoon",
                patient_type="new",
                is_unimelb_student=True,
            ),
            AIMessage(content="Check the clinic booking page for tomorrow afternoon."),
        ])
        agent = ReactAgent(model=model, rag=self.rag)
        with patch.dict(os.environ, {"DASHSCOPE_API_KEY": "mock"}), patch(
            "agent.react_agent.ReactAgent", return_value=agent
        ):
            app = AppTest.from_file(str(APP_PATH)).run()
            app.chat_input[0].set_value(
                "I'm a UniMelb student near Parkville. Can I book a GP tomorrow afternoon?"
            ).run()
            self.assertFalse(app.exception)
            self.assertIn("booking page", app.session_state.messages[-1]["content"])

        evidence = next(m.content for m in model.seen[-1] if isinstance(m, ToolMessage))
        result = json.loads(evidence)
        self.assertEqual(result["status"], "booking_links_only")
        self.assertEqual(result["requested_time"], "tomorrow afternoon")
        self.assertEqual(result["timezone"], "Australia/Melbourne")
        university, primecare = result["clinics"]
        self.assertEqual(university["direct_billing"], "published_with_conditions")
        self.assertIsNone(university["published_gap_aud"])
        self.assertEqual(primecare["direct_billing"], "confirm_with_clinic")
        self.assertEqual(primecare["published_gap_aud"], 25)
        for clinic in result["clinics"]:
            self.assertEqual(clinic["availability"], "check_booking_page")
            self.assertTrue(clinic["booking_url"].startswith("https://"))

    def test_app_without_key(self):
        with patch.dict(os.environ, {"DASHSCOPE_API_KEY": ""}):
            app = AppTest.from_file(str(APP_PATH)).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("DASHSCOPE_API_KEY" in item.value for item in app.info))

    def test_conversation_language_switch_and_auto(self):
        model = ScriptedSupportModel(responses=[
            call_tool("set_language_preference", mode="en"),
            AIMessage(content="English mode enabled."),
            AIMessage(content="Please provide your claim number."),
            call_tool("set_language_preference", mode="zh"),
            AIMessage(content="已切换到中文。"),
            AIMessage(content="请提供理赔编号。"),
            call_tool("get_claim_status", claim_number="CLM-1001"),
            AIMessage(content="待补充材料，请上传付款凭证。"),
            call_tool("set_language_preference", mode="auto"),
            AIMessage(content="已恢复自动语言模式。"),
            AIMessage(content="How can I help with your claim?"),
            AIMessage(content="你好，请问要查询哪笔理赔？"),
        ])
        agent = ReactAgent(model=model, rag=self.rag)
        for query, mode, language, expected in [
            ("请切换成英文模式。", "en", "English", "English mode enabled."),
            ("帮我查理赔进度。", "en", "English", "Please provide your claim number."),
            ("Please respond in Chinese.", "zh", "Chinese", "已切换到中文。"),
            ("What number do you need?", "zh", "Chinese", "请提供理赔编号。"),
            ("CLM-1001", "zh", "Chinese", "待补充材料"),
            ("恢复自动语言模式。", "auto", "Chinese", "已恢复自动语言模式。"),
            ("Can you help?", "auto", "English", "How can I help"),
            ("你好", "auto", "Chinese", "你好"),
        ]:
            with self.subTest(query=query):
                self.assertIn(expected, "".join(agent.execute_stream(query)))
                self.assertEqual(agent.language_mode, mode)
                self.assertIn(f"Required reply language: {language}.", model.seen[-1][0].text)

        claim_messages = model.seen[7]
        self.assertTrue(any(m.content == "帮我查理赔进度。" for m in claim_messages))
        status = next(m.content for m in claim_messages if isinstance(m, ToolMessage))
        self.assertIn("待补充材料", status)

    def test_english_question_retrieves_chinese_citations(self):
        model = ScriptedSupportModel(responses=[
            call_tool("search_policy", query="GP 门诊理赔材料要求", plan="plus"),
            AIMessage(content="Include a visit summary. 【南湾 OSHC 远航计划模拟保单 · 第 2 节 GP 门诊理赔材料】"),
        ])
        agent = ReactAgent(model=model, rag=self.rag)
        with patch.object(self.rag, "rag_summarize", wraps=self.rag.rag_summarize) as search:
            answer = "".join(agent.execute_stream("What documents do I need for a GP claim under Plus?"))
        search.assert_called_once_with("GP 门诊理赔材料要求", "plus")
        self.assertIn("Required reply language: English.", model.seen[0][0].text)
        evidence = next(m.content for m in model.seen[-1] if isinstance(m, ToolMessage))
        citation = "【南湾 OSHC 远航计划模拟保单 · 第 2 节 GP 门诊理赔材料】"
        self.assertIn(citation, evidence)
        self.assertIn(citation, answer)
        self.assertNotIn("启航计划", evidence)

    def test_ui_sync_and_session_isolation(self):
        first_model = ScriptedSupportModel(responses=[
            call_tool("set_language_preference", mode="en"),
            AIMessage(content="English mode enabled."),
            AIMessage(content="请提供理赔编号。"),
        ])
        first_agent = ReactAgent(model=first_model, rag=self.rag)
        second_agent = ReactAgent(
            model=ScriptedSupportModel(responses=[AIMessage(content="Hello.")]), rag=self.rag
        )
        with patch.dict(os.environ, {"DASHSCOPE_API_KEY": "mock"}), patch(
            "agent.react_agent.ReactAgent", side_effect=[first_agent, second_agent]
        ):
            first = AppTest.from_file(str(APP_PATH)).run()
            self.assertEqual(first.segmented_control[0].value, "auto")
            first.chat_input[0].set_value("Switch to English.").run()
            self.assertEqual(first.segmented_control[0].value, "en")
            self.assertEqual(first_agent.language_mode, "en")
            self.assertEqual(len(first.session_state.messages), 2)

            second = AppTest.from_file(str(APP_PATH)).run()
            second.chat_input[0].set_value("Hello").run()
            self.assertEqual(second.segmented_control[0].value, "auto")
            self.assertEqual(second_agent.language_mode, "auto")

            first.segmented_control[0].set_value("zh").run()
            self.assertEqual(first_agent.language_mode, "zh")
            self.assertEqual(len(first.session_state.messages), 2)
            first.chat_input[0].set_value("Track a claim").run()
            self.assertIn("Required reply language: Chinese.", first_model.seen[-1][0].text)
            self.assertEqual(len(first.session_state.messages), 4)
            self.assertEqual(second_agent.language_mode, "auto")
            self.assertFalse(first.exception)
            self.assertFalse(second.exception)
