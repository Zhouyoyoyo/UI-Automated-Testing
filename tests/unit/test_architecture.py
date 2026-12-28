"""约束依赖方向，避免公共层重新依赖某个站点，或业务代码散落到数据目录。"""

import ast

from core.config import ROOT


def test_testdata_only_contains_data():
    for path in (ROOT / "testdata").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            assert path.suffix.lower() in {".yaml", ".yml", ".json", ".xlsx", ".csv"}, path


def test_dependencies_point_toward_core():
    forbidden = {
        "core": {"page", "flow", "testcase", "tests"},
        "page": {"flow", "testcase", "tests"},
        "flow": {"testcase", "tests"},
    }
    for layer, blocked in forbidden.items():
        for path in (ROOT / layer).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [entry.name for entry in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module]
                else:
                    continue
                assert not blocked.intersection(name.split(".")[0] for name in names), path
