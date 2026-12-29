"""分类只收窄重跑范围。计数、间隔、并发与夹具回收仍由 pytest-rerunfailures 管理。"""

from socket import gaierror

import pytest
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import TimeoutError as BrowserTimeout

from core.config import current_settings
from core.logger import NETWORK_ERROR


def classify(error: BaseException | None) -> str:
    """把阶段异常映射到 retry 配置的分类名，未识别或没有异常对象时归入 other。"""
    # 浏览器超时也属于 Playwright Error，先看具体类型再判断一般浏览器错误。
    if isinstance(error, (BrowserTimeout, TimeoutError)):
        return "timeout"
    if isinstance(error, (ConnectionError, gaierror)):
        return "network"
    # 只识别首行的已知网络故障码，避免调用日志里的页面文本触发误重跑。
    if isinstance(error, BrowserError) and NETWORK_ERROR.search(str(error).partition("\n")[0]):
        return "network"
    if isinstance(error, AssertionError):
        return "assertion"
    if isinstance(error, pytest.fail.Exception):
        return "business"
    return "other"


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_runtest_makereport(item, call):
    """记录失败阶段的异常类别，并在本类重跑额度已经用尽时阻止下一次尝试。

    execution_count 从首次执行的 1 开始。类别额度为 1 时，首次失败可再试一次，
    第二次失败就停止。inherit 将次数限制交给全局配置，不额外增加重跑机会。
    """
    # 内层 wrapper 在重跑插件判断是否再试之前恢复，任何一个失败阶段均可否决重跑。
    report = yield
    if report.failed:
        category = classify(call.excinfo.value if call.excinfo else None)
        report.user_properties.append(("failure_category", category))
        limit = current_settings().retry.get(category, 0)
        attempt = getattr(item, "execution_count", 0)
        if attempt and limit != "inherit" and attempt > limit:
            # 采用公开的 flaky 条件，不修改异常、测试结果或插件内部计数。
            item.add_marker(pytest.mark.flaky(reruns=0, condition=False), append=False)
    return report
