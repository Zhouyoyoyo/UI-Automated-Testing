"""全部场景使用本地 DOM，覆盖页面对象的元素操作和失败脱敏。"""

import json
import re

import pytest
from playwright.sync_api import Error, Locator
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from core.base_page import BasePage


def test_ui_reuses_page_and_action_log(ui, page, driver):
    assert ui.page is page and ui.driver is driver
    ui.page.set_content("<button onclick=\"this.textContent='已登录'\">登录</button>")
    button = ui.page.get_by_role("button")
    ui.click(button)
    ui.expect_text(button, "已登录")
    assert ui.log is driver.log


def test_inline_locators_follow_frame_and_hide_values(ui):
    class LoginForm(BasePage):
        locators = {
            "form": "iframe",
            "username": {"placeholder": "private-placeholder"},
            "invalid": {"unsupported": "private-rule"},
        }

    ui.page.set_content(
        """<input><iframe srcdoc='<input placeholder="private-placeholder">'></iframe>"""
    )
    form = ui.get_page(LoginForm).in_frame("form")
    form.fill("username", "private-input")
    form.expect_value("username", "private-input")
    ui.expect_value(ui.page.locator("input"), "")
    with pytest.raises(KeyError, match="LoginForm.*username") as unknown:
        form.click("private-unknown")
    with pytest.raises(ValueError, match="LoginForm.invalid") as invalid:
        form.find("invalid")
    assert "private-" not in str(unknown.value) + str(invalid.value) + ui.log.jsonl()


def test_edit_with_yaml_and_locator(page, tmp_path):
    class LoginForm(BasePage):
        locators = tmp_path / "locators.yaml"

    LoginForm.locators.write_text("username: 'input[name=userName]'", encoding="utf-8")
    page.set_content('<input name="userName" onblur="this.dataset.done=1">')
    ui = LoginForm(page)
    field = page.locator("input")
    ui.focus("username")
    assert field.evaluate("el => document.activeElement === el")
    ui.fill("username", "demo")
    ui.expect_value(field, "demo")
    ui.clear(field)
    ui.type_text("username", "abc")
    ui.press(field, "Backspace")
    assert ui.value("username") == "ab"
    ui.blur(field)
    assert ui.attribute(field, "data-done") == "1"


def test_locator_files_are_isolated_by_feature(page, tmp_path, monkeypatch):
    from core import config

    monkeypatch.setattr(config, "ROOT", tmp_path)
    page.set_content("<button>登录</button><button>同意</button>")
    for directory, button in [("login", "登录"), ("agreement", "同意"), ("locators", "登录")]:
        folder = tmp_path / directory
        folder.mkdir()
        (folder / "locators.yaml").write_text(
            f"confirm: {{role: button, name: {button}}}", encoding="utf-8"
        )

    class Login(BasePage):
        locators = tmp_path / "login" / "locators.yaml"

    class Agreement(BasePage):
        locators = tmp_path / "agreement" / "locators.yaml"

    class Shared(BasePage):
        locators = "locators"

    Login(page).expect_text("confirm", "登录")
    Agreement(page).expect_text("confirm", "同意")
    Shared(page).expect_text("confirm", "登录")


def test_check_select_upload_and_disabled_state(page, ui):
    page.set_content("""
      <input type="checkbox"><button disabled>确定</button>
      <select multiple><option value="a">甲</option><option value="b">乙</option></select>
      <input type="file" multiple onchange="this.dataset.count=this.files.length">
    """)
    checkbox, select = page.get_by_role("checkbox"), page.locator("select")
    ui.check(checkbox)
    ui.check(checkbox)
    ui.expect_checked(checkbox)
    ui.uncheck(checkbox)
    ui.expect_checked(checkbox, False)
    ui.set_checked(checkbox, True)
    assert ui.is_checked(checkbox)
    assert not ui.is_enabled(page.get_by_role("button", name="确定"))
    ui.expect_enabled(page.get_by_role("button", name="确定"), False)
    assert ui.select_option(select, label="乙") == ["b"]
    assert ui.select_option(select, index=0) == ["a"]
    assert ui.select_option(select, ["a", "b"]) == ["a", "b"]
    upload = page.locator("[type=file]")
    ui.upload(upload, {"name": "sample.txt", "mimeType": "text/plain", "buffer": b"test"})
    assert ui.attribute(upload, "data-count") == "1"
    ui.upload(upload, [])
    assert ui.attribute(upload, "data-count") == "0"


