"""只封装项目通用行为，点击、输入和可操作性等待交给 Playwright。"""

from playwright.sync_api import Frame, Locator, Page

from core.config import load_yaml


class BasePage:
    locators: str

    def __init__(self, page: Page, frame: Frame | None = None):
        self.page = page
        self.root = frame or page.main_frame
        self.elements = load_yaml(f"locators/{self.locators}.yaml")

    def find(self, key: str) -> Locator:
        # 只缓存配置。每次操作由 Locator 按当前 DOM 重新解析，支持异步重绘。
        entry = self.elements[key]
        if isinstance(entry, str):
            return self.root.locator(entry)
        if "role" in entry:
            return self.root.get_by_role(entry["role"], name=entry["name"], exact=True)
        if "text" in entry:
            return self.root.get_by_text(entry["text"], exact=True)
        if "placeholder" in entry:
            return self.root.get_by_placeholder(entry["placeholder"], exact=True)
        raise ValueError(f"不支持的定位配置 {self.locators}.{key}")

    def visible(self, key: str) -> Locator:
        return self.find(key).filter(visible=True).first
