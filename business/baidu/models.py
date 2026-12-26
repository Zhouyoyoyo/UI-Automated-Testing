"""数据驱动的登录用例与可报告的业务结果。"""

import re
import secrets
import string
from dataclasses import dataclass, field, fields
from typing import Literal
from urllib.parse import urlsplit

from core.data import load_dataset


def is_baidu_page(url: str) -> bool:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    return parsed.scheme == "https" and (host == "baidu.com" or host.endswith(".baidu.com"))


@dataclass(frozen=True)
class Credentials:
    username: str = field(repr=False)
    password: str = field(repr=False)

    def redact(self, text: str) -> str:
        return text.replace(self.username, "[测试账号]").replace(self.password, "[已隐藏]")


@dataclass(frozen=True)
class LoginCase:
    id: str
    url: str
    account_prefix: str
    password_length: int
    result_timeout_ms: int

    @classmethod
    def load(cls) -> "LoginCase":
        data = load_dataset("baidu_login", expected=dict)
        # 独立模型只接受自身字段。enabled 是 @pytest.mark.cases 参数行的开关。
        names = [item.name for item in fields(cls)]
        if data.keys() != set(names):
            raise ValueError(f"baidu_login.yaml 字段缺失或多余，需且仅需 {', '.join(names)}")
        return cls(**data)

    def __post_init__(self):
        if self.url != "https://www.baidu.com/":
            raise ValueError("百度演示的入口应为 https://www.baidu.com/")
        if not isinstance(self.account_prefix, str) or not re.fullmatch(
            "[a-zA-Z][a-zA-Z0-9]{0,11}", self.account_prefix
        ):
            raise ValueError("账号前缀须为字母开头的 1 至 12 位字母或数字")
        if type(self.password_length) is not int or not 12 <= self.password_length <= 32:
            raise ValueError("密码长度须为 12 至 32 位整数")
        if type(self.result_timeout_ms) is not int or self.result_timeout_ms <= 0:
            raise ValueError("登录结果等待时间须为正整数毫秒")

    def generate(self) -> Credentials:
        # 不生成手机号，不使用已有账号。每次运行独立生成一对虚构数据。
        username = f"{self.account_prefix}{secrets.token_hex(5)}@example.invalid"
        alphabet = string.ascii_letters + string.digits
        password = "".join(secrets.choice(alphabet) for _ in range(self.password_length))
        return Credentials(username, password)


LoginStatus = Literal["success", "rejected", "challenge", "timeout", "page_error"]
Agreement = Literal["checked", "absent", "unknown"]


@dataclass(frozen=True)
class LoginResult:
    status: LoginStatus
    message: str
    agreement: Agreement = "unknown"

    @property
    def succeeded(self) -> bool:
        return self.status == "success"

    @property
    def description(self) -> str:
        state = {
            "success": "登录成功",
            "rejected": "登录失败",
            "challenge": "需要人工验证",
            "timeout": "登录结果未确认",
            "page_error": "页面操作失败",
        }[self.status]
        protocol = {
            "checked": "协议已勾选",
            "absent": "页面未显示协议选项",
            "unknown": "尚未确认协议",
        }[self.agreement]
        return f"{state}｜{self.message}（{protocol}）"
