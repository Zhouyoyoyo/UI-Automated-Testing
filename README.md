# Playwright UI 自动化测试

项目只演示一个业务功能，**百度登录**。从 [登录目录](business/baidu/login/) 进入，首页和登录面板共用一份页面代码与定位表。双用户四窗口、多环境、数据参数化和失败重跑都在同一个[本地登录页](business/baidu/login/offline/login.html)上演示。日常运行不需要提供账号。

| 我想做什么 | 从这里开始 |
| --- | --- |
| 先跑通一条，再看报告 | [快速运行](#快速运行) |
| 找到要改的文件 | [项目代码树](#项目代码树) |
| 写一条新用例或加一行数据 | [按功能写用例](#按功能写用例) |
| 理解登录、跨窗、环境、数据、重跑 | [五组示例](#五组示例) |
| 选择浏览器、环境、并发、重跑或邮件 | [运行配置](#运行配置) |
| 看懂夹具和钩子 | [从点击执行到报告落盘](#从点击执行到报告落盘) |
| 查页面方法、弹窗、窗口和文件操作 | [页面操作速查](#页面操作速查) |
| 分析失败或跑回归 | [报告与排障](#报告与排障) |

## 快速运行

需要 Python 3.11 或更高版本。以下命令均从项目根目录运行。示例默认关闭邮件，离线测试使用真实浏览器和本地页面。初次安装依赖及浏览器需要访问相应的下载源。

### Windows 一键离线运行

```powershell
git clone https://github.com/Zhouyoyoyo/UI-Automated-Testing.git
cd UI-Automated-Testing
.\run_demo.cmd offline
```

脚本新建或复用 `.venv`，安装固定版本依赖，按配置准备浏览器并运行默认离线套件。完成后通常自动打开 `reports/index.html`。脚本遵循个人邮件配置，临时禁止发送请用下方命令行的 `--no-email`。

> **双击 `run_demo.cmd` 会运行真实百度登录演示，访问外部站点。** 离线运行需要传入 `offline`。真实入口只执行一次，在空白会话中提交虚构测试资料，遇到安全验证即停止，未确认成功时返回失败。现场演示推荐使用可重复的本地回放。

### 命令行与 IDE

Windows 可用 `py -3 -m venv .venv` 创建虚拟环境，再运行 `.\.venv\Scripts\Activate.ps1`。macOS 和 Linux 可用 `python3 -m venv .venv` 与 `source .venv/bin/activate`。选好解释器后运行以下命令。

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m pytest business/baidu/login/offline/test_login.py -k login_fields -q --browser chromium --no-email
```

第一次会看到 5 条登录表单用例。打开 `reports/index.html`，展开 `login-unchecked`，查看填写、提交、协议提示和会话关闭。运行全部离线检查可用 `python -m pytest -n 2 --no-email`。单独运行框架回归用 `python -m pytest tests --no-email`。

IDE 选择项目虚拟环境、Pytest 运行器和项目根目录。在测试函数左侧点击运行即可。直接运行 Python 文件会跳过 Pytest 的测试收集和夹具注入。命令行与 IDE 不会自动安装浏览器或打开报告。

## 项目代码树

下列路径均可点击。先看业务测试，再按需要查框架。`.venv/`、`reports/` 和本机的 `config.local.yaml` 由运行或个人设置产生，不纳入版本控制。

### 入口与工程配置

- [`README.md`](README.md)  项目手册，覆盖运行、编写用例、调试和维护。
- [`run_demo.cmd`](run_demo.cmd)  在 Windows 切换到项目目录、准备虚拟环境和依赖。
- [`run_demo.py`](run_demo.py)  解析启动参数、准备浏览器、调用 Pytest 并按需打开报告。
- [`requirements.txt`](requirements.txt)  固定 Playwright、Pytest、Allure 插件和 YAML 等依赖版本。
- [`pyproject.toml`](pyproject.toml)  指定测试目录、导入方式、标记、日志、Allure 和 Ruff 规则。
- [`config.yaml`](config.yaml)  集中定义环境、浏览器、执行、分类重跑、启动和邮件参数。
- [`conftest.py`](conftest.py)  注册插件，合并命令行参数，区分真实演示与离线执行。
- [`.gitignore`](.gitignore)  排除虚拟环境、个人配置、登录态和运行产物。
- [`.gitattributes`](.gitattributes)  统一文本换行，保留 Windows 脚本需要的 CRLF。
- [`.github/`](.github/)  GitHub 自动化配置。
  - [`workflows/`](.github/workflows/)  按触发方式组织持续集成任务。
    - [`offline.yml`](.github/workflows/offline.yml)  在 Ubuntu 安装 Chromium、执行离线检查并归档报告。

### 功能与示例

- [`business/`](business/)  日常开发入口，每个功能有明确的测试文件。
  - [`__init__.py`](business/__init__.py)  标识可导入的业务包。
  - [`baidu/`](business/baidu/)  百度页面与用例。
    - [`login/`](business/baidu/login/)  五组示例共用的登录功能。
      - [`test_baidu_login.py`](business/baidu/login/test_baidu_login.py)  唯一的外部站点用例，记录实际结果并判定成功。
      - [`page.py`](business/baidu/login/page.py)  首页、登录面板、场景校验、结果模型和共享登录步骤。
      - [`locators.yaml`](business/baidu/login/locators.yaml)  首页入口、登录表单、协议、提示和成功标志。
      - [`data.yaml`](business/baidu/login/data.yaml)  固定入口、用例 ID、虚构资料生成规则和等待时间。
      - [`offline/`](business/baidu/login/offline/)  使用本地响应验证同一登录界面的不同操作。
        - [`test_windows.py`](business/baidu/login/offline/test_windows.py)  登录框跨窗填写、登录态隔离、错误窗口拦截。
        - [`test_login.py`](business/baidu/login/offline/test_login.py)  环境切换与登录表单参数化用例。
        - [`data.yaml`](business/baidu/login/offline/data.yaml)  五组本地模拟输入、协议开关和预期错误。
        - [`retry_demo.py`](business/baidu/login/offline/retry_demo.py)  模拟登录入口超时和导航连接中断，按文件显式执行。
        - [`retry.yaml`](business/baidu/login/offline/retry.yaml)  限定离线故障演练的重跑次数与间隔。
        - [`site.py`](business/baidu/login/offline/site.py)  拦截整个会话的请求，只返回本地页面，记录提交次数。
        - [`login.html`](business/baidu/login/offline/login.html)  共用模拟表单，验证输入、显示提示、模拟登录态。

### 通用框架

- [`core/`](core/)  提供页面和会话能力，不导入具体业务。
  - [`__init__.py`](core/__init__.py)  标识框架包。
  - [`base_page.py`](core/base_page.py)  固定 Page 与文档，解析定位，封装导航、跨窗和截图。
  - [`driver.py`](core/driver.py)  管理用户、Context、窗口别名、来源监听和资源回收。
  - [`element_actions.py`](core/element_actions.py)  封装输入、点击、读取、等待和断言，保护敏感参数。
  - [`events.py`](core/events.py)  在触发动作前监听弹窗、下载、文件选择和接口响应。
  - [`evidence.py`](core/evidence.py)  记录动作序号、耗时、归属与异常，生成 JSONL 和遮盖截图。
  - [`config.py`](core/config.py)  读取并校验 YAML，解析浏览器、环境与当前进程的有效配置。
  - [`data.py`](core/data.py)  校验数据文件边界、顶层结构、行 ID 和启用状态。
- [`hooks/`](hooks/)  与 Pytest 生命周期对接。
  - [`__init__.py`](hooks/__init__.py)  标识项目插件包。
  - [`browser.py`](hooks/browser.py)  提供浏览器、环境与页面夹具，失败取证并在清理后写日志。
  - [`cases.py`](hooks/cases.py)  按行生成测试项，传递稳定 ID，执行时为每次尝试复制数据。
  - [`retry.py`](hooks/retry.py)  分类阶段异常，按当前尝试序号限制重跑。
  - [`results.py`](hooks/results.py)  接收业务结果，合并各阶段报告，在主进程写出最终汇总。
- [`report/`](report/)  提供报告展示和邮件发送能力。
  - [`__init__.py`](report/__init__.py)  标识报告包。
  - [`render.py`](report/render.py)  统一报告字段，生成本地 HTML 与独立邮件视图。
  - [`report.html`](report/report.html)  存放页面结构、样式和模板占位符。
  - [`mail.py`](report/mail.py)  校验配置、判断投递条件、去重收件人并通过 SMTP 发送。

### 框架回归与本地模拟

- [`tests/`](tests/)  验证框架行为和示例的关键边界条件。
  - [`offline/`](tests/offline/)  使用本地页面或拦截响应验证浏览器行为。
    - [`test_login_flow.py`](tests/offline/test_login_flow.py)  覆盖多种登录布局、结果分支和原窗口绑定。
    - [`test_driver_manager.py`](tests/offline/test_driver_manager.py)  验证用户隔离、会话状态、窗口选择和关闭。
    - [`test_element_actions.py`](tests/offline/test_element_actions.py)  验证控件、断言、定位表隔离与日志脱敏。
    - [`test_events.py`](tests/offline/test_events.py)  验证弹窗监听、清理、上传下载及响应等待。
  - [`unit/`](tests/unit/)  框架逻辑与子进程集成测试。
    - [`test_case_loader.py`](tests/unit/test_case_loader.py)  检查数据格式、路径边界、行复制与参数可见性。
    - [`test_environments.py`](tests/unit/test_environments.py)  检查环境合并、地址限制与变量独立性。
    - [`test_login_case.py`](tests/unit/test_login_case.py)  验证业务字段、域名、结果与凭据脱敏。
    - [`test_mail.py`](tests/unit/test_mail.py)  模拟 SMTP，核对策略、附件、TLS 和投递异常。
    - [`test_results.py`](tests/unit/test_results.py)  验证阶段、尝试、业务字段、截图和 HTML 转义。
    - [`test_retry.py`](tests/unit/test_retry.py)  验证异常类别与网络错误识别。
    - [`test_runtime_config.py`](tests/unit/test_runtime_config.py)  验证配置优先级、启动参数和退出码。
    - [`test_runtime_integration.py`](tests/unit/test_runtime_integration.py)  用独立 Pytest 进程验证并发、重跑、数据隔离和单次投递。

## 按功能写用例

**先写用例，遇到实际维护问题再增加文件。** 同一个功能可以有多条测试。下面四种文件按需组合，不要求每个目录配齐。

| 变化 | 写在哪里 | 何时拆分 |
| --- | --- | --- |
| 新增一个判断、流程或场景 | 同目录 `test_*.py` | 优先在现有测试文件中加函数 |
| 相似场景只有输入和预期不同 | 同目录 `data.yaml` | 一行对应一个稳定 ID |
| 多条测试反复执行相同操作 | 同目录 `page.py` | 可以有多个类和一个共享函数，测试保留最终断言 |
| 控件多，定位经常变化 | 同目录 `locators.yaml` | 少量控件可直接用原生 Locator 或类内字典 |

### 在现有文件增加一条用例

只验证登录框打开后密码是否为空，可以在 [offline/test_login.py](business/baidu/login/offline/test_login.py) 末尾追加以下函数。文件顶部已导入 `mount` 和 `open_panel`。

```python
def test_password_starts_empty(page):
    mount(page)
    panel = open_panel(page)
    panel.expect_value("password", "")
```

用 `python -m pytest business/baidu/login/offline/test_login.py::test_password_starts_empty -q --no-email` 单独运行。这个写法沿用现有登录表单、定位和日志。若业务层已经返回脱敏的失败原因，先调用 `report.result()`，再做断言，报告才能在失败时保留原因。业务状态和 Pytest 测试结论分别记录。

### 复用同一页的操作

需要完整登录流程时调用 `login(home)`。只检查某个字段时，用 `open_panel(page)` 返回的 `BaiduLoginPanel` 操作当前窗口。页面类在 [page.py](business/baidu/login/page.py) 里，通过 `Path(__file__).parent / "locators.yaml"` 读取同一份规则。修改账号输入框定位只需改 [locators.yaml](business/baidu/login/locators.yaml) 中的 `username`。

`locators` 接受规则字典、明确的 `Path` 或共享定位表名称。字符串 `"common"` 读取根目录的 `locators/common.yaml`。定位表以完整路径缓存，只存规则。每次操作都从当前对象的 `root` 创建 Locator。支持 CSS 字符串，以及 `role` 搭配 `name`、`text`、`label`、`placeholder`、`test_id` 等字典规则。

### 增加数据行

参考 [登录表单用例](business/baidu/login/offline/test_login.py)。无参数 `@pytest.mark.cases` 读取测试文件旁的 `data.yaml`，`@pytest.mark.cases("rows")` 读取根目录的 `test_data/rows.yaml`。共享目录按需创建。显式名称不带扩展名，不接受路径。顶层支持单个字典或非空字典列表。

```yaml
- id: login-blank-username
  username: "   "
  password: demo-only-ok
  agree: true
  error: 请输入账号
  enabled: true
```

把这一行追加到 [offline/data.yaml](business/baidu/login/offline/data.yaml) 即可扩展同类测试。这里只能填写虚构数据。`id` 在同一文件内唯一，使用 1 到 64 位字母、数字、点、下划线或连字符，首字符为字母或数字。行 ID 会进入测试名称和报告，不能包含敏感数据。`enabled: false` 保留该行并标记为跳过。上一级 [login/data.yaml](business/baidu/login/data.yaml) 是独立的入口配置，额外检查固定字段，不接受这个行开关。

Pytest 使用 `importlib` 导入模式，同名测试文件可以分属不同业务目录。参数缓存用目录和数据集名称共同区分，报告按完整 `nodeid` 汇总。两个功能都叫 `data.yaml`，甚至都使用 `id: normal`，也分别收集、执行和记录。

## 五组示例

### A 百度登录

离线验证覆盖弹层、嵌入页面、跳转、协议状态、提交次数、拒绝、验证提示及成功依据。

```powershell
python -m pytest tests/offline/test_login_flow.py -q --no-email
python -m pytest "tests/offline/test_login_flow.py::test_rejection_and_agreement[dialog-unchecked-checked]" -q --no-email
```

[真实入口](business/baidu/login/test_baidu_login.py) 与 [离线验证](tests/offline/test_login_flow.py) 共用 [page.py](business/baidu/login/page.py)。不发起登录时，可以用 `python -m pytest --live --collect-only --no-email -q` 核对唯一入口。

1. 真实测试通过 `LoginCase.load()` 读取同目录场景，设置 Allure ID，调用 `login(page, case)`。共享函数准备一次性的虚构资料。
2. `BaiduHome.open()` 检查响应和页面归属。`open_login()` 查找右上角入口，`BaiduLoginPanel.open_password_mode()` 识别主文档或子 frame 内的表单。
3. 组件填写表单，核对协议是否已勾选。已选中时不重复点击。控件未展示时记录 `absent`，无法确认或禁用未选时停止。出现安全验证时停止自动操作。
4. 提交后，`wait_for_login_result()` 只观察反馈。验证提示优先，其次是脱敏错误。密码框不可见、用户菜单出现、登录入口消失且站点正确才确认成功。没有明确证据会超时。
5. `login()` 返回 `LoginResult`，可能的状态为 `success`、`rejected`、`challenge`、`timeout` 和 `page_error`。真实用例先记录业务结果，仅在 `success` 时通过。离线负向测试预期拒绝，拒绝提示、协议和提交次数都符合预期时通过。

六个 Allure 步骤都执行完后，测试函数还要检查业务结果。因此，页面动作全部完成时，整条测试仍可能失败。真实演示禁用并发、重跑和 Trace，不复用已有登录态。

### B 双用户四窗口

```powershell
python -m pytest business/baidu/login/offline/test_windows.py -q --no-email
```

[四窗测试](business/baidu/login/offline/test_windows.py) 用默认会话代表 A，通过 `drivers.new("B")` 建立独立会话 B。每人有 `main` 和 `second` 两个窗口。以下片段取自第一条用例，四个登录面板都已打开。

```python
a.switch_to("second")
b.switch_to("main")
target = a_main.get_page(BaiduLoginPanel, driver="B", window="second")
target.fill("username", "from-a")
a_main.fill("username", "back-to-a")
```

1. 第一个测试检查四个输入框和最后两条填写日志。虽然当前选中的是 A 的第二窗和 B 的主窗，实际写入的是 B 的第二窗和 A 的主窗。绑定目标无需切换前台。
2. 第二个测试从 A 的登录面板获取 B 的首页对象，在 B 主窗完成一次本地模拟登录。B 的第二窗刷新后看到用户菜单，A 的第二窗仍看到登录入口，A 主窗保留自己的输入。
3. 第三个测试确认外窗 Locator 被拒绝。关闭并同名重开窗口后，旧对象不能写入新窗口。

### C 多环境登录入口

```powershell
python -m pytest business/baidu/login/offline/test_login.py::test_login_environment --env uat -q --no-email
```

把 `uat` 换为 `dev` 或 `test` 即可切换环境。[用例](business/baidu/login/offline/test_login.py) 用相对路径 `login` 验证浏览器上下文的基础地址，再核对登录标题与表单。以 UAT 为例，地址为 `https://uat.example.invalid/login`，标题为“验收环境登录”。点击入口后检查账号框、密码框及未勾选的协议，提交次数应为零。

[本地站点](business/baidu/login/offline/site.py) 在打开页面之前拦截请求。这里验证的是配置传递和登录界面，不检测公网或内网连通性。

### D 登录数据参数化

```powershell
python -m pytest business/baidu/login/offline/test_login.py -k login_fields --collect-only --no-email -q
python -m pytest "business/baidu/login/offline/test_login.py::test_login_fields[login-empty-password]" -q --no-email
```

`pytest_generate_tests` 以行 ID 间接参数化 `case`。收集阶段只传 ID，每次执行由夹具深复制当前行。测试填写本地表单，按 `agree` 决定是否勾选，提交一次。模拟页独立校验输入，测试用 `error` 核对反馈。空字符串表示预期成功，还要确认用户菜单与登录状态。

| 行 ID | 预期反馈 |
| --- | --- |
| `login-success` | 显示用户菜单 |
| `login-wrong-password` | 账号或密码错误 |
| `login-empty-username` | 请输入账号 |
| `login-empty-password` | 请输入密码 |
| `login-unchecked` | 请勾选协议 |

### E 登录失败分类重跑

```powershell
python -m pytest business/baidu/login/offline/retry_demo.py --ui-config=business/baidu/login/offline/retry.yaml -q --no-email
```

[故障演练](business/baidu/login/offline/retry_demo.py) 需要显式指定文件和 [专用配置](business/baidu/login/offline/retry.yaml)。普通目录运行不收集这两条。每次尝试都会新建浏览器上下文，恢复后只检查密码框可见，整个过程不提交登录。

- `timeout` 首次在本地隐藏登录入口，点击等待 500 毫秒后超时。第二次打开表单成功。
- `network` 前两次在页面路由中模拟连接重置。第三次由本地响应正常打开页面。

### 三组 YAML 示例一起运行

```powershell
python -m pytest business/baidu/login/offline/test_login.py business/baidu/login/offline/retry_demo.py --env uat --ui-config=business/baidu/login/offline/retry.yaml -n 2 --no-email -q
```

按仓库默认数据，环境 1 条、表单参数 5 条、故障演练 2 条，共 8 条。终端期望 `8 passed, 3 rerun`。报告按最终结果展示 6 条直接通过和 2 条重试通过，保留 11 次尝试与 3 张失败截图。

## 运行配置

[config.yaml](config.yaml) 是全局配置入口。业务目录的 `data.yaml` 存输入和预期，`locators.yaml` 存定位规则。专用运行参数可放进覆盖文件。通常不需要改 Python。

### 优先级

1. 先加载项目根目录的 `config.yaml`。
2. 存在 `config.local.yaml` 时叠加个人设置。若指定 `--ui-config=路径`，改用该文件作为唯一覆盖层。相对路径以项目根目录为基准。
3. 显式命令行选项优先，包含 `-n 0`、`--reruns 0` 和 `--headless` 等关闭选项。真实演示的单次执行限制始终生效。
4. 分组按字段合并，环境变量表按键合并，邮件地址列表整体替换。重复键、未知字段、类型错误或未定义环境会阻止启动。运行中通过 `current_settings()` 获取有效配置。

个人覆盖示例。只填写有差异的项即可。

```yaml
environment: uat
environments:
  uat:
    variables: {login_title: 验收环境登录}
browser:
  name: chromium
  headed: true
  slowmo_ms: 100
execution:
  workers: 2
  reruns: 1
  reruns_delay_s: 0.5
  trace_on_failure: true
retry:
  timeout: 1
  network: inherit
```

### 环境、浏览器与执行参数

| YAML 项 | 项目默认值 | 临时改变方式或用途 |
| --- | --- | --- |
| `environment`、`environments` | `test`，另有 `dev`、`uat` | `--env uat`。每套环境提供 `base_url` 和 `variables` |
| `browser.name` | `auto` | `--browser chromium`，也支持 `firefox`、`webkit`、`msedge`、`chrome` |
| `browser.headed`、`slowmo_ms` | `false`、0 | `--headed --slowmo 350` 或 `--headless` |
| `browser.locale`、`viewport_width`、`viewport_height` | `zh-CN`、1440、920 | 新建 Context 的区域与视口 |
| `browser.timeout_ms`、`navigation_timeout_ms` | 10000、20000 | 操作和导航分别计时。Playwright 断言可独立传入 `timeout` |
| `execution.workers` | 0 | `-n 0` 串行，`-n 2` 两个工作进程，`-n auto` 自动选择 |
| `execution.reruns`、`reruns_delay_s` | 0、0 | `--reruns 2 --reruns-delay 0.5`，间隔单位为秒 |
| `execution.trace_on_failure` | `false` | `--ui-trace` 或 `--no-ui-trace`，离线失败时保留 Trace |
| `demo.headed`、`slowmo_ms` | `true`、350 | Windows 启动器真实模式使用。离线脚本采用普通浏览器配置 |
| `demo.open_report` | `true` | 脚本在退出码为 0 或 1 且报告存在时打开结果页 |

`auto` 在 Windows 优先使用检测到的 Edge，其余情况使用 Chromium。已设置 `UI_BROWSER_PATH` 时自动选择 Chromium，启动时使用提供的可执行文件。品牌浏览器需要本机安装。其他引擎先安装对应浏览器，例如 `python -m playwright install firefox`。

环境地址只允许 HTTP 或 HTTPS，不带凭据、查询或片段。框架补齐末尾斜线。若地址为 `https://example.invalid/app/`，则 `goto("login")` 保留 `/app/`，`goto("/login")` 从域名根目录开始。接入自己的环境时，还需要将示例中的本地页面或路由换成实际业务导航。

### 分类重跑

`execution.reruns` 控制常规全局额外次数。`retry` 只收窄允许重跑的范围。未安排重跑时，只调高分类上限不会启动循环。

| 类别 | 识别依据 | 项目默认 |
| --- | --- | --- |
| `timeout` | Python 或 Playwright 超时 | `inherit` |
| `network` | 连接、DNS、受支持的浏览器网络错误码 | `inherit` |
| `assertion` | `AssertionError`，包括常见的期望断言 | 0 |
| `business` | 测试显式调用 `pytest.fail` | 0 |
| `other` | 其余异常 | 0 |

`inherit` 沿用重跑插件的安排，0 禁止该类别，正整数与当前尝试编号比较。例如第 1 次发生网络错误，第 2 次变为超时，若 `timeout: 1`，这时编号 2 已超过上限。不同类别不会重新计数。准备、执行、清理的失败均可限制后续重跑。最终是否再次执行，还取决于插件、标记和命令行过滤。

### 报告邮件

默认不发送。以下为个人覆盖示例，用示例地址占位。实际启用时填写自己的 SMTP 服务及收件人，凭据通过运行环境提供。

```yaml
email:
  enabled: false
  when: on_failure
  host: smtp.example.invalid
  port: 465
  security: ssl
  timeout_s: 15
  username_env: UI_SMTP_USERNAME
  password_env: UI_SMTP_PASSWORD
  sender: qa@example.invalid
  to: [owner@example.invalid]
  cc: [team@example.invalid]
  subject: UI 自动化测试报告
```

- `enabled: true` 后，`on_failure` 只在存在最终失败时触发。`always` 适用于有测试结果的每轮运行。`--no-email` 仅关闭本轮投递。
- `ssl` 直接建立加密连接，`starttls` 先连接再升级。使用服务商要求的端口。两个认证字段填写环境变量名，只有无需认证的中继才将两项都设为空字符串。
- `to` 和 `cc` 使用裸邮箱地址列表，忽略大小写并按首次出现顺序去重，收件人优先。邮件附独立 HTML 和 JSON，截图、JSONL 与 Trace 文件不随信发送。
- 主进程在本地结果写完后最多投递一次。缺少凭据、部分拒收或投递失败时记录警告，保留测试结果。

## 从点击执行到报告落盘

```mermaid
flowchart TD
    A["启动脚本"] --> B["准备依赖与浏览器"]
    B --> D["Pytest 合并配置"]
    C["IDE 或命令行"] --> D
    D --> E{"执行方式"}
    E -->|"串行"| F["本进程收集与执行"]
    E -->|"并发"| G["worker 收集与执行"]
    F --> H["准备、执行、清理"]
    G --> H
    H --> I{"符合重跑条件"}
    I -->|"是"| J["新尝试与新会话"]
    J --> H
    I -->|"否"| K["主进程汇总各次报告"]
    K --> L["JSON 与 HTML"]
    L --> M{"满足邮件策略"}
    M -->|"是"| N["发送一封汇总邮件"]
    M -->|"否"| O["保留本地结果"]
```

1. [入口](conftest.py) 用 `pytest_addoption` 注册命令行参数。`pytest_cmdline_main` 在 xdist 启动前合并 YAML，保存本进程有效设置，退出时复原。主进程清理默认 Allure 输出目录，`pytest_xdist_setupnodes` 记录实际进程数。
2. `pytest_sessionstart` 在主进程注册 `Results`。仅收集时不注册。并发时各 worker 收集相同测试项，主进程调度。标记为 `live` 的测试只在真实模式中入选。数据插件在收集时生成参数项。
3. `setup` 按函数签名加载夹具。需要 UI 的执行进程复用会话级 Browser。每次尝试得到独立的管理器、动作日志及默认用户。没有请求浏览器的纯逻辑用例不必启动浏览器。
4. `call` 进入测试函数。以 `ui.click` 为例，`_element` 打开动作上下文，`resolve` 检查 Locator 归属或在当前文档查找定位键，Playwright 完成等待与点击。动作退出时记录耗时及异常类型，异常继续交给测试处理。
5. `pytest_runtest_makereport` 生成阶段报告。重跑钩子分类失败，浏览器钩子在准备失败或执行阶段结束时处理截图与 Trace。`teardown` 逆序关闭会话，夹具在清理后写出完整动作日志。只有清理阶段失败时，现场可能已经关闭。
6. 重跑插件按策略决定下一次尝试。每次准备时清除上一轮业务属性和附件引用，重用稳定的测试 ID。`pytest_runtest_logreport` 按 `nodeid` 和尝试编号接收报告，按动作序号去重。
7. `pytest_sessionfinish` 调用 `summary()`，按最终测试项统计并依次写 JSON、HTML，最后检查邮件策略。Allure 插件在执行过程中独立记录步骤和附件。脚本收到 Pytest 退出码后按 `open_report` 决定是否打开本地报告。

### 选择测试函数参数

| 参数 | 作用 |
| --- | --- |
| `ui` | 已绑定默认主窗口的 BasePage。简单测试首选 |
| `page` | 默认会话的原生主窗口，适合创建业务页面对象 |
| `driver` | 当前测试的默认用户，负责管理窗口和会话状态 |
| `drivers` | 当次尝试的 DriverManager，创建和获取不同用户 |
| `browser` | 当前执行进程复用的 Playwright Browser |
| `env` | 本次选择的环境名、基础地址和变量副本 |
| `case` | 数据驱动的当前行，搭配 `cases` 标记 |
| `report` | 接收业务状态与已脱敏提示，同时写入 Allure 附件 |
| `storage_state` | 默认空白，可在本地业务夹具中提供已授权状态，真实登录演示忽略 |

## 页面操作速查

### 用户、窗口和文档

`DriverManager` 是一次测试尝试的用户注册表。一个 `Driver` 持有一个 Context，管理其中多个 Page。`BasePage` 构造时持有实际 Page，切换活动标签不会使已有对象重新绑定。关窗后重用同名别名，需要重新获取对象。

| 调用 | 行为 |
| --- | --- |
| `drivers.new("B")`、`drivers["B"]` | 创建独立用户并打开 main，或获取已有用户 |
| `driver.new_tab("second", activate=False)` | 新建第二个窗口，保留当前选择 |
| `driver.window("main")`、`driver.windows` | 取原生 Page 或查看当前存活窗口 |
| `ui.get_page(BaiduHome)` | 在原对象绑定的 Page 上创建另一个页面对象 |
| `ui.get_page(BaiduHome, driver="B")` | 使用 B 此刻选中的窗口 |
| `ui.get_page(BaiduHome, driver="B", window="second")` | 明确指定用户和窗口，双方当前选择保持原样 |
| `ui.on_driver("B", "second")`、`ui.on_window("second")` | 返回同一页面类型的新对象 |
| `driver.switch_to("second")`、`ui.switch_window("second")` | 切到前台，分别返回原生 Page 或新页面对象 |
| `driver.switch_by_index(0)`、`driver.switch_match(title="标题")` | 按序号或精确标题、URL 选择，匹配不唯一会报错 |
| `with driver.use_window("second") as tab:` | 临时切换，退出时原窗口仍存活则恢复 |
| `ui.open_popup(link, "second")` | 优先在源窗口监听新页，再触发点击，得到同类型对象 |
| `driver.expect_popup("second", source=page)` | 上下文管理器，适合自定义触发方式 |
| `ui.in_frame(frame)`、`ui.main_frame()` | 进入对应文档或回主文档。`get_page` 总是从目标主文档开始 |
| `ui.close_window()`、`driver.close_others(keep="main")` | 关闭实际绑定窗口或只保留指定窗口 |
| `driver.storage_state()`、`driver.clear_cookies()` | 读取授权状态快照或清理当前用户 Cookie，快照不能写入日志 |
| `drivers.close("B")`、`drivers.close_all()` | 关闭指定会话或逆序关闭全部，常规用例由夹具回收 |

### 元素、弹窗与文件

| 需求 | 常用方法 |
| --- | --- |
| 导航与等待 | `goto`、`back`、`forward`、`reload`、`wait_url`、`wait_load`、`url`、`title` |
| 定位 | `find`、`visible`、`resolve`。原生 Locator 须属于当前 Page，子文档从相应 `root` 定位 |
| 点击与输入 | `click`、`double_click`、`right_click`、`fill`、`clear`、`type_text`、`press`、`shortcut`、`focus`、`blur` |
| 选择与指针 | `check`、`uncheck`、`set_checked`、`select_option`、`hover`、`drag_to`、`scroll_into_view`、`scroll_by` |
| 读取 | `text`、`all_texts`、`value`、`attribute`、`count`、`is_visible`、`is_enabled`、`is_checked` |
| 等待与断言 | `wait_for`、`expect_visible`、`expect_hidden`、`expect_text`、`expect_value`、`expect_checked`、`expect_enabled`、`expect_count`、`expect_url`、`expect_title` |
| JS 对话框 | `handle_dialog(trigger, kind="confirm", accept=False)`。支持 alert、confirm、prompt、beforeunload，离开作用域移除监听 |
| 页面弹层 | `wait_modal(target)`、`close_modal(target, button)`。页面元素按 DOM 处理 |
| 文件与响应 | `upload` 处理现有文件输入框，`choose_files` 监听文件选择器，`download` 捕获下载，`wait_response` 在操作前订阅响应 |
| 证据 | `screenshot` 遮盖输入区，`action` 可给自定义操作增加统一日志 |

原生 `page.set_content()` 等调用不会自动成为项目动作。`is_visible` 适合即时判断，等待页面异步更新应使用 `expect_*`。`trigger` 可传定位键、原生 Locator 或无参数函数。可运行的事件场景见 [事件测试](tests/offline/test_events.py)。

## 报告与排障

### 看一条失败用例

1. 打开 `reports/index.html`，核对环境、浏览器、worker 数和重跑参数。按完整测试标识找到用例，先看最终状态，再展开失败的尝试。
2. 检查 `setup / call / teardown`。任一阶段失败或标为 `rerun`，该次尝试记为失败。前面有失败且最后通过的用例记 `flaky`。测试捕获了预期异常时，可以出现动作失败但测试通过。
3. 在动作表核对 `seq`、用户、窗口、对象、目标与异常。编号按动作开始先后分配，嵌套动作可先结束。每次尝试从 1 重新编号。
4. 通过本次尝试的 `action_log` 和 `screenshots` 查看对应文件。`summary.json` 的 `cases[].attempts[]` 保存阶段、时长、业务状态、失败类别和实际重跑情况。`case_id` 用于参数行，业务状态与测试结论独立。

| 产物 | 说明 |
| --- | --- |
| `reports/index.html`、`reports/summary.json` | 最近一次执行的可读视图与机器可读汇总 |
| `reports/logs/*.jsonl` | 逐动作记录，额外包含 case、worker、attempt |
| `reports/screenshots/*.png` | 失败现场，按用户和窗口区分 |
| `reports/traces/*.zip` | 开启追踪后保留的离线失败 Trace，具体路径见终端日志 |
| `reports/allure-results/` | Allure 原始结果和附件。安装 Allure CLI 后可运行 `allure serve reports/allure-results` |

本地 HTML 使用相对路径，归档整个 `reports/`。后续执行会覆盖汇总，默认 Allure 目录会清理，历史日志、截图或 Trace 可能仍在。统计时只看本轮引用。`screenshots` 是主列表，`screenshot` 仅指第一张。真实登录结果同时提供 `login_status` 和 `login_message` 字段。

框架动作日志只写操作元数据，不写输入值或底层异常正文。截图会遮盖各 frame 中的文本区和大多数输入框。页面普通文本、原生异常、业务消息、Trace 和第三方附件仍可能含敏感信息，归档或分享前要检查。

### 常见问题

| 现象 | 优先检查 |
| --- | --- |
| 文件夹里有测试，执行时没有选中 | 检查文件命名、`testpaths` 和 `live` 筛选。故障演练需要指定文件 |
| 改了个人配置没有生效 | 查看是否指定了 `--ui-config`，再看显式参数和页首实际值 |
| 报告中的窗口不对 | 检查构造时绑定的 Page 与传给 `get_page` 的两个别名 |
| 参数行没有按预期执行 | 用 `--collect-only` 检查 ID。检查同目录文件、命名数据集和 `enabled` |
| 没有重跑 | 检查全局次数、分类上限、失败阶段、标记、命令行过滤和真实模式 |
| 邮件没发出 | 检查策略、最终失败数、凭据变量及 SMTP 警告。仅有重试通过不会触发 `on_failure` |
| 报告没有更新 | 区分仅收集、启动错误和实际执行，检查输出目录及当前运行时间 |

### 提交前验证

```powershell
python -m pytest -n 2 --no-email
python -m pytest business/baidu/login/offline/retry_demo.py --ui-config=business/baidu/login/offline/retry.yaml --no-email
```

先归档第一轮报告，再运行第二条命令。拉取请求或手动触发 [离线工作流](.github/workflows/offline.yml) 后，Ubuntu 使用 Python 3.12 和 Chromium 并行检查默认离线套件，完成后尝试上传 `offline-reports`，保留 7 天。故障演练按上方命令单独执行。需要接入外部站点的业务测试应放在默认收集目录之外，按路径显式运行，避免普通回归产生外部操作。`live` 仅用于指定的百度演示。
