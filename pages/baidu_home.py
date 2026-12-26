from core.base_page import BasePage
from core.login import is_baidu_page


class BaiduHome(BasePage):
    locators = "baidu_home"

    def open(self, url: str):
        response = self.goto(url, wait_until="domcontentloaded")
        if response is None or not response.ok:
            code = response.status if response else "无响应"
            raise RuntimeError(f"首页加载失败，HTTP {code}")
        if not is_baidu_page(self.page.url):
            raise RuntimeError("首页跳转到了非百度站点，已停止")

    def open_login(self):
        entry = self.visible("login_entry")
        if not self.is_visible(entry):
            entry = self.find("login_link").or_(self.find("login_button")).first
        self.click(entry)

    def signed_in(self) -> bool:
        return (
            is_baidu_page(self.page.url)
            and self.visible("user_menu").is_visible()
            and not self.visible("login_entry").is_visible()
        )
