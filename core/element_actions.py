"""供 BasePage 复用的同步元素操作。目标可以是定位键或本页的 Locator。"""

import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from re import Pattern
from time import monotonic
from typing import TYPE_CHECKING, Literal

from playwright.sync_api import FilePayload, Locator, Page, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from core.logger import record_comparison

Target = str | Locator
Text = str | Pattern[str]
Files = str | Path | FilePayload | Sequence[str | Path] | Sequence[FilePayload]


def _text_snapshot(item: Locator, inner: bool, many: bool):
    # 一次查询，不再等待元素出现。最多保留五项和溢出标记，不回传表单内容。
    texts = item.evaluate_all(
        """(nodes, inner) => {
            const mask = 'input, textarea, select, [contenteditable=true], [data-sensitive]';
            const items = nodes.slice(0, 6);
            if (items.some(e => e.closest(mask) || e.querySelector(mask))) return null;
            return items.map(e => ((inner ? e.innerText : e.textContent) ?? '').slice(0, 121));
        }""",
        inner,
    )
    if texts is None or many:
        return texts
    if not texts:
        return "未匹配元素"
    return texts[0] if len(texts) == 1 else texts


class ElementActions:
    """保留 Playwright 原生操作选项，例如 timeout、modifiers、position。"""

    if TYPE_CHECKING:
        from contextlib import AbstractContextManager

        page: Page
        _hide_text: bool

        def resolve(self, target: Target) -> Locator: ...
        def action(self, name: str, target: Target | None) -> AbstractContextManager: ...

    @contextmanager
    def _element(self, name: str, target: Target) -> Iterator[Locator]:
        with self.action(name, target):
            yield self.resolve(target)

    @contextmanager
    def _assertion(
        self, name: str, target: Target | None, expected: object, read: Callable | None = None
    ):
        """Playwright 决定成败。结束后才采集诊断，避免用瞬时读取替代自动等待。"""
        with self.action(name, target) as row:
            subject = self.page if target is None else self.resolve(target)
            try:
                try:
                    yield expect(subject)
                finally:
                    snapshot = None if read is None else lambda: read(subject)
                    record_comparison(row, expected, snapshot)
            except AssertionError:
                # 原异常含完整 DOM、选择器和参数，只使用脱敏后的两列构造错误。
                raise AssertionError(
                    f"{name}失败，预期 {row['expected']}，实际 {row['actual']}"
                ) from None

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
        with self._element("填写", target) as item:
            item.fill(value, **options)

    def clear(self, target: Target, **options) -> None:
        with self._element("清空", target) as item:
            item.clear(**options)

    def type_text(self, target: Target, text: str, **options) -> None:
        """逐字符触发键盘事件，适用有联想提示或逐键校验的输入框。"""
        with self._element("逐字输入", target) as item:
            item.press_sequentially(text, **options)

    def press(self, target: Target, key: str, **options) -> None:
        with self._element("按键", target) as item:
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
        with self._element("选择下拉选项", target) as item:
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
        with self._element("上传文件", target) as item:
            try:
                item.set_input_files(files, **options)
            except OSError:
                raise OSError("上传文件失败，已隐藏文件路径") from None

    def text(self, target: Target, **options) -> str:
        with self._element("读取文本", target) as item:
            return item.inner_text(**options)

    def all_texts(self, target: Target) -> list[str]:
        with self._element("读取文本列表", target) as item:
            return item.all_inner_texts()

    def value(self, target: Target, **options) -> str:
        with self._element("读取输入值", target) as item:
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

    def is_editable(self, target: Target, **options) -> bool:
        with self._element("检查是否可编辑", target) as item:
            return item.is_editable(**options)

    def is_exists(self, target: Target) -> bool:
        with self._element("检查元素是否存在", target) as item:
            return item.count() > 0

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
        with self._assertion(
            "断言元素可见", target, options.get("visible", True), lambda item: item.is_visible()
        ) as check:
            check.to_be_visible(**options)

    def expect_hidden(self, target: Target, **options) -> None:
        with self._assertion("断言元素隐藏", target, True, lambda item: item.is_hidden()) as check:
            check.to_be_hidden(**options)

    def expect_exists(self, target: Target, **options) -> None:
        """匹配到一个或多个节点就算存在，包括隐藏节点。"""
        with self._assertion("断言元素存在", target, "> 0", lambda item: item.count()) as check:
            check.not_to_have_count(0, **options)

    def expect_not_exists(self, target: Target, **options) -> None:
        with self._assertion("断言元素不存在", target, 0, lambda item: item.count()) as check:
            check.to_have_count(0, **options)

    def _expect_text(
        self,
        name: str,
        target: Target,
        expected: Text | Sequence[Text],
        *,
        contains: bool = False,
        sensitive: bool = False,
        **options,
    ) -> None:
        def read(item: Locator):
            many = isinstance(expected, (list, tuple))
            return _text_snapshot(item, bool(options.get("use_inner_text")), many)

        key = target if isinstance(target, str) else target.description or ""
        hide = (
            sensitive
            or self._hide_text
            or re.search(
                r"user|account|pass|secret|token|phone|email|profile|姓名|账号|密码|手机|邮箱",
                key,
                re.I,
            )
        )
        with self._assertion(name, target, expected, None if hide else read) as check:
            if contains:
                check.to_contain_text(expected, **options)
            else:
                check.to_have_text(expected, **options)

    def expect_text(
        self, target: Target, expected: Text | Sequence[Text], *, sensitive: bool = False, **options
    ) -> None:
        self._expect_text("断言文本", target, expected, sensitive=sensitive, **options)

    def expect_contains_text(
        self, target: Target, expected: Text | Sequence[Text], *, sensitive: bool = False, **options
    ) -> None:
        self._expect_text(
            "断言包含文本", target, expected, contains=True, sensitive=sensitive, **options
        )

    def expect_text_regex(
        self, target: Target, pattern: Text, *, sensitive: bool = False, **options
    ) -> None:
        self._expect_text(
            "断言文本正则", target, re.compile(pattern), sensitive=sensitive, **options
        )

    def expect_value(
        self, target: Target, expected: Text, *, sensitive: bool = True, **options
    ) -> None:
        # 输入值、属性及 URL 一律不回读，sensitive=False 也不能解除保护。
        with self._assertion("断言输入值", target, expected) as check:
            check.to_have_value(expected, **options)

    def expect_attribute(
        self,
        target: Target,
        name: str,
        expected: Text | None = None,
        *,
        sensitive: bool = True,
        **options,
    ) -> None:
        """省略 expected 时，只验证属性存在。"""
        with self._assertion("断言元素属性", target, expected) as check:
            check.to_have_attribute(name, expected, **options)

    def expect_checked(self, target: Target, checked: bool = True, **options) -> None:
        with self._assertion(
            "断言勾选状态", target, checked, lambda item: item.is_checked(timeout=80)
        ) as check:
            check.to_be_checked(checked=checked, **options)

    def expect_enabled(self, target: Target, enabled: bool = True, **options) -> None:
        with self._assertion(
            "断言可用状态", target, enabled, lambda item: item.is_enabled(timeout=80)
        ) as check:
            check.to_be_enabled(enabled=enabled, **options)

    def expect_disabled(self, target: Target, **options) -> None:
        self.expect_enabled(target, False, **options)

    def expect_editable(self, target: Target, editable: bool = True, **options) -> None:
        with self._assertion(
            "断言可编辑状态", target, editable, lambda item: item.is_editable(timeout=80)
        ) as check:
            check.to_be_editable(editable=editable, **options)

    def expect_count(self, target: Target, expected: int, **options) -> None:
        with self._assertion("断言元素数", target, expected, lambda item: item.count()) as check:
            check.to_have_count(expected, **options)

    # 简短入口和常用读法共用同一实现与日志。
    input_text = type_text
    scroll_to = scroll_into_view
    get_text = text
    get_value = value
    get_attribute = attribute
    get_count = count
    exists = is_exists
    expect_text_contains = expect_contains_text
