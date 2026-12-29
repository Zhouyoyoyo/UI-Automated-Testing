"""统一校验测试数据的路径、结构和行标识，具体字段交给业务层。"""

from pathlib import Path

from core.config import ROOT, valid_identifier
from core.file_reader import FileReader


def load_dataset(
    name: str,
    *,
    expected: type[dict] | type[list] | None = None,
    root: Path = ROOT,
    directory: Path | None = None,
    sheet_name: str | None = None,
) -> dict | list[dict]:
    """从项目内的指定目录读取并校验单条用例或一组参数行。

    name 只接受文件名，省略格式时按 YAML 读取。directory 指向数据目录，
    默认使用 root 下的 testdata。sheet_name 仅适用于 Excel 文件。
    expected 可指定 dict 或 list，返回值保留文件的顶层类型。路径不合法、
    数据为空、行 ID 重复或开关无效时，抛出 ValueError 并说明原因。
    """
    if not valid_identifier(name):
        raise ValueError("需要合法的数据文件名，不允许路径")
    if Path(name).suffix.lower() not in {".yaml", ".yml", ".json", ".xlsx", ".csv"}:
        name += ".yaml"
    root = root.absolute()
    if directory is None:
        directory = root / "testdata"
        # 仅当新目录不存在时兼容旧项目的目录名，禁止借助链接绕过路径检查。
        if not directory.exists() and not directory.is_symlink() and (root / "test_data").exists():
            directory = root / "test_data"
    path = root / directory / name
    if not path.is_relative_to(root) or ".." in path.parts:
        raise ValueError("测试数据路径必须位于项目内")
    # 检查业务目录的每一级，避免经上级符号链接跳出项目。
    if any(part.is_symlink() for part in (path, *path.parents) if part.is_relative_to(root)):
        raise ValueError("测试数据不接受符号链接")
    data = FileReader.read(path, sheet_name)
    if expected is dict and not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层应为字典")
    if expected is list and not isinstance(data, list):
        raise ValueError(f"{path.name} 顶层应为非空列表")
    if not isinstance(data, (dict, list)) or not data:
        raise ValueError(f"{path.name} 顶层应为非空列表或非空字典")

    # 单条数据也按一行检查。id 会进入测试名称和报告，必须在同一数据集内唯一。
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
        # CSV 原生字段都是字符串，只转换框架自身的开关，保留账号等字段的前导零。
        if path.suffix.lower() == ".csv" and "enabled" in row:
            flag = row["enabled"].strip().lower()
            if flag in ("true", "false"):
                row["enabled"] = flag == "true"
        if not isinstance(row.get("enabled", True), bool):
            raise ValueError(f"{where} 的 enabled 应为布尔值")
        ids.add(key)
    return data
