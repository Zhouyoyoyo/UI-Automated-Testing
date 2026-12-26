from dataclasses import replace

import pytest

from core.login import LoginCase, LoginResult, is_baidu_page


def test_ephemeral_data_and_redaction():
    case = LoginCase.load()
    first, second = case.generate(), case.generate()
    assert first.username != second.username
    assert first.password != second.password
    assert first.username.endswith("@example.invalid")
    assert len(first.password) == case.password_length
    text = first.redact(f"{first.username} 登录失败 {first.password}")
    assert text == "[测试账号] 登录失败 [已隐藏]"
    assert first.password not in repr(first)
    assert first.username not in repr(first)


@pytest.mark.parametrize(
    "invalid",
    [
        {"password_length": 2},
        {"account_prefix": "@"},
        {"result_timeout_ms": 0},
        {"url": "https://example.invalid/"},
    ],
)
def test_invalid_case(invalid):
    with pytest.raises(ValueError):
        replace(LoginCase.load(), **invalid)


def test_only_success_is_success():
    assert LoginResult("success", "用户菜单可见").succeeded
    for status in ("rejected", "timeout", "page_error", "challenge"):
        result = LoginResult(status, "页面提示")
        assert not result.succeeded
        assert "页面提示" in result.description


def test_site_boundary():
    assert is_baidu_page("https://passport.baidu.com/v2/")
    assert not is_baidu_page("https://www.baidu.com.example.invalid/")
    assert not is_baidu_page("https://www.baidu.com@example.invalid/")
    assert not is_baidu_page("http://www.baidu.com/")
