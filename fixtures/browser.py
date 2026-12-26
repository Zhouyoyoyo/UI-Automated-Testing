"""每个 worker 一份浏览器，每条用例和每次重试均得到独立管理器。"""

import logging
import os
from pathlib import Path
from uuid import uuid4

import allure
import pytest
from playwright.sync_api import Browser, Error, Page, sync_playwright

from core.action_log import ActionLog
from core.base_page import BasePage
from core.config import REPORTS, current_environment, current_settings
from core.driver import Driver, DriverManager
from core.evidence import masked_screenshot


def _artifact_path(folder: str, suffix: str) -> Path:
    directory = REPORTS / folder
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{uuid4().hex}.{suffix}"


@pytest.fixture
def env():
    """获取当前环境的名称、入口地址和独立的业务变量副本。"""
    return current_environment()


@pytest.fixture(scope="session")
def browser():
    options = current_settings().browser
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
    node = request.node
    settings = current_settings()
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
    return drivers.default


@pytest.fixture
def page(driver: Driver) -> Page:
    """兼容原有用例，返回默认用户的主窗口。"""
    return driver.window("main")


@pytest.fixture
def ui(page: Page) -> BasePage:
    """简单用例直接使用带日志、断言和窗口校验的默认页面。"""
    return BasePage(page)


def _capture(driver: Driver) -> list[dict]:
    shots = []
    for name, current in driver.windows.items():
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
                path = _artifact_path("traces", "zip") if report.failed else None
                session.context.tracing.stop(path=path)
                if path:
                    logging.info("会话 %s 的 Trace 保存至 %s", session.name, path)
            except (Error, OSError) as exc:
                logging.warning("无法保存 Trace（%s）", type(exc).__name__)
    if shots:
        report.user_properties.append(("screenshots", shots))
    return report
