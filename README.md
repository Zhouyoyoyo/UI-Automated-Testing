# Playwright UI 自动化测试 · 登录示例

用一套登录页演示五件事。怎样判断登录结果，怎样让两个用户各开两个窗口，怎样切换环境，怎样给同一条测试换数据，以及怎样只重跑允许恢复的故障。

**[打开五组登录 Demo 调用手册](guide.html)**。在 GitHub 文件页点击下载按钮，把文件保存到本地，用 Edge 或 Chrome 打开即可离线阅读。也可以直接双击仓库根目录的 `guide.html`。手册内按 `Ctrl + K` 可搜索函数名或中文注释，点击函数事件可跳到采样版本的定义行。

日常改动从 `testcase/baidu/` 开始。用例写要验证的行为，页面写如何操作和校验，重复流程交给 Flow，测试数据单独维护。公共能力在 Core，执行产物在 `reports/`。

[快速运行](#快速运行) · [项目代码树](#项目代码树) · [写第一条用例](#写第一条用例) · [五组登录示例](#五组登录示例) · [页面操作和校验](#页面操作和校验) · [数据读取](#数据读取) · [运行配置](#运行配置) · [从执行到报告](#从执行到报告) · [查看结果和排障](#查看结果和排障)

## 快速运行

使用 Python 3.11 或更高版本。下面的命令都从项目根目录执行。Windows 已安装 Python 时，可以先在 PowerShell 运行离线套件。

```powershell
.\run_demo.cmd offline
```

脚本准备 `.venv`、安装依赖、按需安装浏览器，再启动 Pytest。首次安装需要能下载依赖。测试使用本地模拟的登录页，默认禁用邮件。若有自己的 `config.local.yaml`，启动器也会读取它。

**注意启动方式。** Windows 双击 `run_demo.cmd` 或无参数启动会进入一次真实百度演示，可能提交一次随机生成的虚构表单，可能遇到安全验证。离线演示请带 `offline`。普通 Pytest 和 CI 默认只运行离线用例。

在已有虚拟环境中可直接运行一条离线登录测试。

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m pytest "testcase/baidu/test_login.py::test_login_fields[login-wrong-password]" --browser chromium --no-email -q
```

打开 `reports/index.html`，展开该用例，再展开动作日志。应看到业务结果为拒绝，提示为“账号或密码错误”，用例为通过。这个用例验证页面能否正确拒绝错误密码。IDE 中选择相同解释器和 Pytest 运行器，工作目录选项目根，点击测试函数左侧运行即可。只运行 Python 文件不会触发 Pytest 夹具。

## 项目代码树

仓库文档只有本页和交互手册。两份 `.html.tmpl` 是程序运行时读取的模板，生成的 `reports/index.html` 仅保留在本地或 CI 归档中。日常写用例从 Page、Flow、TestCase、TestData 四个目录入手。`tests/` 存放框架回归和模拟站点。

### 启动与配置

- [`README.md`](README.md)  快速上手、配置、扩展和排障入口。
- [`guide.html`](guide.html)  交互手册，含项目代码树、带注释的源码、五组调用轨迹与报告样本。
- [`run_demo.cmd`](run_demo.cmd)  Windows 启动器，准备虚拟环境并透传退出码。
- [`run_demo.py`](run_demo.py)  选择浏览器、组装 Pytest 命令、按配置打开报告。
- [`requirements.txt`](requirements.txt)  固定浏览器驱动库、测试插件和数据读取依赖版本。
- [`pyproject.toml`](pyproject.toml)  定义收集范围、标记、日志、Allure 输出与 Ruff 规则。
- [`conftest.py`](conftest.py)  注册四个插件，解析参数并隔离真实与离线用例。
- [`config.yaml`](config.yaml)  维护环境、浏览器、超时、并发、重跑和邮件默认值。
- [`retry.yaml`](retry.yaml)  离线故障演练的覆盖配置，单独开启分类重跑。
- [`.gitignore`](.gitignore)  排除虚拟环境、登录态、本地覆盖配置和运行产物。
- [`.gitattributes`](.gitattributes)  统一文本换行，Windows 脚本检出为 CRLF。
- [`.github/`](.github/)  GitHub 项目自动化配置。
  - [`workflows/`](.github/workflows/)  按事件触发的检查任务。
    - [`offline.yml`](.github/workflows/offline.yml)  并发跑离线套件，单验重跑次数，分别归档报告。

### 页面、流程和用例

- [`page/`](page/)  每个页面对象封装该页的操作、读取与业务校验。
  - [`baidu/`](page/baidu/)  首页和登录面板的 Python 类与同名定位表。
    - [`home_page.py`](page/baidu/home_page.py)  打开首页、进入登录、核对环境与登录状态。
    - [`home_page.yaml`](page/baidu/home_page.yaml)  维护登录入口、备用链接和用户菜单的定位。
    - [`login_page.py`](page/baidu/login_page.py)  切换登录方式、填表、处理协议和验证提示。
    - [`login_page.yaml`](page/baidu/login_page.yaml)  维护表单、协议、提交、错误及安全验证的定位。
- [`flow/`](flow/)  组合需要多处复用的页面步骤。
  - [`baidu/`](flow/baidu/)  百度登录的公共流程。
    - [`login_flow.py`](flow/baidu/login_flow.py)  解析入口数据，提供打开表单和完整登录两种流程。
- [`testcase/`](testcase/)  可从 IDE 或命令行单独选择的业务测试。
  - [`baidu/`](testcase/baidu/)  五组演示的执行入口。
    - [`test_login.py`](testcase/baidu/test_login.py)  真实入口、离线环境检查与五行表单测试。
    - [`test_windows.py`](testcase/baidu/test_windows.py)  验证四窗口路由、登录态隔离和过期对象保护。
    - [`retry_demo.py`](testcase/baidu/retry_demo.py)  主动制造超时和连接中断，需显式指定执行。

### 测试数据与公共能力

- [`testdata/`](testdata/)  仅存用例输入、预期和稳定标识。
  - [`baidu/`](testdata/baidu/)  与百度用例对应的数据文件。
    - [`entry.yaml`](testdata/baidu/entry.yaml)  固定入口、账号前缀和随机密码长度。
    - [`login.yaml`](testdata/baidu/login.yaml)  每行一组虚构凭据、协议选择与预期提示。
    - [`windows.yaml`](testdata/baidu/windows.yaml)  四个窗口的输入、跨窗写入和保护检查用值。
- [`core/`](core/)  跨页面复用的框架能力与项目工具。
  - [`__init__.py`](core/__init__.py)  将公共框架标记为独立 Python 包。
  - [`base_page.py`](core/base_page.py)  页面统一继承入口，绑定窗口、解析定位并记录操作。
  - [`element_actions.py`](core/element_actions.py)  实现元素交互、等待、取值和带诊断的断言。
  - [`events.py`](core/events.py)  处理弹窗、文件选择、下载与响应事件。
  - [`driver_manager.py`](core/driver_manager.py)  按用户管理 Context，按窗口别名管理 Page。
  - [`logger.py`](core/logger.py)  记录动作、脱敏比对值、导出 JSONL 与遮罩截图。
  - [`config.py`](core/config.py)  校验配置、合并环境、解析浏览器并缓存定位表。
  - [`file_reader.py`](core/file_reader.py)  统一读取 YAML、JSON、CSV 和 Excel 文件。
  - [`data.py`](core/data.py)  校验数据路径、行结构、唯一 ID 和启用开关。
  - [`data_utils.py`](core/data_utils.py)  生成虚构邮箱、随机密码、数字串和普通字符串。
  - [`hooks/`](core/hooks/)  Core 中按职责注册的 Pytest 插件。
    - [`__init__.py`](core/hooks/__init__.py)  标识插件包并说明功能范围。
    - [`browser.py`](core/hooks/browser.py)  提供浏览器和会话夹具，保存失败现场及动作日志。
    - [`cases.py`](core/hooks/cases.py)  从用例路径推导数据文件，按 ID 收集并隔离每行数据。
    - [`retry.py`](core/hooks/retry.py)  识别失败类型并限制各类故障的重跑次数。
    - [`results.py`](core/hooks/results.py)  接收业务结果，归并阶段与尝试，触发输出和投递。
  - [`report/`](core/report/)  Core 中的报告呈现与发送模块。
    - [`__init__.py`](core/report/__init__.py)  标识报告包，说明展示和投递职责。
    - [`render.py`](core/report/render.py)  将汇总数据渲染为本地或邮件版 HTML。
    - [`report.html.tmpl`](core/report/report.html.tmpl)  定义统计卡片、用例明细与动作表样式。
    - [`mail.py`](core/report/mail.py)  校验地址、去重收件人并按策略发送附件。

### 离线页面与框架回归

- [`tests/`](tests/)  框架回归和可控的离线测试环境。
  - [`__init__.py`](tests/__init__.py)  保证导入项目自己的测试包。
  - [`support/`](tests/support/)  多组登录示例共用的本地测试站点。
    - [`login_stub.py`](tests/support/login_stub.py)  在 Context 拦截请求，返回模拟页面或注入故障。
    - [`login.html.tmpl`](tests/support/login.html.tmpl)  模拟异步登录结果、字段校验与同源登录状态。
  - [`offline/`](tests/offline/)  使用真实浏览器和本地内容验证框架行为。
    - [`test_login_flow.py`](tests/offline/test_login_flow.py)  回放弹层、跳转、嵌套表单及验证中止等分支。
    - [`test_driver_manager.py`](tests/offline/test_driver_manager.py)  检查会话、窗口生命周期和显式绑定。
    - [`test_element_actions.py`](tests/offline/test_element_actions.py)  检查操作、自动等待、断言与日志脱敏。
    - [`test_events.py`](tests/offline/test_events.py)  检查弹窗、上传下载、响应与事件清理。
  - [`unit/`](tests/unit/)  验证工具函数、配置和插件协作。
    - [`test_architecture.py`](tests/unit/test_architecture.py)  防止数据混入代码或公共层反向依赖业务层。
    - [`test_case_loader.py`](tests/unit/test_case_loader.py)  检查文件格式、路径、ID、禁用行与参数隔离。
    - [`test_data_utils.py`](tests/unit/test_data_utils.py)  检查随机数据格式、前导零和无效输入。
    - [`test_environments.py`](tests/unit/test_environments.py)  检查环境覆盖、变量隔离与地址合法性。
    - [`test_login_case.py`](tests/unit/test_login_case.py)  检查登录输入、站点范围、脱敏与结果模型。
    - [`test_mail.py`](tests/unit/test_mail.py)  用替身验证邮件策略、附件和异常处理。
    - [`test_results.py`](tests/unit/test_results.py)  校验多次尝试、证据路径、HTML 转义和比对值。
    - [`test_retry.py`](tests/unit/test_retry.py)  检查异常到重跑类别的映射。
    - [`test_runtime_config.py`](tests/unit/test_runtime_config.py)  检查启动参数、覆盖顺序及错误拦截。
    - [`test_runtime_integration.py`](tests/unit/test_runtime_integration.py)  在临时项目验证并发、重跑、报告与单次投递。

## 写第一条用例

| 需要改什么 | 先打开哪里 | 维护边界 |
| --- | --- | --- |
| 页面提示预期变化 | `testdata/baidu/login.yaml` | 改对应行的 `error`，保留原 ID |
| 提示元素换了定位 | `page/baidu/login_page.yaml` | 改 `error` 的定位规则 |
| 同一提示改为部分匹配 | `LoginPage.expect_error` | 改用 `self.expect_contains_text(...)`，调用方不动 |
| 多个用例需要相同的前置步骤 | `LoginFlow.open_form` | 只组合页面方法，无需每个用例建一个流程 |
| 新增一项行为验证 | `testcase/baidu/test_login.py` | 从现有 Page 或 Flow 取对象，选择要验证的行为 |
| 全部页面需要新断言或文件格式 | `core/` | 元素通用能力与非页面工具分别维护 |

### 从一条断言读懂代码注释

在手册里搜索 `def test_login_fields`，顺着错误分支进入 `LoginPage.expect_error`，再看 `ElementActions._assertion` 和 `record_comparison`。各层的函数说明会告诉你输入从哪里来、返回值交给谁、失败如何上报。关键分支旁的注释说明自动等待、诊断快照和脱敏为什么分开处理。

### 给已有表单增加一条检查

假设要检查打开登录面板时控件就绪且协议没有被预先勾选。在 `testcase/baidu/test_login.py` 末尾加这个函数，所需导入已经存在。

```python
def test_login_form_initial_state(page):
    mount(page)
    panel = LoginFlow(HomePage(page)).open_form()
    panel.expect_ready()
```

`mount(page)` 在导航前安装本地拦截。`open_form()` 从首页进入账号登录，返回绑定当前窗口和所在文档的 `LoginPage`。`expect_ready()` 检查两个输入框可见和协议未选。用例里无需写 CSS、等待、日志或截图逻辑。只涉及一页的简单用例可直接调用页面方法。

### 让页面负责具体验证

下面是登录面板的校验方法。`visible("error")` 从本页定位表取第一个可见提示，`BasePage` 继承的 `expect_text` 自动等待文本符合预期，并统一记录比对值。

```python
def expect_error(self, expected: str) -> None:
    self.expect_text(self.visible("error"), expected)
```

用例调用 `panel.expect_error(case["error"])`。提示不匹配时，断言保留失败状态并进入取证流程。业务结果由测试函数判定。若登录被拒绝是该数据行的预期，就要同时核对提示和未登录状态。

### 只增加一行输入

将下面的数据追加到 `testdata/baidu/login.yaml`，就能覆盖只输入空格的账号。无需修改测试函数。模拟表单会去除账号两端空格，故预期提示为“请输入账号”。

```yaml
- id: login-blank-username
  username: "   "
  password: demo-only-ok
  agree: true
  error: 请输入账号
  enabled: true
```

追加后选中 `test_login_fields[login-blank-username]` 即可单独跑这一行。示例函数和数据行供练习，不计入默认套件。

## 五组登录示例

### A　百度登录与结果判定

```powershell
python -m pytest tests/offline/test_login_flow.py --no-email -q
```

这条命令通过本地响应验证登录流程。入口测试 `testcase/baidu/test_login.py::test_baidu_login` 带 `live` 标记，普通收集会排除它。要检查真实模式的选择范围，可以使用 `python -m pytest --live --collect-only --no-email -q`。该命令仅收集，不提交表单。

1. `LoginCase.load()` 读取 `entry.yaml`，从 `browser.result_timeout_ms` 取得等待上限。`generate()` 生成保留域名的虚构邮箱和一次性随机密码。
2. `LoginFlow.login()` 用六个 Allure 步骤串起打开首页、进入用户名登录、输入、核对协议、提交、观察结果。`HomePage.open_login()` 找右上角入口，再由 `LoginPage.open_password_mode()` 检查弹层、跳转页面或 iframe。
3. 页面遇到安全验证会停止自动操作。协议已选则保持，未选则勾选并确认，不可操作时中止。没有显示选项时记录 `absent`。不会选择“记住登录”。
4. 提交后只观察。安全验证、非空拒绝信息和登录成功有不同返回值。只有密码框和登录入口消失、站点范围正确且用户菜单可见才算成功。未等到明确结果返回 `timeout`，操作错误可返回 `page_error`。
5. 测试调用 `report.result()` 记录状态、脱敏提示与协议情况。只有 `success` 通过，其余结果触发 `pytest.fail`。因此入口报告的失败分类可为 `business`，具体原因要看业务状态和提示。真实模式强制单次串行、空白登录态、关闭 Trace，独立于离线环境。

### B　双用户四窗口

```powershell
python -m pytest testcase/baidu/test_windows.py --no-email -q
```

`four_windows` 创建两个独立的 BrowserContext，A 的别名为 `default`，B 的别名为 `B`。每人各有 `main` 和 `second`。同一用户下的窗口共享同源登录状态，表单 DOM 各自独立。不同用户的 Context 默认隔离。

下面的代码使用 `four_windows` 和 `inputs` 夹具。即使先把 A 选到第二个窗口、把 B 选到主窗口，最后两次填写仍应归属 `B/second` 和 `default/main`。

```python
def test_explicit_target(four_windows, inputs):
    a_main, _, b_main, b_second = four_windows
    a_main.driver.switch_to("second")
    b_main.driver.switch_to("main")
    target = a_main.get_page(LoginPage, driver="B", window="second")
    target.fill_username(inputs["from_a"])
    a_main.fill_username(inputs["back_to_a"])
    b_second.expect_username(inputs["from_a"])
    a_main.expect_username(inputs["back_to_a"])
```

| 调用 | 获得的对象 |
| --- | --- |
| `a_main.get_page(HomePage)` | A 原窗口主文档上的首页对象 |
| `a_main.get_page(LoginPage, window="second")` | A 第二个窗口的登录对象 |
| `a_main.get_page(HomePage, driver="B")` | B 当前选中窗口的首页对象 |
| `a_main.get_page(LoginPage, driver="B", window="second")` | B 第二个窗口的登录对象，不改变任一用户的选择 |

`get_page` 不创建标签、不导航。弹层位于 iframe 时，还需在目标窗口通过对应页面方法选择文档。`Driver.switch_to` 改变后续取用的窗口，既有对象保持绑定。另两条用例分别检查 B 登录后只有 B 的另一个窗口共享状态，以及传入异窗 Locator、复用已关闭窗口的对象均会被拒绝。同名新窗口必须重新绑定。

### C　多环境登录入口

```powershell
python -m pytest testcase/baidu/test_login.py::test_login_environment --env uat --no-email -q
```

`env` 夹具给出名称、基址和变量。Context 使用该基址，`HomePage.open_environment()` 导航到相对路径 `login`。本地模拟站点拦截目标地址并提供该环境的标题。页面核对地址、标题，进入表单并验证初始状态，最后确认提交次数为零。这项检查验证环境配置如何传到浏览器，不能据此判断外部环境可达。

### D　登录表单参数化

```powershell
python -m pytest testcase/baidu/test_login.py::test_login_fields --no-email -q
```

`@pytest.mark.cases` 把 `login.yaml` 的五行数据展开为五个独立测试。每行只对本地表单提交一次。模拟页面自己判断输入，用例读取独立的预期值核对结果和协议状态。

| 行 ID | 预期 |
| --- | --- |
| `login-success` | 入口消失，用户菜单出现 |
| `login-wrong-password` | 账号或密码错误 |
| `login-empty-username` | 请输入账号 |
| `login-empty-password` | 请输入密码 |
| `login-unchecked` | 请勾选协议 |

### E　登录入口失败分类重跑

```powershell
python -m pytest testcase/baidu/retry_demo.py --ui-config=retry.yaml --no-email -q
```

`retry_demo.py` 需按文件名显式选中。超时场景首次隐藏登录入口，让点击真实超时，第二次恢复。网络场景前两次中断连接，第三次恢复。恢复后仅检查表单，不填写或提交。未加载覆盖配置且没有额外重跑额度时，注入的故障会使测试失败。

下面的命令联跑 C、D、E。预期最终汇总 8 条，其中 6 条直接通过，2 条重试通过。三次故障保留在尝试明细中。

```powershell
python -m pytest testcase/baidu/test_login.py testcase/baidu/retry_demo.py --env uat --ui-config=retry.yaml -n 2 --no-email -q
```

## 页面操作和校验

业务页面只继承 `BasePage`。`ElementActions` 与 `PageEvents` 在内部组织方法。新页面照现有类声明 `locators = Path(__file__).with_suffix(".yaml")` 即可获得全部能力。定位键支持 CSS 等字符串，也可配置 `role` 与 `name`、`text`、`placeholder`、`label` 或 `test_id`。`find` 在当前文档构造定位器，`visible` 取第一个可见匹配。传入原生 Locator 时会检查所属窗口。

| 场景 | 常用入口 |
| --- | --- |
| 导航与等待 | `goto`、`back`、`forward`、`reload`、`wait_url`、`wait_load`、`wait_for` |
| 按钮与输入 | `click`、`double_click`、`right_click`、`fill`、`clear`、`type_text`、`press`、`shortcut`、`focus`、`blur` |
| 选择与鼠标 | `set_checked`、`check`、`uncheck`、`select_option`、`hover`、`drag_to`、`scroll_into_view`、`scroll_by` |
| 读取与即时判断 | `text`、`all_texts`、`value`、`attribute`、`count`、`title`、`url`、`is_visible`、`is_exists`、`is_checked`、`is_enabled`、`is_editable` |
| 文本及属性校验 | `expect_text`、`expect_contains_text`、`expect_text_regex`、`expect_value`、`expect_attribute` |
| 状态校验 | `expect_visible`、`expect_hidden`、`expect_exists`、`expect_not_exists`、`expect_count`、`expect_checked`、`expect_enabled`、`expect_disabled`、`expect_editable` |
| 页面校验和脚本 | `expect_title`、`expect_url`、`execute_js`、`screenshot` |
| 窗口和文档 | `get_page`、`on_driver`、`on_window`、`switch_window`、`open_popup`、`close_window`、`in_frame`、`main_frame` |
| 事件与文件 | `handle_dialog`、`wait_modal`、`close_modal`、`upload`、`choose_files`、`download`、`wait_response` |

- 优先用 `expect_*` 验证最终状态。Playwright 自动等待匹配，可单独传 `timeout`。`is_*` 适合分支选择。元素仍在 DOM 中但已隐藏时，`expect_hidden` 与 `expect_exists` 可以同时通过。
- 原生弹窗用 `handle_dialog(trigger, kind="confirm", accept=False)`，HTML 浮层用 `wait_modal` 和 `close_modal`，新标签用 `open_popup`。需要监听的操作把触发动作交给框架，避免点击后才开始等事件。
- `Driver` 提供 `new_tab`、`switch_by_index`、`switch_match`、`use_window`、`close_others` 和 `storage_state`。如需在授权环境复用状态，可给 `drivers.new` 显式传入内存快照。避免把状态或令牌写进日志和仓库。
- `self.action("核对协议选项", "agreement")` 可包住多步业务判断。原生调用若绕开封装，不会自动逐条记录。动作名称、定位键、窗口别名和 `report.result` 的提示均应使用可公开的信息。
- 每个动作记录序号、时间、会话、窗口、页面类、操作、目标、耗时、状态和异常类型。可公开的断言还展示 `expected` 与 `actual`。实际值是断言结束后的诊断快照，页面异步变化可能导致它与断言瞬间不同。
- 输入值、属性和 URL 的比对值一律隐藏。真实模式隐藏文本和标题比对值。离线私有文本应传 `sensitive=True`。截图会遮盖常见输入区及 `[data-sensitive]`。自动过滤不能识别所有隐私内容，Trace 可能含 DOM 和请求信息，分享前检查所有附件。

## 数据读取

`testcase/baidu/test_login.py` 上的 `@pytest.mark.cases` 默认寻找 `testdata/baidu/login.yaml`。子目录原样映射，去掉测试文件的 `test_` 前缀。显式传名时只写本目录的文件名，不传路径。

| 入口 | 适用范围 |
| --- | --- |
| `FileReader.read(path)` | 从后缀选择读取器，无需用例 ID。也能直接用 `read_yaml`、`read_json`、`read_csv`、`read_excel` |
| `load_dataset("entry", directory=..., expected=dict)` | 在文件读取之上校验数据路径、结构和标识，支持单个字典或字典列表 |
| `@pytest.mark.cases("login.json")` | 使用同目录的其他数据集，测试形参需含 `case` |
| `@pytest.mark.cases(name="login.xlsx", sheet_name="登录")` | 读取指定工作表。省略工作表名时取活动表 |
| `DataUtils` | 运行时生成 `random_email`、`random_password`、`random_number`、`random_string`，不负责页面操作 |

每行有唯一字符串 `id`，以字母或数字开头，最多 64 位，可含字母、数字、点、下划线和短横线。`enabled: false` 保留可见的跳过记录。收集只传行 ID，`case` 夹具每次返回独立深拷贝。账号、密码不能用作 ID。入口专用 `entry.yaml` 按 `LoginCase` 单独校验，不接受行开关或运行配置。

文本文件使用 UTF-8。YAML 和 JSON 拒绝重复键。CSV 和 Excel 的首行是唯一且非空的列名。CSV 保留字符串，只对框架开关 `enabled` 转换布尔值，业务字段如 `agree` 需显式转换。Excel 读取 `.xlsx`，公式只读已缓存结果，保留前导零的列请设为文本。给现有登录表单直接换数据时优先使用原生布尔值明确的 YAML 或 JSON。

## 运行配置

`config.yaml` 给出完整默认值。`config.local.yaml` 仅写个人差异，Git 已排除它。指定 `--ui-config=其他文件.yaml` 时该文件取代个人覆盖文件。命令行显式值优先，真实模式的安全限制始终生效。

```yaml
environment: uat
browser:
  name: chromium
  headed: false
execution:
  workers: 2
  reruns: 2
  reruns_delay_s: 0.5
  trace_on_failure: false
retry:
  timeout: 1
  network: inherit
  assertion: 0
  business: 0
  other: 0
```

| 配置组 | 默认行为与常用改法 |
| --- | --- |
| `environment` 与 `environments` | 默认 `test`，也支持 `dev`、`uat`。`--env dev` 临时选择。新增环境提供 `base_url` 和简单键值的 `variables` |
| `browser.name` | `auto` 在 Windows 优先检测 Edge，其余用 Chromium。`--browser` 可选 `chromium`、`firefox`、`webkit`、`msedge`、`chrome` |
| 浏览器显示 | `headed: false`、`slowmo_ms: 0`。临时用 `--headed --slowmo 350` 或 `--headless`。默认 `zh-CN`，视口 1440 × 920 |
| 等待时间 | `timeout_ms`、`navigation_timeout_ms`、`result_timeout_ms` 分别为 10000、20000、12000 毫秒，控制操作、导航、提交后观察 |
| `execution` | 默认串行、零重跑、零等待、关闭 Trace。`-n 2` 启用双进程，`-n auto` 自动选择，`-n 0` 串行。`--reruns 2 --reruns-delay 0.5` 允许额外两次，间隔半秒。`--ui-trace` 与 `--no-ui-trace` 控制离线失败追踪 |
| `demo` | Windows 真实启动默认显示浏览器并放慢 350 毫秒。`open_report` 默认开启，脚本退出码为 0 或 1 且存在报告时自动打开 |
| `retry` | `timeout` 和 `network` 默认继承总额度。`assertion`、`business`、`other` 默认禁止重跑 |

Playwright 管理的浏览器需安装对应引擎。Edge 和 Chrome 使用已安装的品牌浏览器。指定兼容的自定义引擎可执行文件时使用环境变量 `UI_BROWSER_PATH`。`browser.name` 与实际文件应匹配。

`retry` 按异常类型识别 Python 或 Playwright 超时、连接或 DNS 故障、断言、`pytest.fail` 和其他异常。总额度控制最多额外执行几次，分类额度只会收紧范围。多个阶段失败时任一阶段都能否决继续重跑。建议只对可恢复故障开放额度。

### 报告邮件

邮件默认关闭。需要时在本地覆盖文件或 CI 配置中填写自己的服务器和地址。示例地址均为占位符。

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
  sender: qa@example.invalid
  to: [team@example.invalid]
  cc: [lead@example.invalid]
  subject: 登录回归报告
```

`username_env` 和 `password_env` 只填环境变量名，值由系统或 CI 注入。`ssl` 直接加密，`starttls` 连接后升级。`on_failure` 只在有最终失败时触发，`always` 在有结果时触发。收件地址按顺序去重，收件人优先于抄送。主进程最多发一封，附件含独立 HTML 和 JSON，截图、独立日志文件及 Trace 留在执行端。`--no-email` 关闭本轮外发。

## 从执行到报告

```mermaid
flowchart TD
    Start["启动脚本或 IDE"] --> Config["合并配置并注册插件"]
    Config --> Select["收集测试并展开参数 ID"]
    Select --> Setup["准备浏览器、会话和窗口"]
    Setup --> Test["TestCase 调用 Flow 或 Page"]
    Test --> Action["BasePage 操作和校验"]
    Action --> Outcome{"本次结果"}
    Outcome -->|失败| Capture["分类并保存现场"]
    Outcome -->|通过| Cleanup["关闭会话并写动作日志"]
    Capture --> Cleanup
    Cleanup --> Retry{"允许重跑且有额度"}
    Retry -->|是| Setup
    Retry -->|否| Result["主进程按用例和尝试归并"]
    Result --> Output["写 JSON、HTML 并判断邮件策略"]
```

1. `pytest_cmdline_main` 在插件使用参数前确定环境、浏览器和执行策略。`pytest_configure` 由主进程清理默认 Allure 结果目录。`pytest_sessionstart` 只在主进程注册 `Results`，仅收集模式不写汇总。
2. `pytest_generate_tests` 处理参数标记，`pytest_collection_modifyitems` 按运行模式筛选。并发时各 worker 独立收集，主进程负责调度。
3. `browser` 按需在执行进程内启动浏览器。每次尝试的 `drivers` 都新建 `ActionLog` 和 `DriverManager`。`driver` 取默认用户，`page` 固定为主窗口，`ui` 是默认 `BasePage`。
4. TestCase 调用 Page 或 Flow。`BasePage.action` 确认窗口有效，`resolve` 校验目标归属。`ActionLog.action` 按开始顺序编号，结束时记录结果和耗时。嵌套动作时长重叠，不能简单相加。
5. 准备、调用、清理分别产生 `setup`、`call`、`teardown` 阶段报告。`pytest_runtest_makereport` 为失败分类，浏览器钩子在仍有会话的准备失败或调用失败时逐窗截图。`drivers` 清理完成后把 JSONL 附到 Allure 并上报动作。
6. 重跑插件负责重新执行。`pytest_runtest_setup` 清除旧尝试的证据，`Results.pytest_runtest_logreport` 依 `nodeid` 和尝试编号合并各阶段。只要此前失败、最后通过，就计为一次 `flaky`。历史尝试保留，最终计数不重复。
7. `pytest_sessionfinish` 先写本地汇总和报告，再判断是否发送邮件。Allure 插件在执行期间独立记录步骤、附件和每次尝试。

## 查看结果和排障

| 位置 | 如何使用 |
| --- | --- |
| `reports/index.html` | 展开失败或重试通过的用例，核对尝试序号、失败阶段、用户、窗口和比对值 |
| `reports/summary.json` | 查看 `runtime`、`counts`、`cases[].attempts`、失败分类、业务提示及证据路径 |
| `reports/logs/*.jsonl` | 每次受管会话测试的尝试有独立日志，用 `case`、`worker`、`attempt`、`seq` 对齐 |
| `reports/screenshots/` | 按尝试中的 `screenshots` 查找会话和窗口。单独的清理失败不保证有截图 |
| `reports/traces/` | 开启离线 Trace 后查控制台给出的 ZIP 路径，可用 `python -m playwright show-trace` 加文件路径打开 |
| `reports/allure-results/` | 安装 Allure CLI 后执行 `allure serve reports/allure-results` 查看步骤与附件 |

- 入口提示拒绝但所有点击都成功时，先看 `business_status` 和 `business_message`。页面操作完成不等于已登录。真实入口还提供兼容的 `login_status` 和 `login_message`。
- 数据收集失败时检查目录映射、重复 ID、字段类型以及 `case` 参数。误选了真实标记时，普通模式会排除该项。
- 邮件投递失败不会覆盖测试退出码。检查邮件策略、环境变量和日志，优先保留本地报告。
- 同一工作目录每轮会覆盖 `index.html` 和 `summary.json`。归档时复制整个 `reports/`，根据本轮汇总定位日志和截图，旧文件可能仍在磁盘上。
- 旧脚本的业务选择路径迁移至 `testcase/baidu/`，重跑覆盖文件移至项目根。公共导入以 `core.driver_manager`、`core.logger`、`core.hooks`、`core.report` 为准。新增业务不要再增加顶层工具目录。

### 完整回归

```powershell
python -m pytest -n 2 --no-email
```

GitHub 的 PR 检查使用 Python 3.12 与 Chromium。先运行上述离线套件，再独立执行故障演练并检查重跑类别和次数。两组报告分别归档，保留 7 天。
