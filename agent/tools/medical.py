"""Typed, session-local medical tools for the simulated Django service."""
import json
from datetime import date, time
from decimal import Decimal
from typing import Annotated, Literal
from agent.booking_context import sydney_day

from langchain.tools import tool
from pydantic import Field, PositiveInt

from agent.clients.booking import BookingProvider
from agent.clients.medical_api import result

Text = Annotated[str, Field(min_length=1, max_length=80)]
Radius = Annotated[float, Field(gt=0, le=200)]
Amount = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
Day = date | Literal["today", "tomorrow", "今天", "明天"]
Plan = Literal["essential", "plus"]


def medical_tools(api, provider: BookingProvider, gate, rag):
    context = api.booking

    def nearby(resource, radius, **filters):
        if api.location is None:
            return result("insufficient_data", error="location_required")
        lat, lon = api.location
        return provider.query(resource, latitude=lat, longitude=lon, radius_km=radius, **filters)

    @tool
    def search_nearby_clinics(radius_km: Radius = 10, insurance_plan: Plan | None = None,
                              direct_billing: bool | None = None, specialization: Text = "GP") -> dict:
        """按用户在侧栏授权的位置查附近模拟诊所及距离。缺位置时请用户填写。"""
        return nearby("nearby", radius_km, insurance_plan=insurance_plan,
                      direct_billing=direct_billing, specialization=specialization)

    @tool
    def search_doctors(specialization: Text = "GP", clinic_id: PositiveInt | None = None,
                       language: Text | None = None, insurance_plan: Plan | None = None,
                       direct_billing: bool | None = None, day: Day | None = None,
                       page: PositiveInt = 1) -> dict:
        """按专业、诊所、问诊语言、模拟计划和日期搜索有空位的医生。"""
        context.update(doctor_specialization=specialization, selected_clinic=clinic_id,
                       selected_doctor=None, preferred_date=sydney_day(day) if day else context.preferred_date)
        return provider.query("doctors", specialization=specialization, clinic_id=clinic_id,
                              language=language, insurance_plan=insurance_plan, direct_billing=direct_billing,
                              date=sydney_day(day) if day else None, available=True, page=page)

    @tool
    def check_insurance_billing(clinic_id: PositiveInt, insurance_plan: Plan) -> dict:
        """核对指定模拟诊所与计划的合作及直接结算状态。自付与保险保障分别判断。"""
        for direct in (True, False):
            response = provider.query("clinics", clinic_id=clinic_id, insurance_plan=insurance_plan,
                                      direct_billing=direct)
            if response["status"] == "success":
                return result("success", data={"clinic_id": clinic_id, "plan": insurance_plan,
                                               "direct_billing": direct})
            if response["status"] != "insufficient_data":
                return response
        return result("insufficient_data", error="no_verified_partnership")

    @tool
    def get_available_slots(doctor_id: PositiveInt, day: Day, start_time: time | None = None,
                            end_time: time | None = None) -> dict:
        """查询模拟医生指定悉尼日期、时间范围的可预约号源，返回 schedule id。"""
        window = f"{start_time or ''}/{end_time or ''}"
        context.update(selected_doctor=doctor_id, preferred_date=sydney_day(day), preferred_time_range=window)
        context.invalidate()
        response = provider.query("slots", doctor_id=doctor_id, date=context.preferred_date,
                                  start_time=start_time, end_time=end_time)
        if response["status"] == "success":
            context.remember(response["data"])
            context.selected_clinic = response["data"][0].get("clinic_id")
        return response

    @tool
    def get_my_appointments(page: PositiveInt = 1) -> dict:
        """通过登录会话查询本人的模拟预约、时间与状态。"""
        return provider.query("appointments", page=page)

    @tool
    def get_my_policy() -> dict:
        """读取登录会员的模拟保单、计划、保单号与有效期。"""
        response = api.read("policies")
        if response["status"] == "success":
            active = [p for p in response["data"] if p["active"]]
            if len(active) == 1 and not context.insurance_plan:
                context.insurance_plan = active[0]["rule_key"]
        return response

    @tool
    def check_policy_eligibility(policy_id: PositiveInt, day: Day, treatment_type: Text = "GP",
                                 referral: bool = False) -> dict:
        """按悉尼就诊日期核验本人模拟保障资格和等待期，专科用 specialist。"""
        return api.read(f"policies/{policy_id}/eligibility", {
            "date": sydney_day(day), "treatment_type": treatment_type, "referral": referral,
        })

    @tool
    def get_remaining_coverage(policy_id: PositiveInt) -> dict:
        """查询本人指定模拟保单的各项余额和单次限额。"""
        return api.read(f"policies/{policy_id}/coverage")

    @tool
    def get_claim_status(claim_number: Text) -> dict:
        """按完整模拟理赔编号查询登录会员的理赔进度与历史。"""
        if not claim_number.strip():
            return result("insufficient_data", error="claim_number_required")
        return api.read("claims", {"claim_number": claim_number.strip()})

    @tool
    def search_insurance_knowledge(query: Annotated[str, Field(min_length=1, max_length=500)],
                                   plan: Literal["essential", "standard", "plus", "shared"]) -> dict:
        """从 Chroma 检索模拟条款或指南。用中文检索，不传个人资料或推断个人余额。"""
        try:
            evidence = rag.rag_summarize(query, plan)
        except Exception:
            return result("failure", error="knowledge_unavailable")
        if not evidence or evidence.startswith("未找到该计划"):
            return result("insufficient_data", error="no_evidence")
        return result("success", data=evidence)

    @tool
    def find_gp_options(day: Day | None = None, period: Literal["morning", "afternoon", "all"] | None = None,
                        radius_km: Radius | None = None, language: Text | None = None) -> dict:
        """查附近 OSHC GP 候选。工具自动核验会话位置授权，缺失时返回 location_required。按悉尼日期、本人保单、诊所合作和空位筛选。"""
        visit = sydney_day(day) if day else context.preferred_date
        period = period or context.preferred_time_range or "all"
        language = language or context.language
        if language and language.lower() in ("中文", "普通话", "国语", "chinese", "mandarin"):
            language = "Mandarin"
        radius_km = radius_km or context.radius_km
        context.update(preferred_date=visit, preferred_time_range=period, language=language,
                       radius_km=radius_km, doctor_specialization="GP")
        context.invalidate()
        if api.location is None:
            return result("insufficient_data", error="location_required")
        if not visit:
            return result("insufficient_data", error="date_required")
        try:
            date.fromisoformat(visit)
        except ValueError:
            return result("insufficient_data", error="date_required")
        policies = get_my_policy.invoke({})
        if policies["status"] != "success":
            return policies
        plans = {p["rule_key"] for p in policies["data"]
                 if p["status"] == "active" and p["start_date"] <= visit <= p["end_date"]}
        if len(plans) != 1:
            return result("insufficient_data", error="select_valid_plan")
        plan = plans.pop()
        context.insurance_plan = plan
        hours = {"morning": {"end_time": "12:00"}, "afternoon": {"start_time": "12:00"}, "all": {}}
        if "/" in period:
            start, end = period.split("/")
            hours[period] = {"start_time": start or None, "end_time": end or None}
        filters = dict(date=visit, insurance_plan=plan, specialization="GP", language=language,
                       doctor_id=context.selected_doctor, available=True, **hours[period])
        clinics = nearby("nearby", radius_km, **filters)
        if clinics["status"] != "success":
            return clinics
        options = []
        for clinic in clinics["data"][:3]:
            doctors = provider.query("doctors", clinic_id=clinic["id"], **filters)
            if doctors["status"] != "success":
                return doctors
            billing = check_insurance_billing.invoke({"clinic_id": clinic["id"], "insurance_plan": plan})
            if billing["status"] != "success":
                return billing
            matches = [d for d in doctors["data"] if d["id"] != context.excluded_doctor]
            for doctor in matches[:2]:
                slots = provider.query("slots", doctor_id=doctor["id"], date=visit, **hours[period])
                if slots["status"] == "insufficient_data":
                    continue
                if slots["status"] != "success":
                    return slots
                for slot in slots["data"][:2]:
                    options.append({**slot, **billing["data"], "distance_km": clinic["distance_km"]})
            if len(options) >= 4:
                break
        context.remember(options)
        return result("success" if options else "insufficient_data", data=options)

    def booking(action, args):
        def preview():
            details = {}
            if "appointment_id" in args:
                old = provider.query("appointment", appointment_id=args["appointment_id"])
                if old["status"] != "success":
                    return old
                visit = old["data"]
                if visit["status"] not in ("pending", "accepted"):
                    return result("conflict", error="invalid_status")
                details.update(previous=visit["schedule"], expected_updated_at=visit["updated_at"])
            if "schedule_id" in args:
                if context.refresh_required:
                    return result("insufficient_data", error="refresh_slots")
                if context.candidates and args["schedule_id"] not in {s["id"] for s in context.candidates}:
                    return result("conflict", error="slot_not_in_current_options")
                slots = provider.query("slots", schedule_id=args["schedule_id"])
                if slots["status"] == "insufficient_data":
                    return result("conflict", error="slot_unavailable")
                if slots["status"] != "success":
                    return slots
                details["selected"] = slots["data"][0]
            return result("success", data=details)

        def commit(item):
            payload = dict(args)
            previous = json.loads(item.preview).get("expected_updated_at")
            if previous:
                payload["expected_updated_at"] = previous
            return provider.commit(action, payload, item.key)

        return gate.request(action, args, preview, commit)

    @tool
    def create_appointment(schedule_id: PositiveInt,
                           symptoms: Annotated[str, Field(max_length=2000)] = "") -> dict:
        """为已选模拟排班申请预约确认。只有界面确认后提交并返回后端编号。"""
        return booking("create_appointment", {"schedule_id": schedule_id, "symptoms": symptoms})

    @tool
    def cancel_appointment(appointment_id: PositiveInt) -> dict:
        """请求取消本人的指定模拟预约，需界面确认。"""
        return booking("cancel_appointment", {"appointment_id": appointment_id})

    @tool
    def reschedule_appointment(appointment_id: PositiveInt, schedule_id: PositiveInt) -> dict:
        """请求将本人模拟预约改至新排班，需界面确认。"""
        return booking("reschedule_appointment", {"appointment_id": appointment_id, "schedule_id": schedule_id})

    @tool
    def submit_claim(policy_id: PositiveInt, treatment_type: Literal["GP", "specialist"],
                     treatment_date: date, invoice_reference: Annotated[str, Field(min_length=1, max_length=64)],
                     claim_amount: Amount, paid_in_full: bool, referral: bool = False) -> dict:
        """申请模拟理赔确认。需要本人保单、全额付款、单项诊察费 AUD、发票标识和就诊日。"""
        if not paid_in_full:
            return result("insufficient_data", error="full_payment_required")
        args = dict(policy_id=policy_id, treatment_type=treatment_type, treatment_date=treatment_date.isoformat(),
                    invoice_reference=invoice_reference, claim_amount=str(claim_amount),
                    paid_in_full=paid_in_full, referral=referral)

        def preview():
            check = check_policy_eligibility.invoke(dict(policy_id=policy_id, day=treatment_date,
                                                         treatment_type=treatment_type, referral=referral))
            if check["status"] == "success" and not check["data"]["eligible"]:
                return result("failure", error=check["data"]["reason"])
            return check

        return gate.request("submit_claim", args, preview,
                            lambda item: api.write("claims", {**args, "confirm": True}))

    writes = [create_appointment, cancel_appointment, reschedule_appointment, submit_claim]
    gate.tools = {t.name: t for t in writes}
    tools = [search_nearby_clinics, search_doctors, check_insurance_billing, get_available_slots,
             get_my_appointments, get_my_policy, check_policy_eligibility, get_remaining_coverage,
             get_claim_status, search_insurance_knowledge, find_gp_options, *writes]
    for item in tools:
        item.handle_validation_error = lambda exc: '{"status":"insufficient_data","error":"invalid_arguments"}'
    return tools
