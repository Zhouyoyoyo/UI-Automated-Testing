"""项目入口。普通执行只跑离线测试，真实演示使用独立的单次运行。"""

import pytest

pytest_plugins = ["fixtures.browser", "hooks.results"]


def pytest_addoption(parser):
    group = parser.getgroup("UI 自动化")
    group.addoption("--live", action="store_true", help="只运行一次真实百度登录演示")
    group.addoption(
        "--browser",
        choices=["chromium", "msedge", "chrome", "firefox", "webkit"],
        default="chromium",
        help="浏览器引擎或已安装的品牌浏览器",
    )
    group.addoption("--headed", action="store_true", help="显示浏览器窗口")
    group.addoption("--slowmo", type=int, default=0, help="浏览器操作放慢毫秒数")
    group.addoption("--ui-trace", action="store_true", help="离线调试时保留失败的 Playwright Trace")


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    options = config.option
    if options.slowmo < 0:
        raise pytest.UsageError("--slowmo 不能为负数")
    if options.live:
        if options.numprocesses or options.reruns or options.force_reruns:
            raise pytest.UsageError("百度演示仅允许单次串行执行，请移除并发和重跑选项")
        if options.ui_trace:
            raise pytest.UsageError("为避免记录输入内容，真实登录演示不启用 Trace")
    # 仅主进程在本项目默认目录清理上次的 Allure 结果，避免历史执行混入本次。
    if options.allure_report_dir == "reports/allure-results":
        options.clean_alluredir = not hasattr(config, "workerinput")


def pytest_collection_modifyitems(config, items):
    selected, excluded = [], []
    for item in items:
        is_live = item.get_closest_marker("live") is not None
        (selected if is_live == config.option.live else excluded).append(item)
    if config.option.live and len(selected) > 1:
        raise pytest.UsageError("一次演示只允许选择一条真实登录用例")
    config.hook.pytest_deselected(items=excluded)
    items[:] = selected
