"""记录一次尝试的操作与截图。动作不写入输入值，截图统一遮盖表单。"""

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from time import perf_counter

from playwright.sync_api import Page

logger = logging.getLogger("ui.actions")


class ActionLog:
    def __init__(self, case: str = "", worker: str = "local", attempt: int = 1):
        self.case = case
        self.worker = worker
        self.attempt = attempt
        self.records: list[dict] = []

    @contextmanager
    def action(
        self, driver: str, window: str, owner: str, action: str, target: str = ""
    ) -> Iterator[None]:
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
            yield
        except BaseException as exc:
            row.update(status="failed", error=type(exc).__name__)
            raise
        finally:
            row["duration_ms"] = round((perf_counter() - start) * 1000, 2)
            logger.log(
                logging.ERROR if row["error"] else logging.INFO,
                "[%s/%s #%s] [%s/%s] %s · %s %s · %s %s (%.1f ms)",
                self.worker,
                self.attempt,
                row["seq"],
                driver,
                window,
                owner,
                action,
                target,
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
        frame.locator("input:not([type=submit]):not([type=button]):not([type=checkbox]), textarea")
        for frame in page.frames
    ]
    return page.screenshot(mask=masks, timeout=5000, path=path, full_page=full_page, type="png")
