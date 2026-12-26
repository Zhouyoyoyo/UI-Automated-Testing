"""按 nodeid 汇总，保留每次执行的阶段结果和已脱敏的业务信息。"""

import json
import re
from collections import Counter
from datetime import datetime
from html import escape
from math import isfinite
from pathlib import Path, PurePosixPath
from string import Template
from urllib.parse import quote

import pytest

from core.config import FAILURE_CATEGORIES, REPORTS, current_settings, valid_identifier
from hooks.mail import deliver_report, should_send

FIELDS = {"login_status", "login_message", "screenshot", "screenshots", "actions", "action_log"}
ACTION_TEXT = ("time", "driver", "window", "owner", "action", "target")
LABELS = {"passed": "通过", "flaky": "重试通过", "failed": "失败", "skipped": "跳过"}


def pytest_configure(config):
    # xdist 会将各 worker 的 report 发回主进程，由主进程统一落盘。
    if not hasattr(config, "workerinput") and not config.option.collectonly:
        opt = config.option
        # 仅记录生效的非敏感参数，便于复现。不要将整个配置或邮件地址写入报告。
        settings = current_settings()
        runtime = {
            "environment": "baidu-live" if opt.live else settings["environment"],
            "retry": {} if opt.live else settings["retry"],
            "browser": opt.browser,
            "headed": opt.headed,
            "slowmo_ms": opt.slowmo,
            "workers": 0,
            "reruns": opt.force_reruns if opt.force_reruns is not None else opt.reruns or 0,
            "reruns_delay_s": opt.reruns_delay or 0,
            "trace_on_failure": opt.ui_trace,
        }
        config.pluginmanager.register(Results(REPORTS, runtime=runtime, email=settings["email"]))


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    # rerunfailures 复用同一个 item，不让旧截图、旧提示混入下一次执行。
    if getattr(item, "execution_count", 1) > 1:
        item.user_properties[:] = [p for p in item.user_properties if p[0] not in FIELDS]


def _artifact_path(value: str, *, log: bool = False) -> str | None:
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
    seq, elapsed = row.get("seq"), row.get("duration_ms")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        return None
    if not isinstance(elapsed, (int, float)) or not isfinite(elapsed) or elapsed < 0:
        return None
    status = row.get("status")
    if status not in ("passed", "failed"):
        return None
    action = {k: row[k] if isinstance(row.get(k), str) else "" for k in ACTION_TEXT}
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
    if name in ("login_status", "login_message") and isinstance(value, str) and value:
        attempt[name] = value
    elif name in ("screenshot", "action_log"):
        if path := _artifact_path(value, log=name == "action_log"):
            attempt[name] = path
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
            if image not in attempt.setdefault(name, []):
                attempt[name].append(image)


