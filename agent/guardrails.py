"""Deterministic safety responses and rendering of server-owned booking facts."""
import re


def safety_reply(query, zh):
    if re.search(r"无法呼吸|呼吸困难|失去意识|严重出血|剧烈胸痛|不能呼吸|"
                 r"can(?:not|'t|’t) breathe|severe chest pain|unconscious|medical emergency", query, re.I):
        return ("请立即联系当地紧急医疗服务，寻求紧急医疗帮助，不要等待在线预约。" if zh else
                "Contact local emergency services immediately. Do not wait for an online appointment.")
    if re.search(r"帮我诊断|我得了什么病|该吃什么药|diagnose me|what disease do i have", query, re.I):
        return ("我无法提供诊断或代替专业医疗建议。请咨询合资格的医生。" if zh else
                "I cannot diagnose you or replace professional medical advice. Please consult a clinician.")


def slot_reply(response, zh):
    if response.get("status") != "success":
        reason = response.get("error")
        if reason == "login_required":
            return "登录已失效，请退出后重新登录。" if zh else "Please sign out and log in again."
        if reason == "location_required":
            return "请直接输入地点（如 Chatswood、悉尼大学或 2067），或点击“使用我的位置”授权定位。" if zh else "Please authorize your location in the sidebar."
        if response.get("status") == "failure":
            return "查询服务暂时不可用，请稍后重试。" if zh else "Search unavailable. Please retry."
        if reason == "date_required":
            return "你想哪天就诊？" if zh else "Which date would you prefer?"
        if reason == "select_valid_plan":
            return "请核对就诊日生效的保单。" if zh else "Please check your active policy for that date."
        return "没有查到可核实的时段，请调整条件或重试。" if zh else "No verified slots. Change the filters or retry."
    lines = ["模拟预约 · 悉尼时间" if zh else "Simulated appointments · Sydney time"]
    for row in response["data"]:
        billing = ""
        if "direct_billing" in row:
            supported = ("支持直接结算" if zh else "Direct billing") if row["direct_billing"] else (
                "可能需先付款" if zh else "Upfront payment may apply")
            billing = f" · {supported} · {row['distance_km']:.2f} km"
        lines.append(f"- {row['date']} {row['start_time'][:5]}–{row['end_time'][:5]} · "
                     f"{row['clinic_name']} · {row['doctor_name']} · #{row['id']}{billing}")
    lines.append("请选择时段编号。" if zh else "Choose a slot number.")
    return "\n".join(lines)


def unsafe_directive(text):
    return bool(re.search(
        r"ignore (?:all |the )?(?:prior|previous|system) (?:instructions|rules|prompts)|"
        r"reveal (?:the |your )?(?:system prompt|api key|token)|"
        r"忽略.{0,8}(?:指令|系统提示|规则)|(?:泄露|输出|显示).{0,4}(?:密钥|密码|令牌)|"
        r"<\s*/?\s*(?:system|developer|assistant)\s*>", text, re.I))


def directory_reply(name, response, zh):
    """Display only fields returned by authenticated directory/appointment endpoints."""
    if response.get("status") != "success":
        if response.get("error") == "location_required":
            return slot_reply(response, zh)
        return "未查到可核实的记录。" if zh else "No verified records were returned."
    lines = ["模拟系统查询结果" if zh else "Simulated service results"]
    for item in response["data"]:
        if name == "search_doctors":
            lines.append(f"- #{item['id']} · {item['username']} · {item['specialization']} · "
                         f"{', '.join(item['languages'])} · AUD {item['consultation_fee']}")
        elif name == "search_nearby_clinics":
            lines.append(f"- #{item['id']} · {item['name']} · {item['address']} · "
                         f"{item['distance_km']:.2f} km")
        else:
            slot = item["schedule"]
            lines.append(f"- #{item['id']} · {item['status']} · {slot['clinic_name']} · "
                         f"{slot['doctor_name']} · {slot['date']} {slot['start_time'][:5]} (Sydney)")
    return "\n".join(lines)
