"""只模拟离线登录入口故障。重跑期间不填写、不提交。"""

import pytest

from flow.baidu.login_flow import LoginFlow
from page.baidu.home_page import HomePage
from tests.support.login_stub import mount


@pytest.mark.parametrize("fault", ["timeout", "network"])
def test_login_retry(page, request, fault):
    """按尝试序号切换离线路由。两种故障各有独立的 nodeid 和重跑记录。

    配合根目录 retry.yaml 执行。模拟站点只决定本轮是否恢复，失败分类和剩余额度由
    框架判定。若限制过严，测试会在表单就绪前失败，从而暴露错误配置。
    """
    # execution_count 从 1 开始。重试插件未提供序号时按首次尝试处理。
    attempt = getattr(request.node, "execution_count", 1)
    # 超时在第二次恢复，网络在第三次恢复。重跑决策交给 pytest 钩子。
    failures = {"timeout": 1, "network": 2}
    active_fault = fault if attempt <= failures[fault] else None
    mount(page, fault=active_fault)
    # 仅在故意隐藏入口时缩短点击等待。恢复后仍使用正常超时，避免慢机器误报。
    timeout = 500 if active_fault == "timeout" else None
    panel = LoginFlow(HomePage(page)).open_form(timeout=timeout)
    panel.expect_ready()
