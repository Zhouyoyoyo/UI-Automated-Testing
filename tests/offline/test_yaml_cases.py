"""一个测试函数覆盖正常输入、首尾空格和纯空格。新增场景只需在 YAML 中追加一项。"""

import pytest


@pytest.mark.cases("notes")
def test_save_note(ui, case):
    ui.page.set_content("""
        <label>备注<input></label>
        <button onclick="const note = document.querySelector('input').value.trim();
            document.querySelector('output').textContent =
                note ? '已保存「' + note + '」' : '备注不能为空'">保存</button>
        <output role="status"></output>
    """)
    ui.fill(ui.page.get_by_label("备注"), case["note"])
    ui.click(ui.page.get_by_role("button", name="保存"))
    ui.expect_text(ui.page.get_by_role("status"), case["expected"])
