"""为分类重跑提供异常样本，区分超时、连接失败、业务失败和程序错误。"""

from socket import gaierror

import pytest
from playwright.sync_api import Error
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from core.hooks.retry import classify


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (PlaywrightTimeout("Locator.click"), "timeout"),
        (TimeoutError(), "timeout"),
        (ConnectionResetError(), "network"),
        (gaierror(), "network"),
        (Error("Page.goto: net::ERR_CONNECTION_REFUSED at https://demo.invalid/"), "network"),
        (Error("Page.goto: NS_ERROR_UNKNOWN_HOST"), "network"),
        (Error("Page.goto: net::ERR_CERT_INVALID"), "other"),
        # 后续行可能来自浏览器调用日志，即使含有网络故障码也不能改变当前异常类别。
        (Error("Locator.fill: error\nnet::ERR_CONNECTION_RESET"), "other"),
        (ValueError("net::ERR_CONNECTION_REFUSED"), "other"),
        (AssertionError("timeout"), "assertion"),
        (pytest.fail.Exception("登录被拒绝"), "business"),
        (None, "other"),
    ],
)
def test_classification_uses_exception_type_and_known_network_errors(error, category):
    """优先按异常类型分类，只有浏览器异常首行的已知故障码才能触发网络分类。"""
    assert classify(error) == category
