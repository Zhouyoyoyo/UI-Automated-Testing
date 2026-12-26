"""仅在当前页面和当前动作期间处理原生弹窗、文件与响应事件。"""

from collections.abc import Callable
from pathlib import Path
from re import Pattern
from time import monotonic
from typing import Literal

from playwright.sync_api import Dialog, Download, Error, Locator, Page, Response
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from core.element_actions import Files, Target

Trigger = Target | Callable[[], object]
DialogKind = Literal["alert", "confirm", "prompt", "beforeunload"]


class PageEvents:
    page: Page

    def _trigger_event(self, trigger: Trigger, timeout: float) -> None:
        if callable(trigger):
            trigger()
        else:
            self.click(trigger, timeout=timeout)

    def handle_dialog(
        self,
        trigger: Trigger,
        *,
        kind: DialogKind,
        accept: bool = True,
        message: str | Pattern[str] | None = None,
        prompt_text: str | None = None,
        timeout: float = 5000,
    ) -> str:
        """触发并处理一个 JS 弹窗。提示文本支持精确匹配和正则搜索。"""
        operation = "接受" if accept else "取消"
        with self.action(f"{operation} {kind} 弹窗", None if callable(trigger) else trigger):
            if timeout <= 0:
                raise ValueError("弹窗等待时间须大于零")
            if prompt_text is not None and (kind != "prompt" or not accept):
                raise ValueError("只有接受 prompt 弹窗时才能输入内容")
            seen: list[Dialog] = []
            problems: list[str] = []

            def respond(dialog: Dialog) -> None:
                # 页面在 JS 弹窗未关闭时会阻塞，必须在回调中直接处理，稍后再抛断言。
                seen.append(dialog)
                if len(seen) > 1:
                    problems.append("触发了额外弹窗")
                elif dialog.type != kind:
                    problems.append(f"弹窗类型不符，实际为 {dialog.type}")
                elif message is not None:
                    matches = (
                        message == dialog.message
                        if isinstance(message, str)
                        else message.search(dialog.message)
                    )
                    if not matches:
                        problems.append("弹窗提示与预期不符")
                if problems or not accept:
                    dialog.dismiss()
                else:
                    dialog.accept(prompt_text)

            deadline = monotonic() + timeout / 1000
            self.page.on("dialog", respond)
            try:
                self._trigger_event(trigger, timeout)
                if not seen:
                    # 延迟弹窗也必须继续由同一个处理器响应。零超时在 Playwright 中代表无限等待。
                    remaining = max(1, (deadline - monotonic()) * 1000)
                    if self.page.is_closed():
                        raise RuntimeError("页面已关闭，未捕获预期弹窗")
                    with self.page.expect_event("dialog", timeout=remaining):
                        pass  # 回调已经注册，只需继续分发事件，避免延迟弹窗漏接。
            finally:
                self.page.remove_listener("dialog", respond)
            if problems:
                raise AssertionError("，".join(problems))
            return seen[0].message

    def wait_modal(self, target: Target, *, timeout: float = 5000) -> Locator:
        """等待页面内的 HTML 对话框可见，返回可继续定位子控件的容器。"""
        with self.action("等待页面弹窗", target):
            modal = self.resolve(target)
            modal.wait_for(state="visible", timeout=timeout)
            return modal

    def close_modal(self, target: Target, button: Target, *, timeout: float = 5000) -> None:
        with self.action("关闭页面弹窗", button):
            modal = self.resolve(target)
            modal.wait_for(state="visible", timeout=timeout)
            self.click(button, timeout=timeout)
            modal.wait_for(state="hidden", timeout=timeout)

    def choose_files(self, trigger: Trigger, files: Files, *, timeout: float = 10000) -> None:
        """适用于点击按钮后动态创建文件输入框的场景。"""
        with self.action("处理文件选择器", None if callable(trigger) else trigger):
            with self.page.expect_file_chooser(timeout=timeout) as event:
                self._trigger_event(trigger, timeout)
            try:
                event.value.set_files(files, timeout=timeout)
            except (Error, OSError):
                raise RuntimeError("无法设置待上传文件，请检查文件和多选限制") from None

    def download(
        self, trigger: Trigger, destination: str | Path | None = None, *, timeout: float = 30000
    ) -> Download:
        """捕获下载事件。指定保存路径时会等文件写入完成。"""
        with self.action("捕获下载", None if callable(trigger) else trigger):
            with self.page.expect_download(timeout=timeout) as event:
                self._trigger_event(trigger, timeout)
            download = event.value
            if destination is not None:
                try:
                    download.save_as(destination)
                except (Error, OSError):
                    raise RuntimeError("保存下载文件失败") from None
            return download

    def wait_response(
        self,
        trigger: Trigger,
        match: str | Pattern[str] | Callable[[Response], bool],
        *,
        timeout: float = 10000,
    ) -> Response:
        """先订阅，再触发。返回原生 Response 供业务层断言。"""
        with self.action("等待接口响应", None if callable(trigger) else trigger):
            try:
                with self.page.expect_response(match, timeout=timeout) as event:
                    self._trigger_event(trigger, timeout)
            except PlaywrightTimeout:
                # 原生错误可能包含带查询参数的 URL，避免直接写入报告。
                raise PlaywrightTimeout("触发操作或等待指定响应超时") from None
            return event.value
