# 编写新用例与旧项目迁移

## 新增用例从哪里开始

先看[备注保存](../tests/offline/test_yaml_cases.py)。已有操作只增加输入组合时，在 [notes.yaml](../test_data/notes.yaml) 加一行即可。新场景只涉及几个控件时，先写一个测试函数。下面的示例可以保存为 `tests/offline/test_publish.py`，用 `python -m pytest tests/offline/test_publish.py --no-email -q` 单独运行。

```python
def test_publish(ui, report):
    ui.page.set_content("""<button onclick="this.textContent='已发布'">发布</button>""")
    ui.click(ui.page.get_by_role("button", name="发布", exact=True))
    ui.expect_text(ui.page.get_by_role("button"), "已发布")
    report.result(status="published", message="公告已发布")
```

`ui` 绑定本次尝试的默认窗口。`report` 按需使用。上例在断言通过后才记录成功。需要保留拒绝原因时，像[登录用例](../tests/live/test_baidu_login.py)一样，先写入脱敏后的业务结果，再用断言或 `pytest.fail()` 决定是否通过。相同的拒绝提示可以符合负向用例的预期，也可以意味着登录失败。

| 变更需求 | 优先修改 | 何时再提取代码 |
| --- | --- | --- |
| 相同步骤新增数据 | `test_data/<场景>.yaml` | 需要强类型和特有字段规则时，再写业务模型 |
| 现有页面增加交互 | 对应的测试函数 | 多处复用的定位和有业务含义的动作放入页面或组件 |
| 多页组合 | 用例内按顺序调用页面 | 多条用例共享相同步骤时，再提取返回结果的函数 |
| 新增用户或操作同伴窗口 | `ReviewPage(drivers.new("B"))` 创建并绑定，`ui.get_page(ReviewPage, driver="B", window="detail")` 取得已有窗口 | 已绑定的对象继续指向原窗口，无需全局切换或切回 |
| 更换浏览器、环境、重跑或收件人 | `config.local.yaml` 或指定的覆盖 YAML | 只改一轮运行可用命令行覆盖，详见[参数优先级](runtime-config.md) |

## 框架和业务的分工

| 目录或入口 | 维护内容 |
| --- | --- |
| [conftest.py](../conftest.py) 和 [core/config.py](../core/config.py) | 校验配置，合并本地设置和命令行，保存本轮生效值。`current_settings()` 为运行中唯一的配置读取入口 |
| [core](../core/) | 浏览器会话、窗口绑定、动作与断言、事件、取证、日志和测试数据的基础校验 |
| [fixtures](../fixtures/browser.py) | 提供 `env`、`browser`、`drivers`、`driver`、`page`、`ui` 和登录态。每次尝试清理上下文并保存动作证据 |
| [hooks](../hooks/) | 注册 `case` 和 `report` 夹具，收集数据行，限制重跑，汇总每次尝试的各阶段 |
| [report](../report/) | 旧字段转换、HTML 模板与渲染、邮件策略和 SMTP 传输。调整样式只需修改[模板](../report/report.html) |
| [business/baidu](../business/baidu/) | 百度首页、登录组件、模型和共享函数。新增业务可在 `business/` 下建立自己的包 |
| [locators](../locators/) 和 [test_data](../test_data/) | 定位表与业务数据分开维护。短定位表可以直接声明在 Page 中 |
| [tests](../tests/) 和 [examples](../examples/) | 日常单元及离线回归、显式启用的真实入口、需要按路径选择的重跑演示 |

## 五组 Demo 从启动到报告

双击 `run_demo.cmd` 会准备虚拟环境，由 [run_demo.py](../run_demo.py) 按所选引擎准备浏览器并调用 Pytest。直接运行 `python -m pytest` 从下表的公共准备过程开始。默认离线套件排除真实登录，分类重跑示范也需显式选择。

1. Pytest 加载根配置和插件。`pytest_cmdline_main` 先合并 YAML、命令行和演示保护选项。xdist 确认节点数后，主进程通过 `pytest_sessionstart` 注册汇总器。仅收集时不写报告。
2. 收集阶段按标记筛选测试并展开数据行。每个执行进程按需启动一次浏览器。每次尝试使用独立的会话管理器、默认用户和日志。纯单元测试无需启动浏览器。
3. 各场景按下表执行。浏览器动作通过 `BasePage` 和 `Driver` 记录用户、窗口、目标和耗时。业务状态由用例按需调用 `report.result()` 记录。

