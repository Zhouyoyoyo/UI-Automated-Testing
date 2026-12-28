import json
import smtplib
import ssl
from unittest.mock import MagicMock

import pytest

from core.hooks.results import Results
from core.report.mail import deliver_report, validate_email


@pytest.fixture
def settings():
    return dict(
        enabled=True,
        when="always",
        host="smtp.example.invalid",
        port=465,
        security="ssl",
        username_env="TEST_MAIL_USER",
        password_env="TEST_MAIL_PASSWORD",
        sender="report@example.invalid",
        to=["qa@example.invalid", "QA@example.invalid", "dev+ui@example.invalid"],
        cc=["qa@example.invalid", "lead@example.invalid", "LEAD@example.invalid"],
        subject="回归结果",
        timeout_s=12,
    )


@pytest.fixture
def smtp(monkeypatch):
    # 两种连接均替换为内存对象。每条测试都只使用虚构的地址和凭据。
    server = MagicMock()
    server.send_message.return_value = {}
    for name in ("SMTP", "SMTP_SSL"):
        monkeypatch.setattr(smtplib, name, MagicMock(return_value=server))
    monkeypatch.setenv("TEST_MAIL_USER", "fake-user")
    monkeypatch.setenv("TEST_MAIL_PASSWORD", "fake-password")
    return server


def summary(status):
    counts = dict(total=0, passed=0, failed=0, skipped=0, flaky=0)
    cases = []
    if status:
        counts.update(total=1, **{status: 1})
        cases.append(dict(nodeid="test_登录", status=status, attempts=[]))
    return dict(counts=counts, cases=cases)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("host", " "),
        ("sender", ""),
        ("sender", "private@example.invalid\r\nBcc: hidden@example.invalid"),
        ("to", []),
        ("to", ["private@example.invalid, hidden@example.invalid"]),
        ("cc", ["private@-domain.invalid"]),
        ("subject", "private\nBcc: hidden@example.invalid"),
        ("password_env", ""),
        ("username_env", "private-user"),
    ],
    ids=[
        "blank-host",
        "no-sender",
        "sender-injection",
        "no-recipient",
        "combined-addresses",
        "invalid-domain",
        "subject-injection",
        "missing-password-env",
        "invalid-username-env",
    ],
)
def test_invalid_settings_fail_without_printing_values(settings, key, value):
    with pytest.raises(ValueError, match=f"email[.]{key}") as exc:
        validate_email({**settings, key: value})
    assert "private" not in str(exc.value)


@pytest.mark.parametrize(
    ("overrides", "status"),
    [
        (dict(enabled=False, host="", sender="", to=[]), "failed"),
        (dict(when="on_failure"), "passed"),
        (dict(when="on_failure"), "flaky"),
        ({}, None),
    ],
)
def test_skip_mail_without_credentials_or_connection(
    settings, overrides, status, smtp, monkeypatch, caplog
):
    settings.update(overrides)
    monkeypatch.delenv("TEST_MAIL_PASSWORD")
    validate_email(settings)
    deliver_report(settings, summary(status))
    smtplib.SMTP.assert_not_called()
    smtplib.SMTP_SSL.assert_not_called()
    assert not caplog.records


def test_ssl_report_deduplicates_to_and_cc_and_attaches_current_results(settings, smtp):
    data = summary("passed")
    validate_email(settings)
    deliver_report(settings, data)
    smtplib.SMTP.assert_not_called()
    smtplib.SMTP_SSL.assert_called_once()
    args, kwargs = smtplib.SMTP_SSL.call_args
    assert args == (settings["host"], 465) and kwargs["timeout"] == 12
    assert kwargs["context"].verify_mode == ssl.CERT_REQUIRED
    smtp.starttls.assert_not_called()
    smtp.login.assert_called_once_with("fake-user", "fake-password")
    smtp.send_message.assert_called_once()
    message = smtp.send_message.call_args.args[0]
    assert message["From"] == settings["sender"]
    assert message["To"] == "qa@example.invalid, dev+ui@example.invalid"
    assert message["Cc"] == "lead@example.invalid"
    assert "回归结果" in message["Subject"] and "通过 1 条" in message.get_body().get_content()
    html, raw = message.iter_attachments()
    assert html.get_filename() == "index.html" and "test_登录" in html.get_content()
    assert raw.get_filename() == "summary.json" and json.loads(raw.get_content()) == data
    assert "fake-password" not in message.as_string()


