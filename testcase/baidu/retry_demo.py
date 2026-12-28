"""只模拟离线登录入口故障。重跑期间不填写、不提交。"""

import pytest

from flow.baidu.login_flow import LoginFlow
from page.baidu.home_page import HomePage
from tests.support.login_stub import mount


@pytest.mark.parametrize("fault", ["timeout", "network"])
def test_login_retry(page, request, fault):
    attempt = getattr(request.node, "execution_count", 1)
    # 超时在第二次恢复，网络在第三次恢复。重跑决策交给 pytest 钩子。
    failures = {"timeout": 1, "network": 2}
    active_fault = fault if attempt <= failures[fault] else None
    mount(page, fault=active_fault)
    timeout = 500 if active_fault == "timeout" else None
    panel = LoginFlow(HomePage(page)).open_form(timeout=timeout)
    panel.expect_ready()
