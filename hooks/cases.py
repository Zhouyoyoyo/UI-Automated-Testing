"""按 YAML 行收集独立用例。Pytest 和 Allure 参数只传稳定的行 ID。"""

from copy import deepcopy

import pytest

from core.config import ROOT, read_mapping_or_list, valid_identifier

_DATASETS = pytest.StashKey[dict[str, dict[str, dict]]]()


def _load_cases(name: str) -> dict[str, dict]:
    if not valid_identifier(name):
        raise ValueError("cases 需要 test_data 下的文件名，省略 .yaml，不允许路径")
    directory = ROOT / "test_data"
    path = directory / f"{name}.yaml"
    if path.is_symlink() or directory.is_symlink():
        raise ValueError("cases 不接受符号链接")
    rows = read_mapping_or_list(path)
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path.name} 顶层应为非空列表")

    cases = {}
    for index, row in enumerate(rows, 1):
        where = f"{path.name} 第 {index} 项"
        if not isinstance(row, dict) or not row:
            raise ValueError(f"{where} 应为非空字典")
        case_id = row.get("id")
        if not valid_identifier(case_id):
            raise ValueError(f"{where} 需要合法的字符串 id")
        if case_id in cases:
            raise ValueError(f"{where} 的 id 重复")
        if not isinstance(row.get("enabled", True), bool):
            raise ValueError(f"{where} 的 enabled 应为布尔值")
        cases[case_id] = row
    return cases


def pytest_generate_tests(metafunc):
    markers = list(metafunc.definition.iter_markers("cases"))
    if not markers:
        return
    marker = markers[0]
    if (
        len(markers) != 1
        or len(marker.args) != 1
        or marker.kwargs
        or not isinstance(marker.args[0], str)
    ):
        raise pytest.UsageError('每个测试只能标记一次 @pytest.mark.cases("文件名")')
    if "case" not in metafunc.fixturenames:
        raise pytest.UsageError("使用 cases 标记的测试需要声明 case 参数")

    # Pytest 在按 live 筛选前展开参数。独立的真实演示无需读取离线数据。
    if metafunc.config.getoption("live", False) and not metafunc.definition.get_closest_marker(
        "live"
    ):
        return
    name = marker.args[0]
    datasets = metafunc.config.stash.setdefault(_DATASETS, {})
    try:
        if name not in datasets:
            datasets[name] = _load_cases(name)
    except ValueError as exc:
        raise pytest.UsageError(f"{metafunc.definition.nodeid} {exc}") from None
    params = []
    for case_id, row in datasets[name].items():
        marks = () if row.get("enabled", True) else pytest.mark.skip(reason="YAML 已禁用该行")
        params.append(pytest.param(case_id, id=case_id, marks=marks))
    metafunc.parametrize("case", params, indirect=True)


def pytest_collection_modifyitems(items):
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
    marker = request.node.get_closest_marker("cases")
    if marker is None:
        pytest.fail('使用 case 参数需要 @pytest.mark.cases("文件名")', pytrace=False)
    # 每次尝试都拿一份新数据，嵌套列表或字典的修改不会污染其他用例和重跑。
    return deepcopy(request.config.stash[_DATASETS][marker.args[0]][request.param])
