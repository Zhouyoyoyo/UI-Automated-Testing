"""按测试用例管理多个用户会话。每个 Driver 只管理一个浏览器上下文中的页面。"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from playwright.sync_api import Browser, BrowserContext, Page

from core.config import current_settings
from core.logger import ActionLog

# 原生 Page 构建页面对象时，按 Context 身份反查用户。此处不存储活动窗口。
_scope: ContextVar[tuple["DriverManager", ...]] = ContextVar("driver_scope", default=())


def _check_name(name: str) -> None:
    """校验可写入日志的会话或窗口别名格式。调用方需自行选用不含个人信息的名称。"""
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,64}", name):
        raise ValueError("请使用 1 至 64 位文字、数字、下划线或连字符作为非敏感别名")


class Driver:
    """管理一个用户的 BrowserContext、窗口别名和当前选择。

    活动窗口只决定下一次取用 driver.page 时返回哪个 Page。已有页面对象仍指向
    构造时取得的窗口。不同用户各自维护窗口表，因此可同时使用 main、second 等别名。
    """

    def __init__(self, manager: "DriverManager", name: str, context: BrowserContext):
        """绑定已创建的用户上下文，共用管理器日志。主窗口由 DriverManager.new 随后创建。"""
        self.manager, self.name, self.context = manager, name, context
        self.log = manager.log
        self._windows: dict[str, Page] = {}
        self._selected = "main"
        self._serial = 0

    @classmethod
    def for_page(cls, page: Page) -> "Driver | None":
        """从内到外查找当前执行范围内拥有该页面的用户，未登记的原生 Page 返回 None。"""
        for manager in reversed(_scope.get()):
            if driver := manager.owner(page):
                return driver
        return None

    def _action(self, name: str, target: str = ""):
        """为会话级操作记录用户、操作开始时的窗口和目标别名，便于追踪窗口切换前后的归属。"""
        return self.log.action(self.name, self._selected, "Driver", name, target)

    def _sync(self) -> None:
        """按 Context 的实际页面刷新窗口表，清除已关闭的页面并登记外部打开的标签。

        框架已命名的窗口保留原别名，未命名的窗口依次分配 tab-N。
        若选中的窗口消失，后续取用应指向仍存在的第一个窗口，全部关闭时清空选择。
        """
        # 也能发现由页面脚本或原生 API 创建的标签。关闭后的旧对象不会被自动改绑。
        self._windows = {n: p for n, p in self._windows.items() if not p.is_closed()}
        known = set(self._windows.values())
        for page in self.context.pages:
            if page not in known and not page.is_closed():
                self._serial += 1
                # 用户也可能手动注册 tab-N，不能用自动分配的名称覆盖已有映射。
                while f"tab-{self._serial}" in self._windows:
                    self._serial += 1
                self._windows[f"tab-{self._serial}"] = page
        if self._selected not in self._windows:
            self._selected = next(iter(self._windows), "")

    @property
    def windows(self) -> dict[str, Page]:
        """返回刷新后的别名到 Page 的浅拷贝，调用方增删字典项不会改动内部注册表。"""
        self._sync()
        return self._windows.copy()

    @property
    def current_name(self) -> str:
        """获取当前有效窗口的别名。全部窗口都已关闭时抛出 RuntimeError。"""
        self._sync()
        if not self._selected:
            raise RuntimeError(f"会话 {self.name} 没有打开的窗口")
        return self._selected

    @property
    def page(self) -> Page:
        """取得此刻选中的 Page。需要固定目标时，应保存该引用或按别名显式取用。"""
        name = self.current_name
        return self._windows[name]

    def window(self, name: str) -> Page:
        """按本用户的别名取窗口，不切换前台。找不到时列出尚可用的别名。"""
        self._sync()
        if name not in self._windows:
            raise KeyError(
                f"会话 {self.name} 中的窗口不存在或已关闭，可用窗口为 {tuple(self._windows)}"
            )
        return self._windows[name]

    def name_of(self, page: Page) -> str:
        """按原生 Page 的对象身份反查窗口名。已关闭或属于其他用户的对象会被拒绝。"""
        for name, candidate in self.windows.items():
            if candidate is page:
                return name
        raise ValueError("页面已关闭或不属于此会话")

    def _reserve(self, name: str) -> None:
        """创建标签或监听弹窗前先检查别名可用性，避免打开窗口后才发现名称冲突。"""
        # 入口在写日志前已校验别名，此处检查是否与现有窗口冲突。
        if name in self.windows:
            raise ValueError(f"窗口别名 {name} 已存在")

    def _bind(self, name: str, page: Page, activate: bool) -> Page:
        """将同一上下文中的有效 Page 注册到指定别名，并返回该 Page。

        activate 决定是否更新当前选择。尚无选中窗口时，首个注册窗口会成为默认选择。
        """
        # 事件触发后到登记之间页面可能已经关闭，因此绑定前重新检查实际归属和存活状态。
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
        """在本用户的 Context 内新建标签并登记别名。activate=False 可保留已有的选择。"""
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
        """在指定来源页上监听弹出窗口，按 name 绑定捕获到的 Page。

        在 with 块内执行可能弹窗的点击，退出块后读取事件的 value。未传 source 时
        使用当前窗口。按来源监听可避免误收同一用户其他标签页打开的窗口。
        """
        _check_name(name)
        opener = source or self.page
        with self.log.action(self.name, self.name_of(opener), "Driver", "捕获新窗口", name):
            self._reserve(name)
            with opener.expect_popup(timeout=timeout) as popup:
                # 此刻监听器已就绪，调用方可以在 with 块内安全地触发弹窗。
                yield popup
            # 退出原生事件等待后才能读取结果。等待超时时不登记不存在的窗口。
            self._bind(name, popup.value, activate)

    def switch_to(self, name: str) -> Page:
        """将指定窗口切到前台并返回其 Page。只有前台切换成功后才更新当前选择。"""
        _check_name(name)
        with self._action("切换窗口", name):
            page = self.window(name)
            page.bring_to_front()
            self._selected = name
            return page

    def switch_by_index(self, index: int) -> Page:
        """按窗口表当前的登记顺序切换。序号从 0 开始，支持负索引，越界抛出 IndexError。"""
        with self._action("按序号查找窗口", str(index)):
            name = tuple(self.windows)[index]
        return self.switch_to(name)

    def switch_match(self, *, title: str | None = None, url: str | None = None) -> Page:
        """按标题或地址精确查找并切换窗口。两者同时给出时须全部满足且仅匹配一页。"""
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
        """在 with 块中临时切换窗口并交出目标 Page。

        即使块内抛出异常，也尝试按原对象恢复窗口。若原页在块内被关闭则跳过恢复，
        避免误把后来打开的同名页面当成原窗口。
        """
        original = self.page
        try:
            yield self.switch_to(name)
        finally:
            # 恢复时用原始对象查询，不能仅凭原来的别名判断是否还是同一页。
            if not original.is_closed():
                self.switch_to(self.name_of(original))

    def storage_state(self) -> dict:
        """返回内存快照，供显式复用已授权会话。调用方不得将其写入日志。"""
        with self._action("读取登录态快照"):
            return self.context.storage_state()

    def clear_cookies(self) -> None:
        """清除本用户整个 Context 的 Cookie，影响其全部窗口，保留本地存储中的数据。"""
        with self._action("清理当前会话 Cookie"):
            self.context.clear_cookies()

    def close_window(self, name: str | None = None):
        """关闭指定窗口或当前窗口，刷新可用窗口和后续选中目标。"""
        name = self.current_name if name is None else name
        _check_name(name)
        with self._action("关闭窗口", name):
            self.window(name).close()
            self._sync()

    def close_others(self, keep: str | None = None):
        """仅保留指定窗口，省略 keep 时保留当前窗口。执行关闭前先确认目标存在。"""
        keep = self.current_name if keep is None else keep
        self.window(keep)
        for name in self.windows:
            if name != keep:
                self.close_window(name)


class DriverManager:
    """管理一条用例一次执行中的所有用户和浏览器上下文。

    不同用户可共享 Browser 进程，但拥有独立的 Cookie 和本地存储。
    进入管理器后可从原生 Page 反查所属用户，退出时回收所有上下文并恢复外层作用域。
    """

    def __init__(
        self,
        browser: Browser,
        *,
        log: ActionLog | None = None,
        trace: bool = False,
        live: bool = False,
    ):
        """复用上层传入的 Browser，读取当前运行配置并准备本次尝试的会话表。

        live 模式不沿用离线环境的基址，强制关闭 Trace，并在创建会话时忽略登录态快照。
        """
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
        """将本管理器压入当前执行上下文，保存退出时恢复外层作用域所需的令牌。"""
        if self._token is not None:
            raise RuntimeError("请勿重复进入同一会话管理器")
        # 追加到不可变元组，使嵌套管理器能优先认领自己的页面，退出时恢复先前的元组。
        self._token = _scope.set((*_scope.get(), self))
        return self

    def __exit__(self, exc_type, exc, tb):
        """关闭所有用户，无论清理是否成功都撤销当前注册，避免下一条测试误用旧会话。"""
        try:
            self.close_all()
        finally:
            _scope.reset(self._token)
            self._token = None

    @property
    def default(self) -> Driver:
        """取出浏览器夹具事先创建的 default 会话，未创建时沿用按名查找的报错。"""
        return self["default"]

    def __getitem__(self, name: str) -> Driver:
        """按别名查找本次执行中已经注册的用户，未知名称会列出可用会话。"""
        if name not in self._drivers:
            raise KeyError(f"会话不存在，可用会话为 {tuple(self._drivers)}")
        return self._drivers[name]

    def __iter__(self):
        """按登记顺序遍历用户快照，便于截图或结束追踪时逐个处理上下文。"""
        return iter(tuple(self._drivers.values()))

    def owner(self, page: Page) -> Driver | None:
        """按 BrowserContext 身份确认 Page 归属，窗口名称或相同网址都不参与判断。"""
        return next((d for d in self if d.context is page.context), None)

    def new(
        self, name: str, *, storage_state: str | Path | dict | None = None, **options
    ) -> Driver:
        """为一个新用户创建独立 Context 和 main 窗口，初始化全部成功后返回 Driver。

        默认采用项目配置的语言、视口和基址，options 可覆盖本次创建的上下文参数。
        离线时可显式传入已授权的 storage_state 快照，真实模式始终从空白状态启动。
        """
        _check_name(name)
        with self.log.action(name, "main", "DriverManager", "创建会话"):
            if name in self._drivers:
                raise ValueError(f"会话 {name} 已存在")
            defaults = self.browser_config
            # 先设默认值再应用调用方参数。离线默认阻止 Service Worker，保证模拟路由能接管请求。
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
                # 从创建首个标签之前开始追踪，异常取证才能包含首次导航。
                if self.trace:
                    context.tracing.start(screenshots=True, snapshots=True)
                driver = Driver(self, name, context)
                driver.new_tab("main")
                # 此时主窗口也已登记，后续通过管理器获取的 Driver 可以直接使用。
                self._drivers[name] = driver
                return driver
            # 初始化中途失败时还没有登记该用户，必须在这里主动释放 Context。
            except BaseException:
                context.close()
                raise

    def close(self, name: str):
        """关闭指定用户的上下文及全部窗口，成功后将该用户从管理器移除。"""
        driver = self[name]
        with self.log.action(name, "-", "DriverManager", "关闭会话"):
            driver.context.close()
            del self._drivers[name]

    def close_all(self):
        """按创建的逆序关闭全部用户。个别清理失败时继续处理其余会话，最后集中抛出错误。"""
        errors = []
        # 关闭时会删除字典项，提前固定待处理名单，避免遍历期间修改字典。
        for name in reversed(tuple(self._drivers)):
            try:
                self.close(name)
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise ExceptionGroup("关闭浏览器会话失败", errors)
