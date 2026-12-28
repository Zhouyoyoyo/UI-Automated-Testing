"""离线站点只提供测试用 DOM。未列出的请求一律中止。"""

from html import escape
from pathlib import Path
from string import Template

from playwright.sync_api import Page, Route

from flow.baidu.login_flow import LoginCase
from page.baidu.login_page import LoginPage

PASSPORT = "https://passport.baidu.com/v2/"
LOGIN = Template(Path(__file__).with_name("login.html").read_text(encoding="utf-8"))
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
    """在当前用户的所有窗口共用一个本地登录站点，每个 Context 只安装一次。"""
    submissions = []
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
        home = f'<div id="u1">{link.format(PASSPORT)}</div>'
    else:
        panel = form if layout == "dialog" else f'<iframe src="{PASSPORT}"></iframe>'
        home = f"""
        <div id="u1">{link.format("#")}</div>
        <div id="panel" hidden>{panel}</div>
        <script>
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
        if fault == "network":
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
