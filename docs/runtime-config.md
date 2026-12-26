# 运行参数与报告邮件

平时只需修改项目根目录的 [config.yaml](../config.yaml)。环境、浏览器、并发、重跑和邮件设置会同时用于从 IDE 和命令行启动的 Pytest。Windows 的 [run_demo.cmd](../run_demo.cmd) 也读这份配置。

## 先用一份配置跑起来

在根目录创建 `config.local.yaml`，以下内容即可在本机打开 Edge，使用两个 worker，遇到超时或网络异常后等待 1 秒再重跑一次。这个可选文件已加入 .gitignore，可以只填写自己需要改的字段。

```yaml
browser:
  name: msedge
  headed: true
execution:
  workers: 2
  reruns: 1
  reruns_delay_s: 1
  trace_on_failure: true
```

在已经安装好依赖的终端执行以下命令。也可在 Pytest 运行配置里直接填相同的附加参数。

```powershell
# 只跑四窗口 Demo 的三个测试，使用上面的 YAML
python -m pytest tests/offline/test_two_users_four_windows.py -q

# 临时改用无头 Chromium，串行、不重跑、不录 Trace、不发邮件
python -m pytest --browser chromium --headless -n 0 --reruns 0 --no-ui-trace --no-email

# 单独选用一份覆盖文件，不加载 config.local.yaml
python -m pytest --ui-config=profiles/nightly.yaml --no-email
```

最后一条中的 `profiles/nightly.yaml` 是自备文件。相对路径从项目根目录算起，绝对路径也可以。指定仓库外的文件时请用 `--ui-config=路径` 写法，避免 Pytest 把路径当成待收集的测试目录。

## 哪个参数最终生效？

1. [config.yaml](../config.yaml) 提供完整默认值，也是运行参数的清单。每个分组和字段只写一次。
2. 自动读取 `config.local.yaml`。使用 `--ui-config` 时改用指定的覆盖文件，不再叠加个人文件。按字段覆盖，列表整体替换。
3. 显式命令行参数优先。`--slowmo 0`、`-n 0`、`--reruns 0` 和各个关闭开关均可覆盖 YAML。运行结束后，在 `reports/index.html` 顶部或 `reports/summary.json` 的 `runtime` 核对生效值。
4. 真实百度演示单次串行，始终关闭重跑和 Trace。`--live` 使用百度演示自身的入口地址，不套用多环境地址、`execution` 或 `retry` 策略。显式要求并发、正数重跑或启用 Trace 会报错，避免误提交。使用 `--live` 不会自动禁用已启用的邮件，可另加 `--no-email`。

键名拼错、参数类型或范围不对、指定文件不存在时，启动阶段报错。布尔值用 `true` 或 `false`，数字不要加引号。测试数据和页面定位继续分别在 [test_data](../test_data) 和 [locators](../locators) 维护。

## 在代码中读生效值

运行中的用例、浏览器夹具和报告都从 [current_settings()](../core/config.py) 读取本进程的生效配置。通常只需要 `env` 夹具。要验证启动参数时，可在已有测试中读取以下字段。

```python
from core.config import current_settings

settings = current_settings()
assert settings.browser.name == settings["browser"]["name"]
assert settings.execution.reruns == settings["execution"]["reruns"]
assert settings.environment.name == settings["environment"]
base_url = settings.environment.base_url
```

把配置视作只读。`load_settings()` 用于启动前检查 YAML，在用例中重新调用会丢失命令行覆盖。主进程在 xdist 展开节点后记录实际的 `workers`，各 worker 读取分配给本轮的总数。`--force-reruns` 优先于 `--reruns`。这里显示全局次数，某条用例是否再次执行还受标记、分类和过滤条件影响。`--live` 下环境名为 `baidu-live`，基础地址为 `None`，业务使用演示自己的绝对地址。

## 多环境与数据

`environment` 选定本轮环境，默认 `test`。`--env uat` 可以临时切到验收环境。`environments.<名称>.base_url` 由 DriverManager 应用到每个用户的 Context，`variables` 按键覆盖。测试函数按需接收 `env`。未定义的环境会在运行前报错，不会自动回退。

`@pytest.mark.cases("notes")` 单独从 [test_data/notes.yaml](../test_data/notes.yaml) 读取数据。一组业务数据可以在不同环境复用。详见[三个 Demo、数据格式与报告示例](yaml-demos.md)。

## 浏览器与启动方式

| YAML 字段 | 临时覆盖 | 作用 |
| --- | --- | --- |
| `browser.name` | `--browser` | `auto` 在 Windows 优先检测 Edge，其余情况用 Chromium。可明确指定 `chromium`、`msedge`、`chrome`、`firefox`、`webkit` |
| `browser.headed` | `--headed` 或 `--headless` | 普通 Pytest 和脚本离线模式是否显示窗口 |
| `browser.slowmo_ms` | `--slowmo 100` | 每次浏览器操作的慢放毫秒数，0 关闭 |
| `browser.locale` | 创建会话时可传 `locale` | 新 Context 的地区语言 |
| `browser.viewport_width`、`viewport_height` | 创建会话时可传 `viewport` | 内容区宽高，单位是 CSS 像素 |
| `browser.timeout_ms`、`navigation_timeout_ms` | 操作时可传 `timeout` | 分别设置 Context 的默认操作、导航超时。页面主动指定的等待预算和 Playwright 断言超时独立生效 |
| `demo.headed`、`demo.slowmo_ms` | 直接用 Pytest 可自行选参数 | 双击脚本启动真实演示时的专用显示参数，默认显示并慢放 350 毫秒 |
| `demo.open_report` | 仅脚本使用 | 双击和 `run_demo.cmd offline` 在退出码为 0 或 1 且报告存在时自动打开 |

