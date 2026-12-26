"""真实入口与离线场景共用同一条六步登录流程。"""

import allure
from playwright.sync_api import Error, Page

from business.baidu.home import BaiduHome
from business.baidu.login_panel import BaiduLoginPanel, VerificationRequired
from business.baidu.models import Agreement, LoginCase, LoginResult
from core.driver import Driver


def login(
    page: Page | Driver | BaiduHome,
    case: LoginCase | None = None,
    *,
    timeout_ms: int | None = None,
) -> LoginResult:
    """执行一次登录，返回业务结果。预期与断言由调用方决定。"""
    home = page if isinstance(page, BaiduHome) else BaiduHome(page)
    case = case or LoginCase.load()
    credentials = case.generate()
    agreement: Agreement = "unknown"
    stage = "打开百度首页"
    try:
        with allure.step(stage):
            home.open(case.url)
        stage = "点击右上角登录，切换至用户名登录"
        with allure.step(stage):
            home.open_login()
            panel = BaiduLoginPanel.open_password_mode(home.page)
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
            return home.wait_for_login_result(
                credentials, agreement, timeout_ms or case.result_timeout_ms
            )
    except VerificationRequired as exc:
        return LoginResult("challenge", str(exc), agreement)
    except (Error, RuntimeError) as exc:
        detail = credentials.redact(str(exc).splitlines()[0])
        return LoginResult("page_error", f"{stage}未完成，{detail}", agreement)
