import json
from unittest.mock import Mock

import pytest

import run_demo
from core import config
from hooks.results import Results


@pytest.fixture
def project(monkeypatch, tmp_path):
    # 只在临时副本里写配置，避免修改开发机的 config.local.yaml。
    (tmp_path / "config.yaml").write_bytes((config.ROOT / "config.yaml").read_bytes())
    monkeypatch.setattr(config, "ROOT", tmp_path)
    return tmp_path


def test_project_local_and_explicit_override_are_independent(project):
    base = config.load_settings()
    (project / "config.local.yaml").write_text(
        "browser: {name: chrome}\nexecution: {workers: 3}", encoding="utf-8"
    )
    local = config.load_settings()
    assert local["browser"] == {**base["browser"], "name": "chrome"}
    assert local["execution"]["workers"] == 3
    (project / "other.yaml").write_text(
        "execution: {reruns_delay_s: 0.5, workers: auto}", encoding="utf-8"
    )
    other = config.load_settings("other.yaml")
    assert other["browser"] == base["browser"]
    assert other["execution"] == {**base["execution"], "reruns_delay_s": 0.5, "workers": "auto"}


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("browser: {name: fake}", "browser.name"),
        ("browser: {headed: 'false'}", "browser.headed"),
        ("browser: {timeout_ms: 0}", "browser.timeout_ms"),
        ("execution: {workers: true}", "execution.workers"),
        ("execution: {reruns: -1}", "execution.reruns"),
        ("retry: {network: true}", "retry.network"),
        ("retry: {business: -1}", "retry.business"),
        ("retry: {unknown: 1}", "retry.unknown"),
        ("execution: {reruns_delay_s: .nan}", "execution.reruns_delay_s"),
        ("execution: {rerun: 1}", "execution.rerun"),
        ("email: {security: plain}", "email.security"),
        ("email: {port: 65536}", "email.port"),
        ("email: {cc: private}", "email.cc"),
        ("email: {password: private}", "email.password"),
        ("email: {enabled: false, enabled: true}", "重复"),
        ("email: [private", "YAML"),
    ],
)
def test_invalid_profile_does_not_print_values(project, content, message):
    (project / "bad.yaml").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message) as exc:
        config.load_settings("bad.yaml")
    assert "private" not in str(exc.value)


def test_auto_browser_respects_edge_and_explicit_binary(monkeypatch, tmp_path):
    monkeypatch.setattr(config.sys, "platform", "win32")
    for key in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData", "UI_BROWSER_PATH"):
        monkeypatch.delenv(key, raising=False)
    assert config.resolve_browser("auto") == "chromium"
    edge = tmp_path / "Microsoft/Edge/Application/msedge.exe"
    edge.parent.mkdir(parents=True)
    edge.touch()
    monkeypatch.setenv("LocalAppData", str(tmp_path))
    assert config.resolve_browser("auto") == "msedge"
    assert config.resolve_browser("firefox") == "firefox"
    monkeypatch.setenv("UI_BROWSER_PATH", "custom-chromium")
    assert config.resolve_browser("auto") == "chromium"


def test_launcher_uses_selected_engine_and_preserves_test_exit_code(project, monkeypatch):
    (project / "config.local.yaml").write_text(
        "browser: {name: firefox}\ndemo: {headed: false, slowmo_ms: 12, open_report: true}",
        encoding="utf-8",
    )
    monkeypatch.delenv("UI_BROWSER_PATH", raising=False)
    monkeypatch.setattr(run_demo, "REPORTS", project)
    (project / "index.html").touch()
    launch = Mock(side_effect=[0, 1])
    opened = Mock()
    monkeypatch.setattr(run_demo.subprocess, "call", launch)
    monkeypatch.setattr(run_demo.webbrowser, "open", opened)
    assert run_demo.main(offline=False) == 1
    assert launch.call_args_list[0].args[0][-3:] == ["playwright", "install", "firefox"]
    assert launch.call_args_list[1].args[0][2:] == [
        "pytest",
        "--browser",
        "firefox",
        "-q",
        "--live",
        "--headless",
        "--slowmo",
        "12",
    ]
    opened.assert_called_once_with((project / "index.html").as_uri())


def test_offline_launcher_never_forces_live_parameters(project, monkeypatch):
    (project / "config.local.yaml").write_text(
        "browser: {name: msedge}\ndemo: {open_report: false}", encoding="utf-8"
    )
    monkeypatch.setattr(run_demo, "REPORTS", project)
    (project / "index.html").touch()
    launch, opened = Mock(return_value=0), Mock()
    monkeypatch.setattr(run_demo.subprocess, "call", launch)
    monkeypatch.setattr(run_demo.webbrowser, "open", opened)
    assert run_demo.main(offline=True) == 0
    assert launch.call_count == 1
    assert launch.call_args.args[0][2:] == ["pytest", "--browser", "msedge", "-q"]
    opened.assert_not_called()


def test_mail_report_is_standalone_and_local_report_keeps_links(tmp_path, monkeypatch):
    email = {"enabled": True, "when": "on_failure", "to": ["private@example.invalid"]}
    calls = Mock()
    monkeypatch.setattr("hooks.results.deliver_report", calls)
    results = Results(tmp_path, email=email)
    results.history["failure"] = {
        1: dict(
            number=1,
            phases={"call": "failed"},
            duration_s=0.1,
            screenshot="screenshots/one.png",
            action_log="logs/one.jsonl",
        )
    }
    results.pytest_sessionfinish()
    calls.assert_called_once()
    _, data, attached = calls.call_args.args
    local = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert data == json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert "href=" not in attached and "failure" in attached
    assert "private@example.invalid" not in attached + local + json.dumps(data)
    assert all(link in local for link in ("summary.json", "logs/one.jsonl", "screenshots/one.png"))
