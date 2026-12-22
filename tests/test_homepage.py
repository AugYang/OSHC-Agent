from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_guest_home_and_login_dialog(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test")
    app = AppTest.from_file(str(Path(__file__).parents[1] / "app.py")).run()
    assert not app.exception
    assert len(app.chat_input) == 1
    assert not app.text_input
    assert "理赔需要哪些材料？" in [button.label for button in app.button]
    app.button(key="sign_in").click().run()
    assert not app.exception
    assert [field.label for field in app.text_input] == ["模拟用户名", "模拟密码"]

    def reject_login(*args):
        raise ValueError("invalid demo login")

    monkeypatch.setattr("ui.layout.MedicalAPI.login", reject_login)
    next(b for b in app.button if b.label == "登录模拟账户").click().run()
    assert not app.exception
    assert "登录失败" in app.error[0].value
    assert len(app.text_input) == 2


def test_chat_transitions(monkeypatch):
    from streamlit import session_state

    class OfflineAgent:
        language_mode = "auto"
        presentation = {"steps": [], "citations": []}

        def execute_stream(self, prompt, on_tool):
            assert session_state.messages[-1] == {"role": "user", "content": prompt}
            on_tool("find_gp_options")
            yield "Mock response"

    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test")
    app = AppTest.from_file(str(Path(__file__).parents[1] / "app.py")).run()
    app.session_state["agent"] = OfflineAgent()
    next(b for b in app.button if "明天下午" in b.label).click().run()
    assert not app.exception
    assert len(app.session_state["messages"]) == 2
    assert not any("明天下午" in b.label for b in app.button)
    app.chat_input[0].set_value("Next question").run()
    assert not app.exception
    assert [m["content"] for m in app.session_state["messages"]][-2:] == ["Next question", "Mock response"]


def test_tool_history(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test")
    app = AppTest.from_file(str(Path(__file__).parents[1] / "app.py")).run()
    app.session_state["messages"] = [
        {"role": "assistant", "content": "候选诊所", "steps": [
            ("find_oshc_gp_appointments", "directory_candidates")] * 3},
        {"role": "assistant", "content": "其他结果", "steps": [
            ("find_oshc_gp_appointments", "booking_links_only"),
            ("search_oshc_gp_web", "web_search_unavailable"),
            ("private_tool", "private_status")]},
        {"role": "assistant", "content": "普通回复"},
    ]
    app.run()
    assert not app.exception
    assert [e.label for e in app.expander] == ["已完成诊所检索 · 查看执行过程 (3)", "执行记录 · 查看执行过程 (3)"]
    captions = [c.value for c in app.caption]
    assert sum("找到候选诊所" in line for line in captions) == 3
    assert "仅找到预约链接" in captions[3]
    assert "暂不可用" in captions[4]
    assert "状态待核实" in captions[5]
    assert "private" not in str(captions)


def test_clinic_sources_are_grouped(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test")
    app = AppTest.from_file(str(Path(__file__).parents[1] / "app.py")).run()
    app.session_state["messages"] = [{"role": "assistant", "content": "候选诊所", "clinic_sources": [
        ("First clinic", ["https://example.com.au/doctor"]), ("Second clinic", [])]}]
    app.run()
    assert not app.exception
    assert "1/2" in app.expander[0].label
    assert "https://example.com.au/doctor" in app.markdown[-1].value
    assert app.caption[-1].value == "未找到可对应的网页"
