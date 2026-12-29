"""按 nodeid 汇总，保留每次执行的阶段结果和已脱敏的业务信息。"""

import json
import logging
import re
from collections import Counter
from math import isfinite
from pathlib import Path, PurePosixPath

import allure
import pytest

from core.config import FAILURE_CATEGORIES, REPORTS, current_settings, valid_identifier
from core.report.mail import deliver_report
from core.report.render import LABELS, LEGACY_TEXT, normalize_attempt, render_html

TEXT_FIELDS = {"business_status", "business_message", *LEGACY_TEXT}
FIELDS = {*TEXT_FIELDS, "screenshot", "screenshots", "actions", "action_log"}
ACTION_TEXT = ("time", "driver", "window", "owner", "action", "target")


class BusinessReport:
    """只接收可公开的业务信息。最终通过或失败由用例断言决定。"""

    def __init__(self, node: pytest.Item):
        """绑定当前测试项，使业务结果随该项的阶段报告传递到汇总器。"""
        self.node = node

    def result(self, status: str, message: str, *, title: str = "业务结果") -> None:
        """将本次业务状态和提示写入节点属性、控制台及 Allure 文本附件。

        调用方要先对 message 脱敏。这里不替用例判定成败，例如测试预期拒绝
        错误密码时，业务状态可以是 rejected，而对应的断言仍然通过。
        """
        if not all(isinstance(v, str) and v.strip() for v in (status, message, title)):
            raise ValueError("业务状态、脱敏提示和附件标题必须为非空字符串")
        self.node.user_properties.extend(
            [("business_status", status), ("business_message", message)]
        )
        logging.info("%s ｜ %s ｜ %s", self.node.nodeid, status, message)
        allure.attach(message, title, allure.attachment_type.TEXT)


@pytest.fixture
def report(request: pytest.FixtureRequest) -> BusinessReport:
    """向声明 report 参数的测试提供当前节点的业务结果记录器。"""
    return BusinessReport(request.node)


@pytest.hookimpl(wrapper=True)
def pytest_sessionstart(session):
    """在主进程注册本轮唯一的汇总器，保存报告需要的实际运行参数。"""
    # 等待 xdist 确定实际节点数。只有主进程负责汇总和投递，收集模式不写报告。
    yield
    config = session.config
    if hasattr(config, "workerinput") or config.option.collectonly:
        return
    settings = current_settings()
    browser = settings.browser
    # 白名单内只有生效的非敏感参数，不写入环境变量、地址和邮件配置。
    runtime = {
        "environment": settings.environment.name,
        "retry": dict(settings.retry),
        "browser": browser.name,
        "headed": browser.headed,
        "slowmo_ms": browser.slowmo_ms,
        **{
            key: settings.execution[key]
            for key in ("workers", "reruns", "reruns_delay_s", "trace_on_failure")
        },
    }
    config.pluginmanager.register(
        Results(REPORTS, runtime=runtime, email=settings.email, live=settings.live)
    )


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """在下一次尝试开始前删除旧证据和业务提示，保留 case_id 等用例级属性。"""
    # rerunfailures 复用同一个 item，不让旧截图、旧提示混入下一次执行。
    if getattr(item, "execution_count", 1) > 1:
        item.user_properties[:] = [p for p in item.user_properties if p[0] not in FIELDS]


def _artifact_path(value: str, *, log: bool = False) -> str | None:
    """把可展示的截图或日志路径转成相对路径，无效路径返回 None。

    将 Windows 分隔符统一为斜杠后，检查绝对路径、上级目录和外部链接。
    日志还必须直接位于 logs 目录并以 .jsonl 结尾。
    """
    if not isinstance(value, str) or not value.isprintable():
        return None
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or ":" in value:
        return None
    if log:
        return (
            path.as_posix()
            if path.parent == PurePosixPath("logs") and path.suffix == ".jsonl"
            else None
        )
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        return path.as_posix()
    return None


def _safe_action(row: dict) -> dict | None:
    """筛选报告允许的动作字段。序号、耗时或状态无效时丢弃整行。

    动作内容应在记录时完成脱敏。这里只接受已知字段和受限的诊断格式，
    不透传额外参数或携带页面数据的原始异常。
    """
    seq, elapsed = row.get("seq"), row.get("duration_ms")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        return None
    if not isinstance(elapsed, (int, float)) or not isfinite(elapsed) or elapsed < 0:
        return None
    status = row.get("status")
    if status not in ("passed", "failed"):
        return None
    action = {k: row[k] if isinstance(row.get(k), str) else "" for k in ACTION_TEXT}
    # 只接收 logger 已做脱敏的一对展示值，旧动作无需补空字段。
    pair = (row.get("expected"), row.get("actual"))
    if all(isinstance(v, str) and len(v) <= 120 and v.isprintable() for v in pair):
        action["expected"], action["actual"] = pair
    # 日志只保留异常类型，避免 Playwright 的调用记录暴露输入值。
    error = row.get("error")
    kind = (
        error
        if isinstance(error, str)
        and re.fullmatch(r"[A-Za-z_]\w*(?:Error|Exception)|Error|Exception", error)
        else ""
    )
    return dict(action, seq=seq, status=status, duration_ms=elapsed, error=kind)


