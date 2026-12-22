"""Local approximate DEMO search centres, never inferred by the chat model."""
import re
from datetime import date, timedelta

from agent.booking_context import sydney_day
from agent.guardrails import slot_reply
from agent.geocoding import BROADWAY, MASCOT, geocode_suburb, in_area

# First five match seed_demo_data. Other landmarks are approximate demo anchors.
PLACES = [
    ("Chatswood", -33.797, 151.182, "2067|车士活|车士活区"),
    ("Newtown", -33.897, 151.180, "2042|纽镇"),
    ("Parramatta", -33.815, 151.002, "2150|帕拉马塔|Parra"),
    ("Randwick", -33.914, 151.240, "2031|兰德威克"),
    ("University of Sydney", -33.88958, 151.19081, "悉尼大学|悉大|USYD|2006"),
    ("UNSW", -33.917, 151.231, "新南威尔士大学|新南|2052"),
    ("Waterloo", -33.901, 151.207, "2017|滑铁卢"),
    ("Broadway", *BROADWAY, "百老汇|Broadway Shopping Centre"),
    ("Mascot", *MASCOT, "马斯科特|2020"),
    ("UTS", -33.884, 151.201, "悉尼科技大学|University of Technology Sydney"),
    ("Central Station", -33.883, 151.207, "中央车站|中央火车站"),
    ("Burwood", -33.877, 151.104, "宝活|2134"),
    ("Hurstville", -33.968, 151.102, "好市围|2220"),
    ("Macquarie University", -33.774, 151.112, "麦考瑞大学|麦考里大学|2109"),
    ("Sydney Opera House", -33.857, 151.215, "悉尼歌剧院"),
    ("Sydney CBD", -33.870, 151.207, "2000|CBD|悉尼市中心|悉尼市区"),
]


def resolve(text):
    for name, lat, lon, aliases in PLACES:
        for alias in [name, *aliases.split("|")]:
            if alias.isdigit():
                pattern = rf"(?<![\d-]){alias}(?![\d年/-])"
            elif alias.isascii():
                pattern = rf"(?<![a-z]){re.escape(alias)}(?![a-z])"
            else:
                pattern = alias
            if re.search(pattern, text, re.I):
                return name, (lat, lon)


def suburb_hint(text):
    """Extract only a short locality next to an explicit location cue."""
    words = r"[a-z][a-z'-]*(?: +[a-z][a-z'-]*){0,3}"
    match = re.search(rf"({words}) *的?(?:附近|周边)", text, re.I)
    if not match:
        match = re.search(rf"(?:查|找|在) *({words}) *的? *(?:GP|医生|全科)", text, re.I)
    if not match:
        match = re.search(rf"(?:换到|换成|改到|\bnear |\baround |\bin |\bswitch to ) *({words})", text, re.I)
    if match:
        name = re.split(r" +(for|today|tomorrow|this|with|on|next|please|in|who|that)\b", match[1], flags=re.I)[0]
        if name.lower() not in {"me", "my location", "gp", "doctors", "doctor", "english", "mandarin", "chinese"}:
            return name


