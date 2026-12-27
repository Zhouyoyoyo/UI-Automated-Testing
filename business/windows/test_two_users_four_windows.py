"""双用户、四窗口演示。所有表单均在本地创建，运行时无需访问网站。"""

import pytest

from core.base_page import BasePage


class NotePage(BasePage):
    locators = {"note": {"label": "备注"}}


class ReviewPage(BasePage):
    locators = {
        "approve": {"role": "button", "name": "通过"},
        "status": {"role": "status"},
    }

    def approve(self):
        self.click("approve")
        self.expect_text("status", "已通过")


@pytest.fixture
def four_windows(drivers):
    # 复用夹具创建的 default 作为用户 A。两个用户都已有 main 窗口。
    a = drivers.default
    b = drivers.new("B")
    for user in (a, b):
        user.new_tab("detail", activate=False)
        for name, tab in user.windows.items():
            # 四个窗口使用相同的输入框，只有标签页标题和页面标识不同。
            tab.set_content(
                f"<title>{user.name}/{name}</title><h2>{user.name}/{name}</h2>"
                "<label>备注<input></label>"
            )
    return a, b


def test_write_from_a_to_b(four_windows):
    """从 A 主窗口写入 B 详情，再用原对象继续操作 A 主窗口。"""
    a, b = four_windows
    assert a.context is not b.context
    a_main = NotePage(a.window("main"))
    a_detail = a_main.get_page(NotePage, window="detail")
    b_main = a_main.get_page(NotePage, driver="B")
    b_detail = NotePage(b.window("detail"))
    a_main.fill("note", "A 主窗口")
    a_detail.fill("note", "A 详情")
    b_main.fill("note", "B 主窗口")
    b_detail.fill("note", "B 详情")

    # 两个用户当前选中的窗口都与下一步要操作的窗口相反。
    a.switch_to("detail")
    b.switch_to("main")
    target = a_main.get_page(NotePage, driver="B", window="detail")
    target.fill("note", "从 A 写入 B 详情")
    a_main.fill("note", "继续写 A 主窗口")

    # 新对象复用现有标签页，双方的当前选择均保持原样。
    assert target is not b_detail
    assert target.page is b_detail.page is b.window("detail")
    assert a_main.get_page(NotePage).page is a_main.page is a.window("main")
    assert (a.current_name, b.current_name) == ("detail", "main")
    assert len(a.windows) == len(b.windows) == 2
    a_main.expect_value("note", "继续写 A 主窗口")
    a_detail.expect_value("note", "A 详情")
    b_main.expect_value("note", "B 主窗口")
    b_detail.expect_value("note", "从 A 写入 B 详情")

    writes = [
        (r["driver"], r["window"], r["target"]) for r in a.log.records if r["action"] == "填写"
    ]
    assert writes[-2:] == [("B", "detail", "note"), ("default", "main", "note")]


def test_different_page_classes(four_windows):
    """A 用备注页发起申请，B 用不同类型的审批页处理。"""
    a, b = four_windows
    b.window("detail").set_content(
        """<button onclick="document.querySelector('output').textContent='已通过'">通过</button>
        <output role="status">待审批</output>"""
    )
    author = NotePage(a.window("main"))
    author.fill("note", "申请审批")
    reviewer = author.get_page(ReviewPage, driver="B", window="detail")
    reviewer.approve()
    author.expect_value("note", "申请审批")


def test_reject_foreign_locators_and_stale_window(four_windows):
    """同用户跨窗口和跨用户的定位器混用都应被拦截。"""
    a, b = four_windows
    a_main = NotePage(a.window("main"))
    for foreign in (a.window("detail"), b.window("detail")):
        other = NotePage(foreign)
        with pytest.raises(ValueError, match="定位器属于其他窗口"):
            a_main.fill(other.find("note"), "不应写入")
        other.expect_value("note", "")

    # 同名窗口重新创建后，必须显式获取新对象。
    old = a_main.get_page(NotePage, driver="B", window="detail")
    old.close_window()
    b.new_tab("detail").set_content("<label>备注<input></label>")
    with pytest.raises(RuntimeError, match="绑定窗口已关闭"):
        old.fill("note", "旧对象不得写入")
    a_main.get_page(NotePage, driver="B", window="detail").expect_value("note", "")
