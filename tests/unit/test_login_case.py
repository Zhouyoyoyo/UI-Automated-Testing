from dataclasses import asdict, replace

import pytest

from business.baidu.login import page as login_page
from business.baidu.login.page import LoginCase, LoginResult, is_baidu_page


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
        {"password_length": 16.5},
        {"account_prefix": "@"},
        {"account_prefix": None},
        {"result_timeout_ms": 0},
        {"result_timeout_ms": True},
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


@pytest.mark.parametrize("change", ["missing", "unknown", "enabled"])
def test_login_model_rejects_wrong_fields_without_echoing_input(monkeypatch, change):
    data = asdict(LoginCase.load())
    if change == "missing":
        del data["password_length"]
    elif change == "unknown":
        data["private-key"] = "private-value"
    else:
        data["enabled"] = False
    monkeypatch.setattr(login_page, "load_dataset", lambda *args, **kwargs: data)
    with pytest.raises(ValueError, match="data.yaml 字段") as exc:
        LoginCase.load()
    assert "private" not in str(exc.value)
