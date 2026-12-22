import json
from datetime import datetime
from itertools import groupby
from zoneinfo import ZoneInfo

import streamlit as st

from ui.layout import records

ACTIONS = {"create_appointment": "创建预约", "cancel_appointment": "取消预约",
           "reschedule_appointment": "预约改期", "submit_claim": "提交理赔"}


def propose(api, action, **params):
    if not api.confirmation.tools:
        from agent.clients.booking import MockBookingProvider
        from agent.tools.medical import medical_tools

        medical_tools(api, MockBookingProvider(api), api.confirmation, None)
    response = api.confirmation.tools[action].invoke(params)
    if response["status"] == "confirmation_required":
        st.rerun()
    st.warning("无法准备此操作，请刷新并重新选择可用时段。")


def fee(slot):
    billing = "支持直接结算，仍可能有差额" if slot["direct_billing"] else "未确认直接结算，可能需先付款"
    st.write(f"**AUD {slot['consultation_fee']}** · {billing}")


def time_label(slot):
    return f"{slot['date']}  {slot['start_time'][:5]}–{slot['end_time'][:5]}"


def confirmation(api):
    pending = api.confirmation.pending
    details = json.loads(pending.preview)
    args = json.loads(pending.arguments)
    label = ACTIONS[pending.action]
    st.subheader("确认" + label, anchor=False)
    with st.container(border=True):
        st.badge("DEMO · 仅本地模拟", color="orange")
        for field, title in (("previous", "原预约"), ("selected", "所选时段")):
            if field in details:
                slot = details[field]
                st.caption(title + " · 悉尼时间")
                st.markdown(f"**{time_label(slot)}**")
                st.write(slot["doctor_name"], " · ", slot["specialization"])
                st.caption(f"{slot['clinic_name']}  /  Room {slot['room_number']}")
                fee(slot)
        if args.get("symptoms"):
            st.text(args["symptoms"])
        if pending.action == "submit_claim":
            st.write(f"保单 #{args['policy_id']} · {args['treatment_type']} · {args['treatment_date']}")
            st.write(f"发票 {args['invoice_reference']} · AUD {args['claim_amount']}")
            st.caption("已全额支付 · " + ("有转诊" if args["referral"] else "无转诊"))
        else:
            st.caption("费用为模拟咨询费，最终个人负担取决于保单和结算结果。")
        left, right = st.columns(2)
        if right.button("放弃操作", key="discard_" + pending.key, width="stretch"):
            api.confirmation.discard()
            st.rerun()
        if left.button("确认" + label, key="confirm_" + pending.key, type="primary", width="stretch"):
            outcome = api.confirmation.confirm(api.session, pending.key)
            if outcome["status"] == "success":
                record = outcome["data"]
                number = record.get("claim_number", record["id"])
                text = f"Demo · 本地模拟{label}已提交，编号 {number}，状态 {record['status']}。"
                text += record.get("warning", "")
            else:
                api.confirmation.discard()
                text = "Demo · 未取得成功回执，请先查询记录，再决定是否重试。"
            st.session_state.pop("cards", None)
            st.session_state.messages.append({"role": "assistant", "content": text})
            if "agent" in st.session_state:
                from langchain_core.messages import AIMessage, HumanMessage

                st.session_state.agent.history.extend([
                    HumanMessage(content="已在应用内确认该操作。"), AIMessage(content=text),
                ])
            if st.session_state.page != "Assistant":
                st.session_state.notice = text
            st.rerun()


def doctor_cards(api, cards):
    kind, rows = cards
    if kind == "search_doctors":
        groups = [(d["id"], [], d.get("distance_km")) for d in rows]
    else:
        ordered = sorted(rows, key=lambda s: (s.get("distance_km", 0), s["doctor"]))
        groups = []
        for doctor, slots in groupby(ordered, key=lambda s: s["doctor"]):
            choices = list(slots)
            groups.append((doctor, choices, choices[0].get("distance_km")))
    start = 0
    if len(groups) > 4:
        start = 4 * (st.number_input("医生列表页码", 1, (len(groups)+3)//4, 1) - 1)
    for doctor, slots, distance in groups[start:start+4]:
        if not slots:
            params = {"doctor_id": doctor}
            if api.booking.preferred_date:
                params["date"] = api.booking.preferred_date
            slots = records(api, "schedules/available", params)
            if not slots:
                continue
        if distance is None and api.location:
            lat, lon = api.location
            location = api.read(f"doctors/{doctor}", {"latitude": lat, "longitude": lon, "radius_km": 20000})
            if location["status"] == "success":
                distance = location["data"]["distance_km"]
        with st.container(border=True):
            info, price = st.columns([3, 2])
            info.badge("Demo · " + slots[0]["specialization"], color="green")
            info.subheader(slots[0]["doctor_name"], anchor=False)
            info.caption(slots[0]["clinic_name"])
            price.caption(f"距授权位置 {distance:.2f} km" if distance is not None else "距离未知 · 可在侧栏授权位置")
            chosen = st.selectbox("可预约时段 · Sydney", slots, format_func=time_label,
                                  key=f"slot_{doctor}_{slots[0]['id']}")
            with price:
                fee(chosen)
            if st.button("预约", key=f"book_{doctor}", type="primary", width="stretch"):
                api.booking.remember(slots)
                propose(api, "create_appointment", schedule_id=chosen["id"])


def appointments(api):
    st.subheader("My Appointments")
    st.caption("Demo · 悉尼当地时间")
    page = st.session_state.get("visit_page", 1)
    response = api.read("appointments", {"page": page})
    if response["status"] == "failure":
        st.warning("无法读取预约，请检查登录状态。")
    if not response.get("data"):
        st.info("暂无模拟预约。")
    for visit in response.get("data", []):
        pk = visit["id"]
        slot = visit["schedule"]
        with st.container(border=True):
            st.badge("Demo · " + visit["status"], color="blue")
            st.markdown(f"**{time_label(slot)}**")
            st.write(f"{slot['doctor_name']} · {slot['specialization']} · {slot['clinic_name']}")
            with st.expander(f"预约详情 · #{pk}"):
                st.caption(f"Room {slot['room_number']}")
                fee(slot)
                for key in ("symptoms", "notes"):
                    if visit[key]:
                        st.text(visit[key])
            if visit["status"] not in ("pending", "accepted"):
                continue
            left, right = st.columns(2)
            if right.button("取消预约", key=f"cancel_{pk}", width="stretch"):
                propose(api, "cancel_appointment", appointment_id=pk)
            if left.toggle("修改预约时间", key=f"move_{pk}"):
                today = datetime.now(ZoneInfo("Australia/Sydney")).date()
                date = st.date_input("新的就诊日期", value=max(today, datetime.fromisoformat(slot["date"]).date()),
                                     min_value=today, key=f"date_{pk}")
                options = records(api, "schedules/available", {"doctor_id": slot["doctor"], "date": str(date)})
                if options:
                    choice = st.selectbox("新时段", options, format_func=time_label, key=f"new_{pk}_{date}")
                    if st.button("核对改期", key=f"review_{pk}"):
                        api.booking.remember(options)
                        propose(api, "reschedule_appointment", appointment_id=pk, schedule_id=choice["id"])
    if page > 1 and st.button("上一页"):
        st.session_state.visit_page = page - 1
        st.rerun()
    if response.get("has_more") and st.button("下一页"):
        st.session_state.visit_page = page + 1
        st.rerun()