def test_pointer_gestures(page, ui):
    page.set_content("""
      <button onmouseenter="this.dataset.hover=1" ondblclick="this.dataset.double=1"
              oncontextmenu="this.dataset.right=1;return false">操作</button>
      <div draggable="true" ondragstart="event.dataTransfer.setData('text/plain','ok')">拖动</div>
      <div id="drop" ondragover="event.preventDefault()"
           ondrop="event.preventDefault();this.innerText='完成'">目标</div>
      <p style="margin-top:200vh">底部</p>
    """)
    button = page.get_by_role("button")
    ui.hover(button)
    ui.double_click(button)
    ui.right_click(button)
    for name in ("hover", "double", "right"):
        assert ui.attribute(button, f"data-{name}") == "1"
    ui.drag_to(page.get_by_text("拖动"), page.locator("#drop"))
    ui.expect_text(page.locator("#drop"), "完成")
    ui.scroll_into_view(page.locator("p"))
    assert page.evaluate("window.scrollY > 0")


def test_wait_for_async_render_and_assertions(page, ui):
    page.set_content("""
      <button onclick="setTimeout(() => {
          document.querySelector('ul').innerHTML='<li>甲</li><li>乙</li>';
          this.remove();
      }, 30)">开始</button><ul></ul>
    """)
    button, rows = page.get_by_role("button"), page.locator("li")
    ui.expect_visible(button)
    assert not ui.is_visible(rows.first)
    ui.click(button)
    ui.wait_for(rows.first)
    ui.wait_for(button, "detached")
    ui.expect_hidden(button)
    ui.expect_count(rows, 2)
    ui.expect_text(rows, ["甲", re.compile("乙")])
    assert ui.count(rows) == 2
    assert ui.all_texts(rows) == ["甲", "乙"]
    assert ui.text(rows.last) == "乙"


def test_sensitive_failures_hide_input_and_assertion_values(page, ui, caplog):
    page.set_content('<input type="password">')
    field = page.locator("input")
    secret = "private-value-placeholder"
    ui.fill(field, secret)
    with pytest.raises(AssertionError) as mismatch:
        ui.expect_value(field, "expected-private-value", timeout=100)
    for operation in (ui.fill, ui.type_text):
        with pytest.raises(PlaywrightTimeout) as timeout:
            operation(page.locator("#missing"), secret, timeout=100)
        assert secret not in str(timeout.value)
    for value in (secret, "expected-private-value"):
        assert value not in str(mismatch.value)
        assert value not in caplog.text


def test_login_assertions_log_expected_actual_and_binding(ui, caplog):
    class Login(BasePage):
        locators = {"error": "[role=alert]", "submit": "button", "username": "input"}

    form = ui.get_page(Login)
    form.page.set_content("""
        <title>测试环境登录</title><input><button disabled>登录</button><p role="alert"></p>
        <script>setTimeout(() => document.querySelector('p').textContent = '账号或密码错误', 40)</script>
    """)
    form.expect_title("测试环境登录")
    form.expect_disabled("submit")
    form.expect_editable("username")
    assert form.is_editable("username")
    form.expect_exists("error")
    form.expect_contains_text("error", "密码错误")
    form.expect_text_regex("error", "^账号.*错误$")
    form.expect_text("error", "账号或密码错误")
    with pytest.raises(AssertionError, match="预期 请输入密码，实际 账号或密码错误"):
        form.expect_text("error", "请输入密码", timeout=100)

    rows = [json.loads(line) for line in form.log.jsonl().splitlines() if '"expected"' in line]
    assert [r["expected"] for r in rows] == [
        "测试环境登录",
        "False",
        "True",
        "> 0",
        "密码错误",
        "/^账号.*错误$/",
        "账号或密码错误",
        "请输入密码",
    ]
    failed = rows[-1]
    assert (failed["driver"], failed["window"], failed["owner"]) == ("default", "main", "Login")
    assert (failed["action"], failed["target"]) == ("断言文本", "error")
    assert failed["actual"] == "账号或密码错误"
    assert failed["duration_ms"] >= 0 and failed["status"] == "failed"
    assert failed["error"] == "AssertionError"
    assert "预期 请输入密码 · 实际 账号或密码错误" in caplog.text


