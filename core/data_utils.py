"""用例共用的虚构数据。生成器不读取文件、不连接浏览器、也不记录生成结果。"""

import secrets
import string


class DataUtils:
    """生成测试表单使用的临时字符串。业务需要的长度和前缀由调用方决定。"""

    @staticmethod
    def random_string(length: int, alphabet: str = string.ascii_letters + string.digits) -> str:
        """从给定字符集中独立抽取指定个数的字符，长度无效或字符集为空时拒绝生成。"""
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
        """将测试前缀和十位随机十六进制字符拼到保留域名下，避免使用真实邮箱。"""
        return f"{prefix}{secrets.token_hex(5)}@example.invalid"

    @staticmethod
    def random_password(length: int) -> str:
        """用默认的大小写字母和数字生成临时测试密码，长度由用例数据提供。"""
        return DataUtils.random_string(length)
