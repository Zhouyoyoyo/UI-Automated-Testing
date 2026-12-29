"""多用户、多窗口的回归测试。两个用户访问同一地址，所有请求均由本地夹具响应。"""

import json

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from core.base_page import BasePage
from core.config import current_settings
from core.driver_manager import DriverManager

SITE = "https://demo.example.invalid/"


def mount(driver):
    """在指定会话拦截全部请求，给主窗口、新标签和弹出页提供相同的本地表单。"""
    driver.context.route(
        "**/*",
        lambda route: route.fulfill(
            content_type="text/html",
            body="""<title>Demo</title><input id="message">
                <button onclick="window.open('/details')">Open</button>
                <a href="/next">Next</a>""",
        ),
    )


def test_two_users_share_browser_but_not_identity(drivers, driver, page):
    """验证两名用户复用同一浏览器进程，各自独立保存 Cookie、同源存储和输入内容。"""
    user_b = BasePage(drivers.new("user_b"))
    assert drivers.default is driver and drivers["user_b"] is user_b.driver
    assert user_b.page.context is not driver.context
    assert user_b.page.context.browser is driver.context.browser
    user_a = BasePage(page)
    assert user_a.driver is driver
    for session in (driver, user_b.driver):
        mount(session)
    user_a.goto(SITE)
    # 两人访问同一来源。先给 A 写入标记，再由 B 读取，排除因域名不同而产生的隔离假象。
    user_a.page.evaluate("localStorage.role='user_a';document.cookie='role=user_a'")
    user_b.goto(SITE)
    assert user_b.page.evaluate("[localStorage.role,document.cookie]") == [None, ""]
    user_b.page.evaluate("localStorage.role='user_b'")
    user_a.fill(page.locator("input"), "one")
    user_b.fill(user_b.page.locator("input"), "two")
    assert user_a.value(page.locator("input")) == "one"
    assert user_b.value(user_b.page.locator("input")) == "two"
    assert user_a.page is driver.page and user_b.page is user_b.driver.page
    # 直接混用对方的 Locator 或 Frame 都属于误用，不能等到动作落在其他窗口后才发现。
    with pytest.raises(ValueError, match="其他窗口"):
        user_a.click(user_b.page.locator("button"))
    with pytest.raises(ValueError, match="不同窗口"):
        BasePage(page, user_b.page.main_frame)
    rows = [r for r in driver.log.records if r["action"] == "填写"]
    assert [r["driver"] for r in rows] == ["default", "user_b"]
    assert user_a.driver is not user_b.driver and user_a.log is user_b.log


def test_context_defaults_and_per_user_override(drivers):
    """检查单用户的视口覆盖只影响该用户，并传给其后续新建的标签页。"""
    options = current_settings()["browser"]
    expected = {"width": options["viewport_width"], "height": options["viewport_height"]}
    alternative = {"width": 990, "height": 670}
    user_a = drivers.default
    user_b = drivers.new("user_b", viewport=alternative)
    assert user_a.page.viewport_size == expected
    assert user_b.page.viewport_size == alternative
    assert user_a.new_tab("detail").viewport_size == expected
    assert user_b.new_tab("detail").viewport_size == alternative


def test_get_page_pins_selected_window_and_keeps_shared_log(drivers, ui):
    """跨用户取得页面后改变目标用户选中的窗口，核对原绑定和共享日志中的窗口名。"""
    user_b = BasePage(drivers.new("user_b"))
    user_b.page.set_content("<title>登录首页</title>")
    detail = user_b.driver.new_tab("detail")
    detail.set_content("<title>登录协议</title>")

    # 省略窗口名时，跨用户调用绑定的是调用当时选中的窗口。
    target = ui.get_page(BasePage, driver="user_b")
    assert user_b.title() == "登录首页"
    user_b.driver.switch_to("main")
    assert target.title() == "登录协议"
    assert target.driver is user_b.driver and target.page is detail
    assert target.get_page(BasePage).page is detail
    assert ui.on_driver("user_b").page is user_b.page
    assert target.on_window("main").page is user_b.page
    assert target.log is user_b.log is ui.log
    reads = [(r["driver"], r["window"]) for r in ui.log.records if r["action"] == "读取页面标题"]
    assert reads == [("user_b", "main"), ("user_b", "detail")]


def test_get_page_never_falls_back_on_invalid_input(driver):
    """不存在的会话或窗口必须明确报错，错误的页面类型也不能改变当前绑定。"""
    source = BasePage(driver)
    # 空字符串是显式提供的无效别名，与省略参数的含义不同。
    for alias in ("missing", ""):
        with pytest.raises(KeyError, match="会话不存在"):
            source.get_page(BasePage, driver=alias, window="main")
        with pytest.raises(KeyError, match="窗口不存在"):
            source.get_page(BasePage, window=alias)
    with pytest.raises(TypeError, match="BasePage"):
        source.get_page(str)
    assert driver.page is source.page
    assert driver.log.records[-1]["error"] == "TypeError"


