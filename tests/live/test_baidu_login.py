import allure
import pytest
from playwright.sync_api import Page

from business.baidu.login import login
from business.baidu.models import LoginCase


@pytest.mark.live
@pytest.mark.flaky(reruns=0)
@allure.feature("百度登录")
@allure.title("从百度首页进入用户名登录并检查实际登录结果")
def test_baidu_login(page: Page, report):
    case = LoginCase.load()
    allure.dynamic.id(case.id)
    result = login(page, case)

    description = result.description
    report.result(status=result.status, message=description, title="登录结果")
    # 真实入口只在确认登录状态后通过，预期中的账号错误也应明确返回失败。
    if not result.succeeded:
        pytest.fail(description, pytrace=False)
