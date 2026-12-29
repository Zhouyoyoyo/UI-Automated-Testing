"""三种登录目标共用页面对象。通过标记区分真实入口、本地环境检查和表单参数行。"""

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
    """运行一次真实入口流程，在报告中保留结果和页面提示，仅确认登录成功才通过。

    live 标记由收集钩子筛选。此入口显式禁止重跑，防止一次执行多次提交表单。
    """
    # 将稳定的用例 ID 交给 Allure，随机输入只在本次流程内部生成。
    case = LoginCase.load()
    allure.dynamic.id(case.id)
    result = LoginFlow(HomePage(page)).login(case)

    description = result.description
    # 先写入业务结果再决定是否失败，否则 pytest.fail 后的报告代码不会执行。
    report.result(status=result.status, message=description, title="登录结果")
    # 真实入口只在确认登录状态后通过，预期中的账号错误也应明确返回失败。
    if not result.succeeded:
        pytest.fail(description, pytrace=False)


def test_login_environment(page, env, report):
    """相对路径取自浏览器配置。登录入口和表单的响应均由本地提供。"""
    url = env.base_url + "login"
    title = env.variables.get("login_title", "登录")
    # 拦截规则使用完整地址，页面方法只导航相对路径，从而验证 Context 的基址解析。
    submissions = mount(page, layout="redirect", entry=url, title=title)
    home = HomePage(page)
    home.open_environment()
    home.expect_environment(url, title)
    home.open_login().expect_ready()
    # 该组只检查环境与控件。若站点收到提交，说明前置操作越过了测试范围。
    assert not submissions
    report.result("ready", f"{env.name} 登录表单可用")


@pytest.mark.cases
def test_login_fields(page, case, report):
    """直接验证本地表单，覆盖空字段和未勾选协议，不改变正常登录步骤。"""
    submissions = mount(page, outcome="validate")
    home = HomePage(page)
    panel = LoginFlow(home).open_form()
    # 仅复用进入表单的动作。当前行自行决定输入及是否勾选，才能覆盖空值与未勾选场景。
    credentials = Credentials(case["username"], case["password"])
    panel.fill_credentials(credentials)
    if case["agree"]:
        panel.accept_agreement()
    panel.submit(credentials)

    # 填写预期错误的行要同时核对提示和未登录状态，单凭表单仍可见无法证明拒绝原因。
    if case["error"]:
        panel.expect_error(case["error"])
        home.expect_signed_out()
        report.result("rejected", case["error"])
    else:
        home.expect_signed_in()
        report.result("success", "已显示用户菜单")
    # 页面显示正确仍可能发生重复提交。独立检查模拟页面实际收到的次数与协议值。
    assert len(submissions) == 1
    assert submissions[0]["agreed"] is case["agree"]
