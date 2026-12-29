"""验证多环境的选择、变量合并及错误输入保护，整个过程只读写临时文件。"""

import pytest
import yaml

from core import config


@pytest.fixture
def project(tmp_path, monkeypatch):
    """用临时项目建立一个可重复的 qa 环境，返回写入局部覆盖文件的目录。"""
    # 固定环境样本，避免项目维护者更换环境名称或修改默认值时影响单测。
    data = yaml.safe_load((config.ROOT / "config.yaml").read_text(encoding="utf-8"))
    data["environment"] = "qa"
    data["environments"] = {
        "qa": {
            "base_url": "https://qa.example.invalid/app",
            "variables": {"title": "A", "limit": 1},
        }
    }
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    return tmp_path


def test_environment_selection_and_partial_overrides(project):
    """检查默认环境、本地选择和显式选择的优先顺序，以及环境变量逐键合并和地址规范化。"""
    assert config.load_settings()["environment"] == "qa"
    (project / "config.local.yaml").write_text(
        """environment: staging
environments:
  staging:
    base_url: http://localhost:8200
  qa:
    variables: {title: B, feature: true, rate: 0.25}
""",
        encoding="utf-8",
    )
    settings = config.load_settings()
    assert settings["environment"] == "staging"
    assert settings["environments"]["staging"]["base_url"] == "http://localhost:8200/"
    # 显式切回 qa 后仍应保留本地新增的字段，以及默认的 limit。
    selected = config.load_settings(env="qa")
    assert selected["environment"] == "qa"
    assert selected["environments"]["qa"] == {
        "base_url": "https://qa.example.invalid/app/",
        "variables": {"title": "B", "limit": 1, "feature": True, "rate": 0.25},
    }


def test_local_override_does_not_change_aliased_environment(project):
    """两个环境在 YAML 中共享同一份映射时，局部修改 lab 不能连带改变 qa。"""
    path = project / "config.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["environments"]["lab"] = data["environments"]["qa"]  # safe_dump 写出锚点与别名
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    (project / "config.local.yaml").write_text(
        "environments:\n  lab: {base_url: 'https://lab.example.invalid/', variables: {title: B}}",
        encoding="utf-8",
    )
    entries = config.load_settings(env="qa")["environments"]
    assert entries["qa"]["base_url"] == "https://qa.example.invalid/app/"
    assert entries["qa"]["variables"] == {"title": "A", "limit": 1}
    assert entries["lab"]["variables"] == {"title": "B", "limit": 1}


def test_unknown_environment_does_not_fall_back(project):
    """拼错环境名必须立即失败，防止误向默认环境执行测试。"""
    with pytest.raises(ValueError):
        config.load_settings(env="misspelled")


@pytest.mark.parametrize(
    "entry",
    [
        {"variables": {"title": "B"}},
        {"base_url": "file:///tmp/app"},
        {"base_url": "https:///missing-host"},
        {"base_url": "https://name:private@example.invalid/"},
        {"base_url": "https://example.invalid/?key=private"},
        {"base_url": "https://example.invalid/#private"},
        {"base_url": "https://example.invalid/", "variables": {"title": ["private"]}},
    ],
)
def test_invalid_environment_is_rejected_without_printing_values(project, entry):
    """校验地址协议、主机名及变量类型，错误信息不能回显带凭据的配置。"""
    (project / "other.yaml").write_text(
        yaml.safe_dump({"environment": "other", "environments": {"other": entry}}), encoding="utf-8"
    )
    with pytest.raises(ValueError) as error:
        config.load_settings("other.yaml")
    assert "private" not in str(error.value)
