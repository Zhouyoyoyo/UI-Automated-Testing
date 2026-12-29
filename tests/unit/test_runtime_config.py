"""检查运行配置解析和启动器命令。子进程及系统浏览器均使用测试替身。"""

from unittest.mock import Mock

import pytest

import run_demo
from core import config


@pytest.fixture
def project(monkeypatch, tmp_path):
    """复制完整根配置并替换项目路径，使每个测试拥有独立的配置环境。"""
    # 只在临时副本里写配置，避免修改开发机的 config.local.yaml。
    (tmp_path / "config.yaml").write_bytes((config.ROOT / "config.yaml").read_bytes())
    monkeypatch.setattr(config, "ROOT", tmp_path)
    return tmp_path


def test_project_local_and_explicit_override_are_independent(project):
    """验证本地配置只覆盖指定字段，显式配置文件则直接叠加在根配置上。"""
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
    # 此处指定的文件没有浏览器字段，结果应恢复为项目默认浏览器。
    other = config.load_settings("other.yaml")
    assert other["browser"] == base["browser"]
    assert other["execution"] == {**base["execution"], "reruns_delay_s": 0.5, "workers": "auto"}


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("browser: {name: fake}", "browser.name"),
        ("browser: {headed: 'false'}", "browser.headed"),
        ("browser: {timeout_ms: 0}", "browser.timeout_ms"),
        ("browser: {result_timeout_ms: -1}", "browser.result_timeout_ms"),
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
    """对类型错误、越界值、重复键及无效 YAML，检查错误有定位信息且没有原始私密值。"""
    (project / "bad.yaml").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message) as exc:
        config.load_settings("bad.yaml")
    assert "private" not in str(exc.value)


def test_auto_browser_respects_edge_and_explicit_binary(monkeypatch, tmp_path):
    """模拟 Windows 上的浏览器探测，验证自动选择、指定引擎和自定义路径的优先级。"""
    monkeypatch.setattr(config.sys, "platform", "win32")
    for key in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData", "UI_BROWSER_PATH"):
        monkeypatch.delenv(key, raising=False)
    assert config.resolve_browser("auto") == "chromium"
    edge = tmp_path / "Microsoft/Edge/Application/msedge.exe"
    edge.parent.mkdir(parents=True)
    # 只模拟可执行文件是否存在，测试不需要 Windows 系统或真正启动 Edge。
    edge.touch()
    monkeypatch.setenv("LocalAppData", str(tmp_path))
    assert config.resolve_browser("auto") == "msedge"
    assert config.resolve_browser("firefox") == "firefox"
    monkeypatch.setenv("UI_BROWSER_PATH", "custom-chromium")
    assert config.resolve_browser("auto") == "chromium"


def test_launcher_uses_selected_engine_and_preserves_test_exit_code(project, monkeypatch):
    """模拟浏览器安装成功而测试失败，核对真实演示参数、打开报告行为及退出码。"""
    (project / "config.local.yaml").write_text(
        "browser: {name: firefox}\ndemo: {headed: false, slowmo_ms: 12, open_report: true}",
        encoding="utf-8",
    )
    monkeypatch.delenv("UI_BROWSER_PATH", raising=False)
    monkeypatch.setattr(run_demo, "REPORTS", project)
    (project / "index.html").touch()
    # 依次替代安装与执行两个子进程。退出码 1 表示测试失败，仍需展示已生成的报告。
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
    """离线模式使用已安装的 Edge，不传真实演示参数，且遵守关闭自动打开报告的配置。"""
    (project / "config.local.yaml").write_text(
        "browser: {name: msedge}\ndemo: {open_report: false}", encoding="utf-8"
    )
    monkeypatch.setattr(run_demo, "REPORTS", project)
    (project / "index.html").touch()
    # 即便报告文件存在，关闭自动打开后也不能调用系统浏览器。
    launch, opened = Mock(return_value=0), Mock()
    monkeypatch.setattr(run_demo.subprocess, "call", launch)
    monkeypatch.setattr(run_demo.webbrowser, "open", opened)
    assert run_demo.main(offline=True) == 0
    assert launch.call_count == 1
    assert launch.call_args.args[0][2:] == ["pytest", "--browser", "msedge", "-q"]
    opened.assert_not_called()
