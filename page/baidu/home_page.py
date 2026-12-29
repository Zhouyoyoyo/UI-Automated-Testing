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
    """一次登录尝试的只读结果，供测试函数判定和报告展示。

    status 记录成功、拒绝、人工验证、超时或页面异常。message 只接收已脱敏的提示。
    若流程在核对协议前结束，agreement 保留 unknown，避免误报为用户没有勾选。
    """

    status: LoginStatus
    message: str
    agreement: Agreement = "unknown"

    @property
    def succeeded(self) -> bool:
        """仅当首页已确认登录成功才返回真，表单消失或未返回错误均不足以通过。"""
        return self.status == "success"

    @property
    def description(self) -> str:
        """拼接结果、提示与协议状态，让终端、报告附件和失败原因采用同一份描述。"""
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
    """管理首页入口和登录后的用户菜单，始终保留构造时绑定的浏览器窗口。

    首页与登录面板可同时存在。面板可能在子文档内，因此由 LoginPage 查找输入区域，
    再回到首页核对用户菜单。定位表随 Python 文件放置，便于一起维护。
    """

    locators = Path(__file__).with_suffix(".yaml")

    def open(self, url: str) -> None:
        """打开指定首页并核对导航响应。入口非法、HTTP 失败或跳出站点时立即中止。"""
        if not is_baidu_page(url):
            raise RuntimeError("仅允许打开百度站点")
        # 等主文档就绪即可，随后各页面操作继续等待自己的控件，避免受无关资源拖累。
        response = self.goto(url, wait_until="domcontentloaded")
        if response is None or not response.ok:
            code = response.status if response else "无响应"
            raise RuntimeError(f"首页加载失败，HTTP {code}")
        # 浏览器可能已经跟随重定向，后续操作必须以最终页面的域名为准。
        if not is_baidu_page(self.page.url):
            raise RuntimeError("首页跳转到了非百度站点，已停止")

    def open_environment(self) -> None:
        """使用当前会话的 base_url 解析相对路径。"""
        self.goto("login")

    def expect_environment(self, url: str, title: str) -> None:
        """分别校验解析后的完整地址和环境标题，便于区分基址错误与页面内容错误。"""
        self.expect_url(url)
        self.expect_title(title)

    def _login_entry(self) -> Locator:
        """返回当前可用的入口定位器。即使暂未出现，也让后续点击按超时设置等待。"""
        # 点击与登录成功判定共用同一套规则。优先右上角入口，再看可见的链接或按钮。
        primary = self.visible("login_entry")
        if primary.is_visible():
            return primary
        return self.find("login_link").or_(self.find("login_button")).filter(visible=True).first

    def open_login(self, *, timeout: float | None = None) -> LoginPage:
        """点击入口，返回绑定到实际表单文档的 LoginPage。

        timeout 以毫秒计，仅覆盖入口点击。切换登录模式时使用面板自己的等待期限。
        """
        self.click(self._login_entry(), timeout=timeout)
        return LoginPage.open_password_mode(self.page)

    def expect_signed_in(self, *, refresh: bool = False) -> None:
        """等待用户菜单出现，并核实原登录入口已消失。跨标签验证时可先刷新读取共享状态。"""
        if refresh:
            self.reload()
        self.expect_visible("user_menu")
        with self.action("确认已登录"):
            if not self.signed_in():
                raise AssertionError("登录入口仍可见或用户菜单不可用")

    def expect_signed_out(self, *, refresh: bool = False) -> None:
        """核对入口可见且菜单隐藏。保留当前输入时沿用默认值，跨窗复核时可要求刷新。"""
        if refresh:
            self.reload()
        self.expect_visible(self._login_entry())
        self.expect_hidden("user_menu")

    def signed_in(self) -> bool:
        """即时检查站点、菜单与入口三项条件。结果轮询由调用方统一控制等待时间。"""
        return (
            is_baidu_page(self.page.url)
            and self.visible("user_menu").is_visible()
            and not self._login_entry().is_visible()
        )

    def wait_for_login_result(
        self, credentials: Credentials, agreement: Agreement, timeout_ms: int
    ) -> LoginResult:
        """在提交后轮询页面，返回 LoginResult，整个观察期间只读页面。

        credentials 用于清除错误提示中回显的输入，agreement 随各类结果原样返回。
        timeout_ms 约束轮询时间，遇到人工验证时由调用方单独生成 challenge 结果。
        """
        with self.action("读取登录状态与提示"):
            # 使用单调时钟，让 iframe 跳转和多轮检查共用同一个截止时间。
            deadline = monotonic() + timeout_ms / 1000
            menu = self.visible("user_menu")
            while True:
                try:
                    # 表单可能位于即将销毁的子文档。先处理验证和拒绝提示，再查主文档的成功标志。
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
                # 临时跳转只允许再次观察，超过截止时间后保留“结果未确认”的独立状态。
                if not self._wait_for_next_check(menu, deadline):
                    break
            return LoginResult("timeout", "未能确认登录成功，也未收到明确的失败提示", agreement)
