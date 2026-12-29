"""按最终用例结果发送一封汇总邮件。SMTP 凭据只在需要投递时读取。"""

import json
import logging
import os
import re
import smtplib
import ssl
from email.message import EmailMessage

from core.report.render import render_html

# 每项只接受一个裸邮箱地址，禁止显示名、拼接多个地址或插入额外邮件头。
_ATOM = r"[a-zA-Z0-9!#$%&'*+/=?^_`{|}~-]+"
_LABEL = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
_ADDRESS = re.compile(rf"{_ATOM}(?:\.{_ATOM})*@{_LABEL}(?:\.{_LABEL})+")


def validate_email(settings: dict) -> None:
    """检查已完成字段类型校验的配置，不在收集用例时读取凭据。"""
    # 启用时必须提供完整投递目标。关闭发送时仍校验已填写的地址和主题格式。
    if settings["enabled"]:
        for key in ("host", "sender", "subject"):
            if not settings[key].strip():
                raise ValueError(f"启用邮件时 email.{key} 不能为空")
        if not settings["to"]:
            raise ValueError("启用邮件时 email.to 不能为空")
    if re.search(r"[\s/\x00]", settings["host"]):
        raise ValueError("email.host 请填写 SMTP 主机地址")
    if not settings["subject"].isprintable():
        raise ValueError("email.subject 请填写单行主题")
    if settings["sender"] and not _ADDRESS.fullmatch(settings["sender"]):
        raise ValueError("email.sender 请填写一个完整的邮箱地址")
    for key in ("to", "cc"):
        addresses = settings[key]
        if not isinstance(addresses, list):
            raise ValueError(f"email.{key} 请填写邮箱地址列表")
        for address in addresses:
            if not isinstance(address, str) or not _ADDRESS.fullmatch(address):
                raise ValueError(f"email.{key} 每项应是一个完整的邮箱地址")
    # 认证信息必须成对提供。两项均留空时不调用 SMTP 的登录接口。
    if bool(settings["username_env"]) != bool(settings["password_env"]):
        raise ValueError("email.username_env 与 email.password_env 需同时设置或同时留空")
    for key in ("username_env", "password_env"):
        if settings[key] and not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", settings[key]):
            raise ValueError(f"email.{key} 请填写环境变量名")


def should_send(settings: dict, summary: dict) -> bool:
    """依据最终统计决定是否投递。没有测试项时不发，重试通过也不会触发失败通知。"""
    counts = summary["counts"]
    return (
        settings["enabled"]
        and counts["total"] > 0
        and (settings["when"] == "always" or counts["failed"] > 0)
    )


def _message(settings: dict, summary: dict) -> EmailMessage:
    """以最终用例数生成主题和正文，附上独立 HTML 及 JSON，返回待发送的邮件。"""
    counts = summary["counts"]
    message = EmailMessage()
    message["From"] = settings["sender"]
    # 按配置顺序去重，收件人优先于抄送人。信封地址由 send_message 从邮件头提取。
    seen = set()
    for key in ("to", "cc"):
        addresses = []
        for address in settings[key]:
            if address.lower() not in seen:
                seen.add(address.lower())
                addresses.append(address)
        if addresses:
            message[key.title()] = ", ".join(addresses)
    message["Subject"] = (
        f"{settings['subject']}｜共 {counts['total']} 条，失败 {counts['failed']} 条"
    )
    message.set_content(
        f"本轮共 {counts['total']} 条，通过 {counts['passed']} 条，重试通过 {counts['flaky']} 条，"
        f"失败 {counts['failed']} 条，跳过 {counts['skipped']} 条。\n"
        "附件包含本轮 HTML 报告和 JSON 汇总。截图、独立日志文件和 Trace 保留在执行环境。"
    )
    # 收件人没有执行机的文件目录，邮件版 HTML 隐去对本地文件的链接。
    message.add_attachment(
        render_html(summary, standalone=True), subtype="html", filename="index.html"
    )
    message.add_attachment(
        json.dumps(summary, ensure_ascii=False, indent=2).encode("utf-8"),
        maintype="application",
        subtype="json",
        filename="summary.json",
    )
    return message


def deliver_report(settings: dict, summary: dict) -> None:
    """先检查投递策略与凭据，再生成独立附件。邮件异常不影响本地结果。"""
    if not should_send(settings, summary):
        return
    try:
        credentials = []
        if settings["username_env"]:
            # 仅在符合投递策略时读取凭据。只要缺少一项就停止，避免降级为匿名发送。
            for key in ("username_env", "password_env"):
                value = os.getenv(settings[key])
                if not value:
                    logging.warning("未发送报告邮件，缺少环境变量 %s", settings[key])
                    return
                credentials.append(value)
        message = _message(settings, summary)
        # 两种连接策略都使用系统信任的证书。STARTTLS 必须在登录和发送前完成升级。
        context = ssl.create_default_context()
        host, port, timeout = settings["host"], settings["port"], settings["timeout_s"]
        use_ssl = settings["security"] == "ssl"
        if use_ssl:
            client = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
        else:
            client = smtplib.SMTP(host, port, timeout=timeout)
        with client:
            if not use_ssl:
                client.starttls(context=context)
            if credentials:
                client.login(*credentials)
            refused = client.send_message(message)
            if refused:
                logging.warning("报告邮件有 %d 个收件地址被拒收", len(refused))
            else:
                logging.info("报告邮件已提交至 SMTP 服务器")
    except Exception as exc:
        # 服务器异常可能带有收件人、认证响应等信息，不能打印原文或覆盖测试退出码。
        logging.warning("报告邮件发送失败（%s），本地报告已保留", type(exc).__name__)
