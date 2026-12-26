"""按 nodeid 汇总，保留每次执行的阶段结果和已脱敏的业务信息。"""

import json
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path, PurePosixPath
from string import Template
from urllib.parse import quote

import pytest

FIELDS = {"login_status", "login_message", "screenshot"}
LABELS = {"passed": "通过", "flaky": "重试通过", "failed": "失败", "skipped": "跳过"}


def pytest_configure(config):
    # xdist 会将各 worker 的 report 发回主进程，由主进程统一落盘。
    if not hasattr(config, "workerinput") and not config.option.collectonly:
        config.pluginmanager.register(Results(config.rootpath / "reports"))


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    # rerunfailures 复用同一个 item，不让旧截图、旧提示混入下一次执行。
    if getattr(item, "execution_count", 1) > 1:
        item.user_properties[:] = [p for p in item.user_properties if p[0] not in FIELDS]


def _screenshot_path(value: str) -> str | None:
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or ":" in value:
        return None
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        return path.as_posix()
    return None


class Results:
    def __init__(self, directory: Path):
        self.directory = directory
        self.history: dict[str, dict[int, dict]] = {}

    def pytest_runtest_logreport(self, report):
        number = getattr(report, "rerun", 0) + 1
        attempt = self.history.setdefault(report.nodeid, {}).setdefault(
            number, {"number": number, "phases": {}, "duration_s": 0.0}
        )
        attempt["phases"][report.when] = report.outcome
        attempt["duration_s"] += report.duration
        for name, value in report.user_properties:
            if name in FIELDS and isinstance(value, str):
                safe = _screenshot_path(value) if name == "screenshot" else value
                if safe:
                    attempt[name] = safe

    def summary(self) -> dict:
        cases = []
        for nodeid, runs in sorted(self.history.items()):
            attempts = []
            for _, run in sorted(runs.items()):
                # teardown 通过不能覆盖 call 失败，teardown 自身失败也要计入。
                outcomes = set(run["phases"].values())
                if outcomes & {"failed", "rerun"}:
                    status = "failed"
                elif "skipped" in outcomes:
                    status = "skipped"
                else:
                    status = "passed" if run["phases"].get("call") == "passed" else "failed"
                attempts.append(
                    {**run, "duration_s": round(run["duration_s"], 4), "status": status}
                )
            final = attempts[-1]["status"]
            if final == "passed" and any(a["status"] == "failed" for a in attempts[:-1]):
                final = "flaky"
            cases.append({"nodeid": nodeid, "status": final, "attempts": attempts})
        counts = Counter(case["status"] for case in cases)
        return {
            "counts": {"total": len(cases), **{k: counts[k] for k in LABELS}},
            "cases": cases,
        }

    def pytest_sessionfinish(self):
        data = self.summary()
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / "summary.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (self.directory / "index.html").write_text(render_html(data), encoding="utf-8")


def _attempt_html(attempt: dict) -> str:
    names = {"setup": "准备", "call": "执行", "teardown": "清理"}
    phases = " · ".join(
        f"{names.get(k, k)} {LABELS.get(v, '重试' if v == 'rerun' else v)}"
        for k, v in attempt["phases"].items()
    )
    info = attempt.get("login_message") or attempt.get("login_status", "")
    link = ""
    if image := attempt.get("screenshot"):
        link = f'<a href="{quote(image)}">查看失败截图 ↗</a>'
    return (
        f"<li>第 {attempt['number']} 次 · {LABELS[attempt['status']]}"
        f" · {attempt['duration_s']:.3f} s <small>{escape(phases)}</small>"
        f"<div>{escape(info)}</div>{link}</li>"
    )


def render_html(data: dict) -> str:
    counts = data["counts"]
    cards = "".join(
        f'<div class="{key}">{label}<b>{counts[key]}</b></div>' for key, label in LABELS.items()
    )
    rows = []
    priority = {"failed": 0, "flaky": 1, "skipped": 2, "passed": 3}
    for case in sorted(data["cases"], key=lambda c: priority[c["status"]]):
        status = case["status"]
        expanded = " open" if status in {"failed", "flaky"} else ""
        details = "".join(_attempt_html(a) for a in case["attempts"])
        rows.append(
            f'<details{expanded}><summary><span class="{status}">{LABELS[status]}</span> '
            f"{escape(case['nodeid'])}</summary><ul>{details}</ul></details>"
        )
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    return Template(template).substitute(
        total=counts["total"],
        cards=cards,
        rows="".join(rows),
        generated=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z"),
    )