def test_get_page_on_unmanaged_page(browser):
    """直接创建的原生 Page 可以在本窗重建页面对象，但无法按管理器别名取窗。"""
    context = browser.new_context()
    try:
        source = BasePage(context.new_page())
        assert source.get_page(BasePage).page is source.page
        with pytest.raises(RuntimeError, match="未注册会话"):
            source.get_page(BasePage, window="main")
    finally:
        context.close()


def test_window_binding_and_same_account_storage(driver):
    """验证同用户的窗口可以共享登录相关存储，同时独立保留各自的 DOM 和输入值。"""
    mount(driver)
    main = BasePage(driver)
    main.goto(SITE)
    main.page.evaluate("localStorage.role='user_a'")
    details = BasePage(driver.new_tab("details"))
    details.goto(SITE + "details")
    assert details.page.evaluate("localStorage.role") == "user_a"
    assert driver.current_name == "details"
    main.fill(main.page.locator("input"), "first")
    assert main.page is driver.window("main")
    assert main.on_window("details").page is details.page
    assert main.switch_window("main").page is main.page
    details.expect_value(details.page.locator("input"), "")
    assert driver.page is main.page
    assert driver.switch_by_index(1) is details.page
    assert driver.switch_match(url=SITE) is main.page
    # 两个窗口暂时同名。匹配不唯一时应拒绝猜测，并保持此前选中的主窗口。
    with pytest.raises(LookupError):
        driver.switch_match(title="Demo")
    assert driver.page is main.page
    # 在临时选窗的作用域里主动抛错，确认退出时恢复原来的页面。
    with (
        pytest.raises(RuntimeError, match="test failure"),
        driver.use_window("details") as selected,
    ):
        assert selected is driver.page is details.page
        raise RuntimeError("test failure")
    assert driver.page is main.page
    details.page.evaluate("document.title='Details'")
    assert driver.switch_match(title="Details") is details.page
    driver.close_others("main")
    assert driver.windows == {"main": main.page}
    assert driver.page is main.page


def test_popup_from_background_page_and_reused_alias(driver):
    """从非活动窗口打开弹出页，验证来源归属及关闭后同名新窗口的安全性。"""
    mount(driver)
    main = BasePage(driver)
    main.goto(SITE)
    driver.new_tab("background")
    child = main.open_popup(main.page.locator("button"), "agreement")
    child.wait_url(SITE + "details")
    assert child.page.opener() is main.page
    assert child.page is driver.page
    assert main.window_name == "main" and child.window_name == "agreement"
    child.close_window()
    # 复用别名后，旧对象仍指向已关闭的原生 Page。尤其要防止旧对象误关新窗口。
    replacement = driver.new_tab("agreement")
    with pytest.raises(RuntimeError, match="已关闭"):
        child.title()
    with pytest.raises(RuntimeError, match="已关闭"):
        child.get_page(BasePage, window="agreement")
    with pytest.raises(ValueError):
        child.close_window()
    assert not replacement.is_closed()
    assert main.page is driver.window("main")


def test_popup_timeout_and_duplicate_names(driver, drivers):
    """拒绝重复名称，确认等不到弹出页时不会残留别名，并核对原生窗口的自动登记和移除。"""
    with pytest.raises(ValueError, match="已存在"):
        driver.new_tab("main")
    with pytest.raises(ValueError, match="已存在"):
        drivers.new("default")
    with pytest.raises(KeyError):
        driver.switch_to("absent")
    with pytest.raises(PlaywrightTimeout), driver.expect_popup("popup", timeout=100):
        pass
    assert list(driver.windows) == ["main"]
    # 绕开 Driver 创建和关闭页面，触发窗口注册表与 Context 的双向核对。
    raw = driver.context.new_page()
    assert driver.window(driver.name_of(raw)) is raw
    raw.close()
    assert list(driver.windows) == ["main"]


