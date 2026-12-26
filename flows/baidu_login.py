"""保留 BaiduLoginFlow(page).run(...)，新用例可直接调用业务函数 login。"""

from playwright.sync_api import Page

from business.baidu.home import BaiduHome
from business.baidu.login import login
from business.baidu.models import LoginCase, LoginResult
from core.driver import Driver


class BaiduLoginFlow:
    def __init__(self, page: Page | Driver):
        # 构造时固定窗口，随后 Driver 切换其他窗口也不改变此对象的目标。
        self.home = BaiduHome(page)

    @property
    def page(self) -> Page:
        return self.home.page

    def run(self, case: LoginCase | None = None, *, timeout_ms: int | None = None) -> LoginResult:
        return login(self.home, case, timeout_ms=timeout_ms)
