"""检查登录入口参数、站点范围、凭据脱敏以及业务结果判定。"""

from dataclasses import asdict, replace

import pytest

from core.config import current_settings
from flow.baidu import login_flow
from flow.baidu.login_flow import LoginCase
from page.baidu.home_page import LoginResult
from page.baidu.login_page import Credentials, is_baidu_page


def test_ephemeral_data_and_redaction():
    """确认每次调用生成临时凭据，且提示脱敏和对象调试输出都不会回显凭据。"""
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
    """从有效模型替换一个字段，逐项验证入口、前缀、密码长度和结果等待时间的约束。"""
    with pytest.raises(ValueError):
        replace(LoginCase.load(), **invalid)


def test_only_success_is_success():
    """仅 success 可判定为登录成功，其他状态需保留可阅读的页面提示。"""
    assert LoginResult("success", "用户菜单可见").succeeded
    for status in ("rejected", "timeout", "page_error", "challenge"):
        result = LoginResult(status, "页面提示")
        assert not result.succeeded
        assert "页面提示" in result.description


def test_site_boundary():
    """限制到百度的 HTTPS 主机和子域，拒绝域名后缀拼接和用户信息中的伪装域名。"""
    assert is_baidu_page("https://passport.baidu.com/v2/")
    assert not is_baidu_page("https://www.baidu.com.example.invalid/")
    assert not is_baidu_page("https://www.baidu.com@example.invalid/")
    assert not is_baidu_page("http://www.baidu.com/")


@pytest.mark.parametrize("change", ["missing", "unknown", "enabled", "runtime"])
def test_login_model_rejects_wrong_fields_without_echoing_input(monkeypatch, change):
    """检查入口数据只能包含指定字段，并且结构错误报告不会包含未知字段的私有内容。"""
    data = asdict(LoginCase.load())
    # 模型包含从根配置补入的时限。仅在模拟混入运行参数时故意保留这个字段。
    if change != "runtime":
        del data["result_timeout_ms"]
    if change == "missing":
        del data["password_length"]
    elif change == "unknown":
        data["private-key"] = "private-value"
    elif change == "enabled":
        data["enabled"] = False
    # 替换读取结果以单独测试登录模型，文件格式错误由数据读取层测试覆盖。
    monkeypatch.setattr(login_flow, "load_dataset", lambda *args, **kwargs: data)
    with pytest.raises(ValueError, match="entry.yaml 字段") as exc:
        LoginCase.load()
    assert "private" not in str(exc.value)


def test_result_timeout_comes_from_runtime(monkeypatch):
    """运行配置变更后，新加载的登录模型应使用本轮提交后的观察时限。"""
    monkeypatch.setitem(current_settings().browser, "result_timeout_ms", 5555)
    assert LoginCase.load().result_timeout_ms == 5555


def test_redaction_allows_blank_fields():
    """空账号或密码需要跳过字符串替换，防止在提示的每个字符间插入占位符。"""
    assert Credentials("", "sample").redact("sample 为空") == "[已隐藏] 为空"
    assert Credentials("sample", "").redact("sample 为空") == "[测试账号] 为空"


def test_unexpected_details_in_site_message_are_hidden():
    """站点提示含其他联系方式、令牌地址或超长文本时整体隐藏，正常拒绝原因仍可读。"""
    inputs = Credentials("first", "second")
    for hint in (
        "a@example.invalid",
        "拨打 123-456-7890",
        "https://example.invalid/?token=test",
        "密码" * 70,
    ):
        assert inputs.redact(hint) == "页面提示已隐藏"
    assert inputs.redact("账号或密码错误") == "账号或密码错误"
