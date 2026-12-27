# UI-Automated-Testing · Playwright 自动化测试手册

项目使用 Python、Playwright 同步 API 和 Pytest。写第一条用例可以直接使用 `ui`。涉及多人协作时，用 `drivers` 创建彼此隔离的会话。封装的浏览器动作会记录所属用户和窗口，报告把同一条用例的所有尝试放在一起。

| 我现在想做什么 | 直接阅读 |
| --- | --- |
| 首次安装、从 Windows 或 IDE 执行 | [1 快速运行](#1-快速运行) |
| 找到某个文件，了解它由谁调用 | [2 项目代码树](#2-项目代码树) · [3 一次执行的生命周期](#3-一次执行的生命周期) |
| 换环境、选浏览器、配并发重跑或邮件 | [4 配置参考](#4-配置参考) |
| [5 五组 Demo 调用详解](#5-五组-demo-调用详解) | [百度登录](#百度登录) · [双用户四窗口](#双用户四窗口) · [多环境审批](#多环境审批) · [测试数据参数化](#测试数据参数化) · [失败分类重跑](#失败分类重跑) |
| 操作其他用户的标签页、弹窗、文件或 iframe | [6 页面操作与窗口](#6-页面操作与窗口) |
| 加一条用例，判断哪些文件需要维护 | [7 编写业务用例](#7-编写业务用例) |
| 定位失败、查阅证据、在 CI 验收 | [8 报告与排障](#8-报告与排障) |

## 1 快速运行

**第一次建议跑离线套件。** 它用真实浏览器操作本地 HTML 或拦截后的响应。安装依赖和浏览器时仍可能需要联网。没有安装 Python 时先准备 Python 3.11 或更高版本，CI 使用 3.12。

### Windows 一键入口

已下载项目可直接进入根目录，从 PowerShell 执行最后一行。脚本会准备项目内的 `.venv`、安装依赖、按配置选择浏览器并启动测试。

```powershell
git clone https://github.com/Zhouyoyoyo/UI-Automated-Testing.git
cd UI-Automated-Testing
.\run_demo.cmd offline
```

运行结束默认打开 `reports/index.html`，可直接查看[本轮结果和失败证据](#8-报告与排障)。仓库默认关闭邮件。若个人配置启用了邮件，脚本会沿用该配置，临时关闭请使用下面的 Pytest 入口。

> **双击 `run_demo.cmd` 或不带 `offline` 执行会访问百度。** 该入口只选一条真实登录演示。它会使用临时生成的虚构资料，遇到安全验证就停止。收到拒绝提示会按失败退出。现场演示要稳定复现各种分支，请用[百度离线用例](#百度登录)。

### 命令行与 IDE

要指定单条用例或追加参数，可在项目根目录准备独立环境。以下为 Windows PowerShell 命令。已有 `.venv` 时可以跳过创建步骤。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m pytest tests/offline/test_two_users_four_windows.py --browser chromium --no-email -q
```

若 PowerShell 不允许激活脚本，直接把下文命令开头的 `python` 换成 `.\.venv\Scripts\python.exe` 即可。Linux 或 macOS 用 `python3 -m venv .venv` 和 `source .venv/bin/activate` 进入虚拟环境，后面三条命令通用。只使用已安装的 Edge 时可以省略 Chromium 安装，并指定 `--browser msedge`。

在 IDE 中选择项目虚拟环境、Pytest 运行器和项目根目录作为工作目录。点击测试函数旁的运行按钮相当于按测试路径选择用例。运行器参数填 `--no-email` 等选项。直接执行测试文件不会触发 Pytest 的收集和夹具注入。

| 目标 | 在已激活的环境中执行 |
| --- | --- |
| 运行默认离线套件 | `python -m pytest --no-email -q` |
| 只运行单元和插件集成测试 | `python -m pytest tests/unit --no-email -q` |
| 显示浏览器，方便讲解四个窗口 | `python -m pytest tests/offline/test_two_users_four_windows.py --headed --slowmo 350 --no-email -q` |
| 查看参数化收集结果 | `python -m pytest tests/offline/test_yaml_cases.py --collect-only --no-email -q` |
| 两个 worker 并发回归 | `python -m pytest tests/unit tests/offline -n 2 --no-email -q` |

普通 `python -m pytest` 在 `tests/` 下收集并排除 `live` 用例。`examples/retry_demo.py` 会主动注入故障，需要显式指定文件和配套配置。**不要把五组演示同时加上 `--live`**，它会筛掉其他场景。

## 2 项目代码树

以下按职责列出仓库跟踪的目录和文件。点击节点可以直接读源码。`.venv/`、`config.local.yaml`、`.auth/` 和 `reports/` 是各运行环境自己的内容。打开一个分组就能看到其中的全部节点。

<details>
<summary><strong>启动入口、依赖与持续集成</strong></summary>

- [`README.md`](README.md)  本手册，集中说明运行、用例开发、配置和故障处理。
- [`run_demo.cmd`](run_demo.cmd)  进入脚本所在目录，检查 Python 版本，准备 Windows 虚拟环境并转交启动器。
- [`run_demo.py`](run_demo.py)  解析浏览器选择，组装启动参数，保存退出码并按条件打开本地报告。
- [`requirements.txt`](requirements.txt)  固定 Playwright、Pytest、xdist、重跑插件、Allure 插件和 PyYAML 的版本。
- [`pyproject.toml`](pyproject.toml)  指定测试搜索范围、标记、终端日志、Allure 输出位置及 Ruff 规则。
- [`config.yaml`](config.yaml)  管理环境、浏览器、执行策略、重跑类别、演示偏好和邮件默认参数。
- [`conftest.py`](conftest.py)  注册插件与选项，把生效设置交给本轮执行，筛选离线和真实演示。
- [`.gitattributes`](.gitattributes)  统一文本换行，Windows 命令脚本使用 CRLF。
- [`.gitignore`](.gitignore)  排除个人配置、登录态、本地环境、缓存和报告。
- [`.github/`](.github/)  GitHub 仓库级配置。
  - [`workflows/`](.github/workflows/)  自动化工作流定义。
    - [`offline.yml`](.github/workflows/offline.yml)  在拉取请求或手动触发时运行离线套件，上传报告。

</details>

<details>
<summary><strong>框架、夹具与 Pytest 插件</strong></summary>

- [`core/`](core/)  业务无关的浏览器与数据能力。
  - [`__init__.py`](core/__init__.py)  标识核心包。
  - [`config.py`](core/config.py)  读取 YAML，拒绝重复键，合并配置，提供环境副本和本轮参数。
  - [`data.py`](core/data.py)  加载测试数据，检查文件范围、行结构、唯一 ID 和开关类型。
  - [`driver.py`](core/driver.py)  由 DriverManager 管理用户，由 Driver 管理一个 Context 的页面与窗口别名。
  - [`base_page.py`](core/base_page.py)  固定窗口及文档，解析定位键，提供跨页绑定、导航与页面断言。
  - [`element_actions.py`](core/element_actions.py)  封装键鼠、输入、选择、拖放、元素状态、等待和断言。
  - [`events.py`](core/events.py)  在触发操作前监听原生对话框、文件选择、下载或响应，也处理网页弹层。
  - [`action_log.py`](core/action_log.py)  给一次尝试中的动作编号，记录归属、耗时与异常类型，导出 JSONL。
  - [`evidence.py`](core/evidence.py)  遮盖各 frame 中的常规输入区，供自动和手动截图共用。
  - [`login.py`](core/login.py)  转出 business.baidu.models 的类型和站点判断，供既有导入使用。
- [`fixtures/`](fixtures/)  将执行资源按作用域交给测试函数。
  - [`__init__.py`](fixtures/__init__.py)  标识夹具包。
  - [`browser.py`](fixtures/browser.py)  提供环境、浏览器、用户和页面夹具，保存失败证据并清理会话。
- [`hooks/`](hooks/)  Pytest 收集、重跑和结果处理插件。
  - [`__init__.py`](hooks/__init__.py)  标识插件包。
  - [`cases.py`](hooks/cases.py)  按 YAML 行 ID 展开测试项，通过 case 交付独立副本。
  - [`retry.py`](hooks/retry.py)  给失败阶段分类，限制当次失败能否继续重跑。
  - [`results.py`](hooks/results.py)  提供 report 夹具，合并各进程的阶段报告并写入本地结果。
  - [`mail.py`](hooks/mail.py)  转出 report.mail 中的校验、发送判断与投递函数。

</details>

<details>
<summary><strong>业务、定位与输入数据</strong></summary>

- [`business/`](business/)  按被测系统组织业务代码。
  - [`__init__.py`](business/__init__.py)  标识业务包。
  - [`baidu/`](business/baidu/)  集中实现百度示例的页面、组件、数据模型和公共步骤。
    - [`__init__.py`](business/baidu/__init__.py)  标识百度业务包。
    - [`home.py`](business/baidu/home.py)  打开首页，识别登录入口、用户菜单和提交后的结果。
    - [`login_panel.py`](business/baidu/login_panel.py)  枚举表单文档，处理登录方式、协议、错误与验证提示。
    - [`models.py`](business/baidu/models.py)  定义 LoginCase、Credentials 和 LoginResult，校验业务字段并处理脱敏。
    - [`login.py`](business/baidu/login.py)  用 login() 串联六个 Allure 步骤，将页面反馈转成业务结果。
- [`locators/`](locators/)  按页面维护可由 BasePage 解析的定位表。
  - [`baidu_home.yaml`](locators/baidu_home.yaml)  首页登录入口、备用链接、按钮和用户菜单。
  - [`baidu_login.yaml`](locators/baidu_login.yaml)  登录方式、表单字段、协议、提交、错误和验证提示。
- [`test_data/`](test_data/)  存放场景输入和断言预期。
  - [`baidu_login.yaml`](test_data/baidu_login.yaml)  定义单场景标识、固定入口、生成规则和结果等待时间。
  - [`notes.yaml`](test_data/notes.yaml)  三组备注输入与对应的显示预期。
- [`pages/`](pages/)  提供独立页面的兼容导入路径。
  - [`__init__.py`](pages/__init__.py)  标识页面包。
  - [`baidu_home.py`](pages/baidu_home.py)  转出业务包的 BaiduHome。
- [`components/`](components/)  提供局部组件的兼容导入路径。
  - [`__init__.py`](components/__init__.py)  标识组件包。
  - [`baidu_login.py`](components/baidu_login.py)  转出登录组件和验证异常。
- [`flows/`](flows/)  保留类形式的流程调用入口。
  - [`__init__.py`](flows/__init__.py)  标识流程包。
  - [`baidu_login.py`](flows/baidu_login.py)  BaiduLoginFlow 在构造时固定页面，run() 调用业务包的 login()。

</details>

<details>
<summary><strong>用例、演示与回归验证</strong></summary>

- [`tests/`](tests/)  Pytest 默认测试目录，按运行条件组织。
  - [`live/`](tests/live/)  需要显式选择的外部站点演示。
    - [`test_baidu_login.py`](tests/live/test_baidu_login.py)  关联 Allure 用例 ID，记录登录结论，只有确认登录成功才通过。
  - [`offline/`](tests/offline/)  在本地页面上验证交互行为和业务分支。
    - [`conftest.py`](tests/offline/conftest.py)  提供 baidu_stub，组装页面、拦截请求并记录提交特征。
    - [`login.html`](tests/offline/login.html)  模拟表单、协议控件和异步响应，向测试端返回布尔标志。
    - [`test_login_flow.py`](tests/offline/test_login_flow.py)  覆盖登录布局、正反结果、验证、协议异常及流程绑定。
    - [`test_two_users_four_windows.py`](tests/offline/test_two_users_four_windows.py)  验证四窗口数据、跨页协作和失效对象保护。
    - [`test_environment.py`](tests/offline/test_environment.py)  两个独立用户在同一环境审批订单并复核结果。
    - [`test_yaml_cases.py`](tests/offline/test_yaml_cases.py)  让同一个保存动作接受不同备注和期望值。
    - [`test_driver_manager.py`](tests/offline/test_driver_manager.py)  验证上下文隔离、窗口生命周期、弹出页和状态复制。
    - [`test_element_actions.py`](tests/offline/test_element_actions.py)  验证控件操作、等待、断言、手势及敏感输入保护。
    - [`test_events.py`](tests/offline/test_events.py)  验证对话框、弹层、文件传输、响应和监听器清理。
  - [`unit/`](tests/unit/)  框架单元测试和在临时项目中执行的插件集成测试。
    - [`test_case_loader.py`](tests/unit/test_case_loader.py)  验证数据结构、路径边界、收集 ID、跳过和隔离。
    - [`test_environments.py`](tests/unit/test_environments.py)  验证环境选择、局部覆盖、地址和变量约束。
    - [`test_login_case.py`](tests/unit/test_login_case.py)  验证业务模型、数据生成、脱敏和站点范围。
    - [`test_mail.py`](tests/unit/test_mail.py)  模拟 SMTP，验证策略、收件人、附件与错误处理。
    - [`test_results.py`](tests/unit/test_results.py)  验证阶段汇总、跨次隔离、截图列表、HTML 转义和兼容字段。
    - [`test_retry.py`](tests/unit/test_retry.py)  验证不同异常到五种失败类别的映射。
    - [`test_runtime_config.py`](tests/unit/test_runtime_config.py)  验证配置覆盖、无效参数、启动器及报告视图。
    - [`test_runtime_integration.py`](tests/unit/test_runtime_integration.py)  在临时项目验证并发、重跑、命令行和主进程发信。
- [`examples/`](examples/)  需要显式选取的故障演练。
  - [`retry_demo.py`](examples/retry_demo.py)  可控地制造一次点击超时和两次连接中断。
  - [`retry.yaml`](examples/retry.yaml)  设置重跑总次数、分类上限和间隔，并关闭邮件。

</details>

<details>
<summary><strong>报告生成与邮件</strong></summary>

- [`report/`](report/)  存放报告转换、展示与通知逻辑。运行产物写入复数目录 reports/。
  - [`__init__.py`](report/__init__.py)  标识报告包。
  - [`compat.py`](report/compat.py)  在读写边界将单张截图和登录专用字段与通用格式互转。
  - [`render.py`](report/render.py)  将同一份汇总渲染成本机或邮件版 HTML。
  - [`report.html`](report/report.html)  定义报告布局、样式和模板占位符。
  - [`mail.py`](report/mail.py)  校验邮件参数，按最终结果决定是否生成附件并经 SMTP 发送。

</details>

## 3 一次执行的生命周期

以 `python -m pytest tests/offline/test_environment.py --env uat --no-email -q` 为例。这个函数只声明了 `ui, drivers, env, report` 四个参数。它能直接操作网页，是因为 Pytest 会先解析这些参数依赖的夹具。

```mermaid
flowchart TD
  A["脚本或 IDE 选择用例"] --> B["Pytest 合并配置并收集测试"]
  B --> C{"需要浏览器吗"}
  C -->|需要| D["在本进程按需启动或复用 Browser"]
  C -->|无需| E["准备本次尝试的夹具"]
  D --> E
  E --> F["运行用例并记录阶段结果"]
  F --> G["失败取证与夹具清理"]
  G --> H{"插件决定继续重跑吗"}
  H -->|继续| E
  H -->|结束| I["主进程归并所有尝试"]
  I --> J["写入 JSON 和本地 HTML"]
  J --> K{"邮件策略允许吗"}
  K -->|允许| L["生成独立附件并投递"]
  K -->|跳过| M["返回测试退出码"]
  L --> M
```

图里展示一条用例的重跑路径。实际执行时主进程会陆续收到各阶段的报告，等**全部用例**结束后才生成本轮汇总。Allure 插件在执行期间独立写原始结果。

### 从点击执行到拿到页面

1. **选入口。** 双击时，[run_demo.cmd](run_demo.cmd) 先进入项目根目录，创建或复用虚拟环境，检查版本并安装依赖。[run_demo.py](run_demo.py) 的 `main()` 读取配置，准备浏览器后用同一个 Python 启动 Pytest。直接使用 IDE 的 Pytest 运行器或命令行时从下一步开始。
2. **注册并解析。** [pyproject.toml](pyproject.toml) 定义默认目录、日志、标记和 Allure 输出。[根 conftest](conftest.py) 通过 `pytest_plugins` 注册四个插件，`pytest_addoption` 添加项目选项。`pytest_cmdline_main` 调用 `_runtime_settings()`，在 xdist 分配进程前合并参数。当前进程通过 `current_settings()` 获取该次配置，执行结束后恢复原作用域。
3. **确定进程和报告写入方。** 串行时当前进程直接运行。并行时主进程通过 `pytest_xdist_setupnodes` 得到展开后的节点数，worker 从分配信息取得总数。`pytest_sessionstart` 在节点准备后只给主进程注册 [Results](hooks/results.py)，仅收集模式跳过注册。
4. **生成用例。** [数据插件](hooks/cases.py) 的 `pytest_generate_tests` 只处理带 `cases` 标记的测试。`pytest_collection_modifyitems` 负责记录行 ID、按 `live` 标记筛选。并行时各 worker 收集相同的测试项，由 xdist 分配执行。订单审批没有参数行，因此只有一个测试项。
5. **创建运行资源。** [浏览器夹具](fixtures/browser.py) 调用 `sync_playwright()` 和引擎的 `launch()`。`drivers` 创建本次 `ActionLog`，进入 `DriverManager`，调用 `new("default")`。它依次创建 Context、设置超时、按需开始 Trace，再创建 `main` 标签页。
6. **绑定对象。** `driver` 取默认用户，`page` 取该用户的 `main`，`ui` 构造 `BasePage(page)`。原生 Page 通过 `Driver.for_page()` 回查当前作用域，`manager.owner()` 按 Context 身份找回用户。测试函数同时请求的 `drivers` 就是创建这个 `ui` 的管理器。

### 函数参数速查

| 在测试函数中声明 | 得到什么 | 何时需要 |
| --- | --- | --- |
| `ui` | 绑定 `default/main` 的 BasePage | 日常交互、断言、跨页绑定 |
| `page` | 同一个原生 Playwright Page | 接入已有页面类、设置路由或构造本地 DOM |
| `driver` | `drivers.default`，也就是 `drivers["default"]` | 为默认用户创建、切换或关闭窗口 |
| `drivers` | 本次尝试的 DriverManager | 第二个用户、独立 Context、用户间协作 |
| `browser` | 当前执行进程按需启动的 Browser | 需要直接操作原生浏览器时使用。自行创建的 Context 需自行配置和清理 |
| `storage_state` | 默认 `None`，供默认用户初始化 | 业务测试目录可以用同名夹具提供已获授权的本地状态 |
| `env` | 环境名称、基础地址、变量副本 | 断言环境相关的内容。只用相对地址时可省略 |
| `case` | `@pytest.mark.cases` 选中的数据行深副本 | 一条用例按多个输入重复执行 |
| `report` | 当前测试项的 BusinessReport | 记录已脱敏的业务结论，配合断言使用 |

### 从一次点击到本轮汇总

1. **动作。** `ui.click(target)` 进入 [ElementActions](core/element_actions.py) 的 `_element()`，由 `BasePage.action()` 记录归属。`resolve()` 把定位键解析成 Locator，或检查传入的 Locator 是否属于同一窗口，随后由 Playwright 执行点击。成功和异常都会写入动作耗时。
2. **阶段。** Pytest 分别产生准备 `setup`、执行 `call` 和清理 `teardown` 报告。准备失败时可能没有 `call`。[重跑钩子](hooks/retry.py) 分类失败，[浏览器钩子](fixtures/browser.py) 在会话可用时取证。每次尝试结束，管理器按注册逆序关闭 Context，夹具把完整动作和日志路径附加到测试项。会话级 Browser 在进程结束测试时关闭。
3. **重跑。** `pytest-rerunfailures` 决定是否再执行。新一轮 `pytest_runtest_setup` 清掉前一轮的业务提示、截图和动作属性，保留数据行 ID。函数级夹具重新创建用户、页面和数据副本，已上报的旧证据依然保留。
4. **合并。** `Results.pytest_runtest_logreport()` 用 `nodeid` 区分用例，用尝试编号区分重跑。`summary()` 组合三阶段结果并统计最终状态。`pytest_sessionfinish()` 先写 JSON，再调用 [render_html()](report/render.py) 生成本地 HTML，最后交给[邮件模块](report/mail.py)判断是否投递。启动脚本收到退出码后决定是否打开报告。

## 4 配置参考

### 一次运行读哪些值

[config.yaml](config.yaml) 存团队默认值。个人设置放在项目根目录的 `config.local.yaml`，该文件已被 Git 忽略，只写需要覆盖的字段即可。例如将默认环境改为验收环境，启用两个进程，允许符合条件的失败重跑一次。

```yaml
environment: uat
execution:
  workers: 2
  reruns: 1
  reruns_delay_s: 0.5
```

[配置加载器](core/config.py) 和 [Pytest 入口](conftest.py) 按以下顺序处理配置，后一步覆盖前一步。

1. 读取完整的 `config.yaml`。
2. 若指定 `--ui-config=文件路径`，只叠加该文件。否则读取本机存在的 `config.local.yaml`。相对路径从项目根目录算起，也支持绝对路径。仓库外的文件建议用等号形式 `--ui-config=路径`，避免路径被当成要收集的测试目录。普通分组按字段覆盖，环境按名称合并，`variables` 按键合并，列表整体替换。
3. 应用显式传入的 Pytest 参数。`-n 0`、`--slowmo 0`、`--headless` 等关闭选项同样有效。真实演示另有执行限制。

在项目根目录试跑下面的命令。第一条临时改用开发环境并关闭并发和默认重跑。第二条换用仓库提供的策略文件，个人配置不参与本轮运行。

```powershell
python -m pytest tests/offline/test_environment.py --env dev -n 0 --reruns 0 --no-email -q
python -m pytest examples/retry_demo.py --ui-config=examples/retry.yaml --no-email -q
```

YAML 用 UTF-8 保存，布尔值写 `true` 或 `false`，数字不用引号。重复键、未知字段、类型错误、指定文件缺失或所选环境未定义时，启动阶段就会报错。`--no-email` 仅关闭本轮发送，邮件字段格式仍会校验。

### 环境和浏览器

| YAML 字段 | 默认值 | 修改方法及用途 |
| --- | --- | --- |
| `environment` | `test` | `--env uat`。内置 `dev`、`test`、`uat` 三个模拟环境 |
| `environments.<名称>.base_url` | 各环境使用自己的 `.example.invalid` 地址 | 必填 HTTP(S) 地址，允许路径前缀，自动补末尾的 `/`。地址中不能有凭据、查询参数或片段 |
| `environments.<名称>.variables` | 示例预置店铺名 `shop` | 可省略。键用字符串，值支持字符串、数字或布尔值。用例通过 `env.variables` 取独立副本 |
| `browser.name` | `auto` | `--browser` 可选 `auto`、`chromium`、`msedge`、`chrome`、`firefox`、`webkit` |
| `browser.headed` | `false` | `--headed` 显示窗口，`--headless` 隐藏窗口 |
| `browser.slowmo_ms` | `0` | `--slowmo 200` 将操作放慢 200 毫秒，0 关闭慢放 |
| `browser.locale` | `zh-CN` | 新用户的语言区域，可用 `drivers.new("B", locale="en-US")` 单独指定 |
| `browser.viewport_width`、`browser.viewport_height` | `1440`、`920` | 内容区宽、高，单位为 CSS 像素。创建用户时可传 `viewport` 字典覆盖 |
| `browser.timeout_ms`、`browser.navigation_timeout_ms` | `10000`、`20000` | 每个 Context 的默认操作和导航超时，单位为毫秒。显式等待时长和 Playwright 断言超时单独生效 |

[浏览器夹具](fixtures/browser.py) 使用解析后的引擎。Windows 下 `auto` 优先检测常见安装目录中的 Edge，未找到时选 Chromium。其他系统的 `auto` 选 Chromium。明确指定 `msedge` 或 `chrome` 时使用本机已安装的品牌浏览器。

环境变量 `UI_BROWSER_PATH` 可指定与引擎匹配的可执行文件。设置后 `auto` 选 Chromium，启动脚本跳过浏览器下载安装。显式指定的 `msedge` 和 `chrome` 忽略该路径。直接运行 Pytest 时，需提前准备所选引擎，例如 `python -m playwright install firefox`。

### 启动脚本与真实演示

| 入口 | 窗口与慢放 | 自动打开报告 |
| --- | --- | --- |
| `run_demo.cmd` | `demo.headed: true`、`demo.slowmo_ms: 350` | 由 `demo.open_report` 控制，默认 `true` |
| `run_demo.cmd offline` | 读取 `browser.headed`、`browser.slowmo_ms` | 同上 |
| `python -m pytest`，包括直接加 `--live` | 读取 `browser` 分组和本次命令行参数 | 不自动打开 |

[启动脚本](run_demo.py) 仅在测试退出码为 0 或 1 且 `reports/index.html` 存在时尝试打开报告。需要传入 `--env`、`--ui-config` 或 `--no-email` 等选项时，直接使用 Pytest。

`--live` 只选择真实演示，最多一条用例。环境固定为 `baidu-live`，`base_url` 为 `None`，使用业务数据中的绝对地址和空白登录态。框架停用并发、重跑及 Trace，显式要求并发、正数重跑或开启 Trace 会报错。**真实演示仍遵循邮件配置**，临时停止投递用 `--no-email`。

### 并发与失败处理

| YAML 字段 | 默认值 | 临时覆盖和含义 |
| --- | --- | --- |
| `execution.workers` | `0` | `-n 0` 串行，`-n 2` 使用两个 worker，`-n auto` 由 xdist 计算。一个用例内的多个用户仍在同一个进程 |
| `execution.reruns` | `0` | `--reruns 2` 允许首次执行外再尝试两次，仍受分类和插件条件限制 |
| `execution.reruns_delay_s` | `0` | `--reruns-delay 0.5`。重跑间隔用秒，支持非负小数 |
| `execution.trace_on_failure` | `false` | `--ui-trace` 开启离线失败追踪，`--no-ui-trace` 关闭 |
| `retry.timeout`、`retry.network` | `inherit` | 服从总上限，可设更低的次数 |
| `retry.assertion`、`retry.business`、`retry.other` | `0` | 默认禁止这三类失败重跑。单独提高 `--reruns` 不会开放它们 |

运行中的用例通常只需 `env`。查看浏览器或进程数时，在测试函数内读取 `current_settings()`。将这份配置视为只读，重新调用 `load_settings()` 只会重读 YAML，拿不到 Pytest 参数。

```python
from core.config import current_settings


def test_runtime(env):
    settings = current_settings()
    assert settings.environment.name == env.name == settings["environment"]
    assert settings.browser.name == settings["browser"]["name"]
    assert settings.execution.workers >= 0
```

在 `reports/summary.json` 的 `runtime` 中可核对实际进程数、浏览器和全局重跑参数。`--force-reruns` 优先于 `--reruns`。单条用例实际执行次数见该用例的 `attempts`。

### 报告邮件

项目默认 `email.enabled: false`，`host`、`sender` 为空，`to` 和 `cc` 为空列表。以下为个人覆盖文件中的邮件分组。主机和地址均为占位值，启用前换成真实配置。其余字段展示项目默认值。

```yaml
email:
  enabled: true
  when: on_failure
  host: smtp.example.invalid
  port: 465
  security: ssl
  timeout_s: 15
  username_env: UI_SMTP_USERNAME
  password_env: UI_SMTP_PASSWORD
  sender: ui-bot@example.invalid
  to: [qa@example.invalid, owner@example.invalid]
  cc: [lead@example.invalid]
  subject: UI 自动化测试报告
```

- `when: on_failure` 仅在最终仍有失败用例时发送。`when: always` 对每轮有结果的运行发送一次。只收集或没有用例结果时不发送。
- `to` 至少有一个地址，无抄送时填 `cc: []`。每项写一个完整邮箱地址，不带显示名。地址按顺序去重，不区分大小写，同一地址优先保留在收件人中。
- `security` 可用 `ssl` 直接建立 TLS 连接，或用 `starttls` 在认证前升级连接。按服务商要求设置端口和连接超时秒数。
- `username_env` 和 `password_env` 填环境变量名。将账号、授权码放在启动进程的环境变量或 CI 密钥中。仅当 SMTP 服务允许免认证中继时，将两项同时设为 `""`。
- [邮件模块](report/mail.py) 只在需要投递时读取凭据。主进程发送一封汇总邮件，附带独立 HTML 和 JSON。附件包含动作数据，截图、JSONL 文件与 Trace 留在执行环境。缺少凭据、投递失败或部分拒收会有警告，本地报告和测试退出码保留。

## 5 五组 Demo 调用详解

每条命令都从项目根目录运行。可以把文件路径填进 IDE 的测试目标，把路径后面的选项填进运行参数。下面的动作序号来自默认配置下的实际离线记录，均以**本次尝试**为单位。每次独立运行会重新生成本轮汇总，需要对照多组结果时可用本节末尾的联跑命令。

### 百度登录

先运行[本地登录测试](tests/offline/test_login_flow.py)。第一条运行该文件内的全部测试，第二条只观察一个拒绝场景。

```powershell
python -m pytest tests/offline/test_login_flow.py --no-email -q
python -m pytest "tests/offline/test_login_flow.py::test_rejection_and_agreement[dialog-unchecked-checked]" --no-email -q
```

**执行从哪里分叉？** 上面的拒绝用例调用 [baidu_stub](tests/offline/conftest.py)，先在当前 Context 上注册路由，用 [login.html](tests/offline/login.html) 组装弹层、iframe 或同页跳转，其他请求一律中止。它只向测试端回传生成规则、长度、协议和记住登录四个布尔标志。真实入口由 Windows 脚本选择 [test_baidu_login](tests/live/test_baidu_login.py)，使用空白 Context，不安装这套拦截。这两条路径共用 [login()](business/baidu/login.py)。单独验证备用入口或 HTTP 503 的离线测试则自行设置路由。

**数据如何进入流程？** 真实用例先调用 [LoginCase.load()](business/baidu/models.py)，经 `load_dataset("baidu_login", expected=dict)` 读取[单场景文件](test_data/baidu_login.yaml)，再用 `allure.dynamic.id(case.id)` 关联业务 ID。直接调用 `login(page)` 时，函数会自行加载同一模型。模型只接受下表五个字段。

| 字段 | 项目值 | 用途 |
| --- | --- | --- |
| `id` | `BAIDU-LOGIN-001` | 标识业务场景，与 Pytest 的测试路径分开 |
| `url` | `https://www.baidu.com/` | 固定入口，独立于运行环境的 `base_url` |
| `account_prefix` | `uitest` | 字母开头的 1 至 12 位英文字母或数字。临时资料使用保留域名 `example.invalid` |
| `password_length` | `16` | 生成长度，允许 12 至 32 的整数 |
| `result_timeout_ms` | `12000` | 提交后的结果观察时限。与导航和表单识别各自计时 |

**六个业务步骤如何对应底层动作？** [BaiduHome](business/baidu/home.py) 使用[首页定位表](locators/baidu_home.yaml)，[BaiduLoginPanel](business/baidu/login_panel.py) 使用[表单定位表](locators/baidu_login.yaml)。表中序号对应上面的单条离线用例，动作 1 和 2 是创建会话及主窗口。

| Allure 步骤 | 函数调用与关键判断 | 动作序号 |
| --- | --- | --- |
| 打开首页 | `home.open()` 调用 `goto()`，等 DOM 加载，核对响应和站点范围 | 3 |
| 进入登录 | `home.open_login()` 优先查右上角入口，再找可见登录链接或按钮。`open_password_mode()` 扫描主文档和子 frame，识别表单或验证提示，模式最多切换一次 | 4–6 |
| 填写表单 | `fill_credentials()` 检查表单归属与验证状态，使用封装的填写动作。日志只保留定位键 | 7–8 |
| 核对协议 | `accept_agreement()` 检查复选框或关联标签，已勾选则保持原样。禁用且未选中或无法确认时停止。未展示时记为 `absent`，忽略“记住登录” | 9–10 |
| 提交 | `submit()` 再次检查表单状态，触发一次提交 | 11 |
| 读取结果 | `wait_for_login_result()` 反复调用 `feedback()` 和 `signed_in()`。跳转中 frame 被移除时只重新观察，避免重复提交 | 12 |

`login()` 把结果交还给调用者。登录入口将 `result.description` 写进 `report.result()`，附件标题为“登录结果”。若 `result.succeeded` 为假，`pytest.fail()` 将这次执行判为业务失败。离线测试按各自的期望断言，例如上表的用例会核对提示、协议和提交次数，最终在动作 13 关闭会话。

| 业务状态 | 页面证据 | 真实入口的测试结论 |
| --- | --- | --- |
| `challenge` | 文档中出现验证码或安全验证，优先于同时出现的错误提示 | 停止操作，失败 |
| `rejected` | 读取到非空且可见的错误信息，替换临时账号和密码后返回 | 失败，报告展示提示 |
| `success` | 仍在允许的站点，主文档用户菜单可见，登录入口与密码框均不可见 | 通过 |
| `timeout` | 观察到期，缺少成功证据且没有明确拒绝。仅弹窗消失不算成功 | 失败 |
| `page_error` | 首页响应异常、无法找到表单、协议不可操作等 | 失败，显示所处步骤 |

**如何读结果？** 登录测试文件包含 19 个测试项。收到“账号或密码错误”时，上面的负向测试可以通过。真实入口若收到同样提示，会输出“登录失败｜账号或密码错误（协议已勾选）”并返回失败。这里的 `timeout` 是业务状态字符串。真实用例随后执行 `pytest.fail()`，因此报告中对应的失败类别是 `business`，不会因此再尝试一次。

### 双用户四窗口

```powershell
python -m pytest tests/offline/test_two_users_four_windows.py --no-email -q
```

点击[任一测试函数](tests/offline/test_two_users_four_windows.py)时，Pytest 都先建立一套新的 `four_windows`。`drivers.default` 作为 A，`drivers.new("B")` 创建 B。两人分别调用 `new_tab("detail", activate=False)`，再用 `set_content()` 放入相同的备注框。此时一个 Browser 内有两个独立 Context，每个 Context 都有两个 Page。

**第一条 `test_write_from_a_to_b` 如何证明不会串窗？** 先向四个输入框填入不同内容，再故意让 A 选中详情、B 选中主页。下面是测试中跨用户写入的核心片段，变量由前面的夹具和页面构造步骤提供。

```python
a.switch_to("detail")
b.switch_to("main")
target = a_main.get_page(NotePage, driver="B", window="detail")
target.fill("note", "从 A 写入 B 详情")
a_main.fill("note", "继续写 A 主窗口")
```

`get_page()` 先通过 A 持有的管理器找到 B，再调用 `b.window("detail")` 取得目标窗口，最后用那一个 Page 构造新的 `NotePage`。原测试验证两个 Python 对象不同，但 `target.page is b_detail.page`，窗口数也保持不变。

| 窗口 | 两次写入后的备注 | 此时 Driver 是否选中 |
| --- | --- | --- |
| `default/main` | 继续写 A 主窗口 | 否 |
| `default/detail` | A 详情 | 是 |
| `B/main` | B 主窗口 | 是 |
| `B/detail` | 从 A 写入 B 详情 | 否 |

**第二条 `test_different_page_classes` 如何从 A 操作不同类型的页面？** B 的详情页预置审批按钮。A 在备注页发起申请，`author.get_page(ReviewPage, driver="B", window="detail")` 返回审批对象。`reviewer.approve()` 在 B 点击并断言“已通过”，随后 `author.expect_value()` 仍在 A 检查“申请审批”。如果要在 A 的页面方法中操作 B，可写 `self.get_page(ReviewPage, driver="B", window="detail").approve()`。

**第三条 `test_reject_foreign_locators_and_stale_window` 为什么日志里会有失败？** 两次跨窗口传入 Locator 应抛 `ValueError`。关闭 B 的详情窗口并重建同名页后，旧对象再写入应抛 `RuntimeError`。`pytest.raises` 捕获这三次预期异常，用新对象核对输入框仍为空。用例通过，动作日志保留拦截证据。

| 从 HTML 展开的测试项 | 本地实测 | 应重点查看的动作 |
| --- | --- | --- |
| 跨用户写入 | 24 个动作 | 15 在 A 绑定，16 写入 `B/detail`，17 回到 `default/main` 写入 |
| 不同页面类协作 | 13 个动作 | 8 在 A 绑定，9–10 在 B 审批和断言，11 在 A 复核 |
| 拒绝混用窗口 | 18 个动作 | 7、9、14 拦截无效操作。测试阶段通过，无自动失败截图 |

每条测试清理时先关闭 B 再关闭 A。三个 `nodeid` 在报告中独立显示，每条对应一份跨两个用户的动作日志。

### 多环境审批

```powershell
python -m pytest tests/offline/test_environment.py --env uat --no-email -q
```

1. 启动时 `--env uat` 选中验收环境。[test_order_approval](tests/offline/test_environment.py) 读取 `env.name` 和 `env.variables.get("shop", "示例店铺")`，得到标题“uat · 验收店铺 订单 42”。
2. 申请人使用 `ui`，审批人用 `BasePage(drivers.new("reviewer"))` 一次创建并绑定。管理器为两个 Context 都设置 `https://uat.example.invalid/`。
3. 申请人先注册 `respond(route)`，调用 `goto("orders/42")` 并断言完整地址、标题和“待审批”。接着，审批人在自己的 Context 重复这组操作。响应由本地函数产生，两个用户通过它共享订单状态，浏览器登录态仍相互隔离。
4. 动作 13 是 `reviewer/main` 点击“通过”。模拟的 POST 把共享状态改成“已通过”。审批人先断言，动作 15 再由 `default/main` 刷新并复核。两边都通过后才记录 `report.result(status="approved", message="订单 42 审批通过")`。
5. 本轮报告显示环境 `uat`，一条通过、18 个动作。业务文字出现在 HTML 和 Allure 附件中，JSON 的本次尝试记录 `business_status` 与 `business_message`。若前面的断言中断，就没有这条成功提示。

新增环境时，在个人覆盖文件中加入下例并改用 `--env lab`。基础地址带路径前缀时，`goto("orders/42")` 保留 `/app/`，`goto("/orders/42")` 从站点根目录解析。这个演示即使改了地址仍会本地拦截，需要验证真实应用时，应在自己的业务用例中直接导航。

```yaml
environments:
  lab:
    base_url: https://lab.example.invalid/app/
    variables:
      shop: 集成店铺
```

### 测试数据参数化

运行[备注保存](tests/offline/test_yaml_cases.py)时，第一条命令选择整个文件，第二条只选择带首尾空格的数据。用引号包住含方括号的完整测试 ID。

```powershell
python -m pytest tests/offline/test_yaml_cases.py --no-email -q
python -m pytest "tests/offline/test_yaml_cases.py::test_save_note[note-trim]" --no-email -q
```

1. **收集时展开。** `@pytest.mark.cases("notes")` 触发 [pytest_generate_tests](hooks/cases.py)。`_load_cases()` 调用 [load_dataset()](core/data.py) 读取 [test_data/notes.yaml](test_data/notes.yaml)。当前进程以数据集名为键把行索引放入 `config.stash`。同一进程内其他函数使用这份数据时无需重复解析。
2. **生成 ID。** 每个 `pytest.param` 的参数值和显示 ID 都是行 ID。`indirect=True` 让 `case` 夹具按 ID 取回数据。收集钩子把标识保存在 `case_id`，Allure 参数里只出现 ID。每行都有独立的 `nodeid`，可单独调试和重跑。
3. **执行时取值。** `case` 对原行做 `deepcopy`。`test_save_note(ui, case)` 建立本地表单，把 `case["note"]` 写入输入框，点击保存。页面脚本去除首尾空格并写入状态区，`expect_text()` 等待其等于 `case["expected"]`。
4. **清理并汇总。** 每行独立创建并关闭会话。报告列出三条通过记录，每条有六个动作。重跑会重新取得数据副本，前一次对嵌套字段的修改不会延续。

| 行 ID | 输入，含引号内的空格 | 页面期望 |
| --- | --- | --- |
| `note-normal` | `"请核对订单"` | 已保存「请核对订单」 |
| `note-trim` | `"  需要复核  "` | 已保存「需要复核」 |
| `note-blank` | `"   "` | 备注不能为空 |

**增加同类场景只改 YAML。** 把这行追加到原列表末尾，重新收集时将看到第四条测试项。若暂时停用，在该项加 `enabled: false`，报告仍保留跳过记录。

```yaml
- id: note-punctuation
  note: "  收货后，请复核！  "
  expected: "已保存「收货后，请复核！」"
```

数据文件顶层允许一个非空字典或由非空字典组成的非空列表。每行必须有唯一的字符串 `id`。环境名、数据集名和行 ID 由 1 至 64 个英文字母、数字、点、下划线或短横线组成，首字符必须为英文字母或数字。纯数字 ID 需要引号。`enabled` 必须是布尔值。

一个函数只使用一个 `cases` 标记，须声明 `case`。填文件名主体，省略 `.yaml`，不接受路径或符号链接。通用加载器校验结构，业务字段由用例或自己的模型校验。百度单场景模型固定五个字段，不含参数行开关。

### 失败分类重跑

```powershell
python -m pytest examples/retry_demo.py --ui-config=examples/retry.yaml --no-email -q
```

[策略文件](examples/retry.yaml) 设置全局最多额外重跑两次，间隔 0.1 秒。超时最多重跑一次，网络异常沿用全局上限。直接运行[故障演练](examples/retry_demo.py)而漏掉策略文件时，仓库默认重跑次数为零，注入的异常会直接导致失败。

| 测试函数 | 第 1 次尝试 | 第 2 次尝试 | 第 3 次尝试 | 最终状态 |
| --- | --- | --- | --- | --- |
| `test_delayed_save` | 按钮禁用，点击等待 500 毫秒后抛出 Playwright 超时 | 重建页面，按钮可用，点击后断言“已保存” | 无 | `flaky` |
| `test_service_recovery` | 主动抛出 `ConnectionResetError` | 再次模拟连接中断 | 创建本地状态区，断言“服务已恢复” | `flaky` |

**重跑由谁决定？**

1. 函数读取 `request.node.execution_count` 区分当前尝试。发生异常后，[classify()](hooks/retry.py) 按异常对象分类，`pytest_runtest_makereport` 把类别放入本阶段的用户属性。准备、执行、清理阶段都参与判断。
2. 类别上限只会收紧重跑范围。上限为 `0` 时首次失败即阻止重跑。为 `1` 时第一次失败有资格重跑，第二次失败就超过上限。比较的是当前尝试序号，各类别没有可相加的独立次数。任一失败阶段都可能阻止下一次尝试。
3. `pytest-rerunfailures` 根据总次数、`flaky` 标记、过滤条件和分类限制决定是否重跑。每次重新准备夹具，前一次失败的截图和日志仍归属于那次尝试。`retried` 按是否真的有下一次执行填写。
4. 主进程汇总两条测试、五次尝试。前三个失败事件各有一张截图，最终两条都是重试通过。网络模拟的前两次尝试都在设置页面内容前抛出异常，截图可能只有空白页，此时优先查 `failures.call` 和异常类型。

| `retry` 下的类别 | 框架识别依据 | 本示例允许额外重跑 |
| --- | --- | --- |
| `timeout` | Python 或 Playwright 的超时异常 | 1 次 |
| `network` | 连接异常、DNS 解析异常或受支持的 Playwright 网络错误码 | 2 次 |
| `assertion` | `AssertionError`，包括常用的 `assert` 和 Playwright 断言失败 | 0 次 |
| `business` | `pytest.fail()` 抛出的业务失败 | 0 次 |
| `other` | 其他程序异常和未识别错误 | 0 次 |

`@pytest.mark.flaky(reruns=...)` 可设置单条测试次数。`--only-rerun` 和 `--rerun-except` 可以进一步过滤异常。涉及下单、支付等写入行为时，先确认重复执行不会造成重复业务操作。

### 三组 YAML 演示联跑

```powershell
python -m pytest tests/offline/test_environment.py tests/offline/test_yaml_cases.py examples/retry_demo.py --env uat --ui-config=examples/retry.yaml -n 2 --no-email -q
```

在仓库自带的三行备注数据下，审批 1 条、备注 3 条、故障演练 2 条。只看最终状态共有 6 条，通过前还发生了 3 次重跑。下面三个口径可以相互核对。

| 查看位置 | 本地运行结果 | 统计对象 |
| --- | --- | --- |
| Pytest 终端 | `6 passed, 3 rerun` | 六条最终通过，另有三次重跑 |
| 本地 HTML 和 JSON | `total=6, passed=4, flaky=2, failed=0, skipped=0` | 每个测试 ID 只计算一次，重试通过单列 |
| Allure 原始结果 | 9 个 `*-result.json`，其中 6 个 `passed`、3 个 `broken` | 每次尝试独立记录。此处三次注入故障均为异常 |

本次还生成了 9 份动作日志和 3 张失败截图。核对时按 `summary.json` 引用的路径检查，磁盘目录可能留有其他运行的文件。

## 6 页面操作与窗口

### 从一个输入框开始

用例里有现成的 `ui` 时，可以直接写 `ui.fill(ui.page.get_by_label("备注"), "请复核")`。多处用到同一控件时，把定位规则写到页面类里。下面的测试可放入 `tests/offline/test_note.py` 独立运行。

```python
from core.base_page import BasePage


class NotePage(BasePage):
    locators = {
        "note": {"label": "备注"},
        "save": {"role": "button", "name": "保存"},
        "result": {"role": "status"},
    }


def test_note(ui):
    ui.page.set_content("""
        <label>备注<input></label>
        <button onclick="document.querySelector('output').textContent='已保存'">保存</button>
        <output role="status"></output>
    """)
    form = ui.get_page(NotePage)
    form.fill("note", "请复核")
    form.click("save")
    form.expect_text("result", "已保存")
```

若定位规则单独存放，把类属性改为 `locators = "note"`，将以下内容保存到 `locators/note.yaml`。两种声明都由 [BasePage.find()](core/base_page.py) 在当前文档中解析。

```yaml
note: {label: 备注}
save: {role: button, name: 保存}
result: {role: status}
```

- `form.click("save")` 按键查定位表。临时使用 CSS 可以写 `form.click(form.root.locator("button"))`。在定位表内也可直接写 `save: "button"`。
- 还支持 `{text: 完成}`、`{placeholder: 姓名}` 和 `{test_id: submit}`。角色的可选名称、文本、标签和占位符均按精确值匹配。
- `form.find("save")` 返回 Locator。单元素操作匹配多个控件时会报错。只有明确需要第一个可见匹配项时才用 `form.visible("save")`。
- 传入原生 Locator 时，`resolve()` 会核对窗口。相同窗口内不同 iframe 的 Locator 通过同一窗口检查，因此在 iframe 中请从该对象的 `root` 定位。类属性仅保存规则，避免复用绑定到具体窗口的 Locator。

### 创建用户与选定窗口

[DriverManager](core/driver.py) 在一次尝试内按用户别名管理会话。每个 `Driver` 持有独立的 BrowserContext 和一组命名窗口。同一用户的窗口共享 Context，同源下可共享 Cookie 和本地存储。用户别名在管理器内唯一，窗口别名在该用户内唯一。别名用 1 至 64 个文字、数字、下划线或连字符。

`reviewer = BasePage(drivers.new("B"))` 创建用户 B 并绑定其 `main`。已有 B 时可用 `drivers["B"]` 获取对应 Driver。创建时可用 `locale="en-US"` 或 `viewport={"width": 990, "height": 670}` 单独覆盖该用户的 Context 选项。

**先区分两个引用。** `driver.page` 随 Driver 当前选择变化。构造 `form = NotePage(driver)` 时，`form.page` 固定为当时选中的 Page。之后即使切换标签页，`form.fill(...)` 仍在原窗口执行。

| 需求 | 用法 | 实际目标 |
| --- | --- | --- |
| 在原窗口换用一组定位规则 | `form.get_page(NotePage)` | 原对象绑定的窗口 |
| 操作本用户已有的详情页 | `form.get_page(NotePage, window="detail")` | 本用户的 `detail` |
| 取 B 此刻选中的窗口 | `form.get_page(NotePage, driver="B")` | 调用这一刻的 B 当前窗口 |
| 明确指定用户和窗口 | `form.get_page(NotePage, driver="B", window="detail")` | B 的 `detail` |
| 沿用当前页面类型 | `form.on_window("detail")` 或 `form.on_driver("B", window="detail")` | 选定窗口的同类型新对象 |

`get_page()` 接受 `BasePage` 或其子类，返回从目标窗口主文档开始的新对象。它不会新开标签、导航或改变双方的窗口选择。别名缺失会抛出 `KeyError`。独立创建且未注册到管理器的原生 Page 只能用无别名形式。窗口关闭后，即使重新使用同一别名也要重新绑定对象。

| 窗口操作 | 用法与边界 |
| --- | --- |
| 列出或查找 | `driver.windows` 返回别名到 Page 的字典副本。用 `driver.current_name`、`driver.window("main")`、`driver.name_of(page)` 查当前别名、指定 Page 或其别名 |
| 建立新标签 | `driver.new_tab("detail")` 返回 Page 并默认选中。传 `activate=False` 可保留原有选择 |
| 切到前台 | `driver.switch_to("detail")` 返回 Page。用 `other = form.switch_window("detail")` 可直接得到同类型页面对象 |
| 按顺序或特征切换 | `driver.switch_by_index(-1)` 选择列表末项。用 `driver.switch_match(title="订单")` 或 `driver.switch_match(url=address)` 时按精确值唯一匹配，两项同时传入须同时满足 |
| 临时切换 | `with driver.use_window("detail") as tab:` 块内操作返回的 Page。退出时若原窗口仍打开，就算发生异常也会恢复 |
| 关闭 | `form.close_window()` 关闭绑定窗口，`driver.close_window()` 关闭当前选中窗口。用 `driver.close_others("main")` 仅留主窗，`drivers.close("B")` 关闭 B 的整个会话 |

在获授权的测试环境中，`drivers.new("copy", storage_state=driver.storage_state())` 可用当前快照初始化另一个用户，之后双方状态独立。`driver.clear_cookies()` 只清理该会话的 Cookie。百度真实入口始终忽略传入的登录态。勿将状态内容放进日志、测试参数或 Git。

### 区分新窗口、对话框与 iframe

**点击后新开标签页。** 一次点击即可触发时，使用 `child = form.open_popup(link, "invoice")`，默认等待 10 秒。需要指定来源并保持 Driver 原有选择时，先监听，再触发。以下片段假定 `form` 所属页面已有“查看发票”链接。

```python
with form.driver.expect_popup("invoice", source=form.page, activate=False) as event:
    form.click(form.root.get_by_role("link", name="查看发票"))
invoice = BasePage(event.value)
invoice.wait_load()
```

**页面阻塞，等待确认。** 用 [handle_dialog()](core/events.py) 包住触发动作。支持 `alert`、`confirm`、`prompt`、`beforeunload`，默认接受，等待 5 秒。返回弹窗原文。消息可传精确字符串或正则表达式。类型、消息不符或出现额外弹窗时会取消异常弹窗并抛出断言，退出时移除监听。

```python
def test_cancel(ui):
    ui.page.set_content("""<button onclick="window.ok=confirm('确认删除？')">删除</button>""")
    button = ui.page.get_by_role("button", name="删除")
    ui.handle_dialog(button, kind="confirm", message="确认删除？", accept=False)
    assert ui.page.evaluate("window.ok") is False
```

接受 `prompt` 时可加 `prompt_text="示例"`。测试取消离页时，可让按钮触发导航。直接把等待导航完成的 `page.reload` 作为回调，取消导航后可能导致回调超时。

**弹层属于页面 DOM。** 用 `modal = ui.wait_modal(ui.page.get_by_role("dialog"))` 取得容器，再调用 `ui.close_modal(modal, modal.get_by_role("button", name="关闭"))`。框架会等待弹层可见、点击指定按钮并等待隐藏，各步默认超时 5 秒。

**内容属于 iframe。** `editor = ui.in_frame(ui.root.locator("iframe"))` 返回同类型对象。用 `editor.fill(editor.root.locator("input"), "示例")` 操作内部控件。再次调用 `in_frame()` 可进入下一层，`editor.main_frame()` 直接返回主文档对象。原来的 `ui` 始终可用。

### 动作、断言和事件速查

下表省略调用方 `ui.`。`t` 代表定位键或本窗口的 Locator。许多方法支持原生操作参数，例如 `click(t, timeout=3000)`，单位为毫秒。验证异步变化时优先用 [expect 系列断言](core/element_actions.py)，直接读取的状态可能仍是旧值。

| 场景 | 常用调用 |
| --- | --- |
| 导航与读取 | `goto("orders/42")`、`back()`、`forward()`、`reload()`、`url()`、`title()` |
| 鼠标与滚动 | `click(t)`、`double_click(t)`、`right_click(t)`、`hover(t)`、`drag_to(t, dest)`、`scroll_into_view(t)`、`scroll_by(600, delta_x=0)` |
| 输入与键盘 | `fill(t, value)`、`clear(t)`、`type_text(t, text)` 逐字输入，`focus(t)`、`blur(t)`、`press(t, "Enter")` 作用于控件，`shortcut("ControlOrMeta+a")` 发送到页面 |
| 选择 | `check(t)`、`uncheck(t)`、`set_checked(t, True)`。下拉框用 `select_option(t, label="甲")`，也可按值、索引或多选值列表选择 |
| 读取 | `text(t)`、`all_texts(t)`、`value(t)`、`attribute(t, "name")`、`count(t)`、`is_visible(t)`、`is_enabled(t)`、`is_checked(t)` |
| 等待 | `wait_load()` 默认等到 `domcontentloaded`，另有 `wait_url(url)`、`wait_for(t, state="visible")`。元素还支持 `hidden`、`attached`、`detached` |
| 断言 | `expect_visible(t)`、`expect_hidden(t)`、`expect_count(t, 2)`、`expect_text(t, text)`、`expect_value(t, value)`、`expect_checked(t, False)`、`expect_enabled(t, False)`、`expect_title(title)`、`expect_url(url)` |
| 文件 | 已有文件输入框用 `upload(t, path)`，清空用 `upload(t, [])`。按钮触发文件选择器用 `choose_files(t, path)`，默认 10 秒。下载用 `download(t, destination=path)`，默认等待事件 30 秒，返回 Download |
| 接口响应 | `response = ui.wait_response(t, "**/api/orders")` 默认等待 10 秒。可传正则或接收 Response 的判断函数，随后自行断言 `response.ok` 或响应数据 |
| 主动截图 | `screenshot("result.png", full_page=True)` 保存并返回 PNG 字节。默认只截视口，超时 5 秒 |

`handle_dialog`、`choose_files`、`download` 和 `wait_response` 都会先注册监听，再点击目标。也可以传入无参函数作为触发动作，例如 `ui.wait_response(lambda: ui.press(field, "Enter"), "**/search")`。

### 在日志中核对操作归属

同一尝试的受管窗口共用 [ActionLog](core/action_log.py)。动作按开始顺序编号，终端则在动作结束时输出。检查嵌套操作时按 `seq` 阅读，结合 `driver`、`window`、`owner` 和 `target` 确认目标。iframe 操作的 `owner` 带有 `/iframe` 后缀。

框架动作记录耗时、状态和异常类型，省略填写值及异常原文。直接调用原生 Playwright API 时，如需记录业务步骤，可在页面方法中使用 `with self.action("核对订单状态"):` 包裹操作。别名、定位键及自定义动作名均应使用可公开的描述。[截图遮盖](core/evidence.py) 覆盖各文档中的 textarea 和大部分 input，页面回显与 Trace 仍需单独核查。

完整可运行示例见[窗口与会话](tests/offline/test_driver_manager.py)、[元素操作](tests/offline/test_element_actions.py)和[浏览器事件](tests/offline/test_events.py)。

## 7 编写业务用例

### 从一条可运行的测试开始

把下面的完整用例放在 `tests/offline/test_publish.py`。测试只依赖注入的 `ui` 和 `report`，不需要创建浏览器或编写清理代码。

```python
def test_publish(ui, report):
    ui.page.set_content("""
        <button onclick="this.textContent='已发布'">发布</button>
    """)
    ui.click(ui.page.get_by_role("button", name="发布", exact=True))
    ui.expect_text(ui.page.get_by_role("button"), "已发布")
    report.result(status="published", message="公告已发布")
```

```powershell
python -m pytest tests/offline/test_publish.py --no-email -q
```

打开 `reports/index.html`，展开 `test_publish`。你可以在动作表中看到点击和文本断言，在业务提示中看到 `published · 公告已发布`。这里先断言再记录成功，断言失败就不会把成功文字写入报告。

当用例需要保留失败原因时，可以先取得业务返回值，调用 `report.result(status=..., message=...)` 记录脱敏结论，再断言或调用 `pytest.fail()`。`status`、`message` 和可选的 `title` 都要求非空字符串。`title` 用作 Allure 文本附件标题，默认是“业务结果”。同一次尝试调用多次时，日志和附件逐次产生，汇总保留最后一组状态与提示。

### 按变化范围选择维护位置

| 需求 | 推荐改动 | 对照现成实现 |
| --- | --- | --- |
| 只多一组输入和预期 | 追加一行 YAML，给出稳定的 ID | [备注数据](test_data/notes.yaml) |
| 一个页面增加几步操作 | 先在用例中调用现成的 `ui` 或页面对象 | [订单审批](tests/offline/test_environment.py) |
| 多处重复同一个选择器 | 在 Page 类声明 `locators`，控件多时可单独放进 `locators/` | [首页](business/baidu/home.py) 和[定位表](locators/baidu_home.yaml) |
| 一个动作需要识别多种 UI 状态 | 页面或局部组件负责识别、操作、返回事实 | [表单组件](business/baidu/login_panel.py) |
| 不同用例共同使用一组业务步骤 | 在 `business/<业务名>/` 中写共享函数，由每条用例决定预期 | [共享登录函数](business/baidu/login.py) |
| 需要强约束的输入和结果 | 用业务模型包装 `load_dataset()` 的结果，补充本业务的校验 | [场景模型](business/baidu/models.py) |
| 测试前准备授权状态或业务数据 | 在对应测试目录用函数级夹具准备并在 `yield` 后清理，数据按用户和 worker 隔离 | [离线站点夹具](tests/offline/conftest.py) |
| 全项目变更等待、日志或报告样式 | 修改对应的通用模块并运行关联测试 | [动作](core/element_actions.py) · [日志](core/action_log.py) · [报告模板](report/report.html) |

接入自己的系统时，先给它配置一个测试环境，将本地 `set_content()` 换成 `ui.goto("相对路径")`。需要真实网络的用例建议放在默认收集目录 `tests/` 之外，例如项目根目录下的 `integration/`，按路径显式运行。仅移到 `tests/integration/` 仍可能被普通 `python -m pytest` 收集。仓库的 `live` 标记专用于百度单条演示，带有专门的环境和执行限制。

## 8 报告与排障

### 从失败记录追到动作

测试执行结束后先看 `reports/index.html`。首页显示本轮生效参数，失败和重试通过的测试默认展开。打开某次尝试，依次核对失败阶段、业务提示、用户与窗口、动作目标，最后再看截图。动作表里的异常类型帮助定位操作，完整堆栈还要查看终端或 Allure。

| 文件或目录 | 内容 | 怎样使用 |
| --- | --- | --- |
| `reports/index.html` | [模板](report/report.html) 与[渲染器](report/render.py)生成的中文汇总 | 双击打开。连同证据目录一起归档，单独移动 HTML 会使本地链接失效 |
| `reports/summary.json` | 生效参数、最终计数、用例和每次尝试的详情 | CI 统计使用 `counts`，复盘单次执行使用 `cases[].attempts[]` |
| `reports/logs/*.jsonl` | 使用受管会话的每次尝试各有动作流水 | 在对应尝试查看 `action_log`，每行是一条带 `case`、`worker`、`attempt` 的 JSON |
| `reports/screenshots/*.png` | 准备或执行失败时，对可用会话的各个打开窗口尝试截图 | 按 `screenshots[].driver`、`window` 和 `path` 找到相关页面 |
| `reports/traces/*.zip` | 开启离线 Trace 后，在受支持的失败阶段保留的上下文轨迹 | 具体文件名见终端。用 `python -m playwright show-trace 路径` 查看 |
| `reports/allure-results/` | Allure 原始 JSON、步骤和附件 | 已安装 Allure CLI 时可执行 `allure serve reports/allure-results`。项目本地 HTML 可直接打开 |

[结果收集器](hooks/results.py) 以 `nodeid` 为一条最终用例，`attempts` 按执行先后排列。以[延迟保存](examples/retry_demo.py)为例，下面只摘录定位问题所需的字段。

```json
{
  "nodeid": "examples/retry_demo.py::test_delayed_save",
  "status": "flaky",
  "attempts": [
    {
      "number": 1,
      "status": "failed",
      "phases": {"setup": "passed", "call": "rerun", "teardown": "passed"},
      "failures": {"call": "timeout"},
      "retried": true
    },
    {
      "number": 2,
      "status": "passed",
      "phases": {"setup": "passed", "call": "passed", "teardown": "passed"}
    }
  ]
}
```

- **阶段和尝试。** 阶段结果出现 `failed` 或 `rerun` 时，本次尝试记为失败。清理成功不能覆盖执行失败，清理失败也会使该次失败。存在跳过且没有失败时记为 `skipped`。
- **尝试和用例。** 最后一次通过且之前有失败时，整条用例记为 `flaky`。`retried` 出现在带失败分类的尝试中，表示是否实际产生了下一次尝试。
- **业务结果和断言。** `business_status` 与 `business_message` 是用例主动写入的业务信息。未调用 `report.result()` 的用例可能只有阶段和动作。读取外部报表时以 `cases[].status` 统计最终结论。
- **字段兼容。** [格式转换](report/compat.py) 可以读取 `login_status`、`login_message` 及单张 `screenshot`。真实登录报告同时保留登录字段。多窗口分析使用 `screenshots` 列表，单张路径只是首张图的别名，不能重复计数。

### 常见现象和处理办法

| 现象 | 核对顺序 |
| --- | --- |
| 在 IDE 点击真实用例，显示未选中 | 核对运行器是否为 Pytest 以及 `live` 筛选条件。希望验证本地场景时直接运行 `tests/offline/test_login_flow.py` |
| 改了配置但窗口或环境没变 | 先看 `runtime`，再核对启动入口、`--ui-config`、显式命令行和 `demo` 显示参数。检查是否用了另一套虚拟环境 |
| 浏览器无法启动 | 用执行测试的同一个 Python 安装匹配的引擎，检查本机品牌浏览器和 `UI_BROWSER_PATH`。无桌面环境使用 `--headless` |
| 找不到定位键或 Locator 来自其他窗口 | 对照页面类 `locators`，核对当前对象的 `driver.name`、`window_name` 和 `root`，在目标页面重新取得 Locator |
| 命令设了重跑但没有再执行 | 看 `failures` 的类别和阶段，再查 `runtime.retry`、标记、命令行过滤及是否在真实演示模式。仅增大总次数不会开放被禁用的类别 |
| 报告失败却没有截图 | 纯单元测试、初始化过早失败、窗口已关闭或仅清理阶段失败时可能无图。查看日志里的截图告警和阶段结果 |
| 只有重试通过，邮箱没有报告 | `on_failure` 只看最终失败数。再查 `--no-email`、启用开关、有效结果数、凭据变量和主进程警告 |
| 多次运行后截图数量对不上 | 汇总文件每轮覆盖，默认 Allure 结果由主进程清理。日志、截图、Trace 可能跨轮保留，以本轮汇总引用和终端记录为准 |

不同的 Pytest 命令若在同一工作目录同时运行，会使用同一套汇总文件。批量并发优先在一次命令中使用 `-n`，多轮独立任务分别使用不同工作目录。分享报告前检查业务消息、页面回显、原生异常和 Trace，避免带出凭据或私人数据。

### 持续集成与提交前验证

[离线工作流](.github/workflows/offline.yml) 在拉取请求或手动触发时使用 Ubuntu、Python 3.12 和 Chromium。复现其主要步骤可在 Linux 环境中执行以下命令。工作流采用仓库默认关闭的邮件策略，本机可加 `--no-email`。

```bash
python -m pip install -r requirements.txt
python -m playwright install --with-deps chromium
python -m pytest tests/unit tests/offline -n 2 --no-email
```

CI 即使在测试失败时也会尝试上传 `reports/`，制品名为 `offline-reports`，保留 7 天。默认 CI 不运行真实入口，也不包含主动注入故障的 `examples/retry_demo.py`。修改重跑策略或汇总逻辑后，另跑一次[三组 YAML 演示联跑](#三组-yaml-演示联跑)，核对重试通过、失败取证和最终计数。
