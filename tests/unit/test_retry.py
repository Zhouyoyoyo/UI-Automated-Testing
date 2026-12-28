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
        (Error("Locator.fill: error\nnet::ERR_CONNECTION_RESET"), "other"),
        (ValueError("net::ERR_CONNECTION_REFUSED"), "other"),
        (AssertionError("timeout"), "assertion"),
        (pytest.fail.Exception("登录被拒绝"), "business"),
        (None, "other"),
    ],
)
def test_classification_uses_exception_type_and_known_network_errors(error, category):
    assert classify(error) == category
