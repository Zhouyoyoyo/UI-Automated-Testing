"""公共文件读取。只处理文件格式，不要求数据必须是测试用例。"""

import csv
import json
from contextlib import closing, contextmanager
from pathlib import Path

import yaml


class _FormatError(ValueError):
    """已经去除原始数据的格式错误，可以直接显示。"""


@contextmanager
def _read_errors(path: Path, kind: str):
    """隔离第三方解析器的异常原文，防止错误行中的账号、密码进入报告。"""
    try:
        yield
    except _FormatError as exc:
        raise ValueError(f"{path.name} {exc}") from None
    except Exception as exc:
        # YAML 从零开始记行，JSON 已给出从一开始的行号，统一为编辑器里的行号。
        mark = getattr(exc, "problem_mark", None)
        line = mark.line + 1 if mark else getattr(exc, "lineno", None)
        where = f" 第 {line} 行" if line else ""
        check = "路径、工作表名称" if kind == "Excel" else "路径、编码"
        raise ValueError(f"无法读取 {path.name}{where}，请检查{check}和 {kind} 格式") from None


class _UniqueLoader(yaml.SafeLoader):
    """沿用 YAML 安全加载器，额外检查各层映射是否有重名键。"""

    def construct_mapping(self, node, deep=False):
        """字典会覆盖同名键，通过比较构造前后的条目数发现被覆盖的字段。"""
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise _FormatError("存在重复的 YAML 键")
        return mapping


def _unique_json(pairs):
    """在 JSON 对象还保留原始键值对时检查重复键，成功后返回字典。"""
    mapping = dict(pairs)
    if len(mapping) != len(pairs):
        raise _FormatError("存在重复的 JSON 键")
    return mapping


def _rows(rows) -> list[dict]:
    """CSV、Excel 共用表头约束，避免重复列被 dict 静默覆盖。"""
    header = next(rows, ())
    if not header or any(not isinstance(key, str) or not key.strip() for key in header):
        raise _FormatError("首行应为非空文本表头")
    keys = [key.strip() for key in header]
    if len(set(keys)) != len(keys):
        raise _FormatError("表头存在重复列名")
    # 从第二行开始计数，跳过空行后仍能报告列数不匹配的原始行号。
    result = []
    for number, row in enumerate(rows, 2):
        if all(value is None or value == "" for value in row):
            continue
        if len(row) != len(keys):
            raise _FormatError(f"第 {number} 行列数与表头不一致")
        result.append(dict(zip(keys, row, strict=True)))
    return result


class FileReader:
    """按扩展名读取，或直接调用对应格式的方法。文本文件使用 UTF-8，可带 BOM。"""

    @staticmethod
    def read(path: str | Path, sheet_name: str | None = None):
        """按后缀选择读取器，返回解析后的文档对象或表格行字典列表。

        非 Excel 文件不能指定工作表。格式不支持或读取失败时抛出 ValueError。
        这里不要求存在用例 ID，运行配置与定位表也可以复用这些读取器。
        """
        suffix = Path(path).suffix.lower()
        if suffix == ".xlsx":
            return FileReader.read_excel(path, sheet_name)
        if sheet_name is not None:
            raise ValueError("只有 .xlsx 文件可以指定 sheet_name")
        reader = {
            ".yaml": FileReader.read_yaml,
            ".yml": FileReader.read_yaml,
            ".json": FileReader.read_json,
            ".csv": FileReader.read_csv,
        }.get(suffix)
        if reader is None:
            raise ValueError("仅支持 YAML、JSON、CSV 或 Excel (.xlsx) 文件")
        return reader(path)

    @staticmethod
    def read_yaml(path: str | Path):
        """按 UTF-8 读取可带 BOM 的 YAML，拒绝重复键并保留原始数据结构。"""
        path = Path(path)
        with _read_errors(path, "YAML"):
            return yaml.load(path.read_text(encoding="utf-8-sig"), Loader=_UniqueLoader)

    @staticmethod
    def read_json(path: str | Path):
        """读取 JSON 文档，通过键值对回调逐层校验对象，保留数字和布尔值类型。"""
        path = Path(path)
        with _read_errors(path, "JSON"):
            return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_json)

    @staticmethod
    def read_csv(path: str | Path) -> list[dict]:
        """以首行为列名读取 CSV，保留原始字符串和前导零，由 csv 模块处理换行。"""
        path = Path(path)
        with _read_errors(path, "CSV"), path.open(encoding="utf-8-sig", newline="") as file:
            return _rows(csv.reader(file, strict=True))

    @staticmethod
    def read_excel(path: str | Path, sheet_name: str | None = None) -> list[dict]:
        """默认读活动表，保留单元格类型。公式仅读取文件已保存的结果。"""
        # 仅 Excel 入口加载解析库，避免普通 YAML 测试在每个 worker 启动时导入。
        from openpyxl import load_workbook

        path = Path(path)
        if path.suffix.lower() != ".xlsx":
            raise ValueError("Excel 文件需要 .xlsx 格式")
        # 只读工作簿仍持有文件句柄。即使工作表不存在或表头校验失败也要关闭。
        with (
            _read_errors(path, "Excel"),
            closing(load_workbook(path, read_only=True, data_only=True, keep_links=False)) as book,
        ):
            sheet = book.active if sheet_name is None else book[sheet_name]
            return _rows(sheet.values)
