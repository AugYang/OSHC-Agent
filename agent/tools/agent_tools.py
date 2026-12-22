import re
from typing import Literal

from langchain.tools import ToolRuntime, tool
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from agent.booking_skill import load_gp_booking_followup
from agent.clients.booking import MockBookingProvider
from agent.clients.medical_api import MedicalAPI
from agent.tools.medical import medical_tools
from agent.claims import ClaimStore, SupportContext
from agent.gp_appointments import find_clinics
from agent.clinic_details import enrich_directory
from agent.gp_review import review_candidates
from agent.tools.walking_route import get_clinic_walking_route
from agent.language import LanguageMode
from agent.tools.tavily_gp import find_dermatologists, search_oshc_gp_web, web_search_enabled
from rag.rag_service import RagSummarizeService


def build_tools(rag: RagSummarizeService, claims: ClaimStore | MedicalAPI, review_model=None):
    @tool
    def search_policy(query: str, plan: Literal["essential", "standard", "plus", "shared"]) -> str:
        """按已确认的计划检索中文保单。query 必须是中文检索词，保留 GP 等服务术语。"""
        return rag.rag_summarize(query, plan)

    @tool
    def get_claim_status(claim_number: str, runtime: ToolRuntime[SupportContext]) -> str:
        """用用户明确提供的理赔编号查询当前演示会员的状态和下一步。"""
        return claims.lookup(runtime.context.member_id, claim_number)

    @tool
    def set_language_preference(mode: LanguageMode, runtime: ToolRuntime[SupportContext]) -> Command:
        """Set the session reply language on explicit request: zh, en, or auto."""
        return Command(update={
            "language_mode": mode,
            "messages": [ToolMessage(
                content=f"Session language mode set to {mode}.",
                tool_call_id=runtime.tool_call_id,
            )],
        })

    @tool
    def find_oshc_gp_appointments(
        location: str,
        time_preference: str | None = None,
        patient_type: Literal["new", "returning", "unknown"] = "unknown",
        is_unimelb_student: bool | None = None,
        consultation_language: str | None = None,
        clinical_focus: str | None = None,
        excluded_doctors: list[str] | None = None,
        review_fees: bool = False,
    ) -> dict:
        """Find pilot GP clinics for Bupa OSHC and link to their booking pages.

        Use a campus, suburb or postcode, without a street address. Pass the desired
        clinic-local date/time in time_preference if given, even if relative.
        Patient type refers to the clinic. Student eligibility must come from the user.
        For requested consultation language and clinical focus, pass normalized English
        labels, e.g. "Mandarin", "mental health", or "skin cancer".
        Set review_fees only for fee or direct-billing questions. Directory searches
        automatically look up each clinic when enabled; cite sources for the same branch.
        Supply names of doctors the user said to skip in excluded_doctors.
        Results contain published billing information, and where available, distances
        and doctor profiles. Check the provider's booking page for live availability.
        """
        directory = find_clinics(
            location, time_preference, patient_type, is_unimelb_student,
            consultation_language, clinical_focus, excluded_doctors,
        )

        directory = enrich_directory(directory, consultation_language, clinical_focus, review_fees)
        if review_model is None or not (review_fees or consultation_language or clinical_focus):
            return directory
        preferences = {
            "location": location, "time_preference": time_preference, "patient_type": patient_type,
            "is_unimelb_student": is_unimelb_student, "consultation_language": consultation_language,
            "clinical_focus": clinical_focus, "excluded_doctors": excluded_doctors or [],
        }
        postcode = re.search(r"(?<![0-9])[0-9]{4}(?![0-9])", location)
        web = directory.get("web_evidence", {"status": "not_requested"})
        if "web_evidence" not in directory and postcode and web_search_enabled():
            web = search_oshc_gp_web.invoke({
                "postcode": postcode[0], "consultation_language": consultation_language or "",
                "clinical_focus": clinical_focus or "",
            })
        return {
            **directory, "web_evidence": web,
            "reviews": review_candidates(review_model, preferences, directory, web, review_fees=review_fees),
        }

    @tool
    def draft_oshc_clinic_message(
        patient_type: Literal["new", "returning", "unknown"] = "unknown",
        time_preference: str | None = None,
        consultation: Literal["GP", "specialist"] = "GP",
    ) -> str:
        """Draft an English message for the user to copy to a clinic. Never sends it.

        Use a short English clinic-local time preference only when the user gave one.
        Do not include personal details.
        """
        appointment = f"a {consultation} appointment"
        if time_preference and time_preference.strip():
            appointment += f" ({' '.join(time_preference.split())})"

        questions = []
        if patient_type == "new":
            questions.append("Are you accepting new patients for this appointment?")
        elif patient_type == "unknown":
            questions.append("Could you confirm whether this appointment is open to new patients?")
        questions.extend([
            "Can you bill Bupa OSHC directly for this visit?",
            "How much would I pay on the day, including any gap or other fees?",
            "If I need to pay upfront, could you provide an itemised invoice and receipt for a claim?",
        ])
        if consultation == "specialist":
            questions.append("Do I need a referral to book this appointment?")
        return f"Hi, I'd like to book {appointment}. I have Bupa OSHC. {' '.join(questions)} Thank you."

    @tool
    def get_bupa_oshc_claim_guidance(
        payment: Literal["paid_in_full", "direct_billed", "gap_only", "unsure"],
        proof_of_payment: Literal["available", "missing", "unsure"] = "unsure",
    ) -> dict:
        """Give official Bupa OSHC next steps after a real GP visit. Do not pass personal data."""
        if payment == "paid_in_full":
            next_step = "Sign in to myBupa, choose Make a claim, and upload the invoice or receipt."
            if proof_of_payment != "available":
                next_step += " Ask the clinic for an invoice or receipt showing proof of payment if you do not have one."
            next_step += " Supply Australian bank details only through the official claim form."
        elif payment == "direct_billed":
            next_step = "The clinic submits the claim to Bupa. Check with the clinic if you are unsure whether it submitted it."
        elif payment == "gap_only":
            next_step = "Confirm the clinic submitted the claim and whether your payment was the gap. Check with Bupa before lodging anything separately."
        else:
            next_step = "Ask the clinic whether it billed Bupa directly, whether your payment was the full bill or a gap, and request an invoice or receipt."
        return {
            "next_step": next_step,
            "official_source": "https://www.bupa.com.au/health-insurance/oshc/make-a-claim",
        }

    @tool
    def draft_customer_handoff(
        language: Literal["zh", "en"],
        booking_preferences: list[str],
        checked_options: list[str],
        pending_questions: list[str],
        source_urls: list[str],
    ) -> str:
        """Format a copyable support handoff using conversation facts only.

        Include checked clinic or doctor names, verified details and source links, with
        pending questions separately. Exclude identifiers, contact details and symptoms.
        """
        headings = {
            "zh": ("预约条件", "已查选项", "待确认", "资料来源", "暂无"),
            "en": ("Booking preferences", "Options checked", "To confirm", "Sources", "None recorded"),
        }[language]
        sections = []
        for heading, entries in zip(
            headings, (booking_preferences, checked_options, pending_questions, source_urls)
        ):
            lines = [f"- {' '.join(entry.split())}" for entry in entries if entry.strip()]
            sections.append("\n".join([heading, *(lines or [headings[-1]])]))
        return "\n\n".join(sections)

    tools = [
        tool(load_gp_booking_followup), search_policy, get_claim_status, set_language_preference,
        find_oshc_gp_appointments, find_dermatologists, draft_oshc_clinic_message,
        get_bupa_oshc_claim_guidance, draft_customer_handoff, get_clinic_walking_route,
    ]
    if isinstance(claims, MedicalAPI):
        tools.remove(get_claim_status)
        tools.extend(medical_tools(claims, MockBookingProvider(claims), claims.confirmation, rag))

        @tool
        def my_account() -> dict:
            """查询已登录的模拟账号和角色。"""
            return claims.read("me")

        @tool
        def my_policies() -> dict:
            """查询本人模拟保单、编号、计划和生效日期。"""
            return claims.read("policies")

        @tool
        def my_coverage(policy_id: int) -> dict:
            """查询本人模拟保障项目、剩余额度及等待期。"""
            return claims.read(f"policies/{policy_id}/coverage")

        @tool
        def my_eligibility(policy_id: int, date: str, treatment_type: str = "GP",
                           referral: bool = False) -> dict:
            """按悉尼 YYYY-MM-DD 就诊日查询本人模拟资格。专科用 specialist。"""
            return claims.read(f"policies/{policy_id}/eligibility", {
                "date": date, "treatment_type": treatment_type, "referral": referral,
            })

        @tool
        def my_claims() -> dict:
            """查询本人模拟理赔列表及审核历史。"""
            return claims.read("claims")

        tools.extend([my_account, my_policies, my_coverage, my_eligibility, my_claims])
    if web_search_enabled():
        tools.append(search_oshc_gp_web)
    return tools
