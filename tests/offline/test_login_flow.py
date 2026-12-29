"""所有场景都从首页开始，经过与真实用例相同的页面对象与登录流程。"""

from functools import partial

import pytest

from flow.baidu.login_flow import LoginCase, LoginFlow
from page.baidu.home_page import HomePage
from page.baidu.login_page import LoginPage
from tests.support.login_stub import mount


@pytest.fixture
def baidu_stub(page):
    """把当前窗口预先绑定到模拟站点安装函数，允许每条用例单独选择布局与返回结果。"""
    return partial(mount, page)


@pytest.mark.parametrize("control", ['<a href="#">登录</a>', "<button>登录</button>"])
def test_fallback_login_entry_also_blocks_success(page, control):
    """即使首页已经显示用户菜单，只要可见的备用登录入口仍存在就不能判定成功。"""
    # 同时存在用户菜单和备用入口时，必须等入口消失才算登录成功。
    html = f"""<meta charset="utf-8"><span id="s-top-username">用户</span>
        <button hidden>登录</button><div onclick="this.remove()">{control}</div>
        <input name="userName"><input type="password">"""
    page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=html))
    home = HomePage(page)
    home.open("https://www.baidu.com/")
    assert not home.signed_in()
    home.open_login()
    assert home.signed_in()


def test_challenge_instead_of_password_form(page, baidu_stub):
    """模拟点击登录方式后直接出现安全验证，流程应停止，不能继续尝试提交。"""
    submissions = baidu_stub()
    page.add_init_script("""
      document.addEventListener('DOMContentLoaded', () => {
        document.querySelector('#login p').onclick = () => {
          document.querySelector('#login').insertAdjacentHTML('beforeend', '<input name="verifyCode">');
        };
      });
    """)
    result = LoginFlow(HomePage(page)).login()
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
    """组合弹层、iframe 和独立页，验证拒绝信息、协议选中状态及唯一一次提交。"""
    # 页面始终给出拒绝响应，使本组测试只关注布局适配、协议处理和拒绝原因。
    submissions = baidu_stub(layout, agreement)
    result = LoginFlow(HomePage(page)).login(timeout_ms=2500)

    assert result.status == "rejected", result.message
    assert "账号或密码错误" in result.message
    assert result.agreement == expected
    # 比较完整列表，既检查每项布尔值，也能识别漏交、重复提交或误选记住登录。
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
    """分别回放成功、安全验证和表单消失，确保没有明确登录标志时返回超时。"""
    submissions = baidu_stub(outcome=outcome)
    # 只缩短刻意缺少成功证据的等待场景，其余分支留出异步更新的时间。
    result = LoginFlow(HomePage(page)).login(timeout_ms=500 if outcome == "disappear" else 2500)

    assert result.status == expected, result.message
    assert len(submissions) == 1


def test_failure_is_not_confused_with_a_network_error(page):
    """首页返回 HTTP 503 时应保留状态码，归为页面访问失败。"""
    page.context.route("**/*", lambda route: route.fulfill(status=503, body="unavailable"))
    result = LoginFlow(HomePage(page)).login()
    assert result.status == "page_error"
    assert "503" in result.message


def test_stop_before_typing_on_challenge(page, baidu_stub):
    """让表单在首次加载时就带有验证控件，检查账号仍为空且表单没有提交。"""
    submissions = baidu_stub()
    page.add_init_script("""
      document.addEventListener('DOMContentLoaded', () => {
        document.querySelector('form').insertAdjacentHTML(
          'afterbegin', '<input name="verifyCode" placeholder="验证码">');
      });
    """)
    result = LoginFlow(HomePage(page)).login()
    assert result.status == "challenge"
    assert page.locator('[name="userName"]').input_value() == ""
    assert not submissions


