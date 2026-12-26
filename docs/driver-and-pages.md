# 多用户、窗口与页面操作

[统一运行配置与报告邮件](runtime-config.md) · [项目默认参数](../config.yaml)

浏览器类型、视口、语言和默认超时由运行配置提供。使用 `drivers.new("B", locale="en-US")` 可以仅覆盖 B 的 Context 语言。

多环境项目在 [config.yaml](../config.yaml) 声明基础地址。执行时传 `--env uat`，默认用户和 `drivers.new("B")` 都能调用 `ui.goto("orders/42")` 这样的相对导航。切换窗口或使用 `get_page()` 只改变操作对象，地址按目标 Context 解析。[双用户审批示例与路径规则](yaml-demos.md)

## 先选操作对象

Playwright 将浏览器进程、用户会话和页面分开管理。本项目提供的 `Driver` 是对一个 `BrowserContext` 和其中所有窗口的封装。Pytest 在每次用例执行时创建一个 `DriverManager`，并在结束时关闭它创建的所有上下文。重跑会重新创建管理器。

| 用例形参 | 范围 | 适合做什么 |
| --- | --- | --- |
| `env` | 当前测试本次执行 | 读取环境名、基础地址和变量副本，页面只用相对路径时可以省略 |
| `report` | 本次尝试 | 用 `report.result(status=..., message=...)` 记录已脱敏的业务结论，重跑时独立记录 |
| `case` | 标记 `@pytest.mark.cases` 的数据行 | 读取本行输入与预期，每次重跑都拿到新副本 |
| `browser` | 每个 xdist worker 一个 Playwright Browser | 自定义浏览器上下文，一般业务不需要直接用 |
| `drivers` | 当前用例本次执行 | 创建、获取、关闭不同用户的会话 |
| `driver` | `drivers["default"]` | 管理当前用户的窗口、登录态和 Cookie |
| `page` | 默认用户的 `main` 窗口 | 兼容原有用例，一旦取得就保持该窗口引用 |
| `ui` | 与 `page` 共用同一个窗口和本次用例的动作日志 | 直接调用通用动作、等待、断言和 `get_page()`，不用再写 `BasePage(page)` |

**窗口绑定发生在创建页面对象时。** `BasePage(driver)` 取得此刻选中的窗口。之后调用 `driver.switch_to(...)`，原对象依然操作原窗口。将其他窗口的 Locator 传给当前对象会抛出异常。关闭窗口后应丢弃旧对象，即使别名被复用也不能继续操作。

## 页面与定位规则

偶尔操作一次的元素可以直接传本窗口的 Playwright Locator。多个动作反复引用同一个控件时，给它一个稳定的键。下面的示例可以整体放入 `tests/offline/test_note.py` 执行。

```python
import pytest

from core.base_page import BasePage


class NotePage(BasePage):
    locators = {"note": {"label": "备注"}}


@pytest.mark.parametrize("text", ["申请审批", "补充说明"])
def test_note(page, text):
    page.set_content("<label>备注<input></label>")
    form = NotePage(page)
    form.fill("note", text)
    form.expect_value("note", text)
```

这里把“备注”定位写一次，填写、清空、读取与断言共用 `note`。日志会显示这个键，不记录填写值。审批时需要先点击再等待状态变化，因此[四窗口示例](../tests/offline/test_two_users_four_windows.py)保留 `ReviewPage.approve()` 这个业务方法。

定位规则较多时，把同一个类的 `locators` 改为 `"note"`，在 `locators/note.yaml` 写下等价配置，测试函数无需改动。

```yaml
note: {label: 备注}
```

类内字典与 YAML 二选一，使用相同的规则。类内只声明规则，避免把具体窗口的 Locator 放进类属性。

| 定位规则 | 写法示例 |
| --- | --- |
| CSS | `"input[name=title]"` |
| 角色与可选的精确名称 | `{"role": "button", "name": "保存"}`、`{"role": "status"}` |
| 文本、占位符、关联标签 | `{"text": "完成"}`、`{"placeholder": "标题"}`、`{"label": "备注"}` |
| 测试标识 | `{"test_id": "save"}` |

`click("save")` 中的字符串表示定位键。临时 CSS 可用 `ui.click(ui.page.locator("#save"))`，在 iframe 中用该对象的 `root.locator(...)`。多个元素匹配时，单元素操作保留 Playwright 的严格检查。只有明确要选第一个可见匹配项时才用 `visible(key)`。

## 创建新用户时直接绑定页面

[订单审批用例](../tests/offline/test_environment.py) 注入 `ui` 和 `drivers`。`ui` 已绑定申请人。审批人只需一行就能使用所有通用动作。

```python
from core.base_page import BasePage

reviewer = BasePage(drivers.new("reviewer"))
```

如果已经有 `ReviewPage` 类，直接用 `ReviewPage(drivers.new("reviewer"))`。`drivers.new()` 创建独立 Context 并返回 Driver，构造页面时固定它的当前窗口。需要管理该用户的标签页时取 `reviewer.driver` 即可。同名用户只能创建一次，后续从已有窗口取得另一个页面对象可用下节的 `get_page()`。

## 用 get_page 绑定已有窗口

