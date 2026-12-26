"""按测试用例管理多个用户会话。每个 Driver 只管理一个浏览器上下文中的页面。"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from playwright.sync_api import Browser, BrowserContext, Page

from core.action_log import ActionLog
from core.config import current_settings

# 仅用于兼容现有 Page(raw_page) 构造方式。绑定时按上下文查找，不存在全局活动窗口。
_scope: ContextVar[tuple["DriverManager", ...]] = ContextVar("driver_scope", default=())


def _check_name(name: str) -> None:
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,64}", name):
        raise ValueError("请使用 1 至 64 位文字、数字、下划线或连字符作为非敏感别名")


class Driver:
    """一个业务用户的独立会话。切换窗口只影响后续取用的 page。"""

    def __init__(self, manager: "DriverManager", name: str, context: BrowserContext):
        self.manager, self.name, self.context = manager, name, context
        self.log = manager.log
        self._windows: dict[str, Page] = {}
        self._selected = "main"
        self._serial = 0

    @classmethod
    def for_page(cls, page: Page) -> "Driver | None":
        for manager in reversed(_scope.get()):
            if driver := manager.owner(page):
                return driver
        return None

    def _action(self, name: str, target: str = ""):
        return self.log.action(self.name, self._selected, "Driver", name, target)

    def _sync(self) -> None:
        # 也能发现由页面脚本或原生 API 创建的标签。关闭后的旧对象不会被自动改绑。
        self._windows = {n: p for n, p in self._windows.items() if not p.is_closed()}
        known = set(self._windows.values())
        for page in self.context.pages:
            if page not in known and not page.is_closed():
                self._serial += 1
                while f"tab-{self._serial}" in self._windows:
                    self._serial += 1
                self._windows[f"tab-{self._serial}"] = page
        if self._selected not in self._windows:
            self._selected = next(iter(self._windows), "")

    @property
    def windows(self) -> dict[str, Page]:
        self._sync()
        return self._windows.copy()

    @property
    def current_name(self) -> str:
        self._sync()
        if not self._selected:
            raise RuntimeError(f"会话 {self.name} 没有打开的窗口")
        return self._selected

    @property
    def page(self) -> Page:
        name = self.current_name
        return self._windows[name]

    def window(self, name: str) -> Page:
        self._sync()
        if name not in self._windows:
            raise KeyError(
                f"会话 {self.name} 中的窗口不存在或已关闭，可用窗口为 {tuple(self._windows)}"
            )
        return self._windows[name]

    def name_of(self, page: Page) -> str:
        for name, candidate in self.windows.items():
            if candidate is page:
                return name
        raise ValueError("页面已关闭或不属于此会话")

    def _reserve(self, name: str) -> None:
        # 入口在写日志前已校验别名，此处检查是否与现有窗口冲突。
        if name in self.windows:
            raise ValueError(f"窗口别名 {name} 已存在")

    def _bind(self, name: str, page: Page, activate: bool) -> Page:
        if page.context is not self.context or page.is_closed():
            raise ValueError("不能绑定已关闭或属于其他会话的页面")
        if name in self._windows and self._windows[name] is not page:
            raise ValueError(f"窗口别名 {name} 已存在")
        # 事件等待期间页面可能已被枚举并获得临时名称。
        self._windows = {k: p for k, p in self._windows.items() if p is not page}
        self._windows[name] = page
        if activate or not self._selected:
            self._selected = name
        return page

    def new_tab(self, name: str, *, activate: bool = True) -> Page:
        _check_name(name)
        with self._action("新建窗口", name):
            self._reserve(name)
            return self._bind(name, self.context.new_page(), activate)

    @contextmanager
    def expect_popup(
        self,
        name: str,
        *,
        source: Page | None = None,
        activate: bool = True,
        timeout: float | None = None,
    ):
        """在点击前按来源窗口监听 popup，避免把同一会话的其他窗口当作本次结果。"""
        _check_name(name)
        opener = source or self.page
        with self.log.action(self.name, self.name_of(opener), "Driver", "捕获新窗口", name):
            self._reserve(name)
            with opener.expect_popup(timeout=timeout) as popup:
                yield popup
            self._bind(name, popup.value, activate)

    def switch_to(self, name: str) -> Page:
        _check_name(name)
        with self._action("切换窗口", name):
            page = self.window(name)
            page.bring_to_front()
            self._selected = name
            return page

    def switch_by_index(self, index: int) -> Page:
        with self._action("按序号查找窗口", str(index)):
            name = tuple(self.windows)[index]
        return self.switch_to(name)

    def switch_match(self, *, title: str | None = None, url: str | None = None) -> Page:
        """标题和地址都按精确值匹配。匹配不唯一时不猜测目标。"""
        with self._action("按标题或地址查找窗口"):
            if title is None and url is None:
                raise ValueError("请指定标题或 URL")
            matches = [
                name
                for name, page in self.windows.items()
                if (url is None or page.url == url) and (title is None or page.title() == title)
            ]
            if len(matches) != 1:
                raise LookupError(f"匹配到 {len(matches)} 个窗口，请使用唯一别名")
        return self.switch_to(matches[0])

    @contextmanager
    def use_window(self, name: str) -> Iterator[Page]:
        original = self.page
        try:
            yield self.switch_to(name)
        finally:
            if not original.is_closed():
                self.switch_to(self.name_of(original))

    def storage_state(self) -> dict:
        """返回内存快照，供显式复用已授权会话。调用方不得将其写入日志。"""
        with self._action("读取登录态快照"):
            return self.context.storage_state()

    def clear_cookies(self) -> None:
        with self._action("清理当前会话 Cookie"):
            self.context.clear_cookies()

    def close_window(self, name: str | None = None):
        name = self.current_name if name is None else name
        _check_name(name)
        with self._action("关闭窗口", name):
            self.window(name).close()
            self._sync()

    def close_others(self, keep: str | None = None):
        keep = self.current_name if keep is None else keep
        self.window(keep)
        for name in self.windows:
            if name != keep:
                self.close_window(name)


class DriverManager:
    """用例级注册表。上下文可以共享浏览器进程，但不共享 cookie 或本地存储。"""

    def __init__(
        self,
        browser: Browser,
        *,
        log: ActionLog | None = None,
        trace: bool = False,
        live: bool = False,
    ):
        self.browser = browser
        settings = current_settings()
        self.browser_config = settings.browser
        self.log = log or ActionLog()
        self._drivers: dict[str, Driver] = {}
        self.base_url = None if live else settings.environment.base_url
        self.live = live
        self.trace = trace and not live
        self._token = None

    def __enter__(self):
        if self._token is not None:
            raise RuntimeError("请勿重复进入同一会话管理器")
        self._token = _scope.set((*_scope.get(), self))
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self.close_all()
        finally:
            _scope.reset(self._token)
            self._token = None

    @property
    def default(self) -> Driver:
        return self["default"]

    def __getitem__(self, name: str) -> Driver:
        if name not in self._drivers:
            raise KeyError(f"会话不存在，可用会话为 {tuple(self._drivers)}")
        return self._drivers[name]

    def __iter__(self):
        return iter(tuple(self._drivers.values()))

    def owner(self, page: Page) -> Driver | None:
        return next((d for d in self if d.context is page.context), None)

    def new(
        self, name: str, *, storage_state: str | Path | dict | None = None, **options
    ) -> Driver:
        _check_name(name)
        with self.log.action(name, "main", "DriverManager", "创建会话"):
            if name in self._drivers:
                raise ValueError(f"会话 {name} 已存在")
            defaults = self.browser_config
            settings = {
                "base_url": self.base_url,
                "locale": defaults["locale"],
                "viewport": {
                    "width": defaults["viewport_width"],
                    "height": defaults["viewport_height"],
                },
                "service_workers": "allow" if self.live else "block",
                **options,
            }
            context = self.browser.new_context(
                storage_state=None if self.live else storage_state, **settings
            )
            try:
                context.set_default_timeout(defaults["timeout_ms"])
                context.set_default_navigation_timeout(defaults["navigation_timeout_ms"])
                if self.trace:
                    context.tracing.start(screenshots=True, snapshots=True)
                driver = Driver(self, name, context)
                driver.new_tab("main")
                self._drivers[name] = driver
                return driver
            except BaseException:
                context.close()
                raise

    def close(self, name: str):
        driver = self[name]
        with self.log.action(name, "-", "DriverManager", "关闭会话"):
            driver.context.close()
            del self._drivers[name]

    def close_all(self):
        errors = []
        for name in reversed(tuple(self._drivers)):
            try:
                self.close(name)
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise ExceptionGroup("关闭浏览器会话失败", errors)
