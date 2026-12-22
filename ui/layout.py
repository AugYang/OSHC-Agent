from pathlib import Path

import httpx
import streamlit as st

from agent.clients.medical_api import MedicalAPI
from agent.sydney import PLACES, in_area, resolve


def set_center(api, coords, name):
    st.session_state.pop("cards", None)
    if not in_area(*coords):
        api.location = None
        st.warning("位置超出悉尼演示范围，请选择悉尼城区。")
        return
    api.location = coords
    api.location_name = name


def location_control(api):
    locate = st.components.v2.component(
        "oshc_location",
        html="""<button type="button">◎ 使用我的位置 / Use my location</button><span></span>""",
        css="""button{cursor:pointer;border:1px solid #008477;border-radius:9px;
        color:#00675c;background:#f2fffc;padding:10px;font:inherit}span{margin-left:8px}""",
        js="""export default function({parentElement, setTriggerValue}) {
          const button = parentElement.querySelector("button");
          const status = parentElement.querySelector("span");
          button.onclick = () => {
            const fail = () => { status.textContent = ""; setTriggerValue("point", {error:true}); };
            if (!navigator.geolocation) return fail();
            status.textContent = "定位中…";
            navigator.geolocation.getCurrentPosition(({coords}) => {
              status.textContent = "";
              setTriggerValue("point", {lat:coords.latitude, lon:coords.longitude});
            }, fail, {timeout:10000, maximumAge:0});
          };
        }""")
    point = locate(key="locate_" + api.session, on_point_change=lambda: None).point
    if point:
        if point.get("error"):
            set_failed_location(api)
        else:
            set_center(api, (round(point["lat"], 4), round(point["lon"], 4)), "GPS")
    if api.location:
        st.caption(f"当前搜索中心 · {api.location_name or '已授权坐标'} · 仅本次会话")
    else:
        st.caption("直接输入“Chatswood 附近的中文 GP”或“悉尼大学附近的 GP”。定位仅在点击授权后用于本次查询会话。")


def set_failed_location(api):
    api.location = None
    st.session_state.pop("cards", None)
    st.warning("无法定位。请允许浏览器访问位置，或直接输入悉尼城区或邮编。")



def header(guest):
    st.html(Path(__file__).with_name("theme.css"))
    with st.container(key="mast", horizontal=True, vertical_alignment="center"):
        st.html("""
        <div class="brand"><span aria-hidden="true">✚</span> OSHC Assistant
        <small>DEMO</small></div>
        """)
        if guest and st.button("模拟登录", icon=":material/login:", key="sign_in"):
            st.session_state.login_open = True
    if guest and st.session_state.get("login_open"):
        login()


def welcome(english, guest):
    with st.container(key="shield", horizontal_alignment="center"):
        st.image(str(Path(__file__).with_name("shield.svg")), width=80)
    title = "How can I help?" if english else "今天想了解什么？"
    if guest:
        hint = ("Explore cover and GP options. Sign in for personal records." if english else
                "访客可了解保险条款、查找 GP。登录后可查看个人保单、预约和理赔。")
    else:
        hint = ("Ask about your policy, GP appointments or claims." if english else
                "查询保单保障、安排 GP 预约，或跟进理赔进度。")
    st.html(f"""
    <div class="welcome">
      <h1>{title}</h1><p>{hint}</p>
    </div>
    """)


def dismiss_login():
    st.session_state.pop("login_open", None)


@st.dialog("模拟患者登录", on_dismiss=dismiss_login)
def login():
    with st.form("demo_login", clear_on_submit=True):
        st.caption("Demo · 使用模拟患者账户访问保单、预约和理赔")
        user = st.text_input("模拟用户名", placeholder="demo_patient_001")
        password = st.text_input("模拟密码", type="password")
        if st.form_submit_button("登录模拟账户", type="primary", width="stretch"):
            try:
                api = MedicalAPI.login(None, user.strip(), password)
            except (httpx.HTTPError, ValueError, KeyError):
                st.error("登录失败，请检查模拟账户和后端服务。")
                return
            if api.account["role"] != "patient":
                api.close()
                st.error("请使用模拟患者账号。")
                return
            st.session_state.clear()
            st.session_state.insurance_api = api
            st.rerun()


def navigation(api):
    with st.sidebar:
        st.subheader("OSHC Assistant")
        st.caption("Demo · " + api.account["username"])
        page = st.radio("会员中心", ["Assistant", "My Policy", "My Appointments", "My Claims"],
                        key="page", label_visibility="collapsed", on_change=api.confirmation.discard)
        st.divider()
        with st.expander("附近查询 · 位置授权"):
            location_control(api)
            selected = st.selectbox("悉尼地点 · 模拟中心点", [p[0] for p in PLACES], index=None,
                                    placeholder="选择城区或地标")
            if st.button("使用所选地点", disabled=not selected):
                name, coords = resolve(selected)
                set_center(api, coords, name)
            st.caption("悉尼示例坐标 −33.870，151.207。仅用于本次会话。")
            with st.form("location", clear_on_submit=True):
                lat = st.number_input("纬度", -90.0, 90.0, value=None, format="%.6f")
                lon = st.number_input("经度", -180.0, 180.0, value=None, format="%.6f")
                if st.form_submit_button("授权查询"):
                    if lat is None or lon is None:
                        st.warning("请填写两个坐标。")
                    else:
                        set_center(api, (lat, lon), "手动坐标")
            if api.location:
                st.caption("查询位置 · " + (api.location_name or "已授权坐标"))
                if st.button("清除位置"):
                    api.location = None
                    st.session_state.pop("cards", None)
                    st.rerun()
        if st.button("退出模拟账户", icon=":material/logout:", width="stretch"):
            api.close()
            st.session_state.clear()
            st.rerun()
        return page


def records(api, path, params=None):
    response = api.read(path, params)
    if response["status"] == "success":
        return response["data"]
    if response.get("http_status") == 401:
        st.warning("登录已过期，请退出并重新登录。")
    elif response["status"] == "insufficient_data":
        st.info("暂无符合条件的 Demo 记录。")
    else:
        st.warning("当前无法读取数据，请稍后重试。")
    return None