脚本先安装 Python 依赖，再由 [run_demo.py](../run_demo.py) 根据生效配置准备 Playwright 浏览器。Edge 和 Chrome 使用电脑上已有的安装。直接运行 Pytest 时，非品牌浏览器请事先执行对应的安装命令，例如 `python -m playwright install firefox`。如已设置 `UI_BROWSER_PATH`，请保证路径与选用的引擎匹配。此时 auto 选 Chromium，品牌浏览器忽略该变量。

## 并发、重跑与取证

| YAML 字段 | 临时覆盖 | 作用 |
| --- | --- | --- |
| `execution.workers` | `-n 0`、`-n 2`、`-n auto` | 0 为本进程串行，正整数指定 xdist 进程数，auto 由 xdist 计算 |
| `execution.reruns` | `--reruns 2` | 首次执行之外允许的重跑次数。设为 2 时最多执行 3 次 |
| `retry.<类别>` | 通过 `--ui-config` 选择策略文件 | `inherit` 沿用重跑总上限，0 禁用，正整数进一步收窄。默认只有超时和网络异常允许重跑 |
| `execution.reruns_delay_s` | `--reruns-delay 0.5` | 失败到下一次尝试的间隔，单位为秒，可用小数 |
| `execution.trace_on_failure` | `--ui-trace` 或 `--no-ui-trace` | 离线调试时为失败的会话保留 Trace |

`workers` 控制并发用例数。四窗口 Demo 内的两个用户仍属于同一用例，在同一个 worker 中由两个 Context 隔离。每次重跑都会重新创建管理器和日志。重试通过标记为 `flaky`，只算一条最终结果，每次尝试都保留在 `attempts`。

[GitHub Actions](../.github/workflows/offline.yml) 的离线检查显式传入 `-n 2`，这一项优先于本地并发默认值。测试函数的 `@pytest.mark.flaky` 可按 pytest-rerunfailures 的规则覆盖全局默认次数。`retry` 对每次失败仍然生效。升级后即使指定 `--reruns 2`，断言、业务和其他异常默认也不重跑。旧项目如需对所有类型沿用总次数，把五类都设为 `inherit`。仅筛选超时还可用 `--only-rerun TimeoutError`。[分类和次数示例](yaml-demos.md#3-按失败类型重跑)

## 配置报告邮件

默认关闭。以下为一份个人覆盖文件示例。替换服务器、端口、发件人和收件人后再启用。每个列表项填写一个邮箱地址，无抄送时用 `cc: []`。

```yaml
email:
  enabled: true
  when: on_failure
  host: smtp.example.com
  port: 465
  security: ssl
  timeout_s: 15
  username_env: UI_SMTP_USERNAME
  password_env: UI_SMTP_PASSWORD
  sender: ui-bot@example.com
  to:
    - qa@example.com
    - owner@example.com
  cc:
    - lead@example.com
  subject: UI 夜间回归
```

- `ssl` 在连接时启用 TLS。`starttls` 先升级 TLS 再认证，端口以邮箱服务商设置为准。两种模式都校验证书。
- `username_env`、`password_env` 填环境变量名。把账号和 SMTP 授权码配置在本机环境、IDE 运行环境或受信任的 CI 密钥中。不要把授权码、真实联系人写入仓库。若服务器明确支持免认证中继，可同时设为空字符串。
- `on_failure` 只在最终仍有失败用例时发送。只出现重试通过或被 `pytest.raises` 接住的预期异常不会触发。`always` 对有结果的每轮发送一次。空结果和仅收集不发送。
- 主进程先写本地 HTML 和 JSON，再发送汇总邮件。收件人与抄送地址去重，同一地址优先保留在 To。邮件包含统计正文、可独立打开的 `index.html` 和 `summary.json`。附件中保留逐条动作数据及 JSON 中的证据相对路径，网页隐藏仅在本机有效的链接。截图、JSONL 文件和 Trace 不外发。
- 缺少认证环境变量、服务器不可用或部分地址被拒收会给出警告，保留原测试退出码和本地报告。初次检查收集与运行参数可附加 `--no-email`，确认收件范围后再移除。

## 需要改框架时从哪里读

| 阶段 | 代码及职责 |
| --- | --- |
| 准备运行 | [core/config.py](../core/config.py) 读取、验证并合并字段。[conftest.py](../conftest.py) 在 xdist 计算进程数前填入缺省参数，并为本次执行保存配置快照 |
| 收集数据和限制重跑 | [hooks/cases.py](../hooks/cases.py) 为每行生成测试项。[hooks/retry.py](../hooks/retry.py) 在各阶段生成结果时判断失败类型和本轮资格 |
| 创建浏览器 | [fixtures/browser.py](../fixtures/browser.py) 按生效的参数启动浏览器。[core/driver.py](../core/driver.py) 对每个用户创建 Context，应用视口、语言与超时 |
| 汇总与投递 | [hooks/results.py](../hooks/results.py) 汇总所有尝试。[渲染器](../report/render.py) 生成本机视图。[邮件模块](../report/mail.py) 统一判断策略，符合条件才渲染附件并投递 |
| 回归测试 | [配置和启动](../tests/unit/test_runtime_config.py)、[邮件](../tests/unit/test_mail.py)、[并发与重跑集成](../tests/unit/test_runtime_integration.py) 使用临时文件和模拟 SMTP，无需真实邮箱 |
