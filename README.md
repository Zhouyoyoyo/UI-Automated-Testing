# UI-Automated-Testing

用 **Python + Playwright + Pytest** 实现的 UI 自动化测试框架。示例从百度首页右上角的“登录”进入，切换到用户名登录，生成随机测试邮箱和密码，检查协议，提交一次并读取页面结果。

[编写新用例与旧项目迁移](docs/architecture.md) · [统一运行配置](config.yaml) · [多环境、数据参数化与分类重跑 Demo](docs/yaml-demos.md) · [参数优先级与报告邮件](docs/runtime-config.md) · [多用户、窗口与 BasePage 操作手册](docs/driver-and-pages.md) · [会话管理源码](core/driver.py) · [双用户四窗口 Demo](tests/offline/test_two_users_four_windows.py)

## Windows 快速演示

安装 Python 3.11 或更高版本，建议使用 3.12。下载或克隆项目后，在项目根目录双击 **`run_demo.cmd`** 即可运行真实演示。首次执行会创建项目独立的 `.venv` 并安装依赖。默认优先使用本机 Edge，未检测到 Edge 时安装 Playwright Chromium。可以在 config.yaml 改用其他浏览器。执行结束默认自动打开中文 HTML 报告。

也可以在 PowerShell 里运行。

```powershell
git clone https://github.com/Zhouyoyoyo/UI-Automated-Testing.git
cd UI-Automated-Testing
.\run_demo.cmd
```

**随机账号通常会被拒绝。** 演示用例以实际登录成功为通过条件，登录失败会显示页面提示并返回退出码 1。程序使用保留域名 `@example.invalid`，不会使用电脑上已登录的浏览器资料或真实账号。遇到验证码或安全验证就停止，不会反复提交。

如果演讲现场网络不稳定，可以运行 `.\run_demo.cmd offline`。安装依赖后，离线套件用真实浏览器操作本地模拟页面，验证每种业务结果是否识别正确，不向百度发送请求。

## 用三个离线 Demo 熟悉 YAML

装好依赖和浏览器后，在项目根目录的虚拟环境执行。三个 Demo 可以合在一条命令里跑，方便对照同一份报告。

```powershell
python -m pytest tests/offline/test_environment.py tests/offline/test_yaml_cases.py examples/retry_demo.py --env uat --ui-config=examples/retry.yaml -n 2 --no-email -q
```

| 想验证什么 | 从这里开始 | 报告中应看到什么 |
| --- | --- | --- |
| 切换环境 | [订单审批](tests/offline/test_environment.py) 使用 `ui.goto("orders/42")`，改 `--env` 即可切换 | 两个用户使用同一环境，审批后原用户读到新状态 |
| 一组步骤跑多条数据 | [备注表单](tests/offline/test_yaml_cases.py) 使用 `@pytest.mark.cases("notes")`，在 [notes.yaml](test_data/notes.yaml) 增加行 | 正常、去空格、全空格三条独立结果 |
| 按失败类型重跑 | [故障演示](examples/retry_demo.py) 使用 [重跑配置](examples/retry.yaml) | 超时重跑 1 次，连接中断重跑 2 次，最后两条均为“重试通过” |

在 `reports/index.html` 查看 6 条最终结果，4 条直接通过、2 条重试通过。日常执行 `python -m pytest` 只收集前两个 Demo 和其他常规测试。三个 Demo 都使用本地页面或模拟响应。[分步运行、新增数据、重跑策略与报告字段](docs/yaml-demos.md)

## 统一配置环境、浏览器、并发、重跑与邮件

维护 [config.yaml](config.yaml) 即可。个人差异可写在项目根目录的 `config.local.yaml`，该文件已被 Git 忽略，只需要写要改的字段。例如，以下配置让本机用 Edge 启动两个 worker，发生超时或网络异常后间隔 1 秒重跑 1 次。

```yaml
browser:
  name: msedge
execution:
  workers: 2
  reruns: 1
  reruns_delay_s: 1
```

