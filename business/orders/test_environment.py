"""切换 --env，两个用户始终在同一个环境审批同一笔模拟订单。"""

from html import escape

from core.base_page import BasePage


def test_order_approval(ui, drivers, env, report):
    status = "待审批"
    title = f"{env.name} · {env.variables.get('shop', '示例店铺')} 订单 42"

    # 两个 Context 的请求全部在本地响应，即使配置了真实地址也不访问外部网站。
    def respond(route):
        nonlocal status
        if route.request.method == "POST":
            status = "已通过"
        route.fulfill(
            content_type="text/html; charset=utf-8",
            body=f"<title>{escape(title)}</title><output>{status}</output>"
            '<form method="post"><button>通过</button></form>',
        )

    reviewer = BasePage(drivers.new("reviewer"))
    for user in (ui, reviewer):
        user.page.context.route("**/*", respond)
        user.goto("orders/42")
        user.expect_url(env.base_url + "orders/42")
        user.expect_title(title)
        user.expect_text(user.page.get_by_role("status"), "待审批")

    reviewer.click(reviewer.page.get_by_role("button", name="通过"))
    reviewer.expect_text(reviewer.page.get_by_role("status"), "已通过")
    ui.reload()
    ui.expect_text(ui.page.get_by_role("status"), "已通过")
    report.result(status="approved", message="订单 42 审批通过")
