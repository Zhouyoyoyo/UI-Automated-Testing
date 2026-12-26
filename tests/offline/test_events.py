"""覆盖原生弹窗、HTML 对话框和需要预先监听的浏览器事件。"""

import re

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from core.base_page import BasePage


def test_native_dialogs_and_delayed_prompt(page):
    ui = BasePage(page)
    page.set_content("""
      <button id="info" onclick="alert('ready')">alert</button>
      <button id="ask" onclick="window.answer = confirm('continue?')">confirm</button>
      <button id="name" onclick="setTimeout(() => {
          window.answer = prompt('name?'); document.body.dataset.done = 'yes';
      }, 20)">prompt</button>
    """)
    assert ui.handle_dialog(page.locator("#info"), kind="alert", message="ready") == "ready"
    ui.handle_dialog(page.locator("#ask"), kind="confirm", accept=False)
    assert page.evaluate("window.answer") is False
    ui.handle_dialog(
        page.locator("#name"), kind="prompt", message=re.compile("^name"), prompt_text="Demo"
    )
    page.locator('body[data-done="yes"]').wait_for()
    assert page.evaluate("window.answer") == "Demo"


def test_unexpected_dialog_dismissed_and_reported(page):
    ui = BasePage(page)
    page.set_content("""
      <button id="ask" onclick="window.answer = confirm('example')">confirm</button>
      <button id="twice" onclick="alert('first');alert('second')">two</button>
    """)
    button = page.locator("#ask")
    with pytest.raises(AssertionError, match="类型不符"):
        ui.handle_dialog(button, kind="alert")
    assert page.evaluate("window.answer") is False
    with pytest.raises(AssertionError, match="提示与预期不符"):
        ui.handle_dialog(button, kind="confirm", message="other")
    assert page.evaluate("window.answer") is False
    with pytest.raises(AssertionError, match="额外弹窗"):
        ui.handle_dialog(page.locator("#twice"), kind="alert")
    ui.handle_dialog(button, kind="confirm")
    assert page.evaluate("window.answer") is True


def test_dialog_listener_removed_after_timeout_and_trigger_error(page):
    ui = BasePage(page)

    def broken():
        raise ValueError("trigger failed")

    with pytest.raises(PlaywrightTimeout):
        ui.handle_dialog(lambda: None, kind="confirm", timeout=100)
    with pytest.raises(ValueError, match="trigger failed"):
        ui.handle_dialog(broken, kind="confirm")
    # 无监听时 Playwright 自动取消。残留的回调会错误地确认弹窗。
    assert page.evaluate("confirm('next')") is False


def test_cancel_beforeunload(page):
    page.route(
        "**/*",
        lambda route: route.fulfill(
            content_type="text/html",
            body="""<button onclick="location.reload()">reload</button>
              <script>window.onbeforeunload = () => true</script>""",
        ),
    )
    page.goto("https://events.example.invalid/")
    page.evaluate("window.originalDocument = true")
    BasePage(page).handle_dialog(page.get_by_role("button"), kind="beforeunload", accept=False)
    assert page.evaluate("window.originalDocument") is True


def test_html_modal(page):
    ui = BasePage(page)
    page.set_content("""
      <dialog open><button onclick="this.parentElement.close()">close</button></dialog>
    """)
    modal = ui.wait_modal(page.get_by_role("dialog"))
    ui.close_modal(modal, modal.get_by_role("button"))
    assert modal.is_hidden()


def test_file_chooser_and_download(page, tmp_path):
    ui = BasePage(page)
    page.set_content("""
      <input type="file" hidden>
      <button onclick="document.querySelector('input').click()">upload</button>
      <a href="data:text/plain;charset=utf-8,example" download="sample.txt">download</a>
    """)
    ui.choose_files(
        page.get_by_role("button"),
        {"name": "demo.txt", "mimeType": "text/plain", "buffer": b"example"},
    )
    assert page.locator("input").evaluate("input => input.files[0].name") == "demo.txt"
    path = tmp_path / "result.txt"
    download = ui.download(page.get_by_role("link"), path)
    assert download.suggested_filename == "sample.txt"
    assert path.read_bytes() == b"example"


def test_wait_for_response_on_bound_page(page):
    def respond(route):
        if route.request.url.endswith("/data"):
            route.fulfill(json={"ok": True})
        else:
            route.fulfill(
                content_type="text/html", body="<button onclick=\"fetch('/data')\">go</button>"
            )

    page.route("**/*", respond)
    page.goto("https://events.example.invalid/")
    ui = BasePage(page)
    result = ui.wait_response(page.get_by_role("button"), "**/data")
    assert result.json() == {"ok": True}
    with pytest.raises(PlaywrightTimeout, match="超时"):
        ui.wait_response(lambda: None, "**/unknown", timeout=100)
