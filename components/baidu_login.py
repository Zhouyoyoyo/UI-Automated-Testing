"""兼容旧版导入。新用例请直接从 business.baidu.login_panel 导入。"""

from business.baidu.login_panel import BaiduLoginPanel, VerificationRequired

__all__ = ["BaiduLoginPanel", "VerificationRequired"]
