from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from ui.layout import records


def policies(api):
    st.subheader("My Policy")
    for policy in records(api, "policies") or []:
        with st.container(border=True):
            st.badge("Demo · " + ("生效中" if policy["active"] else "未生效"), color="green" if policy["active"] else "gray")
            st.subheader(policy["plan"], anchor=False)
            st.caption("保单号码 · " + policy["policy_number"])
            left, right = st.columns(2)
            left.metric("生效日期", policy["start_date"])
            right.metric("截止日期", policy["end_date"])
            for item in records(api, f"policies/{policy['id']}/coverage") or []:
                if not item["covered"]:
                    st.caption(f"{item['treatment_type']} · {item['reason']}")
                    continue
                limit = float(item["period_limit"])
                remaining = float(item["remaining"])
                st.write(f"**{item['treatment_type']}** · 剩余 AUD {remaining:,.2f} / {limit:,.2f}")
                st.progress(remaining / limit if limit else 0.0)
                st.caption(f"单次上限 AUD {item['visit_limit']} · 等待期截止 {item['waiting_until']}")


def claims(api):
    st.subheader("My Claims")
    number = st.text_input("按理赔编号查询", placeholder="DEMO-C0001").strip()
    for claim in records(api, "claims", {"claim_number": number} if number else {}) or []:
        with st.container(border=True):
            st.badge("Demo · " + claim["status"], color="blue")
            st.write(f"**{claim['claim_number']}** · {claim['treatment_type']}")
            st.caption("就诊日期 · " + (claim["treatment_date"] or "未提供"))
            left, right = st.columns(2)
            left.metric("申请金额 · AUD", claim["claim_amount"])
            right.metric("批准金额 · AUD", claim["approved_amount"] or "—")
            with st.expander("审核历史"):
                for event in claim["history"]:
                    dt = datetime.fromisoformat(event["occurred_at"]).astimezone(ZoneInfo("Australia/Sydney"))
                    st.write(f"{dt:%Y-%m-%d %H:%M} Sydney · {event['status']}")
