"""供 BasePage 复用的同步元素操作。目标可以是定位键或本页的 Locator。"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from re import Pattern
from time import monotonic
from typing import TYPE_CHECKING, Literal

from playwright.sync_api import Error, FilePayload, Locator, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeout

Target = str | Locator
Text = str | Pattern[str]
Files = str | Path | FilePayload | Sequence[str | Path] | Sequence[FilePayload]


class ElementActions:
    """保留 Playwright 原生操作选项，例如 timeout、modifiers、position。"""

    if TYPE_CHECKING:
        from contextlib import AbstractContextManager

        def resolve(self, target: Target) -> Locator: ...
        def action(self, name: str, target: Target) -> AbstractContextManager: ...

    @contextmanager
    def _element(self, name: str, target: Target, *, protect: bool = False) -> Iterator[Locator]:
        with self.action(name, target):
            locator = self.resolve(target)
            if not protect:
                yield locator
                return
            # 输入、上传及断言异常可能包含明文参数，先脱敏再交给日志和报告。
            try:
                yield locator
            except PlaywrightTimeout:
                raise PlaywrightTimeout(f"{name}超时，已隐藏操作参数") from None
            except Error:
                raise Error(f"{name}失败，已隐藏操作参数") from None
            except AssertionError:
                raise AssertionError(f"{name}失败，已隐藏期望值和实际值") from None
            except OSError:
                raise OSError(f"{name}失败，已隐藏文件路径") from None

    def click(self, target: Target, **options) -> None:
        with self._element("点击", target) as item:
            item.click(**options)

    def double_click(self, target: Target, **options) -> None:
        with self._element("双击", target) as item:
            item.dblclick(**options)

    def right_click(self, target: Target, **options) -> None:
        with self._element("右键点击", target) as item:
            item.click(button="right", **options)

    def fill(self, target: Target, value: str, **options) -> None:
        with self._element("填写", target, protect=True) as item:
            item.fill(value, **options)

    def clear(self, target: Target, **options) -> None:
        with self._element("清空", target, protect=True) as item:
            item.clear(**options)

    def type_text(self, target: Target, text: str, **options) -> None:
        """逐字符触发键盘事件，适用有联想提示或逐键校验的输入框。"""
        with self._element("逐字输入", target, protect=True) as item:
            item.press_sequentially(text, **options)

    def press(self, target: Target, key: str, **options) -> None:
        with self._element("按键", target, protect=True) as item:
            item.press(key, **options)

    def focus(self, target: Target, **options) -> None:
        with self._element("聚焦", target) as item:
            item.focus(**options)

    def blur(self, target: Target, **options) -> None:
        with self._element("移开焦点", target) as item:
            item.blur(**options)

    def set_checked(self, target: Target, checked: bool, **options) -> None:
        with self._element("勾选" if checked else "取消勾选", target) as item:
            item.set_checked(checked, **options)

    def check(self, target: Target, **options) -> None:
        self.set_checked(target, True, **options)

    def uncheck(self, target: Target, **options) -> None:
        self.set_checked(target, False, **options)

    def select_option(
        self, target: Target, value: str | Sequence[str] | None = None, **options
    ) -> list[str]:
        """支持 value、label 或 index，以及多选列表。"""
        with self._element("选择下拉选项", target, protect=True) as item:
            return item.select_option(value, **options)

    def hover(self, target: Target, **options) -> None:
        with self._element("悬停", target) as item:
            item.hover(**options)

    def drag_to(self, target: Target, destination: Target, **options) -> None:
        with self._element("拖放", target) as item:
            item.drag_to(self.resolve(destination), **options)

    def scroll_into_view(self, target: Target, **options) -> None:
        with self._element("滚动到元素", target) as item:
            item.scroll_into_view_if_needed(**options)

    def upload(self, target: Target, files: Files, **options) -> None:
        with self._element("上传文件", target, protect=True) as item:
            item.set_input_files(files, **options)

    def text(self, target: Target, **options) -> str:
        with self._element("读取文本", target) as item:
            return item.inner_text(**options)

    def all_texts(self, target: Target) -> list[str]:
        with self._element("读取文本列表", target) as item:
            return item.all_inner_texts()

    def value(self, target: Target, **options) -> str:
        with self._element("读取输入值", target, protect=True) as item:
            return item.input_value(**options)

    def attribute(self, target: Target, name: str, **options) -> str | None:
        with self._element("读取属性", target) as item:
            return item.get_attribute(name, **options)

    def count(self, target: Target) -> int:
        with self._element("统计元素数", target) as item:
            return item.count()

    def is_visible(self, target: Target) -> bool:
        with self._element("检查可见性", target) as item:
            return item.is_visible()

    def is_enabled(self, target: Target, **options) -> bool:
        with self._element("检查是否可用", target) as item:
            return item.is_enabled(**options)

    def is_checked(self, target: Target, **options) -> bool:
        with self._element("检查勾选状态", target) as item:
            return item.is_checked(**options)

    @staticmethod
    def _wait_for_next_check(signal: Locator, deadline: float) -> bool:
        """短等待后允许重新检查主文档与 iframe，若已到总时限则返回 False。"""
        # 信号已可见但其他条件还不满足时，避免 wait_for 立即返回导致忙循环。
        state = "hidden" if signal.is_visible() else "visible"
        remaining = int((deadline - monotonic()) * 1000)
        if remaining <= 0:  # Playwright 把 0 当作无限等待。
            return False
        try:
            signal.wait_for(state=state, timeout=min(200, remaining))
        except PlaywrightTimeout:
            pass  # 本轮等待结束后仍需再读一次页面。
        return True

    def wait_for(
        self,
        target: Target,
        state: Literal["visible", "hidden", "attached", "detached"] = "visible",
        *,
        timeout: float | None = None,
    ) -> None:
        with self._element("等待元素状态", target) as item:
            item.wait_for(state=state, timeout=timeout)

    def expect_visible(self, target: Target, **options) -> None:
        with self._element("断言元素可见", target) as item:
            expect(item).to_be_visible(**options)

    def expect_hidden(self, target: Target, **options) -> None:
        with self._element("断言元素隐藏", target) as item:
            expect(item).to_be_hidden(**options)

    def expect_text(self, target: Target, expected: Text | Sequence[Text], **options) -> None:
        with self._element("断言文本", target, protect=True) as item:
            expect(item).to_have_text(expected, **options)

    def expect_value(self, target: Target, expected: Text, **options) -> None:
        with self._element("断言输入值", target, protect=True) as item:
            expect(item).to_have_value(expected, **options)

    def expect_checked(self, target: Target, checked: bool = True, **options) -> None:
        with self._element("断言勾选状态", target) as item:
            expect(item).to_be_checked(checked=checked, **options)

    def expect_enabled(self, target: Target, enabled: bool = True, **options) -> None:
        with self._element("断言可用状态", target) as item:
            expect(item).to_be_enabled(enabled=enabled, **options)

    def expect_count(self, target: Target, expected: int, **options) -> None:
        with self._element("断言元素数", target) as item:
            expect(item).to_have_count(expected, **options)
