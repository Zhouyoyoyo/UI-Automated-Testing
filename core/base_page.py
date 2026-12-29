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
    """为业务页绑定一个浏览器窗口，并向元素操作和事件处理提供定位、日志与校验入口。

    页面类只需声明 locators 并编写业务方法。self.page 固定指向创建时的窗口，
    self.root 限定查找元素的文档。进入 iframe 或绑定另一窗口时返回新对象，
    原对象仍可继续操作原窗口。跨用户访问只能在同一用例的受管会话中进行。
    """

    # 可以内联字典或传本功能下的 YAML 路径。字符串名称仍从项目级 locators/ 读取。
    locators: str | Path | Mapping[str, str | Mapping[str, str]] | None = None

    def __init__(self, page: Page | Driver, frame: Frame | FrameLocator | None = None):
        """接收原生 Page 或用户 Driver，确定窗口、查找范围和本次尝试共用的日志。

        传 Driver 时取其当前窗口。传原生 Page 时按浏览器上下文反查所属用户。
        可选 frame 必须属于该窗口。脱离管理器的 Page 使用独立日志和 standalone 别名。
        """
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
        # 同一次尝试的多个用户与窗口共用日志，利用会话名和窗口名区分每一条动作。
        self.log = self.driver.log if self.driver else ActionLog()
        self._hide_text = bool(self.driver and self.driver.manager.live)
        self.window_name = self.driver.name_of(self.page) if self.driver else "standalone"

    @contextmanager
    def action(self, name: str, target: Target | None = None) -> Iterator[dict]:
        """给一项业务操作建立日志记录，并把可补充断言信息的记录交给调用方。

        name 是会显示在日志中的操作名，应避免拼入输入值。目标仅记录已声明的定位键，
        原生 Locator 不序列化选择器或文本。窗口关闭或操作失败时保留异常分类并继续抛出。
        """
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
                # 保留超时异常类型，分类重跑仍能识别它，同时丢弃原异常中的操作参数。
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
        """按页面定位表的键，在当前文档创建延迟查询的 Locator。

        字符串规则直接交给 Playwright 解析。映射规则支持角色、文本、占位符、
        标签或测试标识。缺少键时报告可用名称，规则格式错误时抛出 ValueError。
        """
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
        # 把业务键带到 Locator 上，后续传原生定位器时也能在日志中识别目标。
        return item.describe(key)

    def visible(self, key: str) -> Locator:
        """取第一个可见匹配项的定位器，实际等待由后续操作或断言负责。"""
        return self.find(key).filter(visible=True).first.describe(key)

    def resolve(self, target: Target) -> Locator:
        """将定位键转为 Locator，或核对传入的原生定位器是否属于本窗口。

        同一窗口内允许来自不同文档的定位器。跨窗口操作需先取得目标页面对象。
        """
        if isinstance(target, str):
            return self.find(target)
        if target.page is not self.page:
            raise ValueError("定位器属于其他窗口，请先显式绑定目标窗口或会话")
        return target

    def in_frame(self, target: Target) -> Self:
        """在同一窗口内返回以目标 iframe 为查找范围的新对象，支持逐层嵌套。"""
        with self.action("进入 iframe", target):
            return type(self)(self.page, self.resolve(target).content_frame)

    def main_frame(self) -> Self:
        """返回绑定同一窗口主文档的新对象，一次退出全部 iframe 层级。"""
        with self.action("返回主文档"):
            return type(self)(self.page)

    def _session(self) -> Driver:
        """取得窗口所属的 Driver。未注册的独立页面不能借用其他用户的窗口。"""
        if self.driver is None:
            raise RuntimeError("独立 Page 未注册会话，请使用 driver 或 page 夹具")
        return self.driver

    def get_page(
        self, page_cls: type[PageT], *, driver: str | None = None, window: str | None = None
    ) -> PageT:
        """用指定的页面类绑定已有窗口的主文档，仅创建对象，不打开、导航或激活窗口。

        两个别名都省略时沿用原对象绑定的窗口。只传 window 时在原用户中按名称查找，
        只传 driver 时取目标用户当前选中的窗口。要固定跨用户目标，可同时给出两个别名。
        例如 A 的页面调用 get_page(LoginPage, driver="B", window="second") 可取得 B 的第二窗。
        """
        with self.action("绑定页面对象"):
            if not isinstance(page_cls, type) or not issubclass(page_cls, BasePage):
                raise TypeError("page_cls 请传入 BasePage 或其子类")
            if driver is None and window is None:
                # Driver 的当前选择可以变化，已有页面对象始终持有原窗口的引用。
                return page_cls(self.page)

            session = self._session()
            # 先按用户选定会话，再到该用户的窗口表查找，避免两个用户同名窗口串用。
            if driver is not None:
                session = session.manager[driver]
            target = session.window(window) if window is not None else session.page
            return page_cls(target)

    def on_driver(self, name: str, window: str | None = None) -> Self:
        """显式操作同一用例的另一会话，不改变任一会话的活动窗口。"""
        return self.get_page(type(self), driver=name, window=window)

    def on_window(self, name: str) -> Self:
        """在当前用户的指定窗口创建同类型页面对象，保持用户的活动窗口不变。"""
        return self.get_page(type(self), window=name)

    def switch_window(self, name: str) -> Self:
        """在浏览器中切到前台并返回新对象，原对象仍固定在原窗口。"""
        return type(self)(self._session().switch_to(name))

    def open_popup(self, target: Target, name: str, *, timeout: float = 10000) -> Self:
        """点击本窗口的目标并将弹出的窗口按 name 注册，返回绑定新窗口的同类对象。

        先监听再点击，避免错过同步弹出的标签。timeout 分别传给事件等待和点击，单位为毫秒。
        """
        session = self._session()
        with session.expect_popup(name, source=self.page, timeout=timeout) as event:
            self.click(target, timeout=timeout)
        return type(self)(event.value)

    def close_window(self) -> None:
        """关闭本对象绑定的原生窗口。若窗口已关闭，按对象反查别名时会报错。"""
        # 通过对象身份关闭，禁止旧对象关闭后来复用同一别名的新窗口。
        driver = self._session()
        driver.close_window(driver.name_of(self.page))

    def goto(self, url: str, **options) -> Response | None:
        """在绑定的窗口导航，返回主资源响应或 None。相对地址由 Context 的 base_url 解析。"""
        with self.action("打开页面"):
            return self.page.goto(url, **options)

    def back(self, **options) -> Response | None:
        """让当前窗口后退一条历史记录。没有可后退记录时返回 None。"""
        with self.action("后退"):
            return self.page.go_back(**options)

    def forward(self, **options) -> Response | None:
        """让当前窗口前进一条历史记录。没有可前进记录时返回 None。"""
        with self.action("前进"):
            return self.page.go_forward(**options)

    def reload(self, **options) -> Response | None:
        """重新加载绑定窗口并返回导航响应。可用 wait_until 控制等待到哪个加载阶段。"""
        with self.action("刷新"):
            return self.page.reload(**options)

    def screenshot(self, path: str | Path | None = None, *, full_page: bool = False) -> bytes:
        """遮盖常见输入区后返回 PNG 字节。path 可选，full_page 控制是否包含视口外内容。"""
        with self.action("保存遮盖输入框的截图"):
            return masked_screenshot(self.page, path, full_page=full_page)

    def shortcut(self, keys: str) -> None:
        """向当前页面发送组合键，定位到具体元素的按键请使用 press。"""
        with self.action("发送快捷键"):
            self.page.keyboard.press(keys)

    def scroll_by(self, delta_y: float, *, delta_x: float = 0) -> None:
        """发送滚轮增量，单位为像素。若要确认滚动结果，后续再校验目标元素状态。"""
        with self.action("滚动页面"):
            self.page.mouse.wheel(delta_x, delta_y)

    def url(self) -> str:
        """返回顶层窗口当前地址。地址可能包含临时凭据，动作日志不记录返回值。"""
        with self.action("读取页面地址"):
            return self.page.url

    def title(self) -> str:
        """读取顶层窗口此刻的标题。异步变更的标题应使用 expect_title 等待验证。"""
        with self.action("读取页面标题"):
            return self.page.title()

    def wait_url(self, url, **options) -> None:
        """等待顶层窗口的地址符合给定条件，可通过 options 指定加载阶段和超时。"""
        with self.action("等待网址变化"):
            self.page.wait_for_url(url, **options)

    def wait_load(self, state="domcontentloaded", *, timeout: float | None = None) -> None:
        """等待主文档达到指定加载阶段，默认等到 DOM 就绪。timeout 单位为毫秒。"""
        with self.action("等待页面加载"):
            self.page.wait_for_load_state(state, timeout=timeout)

    @property
    def document(self) -> Frame:
        """按需解析当前文档。FrameLocator 在 iframe 重建后仍按定位规则查找。"""
        if isinstance(self.root, Frame):
            return self.root
        # FrameLocator 按规则延迟查找，此处取出本次脚本调用所需的实际 Frame。
        owner = self.root.owner.element_handle()
        try:
            frame = owner.content_frame()
            if frame is None:
                raise RuntimeError("目标 iframe 已不存在")
            return frame
        finally:
            # 无论 iframe 是否仍存在，都释放临时元素句柄。
            owner.dispose()

    def execute_js(self, expression: str, arg=None):
        """在绑定的文档中执行脚本。脚本、参数与返回值均不写日志。"""
        with self.action("执行脚本"):
            return self.document.evaluate(expression, arg)

    def expect_title(self, title, *, sensitive: bool = False, **options) -> None:
        """等待窗口标题匹配预期。显式标敏或处于真实模式时跳过诊断文本回读。"""
        read = None if sensitive or self._hide_text else lambda page: page.title()
        with self._assertion("断言页面标题", None, title, read) as check:
            check.to_have_title(title, **options)

    def expect_url(self, url, *, sensitive: bool = True, **options) -> None:
        """等待窗口地址匹配预期，日志中始终隐藏预期和实际地址。"""
        # 地址可能包含票据，即使显式传入 sensitive=False 也不输出。
        with self._assertion("断言页面地址", None, url) as check:
            check.to_have_url(url, **options)

    refresh = reload
    get_title = title
    get_url = url
