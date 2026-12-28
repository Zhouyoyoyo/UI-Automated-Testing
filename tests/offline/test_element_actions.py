"""全部场景使用本地 DOM，覆盖页面对象的元素操作和失败脱敏。"""

import re

import pytest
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
