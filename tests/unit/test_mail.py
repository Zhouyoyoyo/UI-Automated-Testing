import json
import smtplib
import ssl
from unittest.mock import MagicMock

import pytest

from hooks.mail import deliver_report, validate_email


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
        cases.append(dict(nodeid="test_审批", status=status, attempts=[]))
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
    deliver_report(settings, summary(status), "")
    smtplib.SMTP.assert_not_called()
    smtplib.SMTP_SSL.assert_not_called()
    assert not caplog.records


def test_ssl_report_deduplicates_to_and_cc_and_attaches_current_results(settings, smtp):
    data = summary("passed")
    validate_email(settings)
    deliver_report(settings, data, "<html>本轮报告</html>")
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
    assert html.get_filename() == "index.html" and "本轮报告" in html.get_content()
    assert raw.get_filename() == "summary.json" and json.loads(raw.get_content()) == data
    assert "fake-password" not in message.as_string()


def test_starttls_failure_report_and_partial_refusal(settings, smtp, caplog):
    settings.update(security="starttls", port=587, when="on_failure", cc=[])
    smtp.send_message.return_value = {"private@example.invalid": (550, b"private response")}
    deliver_report(settings, summary("failed"), "failed")
    smtplib.SMTP_SSL.assert_not_called()
    smtplib.SMTP.assert_called_once_with(settings["host"], 587, timeout=12)
    assert [call[0] for call in smtp.method_calls] == ["starttls", "login", "send_message"]
    assert smtp.starttls.call_args.kwargs["context"].check_hostname
    assert "Cc" not in smtp.send_message.call_args.args[0]
    assert "拒收" in caplog.text and "private" not in caplog.text


def test_missing_secret_skips_connection(settings, smtp, caplog, monkeypatch):
    monkeypatch.delenv("TEST_MAIL_PASSWORD")
    deliver_report(settings, summary("failed"), "")
    smtplib.SMTP_SSL.assert_not_called()
    assert "TEST_MAIL_PASSWORD" in caplog.text and "fake-user" not in caplog.text


def test_tls_upgrade_failure_never_sends_login_or_message(settings, smtp, caplog):
    settings.update(security="starttls", port=587)
    smtp.starttls.side_effect = smtplib.SMTPNotSupportedError("private response")
    deliver_report(settings, summary("passed"), "")
    smtp.login.assert_not_called()
    smtp.send_message.assert_not_called()
    assert "SMTPNotSupportedError" in caplog.text and "private" not in caplog.text


def test_unauthenticated_relay_failure_is_sanitized(settings, smtp, caplog):
    settings.update(username_env="", password_env="")
    validate_email(settings)
    smtp.send_message.side_effect = smtplib.SMTPException("private response")
    deliver_report(settings, summary("passed"), "")
    smtp.login.assert_not_called()
    assert "SMTPException" in caplog.text and "private" not in caplog.text


def test_attachment_rendered_only_once_after_mail_policy_passes(settings, monkeypatch):
    from report import mail

    policy = MagicMock(wraps=mail.should_send)
    render = MagicMock(return_value="<html>本轮</html>")
    sender = MagicMock()
    monkeypatch.setattr(mail, "should_send", policy)
    monkeypatch.setattr(mail, "render_html", render)
    settings["when"] = "on_failure"
    passed, failed = summary("passed"), summary("failed")

    deliver_report(settings, passed, sender=sender)
    policy.assert_called_once_with(settings, passed)
    render.assert_not_called()
    sender.assert_not_called()

    policy.reset_mock()
    deliver_report(settings, failed, sender=sender)
    policy.assert_called_once_with(settings, failed)
    render.assert_called_once_with(failed, standalone=True)
    sender.assert_called_once_with(settings, failed, "<html>本轮</html>")
