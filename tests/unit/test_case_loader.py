import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import Workbook

from core import config
from core.data import load_dataset
from core.file_reader import FileReader
from core.hooks import cases


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("[]", "非空列表"),
        ("- ", "非空字典"),
        ("- account: private", "字符串 id"),
        ("- id: 123", "字符串 id"),
        ("- id: private@example.invalid", "字符串 id"),
        ("- {id: a, enabled: 0}", "布尔值"),
        ("- id: a\n- id: a", "id 重复"),
        ("- {id: a, account: private, account: b}", "重复"),
    ],
    ids=["empty", "null", "missing", "numeric", "unsafe", "bad-flag", "same-id", "same-key"],
)
def test_invalid_cases_do_not_echo_data(tmp_path, monkeypatch, source, message):
    monkeypatch.setattr(cases, "ROOT", tmp_path)
    (tmp_path / "testdata").mkdir()
    (tmp_path / "testdata/rows.yaml").write_text(source, encoding="utf-8")
    with pytest.raises(ValueError, match=message) as exc:
        cases._load_cases("rows")
    assert "private" not in str(exc.value)


@pytest.mark.parametrize("name", ["../outside", "/outside", r"..\outside", "C:outside"])
def test_no_paths_in_marker(name):
    with pytest.raises(ValueError, match="路径"):
        cases._load_cases(name)


@pytest.mark.parametrize(
    ("source", "expected", "message"),
    [
        ("- id: row", dict, "顶层应为字典"),
        ("id: single", list, "顶层应为非空列表"),
        ("{}", dict, "非空字典"),
        ("account: private", dict, "字符串 id"),
        ("id: single\nenabled: 'false'\naccount: private", dict, "布尔值"),
    ],
    ids=["list-as-dict", "dict-as-list", "empty-dict", "missing-id", "quoted-flag"],
)
def test_dataset_shape_and_single_row_fields(tmp_path, source, expected, message):
    (tmp_path / "testdata").mkdir()
    (tmp_path / "testdata/demo.yaml").write_text(source, encoding="utf-8")
    with pytest.raises(ValueError, match=message) as exc:
        load_dataset("demo", expected=expected, root=tmp_path)
    assert "demo.yaml" in str(exc.value)
    assert "private" not in str(exc.value)


@pytest.mark.parametrize("directory", [False, True], ids=["file", "directory"])
def test_dataset_rejects_symlinks(tmp_path, directory):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "demo.yaml").write_text("id: valid", encoding="utf-8")
    link = tmp_path / "testdata"
    if not directory:
        link.mkdir()
        link /= "demo.yaml"
        outside /= "demo.yaml"
    try:
        link.symlink_to(outside, target_is_directory=directory)
    except (NotImplementedError, OSError):
        pytest.skip("当前文件系统或账户不支持创建符号链接")
    with pytest.raises(ValueError, match="符号链接"):
        load_dataset("demo", root=tmp_path)


def test_dataset_stays_inside_project(tmp_path):
    for directory in (tmp_path.parent, Path("login/../other")):
        with pytest.raises(ValueError, match="项目内"):
            load_dataset("data", directory=directory, root=tmp_path)


def test_dataset_rejects_linked_parent(tmp_path):
    (tmp_path / "original/login").mkdir(parents=True)
    (tmp_path / "original/login/data.yaml").write_text("id: valid", encoding="utf-8")
    try:
        (tmp_path / "link").symlink_to(tmp_path / "original", target_is_directory=True)
    except (NotImplementedError, OSError):
        pytest.skip("当前文件系统或账户不支持创建符号链接")
    with pytest.raises(ValueError, match="符号链接"):
        load_dataset("data", directory=tmp_path / "link/login", root=tmp_path)


def test_marker_requires_one_dataset_and_case_fixture():
    marker = pytest.mark.cases("rows").mark
    definition = SimpleNamespace(iter_markers=lambda _: [marker])
    metafunc = SimpleNamespace(definition=definition, fixturenames=["ui"])
    with pytest.raises(pytest.UsageError, match="case 参数"):
        cases.pytest_generate_tests(metafunc)
    definition.iter_markers = lambda _: [pytest.mark.cases("rows", name="duplicate").mark]
    with pytest.raises(pytest.UsageError, match="标记一次"):
        cases.pytest_generate_tests(metafunc)
    definition.iter_markers = lambda _: [marker, marker]
    with pytest.raises(pytest.UsageError, match="标记一次"):
        cases.pytest_generate_tests(metafunc)


