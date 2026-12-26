import re
from time import monotonic

from playwright.sync_api import Error, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from core.base_page import BasePage
from core.login import Agreement, Credentials, is_baidu_page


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
        with cls(page).action("识别登录页面并切换用户名模式"):
            return cls._wait_for_form(page, timeout_ms)

    @classmethod
    def _wait_for_form(cls, page: Page, timeout_ms: int) -> "BaiduLoginPanel":
        deadline = monotonic() + timeout_ms / 1000
        while monotonic() < deadline:
            for panel in cls.panels(page):
                if (
                    panel.visible("username").is_visible()
                    and panel.visible("password").is_visible()
                ):
                    return panel
                switch = panel.visible("switch")
                if switch.is_visible():
                    panel.click(switch)
                    panel.wait_for(panel.visible("username"))
                    panel.wait_for(panel.visible("password"))
                    return panel
                panel.check_challenge()
            # 每次等待主文档出现入口的同时，定期重新发现后加载的子框架。
            main = cls(page)
            try:
                main.find("switch").or_(main.find("password")).filter(visible=True).first.wait_for(
                    timeout=250
                )
            except PlaywrightTimeout:
                continue
        raise RuntimeError("未找到用户名登录入口或密码表单，请检查页面版本或网络")

    def check_challenge(self, credentials: Credentials | None = None):
        if self.visible("challenge").is_visible():
            hint = self.error_message() if credentials else ""
            detail = f"。页面提示为“{credentials.redact(hint)}”" if credentials and hint else ""
            raise VerificationRequired(f"页面出现验证码或安全验证，已停止自动操作{detail}")

    def fill_credentials(self, credentials: Credentials):
        self.check_challenge()
        if not is_baidu_page(self.root.url):
            raise RuntimeError("表单已离开百度站点，停止输入")
        try:
            self.fill(self.visible("username"), credentials.username)
            self.fill(self.visible("password"), credentials.password)
        except Error:
            # Playwright 的 fill 调用日志可能包含实参，避免将其传给报告。
            raise RuntimeError("无法填写账号或密码，请检查表单的可编辑状态") from None

    def accept_agreement(self) -> Agreement:
        with self.action("核对协议选项", "agreement"):
            return self._accept_agreement()

    def _accept_agreement(self) -> Agreement:
        checkbox, label = self.visible("agreement"), self.visible("agreement_label")
        # 独立登录页可能只有“记住登录”。禁止使用第一个 checkbox 兜底。
        if not checkbox.is_visible():
            if not label.is_visible():
                return "absent"
            # 某些 UI 隐藏原生控件，仅显示关联的 label。
            # label.control 会跟随 for 属性或内嵌控件，防止误选另一登录模式的隐藏协议。
            state = label.evaluate("label => label.control?.checked")
            if state is None:
                raise RuntimeError("协议控件无法识别，已停止提交")
            if not state:
                self.click(label)
            if not label.evaluate("label => label.control?.checked"):
                raise RuntimeError("点击协议标签后未能确认勾选，已停止提交")
            return "checked"
        if not checkbox.is_checked():
            if not checkbox.is_enabled():
                raise RuntimeError("协议未勾选且控件不可用，已停止提交")
            self.check(checkbox)
        if not checkbox.is_checked():
            raise RuntimeError("未能确认协议已勾选，已停止提交")
        return "checked"

    def submit(self, credentials: Credentials):
        self.check_challenge(credentials)
        if not is_baidu_page(self.root.url):
            raise RuntimeError("表单已离开百度站点，停止提交")
        self.click(self.visible("submit"))

    def error_message(self) -> str:
        # 通用错误节点常驻 DOM 且初始为空，空节点不能代表登录被拒绝。
        messages = self.find("error").filter(visible=True, has_text=re.compile(r"\S"))
        return " ".join(text.strip() for text in messages.all_inner_texts() if text.strip())
