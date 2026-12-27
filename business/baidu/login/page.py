"""百度登录。用例调用 login，页面对象处理交互，测试函数判定业务预期。"""

import re
import secrets
import string
from dataclasses import dataclass, field, fields
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

import allure
from playwright.sync_api import Error, Locator, Page

from core.base_page import BasePage
from core.data import load_dataset
from core.driver import Driver

_FOLDER = Path(__file__).parent
_LOCATORS = _FOLDER / "locators.yaml"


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
        data = load_dataset("data", expected=dict, directory=_FOLDER)
        # 独立模型只接受自身字段。enabled 是 @pytest.mark.cases 参数行的开关。
        names = [item.name for item in fields(cls)]
        if data.keys() != set(names):
            raise ValueError(f"data.yaml 字段缺失或多余，需且仅需 {', '.join(names)}")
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


class VerificationRequired(Exception):
    """只报告当前验证状态，不自动完成或重试验证。"""


class BaiduLoginPanel(BasePage):
    locators = _LOCATORS

    @classmethod
    def panels(cls, page: Page):
        # 每次重新枚举，支持独立登录页、异步挂载的 iframe 和原页弹窗。
        return [cls(page, frame) for frame in page.frames if is_baidu_page(frame.url)]

    @classmethod
    def open_password_mode(cls, page: Page, timeout_ms: int = 10000) -> "BaiduLoginPanel":
        main = cls(page)
        with main.action("识别登录页面并切换用户名模式"):
            deadline = monotonic() + timeout_ms / 1000
            form = main.find("password").or_(main.find("challenge"))
            ready = form.or_(main.find("switch"))
            switched = False
            while True:
                for panel in cls.panels(page):
                    panel.check_challenge()
                    if (
                        panel.visible("username").is_visible()
                        and panel.visible("password").is_visible()
                    ):
                        return panel
                    if not switched and (switch := panel.visible("switch")).is_visible():
                        panel.click(switch)
                        # 模式切换可能直接出现安全验证。重新检查文档，避免反复点击。
                        switched = True
                        ready = form
                        break
                else:
                    # 刚点击切换时直接重读表单，其他情况下短暂等待。
                    if not main._wait_for_next_check(ready.filter(visible=True).first, deadline):
                        break
            raise RuntimeError("未找到用户名登录入口或密码表单，请检查页面版本或网络")

    def check_challenge(self, credentials: Credentials | None = None):
        if self.visible("challenge").is_visible():
            hint = self.error_message() if credentials else ""
            detail = f"。页面提示为“{credentials.redact(hint)}”" if credentials and hint else ""
            raise VerificationRequired(f"页面出现验证码或安全验证，已停止自动操作{detail}")

    def _check_form(self, credentials: Credentials):
        self.check_challenge(credentials)
        if not is_baidu_page(self.root.url):
            raise RuntimeError("表单已离开百度站点，停止操作")

    def fill_credentials(self, credentials: Credentials):
        self._check_form(credentials)
        # fill 统一遮蔽 Playwright 异常中的输入参数。
        self.fill(self.visible("username"), credentials.username)
        self.fill(self.visible("password"), credentials.password)

    def accept_agreement(self) -> Agreement:
        with self.action("核对协议选项", "agreement"):
            checkbox = self.visible("agreement")
            if checkbox.is_visible():
                if not checkbox.is_checked():
                    if not checkbox.is_enabled():
                        raise RuntimeError("协议未勾选且控件不可用，已停止提交")
                    self.check(checkbox)
                if not checkbox.is_checked():
                    raise RuntimeError("未能确认协议已勾选，已停止提交")
                return "checked"

            # 只核对协议标签关联的控件，避免误选“记住登录”。
            label = self.visible("agreement_label")
            if not label.is_visible():
                return "absent"
            checked = "label => label.control?.checked"
            state = label.evaluate(checked)
            if state is None:
                raise RuntimeError("协议控件无法识别，已停止提交")
            if not state:
                self.click(label)
                if not label.evaluate(checked):
                    raise RuntimeError("点击协议标签后未能确认勾选，已停止提交")
            return "checked"

    def submit(self, credentials: Credentials):
        self._check_form(credentials)
        self.click(self.visible("submit"))

    def error_message(self) -> str:
        # 通用错误节点常驻 DOM 且初始为空，空节点不能代表登录被拒绝。
        messages = self.find("error").filter(visible=True, has_text=re.compile(r"\S"))
        return " ".join(text.strip() for text in messages.all_inner_texts() if text.strip())

    @classmethod
    def feedback(cls, page: Page, credentials: Credentials) -> tuple[str, bool]:
        """优先检查所有文档里的验证提示，再返回脱敏错误及密码框是否仍可见。"""
        message = ""
        password_visible = False
        for panel in cls.panels(page):
            # 同一次页面更新可能同时带来错误和验证码。读完提示再核对验证，避免提前返回拒绝。
            message = message or panel.error_message()
            password_visible = password_visible or panel.visible("password").is_visible()
            panel.check_challenge(credentials)
        return credentials.redact(message), password_visible


