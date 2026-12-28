"""显式演练登录入口故障。重跑只打开本地表单，不提交登录。"""

import pytest

from business.baidu.login.offline.site import mount
from business.baidu.login.page import BaiduHome, BaiduLoginPanel, LoginCase


@pytest.mark.parametrize("fault", ["timeout", "network"])
def test_login_retry(page, request, fault):
    attempt = getattr(request.node, "execution_count", 1)
    mount(page)
    home = BaiduHome(page)
    if fault == "network" and attempt <= 2:
        # 页面路由优先于会话路由，只中止当前页面的本地导航。
        page.route("**/*", lambda route: route.abort("connectionreset"))
    home.open(LoginCase.load().url)
    if fault == "timeout" and attempt == 1:
        home.find("login_entry").evaluate("entry => entry.hidden = true")
        home.click("login_entry", timeout=500)
    else:
        home.open_login()
    BaiduLoginPanel.open_password_mode(page).expect_visible("password")
