import json
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import allure
import pytest

from core.hooks.results import BusinessReport, Results, pytest_runtest_setup
from core.report.render import render_html


def report(when, outcome="passed", nodeid="test_demo", rerun=0, **props):
    return SimpleNamespace(
        when=when,
        nodeid=nodeid,
        outcome=outcome,
        rerun=rerun,
        duration=0.1,
        user_properties=list(props.items()),
        longrepr="private failure details",
    )


def test_interleaved_workers_and_rerun(tmp_path):
    results = Results(tmp_path)
    for event in [
        report("setup"),
        report("call", "rerun", screenshot=r"images\first.png"),
        report("setup", "skipped", nodeid="test_other"),
        report("teardown"),
        report("setup", rerun=1),
        report("call", rerun=1, login_status="success"),
        report("teardown", nodeid="test_other"),
        report("teardown", rerun=1),
    ]:
        results.pytest_runtest_logreport(event)
    data = results.summary()
    assert data["counts"] == {
        "total": 2,
        "passed": 0,
        "failed": 0,
        "flaky": 1,
        "skipped": 1,
    }
    first, second = data["cases"][0]["attempts"]
    assert first["screenshot"] == "images/first.png"
    assert first["screenshots"] == [{"path": "images/first.png"}]
    assert "screenshot" not in results.history["test_demo"][1]
    assert first["status"] == "failed" and first["duration_s"] == 0.3
    assert "screenshot" not in second and second["login_status"] == "success"
    assert second["status"] == "passed"


@pytest.mark.parametrize("failed_phase", ["setup", "call", "teardown"])
def test_failure_at_any_phase(tmp_path, failed_phase):
    results = Results(tmp_path)
    for phase in ("setup", "call", "teardown"):
        if phase != "call" or failed_phase != "setup":
            results.pytest_runtest_logreport(
                report(phase, "failed" if phase == failed_phase else "passed")
            )
    assert results.summary()["counts"]["failed"] == 1


def test_report_whitelists_fields_and_escapes_html(tmp_path):
    results = Results(tmp_path)
    results.pytest_runtest_logreport(
        report(
            "call",
            "failed",
            nodeid="test_demo[<script>]",
            login_status="failed",
            login_message="拒绝 <img>",
            screenshot="../private.png",
            password="private",
        )
    )
    results.pytest_runtest_logreport(
        report("call", nodeid="test_second", screenshot="shots/a b.png")
    )
    results.pytest_sessionfinish()
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    raw = (tmp_path / "summary.json").read_text(encoding="utf-8")
    assert "private" not in raw + html
    assert "<script>" not in html and "拒绝 &lt;img&gt;" in html
    assert 'href="shots/a%20b.png"' in html
    assert json.loads(raw) == results.summary()


def test_rerun_clears_only_attempt_properties():
    item = SimpleNamespace(
        execution_count=2, user_properties=[("screenshot", "old.png"), ("id", "A")]
    )
    pytest_runtest_setup(item)
    assert item.user_properties == [("id", "A")]


def action(seq, **changes):
    return {
        "seq": seq,
        "time": "10:42:02.265",
        "driver": "user_a",
        "window": "main",
        "owner": "LoginForm",
        "action": "点击",
        "target": "submit",
        "status": "passed",
        "duration_ms": 31.1,
        "error": "",
        **changes,
    }


def test_actions_and_screenshots_are_scoped_per_attempt(tmp_path):
    results = Results(tmp_path)
    rows = [action(2, status="failed", error="TimeoutError"), action(1)]
    images = [
        {"driver": "user_a", "window": "main", "path": "screenshots/main.png"},
        {"driver": "user_b", "window": "协议", "path": "screenshots/a b.png"},
    ]
    for event in [
        report("setup", actions=[action(1)], screenshot="screenshots/fallback.png"),
        report(
            "call",
            "rerun",
            actions=rows,
            action_log=r"logs\one.jsonl",
            screenshots=images,
            screenshot="screenshots/fallback.png",
        ),
        report("teardown", actions=rows, screenshots=images),
        report("call", rerun=1, actions=[action(1, driver="user_b")], action_log="logs/two.jsonl"),
    ]:
        results.pytest_runtest_logreport(event)
    results.pytest_sessionfinish()
    data = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    first, second = data["cases"][0]["attempts"]
    assert first["actions"] == [rows[1], rows[0]]
    assert first["screenshots"] == images
    assert second["actions"] == [action(1, driver="user_b")]
    assert "screenshots" not in second
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'href="logs/one.jsonl"' in html and 'href="logs/two.jsonl"' in html
    assert 'href="screenshots/a%20b.png"' in html and "user_b / 协议" in html
    assert 'href="screenshots/main.png"' in html and "fallback.png" not in html
    assert 'class="actions" open' in html and "TimeoutError" in html
    assert html.count("<tbody>") == 2


