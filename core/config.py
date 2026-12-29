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

from core.file_reader import FileReader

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
    """按项目根目录解析定位表路径，返回当前进程缓存的规则字典。

    Page 可以传入与自身同目录的绝对路径。调用方只读这些规则，
    具体的 Locator 由各个页面对象在自己绑定的窗口中创建。
    """
    return _read_locators((ROOT / relative_path).resolve())


@cache
def _read_locators(path: Path) -> dict:
    """在首次加载时确认定位表是按元素名索引的映射，拒绝列表等其他结构。"""
    # 同名定位表可分属不同业务目录，按完整路径缓存。
    data = read_mapping_or_list(path)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层应为字典")
    return data


def resolve_browser(name: str) -> str:
    """返回实际要启动的浏览器名。显式选择优先，auto 在 Windows 检查 Edge。"""
    if name != "auto":
        return name
    # 指定了可执行文件时，不选用会忽略该路径的品牌浏览器通道。
    if sys.platform == "win32" and not os.getenv("UI_BROWSER_PATH"):
        for key in ("ProgramFiles(x86)", "ProgramFiles", "LocalAppData"):
            root = os.getenv(key)
            if root and (Path(root) / "Microsoft/Edge/Application/msedge.exe").is_file():
                return "msedge"
    return "chromium"


# 每个字段的合法值集中声明。bool 不能当成并发数或重跑次数。
def _positive(n):
    """为视口尺寸、超时等参数检查严格正整数，排除布尔值。"""
    return type(n) is int and n > 0


def _nonnegative(n):
    """检查允许为零的整数字段，例如零个并发进程表示串行执行。"""
    return type(n) is int and n >= 0


def _retry_limit(v):
    """分类额度可以继承全局重跑上限，也可指定更小的非负次数。"""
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
        "result_timeout_ms": _positive,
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


def read_mapping_or_list(path: Path) -> object:
    """保留原有 YAML 读取入口，解析规则由 FileReader 统一维护。"""
    return FileReader.read_yaml(path)


def _read(path: Path) -> dict:
    """逐项检查一份配置，发现未知字段或无效值时抛出 ValueError。

    默认配置和覆盖文件共用这一步。覆盖文件可缺省字段，默认配置的完整性
    由 load_settings 额外检查。报错只列出配置位置，不回显未经检查的值。
    """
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
            # 三种规则分别约束类型、固定候选值和需要自行判断的取值范围。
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
    """校验环境名称与变量类型，并原地规范化本文件中出现的 base_url。

    局部覆盖可以只改 variables，因此留到合并完成后再确认每个环境都有基址。
    """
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
    """检查可用作导航基址的 HTTP(S) 地址，错误信息仅标识环境字段。"""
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
    # 末尾保留一个斜杠，使相对地址 login 解析到现有路径之下。
    return url.rstrip("/") + "/"


@dataclass(frozen=True)
class Environment:
    """当前环境的快照。真实演示直接访问固定入口，基址留空。"""

    name: str
    base_url: str | None
    variables: dict


class _Section(dict):
    """属性和原有字典接口共用同一份字段，避免维护两套默认值。"""

    __slots__ = ()

    def __getattr__(self, name):
        """允许通过 browser.name 读配置，缺少字段时遵循属性访问的异常约定。"""
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


class RuntimeSettings(_Section):
    """本轮运行使用的配置。保留分组字典，另提供当前环境的便捷访问入口。"""

    __slots__ = ()

    @property
    def environment(self) -> Environment:
        """按环境名取出配置，复制业务变量以隔离用例对字典的局部修改。"""
        name = self["environment"]
        entry = self["environments"][name]
        return Environment(name, entry["base_url"], entry["variables"].copy())


SETTINGS = ContextVar[RuntimeSettings | None]("ui_settings", default=None)


def load_settings(override: str | Path | None = None, *, env: str | None = None) -> RuntimeSettings:
    """从完整的 config.yaml 创建一份本次运行独占的配置。

    override 指定的文件替代可选的 config.local.yaml。环境名优先使用 env，
    其次取覆盖文件和默认文件。其余命令行选项由 Pytest 启动钩子应用。
    缺少必填项、环境不存在或配置结构错误都会抛出 ValueError。
    """
    settings = RuntimeSettings(_read(ROOT / "config.yaml"), live=False)
    # 要求项目默认值完整，避免换台机器后因没有个人配置而缺少必需字段。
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
    # 普通分组只合并一层，收件人等列表由覆盖文件整项替换。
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
    """返回已应用本轮配置的环境快照，供 env 夹具和其他调用方使用。"""
    return current_settings().environment
