"""项目入口。命令行覆盖 YAML，真实演示始终单次串行。"""

from math import isfinite

import pytest

from core.config import (
    BROWSERS,
    SETTINGS,
    current_settings,
    load_settings,
    resolve_browser,
)
from core.report.mail import validate_email

# 在项目根目录注册一次。各插件按 Pytest 生命周期协作，业务测试只声明所需夹具。
pytest_plugins = [
    "core.hooks.browser",
    "core.hooks.cases",
    "core.hooks.retry",
    "core.hooks.results",
]


def pytest_addoption(parser):
    """注册项目运行选项。并发与重跑参数使用各自插件已经提供的命令行入口。"""
    group = parser.getgroup("UI 自动化")
    group.addoption("--ui-config", help="用指定 YAML 覆盖项目配置，替代 config.local.yaml")
    group.addoption("--env", help="选择 config.yaml 中定义的业务环境")
    group.addoption("--live", action="store_true", help="只运行一次真实百度登录演示")
    group.addoption("--browser", choices=BROWSERS, help="浏览器引擎或已安装的品牌浏览器")
    # --headed 和 --headless 写入同一字段。None 表示用户未指定，稍后读取 YAML。
    group.addoption("--headed", action="store_true", default=None, help="显示浏览器窗口")
    group.addoption(
        "--headless", action="store_false", dest="headed", default=None, help="无头运行"
    )
    group.addoption("--slowmo", type=int, help="浏览器操作放慢毫秒数")
    group.addoption("--ui-trace", action="store_true", default=None, help="保留离线失败 Trace")
    group.addoption("--no-ui-trace", action="store_false", dest="ui_trace", default=None)
    group.addoption("--no-email", action="store_true", help="本次不发送报告邮件")


def _runtime_settings(config):
    """确定本轮的有效配置，同时把插件需要的选项写回 config.option。

    先用命令行显式值覆盖 YAML，再检查执行模式。真实演示禁用重跑、并发
    和 Trace，避免重复提交或保存输入。非法组合在启动浏览器前抛出 UsageError。
    """
    # xdist 计算进程数之前填入 YAML 默认值。显式 0、False 也必须覆盖默认值。
    opt = config.option
    settings = load_settings(opt.ui_config, env=opt.env)
    if opt.no_email:
        settings.email["enabled"] = False
    validate_email(settings.email)
    browser, execution = settings.browser, settings.execution
    opt.browser = browser["name"] = resolve_browser(opt.browser or browser.name)
    opt.headed = browser["headed"] = browser.headed if opt.headed is None else opt.headed
    opt.slowmo = browser["slowmo_ms"] = browser.slowmo_ms if opt.slowmo is None else opt.slowmo
    if opt.ui_trace is None:
        opt.ui_trace = not opt.live and execution.trace_on_failure
    worker = getattr(config, "workerinput", None)
    if not opt.live:
        # worker 由主进程调度。已有显式并发参数或只收集测试时，不再从 YAML 建节点。
        if worker is None and not opt.collectonly and opt.numprocesses is None and not opt.tx:
            opt.numprocesses = execution.workers or None
        if opt.reruns is None:
            opt.reruns = execution.reruns or None
        if opt.reruns_delay is None:
            opt.reruns_delay = execution.reruns_delay_s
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
        # 切换到基址和变量均为空的专用环境，清除分类重跑规则，让报告反映真实模式。
        opt.force_reruns = opt.reruns_delay = 0
        settings.update(live=True, environment="baidu-live")
        settings["environments"]["baidu-live"] = {"base_url": None, "variables": {}}
        settings.retry.clear()
    # 报告和夹具都读取更新后的配置，避免报告显示的并发数或重跑次数仍是原始默认值。
    execution.update(
        workers=worker["workercount"] if worker else opt.numprocesses or 0,
        reruns=opt.force_reruns if opt.force_reruns is not None else opt.reruns or 0,
        reruns_delay_s=opt.reruns_delay or 0,
        trace_on_failure=opt.ui_trace,
    )
    return settings


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_cmdline_main(config):
    """在其他运行钩子之前绑定配置，执行结束或中途退出时恢复之前的上下文。"""
    try:
        settings = _runtime_settings(config)
    except ValueError as exc:
        raise pytest.UsageError(str(exc)) from None
    # 同一进程可多次调用 pytest.main，不能把前一次的配置带到下一次运行。
    token = SETTINGS.set(settings)
    try:
        return (yield)
    finally:
        SETTINGS.reset(token)


def pytest_xdist_setupnodes(specs):
    """将 xdist 最终确定的工作进程数同步到主进程的报告配置。"""
    # auto、--maxprocesses 与 --tx 展开后，主进程也使用实际节点数。
    current_settings().execution["workers"] = len(specs)


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    """设置 Allure 默认输出目录的清理策略，保留用户自定义目录的原设置。"""
    # 仅主进程在本项目默认目录清理上次的 Allure 结果，避免历史执行混入本次。
    if config.option.allure_report_dir == "reports/allure-results":
        config.option.clean_alluredir = not hasattr(config, "workerinput")


def pytest_collection_modifyitems(config, items):
    """按 live 标记筛选待执行的测试，禁止一次真实演示选中多条测试项。"""
    selected, excluded = [], []
    for item in items:
        is_live = item.get_closest_marker("live") is not None
        (selected if is_live == config.option.live else excluded).append(item)
    if config.option.live and len(selected) > 1:
        raise pytest.UsageError("一次演示只允许选择一条真实登录用例")
    # 先通知其他插件哪些测试被排除，再原地替换列表，供后续钩子和调度器继续使用。
    config.hook.pytest_deselected(items=excluded)
    items[:] = selected
