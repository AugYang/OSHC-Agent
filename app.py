import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st
from dotenv import load_dotenv

from ui.appointments import appointments, confirmation, doctor_cards
from ui.insurance import claims, policies
from ui.layout import header, navigation, welcome
from ui.steps import show_steps, tool_label
from utils.logger_handler import logger


LABELS = {"zh": "中文", "en": "English", "auto": "Auto"}


def apply_language_selection():
    if "agent" in st.session_state:
        st.session_state.agent.language_mode = st.session_state.language_selector


def safe_text(content):
    content = re.sub(r"<(?:think|analysis)>.*?(?:</(?:think|analysis)>|$)", "", content, flags=re.S | re.I)
    return re.sub(r"(?i)(?:Bearer\s+)?eyJ[\w-]+\.[\w-]+\.[\w-]+|sk-[A-Za-z0-9_-]{16,}", "[已隐藏]", content)


def queue_question(example=None):
    prompt = example or st.session_state.claim_chat
    if prompt and prompt.strip():
        st.session_state.pending_prompt = safe_text(prompt.strip())


def message(item, index, english):
    if item["role"] == "user":
        with st.container(horizontal_alignment="right"):
            with st.container(key=f"outgoing_{index}"):
                st.text(safe_text(item["content"]))
        return
    with st.chat_message("assistant", avatar=":material/health_and_safety:"):
        show_steps(item.get("steps"), english)
        st.write(safe_text(item["content"]))
        sources = item.get("clinic_sources")
        if sources:
            count = sum(bool(urls) for _, urls in sources)
            title = (f"Clinic sources · {count} of {len(sources)} clinics" if english else
                     f"诊所资料来源 · {count}/{len(sources)} 家找到相关网页")
            with st.expander(title, type="compact"):
                for clinic, urls in sources:
                    st.text(clinic)
                    if urls:
                        st.markdown(" · ".join(
                            f"[{n}. {urlsplit(url).hostname.removeprefix('www.')}]({url})"
                            for n, url in enumerate(urls, 1)
                        ))
                    else:
                        st.caption("No matching page found" if english else "未找到可对应的网页")
        if item.get("citations"):
            with st.expander("条款来源 · Sources"):
                for title, chapter, source in dict.fromkeys(item["citations"]):
                    st.text(f"{title} · {chapter}  {source}")


def chat(api):
    agent = st.session_state.get("agent")
    if agent:
        st.session_state.language_selector = agent.language_mode
    st.session_state.setdefault("language_selector", "auto")
    with st.container(horizontal_alignment="center"):
        mode = st.segmented_control("Reply language / 回复语言", list(LABELS), format_func=LABELS.get,
                                    selection_mode="single", required=True, key="language_selector",
                                    label_visibility="collapsed", on_change=apply_language_selection)
    english = mode == "en"
    prompt = st.session_state.pop("pending_prompt", None)
    if prompt:
        st.session_state.pop("cards", None)
        st.session_state.messages.append({"role": "user", "content": prompt})
    empty = not st.session_state.messages
    if empty:
        welcome(english, api is None)
    for index, item in enumerate(st.session_state.messages):
        message(item, index, english)
    if not os.getenv("DASHSCOPE_API_KEY"):
        st.info("请配置 DASHSCOPE_API_KEY 并重启应用以使用智能对话。")
        return
    placeholder = "Ask about cover, claims or appointments" if english else "输入保险、理赔或预约问题…"
    if empty:
        with st.container(key="composer"):
            st.chat_input(placeholder, key="claim_chat", on_submit=queue_question)
        examples = [
            ("health_and_safety", "What does Plus cover for a GP visit?" if english else "Plus 计划看 GP 怎么报销？"),
            ("stethoscope", "Find a GP tomorrow afternoon" if english else "帮我找明天下午有空的 GP"),
            ("receipt_long", ("Check my claims" if english else "查查我的理赔进度") if api else
             ("What do I need for a claim?" if english else "理赔需要哪些材料？")),
        ]
        with st.container(key="examples", horizontal=True, horizontal_alignment="center"):
            for icon, example in examples:
                st.button(example, icon=f":material/{icon}:", on_click=queue_question, args=(example,))
    else:
        st.chat_input(placeholder, key="claim_chat", on_submit=queue_question, disabled=bool(prompt))
    if prompt:
        with st.chat_message("assistant", avatar=":material/health_and_safety:"):
            progress = st.empty()

            def show_tool(name):
                label = tool_label(name, english) if name else ("Checking" if english else "正在查询")
                progress.markdown(f"{label}…")

            show_tool(None)
            try:
                if agent is None:
                    from agent.react_agent import ReactAgent

                    agent = ReactAgent(insurance_api=api) if api else ReactAgent()
                    agent.language_mode = mode
                    st.session_state.agent = agent
                reply = "".join(agent.execute_stream(prompt, on_tool=show_tool))
                progress.empty()
                info = agent.presentation
                if api and info.get("rows"):
                    st.session_state.cards = (info["kind"], info["rows"])
                    if info.get("cards_only"):
                        count = len({row.get("doctor", row["id"]) for row in info["rows"]})
                        reply = (f"Found {count} demo clinicians. Select a time to review your booking."
                                 if english or (mode == "auto" and not re.search(r"[\u3400-\u9fff]", prompt))
                                 else f"查到 {count} 位模拟医生。选择时段后可核对预约信息。")
                if api and info.get("kind") == "find_gp_options" and info.get("rows"):
                    reply = f"{api.location_name or '已授权位置'} · {api.booking.radius_km:g} km · {api.booking.language or 'Any language'}\n\n" + reply
                st.session_state.messages.append(
                    {"role": "assistant", "content": safe_text(reply) or "暂未获得答复。",
                     "steps": info["steps"], "citations": info["citations"],
                     "clinic_sources": info.get("clinic_sources")},
                )
            except Exception as exc:
                logger.warning("OSHC request failed: %s", type(exc).__name__)
                if api:
                    api.confirmation.discard()
                st.session_state.messages.append({
                    "role": "assistant", "content": "Please try again later." if english else "客服暂时无法响应，请稍后重试。"
                })
        st.rerun()
    if api and st.session_state.get("cards"):
        doctor_cards(api, st.session_state.cards)


st.set_page_config(page_title="Independent OSHC Agent Prototype", page_icon=":material/health_and_safety:",
                   layout="wide")
load_dotenv(Path(__file__).resolve().with_name(".env"))
st.session_state.setdefault("messages", [])
api = st.session_state.get("insurance_api")
header(api is None)
st.html("""<div class="disclaimer">Independent OSHC Agent Prototype · Demo Data /
Not Connected to Bupa Production Systems<br>仅使用模拟数据，请勿输入真实个人资料。</div>""")
if not api:
    chat(None)
else:
    page = navigation(api)
    if "notice" in st.session_state:
        st.info(st.session_state.pop("notice"))
    if api.confirmation.pending:
        confirmation(api)
    elif page == "Assistant":
        chat(api)
    elif page == "My Policy":
        policies(api)
    elif page == "My Appointments":
        appointments(api)
    elif page == "My Claims":
        claims(api)
