"""多环境和 YAML 参数化均使用本地登录页，同一份定位规则只维护一次。"""

import pytest

from business.baidu.login.offline.site import mount, open_panel
from business.baidu.login.page import BaiduHome, BaiduLoginPanel, Credentials


def test_login_environment(page, env, report):
    """相对路径取自浏览器配置。登录入口和表单的响应均由本地提供。"""
    url = env.base_url + "login"
    title = env.variables.get("login_title", "登录")
    submissions = mount(page, layout="redirect", entry=url, title=title)
    home = BaiduHome(page)
    home.goto("login")
    home.expect_url(url)
    home.expect_title(title)
    home.open_login()
    panel = BaiduLoginPanel.open_password_mode(page)
    panel.expect_visible("username")
    panel.expect_visible("password")
    panel.expect_checked("agreement", False)
    assert not submissions
    report.result("ready", f"{env.name} 登录表单可用")


@pytest.mark.cases
def test_login_fields(page, case, report):
    """直接验证本地表单，覆盖空字段和未勾选协议，不改变正常登录步骤。"""
    submissions = mount(page, outcome="validate")
    home = BaiduHome(page)
    panel = open_panel(page)
    credentials = Credentials(case["username"], case["password"])
    panel.fill_credentials(credentials)
    if case["agree"]:
        panel.accept_agreement()
    panel.submit(credentials)

    if case["error"]:
        panel.expect_text("error", case["error"])
        assert not home.signed_in()
        report.result("rejected", case["error"])
    else:
        home.expect_visible("user_menu")
        assert home.signed_in()
        report.result("success", "已显示用户菜单")
    assert len(submissions) == 1
    assert submissions[0]["agreed"] is case["agree"]
