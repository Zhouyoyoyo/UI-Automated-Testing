import allure
import pytest
from playwright.sync_api import Page

from flow.baidu.login_flow import LoginCase, LoginFlow
from page.baidu.home_page import HomePage
from page.baidu.login_page import Credentials
from tests.support.login_stub import mount


@pytest.mark.live
@pytest.mark.flaky(reruns=0)
@allure.feature("百度登录")
@allure.title("从百度首页进入用户名登录并检查实际登录结果")
def test_baidu_login(page: Page, report):
    case = LoginCase.load()
    allure.dynamic.id(case.id)
    result = LoginFlow(HomePage(page)).login(case)

    description = result.description
    report.result(status=result.status, message=description, title="登录结果")
    # 真实入口只在确认登录状态后通过，预期中的账号错误也应明确返回失败。
    if not result.succeeded:
        pytest.fail(description, pytrace=False)


def test_login_environment(page, env, report):
    """相对路径取自浏览器配置。登录入口和表单的响应均由本地提供。"""
    url = env.base_url + "login"
    title = env.variables.get("login_title", "登录")
    submissions = mount(page, layout="redirect", entry=url, title=title)
    home = HomePage(page)
    home.open_environment()
    home.expect_environment(url, title)
    home.open_login().expect_ready()
    assert not submissions
    report.result("ready", f"{env.name} 登录表单可用")


@pytest.mark.cases
def test_login_fields(page, case, report):
    """直接验证本地表单，覆盖空字段和未勾选协议，不改变正常登录步骤。"""
    submissions = mount(page, outcome="validate")
    home = HomePage(page)
    panel = LoginFlow(home).open_form()
    credentials = Credentials(case["username"], case["password"])
    panel.fill_credentials(credentials)
    if case["agree"]:
        panel.accept_agreement()
    panel.submit(credentials)

    if case["error"]:
        panel.expect_error(case["error"])
        home.expect_signed_out()
        report.result("rejected", case["error"])
    else:
        home.expect_signed_in()
        report.result("success", "已显示用户菜单")
    assert len(submissions) == 1
    assert submissions[0]["agreed"] is case["agree"]
