import json
from types import SimpleNamespace

import pytest

from hooks.results import Results, pytest_runtest_setup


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