def test_presence_is_independent_of_visibility_and_frame_scripts_are_scoped(ui, page):
    page.set_content("""<input><iframe srcdoc="<input hidden><input readonly>"></iframe>""")
    inner = ui.in_frame(page.locator("iframe"))
    fields = inner.root.locator("input")
    inner.expect_exists(fields)
    inner.expect_hidden(fields.first)
    inner.expect_editable(fields.last, False)
    inner.expect_attribute(fields.last, "readonly")
    assert inner.is_exists(fields.first) and inner.get_count(fields) == 2
    assert inner.execute_js("() => document.querySelectorAll('input').length") == 2
    inner.execute_js("selector => document.querySelector(selector).remove()", "[hidden]")
    inner.expect_not_exists(inner.root.locator("[hidden]"))
    assert not inner.exists(inner.root.locator("[hidden]"))
    assert ui.get_count(page.locator("input")) == 1


def test_snapshot_errors_never_change_assertion_result(ui, page, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("快照里不应泄露的内容")

    page.set_content("<p>请输入账号</p>")
    monkeypatch.setattr(Locator, "evaluate_all", broken)
    ui.expect_text(page.locator("p"), "请输入账号")
    assert ui.log.records[-1]["actual"] == "快照不可用"
    with pytest.raises(AssertionError, match="快照不可用"):
        ui.expect_text(page.locator("p"), "请输入密码", timeout=100)
    assert "快照里不应泄露的内容" not in ui.log.jsonl()


def test_assertions_hide_private_text_form_values_attributes_and_urls(ui, page, caplog):
    page.set_content("""
        <title>个人主页甲</title><input value=随意输入><textarea>表单明文</textarea>
        <p data-key=凭据甲>显示名称甲</p><em>demo@example.invalid</em><b>13812345678</b>
        <strong>token=abcd</strong><i data-sensitive>测试代号</i>
    """)
    ui.expect_title("个人主页甲", sensitive=True)
    ui.expect_text(page.locator("p"), "显示名称甲", sensitive=True)
    ui.expect_text(page.locator("textarea"), "表单明文")
    ui.expect_value(page.locator("input"), "随意输入", sensitive=False)
    ui.expect_attribute(page.locator("p"), "data-key", "凭据甲", sensitive=False)
    for tag in ("em", "b", "strong", "i"):
        ui.expect_text(page.locator(tag), page.locator(tag).inner_text())
    with pytest.raises(AssertionError) as url:
        ui.expect_url("https://example.invalid/?access=凭据乙", sensitive=False, timeout=100)
    with pytest.raises(AssertionError) as text:
        ui.expect_contains_text(page.locator("p"), "显示名称乙", sensitive=True, timeout=100)
    with pytest.raises(AssertionError) as attr:
        ui.expect_attribute(page.locator("p"), "data-key", "凭据丙", timeout=100)
    with pytest.raises(Error) as script:
        ui.execute_js("v => { throw Error(v) }", "脚本参数甲")
    with pytest.raises(PlaywrightTimeout) as locator:
        ui.click(page.get_by_text("未找到的敏感名称"), timeout=100)
    rows = [r for r in ui.log.records if "expected" in r]
    assert len(rows) == 12 and all(r["expected"] == r["actual"] == "已隐藏" for r in rows)
    errors = " ".join(str(exc.value) for exc in (url, text, attr, script, locator))
    for value in (
        "个人主页甲",
        "显示名称",
        "随意输入",
        "表单明文",
        "凭据",
        "demo@example.invalid",
        "13812345678",
        "abcd",
        "测试代号",
        "脚本参数甲",
        "未找到的敏感名称",
    ):
        assert value not in errors + caplog.text + ui.log.jsonl()


def test_navigation_error_preserves_retry_category_but_strips_the_url(ui, page):
    from core.hooks.retry import classify

    page.route("**/*", lambda route: route.abort("connectionrefused"))
    with pytest.raises(Error) as error:
        ui.goto("https://example.invalid/?token=do-not-log")
    assert classify(error.value) == "network"
    assert "do-not-log" not in str(error.value) + ui.log.jsonl()
