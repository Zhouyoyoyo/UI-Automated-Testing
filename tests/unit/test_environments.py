import pytest
import yaml

from core import config


@pytest.fixture
def project(tmp_path, monkeypatch):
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
    selected = config.load_settings(env="qa")
    assert selected["environment"] == "qa"
    assert selected["environments"]["qa"] == {
        "base_url": "https://qa.example.invalid/app/",
        "variables": {"title": "B", "limit": 1, "feature": True, "rate": 0.25},
    }


def test_local_override_does_not_change_aliased_environment(project):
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
    (project / "other.yaml").write_text(
        yaml.safe_dump({"environment": "other", "environments": {"other": entry}}), encoding="utf-8"
    )
    with pytest.raises(ValueError) as error:
        config.load_settings("other.yaml")
    assert "private" not in str(error.value)
