"""同一份本地登录页，两个独立会话，每个会话各有 main 和 second。"""

import pytest

from core.config import ROOT
from core.data import load_dataset
from flow.baidu.login_flow import LoginFlow
from page.baidu.home_page import HomePage
from page.baidu.login_page import LoginPage
from tests.support.login_stub import mix_windows, mount


@pytest.fixture
def inputs():
    """为每个测试加载一份窗口标记，使用不同输入区分未写入、误写入和正确回写。"""
    return load_dataset("windows", directory=ROOT / "testdata" / "baidu", expected=dict)


@pytest.fixture
def four_windows(drivers):
    """返回四个已准备好的面板，顺序为 A 主窗、A 第二窗、B 主窗、B 第二窗。

    A 使用默认会话，B 单独创建 Context。每个用户只装一次离线路由，覆盖同会话的
    两个标签页。所有窗口最终由 drivers 夹具统一回收。
    """
    a, b = drivers.default, drivers.new("B")
    panels = []
    for user in (a, b):
        main = user.window("main")
        mount(main, outcome="success")
        # 创建时不切换活动窗口。面板绑定显式传入的原生 Page，避免依赖前台状态。
        second = user.new_tab("second", activate=False)
        for window in (main, second):
            panels.append(LoginFlow(HomePage(window)).open_form())
    return panels


def test_write_from_a_to_b(four_windows, inputs):
    """从 A 主窗口填写 B 的第二个登录框，再继续操作原窗口。"""
    a_main, a_second, b_main, b_second = four_windows
    a, b = a_main.driver, b_main.driver
    assert a.context is not b.context
    # 先在四个独立表单放入不同值，跨窗写入后可以同时检查目标和其余三处。
    a_main.fill_username(inputs["a_main"])
    a_second.fill_username(inputs["a_second"])
    b_main.fill_username(inputs["b_main"])
    b_second.fill_username(inputs["b_second"])

    # 故意让两个会话当前选中的窗口都与实际操作目标相反。
    a.switch_to("second")
    b.switch_to("main")
    target = a_main.get_page(LoginPage, driver="B", window="second")
    target.fill_username(inputs["from_a"])
    a_main.fill_username(inputs["back_to_a"])

    # 两个页面对象可以指向同一原生窗口。新取得的对象不可改变已有对象或会话的选择。

    assert target is not b_second
    assert target.page is b_second.page is b.window("second")
    assert a_main.get_page(LoginPage).page is a_main.page is a.window("main")
    assert (a.current_name, b.current_name) == ("second", "main")
    assert len(a.windows) == len(b.windows) == 2
    a_main.expect_username(inputs["back_to_a"])
    a_second.expect_username(inputs["a_second"])
    b_main.expect_username(inputs["b_main"])
    b_second.expect_username(inputs["from_a"])
    # 同时验证日志归属。只检查页面最终内容，无法发现日志错误地把动作记到调用者名下。
    writes = [(r["driver"], r["window"]) for r in a.log.records if r["action"] == "填写"]
    assert writes[-2:] == [("B", "second"), ("default", "main")]


def test_different_page_classes(four_windows, inputs):
    """从 A 的登录面板取得 B 的首页，只有 B 的两个窗口共享登录态。"""
    a_main, a_second, _, b_second = four_windows
    a_main.fill_username(inputs["a_main"])
    # 在 B 主窗口重新绑定首页，完整登录只作用于 B。A 主窗口保留先前输入用作对照。
    b_home = a_main.get_page(HomePage, driver="B", window="main")
    result = LoginFlow(b_home).login()
    assert result.succeeded, result.message

    # 刷新前已打开的标签页，验证同会话共享、不同会话隔离。
    b_second.get_page(HomePage).expect_signed_in(refresh=True)
    a_second.get_page(HomePage).expect_signed_out(refresh=True)
    a_main.expect_username(inputs["a_main"])


def test_reject_foreign_locators_and_stale_window(four_windows, inputs):
    """跨窗口混用定位器或复用已关闭窗口的对象时，禁止写入。"""
    a_main, a_second, _, b_second = four_windows
    for other in (a_second, b_second):
        # 一个来自同用户另一窗，另一个来自不同用户。两者都不允许借用定位器。
        with pytest.raises(ValueError, match="定位器属于其他窗口"):
            mix_windows(a_main, other, inputs["blocked"])
        other.expect_username("")

    old = a_main.get_page(LoginPage, driver="B", window="second")
    old.close_window()
    # 特意复用同名标签。旧对象若仅凭名字重新找窗口，会把输入误写入新页面。
    LoginFlow(HomePage(b_second.driver.new_tab("second"))).open_form()
    with pytest.raises(RuntimeError, match="绑定窗口已关闭"):
        old.fill_username(inputs["blocked"])
    a_main.get_page(LoginPage, driver="B", window="second").expect_username("")
