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
    """在断言结束后读取有限的文本样本，供动作日志解释匹配结果。

    inner 选择 innerText 或 textContent，many 控制是否保留列表结构。
    若样本包含表单控件或标敏区域，浏览器直接返回 None，调用方隐藏整组比对值。
    """
    # 一次查询，不再等待元素出现。最多保留五项和溢出标记，不回传表单内容。
    # 额外取第六项及第 121 个字符，供日志判断列表是否溢出、文本是否超长。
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
    """为 BasePage 提供元素交互、状态读取与断言，统一使用当前页面的定位和日志机制。

    业务页可以传定位键，也可以传已限定范围的 Locator。options 继续交给相应的
    Playwright 原生方法，例如用 timeout 调整等待时间，用 modifiers 指定组合键。
    """

    # 这两个方法由 BasePage 提供。仅在类型检查时声明，避免运行时覆盖具体实现。
    if TYPE_CHECKING:
        from contextlib import AbstractContextManager

        page: Page
        _hide_text: bool

        def resolve(self, target: Target) -> Locator:
            """声明由 BasePage 实现的目标解析接口，供类型检查器推断 Locator 类型。"""
            ...

        def action(self, name: str, target: Target | None) -> AbstractContextManager:
            """声明由 BasePage 提供的动作上下文，运行时由具体页面负责记录和检查窗口。"""
            ...

    @contextmanager
    def _element(self, name: str, target: Target) -> Iterator[Locator]:
        """把定位解析和实际操作放入同一次计时，解析失败时也能记录动作归属与异常类型。"""
        with self.action(name, target):
            yield self.resolve(target)

    @contextmanager
    def _assertion(
        self, name: str, target: Target | None, expected: object, read: Callable | None = None
    ):
        """在统一日志上下文中交出原生 expect 断言对象，保留 Playwright 的自动等待。

        target 为 None 时检查整个页面，否则检查指定控件。expected 仅用于结果诊断，
        不参与二次判断。read 负责断言结束后的快照，省略时不回读，两个展示值均隐藏。
        """
        with self.action(name, target) as row:
            subject = self.page if target is None else self.resolve(target)
            try:
                try:
                    # 具体的 to_have_text 等断言在调用方执行，退出时才进入下方快照逻辑。
                    yield expect(subject)
                finally:
                    # 用延迟调用把读取异常交给 record_comparison 处理，避免覆盖原断言。
                    snapshot = None if read is None else lambda: read(subject)
                    record_comparison(row, expected, snapshot)
            except AssertionError:
                # 原异常含完整 DOM、选择器和参数，只使用脱敏后的两列构造错误。
                raise AssertionError(
                    f"{name}失败，预期 {row['expected']}，实际 {row['actual']}"
                ) from None

    def click(self, target: Target, **options) -> None:
        """在当前窗口点击目标，沿用 Playwright 的可操作性检查和传入的点击参数。"""
        with self._element("点击", target) as item:
            item.click(**options)

    def double_click(self, target: Target, **options) -> None:
        """在同一目标上触发原生双击，供依赖双击事件的控件使用。"""
        with self._element("双击", target) as item:
            item.dblclick(**options)

    def right_click(self, target: Target, **options) -> None:
        """使用鼠标右键点击目标以触发上下文菜单，菜单内容由页面类继续校验。"""
        with self._element("右键点击", target) as item:
            item.click(button="right", **options)

    def fill(self, target: Target, value: str, **options) -> None:
        """一次性设置输入框内容，替换原值。动作只记录控件标识，不写入填写内容。"""
        with self._element("填写", target) as item:
            item.fill(value, **options)

    def clear(self, target: Target, **options) -> None:
        """清空可编辑控件。若需验证页面是否自动回填，可接着调用 expect_value。"""
        with self._element("清空", target) as item:
            item.clear(**options)

    def type_text(self, target: Target, text: str, **options) -> None:
        """逐字符触发键盘事件，适用有联想提示或逐键校验的输入框。"""
        with self._element("逐字输入", target) as item:
            item.press_sequentially(text, **options)

    def press(self, target: Target, key: str, **options) -> None:
        """在指定控件上按下单键或组合键，例如在密码框内按 Enter。"""
        with self._element("按键", target) as item:
            item.press(key, **options)

    def focus(self, target: Target, **options) -> None:
        """让目标获得输入焦点，便于检查仅在聚焦时出现的提示或样式。"""
        with self._element("聚焦", target) as item:
            item.focus(**options)

    def blur(self, target: Target, **options) -> None:
        """让目标失去焦点，以触发页面的失焦校验，例如离开账号框后显示错误提示。"""
        with self._element("移开焦点", target) as item:
            item.blur(**options)

    def set_checked(self, target: Target, checked: bool, **options) -> None:
        """将控件设为明确的勾选状态。状态已符合时无需反向切换，适合处理默认勾选的协议。"""
        with self._element("勾选" if checked else "取消勾选", target) as item:
            item.set_checked(checked, **options)

    def check(self, target: Target, **options) -> None:
        """确保目标处于勾选状态，与取消勾选共用 set_checked 的日志和等待逻辑。"""
        self.set_checked(target, True, **options)

    def uncheck(self, target: Target, **options) -> None:
        """确保目标取消勾选，重复执行时仍保持未选中状态。"""
        self.set_checked(target, False, **options)

    def select_option(
        self, target: Target, value: str | Sequence[str] | None = None, **options
    ) -> list[str]:
        """按 value、label 或 index 选择原生下拉框选项，支持多选并返回所选值列表。"""
        with self._element("选择下拉选项", target) as item:
            return item.select_option(value, **options)

    def hover(self, target: Target, **options) -> None:
        """将鼠标移到目标上，触发悬停事件。出现的浮层应由业务页另行验证。"""
        with self._element("悬停", target) as item:
            item.hover(**options)

    def drag_to(self, target: Target, destination: Target, **options) -> None:
        """拖动源控件至目标控件，起点和终点均通过当前页面的定位归属检查。"""
        with self._element("拖放", target) as item:
            item.drag_to(self.resolve(destination), **options)

    def scroll_into_view(self, target: Target, **options) -> None:
        """按需滚动到目标元素，可用于读取或截图前调整视口位置。"""
        with self._element("滚动到元素", target) as item:
            item.scroll_into_view_if_needed(**options)

    def upload(self, target: Target, files: Files, **options) -> None:
        """给现有文件输入框设置单个或多个文件，支持路径和内存文件内容。

        需要先点击才出现文件选择器时使用 choose_files。读取文件失败时隐藏本地路径。
        """
        with self._element("上传文件", target) as item:
            try:
                item.set_input_files(files, **options)
            except OSError:
                raise OSError("上传文件失败，已隐藏文件路径") from None

    def text(self, target: Target, **options) -> str:
        """读取单个目标的 innerText，适合获取浏览器按布局呈现的提示文字。"""
        with self._element("读取文本", target) as item:
            return item.inner_text(**options)

    def all_texts(self, target: Target) -> list[str]:
        """按匹配顺序返回当前全部节点的 innerText。未匹配时返回空列表。"""
        with self._element("读取文本列表", target) as item:
            return item.all_inner_texts()

    def value(self, target: Target, **options) -> str:
        """读取表单控件当前值并交给调用方，敏感值不应再写入业务提示或日志。"""
        with self._element("读取输入值", target) as item:
            return item.input_value(**options)

    def attribute(self, target: Target, name: str, **options) -> str | None:
        """读取目标节点的指定 HTML 属性，节点存在但缺少该属性时返回 None。"""
        with self._element("读取属性", target) as item:
            return item.get_attribute(name, **options)

    def count(self, target: Target) -> int:
        """返回当前匹配的 DOM 节点数。需要等待动态列表达到预期数量时使用 expect_count。"""
        with self._element("统计元素数", target) as item:
            return item.count()

    def is_visible(self, target: Target) -> bool:
        """即时判断目标当前是否可见。需要等待目标出现时使用 expect_visible。"""
        with self._element("检查可见性", target) as item:
            return item.is_visible()

    def is_enabled(self, target: Target, **options) -> bool:
        """查询控件当前是否可用，供业务方法决定是否允许继续填写或提交。"""
        with self._element("检查是否可用", target) as item:
            return item.is_enabled(**options)

    def is_checked(self, target: Target, **options) -> bool:
        """读取复选框或单选按钮的当前选中状态，供页面逻辑判断是否需要操作。"""
        with self._element("检查勾选状态", target) as item:
            return item.is_checked(**options)

    def is_editable(self, target: Target, **options) -> bool:
        """判断目标当前能否编辑，可用于区分可见但只读的表单字段。"""
        with self._element("检查是否可编辑", target) as item:
            return item.is_editable(**options)

    def is_exists(self, target: Target) -> bool:
        """判断当前文档中是否至少匹配一个节点，隐藏节点也计入。"""
        with self._element("检查元素是否存在", target) as item:
            return item.count() > 0

    @staticmethod
    def _wait_for_next_check(signal: Locator, deadline: float) -> bool:
        """在总等待期限内短暂等待信号变化，返回是否应继续扫描主文档和 iframe。

        deadline 是 monotonic() 对应的绝对截止时间，单位为秒。每次最多等 200 毫秒，
        信号提前变化可立即重新检查。返回 True 仅表示还要观察一轮，不代表业务已经成功。
        """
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
        """等待目标达到给定状态，超时单位为毫秒。

        visible 和 hidden 检查可见性，attached 和 detached 只关注节点是否挂在 DOM 上。
        """
        with self._element("等待元素状态", target) as item:
            item.wait_for(state=state, timeout=timeout)

    def expect_visible(self, target: Target, **options) -> None:
        """等待控件可见。断言结束后单独读取当前可见状态，给报告提供布尔值对照。"""
        with self._assertion(
            "断言元素可见", target, options.get("visible", True), lambda item: item.is_visible()
        ) as check:
            check.to_be_visible(**options)

    def expect_hidden(self, target: Target, **options) -> None:
        """等待目标不可见。元素被隐藏或从文档移除均能满足该条件。"""
        with self._assertion("断言元素隐藏", target, True, lambda item: item.is_hidden()) as check:
            check.to_be_hidden(**options)

    def expect_exists(self, target: Target, **options) -> None:
        """匹配到一个或多个节点就算存在，包括隐藏节点。"""
        with self._assertion("断言元素存在", target, "> 0", lambda item: item.count()) as check:
            check.not_to_have_count(0, **options)

    def expect_not_exists(self, target: Target, **options) -> None:
        """等待匹配数量降至零。节点仅被隐藏时仍存在，不符合本断言。"""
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
        """统一处理文本匹配方式和诊断脱敏策略。

        contains 选择包含或完整匹配。敏感内容仍用原值校验，但不读取诊断快照。
        页面知道字段含有私密信息时应显式传入 sensitive=True。
        """

        def read(item: Locator):
            """沿用断言使用的文本来源，并按预期值是单项还是序列组织诊断快照。"""
            many = isinstance(expected, (list, tuple))
            return _text_snapshot(item, bool(options.get("use_inner_text")), many)

        # 对原生定位器使用已声明的描述键，避免把选择器文本写入诊断。
        key = target if isinstance(target, str) else target.description or ""
        # 业务显式标敏、真实模式或常见隐私字段命中任一条件，就禁用诊断回读。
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
        """等待文本符合预期。传入序列时，匹配节点的数量、顺序及对应文本都需符合要求。"""
        self._expect_text("断言文本", target, expected, sensitive=sensitive, **options)

    def expect_contains_text(
        self, target: Target, expected: Text | Sequence[Text], *, sensitive: bool = False, **options
    ) -> None:
        """等待目标包含预期文字。传入序列时允许其他节点穿插，但需保持匹配顺序。"""
        self._expect_text(
            "断言包含文本", target, expected, contains=True, sensitive=sensitive, **options
        )

    def expect_text_regex(
        self, target: Target, pattern: Text, *, sensitive: bool = False, **options
    ) -> None:
        """把表达式编译为正则后走统一文本断言，适合提示中含有动态数字等可变内容。"""
        self._expect_text(
            "断言文本正则", target, re.compile(pattern), sensitive=sensitive, **options
        )

    def expect_value(
        self, target: Target, expected: Text, *, sensitive: bool = True, **options
    ) -> None:
        """等待表单控件的当前值匹配字符串或正则表达式，日志中始终隐藏两侧值。"""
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
        """等待元素属性匹配字符串或正则，省略 expected 时只检查属性存在。属性值始终隐藏。"""
        with self._assertion("断言元素属性", target, expected) as check:
            check.to_have_attribute(name, expected, **options)

    def expect_checked(self, target: Target, checked: bool = True, **options) -> None:
        """等待控件达到所需选中状态，默认要求勾选。传入 False 可检查协议初始未勾选。"""
        with self._assertion(
            "断言勾选状态", target, checked, lambda item: item.is_checked(timeout=80)
        ) as check:
            check.to_be_checked(checked=checked, **options)

    def expect_enabled(self, target: Target, enabled: bool = True, **options) -> None:
        """等待目标达到指定的可用状态。传入 False 时校验控件已禁用。"""
        with self._assertion(
            "断言可用状态", target, enabled, lambda item: item.is_enabled(timeout=80)
        ) as check:
            check.to_be_enabled(enabled=enabled, **options)

    def expect_disabled(self, target: Target, **options) -> None:
        """使用与 expect_enabled 相同的可用性检查，预期值固定为 False。"""
        self.expect_enabled(target, False, **options)

    def expect_editable(self, target: Target, editable: bool = True, **options) -> None:
        """等待控件达到指定的可编辑状态，传入 False 时校验其不可编辑。"""
        with self._assertion(
            "断言可编辑状态", target, editable, lambda item: item.is_editable(timeout=80)
        ) as check:
            check.to_be_editable(editable=editable, **options)

    def expect_count(self, target: Target, expected: int, **options) -> None:
        """等待当前文档中匹配的节点总数等于 expected，诊断快照保留实际匹配数量。"""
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
