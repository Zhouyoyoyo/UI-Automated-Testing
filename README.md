# UI-Automated-Testing

用 **Python + Playwright + Pytest** 实现的 UI 自动化测试框架。示例从百度首页右上角的“登录”进入，切换到用户名登录，生成随机测试邮箱和密码，检查协议，提交一次并读取页面结果。

[多用户、窗口与 BasePage 操作手册](docs/driver-and-pages.md) · [会话管理源码](core/driver.py) · [双用户四窗口 Demo](tests/offline/test_two_users_four_windows.py)

## Windows 快速演示

安装 Python 3.11 或更高版本，建议使用 3.12。下载或克隆项目后，在项目根目录双击 **`run_demo.cmd`** 即可运行真实演示。首次执行会创建项目独立的 `.venv` 并安装依赖。优先使用本机 Edge，未检测到 Edge 时安装 Playwright Chromium。执行结束自动打开中文 HTML 报告。

也可以在 PowerShell 里运行。

```powershell
git clone https://github.com/Zhouyoyoyo/UI-Automated-Testing.git
cd UI-Automated-Testing
.\run_demo.cmd
```

**随机账号通常会被拒绝。** 演示用例以实际登录成功为通过条件，登录失败会显示页面提示并返回退出码 1。程序使用保留域名 `@example.invalid`，不会使用电脑上已登录的浏览器资料或真实账号。遇到验证码或安全验证就停止，不会反复提交。

如果演讲现场网络不稳定，可以运行 `.\run_demo.cmd offline`。安装依赖后，离线套件用真实浏览器操作本地模拟页面，验证每种业务结果是否识别正确，不向百度发送请求。

## 单独运行双用户四窗口 Demo

在已安装依赖的项目根目录运行以下命令。页面在本地生成，无需登录账号。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/offline/test_two_users_four_windows.py --browser msedge --headed --slowmo 350 -q
```

用户 A 复用 `default` 会话，用户 B 使用独立会话。两人各有 `main` 和 `detail` 两个窗口。用例从 A 的备注页取得 B 的审批页，处理后继续在 A 的原窗口断言。

```python
author = NotePage(a.window("main"))
author.write("申请审批")
reviewer = author.get_page(ReviewPage, driver="B", window="detail")
reviewer.approve()
author.expect_note("申请审批")
```

`get_page()` 在已有窗口上创建指定类型的页面对象，双方选中的窗口保持不变。打开 `reports/index.html`，可看到审批操作记在 `B/detail`，随后检查备注的操作记在 `default/main`。第三条用例故意混用定位器、访问旧窗口，断言框架会拦截这些操作。详见[参数与窗口选择规则](docs/driver-and-pages.md#用-get_page-绑定已有窗口)。

## 结果怎么看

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

默认执行排除 `live` 标记。加 `--live` 后仅选择真实演示用例，禁用并发、重跑与 Trace。浏览器可选 `chromium`、`msedge`、`chrome`、`firefox`、`webkit`，需要提前准备对应浏览器。非品牌浏览器也可通过环境变量 `UI_BROWSER_PATH` 指定本机可执行文件。

## 从用例读到浏览器操作

建议从 [百度演示用例](tests/live/test_baidu_login.py) 开始，按下面的调用关系阅读。

| 层级 | 代码入口 | 职责 |
| --- | --- | --- |
| 测试用例 | [tests/live](tests/live/test_baidu_login.py) | 选用例数据、调用业务流程、记录实际结果、决定通过或失败 |
| 可复用的业务流程（按需） | [BaiduLoginFlow](flows/baidu_login.py) | 组合首页和登录组件的步骤，等待结果，区分业务拒绝和执行异常 |
| 页面与组件 | [BaiduHome](pages/baidu_home.py)、[BaiduLoginPanel](components/baidu_login.py) | 处理页面操作、登录模式、协议状态和错误提示 |
| 基类与定位器 | [BasePage](core/base_page.py)、[locators](locators/) | 从 YAML 构造 Locator，复用 Playwright 自动等待，不缓存旧 DOM 元素 |
| 数据 | [test_data](test_data/baidu_login.yaml)、[LoginCase](core/login.py) | 每个用例维护独立数据文件，运行时生成账号密码，脱敏后报告 |
| 通用操作 | [元素与断言](core/element_actions.py)、[弹窗和事件](core/events.py)、[动作日志](core/action_log.py) | 输入、选择、拖放、文件、原生弹窗和网页弹窗等动作统一记录 |
| 多用户与窗口 | [DriverManager 和 Driver](core/driver.py) | 一个会话对应一个 Context，支持跨窗口操作、用户隔离和显式登录态复用 |
| 运行环境 | [fixtures/browser.py](fixtures/browser.py)、[conftest.py](conftest.py) | 每个 worker 复用浏览器，每条用例或每次重跑新建会话管理器，结束后关闭 |
| 报告钩子 | [hooks/results.py](hooks/results.py) | 主进程归并各 worker 的准备、执行、清理结果，标出重试后通过的用例 |
| 回归验证 | [tests/offline](tests/offline/)、[tests/unit](tests/unit/) | 使用本地拦截页面覆盖交互分支，并独立测试数据与报告逻辑 |

### 新增用例时，什么时候需要 Flow？

默认在测试函数中组合 Page、执行断言。[四窗口示例](tests/offline/test_two_users_four_windows.py)直接写出谁填写、谁审批、最后检查什么。即使跨用户或跨页面，也可以这样写。

当多个用例都要维护同一段交互、等待和异常处理时，再把共享部分提取到 `flows/`。例如 [百度登录](flows/baidu_login.py)统一识别验证码、拒绝、超时等结果，返回 `LoginResult`。同样收到 `rejected`，[离线拒绝测试](tests/offline/test_login_flow.py)检查错误提示和提交次数是否正确，[真实登录用例](tests/live/test_baidu_login.py)则判定登录失败。各自的通过条件留在测试函数中。

1. 在 `locators/` 中维护新页面的元素，可使用角色与名称、文本、占位符或 CSS。动态编号尽量用稳定属性或 ID 后缀。
2. 在 `pages/` 或 `components/` 下继承 `BasePage`，编写独立页面步骤。在 `tests/` 里调用页面方法或已有的共享流程，断言预期结果。
3. 为新用例添加独立 YAML。需要登录态时，可在相应测试目录覆盖 `storage_state` fixture，读取本地 `.auth/` 下已授权的状态文件。百度登录演示始终使用空白上下文。
4. 把用例准备和清理逻辑放在函数级 fixture 中，确保重跑时能从干净状态开始。并行测试写入型业务时，应隔离各 worker 使用的数据。

[GitHub Actions](.github/workflows/offline.yml) 在拉取请求或手动触发时运行单元测试和离线浏览器测试，上传本次报告。真实登录演示由本地命令显式启动。
