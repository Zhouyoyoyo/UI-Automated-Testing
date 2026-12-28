"""首页的登录入口、环境信息和登录后的状态判断。"""

from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Literal

from playwright.sync_api import Error, Locator

from core.base_page import BasePage
from page.baidu.login_page import Agreement, Credentials, LoginPage, is_baidu_page

LoginStatus = Literal["success", "rejected", "challenge", "timeout", "page_error"]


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


class HomePage(BasePage):
    locators = Path(__file__).with_suffix(".yaml")

    def open(self, url: str) -> None:
        if not is_baidu_page(url):
            raise RuntimeError("仅允许打开百度站点")
        response = self.goto(url, wait_until="domcontentloaded")
        if response is None or not response.ok:
            code = response.status if response else "无响应"
            raise RuntimeError(f"首页加载失败，HTTP {code}")
        if not is_baidu_page(self.page.url):
            raise RuntimeError("首页跳转到了非百度站点，已停止")

    def open_environment(self) -> None:
        """使用当前会话的 base_url 解析相对路径。"""
        self.goto("login")

    def expect_environment(self, url: str, title: str) -> None:
        self.expect_url(url)
        self.expect_title(title)

    def _login_entry(self) -> Locator:
        # 点击与登录成功判定共用同一套规则。优先右上角入口，再看可见的链接或按钮。
        primary = self.visible("login_entry")
        if primary.is_visible():
            return primary
        return self.find("login_link").or_(self.find("login_button")).filter(visible=True).first

    def open_login(self, *, timeout: float | None = None) -> LoginPage:
        self.click(self._login_entry(), timeout=timeout)
        return LoginPage.open_password_mode(self.page)

    def expect_signed_in(self, *, refresh: bool = False) -> None:
        if refresh:
            self.reload()
        self.expect_visible("user_menu")
        with self.action("确认已登录"):
            if not self.signed_in():
                raise AssertionError("登录入口仍可见或用户菜单不可用")

    def expect_signed_out(self, *, refresh: bool = False) -> None:
        if refresh:
            self.reload()
        self.expect_visible(self._login_entry())
        self.expect_hidden("user_menu")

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
                    message, password_visible = LoginPage.feedback(self.page, credentials)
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
