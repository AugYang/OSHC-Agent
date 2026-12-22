import json
import re

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent.sydney import nearby_turn
from agent.guardrails import directory_reply, safety_reply, slot_reply

from agent.claims import ClaimStore, SupportContext
from agent.context_compression import ContextCompressionAgent
from agent.language import LanguageMode, SupportState, explicit_mode, reply_language
from agent.tools.agent_tools import build_tools
from agent.tools.middleware import monitor_model, monitor_tool, support_prompt
from agent.telemetry import trace, timed
from model.factory import ChatModelFactory
from rag.rag_service import RagSummarizeService
from utils.config_handler import agent_conf
from utils.logger_handler import logger


class ReactAgent:
    RECENT_TURNS = 3
    HISTORY_CHAR_LIMIT = 12000
    HISTORY_TURN_LIMIT = 12

    def __init__(self, model=None, rag=None, compression_model=None, insurance_api=None):
        if model is None:
            model = ChatModelFactory().generator()
        self.compressor = ContextCompressionAgent(
            compression_model if compression_model is not None else model
        )
        self.presentation = {}
        self.medical = insurance_api
        self.summary = ""
        self.history_language = "en"
        self.tools = build_tools(rag if rag is not None else RagSummarizeService(),
                                 insurance_api or ClaimStore(), review_model=model)
        self.agent = create_agent(
            model=model,
            tools=self.tools,
            middleware=[monitor_tool, monitor_model, support_prompt],
            state_schema=SupportState,
            context_schema=SupportContext,
        )
        self.context = SupportContext(member_id="" if insurance_api else agent_conf["demo_member_id"])
        self.history = []
        self.language_mode: LanguageMode = "auto"

    def _compress_history(self):
        keep = self.RECENT_TURNS * 2
        if len(self.history) <= keep:
            return
        size = len(self.summary) + sum(len(message.text) for message in self.history)
        if size < self.HISTORY_CHAR_LIMIT and len(self.history) < self.HISTORY_TURN_LIMIT * 2:
            return

        older = self.history[:-keep]
        try:
            summary = self.compressor.summarize(self.summary, older)
        except Exception as exc:
            logger.warning("上下文压缩失败，保留历史：%s", type(exc).__name__)
            return
        self.history_language = reply_language({
            "messages": older, "language_mode": "auto", "history_language": self.history_language,
        })
        self.summary = summary
        self.history = self.history[-keep:]

    def _refresh(self, context):
        tools = {tool.name: tool for tool in self.tools}
        if context.selected_doctor and context.doctor_specialization != "GP":
            window = context.preferred_time_range or "all"
            params = {"morning": {"end_time": "12:00"}, "afternoon": {"start_time": "12:00"}}
            if "/" in window:
                start, end = window.split("/")
                params[window] = {"start_time": start or None, "end_time": end or None}
            return tools["get_available_slots"].invoke({
                "doctor_id": context.selected_doctor, "day": context.preferred_date,
                **params.get(window, {}),
            })
        return tools["find_gp_options"].invoke({})

    def _present(self, message):
        # Keep tool inputs, private messages and full evidence out of the UI state.
        name = message.name
        try:
            payload = json.loads(message.text)
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        self.presentation["steps"].append((name, payload.get("status", message.status)))
        if name == "find_oshc_gp_appointments":
            evidence = payload.get("web_evidence", {})
            if "with_sources" in evidence:
                self.presentation["steps"].append(("clinic_details", evidence["status"]))
                self.presentation["clinic_sources"] = [
                    (c["name"], [s["url"] for s in c.get("sources", [])])
                    for c in payload["clinics"]
                ]
        if name in ("search_policy", "search_insurance_knowledge"):
            evidence = payload.get("data", message.text)
            if isinstance(evidence, str):
                for title, section, source in re.findall(
                    r"【([^】\n]+?) · ([^】\n]+)】(?: \(([a-z_]+\.md)\))?", evidence
                ):
                    self.presentation["citations"].append((title, section, source))
        if name in ("search_doctors", "get_available_slots", "find_gp_options"):
            self.presentation["kind"] = name
            self.presentation["rows"] = payload.get("data") or []

    def execute_stream(self, query: str, *, on_tool=None):
        with trace():
            yield from self._execute(query, on_tool)

    def _execute(self, query, on_tool):
        self.presentation = {"steps": [], "citations": []}
        if self.medical:
            self.medical.confirmation.discard()
        self.language_mode = explicit_mode(query, self.language_mode)
        zh = reply_language({"messages": self.history + [HumanMessage(content=query)],
                             "language_mode": self.language_mode,
                             "history_language": self.history_language}) == "zh"
        immediate = safety_reply(query, zh)
        booking = self.medical.booking if self.medical else None
        if booking and not immediate:
            def find(day):
                name = "find_gp_options"
                if on_tool:
                    on_tool(name)
                with timed("tool", name):
                    response = next(t for t in self.tools if t.name == name).invoke({"day": day})
                self.presentation.update(kind=name, rows=response.get("data") or [], cards_only=True,
                                         steps=[(name, response["status"])])
                return response

            immediate = nearby_turn(self.medical, query, zh, find)
            if not immediate and (booking.candidates or booking.preferred_date or booking.doctor_specialization):
                had_options = bool(booking.candidates)
                if not re.search(r"理赔|保单|eligibility|claim|policy", query, re.I):
                    booking.revise(query)
                if (had_options and booking.refresh_required and booking.preferred_date
                        and not re.search(r"同时|另外|以及|和.*(?:保单|理赔)|\band\b", query, re.I)):
                    with timed("tool", "refresh_slots"):
                        refreshed = self._refresh(booking)
                    self.presentation.update(kind="get_available_slots", rows=refreshed.get("data", []))
                    self.presentation["steps"].append(("get_available_slots", refreshed["status"]))
                    self.presentation["cards_only"] = True
                    immediate = slot_reply(refreshed, zh)
        if immediate:
            self.history.extend([HumanMessage(content=query), AIMessage(content=immediate)])
            yield immediate
            return
        self._compress_history()
        messages = [*self.history, HumanMessage(content=query)]
        previous_count = len(messages)
        final_reply = ""
        for state in self.agent.stream(
            {"messages": messages, "language_mode": self.language_mode,
             "history_language": self.history_language, "history_summary": self.summary,
             "booking_context": booking.snapshot() if booking else {}},
            stream_mode="values",
            context=self.context,
        ):
            self.language_mode = state["language_mode"]
            messages = state["messages"]
            if len(messages) <= previous_count:
                continue
            for output in messages[previous_count:]:
                if on_tool and isinstance(output, AIMessage):
                    for call in output.tool_calls:
                        on_tool(call["name"])
                if isinstance(output, ToolMessage):
                    self._present(output)
            previous_count = len(messages)
            latest = messages[-1]
            if isinstance(latest, AIMessage) and not latest.tool_calls and latest.text:
                final_reply = latest.text
                zh = reply_language(state) == "zh"
                outputs = [m for m in messages[len(self.history) + 1:] if isinstance(m, ToolMessage)]
                slots = [m for m in outputs if m.name in ("find_gp_options", "get_available_slots")]
                directory = [m for m in outputs if m.name in (
                    "search_doctors", "search_nearby_clinics", "get_my_appointments"
                )]
                if self.medical and self.medical.confirmation.pending:
                    final_reply = ("模拟操作待确认，请核对下方信息并点击确认或放弃。" if zh else
                                   "Review the simulated action below, then confirm or discard it.")
                elif slots:
                    self.presentation["cards_only"] = len(outputs) == len(slots)
                    rendered = slot_reply(json.loads(slots[-1].text), zh)
                    final_reply = rendered if len(outputs) == len(slots) else final_reply + "\n\n" + rendered
                elif directory and len(directory) == len(outputs):
                    self.presentation["cards_only"] = len(directory) == 1
                    final_reply = "\n\n".join(directory_reply(m.name, json.loads(m.text), zh)
                                              for m in directory)
                elif any("未找到该计划" in m.text or "no_evidence" in m.text or "untrusted_content" in m.text for m in outputs):
                    final_reply = ("未找到可靠条款证据，请人工核实。" if zh else
                                   "No reliable policy evidence was found. Please verify with support.")
                elif booking and re.search(r"预约成功|已成功预约|预约编号|appointment (?:confirmed|booked)|booking ID",
                                           final_reply, re.I) and not any(m.name == "get_my_appointments" for m in outputs):
                    final_reply = ("请查询我的预约核实状态。" if zh else "Check My Appointments to verify the status.")
                yield final_reply
        if final_reply:
            self.history = [*self.history, HumanMessage(content=query), AIMessage(content=final_reply)]
