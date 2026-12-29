"""统一报告字段，渲染本地或独立邮件视图。"""

from datetime import datetime
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import quote

from core.config import FAILURE_CATEGORIES

LABELS = {"passed": "通过", "flaky": "重试通过", "failed": "失败", "skipped": "跳过"}

LEGACY_TEXT = {"login_status": "business_status", "login_message": "business_message"}


def normalize_attempt(attempt: dict, *, live: bool = False) -> dict:
    """导出汇总或重读历史 JSON 时统一字段，保持原始记录不变。"""
    result = attempt.copy()
    # 读取旧报告时优先保留已有的通用字段。真实模式额外补回旧名称，供既有工具使用。
    for old, key in LEGACY_TEXT.items():
        if old in attempt:
            result.setdefault(key, attempt[old])
        if live and key in result:
            result[old] = result[key]
    # 新数据可按会话和窗口保存多张图，旧接口只展示列表中的第一张。
    if images := result.get("screenshots"):
        result["screenshot"] = images[0]["path"]
    elif path := result.get("screenshot"):
        result["screenshots"] = [{"path": path}]
    return result


def _actions_html(attempt: dict) -> str:
    """渲染一次尝试的动作表。失败尝试默认展开，无动作时不显示空表。"""
    actions = attempt.get("actions", [])
    if not actions:
        return ""
    rows = []
    failed = 0
    for action in actions:
        status = action["status"]
        failed += status == "failed"
        error = f"<em>{escape(action['error'])}</em>" if action["error"] else ""
        target = escape(action["target"]) or "—"
        # 只展示日志中已有的一对比对值。页面文本可能含 HTML 标记，插入前逐项转义。
        if "expected" in action and "actual" in action:
            target += (
                f'<div class="comparison">预期 {escape(action["expected"])}'
                f"<br>实际 {escape(action['actual'])}</div>"
            )
        rows.append(
            f'<tr class="{status}"><td>{action["seq"]}</td><td>{escape(action["time"])}</td>'
            f"<td>{escape(action['driver'])}</td><td>{escape(action['window'])}</td>"
            f"<td>{escape(action['owner'])}</td><td>{escape(action['action'])}</td>"
            f"<td>{target}</td><td>{action['duration_ms']:.1f}</td>"
            f"<td>{LABELS[status]}{error}</td></tr>"
        )
    opened = " open" if attempt["status"] == "failed" else ""
    failures = f" · {failed} 次失败" if failed else ""
    return (
        f'<details class="actions"{opened}><summary>动作日志 · {len(actions)} 次{failures}</summary>'
        '<div class="scroll" tabindex="0" role="region" aria-label="动作日志">'
        "<table><thead><tr><th>序号</th><th>时间</th><th>会话</th><th>窗口</th>"
        "<th>页面对象</th><th>操作</th><th>目标与校验</th><th>耗时 (ms)</th><th>状态</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>"
    )


def _attempt_html(attempt: dict, *, standalone: bool) -> str:
    """组合当前尝试的阶段结果、业务提示、故障类别与动作日志。

    standalone 用于邮件附件。邮件端无法访问执行机本地证据，因此仅本地版
    链接到同一份报告目录下的截图和 JSONL。
    """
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
        # 重跑结论由汇总器根据后续记录确定，不能仅凭异常类别推断是否实际重跑。
        kinds = "、".join(f"{names[k]}阶段{FAILURE_CATEGORIES[v]}" for k, v in errors.items())
        decision = "已重跑" if attempt["retried"] else "未重跑"
        info = f"{kinds} · {decision}" + (f"\n{info}" if info else "")
    links = []
    if not standalone:
        if log := attempt.get("action_log"):
            links.append(f'<a href="{quote(log)}" download>下载 JSONL 日志</a>')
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
        # 分类规则只能收紧总额度，展示实际允许的次数并排除禁用的分类。
        allowed = [
            f"{FAILURE_CATEGORIES[k]} {cfg['reruns'] if n == 'inherit' else min(n, cfg['reruns'])} 次"
            for k, n in cfg["retry"].items()
            if n and k in FAILURE_CATEGORIES
        ]
        parts.append("允许重跑 " + ("、".join(allowed) or "无"))
    return " · ".join(parts)


def render_html(data: dict, *, standalone: bool = False) -> str:
    """将 Results.summary 的输出渲染为完整 HTML 文本，文件写入由调用方完成。

    默认在本地报告中显示 JSON 与证据链接。standalone 为真时生成邮件附件版，
    仍保留统计卡片、运行参数和每次尝试的细节。
    """
    counts = data["counts"]
    cards = "".join(
        f'<div class="{key}">{label}<b>{counts[key]}</b></div>' for key, label in LABELS.items()
    )
    rows = []
    # 优先展开最终失败和重跑恢复的用例，便于从报告首页直接定位异常。
    priority = {"failed": 0, "flaky": 1, "skipped": 2, "passed": 3}
    for case in sorted(data["cases"], key=lambda c: priority[c["status"]]):
        status = case["status"]
        expanded = " open" if status in {"failed", "flaky"} else ""
        details = "".join(_attempt_html(a, standalone=standalone) for a in case["attempts"])
        rows.append(
            f'<details{expanded}><summary><span class="{status}">{LABELS[status]}</span> '
            f"{escape(case['nodeid'])}</summary><ul>{details}</ul></details>"
        )
    # 模板和渲染器放在一起，按模块文件定位，避免 IDE 和命令行的工作目录差异。
    template = Path(__file__).with_name("report.html.tmpl").read_text(encoding="utf-8")
    return Template(template).substitute(
        runtime=escape(_runtime_text(data.get("runtime") or {})),
        summary_link="" if standalone else '<a href="summary.json">查看 JSON ↗</a>',
        total=counts["total"],
        cards=cards,
        rows="".join(rows),
        generated=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z"),
    )
