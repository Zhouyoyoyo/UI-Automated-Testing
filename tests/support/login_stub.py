"""离线站点只提供测试用 DOM。未列出的请求一律中止。"""

from html import escape
from pathlib import Path
from string import Template

from playwright.sync_api import Page, Route

from flow.baidu.login_flow import LoginCase
from page.baidu.login_page import LoginPage

PASSPORT = "https://passport.baidu.com/v2/"
LOGIN = Template(Path(__file__).with_name("login.html.tmpl").read_text(encoding="utf-8"))
AGREEMENT = """
<input type="checkbox" id="TANGRAM__PSP_42__isAgree" {attrs}>
<label for="TANGRAM__PSP_42__isAgree">阅读并同意用户协议</label>
"""


def mount(
    page: Page,
    layout="dialog",
    agreement="unchecked",
    outcome="rejected",
    *,
    entry=None,
    title="登录",
    fault=None,
):
    """给当前用户的 Context 安装本地请求拦截，并返回随页面提交更新的记录列表。

    layout 控制弹层、独立页或 iframe，agreement 和 outcome 控制协议形态与页面反馈。
    多环境测试可传 entry 和 title，重跑测试可传 fault。每个 Context 只安装一次，
    新建标签会沿用这组路由。未匹配的地址直接中止。
    """
    submissions = []
    # 在导航前注册回调，只保存模拟页提供的布尔标识。返回的是同一列表，便于核对提交次数。
    page.context.expose_function("recordSubmission", lambda result: submissions.append(result))
    controls = {
        "unchecked": AGREEMENT.format(attrs=""),
        "checked": AGREEMENT.format(attrs="checked"),
        "disabled": AGREEMENT.format(attrs="disabled"),
        "label": AGREEMENT.format(attrs="hidden"),
        "hidden": f"<div hidden>{AGREEMENT.format(attrs='')}</div>",
        "absent": "",
    }
    form = LOGIN.substitute(agreement=controls[agreement], outcome=outcome)
    link = '<a class="s-top-login-btn" href="{}">登录</a>'
    if layout == "redirect":
        # 独立页使用真实的页面导航事件，但响应仍由下面的本地路由提供。
        home = f'<div id="u1">{link.format(PASSPORT)}</div>'
    else:
        panel = form if layout == "dialog" else f'<iframe src="{PASSPORT}"></iframe>'
        home = f"""
        <div id="u1">{link.format("#")}</div>
        <div id="panel" hidden>{panel}</div>
        <script>
          // 弹层与 iframe 都要点击入口后才出现，防止测试跳过打开登录面板的步骤。
          document.querySelector('#u1 a').onclick = () => {{
            document.querySelector('#panel').hidden = false;
            return false;
          }};
        </script>
        """
    if fault == "timeout":
        # 模拟入口迟迟不显示，交由真实的 Playwright 点击等待报超时。
        home = home.replace('<a class="s-top-login-btn"', '<a hidden class="s-top-login-btn"')
    documents = {
        entry or LoginCase.load().url: f"<title>{escape(title)}</title>" + home,
        PASSPORT: form,
    }

    def respond(route: Route):
        """按同一路由策略处理主文档与子文档，故障演练优先于正常的本地响应。"""
        if fault == "network":
            # 让浏览器产生真实的网络错误分类，避免测试自己伪造重跑结果。
            route.abort("connectionreset")
        elif (html := documents.get(route.request.url)) is not None:
            route.fulfill(body='<meta charset="utf-8">' + html, content_type="text/html")
        else:
            route.abort()

    page.context.route("**/*", respond)
    return submissions


def mix_windows(target: LoginPage, source: LoginPage, value: str) -> None:
    """故意混用两个窗口的定位器，只在验证隔离保护的反例中注入。"""
    target.fill(source.find("username"), value)
