import re

import pytest

from core.data_utils import DataUtils


def test_generated_form_fields(monkeypatch):
    assert re.fullmatch(r"demo[a-f0-9]{10}@example\.invalid", DataUtils.random_email("demo"))
    assert re.fullmatch(r"[a-zA-Z0-9]{16}", DataUtils.random_password(16))
    monkeypatch.setattr("secrets.choice", lambda alphabet: alphabet[0])
    assert DataUtils.random_number(5) == "00000"


@pytest.mark.parametrize("length", [0, -1, True, 1.5])
def test_bad_length(length):
    with pytest.raises(ValueError, match="正整数"):
        DataUtils.random_string(length)


def test_empty_alphabet():
    with pytest.raises(ValueError, match="字符集"):
        DataUtils.random_string(5, "")
