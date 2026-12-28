"""在临时项目中走完整 Pytest 插件链。只运行本地小用例，禁用真实 SMTP。"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def run_suite(tmp_path):
    for name in ("config.yaml", "pyproject.toml", "conftest.py"):
        shutil.copyfile(ROOT / name, tmp_path / name)
    for name in ("core", "hooks", "report"):
        shutil.copytree(ROOT / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))

    # 主进程和所有 worker 都替换 SMTP。若 worker 重复投递也会留下记录。
    with (tmp_path / "conftest.py").open("a", encoding="utf-8") as file:
        file.write("""
import json
import os
import smtplib
from unittest.mock import MagicMock

def record_mail(message):
    summary = next(a for a in message.iter_attachments() if a.get_filename() == "summary.json")
    with open("sent.txt", "a", encoding="utf-8") as sent:
        print(os.getenv("PYTEST_XDIST_WORKER", "master"), json.loads(summary.get_content())["counts"]["flaky"], file=sent)
    return {}

smtplib.SMTP_SSL = smtplib.SMTP = MagicMock()
smtplib.SMTP_SSL.return_value.send_message = record_mail
""")
    (tmp_path / "profile.yaml").write_text(
        """
browser: {name: firefox, headed: true, slowmo_ms: 50}
execution: {workers: 2, reruns: 1, reruns_delay_s: 0.1, trace_on_failure: true}
email:
  enabled: true
  when: always
  host: smtp.example.invalid
  sender: bot@example.invalid
  to: [qa@example.invalid]
  username_env: ""
  password_env: ""
""",
        encoding="utf-8",
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "UI_"))}
    env["PYTHONUTF8"] = "1"

    def run(source, *args, expected=0):
        (tmp_path / "test_demo.py").write_text(source, encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "--ui-config", "profile.yaml", "-q", *args],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
        )
        assert result.returncode == expected, result.stdout + result.stderr

    return run


def test_yaml_parallel_rerun_sends_one_final_report(run_suite, tmp_path):
    run_suite("""
import os
from core.config import current_settings

def test_retry(request, pytestconfig, report):
    settings = current_settings()
    assert settings.browser.name == settings["browser"]["name"] == "firefox"
    assert settings.browser.headed and settings.browser.slowmo_ms == 50
    assert settings.execution.workers == 2 and settings.execution.trace_on_failure
    assert settings.execution.reruns == 1 and settings.execution.reruns_delay_s == 0.1
    assert os.environ["PYTEST_XDIST_WORKER_COUNT"] == "2"
    assert pytestconfig.option.browser == "firefox" and pytestconfig.option.ui_trace
    if request.node.execution_count == 1:
        report.result("pending", "等待响应")
        raise TimeoutError("模拟短暂超时")
    assert request.node.execution_count == 2

def test_other(report):
    report.result(status="success", message="登录成功")
""")
    data = json.loads((tmp_path / "reports/summary.json").read_text(encoding="utf-8"))
    assert data["runtime"]["workers"] == 2
    assert data["runtime"]["reruns_delay_s"] == 0.1
    assert "qa@example.invalid" not in json.dumps(data)
    assert data["counts"]["flaky"] == data["counts"]["passed"] == 1
    retry = next(case for case in data["cases"] if case["status"] == "flaky")
    assert [a["status"] for a in retry["attempts"]] == ["failed", "passed"]
    assert retry["attempts"][0]["business_status"] == "pending"
    assert "business_message" not in retry["attempts"][1]
    other = next(case for case in data["cases"] if case["status"] == "passed")
    assert other["attempts"][0]["business_message"] == "登录成功"
    assert "login_status" not in other["attempts"][0]
    assert (tmp_path / "sent.txt").read_text().splitlines() == ["master 1"]


def test_cli_can_override_nonzero_and_true_defaults(run_suite, tmp_path):
    run_suite(
        """
from core.config import current_settings

