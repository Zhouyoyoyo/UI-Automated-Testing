"""记录一次尝试的操作与截图。动作不写入输入值，截图统一遮盖表单。"""

import json
import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from time import perf_counter

from playwright.sync_api import Page

logger = logging.getLogger("ui.actions")


# 重跑分类与脱敏使用同一份故障码，绝不保留原始 URL 或调用参数。
NETWORK_ERROR = re.compile(
    r"\b(?:net::ERR_(?:CONNECTION_(?:CLOSED|RESET|REFUSED|ABORTED|TIMED_OUT)|"
    r"INTERNET_DISCONNECTED|NAME_NOT_RESOLVED|NETWORK_CHANGED|TIMED_OUT)|"
    r"NS_ERROR_(?:UNKNOWN_HOST|CONNECTION_REFUSED|NET_RESET|NET_TIMEOUT))\b"
)

# 防止常见凭据、地址、联系方式和长标识混入普通提示。业务私有文本应显式标敏。
_PRIVATE = re.compile(
    r"@|://|www\.|(?:\d[ .-]?){5}|[a-z0-9._+/=-]{18}|"
    r"token|secret|password|passwd|cookie|bearer|session|api[-_ ]?key|private|"
    r"username|account|姓名|手机号|身份证|住址|邮箱|欢迎|"
    r"(?:账号|帐号|密码|用户|验证码|电话|地址)\s*[：:= ]",
    re.I,
)


def is_public_text(text: str) -> bool:
    """判断短提示是否适合进入日志，拒绝超长、不可打印或含常见隐私模式的文本。

    这里仅按格式做兜底。业务层仍需先替换已知凭据，并对其他私密内容显式标敏。
    """
    # 已脱敏的账号不应被前缀重复拦截，剩余文字仍需完整检查。
    checked = text.replace("账号 [测试账号]", "[测试账号]")
    return len(text) <= 120 and text.isprintable() and not _PRIVATE.search(checked)


def _display(value: object) -> str:
    """为诊断比对生成单行文本。正则显示表达式，列表最多展示五项，空白值明确标为空。"""
    if isinstance(value, re.Pattern):
        return f"/{value.pattern}/"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_display(v) for v in value[:5]) + (", …]" if len(value) > 5 else "]")
    return " ".join(str(value).split()) or "（空）"


def record_comparison(row: dict, expected: object, read: Callable[[], object] | None) -> None:
    """将预期和实际的安全展示值一起写回本次动作，诊断失败时保留原始断言结论。

    read 缺省表示敏感断言，不读取实际值。提供回调时只调用一次，返回 None 表示
    该样本需要隐藏。任一侧不宜公开时，两侧同时保留隐藏占位符。
    """
    # 默认隐藏，只有两侧都能安全展示时才替换占位符。
    row.update(expected="已隐藏", actual="已隐藏")
    if read is None:
        return
    try:
        try:
            actual = read()
        except Exception:
            actual = "快照不可用"
        if actual is None:
            return
        left, right = _display(expected), _display(actual)
        if is_public_text(left) and is_public_text(right):
            row.update(expected=left, actual=right)
    except Exception:
        # 自定义对象的字符串转换也可能失败，不能掩盖原断言。
        return


class ActionLog:
    """为一条测试的一次尝试记录所有用户和窗口上的操作。

    同一管理器下的动作共用序列号。重跑创建新实例，通过 case、worker、attempt
    区分不同执行记录，供控制台、JSONL 附件和汇总报告共用。
    """

    def __init__(self, case: str = "", worker: str = "local", attempt: int = 1):
        """记录用例标识、执行进程与尝试次数，初始化本次尝试独立的有序动作列表。"""
        self.case = case
        self.worker = worker
        self.attempt = attempt
        self.records: list[dict] = []

    @contextmanager
    def action(
        self, driver: str, window: str, owner: str, action: str, target: str = ""
    ) -> Iterator[dict]:
        """为一项操作分配序号并计时，在 with 块内交出可补充比对值的记录。

        参数用于识别会话、窗口、页面和控件，均应使用可公开的别名。退出时写入耗时与状态，
        遇到异常只记录异常类名并原样向上抛出，让调用方和测试框架决定如何处理。
        """
        # 嵌套步骤以开始顺序编号。只读异常类型，避免泄露表单、URL 和请求内容。
        row = dict(
            seq=len(self.records) + 1,
            time=datetime.now().strftime("%H:%M:%S.%f")[:-3],
            driver=driver,
            window=window,
            owner=owner,
            action=action,
            target=target,
            status="passed",
            error="",
        )
        # 在交出控制权前入表。嵌套动作会先结束，但报告中仍能按调用顺序阅读。
        self.records.append(row)
        # 记录开始时刻用本地时间，测量耗时用单调计时器，避免系统时钟调整影响结果。
        start = perf_counter()
        try:
            yield row
        except BaseException as exc:
            row.update(status="failed", error=type(exc).__name__)
            raise
        finally:
            # 先结束计时再输出控制台日志。外层动作时长包含内层调用，统计时不要重复累加。
            row["duration_ms"] = round((perf_counter() - start) * 1000, 2)
            details = ""
            if "expected" in row:
                details = f" · 预期 {row['expected']} · 实际 {row['actual']}"
            logger.log(
                logging.ERROR if row["error"] else logging.INFO,
                "[%s/%s #%s] [%s/%s] %s · %s %s%s · %s %s (%.1f ms)",
                self.worker,
                self.attempt,
                row["seq"],
                driver,
                window,
                owner,
                action,
                target,
                details,
                "失败" if row["error"] else "完成",
                row["error"],
                row["duration_ms"],
            )

    def jsonl(self) -> str:
        """把每项动作与本次尝试的标识合并为单行 JSON，返回可直接写入日志附件的文本。"""
        meta = {"case": self.case, "worker": self.worker, "attempt": self.attempt}
        return "".join(
            json.dumps({**meta, **row}, ensure_ascii=False) + "\n" for row in self.records
        )


def masked_screenshot(
    page: Page, path: str | Path | None = None, *, full_page: bool = False
) -> bytes:
    """为当前窗口的各层文档建立遮罩后截图，返回 PNG 字节，传入 path 时另存到文件。

    遮盖常见输入区和带 data-sensitive 标记的元素。普通页面文字可能仍然可见，
    含个人信息的自定义区域应由页面事先标记。
    """
    # 逐个遍历 frame 建立定位器，主文档的定位规则不会自动穿透 iframe。
    masks = [
        frame.locator(
            "input:not([type=submit]):not([type=button]):not([type=checkbox]), textarea, [contenteditable=true], [data-sensitive]"
        )
        for frame in page.frames
    ]
    return page.screenshot(mask=masks, timeout=5000, path=path, full_page=full_page, type="png")