| 演示和入口 | 这条用例特有的调用与验证 |
| --- | --- |
| [百度登录](../tests/live/test_baidu_login.py) | `LoginCase.load()` 取单个字典，`login(page, case)` 调用首页和登录组件。六个 Allure 步骤依次打开首页、进入登录、填写、检查协议、提交、判断结果。只在确认成功后通过。`--live` 禁用并发、重跑、Trace 和已有登录态。[离线分支测试](../tests/offline/test_login_flow.py) 在本地拦截请求 |
| [双用户四窗口](../tests/offline/test_two_users_four_windows.py) | `four_windows` 为两名用户各准备 `main` 和 `detail`。三条测试分别验证跨窗口写入、不同 Page 协同、拒绝跨窗 Locator 和失效窗口。详见[窗口绑定规则](driver-and-pages.md) |
| [多环境](../tests/offline/test_environment.py) | `env` 和两个 Context 共享同一环境选择。申请人和审批人打开相同相对路径，审批通过后由申请人刷新复核，报告记录 `approved` |
| [测试数据参数化](../tests/offline/test_yaml_cases.py) | `pytest_generate_tests` 只把行 ID 交给 Pytest。`case` 为每次尝试深复制本行。同一测试函数对应三条独立用例，分别验证正常输入、去首尾空格和纯空格 |
| [失败分类重跑](../examples/retry_demo.py) | 用 [retry.yaml](../examples/retry.yaml) 让超时重跑一次、网络异常重跑两次。按实际执行记录 `retried`。两条用例最终均为 `flaky`，保留前三次失败各自的证据 |

4. 准备、执行和清理各自产生阶段报告。失败时 [retry.py](../hooks/retry.py) 分类并限制可重跑次数，重跑插件决定是否再执行。浏览器夹具在准备失败或执行失败、且仍有可用会话时保存各窗口的脱敏截图。清理阶段写入 JSONL 日志。重跑前清空上一轮业务提示及证据，保留稳定的用例 ID。
5. [Results](../hooks/results.py) 按 `nodeid` 和尝试序号汇总。最终通过但之前失败的用例标记为 `flaky`，清理失败也会导致本次失败。`pytest_sessionfinish` 写入 `reports/summary.json` 和 `reports/index.html`。[邮件模块](../report/mail.py) 按最终结果判断一次，仅需投递时再生成无本地链接的附件。Allure 插件独立写入 `reports/allure-results/`。

[运行三组 YAML Demo](yaml-demos.md) 后检查 `summary.json` 应得到 6 条用例、9 次尝试、4 条直接通过、2 条重试通过和 0 条最终失败。Pytest 在终端显示 6 条通过、3 次重跑，计数口径不同。

## 旧项目迁移

现有导入与数据文件可继续使用。旧入口委托同一份实现，新代码可以逐个测试文件迁移。

| 已有写法 | 新代码推荐写法 |
| --- | --- |
| `core.login` | [business.baidu.models](../business/baidu/models.py) 中的 `LoginCase`、`Credentials`、`LoginResult` 等 |
| `pages.baidu_home`、`components.baidu_login` | [business.baidu.home](../business/baidu/home.py)、[business.baidu.login_panel](../business/baidu/login_panel.py) |
| `BaiduLoginFlow(page).run(case)` | `from business.baidu.login import login`，然后 `login(page, case)`。旧类仍固定构造时的窗口 |
| `drivers.new("B")` 后再用 `ui.on_driver("B")` | `BasePage(drivers.new("B"))`。取已存在用户时仍可用 `on_driver` 和 `get_page` |
| `settings["browser"]["name"]` 和 `settings["environment"]` | `settings.browser.name` 和 `settings.environment.name`。`settings.environment.variables` 是独立副本 |
| 自行写入 `login_status` 和 `login_message` | `report.result(status=..., message=...)`。常规结果写入 `business_status` 和 `business_message`。真实登录报告额外导出旧字段 |
| `attempt["screenshot"]` | 遍历 `attempt.get("screenshots", [])`。导出时保留首张路径供旧消费者使用，旧版单图报告也能渲染 |
| `hooks.results.render_html`、`hooks.mail.deliver_report` | [report.render.render_html](../report/render.py) 和 [report.mail.deliver_report](../report/mail.py)。本机模板现位于 `report/report.html` |

`report.result()` 的状态和提示会出现在可共享的报告中。只传脱敏文本，避免账号、密码、Cookie 和完整请求内容。重跑时每次尝试分别记录，单次尝试内多次调用时，汇总展示最后一组状态和提示。
