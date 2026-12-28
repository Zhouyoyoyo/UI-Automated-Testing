"""组合首页和登录面板。只使用页面的业务方法，不在流程里写定位和元素操作。"""

import re
from dataclasses import dataclass, fields

import allure
from playwright.sync_api import Error

from core.config import ROOT, current_settings
from core.data import load_dataset
from core.data_utils import DataUtils
from page.baidu.home_page import HomePage, LoginResult
from page.baidu.login_page import Agreement, Credentials, LoginPage, VerificationRequired


@dataclass(frozen=True)
class LoginCase:
    id: str
    url: str
    account_prefix: str
    password_length: int
    result_timeout_ms: int

    @classmethod
    def load(cls) -> "LoginCase":
        data = load_dataset("entry", expected=dict, directory=ROOT / "testdata" / "baidu")
        # 独立模型只接受自身字段。enabled 是 @pytest.mark.cases 参数行的开关。
        names = [item.name for item in fields(cls) if item.name != "result_timeout_ms"]
        if data.keys() != set(names):
            raise ValueError(f"entry.yaml 字段缺失或多余，需且仅需 {', '.join(names)}")
        return cls(**data, result_timeout_ms=current_settings().browser.result_timeout_ms)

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
        return Credentials(
            DataUtils.random_email(self.account_prefix),
            DataUtils.random_password(self.password_length),
        )


class LoginFlow:
    def __init__(self, home: HomePage):
        self.home = home

    def open_form(self, *, timeout: float | None = None) -> LoginPage:
        """多个离线用例共用的前置步骤，不填写凭据、不提交。"""
        self.home.open(LoginCase.load().url)
        return self.home.open_login(timeout=timeout)

    def login(self, case: LoginCase | None = None, *, timeout_ms: int | None = None) -> LoginResult:
        """只提交一次。调用方根据场景判定业务结果，遇到人工验证即停止。"""
        case = case or LoginCase.load()
        credentials = case.generate()
        agreement: Agreement = "unknown"
        stage = "打开百度首页"
        try:
            with allure.step(stage):
                self.home.open(case.url)
            stage = "点击右上角登录，切换至用户名登录"
            with allure.step(stage):
                panel = self.home.open_login()
            stage = "填写随机测试账号和密码"
            with allure.step(stage):
                panel.fill_credentials(credentials)
            stage = "检查并勾选协议"
            with allure.step(stage):
                agreement = panel.accept_agreement()
                if agreement == "absent":
                    allure.attach("当前页面未显示协议选项", "协议检查", allure.attachment_type.TEXT)
            stage = "点击登录"
            with allure.step(stage):
                panel.submit(credentials)
            stage = "检查登录状态与页面提示"
            with allure.step(stage):
                return self.home.wait_for_login_result(
                    credentials, agreement, timeout_ms or case.result_timeout_ms
                )
        except VerificationRequired as exc:
            return LoginResult("challenge", str(exc), agreement)
        except (Error, RuntimeError) as exc:
            detail = credentials.redact(str(exc).splitlines()[0])
            return LoginResult("page_error", f"{stage}未完成，{detail}", agreement)