def test_starttls_failure_report_and_partial_refusal(settings, smtp, caplog):
    settings.update(security="starttls", port=587, when="on_failure", cc=[])
    smtp.send_message.return_value = {"private@example.invalid": (550, b"private response")}
    deliver_report(settings, summary("failed"))
    smtplib.SMTP_SSL.assert_not_called()
    smtplib.SMTP.assert_called_once_with(settings["host"], 587, timeout=12)
    assert [call[0] for call in smtp.method_calls] == ["starttls", "login", "send_message"]
    assert smtp.starttls.call_args.kwargs["context"].check_hostname
    assert "Cc" not in smtp.send_message.call_args.args[0]
    assert "拒收" in caplog.text and "private" not in caplog.text


def test_missing_secret_skips_connection(settings, smtp, caplog, monkeypatch):
    monkeypatch.delenv("TEST_MAIL_PASSWORD")
    render = MagicMock()
    monkeypatch.setattr("core.report.mail.render_html", render)
    deliver_report(settings, summary("failed"))
    render.assert_not_called()
    smtplib.SMTP_SSL.assert_not_called()
    assert "TEST_MAIL_PASSWORD" in caplog.text and "fake-user" not in caplog.text


def test_tls_upgrade_failure_never_sends_login_or_message(settings, smtp, caplog):
    settings.update(security="starttls", port=587)
    smtp.starttls.side_effect = smtplib.SMTPNotSupportedError("private response")
    deliver_report(settings, summary("passed"))
    smtp.login.assert_not_called()
    smtp.send_message.assert_not_called()
    assert "SMTPNotSupportedError" in caplog.text and "private" not in caplog.text


def test_unauthenticated_relay_failure_is_sanitized(settings, smtp, caplog):
    settings.update(username_env="", password_env="")
    validate_email(settings)
    smtp.send_message.side_effect = smtplib.SMTPException("private response")
    deliver_report(settings, summary("passed"))
    smtp.login.assert_not_called()
    assert "SMTPException" in caplog.text and "private" not in caplog.text


def test_attachment_rendered_only_once_after_mail_policy_passes(settings, smtp, monkeypatch):
    from core.report import mail

    policy = MagicMock(wraps=mail.should_send)
    render = MagicMock(return_value="<html>本轮</html>")
    monkeypatch.setattr(mail, "should_send", policy)
    monkeypatch.setattr(mail, "render_html", render)
    settings["when"] = "on_failure"
    passed, failed = summary("passed"), summary("failed")

    deliver_report(settings, passed)
    policy.assert_called_once_with(settings, passed)
    render.assert_not_called()
    smtp.send_message.assert_not_called()

    policy.reset_mock()
    deliver_report(settings, failed)
    policy.assert_called_once_with(settings, failed)
    render.assert_called_once_with(failed, standalone=True)
    smtp.send_message.assert_called_once()


def test_attachment_error_keeps_local_results(tmp_path, settings, smtp, monkeypatch, caplog):
    # 仅邮件附件渲染出错，主进程仍应保留本地报告和原退出状态。
    broken = MagicMock(side_effect=ValueError("private message"))
    monkeypatch.setattr("core.report.mail.render_html", broken)
    results = Results(tmp_path, email=settings)
    results.history["passed"] = {1: dict(number=1, phases={"call": "passed"}, duration_s=0.1)}
    results.pytest_sessionfinish()
    assert (tmp_path / "index.html").is_file()
    data = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert data["counts"]["passed"] == 1
    assert "ValueError" in caplog.text and "private message" not in caplog.text
    smtplib.SMTP_SSL.assert_not_called()


def test_mail_report_is_standalone_and_local_report_keeps_links(tmp_path, settings, smtp):
    settings.update(when="on_failure", to=["private@example.invalid"])
    results = Results(tmp_path, email=settings)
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
    smtp.send_message.assert_called_once()
    html, raw = smtp.send_message.call_args.args[0].iter_attachments()
    local = (tmp_path / "index.html").read_text(encoding="utf-8")
    data = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert data == json.loads(raw.get_content())
    attached = html.get_content()
    assert "href=" not in attached and "failure" in attached
    assert "private@example.invalid" not in attached + local + json.dumps(data)
    assert all(link in local for link in ("summary.json", "logs/one.jsonl", "screenshots/one.png"))
