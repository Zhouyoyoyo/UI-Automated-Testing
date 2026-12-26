"""所有场景都从首页开始，经过与真实用例相同的 页面对象与登录函数。"""

import pytest

from business.baidu.home import BaiduHome
from business.baidu.login import login
from business.baidu.login_panel import BaiduLoginPanel


@pytest.mark.parametrize("control", ['<a href="#">登录</a>', "<button>登录</button>"])
def test_fallback_login_entry_also_blocks_success(page, control):
    # 同时存在用户菜单和备用入口时，必须等入口消失才算登录成功。
    html = f"""<meta charset="utf-8"><span id="s-top-username">用户</span>
        <button hidden>登录</button><div onclick="this.remove()">{control}</div>"""
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
    home = BaiduHome(page)
    home.open("https://www.baidu.com/")
    assert not home.signed_in()
    home.open_login()
    assert home.signed_in()


def test_challenge_instead_of_password_form(page, baidu_stub):
    submissions = baidu_stub()
    page.add_init_script("""
      document.addEventListener('DOMContentLoaded', () => {
        document.querySelector('#login p').onclick = () => {
          document.querySelector('#login').insertAdjacentHTML('beforeend', '<input name="verifyCode">');
        };
      });
    """)
    result = login(page)
    assert result.status == "challenge"
    assert page.locator('[name="verifyCode"]').count() == 1
    assert not submissions


@pytest.mark.parametrize(
    "layout,agreement,expected",
    [
        ("dialog", "unchecked", "checked"),
        ("dialog", "checked", "checked"),
        ("dialog", "label", "checked"),
        ("iframe", "unchecked", "checked"),
        ("redirect", "absent", "absent"),
        ("redirect", "hidden", "absent"),
    ],
)
def test_rejection_and_agreement(page, baidu_stub, layout, agreement, expected):
    submissions = baidu_stub(layout, agreement)
    result = login(page, timeout_ms=2500)

    assert result.status == "rejected", result.message
    assert "账号或密码错误" in result.message
    assert result.agreement == expected
    assert submissions == [
        {
            "synthetic": True,
            "longEnough": True,
            "agreed": expected == "checked",
            "remembered": False,
        }
    ]


@pytest.mark.parametrize(
    "outcome,expected",
    [("success", "success"), ("challenge", "challenge"), ("disappear", "timeout")],
)
def test_login_needs_positive_evidence(page, baidu_stub, outcome, expected):
    submissions = baidu_stub(outcome=outcome)
    result = login(page, timeout_ms=500 if outcome == "disappear" else 2500)

    assert result.status == expected, result.message
    assert len(submissions) == 1


def test_failure_is_not_confused_with_a_network_error(page):
    page.context.route("**/*", lambda route: route.fulfill(status=503, body="unavailable"))
    result = login(page)
    assert result.status == "page_error"
    assert "503" in result.message


def test_stop_before_typing_on_challenge(page, baidu_stub):
    submissions = baidu_stub()
    page.add_init_script("""
      document.addEventListener('DOMContentLoaded', () => {
        document.querySelector('form').insertAdjacentHTML(
          'afterbegin', '<input name="verifyCode" placeholder="验证码">');
      });
    """)
    result = login(page)
    assert result.status == "challenge"
    assert page.locator('[name="userName"]').input_value() == ""
    assert not submissions


def test_success_after_frame_removed(page, baidu_stub):
    submissions = baidu_stub(layout="iframe", outcome="disappear")
    page.add_init_script("""
      if (window === window.top) {
        window.addEventListener('message', event => {
          if (event.data !== 'signed-in') return;
          document.querySelector('#panel').remove();
          document.querySelector('#u1').innerHTML = '<div id="s-top-username">测试用户</div>';
        });
      } else {
        document.addEventListener('submit', () => {
          setTimeout(() => window.parent.postMessage('signed-in', '*'), 80);
        });
      }
    """)
    result = login(page, timeout_ms=2500)
    assert result.succeeded, result.message
    assert len(submissions) == 1


def test_no_submission_when_consent_is_disabled(page, baidu_stub):
    submissions = baidu_stub(agreement="disabled")
    result = login(page)
    assert result.status == "page_error"
    assert "协议未勾选" in result.message
    assert not submissions


def test_challenge_preserves_redacted_error_text(page, baidu_stub):
    submissions = baidu_stub(outcome="errorWithChallenge")
    result = login(page, timeout_ms=2500)
    assert result.status == "challenge"
    assert "账号 [测试账号] 需验证" in result.message
    assert "@example.invalid" not in result.message
    assert len(submissions) == 1


def test_challenge_appears_while_reading_error(page, baidu_stub, monkeypatch):
    """模拟异步回包刚好发生在读错误文字前，验证码与错误文字同一轮出现。"""
    submissions = baidu_stub(outcome="disappear")
    original = BaiduLoginPanel.error_message

    def read_after_update(panel):
        if not panel.page.locator('[name="verifyCode"]').count():
            panel.page.evaluate("""() => document.body.insertAdjacentHTML("beforeend",
                '<div class="login-error">需验证</div><input name="verifyCode">')""")
        return original(panel)

    monkeypatch.setattr(BaiduLoginPanel, "error_message", read_after_update)
    result = login(page, timeout_ms=2500)
    assert result.status == "challenge"
    assert "需验证" in result.message
    assert len(submissions) == 1


def test_legacy_flow_keeps_its_original_window(driver, page, baidu_stub):
    """旧入口保留原窗口绑定，与新入口共用同一份业务实现。"""
    from components.baidu_login import BaiduLoginPanel as LegacyPanel
    from core.login import LoginCase as LegacyCase
    from flows.baidu_login import BaiduLoginFlow
    from pages.baidu_home import BaiduHome as LegacyHome

    submissions = baidu_stub(outcome="success")
    flow = BaiduLoginFlow(driver)
    other = driver.new_tab("other")
    assert LegacyPanel is BaiduLoginPanel and LegacyHome is BaiduHome
    assert flow.home.page is flow.page is page

    result = flow.run(LegacyCase.load(), timeout_ms=2500)
    assert result.succeeded and len(submissions) == 1
    assert driver.page is other and other.url == "about:blank"
