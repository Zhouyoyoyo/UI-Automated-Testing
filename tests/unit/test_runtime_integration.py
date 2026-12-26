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
    for name in ("core", "fixtures", "hooks"):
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

def test_retry(request, pytestconfig):
    assert os.environ["PYTEST_XDIST_WORKER_COUNT"] == "2"
    assert pytestconfig.option.browser == "firefox" and pytestconfig.option.ui_trace
    assert request.node.execution_count == 2

def test_other():
    pass
""")
    data = json.loads((tmp_path / "reports/summary.json").read_text(encoding="utf-8"))
    assert data["runtime"]["workers"] == 2
    assert data["runtime"]["reruns_delay_s"] == 0.1
    assert "qa@example.invalid" not in json.dumps(data)
    assert data["counts"]["flaky"] == data["counts"]["passed"] == 1
    retry = next(case for case in data["cases"] if case["status"] == "flaky")
    assert [a["status"] for a in retry["attempts"]] == ["failed", "passed"]
    assert (tmp_path / "sent.txt").read_text().splitlines() == ["master 1"]


def test_cli_can_override_nonzero_and_true_defaults(run_suite, tmp_path):
    run_suite(
        """
def test_options(pytestconfig, worker_id):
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
    assert not (tmp_path / "sent.txt").exists()


def test_live_disables_yaml_retries_and_rejects_explicit_parallelism(run_suite):
    source = """
import pytest

@pytest.mark.live
def test_demo(pytestconfig, worker_id):
    opts = pytestconfig.option
    assert worker_id == "master" and not opts.reruns and not opts.ui_trace
"""
    run_suite(source, "--live", "--no-email")
    run_suite(source, "--live", "--no-email", "-n1", expected=pytest.ExitCode.USAGE_ERROR)
