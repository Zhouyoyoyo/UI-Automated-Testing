import logging

import allure
import pytest
from playwright.sync_api import Page

from core.login import LoginCase
from flows.baidu_login import BaiduLoginFlow


@pytest.mark.live
@pytest.mark.flaky(reruns=0)
@allure.feature("百度登录")
@allure.title("从百度首页进入用户名登录并检查实际登录结果")
def test_baidu_login(page: Page, request: pytest.FixtureRequest):
    case = LoginCase.load()
    allure.dynamic.id(case.id)
    result = BaiduLoginFlow(page).run(case)

    description = result.description
    request.node.user_properties.extend(
        [("login_status", result.status), ("login_message", description)]
    )
    logging.info("%s ｜ %s", case.id, description)
    allure.attach(description, "登录结果", allure.attachment_type.TEXT)
    # 演示要求判断是否真正登录。即使是预期中的账号错误，也要明确返回失败。
    if not result.succeeded:
        pytest.fail(description, pytrace=False)
