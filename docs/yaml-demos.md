# 用 YAML 管理环境、用例数据和失败重跑

在项目根目录运行以下示例，先按 [README](../README.md#命令行运行) 装好依赖和浏览器。运行参数统一放在 [config.yaml](../config.yaml)，业务输入和预期按场景放在 [test_data](../test_data)。三个 Demo 都可以离线运行。每次运行会更新 `reports/index.html` 和 `reports/summary.json`。

## 1. 切换环境

```powershell
python -m pytest tests/offline/test_environment.py --env uat --no-email -q
```

[订单审批用例](../tests/offline/test_environment.py) 先让申请人和审批人分别打开 `orders/42`，确认标题中含有环境名和店铺名。审批人点击“通过”，申请人刷新后也应看到“已通过”。将 `uat` 换成 `dev` 即可复用同一段代码。示例的两个 Context 都拦截请求并返回本地响应，仓库中的 `.invalid` 域名只用于演示。

要新增一个环境，可以在 `config.local.yaml` 写下差异。以下示例使用保留域名，接入自己的应用时替换为测试站地址。

```yaml
environment: lab
environments:
  lab:
    base_url: https://lab.example.invalid/app/
    variables:
      shop: 集成店铺
      order_id: "0042"
```

- 环境选择顺序为 `--env`、指定覆盖文件或个人配置、项目默认值 `test`。`--ui-config=文件路径` 替代个人配置。只改已存在环境的一个变量时，其他变量继续保留。
- 地址必须为 HTTP(S)，支持路径前缀，不接受内嵌账号、查询或片段。框架补齐末尾的 `/`。变量支持字符串、数字和布尔值。要保留前导零，请加引号。
- [DriverManager](../core/driver.py) 创建每个用户的 Context 时传入 `base_url`。`ui.goto("orders/42")` 保留 `/app/`，`ui.goto("/orders/42")` 从站点根目录开始。绝对地址仍直接打开。切换环境不会改写百度演示的站点。
- 用例只需要打开页面时直接用 `ui`。要验证当前店铺才加 `env`，读取 `env.name`、`env.base_url` 或 `env.variables["shop"]`。变量每次执行独立复制。自行创建的原生 `browser.new_context()` 需要自行传地址。

## 2. 一条测试函数跑多组数据

```powershell
python -m pytest tests/offline/test_yaml_cases.py --no-email -q
python -m pytest "tests/offline/test_yaml_cases.py::test_save_note[note-trim]" --no-email -q
```

第一条运行三种输入，第二条只运行去除首尾空格的场景。[备注表单](../tests/offline/test_yaml_cases.py) 用 `set_content` 准备页面。页面就绪后，用例只需读取当前行的输入和预期。

```python
import pytest


@pytest.mark.cases("notes")
def test_save_note(ui, case):
    # 本段假设表单已打开，完整离线页面见上面的链接。
    ui.fill(ui.page.get_by_label("备注"), case["note"])
    ui.click(ui.page.get_by_role("button", name="保存"))
    ui.expect_text(ui.page.get_by_role("status"), case["expected"])
```

例如要覆盖一条带标点的备注，在 [notes.yaml](../test_data/notes.yaml) 末尾追加以下内容。再次运行第一条命令即可得到四条结果，原来的三条 ID 都不会变。

```yaml
- id: note-punctuation
  note: "  收货后，请复核！  "
  expected: "已保存「收货后，请复核！」"
```

- 每个函数使用一个 `cases` 标记，填写 `test_data/` 下的文件名，省略 `.yaml`。多行用非空列表，单行也可直接写 `{id: note-new, note: "你好", expected: "已保存「你好」"}`。每行需有唯一字符串 `id`。可选 `enabled: false` 会保留一条跳过记录。输入与预期字段由测试函数定义。
- 环境名、文件名主体和行 ID 都以英文字母或数字开头，可含 `.`、`_` 和 `-`，最长 64 个字符。重复键、重复 ID、路径、无效开关等会在运行前报错。需要中文说明时，在行内添加 `description` 即可在用例中读取。
- [数据插件](../hooks/cases.py) 收集时只将 ID 用作 Pytest 参数。每次取 `case` 都复制整行，修改嵌套数据不会影响重跑。只想检查收集结果时用 `python -m pytest tests/offline/test_yaml_cases.py --collect-only -q`。

[统一数据入口](../core/data.py) 检查文件名、重复键、行标识和开关。文件及 `test_data` 目录不使用符号链接。单个有明确字段的业务场景可以像 [LoginCase.load()](../business/baidu/models.py) 一样调用 `load_dataset("baidu_login", expected=dict)`，再在业务模型中验证字段。`enabled` 是参数行开关，百度的单场景模型只接受自己的五个字段。

## 3. 按失败类型重跑

```powershell
python -m pytest examples/retry_demo.py --ui-config=examples/retry.yaml --no-email -q
```

[重跑演示](../examples/retry_demo.py) 故意让保存按钮首次不可用，并在另一条用例的前两次尝试模拟连接重置。它放在 `examples/`，日常回归不会触发这些故障。使用 [示例配置](../examples/retry.yaml) 时，终端显示 `2 passed, 3 rerun`，项目报告显示两条“重试通过”，分别有 2 次和 3 次尝试。

项目默认 `execution.reruns: 0`。需要在自己的离线项目启用上述策略时，可把下面几行写入个人配置。

```yaml
execution:
  reruns: 2
  reruns_delay_s: 0.1
retry:
  timeout: 1
  network: inherit
  assertion: 0
  business: 0
  other: 0
```

| 类别 | [分类规则](../hooks/retry.py) | 上述配置下的效果 |
| --- | --- | --- |
| `timeout` | Python 或 Playwright 的 `TimeoutError` | 首次超时可再试 1 次 |
| `network` | 连接异常、DNS 解析异常、已识别的浏览器网络错误码 | 沿用上限，最多再试 2 次 |
| `assertion` | `AssertionError`，包括 `assert` 和 Playwright 的断言失败 | 立即保留失败 |
| `business` | 用例主动调用 `pytest.fail(...)` | 立即保留失败 |
| `other` | 其他异常，包括程序错误、未识别的浏览器错误 | 立即保留失败 |

`execution.reruns` 表示首次之外的总次数。`inherit` 沿用次数，0 禁止该类重跑，正整数进一步限制尝试序号。类别切换不会重新计数。例如首轮网络失败，第二轮超时，配置中的 `timeout: 1` 会让用例在第二轮结束。若同一轮断言失败且清理超时，断言失败会阻止整轮重跑。

已有 `pytest-rerunfailures` 插件负责计数和间隔，`--reruns` 可替换全局默认值。已有 `@pytest.mark.flaky` 按插件规则调整单条次数，分类限制仍有效。`--only-rerun` 和 `--rerun-except` 可以再筛选。`--live` 仍保持单次串行并关闭 Trace。重跑会重新运行准备、测试和清理，涉及写入的用例应保证重复执行不会产生多笔业务数据。

## 4. 从报告反查一次执行

| 查看位置 | 能回答的问题 |
| --- | --- |
| HTML 页首及 JSON 的 `runtime.environment`、`runtime.retry` | 本轮选了哪个环境，默认允许哪些异常重跑 |
| `cases[].nodeid`、`cases[].case_id` | 是哪条测试、哪行数据，能否用 nodeid 单独执行 |
| `cases[].attempts[].business_status`、`business_message` | 这次尝试的业务状态和脱敏提示。审批成功的示例为 `approved` 和“订单 42 审批通过” |
| `cases[].attempts[].failures` | 哪个阶段失败及类别，例如 `{"call": "timeout"}`。准备和清理对应 `setup`、`teardown` |
| 失败尝试的 `retried`、后续尝试的动作与截图 | 是否真的进入下一轮，哪一步恢复，最终结果是否为 `flaky` |

环境配置和数据行不会整份写入汇总。ID、动作名称、页面回显、原生异常、截图和 Trace 仍可能带出业务信息，只使用非敏感演示数据。多进程时由主进程统一汇总，按最终结果执行[报告邮件策略](runtime-config.md#配置报告邮件)。
