"""兼容旧导入。新代码使用 report.mail。"""

from report.mail import deliver_report, should_send, validate_email

__all__ = ["deliver_report", "should_send", "validate_email"]
