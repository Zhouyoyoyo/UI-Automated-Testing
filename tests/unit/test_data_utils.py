"""验证离线表单使用的虚构数据生成器及其参数边界。"""

import re

import pytest

from core.data_utils import DataUtils


def test_generated_form_fields(monkeypatch):
    """验证邮箱和密码生成规则，并用确定的随机选择结果检查前导零。"""
    assert re.fullmatch(r"demo[a-f0-9]{10}@example\.invalid", DataUtils.random_email("demo"))
    assert re.fullmatch(r"[a-zA-Z0-9]{16}", DataUtils.random_password(16))
    # 固定选中数字表的首项，确保输出保留五个字符而不会转换为整数。
    monkeypatch.setattr("secrets.choice", lambda alphabet: alphabet[0])
    assert DataUtils.random_number(5) == "00000"


@pytest.mark.parametrize("length", [0, -1, True, 1.5])
def test_bad_length(length):
    """拒绝非正数、小数和布尔值，防止 Python 将 True 误当作长度 1。"""
    with pytest.raises(ValueError, match="正整数"):
        DataUtils.random_string(length)


def test_empty_alphabet():
    """字符集为空时需主动报错，避免把底层随机取样异常暴露给调用者。"""
    with pytest.raises(ValueError, match="字符集"):
        DataUtils.random_string(5, "")
