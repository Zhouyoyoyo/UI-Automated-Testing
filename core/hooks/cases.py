"""按数据行收集独立用例。Pytest 和 Allure 参数只传稳定的行 ID。"""

from copy import deepcopy
from pathlib import Path

import pytest

from core.config import ROOT
from core.data import load_dataset

# 每个 Pytest 配置对象维护自己的缓存。外层按数据来源分组，内层用行 ID 查找完整记录。
_DATASETS = pytest.StashKey[dict[tuple[str, Path, str | None], dict[str, dict]]]()


def _source(node, marker) -> tuple[str, Path, str | None]:
    """从测试节点与 cases 标记推导数据文件名、所在目录和可选的 Excel 工作表。"""
    # 文件、目录和工作表共同组成缓存键，同名文件或同一文件的不同工作表互不影响。
    sheet = marker.kwargs.get("sheet_name")
    name = marker.args[0] if marker.args else marker.kwargs.get("name")
    if node.path.is_relative_to(ROOT / "testcase"):
        # 例如 testcase/baidu/test_login.py 默认读取 testdata/baidu/login.yaml。
        relative = node.path.relative_to(ROOT / "testcase")
        if name is None:
            name = relative.stem.removeprefix("test_")
        return name, ROOT / "testdata" / relative.parent, sheet
    # 兼容原有的独立测试目录。
    if name is not None:
        return name, ROOT / "test_data", sheet
    return "data", node.path.parent, sheet


def _load_cases(
    name: str, directory: Path | None = None, sheet_name: str | None = None
) -> dict[str, dict]:
    """把校验过的单条或多条输入转换成按 ID 索引的字典，保留数据文件中的行顺序。"""
    data = load_dataset(name, root=ROOT, directory=directory, sheet_name=sheet_name)
    rows = [data] if isinstance(data, dict) else data
    return {row["id"]: row for row in rows}


def pytest_generate_tests(metafunc):
    """在收集时将一条带 cases 标记的测试按数据行展开。

    标记可传一个文件名和可选工作表名，测试必须请求 case 夹具。
    标记或数据有误时报告 UsageError，避免执行一部分后才发现数据不可用。
    """
    markers = list(metafunc.definition.iter_markers("cases"))
    if not markers:
        return
    marker = markers[0]
    if (
        len(markers) != 1
        or len(marker.args) > 1
        or marker.kwargs.keys() - {"name", "sheet_name"}
        or ("name" in marker.kwargs and (marker.args or not isinstance(marker.kwargs["name"], str)))
        or ("sheet_name" in marker.kwargs and not isinstance(marker.kwargs["sheet_name"], str))
        or (marker.args and not isinstance(marker.args[0], str))
    ):
        raise pytest.UsageError(
            "每个测试只能标记一次 @pytest.mark.cases，可指定文件名和 Excel 的 sheet_name"
        )
    if "case" not in metafunc.fixturenames:
        raise pytest.UsageError("使用 cases 标记的测试需要声明 case 参数")

    # Pytest 在按 live 筛选前展开参数。独立的真实演示无需读取离线数据。
    if metafunc.config.getoption("live", False) and not metafunc.definition.get_closest_marker(
        "live"
    ):
        return
    source = _source(metafunc.definition, marker)
    datasets = metafunc.config.stash.setdefault(_DATASETS, {})
    try:
        if source not in datasets:
            datasets[source] = _load_cases(*source)
    except ValueError as exc:
        raise pytest.UsageError(f"{metafunc.definition.nodeid} {exc}") from None
    params = []
    for case_id, row in datasets[source].items():
        # 禁用行保留测试项并标记为跳过，使用者仍可在报告中核对覆盖范围。
        marks = () if row.get("enabled", True) else pytest.mark.skip(reason="测试数据已禁用该行")
        params.append(pytest.param(case_id, id=case_id, marks=marks))
    # 间接参数化只把行 ID 交给 Pytest。账号和密码留在缓存中，不会成为参数名称。
    metafunc.parametrize("case", params, indirect=True)


def pytest_collection_modifyitems(items):
    """将参数化测试的 case_id 附到节点，主进程即可把报告与原始数据行关联。"""
    # 行 ID 是跨进程汇总使用的稳定标识，完整行数据只在 case 夹具内解包。
    for item in items:
        if (
            item.get_closest_marker("cases")
            and hasattr(item, "callspec")
            and "case" in item.callspec.params
        ):
            item.user_properties.append(("case_id", item.callspec.params["case"]))


@pytest.fixture
def case(request):
    """在实际执行时用 request.param 中的行 ID 取出并复制完整数据，供当前用例使用。"""
    marker = request.node.get_closest_marker("cases")
    if marker is None:
        pytest.fail("使用 case 参数需要 @pytest.mark.cases", pytrace=False)
    # 每次尝试都拿一份新数据，嵌套列表或字典的修改不会污染其他用例和重跑。
    source = _source(request.node, marker)
    return deepcopy(request.config.stash[_DATASETS][source][request.param])
