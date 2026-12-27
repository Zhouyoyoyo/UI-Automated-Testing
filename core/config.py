"""运行配置与业务 YAML 分开加载。覆盖文件只替换显式声明的字段。"""

import os
import re
import sys
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cache
from math import isfinite
from pathlib import Path
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
BROWSERS = ("auto", "chromium", "msedge", "chrome", "firefox", "webkit")

FAILURE_CATEGORIES = {
    "timeout": "操作超时",
    "network": "网络异常",
    "assertion": "断言失败",
    "business": "业务失败",
    "other": "其他异常",
}


def valid_identifier(value: object) -> bool:
    """环境名、数据集名和行 ID 共用这一规则，保证文件路径与报告标识可控。"""
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value))


def load_yaml(relative_path: str | Path) -> dict:
    return _read_locators((ROOT / relative_path).resolve())


@cache
def _read_locators(path: Path) -> dict:
    # 同名定位表可分属不同业务目录，按完整路径缓存。
    data = read_mapping_or_list(path)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层应为字典")
    return data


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


def _retry_limit(v):
    return v == "inherit" or _nonnegative(v)


_FIELDS = {
    "retry": dict.fromkeys(FAILURE_CATEGORIES, _retry_limit),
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


class _UniqueLoader(yaml.SafeLoader):
    """拒绝同一分组或字段写两次，防止后一个值悄悄覆盖前一个。"""

    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise ValueError("存在重复的 YAML 键")
        return mapping


def read_mapping_or_list(path: Path) -> object:
    try:
        return yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueLoader)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        # YAML 解析异常的原文可能含个人信息，只显示位置。
        mark = getattr(exc, "problem_mark", None)
        where = f" 第 {mark.line + 1} 行" if mark else ""
        raise ValueError(f"无法读取 {path.name}{where}，请检查路径、编码和 YAML 格式") from None


def _read(path: Path) -> dict:
    data = read_mapping_or_list(path)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层应为配置字典")
    for section, values in data.items():
        if section == "environment":
            if not isinstance(values, str) or not values:
                raise ValueError(f"{path.name} 的 environment 需要环境名")
            continue
        if section == "environments":
            _validate_environments(values)
            continue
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


def _validate_environments(entries: dict) -> None:
    if not isinstance(entries, dict):
        raise ValueError("environments 需要按环境名分组")
    for name, entry in entries.items():
        if not valid_identifier(name):
            raise ValueError("环境名应由字母、数字、点、下划线或短横线组成")
        if not isinstance(entry, dict) or entry.keys() - {"base_url", "variables"}:
            raise ValueError(f"environments.{name} 只支持 base_url 与 variables")
        variables = entry.get("variables", {})
        if not isinstance(variables, dict) or any(
            not isinstance(k, str) or not isinstance(v, (str, int, float, bool))
            for k, v in variables.items()
        ):
            raise ValueError(f"environments.{name}.variables 应为简单键值对")
        if "base_url" in entry:
            entry["base_url"] = _base_url(name, entry["base_url"])


def _base_url(name: str, url: str) -> str:
    error = f"environments.{name}.base_url 需要不含凭据、查询和片段的 HTTP(S) 地址"
    if not isinstance(url, str) or not url.isprintable() or re.search(r"[\\\s?#]", url):
        raise ValueError(error)
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
            raise ValueError
        if parts.port == 0:  # 同时触发 urllib 的端口范围检查。
            raise ValueError
    except ValueError:
        raise ValueError(error) from None
    return url.rstrip("/") + "/"


@dataclass(frozen=True)
class Environment:
    name: str
    base_url: str | None
    variables: dict


class _Section(dict):
    """属性和原有字典接口共用同一份字段，避免维护两套默认值。"""

    __slots__ = ()

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


class RuntimeSettings(_Section):
    __slots__ = ()

    @property
    def environment(self) -> Environment:
        name = self["environment"]
        entry = self["environments"][name]
        return Environment(name, entry["base_url"], entry["variables"].copy())


SETTINGS = ContextVar[RuntimeSettings | None]("ui_settings", default=None)


def load_settings(override: str | Path | None = None, *, env: str | None = None) -> RuntimeSettings:
    """读取并校验 YAML。Pytest 在启动时将命令行覆盖应用到本次独立的配置对象。"""
    settings = RuntimeSettings(_read(ROOT / "config.yaml"), live=False)
    for section, fields in _FIELDS.items():
        for field in fields:
            if field not in settings.get(section, {}):
                raise ValueError(f"config.yaml 缺少配置项 {section}.{field}")
    path = ROOT / (override or "config.local.yaml")
    overlay = _read(path) if override or path.exists() else {}
    selected = env if env is not None else overlay.get("environment", settings.get("environment"))
    settings["environment"] = selected
    environments = settings.setdefault("environments", {})
    for name, fields in overlay.get("environments", {}).items():
        # 原文件可能通过 YAML 锚点复用整组配置或变量。局部覆盖不能改动其他环境。
        entry = environments.get(name, {})
        environments[name] = {
            **entry,
            **fields,
            "variables": {**entry.get("variables", {}), **fields.get("variables", {})},
        }
    if selected not in environments:
        raise ValueError(f"未定义该环境，可选环境为 {', '.join(environments)}")
    for name, entry in environments.items():
        if not entry.get("base_url"):
            raise ValueError(f"environments.{name} 缺少 base_url")
        entry.setdefault("variables", {})
    for section in _FIELDS:
        settings[section] = _Section({**settings[section], **overlay.get(section, {})})
    return settings


def current_settings() -> RuntimeSettings:
    """执行期间返回进程内生效配置。直接调用框架时按本地配置解析浏览器。"""
    if (settings := SETTINGS.get()) is None:
        settings = load_settings()
        settings.browser["name"] = resolve_browser(settings.browser.name)
    return settings


def current_environment() -> Environment:
    return current_settings().environment
