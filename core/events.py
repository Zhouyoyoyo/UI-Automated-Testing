"""仅在当前页面和当前动作期间处理原生弹窗、文件与响应事件。"""

from collections.abc import Callable
from pathlib import Path
from re import Pattern
from time import monotonic
from typing import Literal

from playwright.sync_api import Dialog, Download, Locator, Page, Response
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from core.element_actions import Files, Target

Trigger = Target | Callable[[], object]
DialogKind = Literal["alert", "confirm", "prompt", "beforeunload"]


class PageEvents:
    """在当前窗口处理由一次操作触发的浏览器事件和页面内浮层。

    在触发前订阅事件，执行后释放监听。trigger 可传页面定位键、原生 Locator，
    也可以传无参回调来触发键盘、脚本等非点击操作。
    """

    page: Page

    def _trigger_event(self, trigger: Trigger, timeout: float) -> None:
        """回调直接执行并自行控制等待。传定位目标时复用当前页面的点击、超时和日志。"""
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
        """监听一次原生 JS 对话框，核对类型和可选提示，接受或取消后返回原始提示文字。

        message 传字符串时要求相等，传正则时执行搜索。prompt_text 仅供接受 prompt 时使用。
        类型、提示不符或发现额外弹窗时先关闭弹窗，再抛出 AssertionError。
        若触发后仍未收到弹窗，在剩余毫秒预算内继续等待。
        """
        operation = "接受" if accept else "取消"
        with self.action(f"{operation} {kind} 弹窗", None if callable(trigger) else trigger):
            if timeout <= 0:
                raise ValueError("弹窗等待时间须大于零")
            if prompt_text is not None and (kind != "prompt" or not accept):
                raise ValueError("只有接受 prompt 弹窗时才能输入内容")
            seen: list[Dialog] = []
            problems: list[str] = []

            def respond(dialog: Dialog) -> None:
                """保存本次观察到的弹窗，并立即完成交互。发现异常时取消弹窗并留下失败原因。"""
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
                # 校验失败时不接受弹窗，避免执行意外确认操作。
                if problems or not accept:
                    dialog.dismiss()
                else:
                    dialog.accept(prompt_text)

            deadline = monotonic() + timeout / 1000
            # 点击可能同步弹窗，先注册回调才能及时解除浏览器阻塞。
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
                # 触发失败或等待超时也要解绑，防止下一次操作沿用本次的确认策略。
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
        """等待页面内的 HTML 浮层可见，点击关闭控件，并等到浮层隐藏或移除。

        button 在当前文档中解析。页面存在多个同名按钮时，应传入已限定到浮层内的定位器。
        """
        with self.action("关闭页面弹窗", button):
            modal = self.resolve(target)
            modal.wait_for(state="visible", timeout=timeout)
            self.click(button, timeout=timeout)
            modal.wait_for(state="hidden", timeout=timeout)

    def choose_files(self, trigger: Trigger, files: Files, *, timeout: float = 10000) -> None:
        """先监听文件选择器，再触发操作并设置所选文件，适合动态创建的上传控件。

        files 支持路径、内存文件或其序列。多选能力由目标文件控件决定。
        """
        with self.action("处理文件选择器", None if callable(trigger) else trigger):
            with self.page.expect_file_chooser(timeout=timeout) as event:
                self._trigger_event(trigger, timeout)
            try:
                # 退出等待块后选择器已经就绪，此时才能填写文件列表。
                event.value.set_files(files, timeout=timeout)
            except OSError:
                raise RuntimeError("无法设置待上传文件，请检查文件和多选限制") from None

    def download(
        self, trigger: Trigger, destination: str | Path | None = None, *, timeout: float = 30000
    ) -> Download:
        """在绑定窗口捕获一次下载并返回 Download 对象。

        指定 destination 时等待文件写入指定路径。未指定时由调用方在上下文关闭前处理下载。
        """
        with self.action("捕获下载", None if callable(trigger) else trigger):
            with self.page.expect_download(timeout=timeout) as event:
                self._trigger_event(trigger, timeout)
            # 收到下载事件仅表示下载已开始，调用 save_as 才会等待写入结束。
            download = event.value
            if destination is not None:
                try:
                    download.save_as(destination)
                except OSError:
                    raise RuntimeError("保存下载文件失败") from None
            return download

    def wait_response(
        self,
        trigger: Trigger,
        match: str | Pattern[str] | Callable[[Response], bool],
        *,
        timeout: float = 10000,
    ) -> Response:
        """先按 match 订阅响应，再执行触发动作，返回匹配的原生 Response。

        match 可传地址匹配字符串、正则或判断函数。收到响应后仍由业务代码核对状态和内容，
        超时异常保留类型以便分类重跑。
        """
        with self.action("等待接口响应", None if callable(trigger) else trigger):
            try:
                with self.page.expect_response(match, timeout=timeout) as event:
                    self._trigger_event(trigger, timeout)
            except PlaywrightTimeout:
                # 原生错误可能包含带查询参数的 URL，避免直接写入报告。
                raise PlaywrightTimeout("触发操作或等待指定响应超时") from None
            return event.value
