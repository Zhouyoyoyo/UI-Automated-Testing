"""按 YAML 行收集独立用例。Pytest 和 Allure 参数只传稳定的行 ID。"""

from copy import deepcopy
from pathlib import Path

import pytest

from core.config import ROOT
from core.data import load_dataset

_DATASETS = pytest.StashKey[dict[tuple[str, Path], dict[str, dict]]]()


def _source(node, marker) -> tuple[str, Path]:
    # 数据集名和目录共同作为缓存键，两个业务都用 data.yaml 时也不会读到对方的数据。
    return (marker.args[0], ROOT / "test_data") if marker.args else ("data", node.path.parent)


def _load_cases(name: str, directory: Path | None = None) -> dict[str, dict]:
    data = load_dataset(name, root=ROOT, directory=directory)
    rows = [data] if isinstance(data, dict) else data
    return {row["id"]: row for row in rows}


def pytest_generate_tests(metafunc):
    markers = list(metafunc.definition.iter_markers("cases"))
    if not markers:
        return
    marker = markers[0]
    if (
        len(markers) != 1
        or len(marker.args) > 1
        or marker.kwargs
        or (marker.args and not isinstance(marker.args[0], str))
    ):
        raise pytest.UsageError(
            '每个测试只能标记一次 @pytest.mark.cases 或 @pytest.mark.cases("文件名")'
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
        pytest.fail("使用 case 参数需要 @pytest.mark.cases", pytrace=False)
    # 每次尝试都拿一份新数据，嵌套列表或字典的修改不会污染其他用例和重跑。
    source = _source(request.node, marker)
    return deepcopy(request.config.stash[_DATASETS][source][request.param])
