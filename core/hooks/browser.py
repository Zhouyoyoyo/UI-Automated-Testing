"""每个 worker 一份浏览器，每条用例和每次重试均得到独立管理器。"""

import logging
import os
from pathlib import Path
from uuid import uuid4

import allure
import pytest
from playwright.sync_api import Browser, Error, Page, sync_playwright

from core.base_page import BasePage
from core.config import REPORTS, current_environment, current_settings
from core.driver_manager import Driver, DriverManager
from core.logger import ActionLog, masked_screenshot


def _artifact_path(folder: str, suffix: str) -> Path:
    """建立证据子目录，用随机文件名避免不同 worker、窗口和重跑尝试相互覆盖。"""
    directory = REPORTS / folder
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{uuid4().hex}.{suffix}"


@pytest.fixture
def env():
    """获取当前环境的名称、入口地址和独立的业务变量副本。"""
    return current_environment()


@pytest.fixture(scope="session")
def browser():
    """按需在当前执行进程启动一个 Browser，会话结束时先关闭实例再退出 Playwright。

    测试共用浏览器进程，各用户的浏览器上下文由函数级 drivers 夹具单独创建。
    """
    options = current_settings().browser
    # Edge 和 Chrome 通过 Chromium 的 channel 启动，其他引擎可使用指定的可执行文件。
    channel = options.name if options.name in ("chrome", "msedge") else None
    with sync_playwright() as playwright:
        engine = playwright.chromium if channel else getattr(playwright, options.name)
        instance = engine.launch(
            channel=channel,
            executable_path=None if channel else os.getenv("UI_BROWSER_PATH"),
            headless=not options.headed,
            slow_mo=options.slowmo_ms,
        )
        try:
            yield instance
        finally:
            instance.close()


@pytest.fixture
def storage_state():
    """可在其他业务目录的 conftest 覆盖，提供已授权的本地登录态。"""
    return None


@pytest.fixture
def drivers(browser: Browser, request, storage_state):
    """为本次测试尝试提供一个 DriverManager，预建默认用户并收集全部用户的操作。

    用例通过 drivers.new 创建额外用户。离开 with 时关闭所有上下文，随后
    将内存动作和独立日志路径附到测试节点，供清理阶段的报告带回主进程。
    """
    node = request.node
    settings = current_settings()
    # nodeid 标识测试项，worker 和从 1 起算的尝试号帮助定位并发与重跑中的具体记录。
    log = ActionLog(
        node.nodeid,
        os.environ.get("PYTEST_XDIST_WORKER", "local"),
        getattr(node, "execution_count", 1),
    )
    try:
        with DriverManager(
            browser, log=log, trace=settings.execution.trace_on_failure, live=settings.live
        ) as manager:
            manager.new("default", storage_state=storage_state)
            yield manager
    finally:
        # 所有上下文都清理完再附加日志，确保 teardown 和重跑中的动作也能追溯。
        node.user_properties.append(("actions", log.records))
        try:
            path = _artifact_path("logs", "jsonl")
            path.write_text(log.jsonl(), encoding="utf-8")
            node.user_properties.append(("action_log", path.relative_to(REPORTS).as_posix()))
            allure.attach.file(str(path), "动作日志", allure.attachment_type.TEXT)
        except OSError as exc:
            logging.warning("写入动作日志失败（%s）", type(exc).__name__)


@pytest.fixture
def driver(drivers: DriverManager) -> Driver:
    """返回本次尝试已创建的默认用户，和直接访问 drivers.default 共享登录状态。"""
    return drivers.default


@pytest.fixture
def page(driver: Driver) -> Page:
    """返回默认用户的主窗口，无论会话此时选中哪个标签。"""
    return driver.window("main")


@pytest.fixture
def ui(page: Page) -> BasePage:
    """简单用例直接使用带日志、断言和窗口校验的默认页面。"""
    return BasePage(page)


def _capture(driver: Driver) -> list[dict]:
    """逐窗保存遮罩截图并附到 Allure，返回包含用户、窗口和报告相对路径的列表。"""
    shots = []
    for name, current in driver.windows.items():
        # 只处理本窗口的取证异常，其他窗口仍可截图，原来的测试失败也会保留。
        try:
            with driver.log.action(driver.name, name, "Evidence", "保存失败截图"):
                image = masked_screenshot(current)
                path = _artifact_path("screenshots", "png")
                path.write_bytes(image)
                shots.append(
                    dict(driver=driver.name, window=name, path=path.relative_to(REPORTS).as_posix())
                )
                allure.attach(image, f"失败现场 · {driver.name}/{name}", allure.attachment_type.PNG)
        except (Error, OSError) as exc:
            logging.warning("无法保存截图（%s），保留原始测试结果", type(exc).__name__)
    return shots


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """在会话回收之前取得阶段结果，失败时为仍受管理的用户保留现场。

    正常准备结束后还要执行测试，暂不停止 Trace。准备失败或调用结束时收尾。
    到 teardown 才发生的异常可能已失去浏览器上下文，不在这里截图。
    """
    report = yield
    manager = item.funcargs.get("drivers")
    if not manager or not (report.when == "call" or report.when == "setup" and report.failed):
        return report
    shots = []
    for session in manager:
        if report.failed:
            shots.extend(_capture(session))
        if manager.trace:
            try:
                # 每个 Context 单独停止追踪。成功时省略输出路径，避免保存无用的 ZIP。
                path = _artifact_path("traces", "zip") if report.failed else None
                session.context.tracing.stop(path=path)
                if path:
                    logging.info("会话 %s 的 Trace 保存至 %s", session.name, path)
            except (Error, OSError) as exc:
                logging.warning("无法保存 Trace（%s）", type(exc).__name__)
    if shots:
        # 此时本阶段报告已经生成，直接补到报告属性中，再交还外层钩子。
        report.user_properties.append(("screenshots", shots))
    return report