def test_case_ids_skip_and_data_isolation(tmp_path):
    # 在独立进程验证真实收集、参数序列化和每次调用的数据副本。
    tests = tmp_path / "testcase/baidu/form"
    data = tmp_path / "testdata/baidu/form"
    tests.mkdir(parents=True)
    data.mkdir(parents=True)
    (data / "login.yaml").write_text(
        "- {id: normal, accounts: [private]}\n- {id: later, enabled: false}", encoding="utf-8"
    )
    (data / "entry.yaml").write_text("id: single\nform: {account: private}", encoding="utf-8")
    (data / "rows.csv").write_text("id,enabled,account\ncsv,false,007", encoding="utf-8-sig")
    (data / "rows.json").write_text('[{"id": "json", "account": "007"}]', encoding="utf-8")
    book = Workbook()
    for sheet, row_id in [(book.active, "first"), (book.create_sheet("登录"), "second")]:
        sheet.append(["id", "account"])
        sheet.append([row_id, "007"])
    book.save(data / "rows.xlsx")
    book.close()
    (tmp_path / "conftest.py").write_text(
        "from pathlib import Path\nfrom core.hooks import cases\n"
        "cases.ROOT = Path(__file__).parent\npytest_plugins = ['core.hooks.cases']\n",
        encoding="utf-8",
    )
    (tests / "test_login.py").write_text(
        """
import pytest

@pytest.mark.cases
@pytest.mark.parametrize("repeat", [1, 2])
def test_form(case, request, repeat):
    assert request.node.callspec.params["case"] == case["id"] == "normal"
    assert case["accounts"].pop() == "private"

@pytest.mark.cases("entry")
def test_single(case, request):
    assert request.node.callspec.params["case"] == case["id"] == "single"
    assert case["form"]["account"] == "private"
    assert ("case_id", "single") in request.node.user_properties

@pytest.mark.cases("rows.csv")
def test_csv(case):
    pytest.fail("禁用行不应运行")

@pytest.mark.cases("rows.json")
def test_json(case):
    assert case["account"] == "007"

@pytest.mark.cases("rows.xlsx")
def test_default_sheet(case):
    assert case["id"] == "first"

@pytest.mark.cases(name="rows.xlsx", sheet_name="登录")
def test_named_sheet(case):
    assert case == {"id": "second", "account": "007"}
""",
        encoding="utf-8",
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    env.update(PYTHONPATH=str(cases.ROOT), PYTHONUTF8="1")
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--alluredir=results"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    reports = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in (tmp_path / "results").glob("*-result.json")
    ]
    results = []
    for report in reports:
        params = {p["name"]: p["value"] for p in report["parameters"]}
        results.append((params["case"], report["status"]))
    assert sorted(results) == [
        ("'csv'", "skipped"),
        ("'first'", "passed"),
        ("'json'", "passed"),
        ("'later'", "skipped"),
        ("'later'", "skipped"),
        ("'normal'", "passed"),
        ("'normal'", "passed"),
        ("'second'", "passed"),
        ("'single'", "passed"),
    ]


def test_file_reader_does_not_require_case_schema(tmp_path):
    locators = tmp_path / "elements.yml"
    locators.write_text('account: "用户名"', encoding="utf-8-sig")
    assert config.load_yaml(locators) == FileReader.read(locators) == {"account": "用户名"}
    table = tmp_path / "form.csv"
    table.write_text(' 账号 ,提示\n\n007,"你好, 测试"\n', encoding="utf-8-sig")
    assert FileReader.read_csv(str(table)) == [{"账号": "007", "提示": "你好, 测试"}]
    with pytest.raises(ValueError, match="sheet_name"):
        FileReader.read(table, sheet_name="登录")
    with pytest.raises(ValueError, match="仅支持"):
        FileReader.read(tmp_path / "test.txt")


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("login.yml", "x: {a: private, a: 2}", "重复"),
        ("login.yaml", "!!python/object:private {}", "YAML"),
        ("login.json", '{"x":{"a":"private","a":1}}', "重复"),
        ("login.json", '{"x":"private"', "JSON"),
        ("login.csv", "id, id\nfirst,private", "重复"),
        ("login.csv", "id,\nfirst,private", "表头"),
        ("login.csv", "id\nfirst,private", "列数"),
        ("login.xlsx", "private", "Excel"),
    ],
    ids=["yaml-key", "unsafe-tag", "json-key", "json", "csv-key", "empty", "width", "xlsx"],
)
def test_file_errors_hide_raw_content(tmp_path, name, content, message):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message) as exc:
        FileReader.read(path)
    assert name in str(exc.value)
    assert "private" not in str(exc.value)


def test_excel_preserves_types_and_validates_sheet(tmp_path):
    path = tmp_path / "login.xlsx"
    book = Workbook()
    book.active.append(["id", "id"])
    sheet = book.create_sheet("登录")
    sheet.append(["id", "enabled", "count"])
    sheet.append(["first", False, 0])
    book.active = sheet
    book.save(path)
    book.close()
    assert FileReader.read_excel(path) == [{"id": "first", "enabled": False, "count": 0}]
    with pytest.raises(ValueError, match="重复"):
        FileReader.read_excel(path, "Sheet")
    with pytest.raises(ValueError, match="工作表名称") as exc:
        FileReader.read_excel(path, "private")
    assert "private" not in str(exc.value)
