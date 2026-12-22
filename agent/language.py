import re
from typing import Literal, NotRequired

from langchain.agents import AgentState
from langchain_core.messages import HumanMessage


LanguageMode = Literal["zh", "en", "auto"]


class SupportState(AgentState):
    language_mode: LanguageMode
    history_language: NotRequired[Literal["zh", "en"]]
    booking_context: NotRequired[dict]
    history_summary: NotRequired[str]


def reply_language(state: SupportState) -> Literal["zh", "en"]:
    mode = state["language_mode"]
    if mode != "auto":
        return mode

    for message in reversed(state["messages"]):
        if isinstance(message, HumanMessage):
            if re.search(r"[\u3400-\u9fff]", message.text):
                return "zh"
            # A bare claim number carries no language preference.
            if re.fullmatch(r"(?:CLM-\d+|DEMO-[A-Z0-9-]+|#?\d+|GP|Plus|Essential|Standard)", message.text.strip(), re.IGNORECASE):
                continue
            return "en"
    return state.get("history_language", "en")


def explicit_mode(text: str, current: LanguageMode) -> LanguageMode:
    """Only direct requests at the start of a turn may override the session mode."""
    match = re.match(
        r"^\s*(?:请|please\s+)?(?:切换(?:成|到|为)?|改用|用|"
        r"switch to |(?:reply|respond|answer) in )(中文|英文|英语|english|chinese)(?:模式|回复|回答)?[。！.,，!\s]*$",
        text, re.I,
    )
    if match:
        return "zh" if match[1].lower() in ("中文", "chinese") else "en"
    if re.fullmatch(r"(?:请)?恢复自动(?:语言)?模式[。！]?|switch to auto[.!]?", text.strip(), re.I):
        return "auto"
    return current