def test_options(pytestconfig, worker_id):
    settings = current_settings()
    assert settings.browser.name == "webkit" and not settings.browser.headed
    assert settings.browser.slowmo_ms == settings.execution.workers == 0
    assert settings.execution.reruns == settings.execution.reruns_delay_s == 0
    assert not settings.email.enabled and not settings.execution.trace_on_failure
    opts = pytestconfig.option
    assert worker_id == "master" and not opts.reruns and not opts.ui_trace
    assert opts.reruns_delay == 0
    assert opts.browser == "webkit" and not opts.headed and opts.slowmo == 0
""",
        "-n0",
        "--reruns=0",
        "--reruns-delay=0",
        "--no-ui-trace",
        "--no-email",
        "--browser=webkit",
        "--headless",
        "--slowmo=0",
    )
    runtime = json.loads((tmp_path / "reports/summary.json").read_text(encoding="utf-8"))["runtime"]
    assert runtime["browser"] == "webkit" and not runtime["headed"]
    assert runtime["slowmo_ms"] == runtime["workers"] == runtime["reruns"] == 0
    assert not runtime["trace_on_failure"]
    assert not (tmp_path / "sent.txt").exists()


def test_effective_worker_cap_and_forced_retry_count(run_suite, tmp_path):
    run_suite(
        """
from core.config import current_settings

def test_worker(request):
    assert current_settings().execution.workers == 1
    assert current_settings().execution.reruns == 1
    if request.node.execution_count == 1:
        raise TimeoutError("模拟可恢复错误")
""",
        "-n2",
        "--maxprocesses=1",
        "--reruns=3",
        "--force-reruns=1",
        "--no-email",
    )
    summary = json.loads((tmp_path / "reports/summary.json").read_text(encoding="utf-8"))
    assert summary["runtime"]["workers"] == summary["runtime"]["reruns"] == 1
    assert summary["counts"]["flaky"] == 1


def test_live_disables_yaml_retries_and_rejects_explicit_parallelism(run_suite):
    source = """
import pytest

@pytest.mark.cases("not-installed-offline")
def test_offline(case):
    pass

@pytest.mark.live
def test_demo(pytestconfig, worker_id, env):
    from core.config import current_settings
    settings = current_settings()
    assert settings.live and settings.environment == env
    assert env.name == "baidu-live" and env.base_url is None and not env.variables
    assert settings.execution.workers == settings.execution.reruns == settings.execution.reruns_delay_s == 0
    assert not settings.execution.trace_on_failure and not settings.retry
    opts = pytestconfig.option
    assert worker_id == "master" and not opts.reruns and not opts.ui_trace
"""
    run_suite(source, "--live", "--no-email")
    run_suite(source, "--live", "--no-email", "-n1", expected=pytest.ExitCode.USAGE_ERROR)


def test_retry_limits_cover_all_phases_and_block_mixed_failures(run_suite, tmp_path):
    # 预期故障只在隔离的子项目执行，不把示范失败计入日常回归。
    with (tmp_path / "profile.yaml").open("a", encoding="utf-8") as f:
        f.write("\nretry: {timeout: 1, assertion: 0, business: 0, network: inherit, other: 0}\n")
    run_suite(
        """
import pytest

@pytest.fixture
def offline():
    raise ConnectionRefusedError("模拟网络故障")

@pytest.fixture
def cleanup():
    yield
    raise TimeoutError("模拟清理超时")

def test_connection(offline):
    pass

def test_timeout():
    raise TimeoutError("模拟超时")

@pytest.mark.flaky(reruns=4)
def test_business():
    pytest.fail("业务拒绝")

def test_mixed(cleanup):
    assert False

def test_bug():
    raise ValueError("模拟数据错误")
