# 多用户、窗口与页面操作

## 先选操作对象

Playwright 将浏览器进程、用户会话和页面分开管理。本项目提供的 `Driver` 是对一个 `BrowserContext` 和其中所有窗口的封装。Pytest 在每次用例执行时创建一个 `DriverManager`，并在结束时关闭它创建的所有上下文。重跑会重新创建管理器。

| 用例形参 | 范围 | 适合做什么 |
| --- | --- | --- |
| `browser` | 每个 xdist worker 一个 Playwright Browser | 自定义浏览器上下文，一般业务不需要直接用 |
| `drivers` | 当前用例本次执行 | 创建、获取、关闭不同用户的会话 |
| `driver` | `drivers["default"]` | 管理当前用户的窗口、登录态和 Cookie |
| `page` | 默认用户的 `main` 窗口 | 兼容原有用例，一旦取得就保持该窗口引用 |

**窗口绑定发生在创建页面对象时。** `BasePage(driver)` 取得此刻选中的窗口。之后调用 `driver.switch_to(...)`，原对象依然操作原窗口。将其他窗口的 Locator 传给当前对象会抛出异常。关闭窗口后应丢弃旧对象，即使别名被复用也不能继续操作。

## 两个用户，三个窗口

下面的用例可以直接放进 `tests/offline/` 运行。两个用户分别填写同名输入框，主用户再打开详情窗口。浏览器页面全部使用本地内容。

```python
from core.base_page import BasePage


def test_author_and_reviewer(drivers, driver):
    author = BasePage(driver)
    drivers.new("reviewer")
    reviewer = author.on_driver("reviewer")
    for ui in (author, reviewer):
        ui.page.set_content('<input aria-label="意见">')

    author.fill(author.page.get_by_label("意见"), "申请复核")
    reviewer.fill(reviewer.page.get_by_label("意见"), "审核通过")

    driver.new_tab("details")
    details = author.on_window("details")
    details.page.set_content("<title>详情</title>")
    details.expect_title("详情")

    # 即使 details 处于前台，这两个对象仍各自操作原窗口。
    author.expect_value(author.page.get_by_label("意见"), "申请复核")
    reviewer.expect_value(reviewer.page.get_by_label("意见"), "审核通过")
    details.close_window()
```

复用用户对象时，可以写 `BaiduHome(drivers["reviewer"])`，也可以从已有页面对象调用 `home.on_driver("reviewer", window="main")` 取得同类型的新实例。同一个用例里的不同用户默认隔离，其他用例和其他 worker 的对象不能通过别名访问。

需要显式复制已授权的登录态时，使用 `drivers.new("copy", storage_state=driver.storage_state())`。它复制创建时的状态，此后两个上下文分别维护。真实百度演示强制创建空白上下文。不要把登录态放进提交、日志或测试参数。

## 窗口操作速查

| 场景 | 操作 |
| --- | --- |
| 列出窗口、查看当前选择 | `driver.windows`、`driver.current_name`、`driver.page` |
| 显式新建标签页 | `driver.new_tab("orders", activate=False)` 保持原来的逻辑选择 |
| 直接操作另一个窗口 | `orders = home.on_window("orders")` 不改变当前选择 |
| 切换到前台并得到新页面对象 | `orders = home.switch_window("orders")` |
| 按顺序切换 | `driver.switch_by_index(0)` 或 `driver.switch_by_index(-1)` |
| 按标题或完整地址切换 | `driver.switch_match(title="订单")` 或 `driver.switch_match(url=address)`，必须唯一匹配 |
| 临时切换 | `with driver.use_window("orders") as tab:`，退出时恢复仍然打开的原窗口 |
| 点击链接并接住新窗口 | `popup = home.open_popup("details_link", "details")` |
| 关闭单个窗口，保留指定窗口，关闭整个会话 | `popup.close_window()`、`driver.close_others("main")`、`drivers.close("reviewer")` |

如果打开窗口的操作比一次点击更复杂，可以显式指定来源窗口。监听先于触发动作注册，这样不会遗漏立即出现的 popup。

