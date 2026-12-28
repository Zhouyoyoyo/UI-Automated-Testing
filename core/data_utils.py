"""用例共用的虚构数据。生成器不读取文件、不连接浏览器、也不记录生成结果。"""

import secrets
import string


class DataUtils:
    @staticmethod
    def random_string(length: int, alphabet: str = string.ascii_letters + string.digits) -> str:
        if type(length) is not int or length < 1:
            raise ValueError("长度须为正整数")
        if not alphabet:
            raise ValueError("字符集不能为空")
        return "".join(secrets.choice(alphabet) for _ in range(length))

    @staticmethod
    def random_number(length: int) -> str:
        """保留前导零，适合按位数校验的表单。"""
        return DataUtils.random_string(length, string.digits)

    @staticmethod
    def random_email(prefix: str = "uitest") -> str:
        return f"{prefix}{secrets.token_hex(5)}@example.invalid"

    @staticmethod
    def random_password(length: int) -> str:
        return DataUtils.random_string(length)