""",
        "--reruns=2",
        "--reruns-delay=0",
        "--no-email",
        expected=1,
    )
    data = json.loads((tmp_path / "reports/summary.json").read_text(encoding="utf-8"))
    attempts = {c["nodeid"].split("::")[-1]: c["attempts"] for c in data["cases"]}
    assert data["counts"]["failed"] == 5
    assert [a["retried"] for a in attempts["test_connection"]] == [True, True, False]
    assert attempts["test_connection"][0]["failures"] == {"setup": "network"}
    assert [a["retried"] for a in attempts["test_timeout"]] == [True, False]
    for key, failures in [
        ("test_mixed", {"call": "assertion", "teardown": "timeout"}),
        ("test_business", {"call": "business"}),
        ("test_bug", {"call": "other"}),
    ]:
        (attempt,) = attempts[key]
        assert not attempt["retried"] and attempt["failures"] == failures


def test_yaml_case_retry_isolation_and_environment_in_reports(run_suite, tmp_path):
    (tmp_path / "test_data").mkdir()
    (tmp_path / "test_data/rows.yaml").write_text(
        "- {id: first, input: [private-value]}\n- {id: later, enabled: false}", encoding="utf-8"
    )
    with (tmp_path / "profile.yaml").open("a", encoding="utf-8") as f:
        f.write("""
environment: lab
environments:
  lab: {base_url: "https://lab.example.invalid/"}
  qa: {base_url: "https://qa.example.invalid/", variables: {title: private-title}}
retry: {assertion: 1, timeout: inherit}
""")
    run_suite(
        """
import pytest

@pytest.mark.cases("rows")
def test_form(env, case, request):
    from core.config import current_settings
    assert current_settings().environment == env
    assert current_settings().environment.base_url == "https://qa.example.invalid/"
    assert env.name == "qa" and env.variables["title"] == "private-title"
    assert case["input"].pop() == "private-value"
    assert request.node.execution_count == 2

def test_filtered():
    raise TimeoutError("由命令行过滤")
""",
        "--env",
        "qa",
        "--only-rerun=AssertionError",
        "--no-email",
        expected=1,
    )
    raw = (tmp_path / "reports/summary.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    html = (tmp_path / "reports/index.html").read_text(encoding="utf-8")
    assert "private-" not in html + raw and "qa.example.invalid" not in html + raw
    assert data["runtime"]["environment"] == "qa"
    cases = {c.get("case_id"): c for c in data["cases"]}
    assert cases["later"]["status"] == "skipped"
    assert cases["first"]["status"] == "flaky"
    assert cases["first"]["attempts"][0]["failures"] == {"call": "assertion"}
    assert "执行阶段断言失败 · 已重跑" in html and "执行阶段操作超时 · 未重跑" in html
    assert len(cases[None]["attempts"]) == 1


def test_local_datasets_with_same_ids_survive_parallel_retries(run_suite, tmp_path):
    # 每个 worker 都会收集两个目录。文件名和行 ID 相同，值必须来自当前目录。
    for feature in ("login", "agreement"):
        folder = tmp_path / feature
        folder.mkdir()
        (folder / "data.yaml").write_text(
            f"- {{id: active, values: [{feature}]}}\n- {{id: later, enabled: false}}",
            encoding="utf-8",
        )
        (folder / "test_same.py").write_text(
            """
import pytest

@pytest.mark.cases
def test_row(case, request):
    assert case["values"].pop() == request.node.path.parent.name
    if request.node.execution_count == 1:
        raise TimeoutError("重试需要新的嵌套数据")
""",
            encoding="utf-8",
        )

    run_suite("", "login", "agreement", "--no-email")
    data = json.loads((tmp_path / "reports/summary.json").read_text(encoding="utf-8"))
    assert data["runtime"]["workers"] == 2
    assert data["counts"]["flaky"] == data["counts"]["skipped"] == 2
    assert {(case["case_id"], case["status"]) for case in data["cases"]} == {
        ("active", "flaky"),
        ("later", "skipped"),
    }
