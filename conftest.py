"""项目入口。命令行覆盖 YAML，真实演示始终单次串行。"""

from math import isfinite

import pytest

from core.config import BROWSERS, SETTINGS, current_environment, load_settings, resolve_browser
from hooks.mail import validate_email

pytest_plugins = ["fixtures.browser", "hooks.cases", "hooks.retry", "hooks.results"]


@pytest.fixture
def env():
    """获取当前环境的名称、入口地址和独立的业务变量副本。"""
    return current_environment()


def pytest_addoption(parser):
    group = parser.getgroup("UI 自动化")
    group.addoption("--ui-config", help="用指定 YAML 覆盖项目配置，替代 config.local.yaml")
    group.addoption("--env", help="选择 config.yaml 中定义的业务环境")
    group.addoption("--live", action="store_true", help="只运行一次真实百度登录演示")
    group.addoption("--browser", choices=BROWSERS, help="浏览器引擎或已安装的品牌浏览器")
    group.addoption("--headed", action="store_true", default=None, help="显示浏览器窗口")
    group.addoption(
        "--headless", action="store_false", dest="headed", default=None, help="无头运行"
    )
    group.addoption("--slowmo", type=int, help="浏览器操作放慢毫秒数")
    group.addoption("--ui-trace", action="store_true", default=None, help="保留离线失败 Trace")
    group.addoption("--no-ui-trace", action="store_false", dest="ui_trace", default=None)
    group.addoption("--no-email", action="store_true", help="本次不发送报告邮件")


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_cmdline_main(config):
    # xdist 在 pytest_configure 之前就根据 -n 计算进程数，必须先填入默认值。
    opt = config.option
    try:
        settings = load_settings(opt.ui_config, env=opt.env)
        if opt.no_email:
            settings["email"]["enabled"] = False
        validate_email(settings["email"])
    except ValueError as exc:
        raise pytest.UsageError(str(exc)) from None
    browser, execution = settings["browser"], settings["execution"]
    opt.browser = resolve_browser(opt.browser or browser["name"])
    if opt.headed is None:
        opt.headed = browser["headed"]
    if opt.slowmo is None:
        opt.slowmo = browser["slowmo_ms"]
    if opt.ui_trace is None:
        opt.ui_trace = not opt.live and execution["trace_on_failure"]
    if not opt.live:
        # 子进程也需要重跑和浏览器参数，但只有主进程决定是否创建 worker。
        if (
            not hasattr(config, "workerinput")
            and not opt.collectonly
            and opt.numprocesses is None
            and not opt.tx
        ):
            opt.numprocesses = execution["workers"] or None
        if opt.reruns is None:
            opt.reruns = execution["reruns"] or None
        if opt.reruns_delay is None:
            opt.reruns_delay = execution["reruns_delay_s"]
    if opt.slowmo < 0:
        raise pytest.UsageError("--slowmo 不能为负数")
    if isinstance(opt.numprocesses, int) and opt.numprocesses < 0:
        raise pytest.UsageError("-n 不能为负数")
    if (opt.reruns or 0) < 0 or (opt.force_reruns or 0) < 0:
        raise pytest.UsageError("重跑次数不能为负数")
    if opt.reruns_delay is not None and (opt.reruns_delay < 0 or not isfinite(opt.reruns_delay)):
        raise pytest.UsageError("--reruns-delay 应为非负有限秒数")
    if opt.live:
        if opt.numprocesses or opt.tx or opt.reruns or opt.force_reruns:
            raise pytest.UsageError("百度演示仅允许单次串行执行，请移除并发和重跑选项")
        if opt.ui_trace:
            raise pytest.UsageError("为避免记录输入内容，真实登录演示不启用 Trace")
        opt.force_reruns = 0
    token = SETTINGS.set(settings)
    try:
        return (yield)
    finally:
        SETTINGS.reset(token)


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # 仅主进程在本项目默认目录清理上次的 Allure 结果，避免历史执行混入本次。
    if config.option.allure_report_dir == "reports/allure-results":
        config.option.clean_alluredir = not hasattr(config, "workerinput")


def pytest_collection_modifyitems(config, items):
    selected, excluded = [], []
    for item in items:
        is_live = item.get_closest_marker("live") is not None
        (selected if is_live == config.option.live else excluded).append(item)
    if config.option.live and len(selected) > 1:
        raise pytest.UsageError("一次演示只允许选择一条真实登录用例")
    config.hook.pytest_deselected(items=excluded)
    items[:] = selected