def test_success_after_frame_removed(page, baidu_stub):
    """模拟提交后子框架被移除的页面切换，等待主文档出现登录成功证据。"""
    # 子页面提交后通过消息通知父页移除 iframe，并在父页显示菜单，模拟跨文档更新。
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
    result = LoginFlow(HomePage(page)).login(timeout_ms=2500)
    assert result.succeeded, result.message
    assert len(submissions) == 1


def test_no_submission_when_consent_is_disabled(page, baidu_stub):
    """协议可见但被禁用且未勾选时，应给出明确原因并阻止提交。"""
    submissions = baidu_stub(agreement="disabled")
    result = LoginFlow(HomePage(page)).login()
    assert result.status == "page_error"
    assert "协议未勾选" in result.message
    assert not submissions


def test_challenge_preserves_redacted_error_text(page, baidu_stub):
    """验证提示中包含本次账号时，保留原因并以占位符替换账号原文。"""
    submissions = baidu_stub(outcome="errorWithChallenge")
    result = LoginFlow(HomePage(page)).login(timeout_ms=2500)
    assert result.status == "challenge"
    assert "账号 [测试账号] 需验证" in result.message
    assert "@example.invalid" not in result.message
    assert len(submissions) == 1


def test_challenge_appears_while_reading_error(page, baidu_stub, monkeypatch):
    """模拟异步回包刚好发生在读错误文字前，验证码与错误文字同一轮出现。"""
    submissions = baidu_stub(outcome="disappear")
    original = LoginPage.error_message

    def read_after_update(panel):
        """只在第一次读取时插入验证控件和错误提示，再调用原方法读取真实内容。"""
        if not panel.page.locator('[name="verifyCode"]').count():
            panel.page.evaluate("""() => document.body.insertAdjacentHTML("beforeend",
                '<div class="login-error">需验证</div><input name="verifyCode">')""")
        return original(panel)

    # 让验证码和错误同时可见，检查流程先识别需要验证的状态，再保留提示内容。
    monkeypatch.setattr(LoginPage, "error_message", read_after_update)
    result = LoginFlow(HomePage(page)).login(timeout_ms=2500)
    assert result.status == "challenge"
    assert "需验证" in result.message
    assert len(submissions) == 1


def test_home_keeps_its_original_window(driver, page, baidu_stub):
    """页面对象构造后固定实际窗口，后续切换不改变原操作目标。"""
    submissions = baidu_stub(outcome="success")
    home = HomePage(driver)
    # 故意切换到空白页。完整登录结束时该页仍应被选中且地址未变。
    other = driver.new_tab("other")
    assert home.page is page
    result = LoginFlow(home).login(LoginCase.load(), timeout_ms=2500)
    assert result.succeeded and len(submissions) == 1
    assert driver.page is other and other.url == "about:blank"


def test_stop_before_password_when_username_triggers_challenge(page, baidu_stub):
    """填写账号触发验证时，密码输入和提交都应停止。"""
    submissions = baidu_stub()
    page.add_init_script("""
      document.addEventListener('DOMContentLoaded', () => {
        document.querySelector('[name="userName"]').oninput = () => {
          document.querySelector('form').insertAdjacentHTML(
            'beforeend', '<input name="verifyCode">');
        };
      });
    """)
    result = LoginFlow(HomePage(page)).login()
    assert result.status == "challenge"
    assert page.locator('[name="password"]').input_value() == ""
    assert not submissions


def test_login_frame_locator_can_read_the_bound_document(page, baidu_stub):
    """显式进入 iframe 并填写账号，检查站点校验能从 FrameLocator 解析实际文档。"""
    submissions = baidu_stub(layout="iframe")
    LoginFlow(HomePage(page)).open_form()
    # 单独覆盖手动进入 iframe 的路径，区别于流程自动枚举原生 Frame 的路径。
    panel = LoginPage(page).in_frame(page.locator("iframe"))
    panel.fill_username("frame-only")
    panel.expect_username("frame-only")
    assert not submissions
