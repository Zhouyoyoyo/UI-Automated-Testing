"""分类只收窄重跑范围。计数、间隔、并发与夹具回收仍由 pytest-rerunfailures 管理。"""

import re
from socket import gaierror

import pytest
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import TimeoutError as BrowserTimeout

from core.config import current_settings

_NETWORK = re.compile(
    r"\b(?:net::ERR_(?:CONNECTION_(?:CLOSED|RESET|REFUSED|ABORTED|TIMED_OUT)|"
    r"INTERNET_DISCONNECTED|NAME_NOT_RESOLVED|NETWORK_CHANGED|TIMED_OUT)|"
    r"NS_ERROR_(?:UNKNOWN_HOST|CONNECTION_REFUSED|NET_RESET|NET_TIMEOUT))\b"
)


def classify(error: BaseException | None) -> str:
    if isinstance(error, (BrowserTimeout, TimeoutError)):
        return "timeout"
    if isinstance(error, (ConnectionError, gaierror)):
        return "network"
    if isinstance(error, BrowserError) and _NETWORK.search(str(error).partition("\n")[0]):
        return "network"
    if isinstance(error, AssertionError):
        return "assertion"
    if isinstance(error, pytest.fail.Exception):
        return "business"
    return "other"


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_runtest_makereport(item, call):
    # 内层 wrapper 在重跑插件判断是否再试之前恢复，任何一个失败阶段均可否决重跑。
    report = yield
    if report.failed:
        category = classify(call.excinfo.value if call.excinfo else None)
        report.user_properties.append(("failure_category", category))
        limit = current_settings()["retry"][category]
        attempt = getattr(item, "execution_count", 0)
        if attempt and limit != "inherit" and attempt > limit and not item.config.option.live:
            # 采用公开的 flaky 条件，不修改异常、测试结果或插件内部计数。
            item.add_marker(pytest.mark.flaky(reruns=0, condition=False), append=False)
    return report
