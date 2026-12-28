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
    """对准备展示的短提示做兜底检查，已替换为占位符的账号可保留。"""
    checked = text.replace("账号 [测试账号]", "[测试账号]")
    return len(text) <= 120 and text.isprintable() and not _PRIVATE.search(checked)


def _display(value: object) -> str:
    if isinstance(value, re.Pattern):
        return f"/{value.pattern}/"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_display(v) for v in value[:5]) + (", …]" if len(value) > 5 else "]")
    return " ".join(str(value).split()) or "（空）"


def record_comparison(row: dict, expected: object, read: Callable[[], object] | None) -> None:
    """只读一次诊断快照。敏感断言不读取值，快照异常不覆盖原始结果。"""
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
    def __init__(self, case: str = "", worker: str = "local", attempt: int = 1):
        self.case = case
        self.worker = worker
        self.attempt = attempt
        self.records: list[dict] = []

    @contextmanager
    def action(
        self, driver: str, window: str, owner: str, action: str, target: str = ""
    ) -> Iterator[dict]:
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
        self.records.append(row)
        start = perf_counter()
        try:
            yield row
        except BaseException as exc:
            row.update(status="failed", error=type(exc).__name__)
            raise
        finally:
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
        meta = {"case": self.case, "worker": self.worker, "attempt": self.attempt}
        return "".join(
            json.dumps({**meta, **row}, ensure_ascii=False) + "\n" for row in self.records
        )


def masked_screenshot(
    page: Page, path: str | Path | None = None, *, full_page: bool = False
) -> bytes:
    masks = [
        frame.locator(
            "input:not([type=submit]):not([type=button]):not([type=checkbox]), textarea, [contenteditable=true], [data-sensitive]"
        )
        for frame in page.frames
    ]
    return page.screenshot(mask=masks, timeout=5000, path=path, full_page=full_page, type="png")