| 分组 | 用途 |
| --- | --- |
| `environment`、`environments` | 默认环境、各环境的基础地址与业务变量，临时切换用 `--env` |
| `browser` | 浏览器、窗口显示、慢放、语言、视口、操作及导航超时 |
| `execution` | 离线并发数、重跑次数、重跑间隔、失败 Trace |
| `retry` | 按超时、网络、断言、业务和其他异常限制重跑，项目默认总次数为 0 |
| `demo` | 双击演示的显示和慢放设置、脚本是否打开报告 |
| `email` | 发送开关、触发条件、SMTP、发件人、收件人、抄送、主题及凭据环境变量名 |

命令行优先。例如 `python -m pytest -n 0 --reruns 0 --headless --no-email` 临时串行、关闭重跑、无头且不发邮件。真实百度演示始终单次串行并禁用 Trace。报告首页与 JSON 的 `runtime` 字段记录生效参数。

**报告邮件默认关闭。** 启用后由主进程按最终结果发送一封，附独立 HTML 和 JSON。支持仅失败时发送或每轮发送。SMTP 账号与授权码从环境变量读取。[完整配置示例和发送规则](docs/runtime-config.md)

## 只写一个用例文件

在 `tests/offline/test_save.py` 写入以下内容。`ui` 是已绑定默认主窗口的 `BasePage`，由 Pytest 注入，操作带日志、窗口归属检查和失败截图。

```python
def test_save(ui):
    ui.page.set_content("""<button onclick="this.textContent='已保存'">保存</button>""")
    button = ui.page.get_by_role("button")
    ui.click(button)
    ui.expect_text(button, "已保存")
```

