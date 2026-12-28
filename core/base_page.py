"""绑定具体窗口的页面对象，共用动作日志、等待、断言、导航和页面事件。"""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Self, TypeVar

from playwright.sync_api import Error, Frame, FrameLocator, Locator, Page, Response
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from core.config import load_yaml
from core.driver_manager import Driver
from core.element_actions import ElementActions, Target
from core.events import PageEvents
from core.logger import NETWORK_ERROR, ActionLog, masked_screenshot

PageT = TypeVar("PageT", bound="BasePage")


class BasePage(ElementActions, PageEvents):
    # 可以内联字典或传本功能下的 YAML 路径。字符串名称仍从项目级 locators/ 读取。
    locators: str | Path | Mapping[str, str | Mapping[str, str]] | None = None

    def __init__(self, page: Page | Driver, frame: Frame | FrameLocator | None = None):
        # 只在构造时读取当前窗口。其他用户切换窗口不能改变已创建的 Page Object。
        if isinstance(page, Driver):
            self.driver = page
            self.page = page.page
        else:
            self.page = page
            self.driver = Driver.for_page(page)
        if frame is not None:
            bound = frame.owner.page if isinstance(frame, FrameLocator) else frame.page
            if bound is not self.page:
                raise ValueError("iframe 和页面分属不同窗口")
        self.root = frame or self.page.main_frame
        rules = self.locators or {}
        if isinstance(rules, str):
            rules = Path(f"locators/{rules}.yaml")
        self.elements = load_yaml(rules) if isinstance(rules, Path) else rules
        self.log = self.driver.log if self.driver else ActionLog()
        self._hide_text = bool(self.driver and self.driver.manager.live)
        self.window_name = self.driver.name_of(self.page) if self.driver else "standalone"

    @contextmanager
    def action(self, name: str, target: Target | None = None) -> Iterator[dict]:
        """只记录已声明的定位键，原生 Locator 不序列化选择器或文本。"""
        label = ""
        if isinstance(target, str):
            label = target if target in self.elements else "未知定位键"
        elif isinstance(target, Locator):
            key = target.description
            label = key if key in self.elements else "Locator"
        driver = self.driver.name if self.driver else "standalone"
        owner = type(self).__name__
        if self.root is not self.page.main_frame:
            owner += "/iframe"
        with self.log.action(driver, self.window_name, owner, name, label) as row:
            if self.page.is_closed():
                raise RuntimeError("绑定窗口已关闭，请显式选择其他窗口")
            try:
                yield row
            except PlaywrightTimeout:
                raise PlaywrightTimeout(f"{name}超时，已隐藏操作参数") from None
            except Error as exc:
                # 不传播原生调用日志中的定位器、输入、脚本或 URL。仅保留可识别的原因。
                message = str(exc).partition("\n")[0]
                cause = NETWORK_ERROR.search(message)
                transient = ("frame was detached", "execution context was destroyed")
                reason = (
                    cause[0]
                    if cause
                    else next(
                        (hint for hint in transient if hint in message.lower()), "已隐藏操作参数"
                    )
                )
                raise Error(f"{name}失败，{reason}") from None

    def find(self, key: str) -> Locator:
        # 只共享定位规则，不能跨用户、窗口或 iframe 缓存 Locator。
        if key not in self.elements:
            raise KeyError(f"{type(self).__name__} 未定义该定位键，可用键为 {tuple(self.elements)}")
        entry = self.elements[key]
        if isinstance(entry, str):
            item = self.root.locator(entry)
        elif "role" in entry:
            item = self.root.get_by_role(entry["role"], name=entry.get("name"), exact=True)
        elif "text" in entry:
            item = self.root.get_by_text(entry["text"], exact=True)
        elif "placeholder" in entry:
            item = self.root.get_by_placeholder(entry["placeholder"], exact=True)
        elif "label" in entry:
            item = self.root.get_by_label(entry["label"], exact=True)
        elif "test_id" in entry:
            item = self.root.get_by_test_id(entry["test_id"])
        else:
            raise ValueError(f"不支持的定位配置 {type(self).__name__}.{key}")
        return item.describe(key)

    def visible(self, key: str) -> Locator:
        return self.find(key).filter(visible=True).first.describe(key)

    def resolve(self, target: Target) -> Locator:
        if isinstance(target, str):
            return self.find(target)
        if target.page is not self.page:
            raise ValueError("定位器属于其他窗口，请先显式绑定目标窗口或会话")
        return target

    def in_frame(self, target: Target) -> Self:
        """返回同一窗口中的新对象，嵌套调用可进入多层 iframe。"""
        with self.action("进入 iframe", target):
            return type(self)(self.page, self.resolve(target).content_frame)

    def main_frame(self) -> Self:
        with self.action("返回主文档"):
            return type(self)(self.page)

    def _session(self) -> Driver:
        if self.driver is None:
            raise RuntimeError("独立 Page 未注册会话，请使用 driver 或 page 夹具")
        return self.driver

    def get_page(
        self, page_cls: type[PageT], *, driver: str | None = None, window: str | None = None
    ) -> PageT:
        """在已有窗口的主文档创建指定类型的页面对象，不切换窗口或导航。

        省略两个别名时沿用原对象绑定的窗口。只指定会话时，取该会话此刻选中的窗口。
        """
        with self.action("绑定页面对象"):
            if not isinstance(page_cls, type) or not issubclass(page_cls, BasePage):
                raise TypeError("page_cls 请传入 BasePage 或其子类")
            if driver is None and window is None:
                # Driver 的当前选择可以变化，已有页面对象始终持有原窗口的引用。
                return page_cls(self.page)

            session = self._session()
            if driver is not None:
                session = session.manager[driver]
            target = session.window(window) if window is not None else session.page
            return page_cls(target)

    def on_driver(self, name: str, window: str | None = None) -> Self:
        """显式操作同一用例的另一会话，不改变任一会话的活动窗口。"""
        return self.get_page(type(self), driver=name, window=window)

    def on_window(self, name: str) -> Self:
        return self.get_page(type(self), window=name)

    def switch_window(self, name: str) -> Self:
        """在浏览器中切到前台并返回新对象，原对象仍固定在原窗口。"""
        return type(self)(self._session().switch_to(name))

    def open_popup(self, target: Target, name: str, *, timeout: float = 10000) -> Self:
        session = self._session()
        with session.expect_popup(name, source=self.page, timeout=timeout) as event:
            self.click(target, timeout=timeout)
        return type(self)(event.value)

    def close_window(self) -> None:
        # 通过对象身份关闭，禁止旧对象关闭后来复用同一别名的新窗口。
        driver = self._session()
        driver.close_window(driver.name_of(self.page))

    def goto(self, url: str, **options) -> Response | None:
        with self.action("打开页面"):
            return self.page.goto(url, **options)

    def back(self, **options) -> Response | None:
        with self.action("后退"):
            return self.page.go_back(**options)

    def forward(self, **options) -> Response | None:
        with self.action("前进"):
            return self.page.go_forward(**options)

    def reload(self, **options) -> Response | None:
        with self.action("刷新"):
            return self.page.reload(**options)

    def screenshot(self, path: str | Path | None = None, *, full_page: bool = False) -> bytes:
        with self.action("保存遮盖输入框的截图"):
            return masked_screenshot(self.page, path, full_page=full_page)

    def shortcut(self, keys: str) -> None:
        """向当前页面发送组合键，定位到具体元素的按键请使用 press。"""
        with self.action("发送快捷键"):
            self.page.keyboard.press(keys)

    def scroll_by(self, delta_y: float, *, delta_x: float = 0) -> None:
        with self.action("滚动页面"):
            self.page.mouse.wheel(delta_x, delta_y)

    def url(self) -> str:
        with self.action("读取页面地址"):
            return self.page.url

    def title(self) -> str:
        with self.action("读取页面标题"):
            return self.page.title()

    def wait_url(self, url, **options) -> None:
        with self.action("等待网址变化"):
            self.page.wait_for_url(url, **options)

    def wait_load(self, state="domcontentloaded", *, timeout: float | None = None) -> None:
        with self.action("等待页面加载"):
            self.page.wait_for_load_state(state, timeout=timeout)

    @property
    def document(self) -> Frame:
        """按需解析当前文档。FrameLocator 在 iframe 重建后仍按定位规则查找。"""
        if isinstance(self.root, Frame):
            return self.root
        owner = self.root.owner.element_handle()
        try:
            frame = owner.content_frame()
            if frame is None:
                raise RuntimeError("目标 iframe 已不存在")
            return frame
        finally:
            owner.dispose()

    def execute_js(self, expression: str, arg=None):
        """在绑定的文档中执行脚本。脚本、参数与返回值均不写日志。"""
        with self.action("执行脚本"):
            return self.document.evaluate(expression, arg)

    def expect_title(self, title, *, sensitive: bool = False, **options) -> None:
        read = None if sensitive or self._hide_text else lambda page: page.title()
        with self._assertion("断言页面标题", None, title, read) as check:
            check.to_have_title(title, **options)

    def expect_url(self, url, *, sensitive: bool = True, **options) -> None:
        # 地址可能包含票据，即使显式传入 sensitive=False 也不输出。
        with self._assertion("断言页面地址", None, url) as check:
            check.to_have_url(url, **options)

    refresh = reload
    get_title = title
    get_url = url
