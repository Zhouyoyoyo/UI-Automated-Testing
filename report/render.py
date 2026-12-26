"""由汇总数据渲染本地报告或无需本地附件的邮件视图。"""

from datetime import datetime
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import quote

from core.config import FAILURE_CATEGORIES
from report.compat import normalize_attempt

LABELS = {"passed": "通过", "flaky": "重试通过", "failed": "失败", "skipped": "跳过"}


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
    attempt = normalize_attempt(attempt)
    names = {"setup": "准备", "call": "执行", "teardown": "清理"}
    phases = " · ".join(
        f"{names.get(k, k)} {LABELS.get(v, '重试' if v == 'rerun' else v)}"
        for k, v in attempt["phases"].items()
    )
    info = " · ".join(
        str(attempt[k]) for k in ("business_status", "business_message") if attempt.get(k)
    )
    if errors := attempt.get("failures"):
        kinds = "、".join(f"{names[k]}阶段{FAILURE_CATEGORIES[v]}" for k, v in errors.items())
        decision = "已重跑" if attempt["retried"] else "未重跑"
        info = f"{kinds} · {decision}" + (f"\n{info}" if info else "")
    links = []
    if not standalone and (log := attempt.get("action_log")):
        links.append(f'<a href="{quote(log)}" download>下载 JSONL 日志</a>')
    if not standalone:
        for shot in attempt.get("screenshots", []):
            label = " / ".join(filter(None, (shot.get("driver"), shot.get("window"))))
            text = f"截图 · {label}" if label else "查看失败截图"
            links.append(f'<a href="{quote(shot["path"])}">{escape(text)} ↗</a>')
    return (
        f"<li>第 {attempt['number']} 次 · {LABELS[attempt['status']]}"
        f" · {attempt['duration_s']:.3f} s <small>{escape(phases)}</small>"
        f'<div class="message">{escape(info)}</div><div class="links">{"".join(links)}</div>'
        f"{_actions_html(attempt)}</li>"
    )


def _runtime_text(cfg: dict) -> str:
    """旧报告可能只记录部分参数，缺失项不补猜测值。"""
    parts = []
    if "environment" in cfg:
        parts.append(f"环境 {cfg['environment']}")
    if "browser" in cfg:
        parts.append(cfg["browser"])
    if "headed" in cfg:
        parts.append("有界面" if cfg["headed"] else "无头")
    if "slowmo_ms" in cfg:
        parts.append(f"慢放 {cfg['slowmo_ms']} ms")
    if "workers" in cfg:
        parts.append(f"{cfg['workers']} 个 worker" if cfg["workers"] else "串行")
    if "reruns" in cfg:
        parts.append(f"默认重跑 {cfg['reruns']} 次")
    if "reruns_delay_s" in cfg:
        parts.append(f"间隔 {cfg['reruns_delay_s']} s")
    if "trace_on_failure" in cfg:
        parts.append(f"失败 Trace {'开' if cfg['trace_on_failure'] else '关'}")
    if cfg.get("reruns") and cfg.get("retry"):
        allowed = [
            f"{FAILURE_CATEGORIES[k]} {cfg['reruns'] if n == 'inherit' else min(n, cfg['reruns'])} 次"
            for k, n in cfg["retry"].items()
            if n and k in FAILURE_CATEGORIES
        ]
        parts.append("允许重跑 " + ("、".join(allowed) or "无"))
    return " · ".join(parts)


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
    return Template(template).substitute(
        runtime=escape(_runtime_text(data.get("runtime") or {})),
        summary_link="" if standalone else '<a href="summary.json">查看 JSON ↗</a>',
        total=counts["total"],
        cards=cards,
        rows="".join(rows),
        generated=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z"),
    )