```python
with driver.expect_popup("invoice", source=orders.page, timeout=5000) as event:
    orders.click("print_invoice")
invoice = BasePage(event.value)
invoice.wait_load()
```

## 弹窗、iframe 和事件

原生弹窗会阻塞页面。把触发动作传给处理函数，按弹窗类型和预期消息校验。消息不匹配时取消并报错，超时或异常时移除监听。示例中的字符串目标都是业务页面 YAML 的键。

```python
ui.handle_dialog("hint", kind="alert", message="保存成功")
ui.handle_dialog("remove", kind="confirm", accept=False)
ui.handle_dialog("rename", kind="prompt", prompt_text="演示项目")
ui.handle_dialog("leave", kind="beforeunload", accept=False)
modal = ui.wait_modal("settings_modal")
ui.close_modal(modal, modal.get_by_role("button", name="关闭"))
```

取消离页确认时，建议用页面上的离开按钮触发。直接传入等待导航完成的 `page.reload` 回调，用户取消导航后回调本身可能超时。

```python
editor = ui.in_frame("editor_frame")
editor.fill("title", "测试标题")
editor.main_frame().click("save")

ui.upload("file_input", "sample.txt")
ui.choose_files("open_file_picker", "sample.txt")
ui.download("export", destination="export.csv")
response = ui.wait_response("save", "**/api/orders")
assert response.ok
```

`in_frame` 返回同类型的新对象。可以连续调用进入嵌套 iframe，原页面对象仍绑定原文档。文件选择器、下载和响应等待也支持无参回调作为触发动作。

## 常用 BasePage 方法

目标参数可传当前页面的 YAML 键或 Playwright Locator。YAML 支持 CSS 字符串以及 `role + name`、`text`、`label`、`placeholder`、`test_id`。以毫秒为单位指定 `timeout`。

| 用途 | 方法 |
| --- | --- |
| 导航与读取 | `goto`、`back`、`forward`、`reload`、`url`、`title` |
| 鼠标与滚动 | `click`、`double_click`、`right_click`、`hover`、`drag_to`、`scroll_by`、`scroll_into_view` |
| 输入与键盘 | `fill`、`clear`、`type_text`、`press`、`shortcut`、`focus`、`blur` |
| 表单选择 | `set_checked`、`check`、`uncheck`、`select_option` |
| 查询与状态 | `text`、`all_texts`、`value`、`attribute`、`count`、`is_visible`、`is_enabled`、`is_checked` |
| 等待 | `wait_for`、`wait_url`、`wait_load`、`wait_response` |
| 自动等待断言 | `expect_visible`、`expect_hidden`、`expect_text`、`expect_value`、`expect_checked`、`expect_enabled`、`expect_count`、`expect_title`、`expect_url` |
| 截图 | `ui.screenshot("result.png", full_page=True)` 自动遮盖常规输入框，返回 PNG 字节 |

## 从失败用例追到具体操作

打开 `reports/index.html`，选择一次执行，展开“动作日志”。按序号查看会话、窗口、页面对象、动作、定位键、耗时及异常类型。失败时会分别截取仍打开的各个受管窗口。用例在动作成功后也可能因业务断言失败，例如百度明确拒绝登录，此时应查看上方的业务提示。

- 每次执行使用独立的 `reports/logs/*.jsonl`，文件带有用例 ID、worker 名、重试序号，并作为 Allure 附件保存。动作按开始顺序编号，终端在每个动作结束时输出，所以嵌套动作可能先于外层动作打印。
- 通过框架调用的动作统一记录。直接调用原生 Playwright API 不会自动进入动作日志。自定义复杂步骤可使用 `with self.action("检查审批状态"):` 包裹，把轮询合并为一个逻辑动作。
- 日志不记录填写值、原生定位器表达式及异常原文。别名、YAML 键、用例 ID 和自定义动作名称应使用非敏感描述。截图仅遮盖常规输入框，页面回显、测试源码、原生报错和 Trace 仍可能包含数据。使用虚构测试数据，分享前检查附件。

可运行的场景见 [多用户与窗口](../tests/offline/test_driver_manager.py)、[元素操作](../tests/offline/test_element_actions.py) 和 [浏览器事件](../tests/offline/test_events.py)。