def _collect(attempt: dict, name: str, value):
    """把阶段报告中的一个属性合入当前尝试，按序号去重动作并兼容旧截图字段。"""
    if name in TEXT_FIELDS and isinstance(value, str) and value:
        attempt[name] = value
    elif name == "action_log":
        if path := _artifact_path(value, log=True):
            attempt[name] = path
    elif name == "screenshot":
        # 旧插件只传首张路径。输入时即转换，不在聚合期间维护两份截图。
        if "screenshots" not in attempt and (path := _artifact_path(value)):
            attempt["screenshots"] = [{"path": path}]
    elif name == "actions" and isinstance(value, list):
        # 每个阶段可能再次携带此前的日志快照。按动作序号合并后只保留一份。
        actions = {row["seq"]: row for row in attempt.get("actions", [])}
        for row in value:
            if isinstance(row, dict) and (action := _safe_action(row)):
                actions[action["seq"]] = action
        if actions:
            attempt[name] = [actions[i] for i in sorted(actions)]
    elif name == "screenshots" and isinstance(value, list):
        for row in value:
            if not isinstance(row, dict) or not (path := _artifact_path(row.get("path"))):
                continue
            image = {k: row[k] if isinstance(row.get(k), str) else "" for k in ("driver", "window")}
            image["path"] = path
            images = attempt.setdefault(name, [])
            if images and "driver" not in images[0]:
                images.clear()  # 有完整列表后，丢弃只有路径的旧字段。
            if image not in images:
                images.append(image)


class Results:
    """在主进程接收交错到达的阶段报告，按用例和尝试编号归档。

    history 保留每次尝试的结果和证据。summary 按最终状态统计每个测试项一次，
    本地报告和邮件都从同一份汇总数据生成。
    """

    def __init__(
        self,
        directory: Path,
        *,
        runtime: dict | None = None,
        email: dict | None = None,
        live: bool = False,
    ):
        """初始化本轮统计。runtime 用于报告展示，email 单独保存，仅供最后投递。"""
        self.live = live
        self.email = email
        self.runtime = runtime
        self.directory = directory
        self.case_ids = {}
        self.history: dict[str, dict[int, dict]] = {}

    def pytest_runtest_logreport(self, report):
        """接收一次 setup、call 或 teardown 报告，累计当前尝试的阶段状态与耗时。"""
        # 重跑插件用从零开始的 rerun 标识尝试。展示时从 1 起算，普通用例默认第 1 次。
        number = getattr(report, "rerun", 0) + 1
        attempt = self.history.setdefault(report.nodeid, {}).setdefault(
            number, {"number": number, "phases": {}, "duration_s": 0.0}
        )
        attempt["phases"][report.when] = report.outcome
        attempt["duration_s"] += report.duration
        for name, value in report.user_properties:
            if name in FIELDS:
                _collect(attempt, name, value)
            elif name == "case_id" and valid_identifier(value):
                # 行 ID 在所有尝试之间保持稳定，最终汇总时只写到用例层。
                self.case_ids[report.nodeid] = value
            elif (
                name == "failure_category"
                and report.outcome in ("failed", "rerun")
                and isinstance(value, str)
                and value in FAILURE_CATEGORIES
            ):
                attempt.setdefault("failures", {})[report.when] = value

    def summary(self) -> dict:
        """按稳定顺序生成 counts 和 cases，保留各阶段、失败分类和历次尝试。

        只将出现过失败且最后成功的用例计为 flaky，避免同一条测试既算失败又算通过。
        """
        cases = []
        for nodeid, runs in sorted(self.history.items()):
            attempts = []
            for index, number in enumerate(sorted(runs), start=1):
                run = runs[number]
                # teardown 通过不能覆盖 call 失败，teardown 自身失败也要计入。
                outcomes = set(run["phases"].values())
                if outcomes & {"failed", "rerun"}:
                    status = "failed"
                elif "skipped" in outcomes:
                    status = "skipped"
                else:
                    status = "passed" if run["phases"].get("call") == "passed" else "failed"
                attempt = normalize_attempt(run, live=self.live)
                attempt.update(duration_s=round(run["duration_s"], 4), status=status)
                # 被命令行等条件拦下时没有下一次尝试，不能报告“已重跑”。
                if "failures" in attempt:
                    attempt["retried"] = index < len(runs)
                attempts.append(attempt)
            # 先保留最后一次的结果，再区分一次通过和重跑恢复，避免掩盖最终失败。
            final = attempts[-1]["status"]
            if final == "passed" and any(a["status"] == "failed" for a in attempts[:-1]):
                final = "flaky"
            case = {"nodeid": nodeid, "status": final, "attempts": attempts}
            if nodeid in self.case_ids:
                case["case_id"] = self.case_ids[nodeid]
            cases.append(case)
        counts = Counter(case["status"] for case in cases)
        return {
            "counts": {"total": len(cases), **{k: counts[k] for k in LABELS}},
            "cases": cases,
            **({"runtime": self.runtime} if self.runtime else {}),
        }

    def pytest_sessionfinish(self):
        """全部测试收尾后生成 JSON 和 HTML，再按配置判断本轮是否需要发送邮件。"""
        data = self.summary()
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / "summary.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (self.directory / "index.html").write_text(render_html(data), encoding="utf-8")
        # 只有主进程注册了 Results，所有尝试汇总完毕后才发一封。
        if self.email:
            deliver_report(self.email, data)