class BaiduHome(BasePage):
    locators = _LOCATORS

    def open(self, url: str):
        response = self.goto(url, wait_until="domcontentloaded")
        if response is None or not response.ok:
            code = response.status if response else "无响应"
            raise RuntimeError(f"首页加载失败，HTTP {code}")
        if not is_baidu_page(self.page.url):
            raise RuntimeError("首页跳转到了非百度站点，已停止")

    def _login_entry(self) -> Locator:
        # 点击与登录成功判定共用同一套规则。优先右上角入口，再看可见的链接或按钮。
        primary = self.visible("login_entry")
        if primary.is_visible():
            return primary
        return self.find("login_link").or_(self.find("login_button")).filter(visible=True).first

    def open_login(self):
        self.click(self._login_entry())

    def signed_in(self) -> bool:
        return (
            is_baidu_page(self.page.url)
            and self.visible("user_menu").is_visible()
            and not self._login_entry().is_visible()
        )

    def wait_for_login_result(
        self, credentials: Credentials, agreement: Agreement, timeout_ms: int
    ) -> LoginResult:
        """提交后只读页面。表单可能位于正在跳转的子框架，用户菜单出现在主文档。"""
        with self.action("读取登录状态与提示"):
            deadline = monotonic() + timeout_ms / 1000
            menu = self.visible("user_menu")
            while True:
                try:
                    message, password_visible = BaiduLoginPanel.feedback(self.page, credentials)
                    if message:
                        return LoginResult("rejected", message, agreement)
                    if not password_visible and self.signed_in():
                        return LoginResult("success", "已显示登录后的用户菜单", agreement)
                except Error as exc:
                    # 跳转时框架可能被销毁，只重新观察，不重复点击登录。
                    transient = ("frame was detached", "execution context was destroyed")
                    if not any(reason in str(exc).lower() for reason in transient):
                        raise
                if not self._wait_for_next_check(menu, deadline):
                    break
            return LoginResult("timeout", "未能确认登录成功，也未收到明确的失败提示", agreement)


def login(
    page: Page | Driver | BaiduHome,
    case: LoginCase | None = None,
    *,
    timeout_ms: int | None = None,
) -> LoginResult:
    """执行一次登录，返回业务结果。预期与断言由调用方决定。"""
    home = page if isinstance(page, BaiduHome) else BaiduHome(page)
    case = case or LoginCase.load()
    credentials = case.generate()
    agreement: Agreement = "unknown"
    stage = "打开百度首页"
    try:
        with allure.step(stage):
            home.open(case.url)
        stage = "点击右上角登录，切换至用户名登录"
        with allure.step(stage):
            home.open_login()
            panel = BaiduLoginPanel.open_password_mode(home.page)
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
            return home.wait_for_login_result(
                credentials, agreement, timeout_ms or case.result_timeout_ms
            )
    except VerificationRequired as exc:
        return LoginResult("challenge", str(exc), agreement)
    except (Error, RuntimeError) as exc:
        detail = credentials.redact(str(exc).splitlines()[0])
        return LoginResult("page_error", f"{stage}未完成，{detail}", agreement)
