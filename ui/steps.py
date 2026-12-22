import streamlit as st


TOOLS = {
    "search_policy": ("检索模拟条款", "Search policy"),
    "search_insurance_knowledge": ("检索模拟条款", "Search policy"),
    "find_gp_options": ("匹配附近 GP 与排班", "Match GPs and schedules"),
    "get_available_slots": ("查询可用时段", "Check availability"),
    "search_doctors": ("筛选医生", "Find doctors"),
    "search_nearby_clinics": ("查询附近诊所", "Find nearby clinics"),
    "get_my_policy": ("查询个人保单", "Check policy"),
    "get_my_appointments": ("读取预约", "Check appointments"),
    "get_remaining_coverage": ("核对额度", "Check remaining cover"),
    "get_claim_status": ("查询理赔进度", "Track claim"),
    "check_policy_eligibility": ("核对保险资格", "Check eligibility"),
    "check_insurance_billing": ("核对结算方式", "Check billing"),
    "create_appointment": ("核对预约", "Review booking"),
    "reschedule_appointment": ("核对改期", "Review rescheduling"),
    "cancel_appointment": ("核对取消", "Review cancellation"),
    "submit_claim": ("核对理赔申请", "Review claim"),
    "find_oshc_gp_appointments": ("检索 GP 诊所", "Search GP directory"),
    "clinic_details": ("逐家检索诊所资料", "Search individual clinic profiles"),
    "search_oshc_gp_web": ("检索公开诊所信息", "Search public clinic information"),
    "load_gp_booking_followup": ("查找预约备选方案", "Find booking alternatives"),
    "find_dermatologists": ("查找皮肤科医生", "Find dermatologists"),
    "get_clinic_walking_route": ("查询步行路线", "Check walking route"),
    "draft_oshc_clinic_message": ("起草诊所留言", "Draft clinic message"),
    "get_bupa_oshc_claim_guidance": ("查询理赔指南", "Check claim guidance"),
    "draft_customer_handoff": ("起草转交说明", "Draft handoff"),
    "set_language_preference": ("设置回复语言", "Set reply language"),
    "my_account": ("查询账户", "Check account"),
    "my_policies": ("查询保单", "List policies"),
    "my_coverage": ("查询保障范围", "Check cover"),
    "my_eligibility": ("核对资格", "Check eligibility"),
    "my_claims": ("查询理赔记录", "List claims"),
}

RESULTS = {
    "success": ("已完成", "Completed"),
    "ok": ("已完成", "Completed"),
    "reviewed": ("已核对", "Reviewed"),
    "directory_candidates": ("找到候选诊所，时段待核实", "Clinics found, availability unverified"),
    "booking_links_only": ("仅找到预约链接，时段待核实", "Booking links only, availability unverified"),
    "public_web_evidence": ("已获取公开资料", "Public information retrieved"),
    "no_directory_candidates": ("没有匹配的诊所", "No matching clinics"),
    "no_matching_doctors": ("没有匹配的医生", "No matching doctors"),
    "outside_pilot": ("超出演示范围", "Outside demo area"),
    "invalid_postcode": ("邮编格式有误", "Invalid postcode"),
    "place_not_found": ("未识别悉尼城区", "Sydney suburb not recognised"),
    "geocoding_unavailable": ("地名查询暂不可用", "Location lookup unavailable"),
    "postcode_not_found": ("未找到该邮编", "Postcode not found"),
    "confirmation_required": ("待确认", "Awaiting confirmation"),
    "insufficient_data": ("信息不足", "Insufficient information"),
    "conflict": ("操作冲突", "Conflict"),
    "unknown": ("结果待核实", "Outcome unverified"),
    "directory_unavailable": ("诊所目录暂不可用", "Directory unavailable"),
    "no_matching_sources": ("未取得可匹配的网页", "No matching sources retrieved"),
    "web_search_unavailable": ("网络检索暂不可用", "Web search unavailable"),
    "specialist_search_unavailable": ("专科查询暂不可用", "Specialist search unavailable"),
    "failure": ("执行失败", "Failed"),
    "error": ("执行出错", "Error"),
}


def tool_label(name, english):
    return TOOLS.get(name, ("其他操作", "Other action"))[english]


def show_steps(steps, english):
    if not steps:
        return
    steps = [(name, status if isinstance(status, str) else "unknown") for name, status in steps]
    statuses = {status for _, status in steps}
    if "confirmation_required" in statuses:
        title = ("等待确认", "Awaiting confirmation")
    elif "unknown" in statuses:
        title = ("结果待核实", "Outcome unverified")
    elif statuses <= {"success", "ok", "reviewed", "public_web_evidence",
                      "directory_candidates", "booking_links_only"}:
        clinic = any(name == "find_oshc_gp_appointments" for name, _ in steps)
        title = ("已完成诊所检索", "Clinic search complete") if clinic else ("执行完毕", "Completed")
    else:
        title = ("执行记录", "Activity")
    action = "View steps" if english else "查看执行过程"
    with st.expander(f"{title[english]} · {action} ({len(steps)})", type="compact"):
        for index, (name, status) in enumerate(steps, 1):
            result = RESULTS.get(status, ("状态待核实", "Status unverified"))
            st.caption(f"{index}. {tool_label(name, english)} · {result[english]}")
