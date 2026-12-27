"""显式执行 python -m pytest business/retry/retry_demo.py --ui-config=business/retry/retry.yaml。

故意注入临时故障，便于在报告中查看每次尝试。日常回归不收集这个文件。
"""


def test_delayed_save(ui, request):
    """首次按钮不可用导致真实 Playwright 超时，重跑时模拟页面已恢复。"""
    disabled = "disabled" if getattr(request.node, "execution_count", 1) == 1 else ""
    ui.page.set_content(f"""<button {disabled} onclick="this.textContent='已保存'">保存</button>""")
    button = ui.page.get_by_role("button")
    ui.click(button, timeout=500 if disabled else None)
    ui.expect_text(button, "已保存")


def test_service_recovery(ui, request):
    """前两次模拟连接重置，第三次恢复。整个过程不访问远程服务。"""
    if getattr(request.node, "execution_count", 1) <= 2:
        raise ConnectionResetError("模拟连接中断")
    ui.page.set_content('<output role="status">服务已恢复</output>')
    ui.expect_text(ui.page.get_by_role("status"), "服务已恢复")
