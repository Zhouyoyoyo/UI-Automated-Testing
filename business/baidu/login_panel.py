import re
from time import monotonic

from playwright.sync_api import Page

from business.baidu.models import Agreement, Credentials, is_baidu_page
from core.base_page import BasePage


class VerificationRequired(Exception):
    """只报告当前验证状态，不自动完成或重试验证。"""


class BaiduLoginPanel(BasePage):
    locators = "baidu_login"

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
