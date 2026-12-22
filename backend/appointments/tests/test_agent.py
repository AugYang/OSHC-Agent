"""Run from the repository root with the project root on PYTHONPATH."""
import json
import os
import sys
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.test import LiveServerTestCase
from django.utils import timezone
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage

PROJECT = Path(__file__).resolve().parents[3]
if str(PROJECT) not in sys.path:
    sys.path.append(str(PROJECT))

from agent.clients.medical_api import MedicalAPI
from agent.react_agent import ReactAgent
from appointments.models import Appointment
from claims.models import Claim
from schedules.models import Schedule


class ScriptedModel(FakeMessagesListChatModel):
    seen: list = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen.extend(messages)
        return super()._generate(messages, *args, **kwargs)


class MedicalFlow(LiveServerTestCase):
    def test_react_to_mysql(self):
        call_command("seed_demo_data")
        api = MedicalAPI.login(self.live_server_url + "/api/v1", "demo_patient_001",
                               os.environ["DEMO_PASSWORD"])
        self.addCleanup(api.close)
        model = ScriptedModel(responses=[])
        agent = ReactAgent(model=model, rag=object(), insurance_api=api)
        gate = api.confirmation

        def ask(query, name, **args):
            model.i = 0
            model.responses = [
                AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "call"}]),
                AIMessage(content="模拟回复"),
            ]
            list(agent.execute_stream(query))
            msg = next(m for m in reversed(model.seen) if isinstance(m, ToolMessage))
            return json.loads(msg.content)

        def confirm():
            key = gate.pending.key
            self.assertEqual(gate.confirm("other-session", key)["status"], "failure")
            outcome = gate.confirm(api.session, key)
            self.assertEqual(outcome["status"], "success", outcome)
            self.assertEqual(gate.confirm(api.session, key)["status"], "failure")
            return outcome["data"]

        query = "我明天下午有空，帮我找附近支持 OSHC 的 GP"
        self.assertEqual(ask(query, "find_gp_options", day="明天", period="afternoon")["error"],
                         "location_required")
        api.location = (-33.87, 151.207)
        day = Schedule.objects.order_by("date").first().date
        with patch("agent.booking_context.datetime") as clock:
            clock.now.return_value.date.return_value = day - timedelta(days=1)
            candidates = ask(query, "find_gp_options", day="tomorrow", period="afternoon")["data"]
        self.assertGreaterEqual(len(candidates), 2)
        self.assertEqual(candidates[0]["date"], day.isoformat())
        self.assertGreaterEqual(candidates[0]["start_time"], "12:00")
        first, second = candidates[0]["id"], candidates[1]["id"]
        count = Appointment.objects.count()
        self.assertEqual(ask("选第一个", "create_appointment", schedule_id=first)["status"],
                         "confirmation_required")
        old = gate.pending.key
        ask("确认", "create_appointment", schedule_id=first)
        self.assertEqual(gate.confirm(api.session, old)["status"], "failure")
        self.assertEqual(Appointment.objects.count(), count)
        receipt = confirm()
        visit = Appointment.objects.get(pk=receipt["id"])
        self.assertEqual(visit.patient.username, "demo_patient_001")
        self.assertEqual(visit.schedule_id, first)
        self.assertFalse(visit.schedule.is_available)
        self.assertEqual(ask("重复申请", "create_appointment", schedule_id=first)["status"], "conflict")
        ask("改到第二个", "reschedule_appointment", appointment_id=visit.pk, schedule_id=second)
        confirm()
        visit.refresh_from_db()
        self.assertEqual(visit.schedule_id, second)
        ask("取消", "cancel_appointment", appointment_id=visit.pk)
        confirm()
        visit.refresh_from_db()
        self.assertEqual(visit.status, "cancelled")
        self.assertTrue(visit.schedule.is_available)
        policy = ask("我的保单", "get_my_policy")["data"][0]
        ask("提交模拟理赔", "submit_claim", policy_id=policy["id"], treatment_type="GP",
            treatment_date=timezone.localdate().isoformat(), invoice_reference="DEMO-FLOW",
            claim_amount="65.00", paid_in_full=True)
        self.assertFalse(Claim.objects.filter(invoice_reference="DEMO-FLOW").exists())
        claim = confirm()
        self.assertEqual(Claim.objects.get(invoice_reference="DEMO-FLOW").claim_number,
                         claim["claim_number"])
        self.assertEqual(ask("进度", "get_claim_status", claim_number=claim["claim_number"])
                         ["data"][0]["status"], "submitted")
        self.assertNotIn(os.environ["DEMO_PASSWORD"], str(model.seen))
        self.assertNotIn("Bearer ", str(model.seen))

    def test_streamlit_confirmation(self):
        from streamlit.testing.v1 import AppTest

        call_command("seed_demo_data")
        slot = Schedule.objects.filter(is_available=True, start_time__hour=14).first()
        model = ScriptedModel(responses=[
            AIMessage(content="", tool_calls=[{"name": "create_appointment",
                                               "args": {"schedule_id": slot.pk}, "id": "book"}]),
            AIMessage(content="模拟回复"),
        ])
        settings = {"DASHSCOPE_API_KEY": "test", "OSHC_API_URL": self.live_server_url + "/api/v1"}
        with patch.dict(os.environ, settings), patch("agent.react_agent.ChatModelFactory.generator",
                                                    return_value=model), patch("agent.react_agent.RagSummarizeService"):
            ui = AppTest.from_file(str(PROJECT / "app.py"), default_timeout=20).run()
            ui.button(key="sign_in").click().run()
            self.assertFalse(ui.exception)
            ui.text_input[0].set_value("demo_patient_001")
            ui.text_input[1].set_value(os.environ["DEMO_PASSWORD"])
            next(b for b in ui.button if b.label == "登录模拟账户").click().run()
            self.assertFalse(ui.exception)
            ui.chat_input[0].set_value(f"选择模拟排班 {slot.pk}").run()
            self.assertFalse(ui.exception)
            self.assertFalse(Appointment.objects.filter(schedule=slot).exists())
            next(b for b in ui.button if b.label == "确认创建预约").click().run()
            self.assertFalse(ui.exception)
            record = Appointment.objects.get(schedule=slot)
            self.assertIn(f"编号 {record.pk}", ui.session_state.messages[-1]["content"])
            ui.session_state.insurance_api.close()

    def test_patient_portal(self):
        from tempfile import TemporaryDirectory

        from streamlit.testing.v1 import AppTest
        from rag.local_embeddings import LocalPolicyEmbeddings
        from rag.rag_service import RagSummarizeService
        from rag.vector_store import VectorStoreService

        call_command("seed_demo_data")
        day = Schedule.objects.order_by("date").first().date.isoformat()
        model = ScriptedModel(responses=[
            AIMessage(content="", tool_calls=[{"name": "search_insurance_knowledge",
                      "args": {"plan": "plus", "query": "GP 理赔材料"}, "id": "policy"}]),
            AIMessage(content="请提供逐项发票与付款凭证。"),
            AIMessage(content="", tool_calls=[{"name": "find_gp_options",
                      "args": {"day": day, "period": "afternoon"}, "id": "gp"}]),
            AIMessage(content="已查询。"),
        ])
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        rag = RagSummarizeService(VectorStoreService(LocalPolicyEmbeddings(), temp.name))
        env = {"DASHSCOPE_API_KEY": "test", "OSHC_API_URL": self.live_server_url + "/api/v1"}
        with patch.dict(os.environ, env), patch("agent.react_agent.ChatModelFactory.generator",
                                               return_value=model), patch("agent.react_agent.RagSummarizeService",
                                                                         return_value=rag):
            ui = AppTest.from_file(str(PROJECT / "app.py"), default_timeout=30).run()

            def press(label):
                self.assertFalse(ui.exception)
                next(b for b in ui.button if b.label == label).click().run()
                self.assertFalse(ui.exception)

            ui.button(key="sign_in").click().run()
            self.assertFalse(ui.exception)
            ui.text_input[0].set_value("demo_patient_001")
            ui.text_input[1].set_value(os.environ["DEMO_PASSWORD"])
            press("登录模拟账户")
            ui.number_input[0].set_value(-33.87)
            ui.number_input[1].set_value(151.207)
            press("授权查询")
            ui.chat_input[0].set_value("Plus 计划 GP 理赔材料？").run()
            self.assertTrue(ui.session_state.messages[-1]["citations"])
            ui.chat_input[0].set_value(f"查附近 {day} 下午的 GP").run()
            self.assertFalse(ui.exception)
            self.assertTrue(ui.session_state.messages[-1]["steps"])
            before = Appointment.objects.count()
            press("预约")
            pending = ui.session_state.insurance_api.confirmation.pending
            chosen = json.loads(pending.preview)["selected"]
            self.assertIn("consultation_fee", chosen)
            self.assertEqual(Appointment.objects.count(), before)
            press("确认创建预约")
            record = Appointment.objects.get(schedule_id=chosen["id"])
            self.assertEqual(record.patient.username, "demo_patient_001")
            ui.radio[0].set_value("My Appointments").run()
            self.assertFalse(ui.exception)
            ui.toggle[0].set_value(True).run()
            press("核对改期")
            press("确认预约改期")
            record.refresh_from_db()
            self.assertNotEqual(record.schedule_id, chosen["id"])
            press("取消预约")
            self.assertEqual(Appointment.objects.get(pk=record.pk).status, "pending")
            press("确认取消预约")
            record.refresh_from_db()
            self.assertEqual(record.status, "cancelled")
            ui.radio[0].set_value("My Policy").run()
            self.assertFalse(ui.exception)
            self.assertTrue(any("DEMO-P0001" in c.value for c in ui.caption))
            ui.radio[0].set_value("My Claims").run()
            self.assertFalse(ui.exception)
            ui.text_input[0].set_value("DEMO-C0001").run()
            self.assertTrue(any("DEMO-C0001" in m.value for m in ui.markdown))
            press("退出模拟账户")
            self.assertNotIn("insurance_api", ui.session_state)
            self.assertEqual(ui.session_state.messages, [])
