from dataclasses import asdict, replace

import pytest

from core.config import current_settings
from flow.baidu import login_flow
from flow.baidu.login_flow import LoginCase
from page.baidu.home_page import LoginResult
from page.baidu.login_page import Credentials, is_baidu_page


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


@pytest.mark.parametrize("change", ["missing", "unknown", "enabled", "runtime"])
def test_login_model_rejects_wrong_fields_without_echoing_input(monkeypatch, change):
    data = asdict(LoginCase.load())
    if change != "runtime":
        del data["result_timeout_ms"]
    if change == "missing":
        del data["password_length"]
    elif change == "unknown":
        data["private-key"] = "private-value"
    elif change == "enabled":
        data["enabled"] = False
    monkeypatch.setattr(login_flow, "load_dataset", lambda *args, **kwargs: data)
    with pytest.raises(ValueError, match="entry.yaml 字段") as exc:
        LoginCase.load()
    assert "private" not in str(exc.value)


def test_result_timeout_comes_from_runtime(monkeypatch):
    monkeypatch.setitem(current_settings().browser, "result_timeout_ms", 5555)
    assert LoginCase.load().result_timeout_ms == 5555


def test_redaction_allows_blank_fields():
    assert Credentials("", "sample").redact("sample 为空") == "[已隐藏] 为空"
    assert Credentials("sample", "").redact("sample 为空") == "[测试账号] 为空"


def test_unexpected_details_in_site_message_are_hidden():
    inputs = Credentials("first", "second")
    for hint in (
        "a@example.invalid",
        "拨打 123-456-7890",
        "https://example.invalid/?token=test",
        "密码" * 70,
    ):
        assert inputs.redact(hint) == "页面提示已隐藏"
    assert inputs.redact("账号或密码错误") == "账号或密码错误"
