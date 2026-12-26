"""自动失败截图和业务主动截图共用输入框遮盖规则。"""

from pathlib import Path

from playwright.sync_api import Page


def masked_screenshot(
    page: Page, path: str | Path | None = None, *, full_page: bool = False
) -> bytes:
    masks = [
        frame.locator("input:not([type=submit]):not([type=button]):not([type=checkbox]), textarea")
        for frame in page.frames
    ]
    return page.screenshot(mask=masks, timeout=5000, path=path, full_page=full_page, type="png")