def test_nested_frames_return_to_root(page):
    """逐层进入 iframe 后分别验证子文档的输入和返回主文档的两种方式。"""
    page.set_content(
        """<input value="outer"><iframe srcdoc='<input value="inner"><iframe></iframe>'></iframe>"""
    )
    root = BasePage(page)
    inner = root.in_frame(page.locator("iframe"))
    field = inner.root.locator("input")
    inner.expect_value(field, "inner")
    nested = inner.in_frame(inner.root.locator("iframe"))
    nested.root.locator("body").evaluate("el => el.innerHTML='<input>'")
    # 嵌套文档与父文档都有 input，写入后回读父文档可以检测越界操作。
    nested.fill(nested.root.locator("input"), "nested")
    inner.expect_value(field, "inner")
    assert nested.get_page(BasePage).root is page.main_frame
    nested.main_frame().expect_value(page.locator("input"), "outer")
    assert any(r["owner"].endswith("/iframe") for r in root.log.records)


def test_direct_driver_lifecycle_and_navigation(browser):
    """脱离用例夹具直接管理浏览器会话，检查前进后退、显式关闭和退出时的自动回收。"""
    with DriverManager(browser) as sessions:
        assert sessions.browser_config is current_settings()["browser"]
        ui = BasePage(sessions.new("a"))
        mount(ui.driver)
        ui.goto(SITE)
        ui.click(ui.page.locator("a"))
        ui.wait_url(SITE + "next")
        ui.back()
        ui.expect_url(SITE)
        ui.forward()
        ui.reload()
        ui.wait_load()
        ui.expect_title("Demo")
        assert ui.title() == "Demo"
        ui.expect_url(SITE + "next")
        sessions.close("a")
        with pytest.raises(KeyError):
            sessions["a"]
        assert ui.page.is_closed()
        # 同名重建后不再显式关闭，留给管理器退出时清理。
        another = sessions.new("a").page
    assert another.is_closed()
    assert not tuple(sessions)


def test_log_records_only_metadata(driver, caplog):
    """核对日志的顺序、时长和失败类型，检查输入内容与定位条件不会出现在输出中。"""
    ui = BasePage(driver)
    ui.page.set_content('<input type="password" data-private="selector-sensitive">')
    ui.fill(ui.page.locator('[data-private="selector-sensitive"]'), "value-sensitive")
    with pytest.raises(PlaywrightTimeout):
        ui.click(ui.page.locator("#locator-sensitive"), timeout=100)
    data = ui.log.jsonl()
    rows = [json.loads(line) for line in data.splitlines()]
    assert [row["seq"] for row in rows] == list(range(1, len(rows) + 1))
    assert all(row["case"] and row["duration_ms"] >= 0 for row in rows)
    assert rows[-1]["error"] == "TimeoutError" and rows[-1]["status"] == "failed"
    assert "sensitive" not in data + caplog.text


def test_explicit_storage_copy_is_independent(driver, drivers):
    """复制存储快照到另一个会话，验证后续清理 Cookie 只作用于副本。"""
    mount(driver)
    first = BasePage(driver)
    first.goto(SITE)
    first.page.evaluate("document.cookie='theme=dark'; localStorage.theme='dark'")
    copy = BasePage(drivers.new("copy", storage_state=driver.storage_state()))
    mount(copy.driver)
    copy.goto(SITE)
    assert copy.page.evaluate("[document.cookie,localStorage.theme]") == ["theme=dark", "dark"]
    copy.driver.clear_cookies()
    assert copy.page.evaluate("document.cookie") == ""
    assert first.page.evaluate("document.cookie") == "theme=dark"
    assert "theme=dark" not in driver.log.jsonl()


def test_manager_scope_restored_after_error(browser, driver):
    """内层管理器抛出异常后应完整清理自身，并恢复外层页面到用户的映射。"""
    with pytest.raises(ValueError, match="模拟"):
        # 内外层都有 default，查找时需要根据 Page 的实际 Context 确认归属。
        with DriverManager(browser) as nested:
            assert BasePage(nested.new("default").page).driver is nested.default
            assert BasePage(driver.page).driver is driver
            raise ValueError("模拟用例异常")
    assert BasePage(driver.page).driver is driver
    assert not tuple(nested)


def test_bound_screenshot_shortcut_and_scroll(page, tmp_path):
    """在绑定窗口中执行快捷键与滚动，确认全页截图的内存字节与保存的 PNG 一致。"""
    page.set_content('<input value="example"><div style="height:220vh"></div>')
    ui = BasePage(page)
    field = page.locator("input")
    ui.focus(field)
    ui.shortcut("ControlOrMeta+a")
    ui.shortcut("Backspace")
    ui.expect_value(field, "")
    ui.scroll_by(600)
    # 滚轮事件与渲染异步发生，等待滚动位置更新后再截图。
    page.wait_for_function("scrollY > 0")
    path = tmp_path / "image.png"
    data = ui.screenshot(path, full_page=True)
    assert data == path.read_bytes() and data.startswith(b"\x89PNG")
    assert ui.url() == "about:blank"
