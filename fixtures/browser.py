"""每个 worker 一份浏览器，每个用例（含重试）一份全新上下文。"""

import logging
import os
from uuid import uuid4

import allure
import pytest
from playwright.sync_api import Browser, Error, Page, sync_playwright

from core.config import ROOT

REPORTS = ROOT / "reports"


@pytest.fixture(scope="session")
def browser(pytestconfig):
    options = pytestconfig.option
    channel = options.browser if options.browser in ("chrome", "msedge") else None
    with sync_playwright() as playwright:
        engine = playwright.chromium if channel else getattr(playwright, options.browser)
        instance = engine.launch(
            channel=channel,
            executable_path=None if channel else os.getenv("UI_BROWSER_PATH"),
            headless=not options.headed,
            slow_mo=options.slowmo,
        )
        try:
            yield instance
        finally:
            instance.close()


@pytest.fixture
def storage_state():
    """其他业务可在自己的 conftest 覆盖，提供已授权的本地登录态。"""
    return None


@pytest.fixture
def page(browser: Browser, request, storage_state):
    options = request.config.option
    context = browser.new_context(
        locale="zh-CN",
        viewport={"width": 1440, "height": 920},
        storage_state=None if options.live else storage_state,
        service_workers="block" if not options.live else "allow",
    )
    context.set_default_timeout(10000)
    context.set_default_navigation_timeout(20000)
    try:
        if options.ui_trace:
            context.tracing.start(screenshots=True, snapshots=True)
        yield context.new_page()
    finally:
        context.close()


def masked_screenshot(page: Page) -> bytes:
    masks = [
        frame.locator("input:not([type=submit]):not([type=button]):not([type=checkbox]), textarea")
        for frame in page.frames
    ]
    return page.screenshot(mask=masks, timeout=5000)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    # 在 teardown 关闭页面之前留下证据，重试和并行任务的文件互不覆盖。
    current = item.funcargs.get("page")
    if report.when != "call" or not current or current.is_closed():
        return report
    if report.failed:
        try:
            image = masked_screenshot(current)
            path = REPORTS / "screenshots" / f"{uuid4().hex}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(image)
            report.user_properties.append(("screenshot", path.relative_to(REPORTS).as_posix()))
            allure.attach(image, "失败现场（已遮盖输入框）", allure.attachment_type.PNG)
        except (Error, OSError) as exc:
            logging.warning("无法保存截图（%s），保留原始测试结果", type(exc).__name__)
    if item.config.option.ui_trace:
        try:
            path = REPORTS / "traces" / f"{uuid4().hex}.zip" if report.failed else None
            current.context.tracing.stop(path=path)
            if path:
                logging.info("Trace 保存至 %s", path)
        except (Error, OSError) as exc:
            logging.warning("无法保存 Trace（%s）", type(exc).__name__)
    return report
