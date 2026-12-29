"""约束依赖方向，避免公共层重新依赖某个站点，或业务代码散落到数据目录。"""

import ast

from core.config import ROOT


def test_testdata_only_contains_data():
    """检查 TestData 中每个文件的扩展名，防止把执行脚本与测试输入混放。"""
    for path in (ROOT / "testdata").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            assert path.suffix.lower() in {".yaml", ".yml", ".json", ".xlsx", ".csv"}, path


def test_dependencies_point_toward_core():
    """静态扫描各层的绝对导入，防止公共代码绑定某个页面或上层用例。"""
    forbidden = {
        "core": {"page", "flow", "testcase", "tests"},
        "page": {"flow", "testcase", "tests"},
        "flow": {"testcase", "tests"},
    }
    for layer, blocked in forbidden.items():
        for path in (ROOT / layer).rglob("*.py"):
            # 直接分析导入语句，避免为检查依赖而执行模块的初始化代码。
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [entry.name for entry in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module]
                else:
                    continue
                # 只匹配顶层包名，无论导入模块本身还是导入其下的对象，都遵守同一规则。
                assert not blocked.intersection(name.split(".")[0] for name in names), path
