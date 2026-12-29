"""登录面板。兼容当前页弹层、独立登录页和动态 iframe。"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

from playwright.sync_api import Page

from core.base_page import BasePage
from core.logger import is_public_text

Agreement = Literal["checked", "absent", "unknown"]


def is_baidu_page(url: str) -> bool:
    """核对 HTTPS 和完整主机名。子域必须以点分隔，防止相似域名被当成目标站点。"""
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    return parsed.scheme == "https" and (host == "baidu.com" or host.endswith(".baidu.com"))


@dataclass(frozen=True)
class Credentials:
    """一组仅供本次表单操作使用的输入。repr 隐去两字段，外部文案还需调用 redact。"""

    username: str = field(repr=False)
    password: str = field(repr=False)

    def redact(self, text: str) -> str:
        """替换本次输入在页面文案中的回显，合并空白，过滤额外联系方式和过长内容。"""
        # 空表单也是合法的测试输入，不能用空串替换每个字符间隙。
        for value, label in ((self.username, "[测试账号]"), (self.password, "[已隐藏]")):
            if value:
                text = text.replace(value, label)
        text = " ".join(text.split())
        return text if is_public_text(text) else "页面提示已隐藏"


class VerificationRequired(Exception):
    """只报告当前验证状态，不自动完成或重试验证。"""


class LoginPage(BasePage):
    """在绑定的文档内封装表单操作与页面校验。

    入口点击后可能出现弹层、独立登录页或动态 iframe。先确定表单实际所在的文档，
    后续方法只使用该对象持有的定位范围。不同用户和窗口之间不共享控件。
    """

    locators = Path(__file__).with_suffix(".yaml")

    @classmethod
    def panels(cls, page: Page):
        """按当前窗口的文档顺序返回站内候选面板，过滤尚未导航或属于其他站点的框架。"""
        # 每次重新枚举，支持独立登录页、异步挂载的 iframe 和原页弹窗。
        return [cls(page, frame) for frame in page.frames if is_baidu_page(frame.url)]

    @classmethod
    def open_password_mode(cls, page: Page, timeout_ms: int = 10000) -> "LoginPage":
        """找到账号与密码框同时可见的面板并返回，所有文档共用一个毫秒级等待期限。

        表单已经显示时直接返回。否则至多触发一次模式切换，出现验证立即停止。
        期限内仍找不到可操作表单时抛出 RuntimeError，供流程标明失败步骤。
        """
        main = cls(page)
        with main.action("识别登录页面并切换用户名模式"):
            deadline = monotonic() + timeout_ms / 1000
            # 主文档上的变化只用于唤醒等待。真正的表单也可能在延迟加载的子文档里。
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
        """发现安全验证时抛出专用异常。仅在可脱敏的情况下附加页面返回的提示。"""
        if self.visible("challenge").is_visible():
            hint = self.error_message() if credentials else ""
            detail = f"。页面提示为“{credentials.redact(hint)}”" if credentials and hint else ""
            raise VerificationRequired(f"页面出现验证码或安全验证，已停止自动操作{detail}")

    def _check_form(self, credentials: Credentials | None = None):
        """输入与提交前重新核对窗口和表单文档，避免跳转后继续向其他页面发送操作。"""
        with self.action("核对登录站点与验证状态"):
            if not is_baidu_page(self.page.url) or not is_baidu_page(self.document.url):
                raise RuntimeError("表单已离开百度站点，停止操作")
            self.check_challenge(credentials)

    def expect_ready(self) -> None:
        """离线演示中，初始表单需要展示两个输入框，且不代替用户同意协议。"""
        self.expect_visible("username")
        self.expect_visible("password")
        self.expect_checked("agreement", False)

    def fill_username(self, value: str) -> None:
        """检查当前表单后覆盖账号框。允许传入空字符串以验证必填提示。"""
        self._check_form()
        self.fill(self.visible("username"), value)

    def expect_username(self, expected: str) -> None:
        """验证本窗口的账号值，供多窗口用例检查是否写错目标。日志仅保留校验结论。"""
        self.expect_value(self.visible("username"), expected, sensitive=True)

    def expect_error(self, expected: str) -> None:
        """等待首个可见错误提示与预期文本一致，失败时由通用断言输出安全的比对值。"""
        # 仅离线演示校验固定文案，真实站点的提示由 feedback 脱敏后返回。
        self.expect_text(self.visible("error"), expected)

    def fill_credentials(self, credentials: Credentials):
        """按账号、密码顺序输入，两个字段之间重新检查页面，防止验证出现后继续操作。"""
        self.fill_username(credentials.username)
        # 账号输入后若触发安全验证，不再输入密码。
        self._check_form(credentials)
        self.fill(self.visible("password"), credentials.password)

    def accept_agreement(self) -> Agreement:
        """确认用户协议的最终选中状态，返回 checked 或 absent。

        直接可见的复选框优先。复选框被样式隐藏时检查其关联标签，避免重复点击取消勾选。
        若页面明示协议却无法操作或无法确认勾选，抛出异常阻止后续提交。
        """
        self._check_form()
        with self.action("核对协议选项", "agreement"):
            checkbox = self.visible("agreement")
            if checkbox.is_visible():
                # 页面可能默认已勾选。只改变未选状态，操作后再读一次确认生效。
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
            # None 代表无法取得关联控件，和布尔值 False 所表示的“尚未勾选”要分开处理。
            if state is None:
                raise RuntimeError("协议控件无法识别，已停止提交")
            if not state:
                self.click(label)
                if not label.evaluate(checked):
                    raise RuntimeError("点击协议标签后未能确认勾选，已停止提交")
            return "checked"

    def submit(self, credentials: Credentials):
        """再次核对当前站点与验证状态，只点击一次提交。结果观察交回 HomePage。"""
        self._check_form(credentials)
        self.click(self.visible("submit"))

    def error_message(self) -> str:
        """汇总当前文档中可见且含正文的错误提示。返回原文，写报告前需要脱敏。"""
        # 通用错误节点常驻 DOM 且初始为空，空节点不能代表登录被拒绝。
        messages = self.find("error").filter(visible=True, has_text=re.compile(r"\S"))
        return " ".join(
            text.strip() for text in self.all_texts(messages.describe("error")) if text.strip()
        )

    @classmethod
    def feedback(cls, page: Page, credentials: Credentials) -> tuple[str, bool]:
        """汇总当前窗口的反馈，返回首条非空脱敏提示与任一密码框是否可见。

        即使已经找到错误文案，也要继续排查其余文档里的安全验证。发现验证时抛出
        VerificationRequired，让流程能把人工验证与一般的账号拒绝区分开。
        """
        message = ""
        password_visible = False
        for panel in cls.panels(page):
            # 同一次页面更新可能同时带来错误和验证码。读完提示再核对验证，避免提前返回拒绝。
            message = message or panel.error_message()
            password_visible = password_visible or panel.visible("password").is_visible()
            panel.check_challenge(credentials)
        return credentials.redact(message), password_visible
