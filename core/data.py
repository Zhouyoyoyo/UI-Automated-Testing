"""业务 YAML 的公共入口。框架检查结构，具体业务模型处理领域约束。"""

from pathlib import Path

from core.config import ROOT, read_mapping_or_list, valid_identifier


def load_dataset(
    name: str, *, expected: type[dict] | type[list] | None = None, root: Path = ROOT
) -> dict | list[dict]:
    """单个场景与多行数据共用相同的文件边界、标识和格式检查。"""
    if not valid_identifier(name):
        raise ValueError("需要 test_data 下的文件名，省略 .yaml，不允许路径")
    directory = root / "test_data"
    path = directory / f"{name}.yaml"
    if path.is_symlink() or directory.is_symlink():
        raise ValueError("测试数据不接受符号链接")
    data = read_mapping_or_list(path)
    if expected is dict and not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层应为字典")
    if expected is list and not isinstance(data, list):
        raise ValueError(f"{path.name} 顶层应为非空列表")
    if not isinstance(data, (dict, list)) or not data:
        raise ValueError(f"{path.name} 顶层应为非空列表或非空字典")

    ids = set()
    for index, row in enumerate([data] if isinstance(data, dict) else data, 1):
        where = f"{path.name} 第 {index} 项"
        if not isinstance(row, dict) or not row:
            raise ValueError(f"{where} 应为非空字典")
        key = row.get("id")
        if not valid_identifier(key):
            raise ValueError(f"{where} 需要合法的字符串 id")
        if key in ids:
            raise ValueError(f"{where} 的 id 重复")
        if not isinstance(row.get("enabled", True), bool):
            raise ValueError(f"{where} 的 enabled 应为布尔值")
        ids.add(key)
    return data