def test_nested_evidence_whitelist_and_escape(tmp_path):
    results = Results(tmp_path)
    results.pytest_runtest_logreport(
        report(
            "call",
            "failed",
            action_log="logs/../private.jsonl",
            screenshots=[
                {"path": "https://example.invalid/private.png"},
                {"path": "screenshots/s.png", "window": "<svg>", "cookie": "private"},
                None,
            ],
            actions=[
                action(
                    1, target="<script>", status="failed", error="Error: private", payload="private"
                ),
                action(2, status="private"),
                action(3, duration_ms="private"),
                action(4, driver={"private": "private"}),
                None,
            ],
        )
    )
    results.pytest_sessionfinish()
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    raw = (tmp_path / "summary.json").read_text(encoding="utf-8")
    assert "private" not in raw + html
    assert "<script>" not in html and "<svg>" not in html
    assert "&lt;script&gt;" in html and "&lt;svg&gt;" in html
    assert "下载 JSONL" not in html
    assert json.loads(raw) == results.summary()


def test_rerun_resets_action_log():
    item = SimpleNamespace(
        execution_count=2,
        user_properties=[
            ("screenshots", []),
            ("actions", [action(1)]),
            ("action_log", "logs/a.jsonl"),
            ("id", "A"),
        ],
    )
    pytest_runtest_setup(item)
    assert item.user_properties == [("id", "A")]


def test_business_result_is_scoped_to_each_attempt(tmp_path, monkeypatch, caplog):
    attach = Mock()
    monkeypatch.setattr(allure, "attach", attach)
    node = SimpleNamespace(nodeid="test_demo", user_properties=[("case_id", "login-1")])
    # 离线环境可以与演示同名，仍然只应导出通用字段。
    results = Results(tmp_path, runtime={"environment": "baidu-live"})
    with caplog.at_level(logging.INFO):
        BusinessReport(node).result(status="pending", message="等待 <登录>")
    attach.assert_called_once_with("等待 <登录>", "业务结果", allure.attachment_type.TEXT)
    assert "pending" in caplog.text and "等待 <登录>" in caplog.text
    results.pytest_runtest_logreport(report("call", "rerun", **dict(node.user_properties)))

    node.execution_count = 2
    pytest_runtest_setup(node)
    assert node.user_properties == [("case_id", "login-1")]
    BusinessReport(node).result("success", "登录成功", title="登录结果")
    attach.assert_called_with("登录成功", "登录结果", allure.attachment_type.TEXT)
    results.pytest_runtest_logreport(report("call", rerun=1, **dict(node.user_properties)))

    data = results.summary()
    case = data["cases"][0]
    assert case["status"] == "flaky"
    first, last = case["attempts"]
    assert first["business_message"] == "等待 <登录>"
    assert last["business_message"] == "登录成功" and last["business_status"] == "success"
    assert "login_message" not in last and "login_status" not in last
    html = render_html(data)
    assert "环境 baidu-live" in html and "个 worker" not in html
    assert "pending · 等待 &lt;登录&gt;" in html and "success · 登录成功" in html


def test_baidu_export_and_legacy_report_reading(tmp_path):
    results = Results(tmp_path, runtime={"environment": "baidu-live"}, live=True)
    results.pytest_runtest_logreport(
        report(
            "call",
            "failed",
            business_status="failed",
            business_message="已拒绝",
            screenshots=[dict(driver="user", window="main", path="screenshots/1.png")],
        )
    )
    data = results.summary()
    attempt = data["cases"][0]["attempts"][0]
    assert attempt["screenshot"] == "screenshots/1.png"
    assert attempt["login_status"] == "failed" and attempt["login_message"] == "已拒绝"
    internal = results.history["test_demo"][1]
    assert not {"screenshot", "login_message", "login_status"}.intersection(internal)

    # 模拟只存旧字段的历史报告，渲染不应向输入字典回填派生字段。
    del (
        data["runtime"],
        attempt["business_message"],
        attempt["business_status"],
        attempt["screenshots"],
    )
    html = render_html(data)
    assert "已拒绝" in html and html.count('href="screenshots/1.png"') == 1
    assert "screenshots" not in attempt and "business_message" not in attempt


def test_comparison_in_report_and_email(tmp_path):
    results = Results(tmp_path)
    rows = [
        action(1, expected="<登录>", actual="A&B"),
        action(2, expected="private", actual={"raw": "private"}),
        action(3, expected="private", actual="x" * 121),
        action(4, expected="private", actual="unsafe\nvalue"),
    ]
    results.pytest_runtest_logreport(report("call", actions=rows))
    data = results.summary()
    assert "private" not in json.dumps(data)
    for standalone in (True, False):
        html = render_html(data, standalone=standalone)
        assert "预期 &lt;登录&gt;" in html and "实际 A&amp;B" in html
        assert "<登录>" not in html and "private" not in html
