"""兼容旧版导入。新用例请直接从 business.baidu.models 导入。"""

from business.baidu.models import (
    Agreement,
    Credentials,
    LoginCase,
    LoginResult,
    LoginStatus,
    is_baidu_page,
)

__all__ = ["Agreement", "Credentials", "LoginCase", "LoginResult", "LoginStatus", "is_baidu_page"]
