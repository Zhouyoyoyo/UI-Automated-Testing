"""同一份本地登录页，两个独立会话，每个会话各有 main 和 second。"""

import pytest

from business.baidu.login.offline.site import mount, open_panel
from business.baidu.login.page import BaiduHome, BaiduLoginPanel, login


@pytest.fixture
def four_windows(drivers):
    a, b = drivers.default, drivers.new("B")
    for user in (a, b):
        # 先拦截整个会话的请求，再打开任何登录页面。
        mount(user.window("main"), outcome="success")
        user.new_tab("second", activate=False)
    return a, b


def test_write_from_a_to_b(four_windows):
    """从 A 主窗口填写 B 的第二个登录框，再继续操作原窗口。"""
    a, b = four_windows
    assert a.context is not b.context
    a_main = open_panel(a.window("main"))
    a_second = open_panel(a.window("second"))
    b_main = open_panel(b.window("main"))
    b_second = open_panel(b.window("second"))
    a_main.fill("username", "a-main")
    a_second.fill("username", "a-second")
    b_main.fill("username", "b-main")
    b_second.fill("username", "b-second")

    # 故意让两个会话当前选中的窗口都与实际操作目标相反。
    a.switch_to("second")
    b.switch_to("main")
    target = a_main.get_page(BaiduLoginPanel, driver="B", window="second")
    target.fill("username", "from-a")
    a_main.fill("username", "back-to-a")

    assert target is not b_second
    assert target.page is b_second.page is b.window("second")
    assert a_main.get_page(BaiduLoginPanel).page is a_main.page is a.window("main")
    assert (a.current_name, b.current_name) == ("second", "main")
    assert len(a.windows) == len(b.windows) == 2
    a_main.expect_value("username", "back-to-a")
    a_second.expect_value("username", "a-second")
    b_main.expect_value("username", "b-main")
    b_second.expect_value("username", "from-a")
    writes = [
        (r["driver"], r["window"], r["target"]) for r in a.log.records if r["action"] == "填写"
    ]
    assert writes[-2:] == [("B", "second", "username"), ("default", "main", "username")]


def test_different_page_classes(four_windows):
    """从 A 的登录面板取得 B 的首页，只有 B 的两个窗口共享登录态。"""
    a, b = four_windows
    a_main = open_panel(a.window("main"))
    a_second = open_panel(a.window("second"))
    b_second = open_panel(b.window("second"))
    a_main.fill("username", "a-main")
    b_home = a_main.get_page(BaiduHome, driver="B", window="main")
    result = login(b_home, timeout_ms=2500)
    assert result.succeeded, result.message

    # 刷新前已打开的标签页，验证同会话共享、不同会话隔离。
    b_second.reload()
    assert b_second.get_page(BaiduHome).signed_in()
    a_second.reload()
    a_second.expect_visible("login_entry")
    a_second.expect_hidden("user_menu")
    a_main.expect_value("username", "a-main")


def test_reject_foreign_locators_and_stale_window(four_windows):
    """跨窗口混用定位器或复用已关闭窗口的对象时，禁止写入。"""
    a, b = four_windows
    a_main = open_panel(a.window("main"))
    for foreign in (a.window("second"), b.window("second")):
        other = open_panel(foreign)
        with pytest.raises(ValueError, match="定位器属于其他窗口"):
            a_main.fill(other.find("username"), "blocked")
        other.expect_value("username", "")

    old = a_main.get_page(BaiduLoginPanel, driver="B", window="second")
    old.close_window()
    open_panel(b.new_tab("second"))
    with pytest.raises(RuntimeError, match="绑定窗口已关闭"):
        old.fill("username", "blocked")
    a_main.get_page(BaiduLoginPanel, driver="B", window="second").expect_value("username", "")
