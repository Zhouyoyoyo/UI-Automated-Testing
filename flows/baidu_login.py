from time import monotonic

import allure
from playwright.sync_api import Error, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from components.baidu_login import BaiduLoginPanel, VerificationRequired
from core.driver import Driver
from core.login import Agreement, Credentials, LoginCase, LoginResult
from pages.baidu_home import BaiduHome


class BaiduLoginFlow:
    def __init__(self, page: Page | Driver):
        self.home = BaiduHome(page)
        self.page = self.home.page

    def run(self, case: LoginCase | None = None, *, timeout_ms: int | None = None) -> LoginResult:
        case = case or LoginCase.load()
        credentials = case.generate()
        agreement: Agreement = "unknown"
        stage = "打开百度首页"
        try:
            with allure.step(stage):
                self.home.open(case.url)
            stage = "点击右上角登录，切换至用户名登录"
            with allure.step(stage):
                self.home.open_login()
                panel = BaiduLoginPanel.open_password_mode(self.page)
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
            with allure.step(stage), self.home.action("读取登录状态与提示"):
                return self._outcome(credentials, agreement, timeout_ms or case.result_timeout_ms)
        except VerificationRequired as exc:
            return LoginResult("challenge", str(exc), agreement)
        except (Error, RuntimeError) as exc:
            detail = credentials.redact(str(exc).splitlines()[0])
            return LoginResult("page_error", f"{stage}未完成，{detail}", agreement)

    def _outcome(
        self, credentials: Credentials, agreement: Agreement, timeout_ms: int
    ) -> LoginResult:
        deadline = monotonic() + timeout_ms / 1000
        while monotonic() < deadline:
            try:
                panels = BaiduLoginPanel.panels(self.page)
                for panel in panels:
                    panel.check_challenge(credentials)
                    message = panel.error_message()
                    if message:
                        return LoginResult("rejected", credentials.redact(message), agreement)
                if self.home.signed_in() and not any(
                    p.visible("password").is_visible() for p in panels
                ):
                    return LoginResult("success", "已显示登录后的用户菜单", agreement)
            except Error as exc:
                # 登录跳转时 iframe 可能正好被销毁。只重新读取状态，不再点击登录。
                transient = ("frame was detached", "execution context was destroyed")
                if not any(reason in str(exc).lower() for reason in transient):
                    raise
            # 错误可能来自子框架，成功也可能触发主文档跳转，分段等候两者。
            remaining = int((deadline - monotonic()) * 1000)
            if remaining <= 0:
                break
            try:
                self.home.visible("user_menu").wait_for(timeout=min(200, remaining))
            except PlaywrightTimeout:
                continue
        return LoginResult("timeout", "未看到登录后的用户菜单，也未收到明确的失败提示", agreement)
