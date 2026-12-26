"""运行配置与业务 YAML 分开加载。覆盖文件只替换显式声明的字段。"""

import os
import sys
from contextvars import ContextVar
from functools import cache
from math import isfinite
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
SETTINGS = ContextVar[dict | None]("ui_settings", default=None)
BROWSERS = ("auto", "chromium", "msedge", "chrome", "firefox", "webkit")


@cache
def load_yaml(relative_path: str) -> dict:
    with (ROOT / relative_path).open(encoding="utf-8") as file:
        return yaml.safe_load(file)


def resolve_browser(name: str) -> str:
    if name != "auto":
        return name
    if sys.platform == "win32" and not os.getenv("UI_BROWSER_PATH"):
        for key in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
            root = os.getenv(key)
            if root and (Path(root) / "Microsoft/Edge/Application/msedge.exe").is_file():
                return "msedge"
    return "chromium"


# 每个字段的合法值集中声明。bool 不能当成并发数或重跑次数。
def _positive(n):
    return type(n) is int and n > 0


def _nonnegative(n):
    return type(n) is int and n >= 0


_FIELDS = {
    "browser": {
        "name": BROWSERS,
        "headed": bool,
        "slowmo_ms": _nonnegative,
        "locale": lambda v: isinstance(v, str) and bool(v.strip()),
        "viewport_width": _positive,
        "viewport_height": _positive,
        "timeout_ms": _positive,
        "navigation_timeout_ms": _positive,
    },
    "execution": {
        "workers": lambda v: v == "auto" or _nonnegative(v),
        "reruns": _nonnegative,
        "reruns_delay_s": lambda v: _nonnegative(v) or type(v) is float and isfinite(v) and v >= 0,
        "trace_on_failure": bool,
    },
    "demo": {"headed": bool, "slowmo_ms": _nonnegative, "open_report": bool},
    "email": {
        "enabled": bool,
        "when": ("always", "on_failure"),
        "host": str,
        "port": lambda v: _positive(v) and v <= 65535,
        "security": ("ssl", "starttls"),
        "timeout_s": _positive,
        "username_env": str,
        "password_env": str,
        "sender": str,
        "to": list,
        "cc": list,
        "subject": str,
    },
}


class _SettingsLoader(yaml.SafeLoader):
    """拒绝同一分组或字段写两次，防止后一个值悄悄覆盖前一个。"""

    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise ValueError("运行配置中存在重复的 YAML 键")
        return mapping


def _read(path: Path) -> dict:
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=_SettingsLoader)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        # YAML 解析异常的原文可能含个人信息，只显示位置。
        mark = getattr(exc, "problem_mark", None)
        where = f" 第 {mark.line + 1} 行" if mark else ""
        raise ValueError(f"无法读取 {path.name}{where}，请检查路径、编码和 YAML 格式") from None
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层应为配置字典")
    for section, values in data.items():
        if section not in _FIELDS or not isinstance(values, dict):
            raise ValueError(f"{path.name} 配置分组无效 {section}")
        for key, value in values.items():
            rule = _FIELDS[section].get(key)
            if rule is None:
                raise ValueError(f"{path.name} 未知配置项 {section}.{key}")
            if isinstance(rule, type):
                valid = isinstance(value, rule)
            elif isinstance(rule, tuple):
                valid = value in rule
            else:
                valid = rule(value)
            if not valid:
                raise ValueError(f"{path.name} 配置值无效 {section}.{key}")
    return data


def load_settings(override: str | Path | None = None) -> dict:
    settings = _read(ROOT / "config.yaml")
    for section, fields in _FIELDS.items():
        for field in fields:
            if field not in settings.get(section, {}):
                raise ValueError(f"config.yaml 缺少配置项 {section}.{field}")
    path = ROOT / (override or "config.local.yaml")
    if override or path.exists():
        for section, values in _read(path).items():
            settings[section].update(values)
    return settings


def current_settings() -> dict:
    """同一次执行内，包括直接构造的 DriverManager，使用同一份配置快照。"""
    return SETTINGS.get() or load_settings()