在已激活的虚拟环境运行 `python -m pytest tests/offline/test_save.py -q`。这里用本地 HTML 准备页面。测试自己的应用时，可改用 `ui.goto(url)`。如果需要按名称反复引用同一控件，见[页面与定位规则](docs/driver-and-pages.md#页面与定位规则)。

## 单独运行双用户四窗口 Demo

在已安装依赖的项目根目录运行以下命令。页面在本地生成，无需登录账号。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/offline/test_two_users_four_windows.py --browser msedge --headed --slowmo 350 -q
```

用户 A 复用 `default` 会话，用户 B 使用独立会话。两人各有 `main` 和 `detail` 两个窗口。用例从 A 的备注页取得 B 的审批页，处理后继续在 A 的原窗口断言。

```python
author = NotePage(a.window("main"))
author.fill("note", "申请审批")
reviewer = author.get_page(ReviewPage, driver="B", window="detail")
reviewer.approve()
author.expect_value("note", "申请审批")
```

`get_page()` 在已有窗口上创建指定类型的页面对象，双方选中的窗口保持不变。打开 `reports/index.html`，可看到审批操作记在 `B/detail`，随后检查备注的操作记在 `default/main`。第三条用例故意混用定位器、访问旧窗口，断言框架会拦截这些操作。详见[参数与窗口选择规则](docs/driver-and-pages.md#用-get_page-绑定已有窗口)。

## 结果怎么看

需要让报告显示业务结论时，给函数增加 `report` 参数，在拿到结果后调用 `report.result(status="approved", message="订单 42 审批通过")`。提示只用可公开的文本。框架将它写入日志、Allure 和汇总报告，断言或 `pytest.fail()` 仍决定用例成败。可以对照[审批](tests/offline/test_environment.py)与[登录](tests/live/test_baidu_login.py)的写法。

| 页面现象 | 业务结果 | 真实演示用例 |
| --- | --- | --- |
| 出现用户菜单，登录入口和密码表单已消失 | `success` | 通过 |
| 页面返回非空错误提示 | `rejected` | 失败，展示脱敏后的原文 |
| 出现验证码或安全校验 | `challenge` | 失败，停止操作并提示人工验证 |
| 弹窗消失但未能确认登录态，或迟迟没有结果 | `timeout` | 失败，明确说明未确认结果 |
| 首页打不开、表单找不到或无法操作 | `page_error` | 失败，指出发生问题的操作步骤 |

百度可能使用原页弹窗、iframe 或独立登录页。遇到协议控件时检查并确保勾选，已勾选就保持原样。页面未展示协议时记录“页面未显示协议选项”并继续。“记住登录”始终不参与协议判定。页面布局因地区或版本变化时，优先核对 [定位配置](locators/baidu_login.yaml)。

例如，离线页面返回“账号或密码错误”时，真实演示入口会输出如下内容。

```text
登录失败｜账号或密码错误（页面未显示协议选项）
```

| 文件 | 用途 |
| --- | --- |
| `reports/index.html` | 双击打开。失败和重试通过的用例默认展开，可查看各次耗时、阶段结果、提示、逐步动作日志和各窗口截图 |
| `reports/summary.json` | 按 Pytest nodeid 汇总本次运行，一条用例只计一次，`attempts` 保留每次执行记录 |
| `reports/allure-results/` | Allure 原始结果，含业务步骤和失败附件。如本机已有 Allure CLI，可执行 `allure serve reports/allure-results` |
| `reports/logs/` | 每次执行独立生成 JSONL，记录 worker、尝试次数、会话、窗口、页面对象、操作及耗时 |
| `reports/screenshots/` | 失败时遮盖输入框后截图，文件名独立，便于排查并发与重跑问题 |
| `reports/traces/` | 离线运行指定 `--ui-trace` 时保留失败轨迹，使用 `python -m playwright show-trace <文件路径>` 查看 |

每轮执行会重新生成汇总页、JSON 和默认 Allure 结果。需长期保存时，先归档整个 `reports/` 目录。Trace 可能含有 DOM 和测试输入，只用于非敏感的离线调试。请勿提交本地报告或认证状态。

## 命令行运行

以下命令在已激活的 Python 虚拟环境中执行。只用已安装的 Edge 时可以跳过 Chromium 安装，运行命令加 `--browser msedge`。

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m pytest
```

| 目标 | 命令 |
| --- | --- |
| 显示浏览器，运行一次真实百度用例 | `python -m pytest --live --headed --slowmo 350` |
| 使用 Edge 演示 | `python -m pytest --live --browser msedge --headed --slowmo 350` |
| 只运行不需要浏览器的单元测试 | `python -m pytest tests/unit` |
| 在可见窗口中验证本地模拟页 | `python -m pytest tests/offline --headed` |
| 两个 worker 并发执行离线套件 | `python -m pytest -n 2` |
| 仅对匹配超时异常的离线用例重跑一次 | `python -m pytest --reruns 1 --only-rerun TimeoutError --ui-trace` |

默认执行排除 `live` 标记。加 `--live` 后仅选择真实演示用例，禁用并发、重跑与 Trace。浏览器可选 `auto`、`chromium`、`msedge`、`chrome`、`firefox`、`webkit`，需要提前准备对应浏览器。非品牌浏览器也可通过环境变量 `UI_BROWSER_PATH` 指定本机可执行文件。

## 从用例读到浏览器操作

建议从 [百度演示用例](tests/live/test_baidu_login.py) 开始，按下面的调用关系阅读。

| 层级 | 代码入口 | 职责 |
| --- | --- | --- |
| 测试用例 | [tests/live](tests/live/test_baidu_login.py) | 选用例数据、调用业务流程、记录实际结果、决定通过或失败 |
| 共享函数（按需） | [login](business/baidu/login.py) | 编排六个 Allure 步骤，在异常时保留失败阶段，返回业务结果 |
| 页面与组件 | [BaiduHome](business/baidu/home.py)、[BaiduLoginPanel](business/baidu/login_panel.py) | 首页统一识别登录入口和用户菜单，组件处理表单、协议与验证提示。提交后只读取状态 |
| 基类与定位器 | [BasePage](core/base_page.py)、[locators](locators/) | 类内定位表与 YAML 共用解析逻辑，按绑定的窗口或 iframe 定位 |
| 数据 | [test_data](test_data/baidu_login.yaml)、[统一读取](core/data.py)、[LoginCase](business/baidu/models.py) | 百度示例从 YAML 加载参数，运行时生成账号密码，脱敏后报告 |
| 通用操作 | [元素与断言](core/element_actions.py)、[弹窗和事件](core/events.py)、[动作日志](core/action_log.py) | 输入、选择、拖放、文件、原生弹窗和网页弹窗等动作统一记录 |
| 多用户与窗口 | [DriverManager 和 Driver](core/driver.py) | 一个会话对应一个 Context，支持跨窗口操作、用户隔离和显式登录态复用 |
| 数据驱动与重跑 | [参数展开](hooks/cases.py)、[失败分类](hooks/retry.py) | 收集时按行 ID 生成用例，每次执行拿独立的数据副本，失败后判断是否允许重跑 |
| 运行配置 | [config.yaml](config.yaml)、[加载与校验](core/config.py)、[脚本入口](run_demo.py) | 维护项目默认值、局部覆盖和脚本启动选项 |
| 运行环境 | [fixtures/browser.py](fixtures/browser.py)、[conftest.py](conftest.py) | 每个 worker 复用浏览器，每条用例或每次重跑新建会话管理器，结束后关闭 |
| 报告钩子 | [hooks/results.py](hooks/results.py) | `report.result()` 记录业务结果，主进程按用例和尝试次数归并各阶段结果 |
| 报告输出 | [HTML 渲染](report/render.py)、[模板](report/report.html)、[邮件](report/mail.py) | 本机报告保留证据链接，满足发送策略才生成独立的邮件视图 |
| 回归验证 | [tests/offline](tests/offline/)、[tests/unit](tests/unit/) | 使用本地拦截页面覆盖交互分支，并独立测试数据与报告逻辑 |

### 新增用例需要维护哪些文件？

| 场景 | 建议写法 |
| --- | --- |
| 一次性操作或已有 Page 可以覆盖 | 只改测试文件，用 `ui` 或现有 Page，少量数据直接用 `pytest.mark.parametrize` |
| 同一控件反复使用 | 在 Page 类上用 `locators` 声明一次，直接调用 `fill`、`click`、`expect_value` 等方法 |
| 操作有业务规则 | 把模式识别、状态核对、异常处理等收进页面或组件方法。单纯转发一次点击通常可以省掉 |
| 选择器多、页面经常改版 | 把定位表移至 `locators/` 的 YAML，原来的定位键和调用代码可以保持不变 |
| 数据量大或需要独立维护 | 用 `@pytest.mark.cases("notes")` 和 `case` 读取 `test_data/notes.yaml`，新增同类场景只改 YAML |
| 多个用例共同维护同一段流程 | 优先提取一个函数，测试函数决定业务预期 |

例如 [四窗口示例](tests/offline/test_two_users_four_windows.py) 直接在测试函数里协调两名用户。[百度登录](business/baidu/login.py) 则由多条用例共享，统一返回 `LoginResult`。同样收到 `rejected`，[离线拒绝测试](tests/offline/test_login_flow.py)检查提示和提交次数，[真实登录用例](tests/live/test_baidu_login.py)判定登录失败。

同一业务的页面、组件、模型和共享函数集中在 `business/<业务名>/`，可参考 [business/baidu](business/baidu/)。旧路径仍可导入，见[迁移表](docs/architecture.md#旧项目迁移)。准备与清理逻辑放在函数级 fixture，并发写入时隔离各 worker 的数据。需要登录态时，可在相应测试目录覆盖 `storage_state` fixture，读取本地 `.auth/` 下已授权的状态文件。百度演示始终使用空白上下文。

[GitHub Actions](.github/workflows/offline.yml) 在拉取请求或手动触发时运行单元测试和离线浏览器测试，上传本次报告。真实登录演示由本地命令显式启动。
