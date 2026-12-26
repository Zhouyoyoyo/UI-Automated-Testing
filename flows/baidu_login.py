import allure
from playwright.sync_api import Error, Page

from components.baidu_login import BaiduLoginPanel, VerificationRequired
from core.driver import Driver
from core.login import Agreement, LoginCase, LoginResult
from pages.baidu_home import BaiduHome


class BaiduLoginFlow:
    def __init__(self, page: Page | Driver):
        self.home = BaiduHome(page)
        self.page = self.home.page

    def run(self, case: LoginCase | None = None, *, timeout_ms: int | None = None) -> LoginResult:
        case = case or LoginCase.load()
        credentials = case.generate()
        agreement: Agreement = "unknown"
        stage = "打开百度首页"
        try:
            with allure.step(stage):
                self.home.open(case.url)
            stage = "点击右上角登录，切换至用户名登录"
            with allure.step(stage):
                self.home.open_login()
                panel = BaiduLoginPanel.open_password_mode(self.page)
            stage = "填写随机测试账号和密码"
            with allure.step(stage):
                panel.fill_credentials(credentials)
            stage = "检查并勾选协议"
            with allure.step(stage):
                agreement = panel.accept_agreement()
                if agreement == "absent":
                    allure.attach("当前页面未显示协议选项", "协议检查", allure.attachment_type.TEXT)
            stage = "点击登录"
            with allure.step(stage):
                panel.submit(credentials)
            stage = "检查登录状态与页面提示"
            with allure.step(stage):
                return self.home.wait_for_login_result(
                    credentials, agreement, timeout_ms or case.result_timeout_ms
                )
        except VerificationRequired as exc:
            return LoginResult("challenge", str(exc), agreement)
        except (Error, RuntimeError) as exc:
            detail = credentials.redact(str(exc).splitlines()[0])
            return LoginResult("page_error", f"{stage}未完成，{detail}", agreement)