def nearby_turn(api, text, zh, run):
    """Route explicit location searches through the same typed, read-only tool."""
    if re.search(r"理赔|保单|报销|取消|改期|确认预约|claim|policy|cancel|reschedule|coverage", text, re.I):
        return
    ctx = api.booking
    place = resolve(text)
    nearby = re.search(r"附近|周边|我的位置|我这里|我这边|near\b|nearby|around|my location", text, re.I)
    doctor = re.search(r"(?<![a-z])gps?(?![a-z])|医生|全科|doctor", text, re.I)
    follow = ctx.doctor_specialization == "GP"
    correction = follow and re.search(
        r"不限语言|说中文|普通话|mandarin|chinese|\d+\s*(?:公里|km)|换到|明天|后天|下午|上午", text, re.I)
    hint = suburb_hint(text) if not place and (nearby or doctor or follow) else None
    if not (hint or place or nearby or correction or (doctor and api.location_name and re.search(r"找|查|find|search", text, re.I))):
        return
    if re.search(r"墨尔本|布里斯班|北京|melbourne|brisbane|perth|adelaide", text, re.I):
        api.location = None
        return "仅支持悉尼演示区域，请换一个地点。" if zh else "Only the Sydney demo area is supported."
    if hint:
        centre = geocode_suburb(hint)
        if centre["status"] != "success":
            api.location = None
            if centre["status"] == "geocoding_unavailable":
                return ("地点未识别，在线定位暂不可用。请在侧栏选择地点。" if zh else
                        "Location lookup unavailable. Select a location in the sidebar.")
            return "地点未识别，请核对悉尼城区名称。" if zh else "Check the Sydney suburb name."
        place = centre["name"], centre["origin"]
    if place:
        name, coords = place
        if coords != api.location:
            api.location = coords
        api.location_name = name
    elif nearby:
        # Never silently substitute the previous centre for an unknown place.
        unknown = re.search(
            r"(?:near|around)\s+(?!me\b|my\b)[a-z]|(?<![a-z])(?!gp\b|doctor\b)[a-z]{3,}\s*附近"
            r"|\d{4}\s*附近|(?:找|查|换成|在)[\u4e00-\u9fff]{2,6}附近", text, re.I)
        relative = re.search(r"我附近|我家附近|位置附近|这里附近|我这附近|有空的附近|下午附近|上午附近|明天附近", text)
        if unknown and not relative:
            api.location = None
            return ("地点未识别，请在侧栏选择悉尼地点或授权定位。" if zh else
                    "Unknown place. Select a Sydney location or allow location access.")
    # General searches without an explicit centre stay on the regular ReAct route.
    if not api.location_name and not re.search(r"我附近|我的位置|我这|near me|my location", text, re.I):
        return
    text = re.sub(r"(\d{4})年(\d{1,2})月(\d{1,2})日?", lambda m: f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}", text)
    ctx.revise(text)
    lang = re.search(r"不限语言|中文|普通话|国语|mandarin|chinese|英文|english|hindi|arabic", text, re.I)
    if lang:
        value = lang[0].lower()
        ctx.update(language={"不限语言": None, "english": "English", "英文": "English",
                             "hindi": "Hindi", "arabic": "Arabic"}.get(value, "Mandarin"))
    radius = re.search(r"(\d+(?:\.\d+)?)\s*(?:公里|千米|km)", text, re.I)
    if radius:
        km = float(radius[1])
        if not 0 < km <= 200:
            return "请输入大于 0 且不超过 200 公里的距离。" if zh else "Radius must be above 0 and at most 200 km."
        ctx.update(radius_km=km)
    ctx.update(doctor_specialization="GP")
    if not api.location:
        return slot_reply({"error": "location_required"}, zh)
    try:
        start = date.fromisoformat(ctx.preferred_date or sydney_day("today"))
    except ValueError:
        ctx.update(preferred_date=None)
        return "请核对日期。" if zh else "Check the date."
    days = 1 if ctx.preferred_date else 7
    try:
        for offset in range(days):
            response = run(start + timedelta(days=offset))
            if response["status"] != "insufficient_data" or response.get("error"):
                break
    finally:
        if days > 1:
            ctx.preferred_date = None
    center = api.location_name or ("已授权位置" if zh else "Selected location")
    label = f"{center} · {ctx.radius_km:g} km · {ctx.language or ('不限语言' if zh else 'Any language')}"
    if response["status"] == "insufficient_data" and not response.get("error"):
        window = start.isoformat() if days == 1 else ("未来 7 天" if zh else "Next 7 days")
        return label + " · " + window + (" 没有匹配的模拟 GP 空位，请换日期、扩大半径或说“不限语言”。" if zh else " No matching demo GP slots. Try another date or radius.")
    return label + "\n\n" + slot_reply(response, zh)