`source.get_page(PageClass, *, driver=None, window=None)` 返回一个新的 `PageClass` 实例。传入继承 `BasePage` 的类，例如 `ReviewPage`。已有标签页会被复用，两个会话的窗口选择都保持不变。页面内容需要事先准备好，调用本身不会登录、跳转或创建标签页。

| 写法 | 新对象绑定的窗口 |
| --- | --- |
| `author.get_page(NotePage)` | `author` 创建时绑定的窗口，即使用户后来切到了别处 |
| `author.get_page(NotePage, window="detail")` | `author` 所属用户的 `detail` |
| `author.get_page(NotePage, driver="B")` | 用户 B 在调用这一刻选中的窗口，后续切换不影响这个对象 |
| `author.get_page(ReviewPage, driver="B", window="detail")` | 用户 B 的 `detail`，使用审批页的定位规则和方法 |

有明确目标时同时给出用户和窗口别名。`driver` 接收会话名，`window` 接收该会话中的窗口名。两者只在这次用例的管理器内查找。找不到别名会抛出 `KeyError`，来源窗口已关闭会抛出 `RuntimeError`，即使后来复用了窗口名也一样。未注册的原生 Page 可以在当前窗口创建对象，按别名查找需要已注册的会话。

`get_page()` 从目标窗口的主文档开始。如果需要访问 iframe，在新对象上调用 `in_frame()`。已有的 `on_window("detail")` 和 `on_driver("B", window="detail")` 继续可用，它们保留调用方的页面类型。需要把窗口带到前台时使用 `switch_window()`。

## 两个用户，四个窗口

[运行完整 Demo](../tests/offline/test_two_users_four_windows.py) 时，`drivers` 已创建 `default/main`。复用这个会话作为 A，用 `drivers.new("B")` 创建 B。每人再调用一次 `new_tab("detail", activate=False)`，总共四个窗口。

```bash
python -m pytest tests/offline/test_two_users_four_windows.py -q
```

下面节选第二个用例。`four_windows` 夹具准备本地页面，用例给 B 的详情窗口放入审批控件。作者和审批人使用不同类型的页面对象。

```python
author = NotePage(a.window("main"))
author.fill("note", "申请审批")
reviewer = author.get_page(ReviewPage, driver="B", window="detail")
reviewer.approve()
author.expect_value("note", "申请审批")
```

如果代码已经在 A 的页面方法中，可以直接写 `self.get_page(ReviewPage, driver="B", window="detail")`。当审批顺序只属于一条用例时，像上面一样把顺序留在测试函数中，避免让两个页面类相互依赖。多个用例需要共同维护同一组步骤时，可以像 [login](../business/baidu/login.py) 一样提取函数。

在 `reports/index.html` 中展开三条用例观察窗口归属。

- `test_write_from_a_to_b` 让 A 选中 `detail`、B 选中 `main`，再分别向 `B/detail` 和 `default/main` 填写。四个输入框使用相同定位规则，最后逐一校验各自的值。
- `test_different_page_classes` 的绑定动作记在发起方 `default/main`，审批按钮的点击和状态断言记在 `B/detail`，随后原对象仍检查 A 的备注。
- `test_reject_foreign_locators_and_stale_window` 预期框架拒绝跨窗口混用定位器及操作已关闭的旧窗口。动作日志会显示拦截时的异常，Pytest 确认异常符合预期后判为通过。

## 复用已授权的登录态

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
| 关闭单个窗口，保留指定窗口，关闭整个会话 | `popup.close_window()`、`driver.close_others("main")`、`drivers.close("B")` |

如果打开窗口的操作比一次点击更复杂，可以显式指定来源窗口。监听先于触发动作注册，这样不会遗漏立即出现的 popup。

```python
with driver.expect_popup("invoice", source=orders.page, timeout=5000) as event:
    orders.click("print_invoice")
invoice = BasePage(event.value)
invoice.wait_load()
```

## 弹窗、iframe 和事件

原生弹窗会阻塞页面。把触发动作传给处理函数，按弹窗类型和预期消息校验。消息不匹配时取消并报错，超时或异常时移除监听。示例中的字符串目标都是业务页面的定位键。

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

目标参数可传当前页面的定位键或 Playwright Locator。以毫秒为单位指定 `timeout`。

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

- 使用 `ui`、`page`、`driver` 或 `drivers` 夹具的用例，每次执行都有独立的 `reports/logs/*.jsonl`，文件带有用例 ID、worker 名、重试序号，并作为 Allure 附件保存。只用 `browser` 自建上下文时需自行管理附件。动作按开始顺序编号，终端在每个动作结束时输出，所以嵌套动作可能先于外层动作打印。
- 通过框架调用的动作统一记录。直接调用原生 Playwright API 不会自动进入动作日志。自定义复杂步骤可使用 `with self.action("检查审批状态"):` 包裹，把轮询合并为一个逻辑动作。
- 日志不记录填写值、原生定位器表达式及异常原文。别名、定位键、用例 ID 和自定义动作名称应使用非敏感描述。截图仅遮盖常规输入框，页面回显、测试源码、原生报错和 Trace 仍可能包含数据。使用虚构测试数据，分享前检查附件。

可运行的场景见 [多用户与窗口](../tests/offline/test_driver_manager.py)、[元素操作](../tests/offline/test_element_actions.py) 和 [浏览器事件](../tests/offline/test_events.py)。