class Results:
    def __init__(self, directory: Path, *, runtime: dict | None = None, email: dict | None = None):
        self.email = email
        self.runtime = runtime
        self.directory = directory
        self.case_ids = {}
        self.history: dict[str, dict[int, dict]] = {}

    def pytest_xdist_setupnodes(self, specs):
        # 记录 xdist 展开 auto 和多进程规格后的实际节点数。
        if self.runtime is not None:
            self.runtime["workers"] = len(specs)

    def pytest_runtest_logreport(self, report):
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
                self.case_ids[report.nodeid] = value
            elif (
                name == "failure_category"
                and report.outcome in ("failed", "rerun")
                and isinstance(value, str)
                and value in FAILURE_CATEGORIES
            ):
                attempt.setdefault("failures", {})[report.when] = value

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
            # 根据实际产生的下一次尝试标记重跑，避免被 CLI 过滤后仍报告“已重跑”。
            for index, attempt in enumerate(attempts):
                if "failures" in attempt:
                    attempt["retried"] = index + 1 < len(attempts)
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
        data = self.summary()
        self.directory.mkdir(parents=True, exist_ok=True)
        (self.directory / "summary.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (self.directory / "index.html").write_text(render_html(data), encoding="utf-8")
        # 只有主进程注册了 Results，所有尝试汇总完毕后才发一封。
        if self.email and should_send(self.email, data):
            deliver_report(self.email, data, render_html(data, standalone=True))


def _actions_html(attempt: dict) -> str:
    actions = attempt.get("actions", [])
    if not actions:
        return ""
    rows = []
    failed = 0
    for action in actions:
        status = action["status"]
        failed += status == "failed"
        error = f"<em>{escape(action['error'])}</em>" if action["error"] else ""
        rows.append(
            f'<tr class="{status}"><td>{action["seq"]}</td><td>{escape(action["time"])}</td>'
            f"<td>{escape(action['driver'])}</td><td>{escape(action['window'])}</td>"
            f"<td>{escape(action['owner'])}</td><td>{escape(action['action'])}</td>"
            f"<td>{escape(action['target']) or '—'}</td><td>{action['duration_ms']:.1f}</td>"
            f"<td>{LABELS[status]}{error}</td></tr>"
        )
    opened = " open" if attempt["status"] == "failed" else ""
    failures = f" · {failed} 次失败" if failed else ""
    return (
        f'<details class="actions"{opened}><summary>动作日志 · {len(actions)} 次{failures}</summary>'
        '<div class="scroll" tabindex="0" role="region" aria-label="动作日志">'
        "<table><thead><tr><th>序号</th><th>时间</th><th>会话</th><th>窗口</th>"
        "<th>页面对象</th><th>操作</th><th>目标</th><th>耗时 (ms)</th><th>状态</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>"
    )


def _attempt_html(attempt: dict, *, standalone: bool) -> str:
    names = {"setup": "准备", "call": "执行", "teardown": "清理"}
    phases = " · ".join(
        f"{names.get(k, k)} {LABELS.get(v, '重试' if v == 'rerun' else v)}"
        for k, v in attempt["phases"].items()
    )
    info = attempt.get("login_message") or attempt.get("login_status", "")
    if errors := attempt.get("failures"):
        kinds = "、".join(f"{names[k]}阶段{FAILURE_CATEGORIES[v]}" for k, v in errors.items())
        decision = "已重跑" if attempt["retried"] else "未重跑"
        info = f"{kinds} · {decision}" + (f"\n{info}" if info else "")
    links = []
    if not standalone and (log := attempt.get("action_log")):
        links.append(f'<a href="{quote(log)}" download>下载 JSONL 日志</a>')
    if not standalone and (images := attempt.get("screenshots")):
        for shot in images:
            label = " / ".join(filter(None, (shot["driver"], shot["window"])))
            links.append(f'<a href="{quote(shot["path"])}">截图 · {escape(label)} ↗</a>')
    elif not standalone and (image := attempt.get("screenshot")):
        links.append(f'<a href="{quote(image)}">查看失败截图 ↗</a>')
    return (
        f"<li>第 {attempt['number']} 次 · {LABELS[attempt['status']]}"
        f" · {attempt['duration_s']:.3f} s <small>{escape(phases)}</small>"
        f'<div class="message">{escape(info)}</div><div class="links">{"".join(links)}</div>'
        f"{_actions_html(attempt)}</li>"
    )


def render_html(data: dict, *, standalone: bool = False) -> str:
    counts = data["counts"]
    cards = "".join(
        f'<div class="{key}">{label}<b>{counts[key]}</b></div>' for key, label in LABELS.items()
    )
    rows = []
    priority = {"failed": 0, "flaky": 1, "skipped": 2, "passed": 3}
    for case in sorted(data["cases"], key=lambda c: priority[c["status"]]):
        status = case["status"]
        expanded = " open" if status in {"failed", "flaky"} else ""
        details = "".join(_attempt_html(a, standalone=standalone) for a in case["attempts"])
        rows.append(
            f'<details{expanded}><summary><span class="{status}">{LABELS[status]}</span> '
            f"{escape(case['nodeid'])}</summary><ul>{details}</ul></details>"
        )
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    runtime = ""
    if cfg := data.get("runtime"):
        workers = f"{cfg['workers']} 个 worker" if cfg["workers"] else "串行"
        runtime = (
            f"环境 {cfg['environment']} · {cfg['browser']} · {'有界面' if cfg['headed'] else '无头'} · "
            f"慢放 {cfg['slowmo_ms']} ms · {workers} · 默认重跑 {cfg['reruns']} 次 · "
            f"间隔 {cfg['reruns_delay_s']} s · 失败 Trace {'开' if cfg['trace_on_failure'] else '关'}"
        )
        if cfg["reruns"] and cfg["retry"]:
            allowed = [
                f"{FAILURE_CATEGORIES[k]} {cfg['reruns'] if n == 'inherit' else min(n, cfg['reruns'])} 次"
                for k, n in cfg["retry"].items()
                if n
            ]
            runtime += " · 允许重跑 " + ("、".join(allowed) or "无")
    return Template(template).substitute(
        runtime=escape(runtime),
        summary_link="" if standalone else '<a href="summary.json">查看 JSON ↗</a>',
        total=counts["total"],
        cards=cards,
        rows="".join(rows),
        generated=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z"),
    )
