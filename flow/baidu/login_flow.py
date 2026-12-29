"""组合首页和登录面板。只使用页面的业务方法，不在流程里写定位和元素操作。"""

import re
from dataclasses import dataclass, fields

import allure
from playwright.sync_api import Error

from core.config import ROOT, current_settings
from core.data import load_dataset
from core.data_utils import DataUtils
from page.baidu.home_page import HomePage, LoginResult
from page.baidu.login_page import Agreement, Credentials, LoginPage, VerificationRequired


@dataclass(frozen=True)
class LoginCase:
    """汇合入口数据和生效的结果等待时间，作为一次登录尝试的只读参数。

    id 供 Allure 标识用例，前缀和长度只约束虚构输入的格式。登录所用的值在执行时
    才生成，使每次执行独立，也避免将具体凭据放入参数化 ID 或报告标题。
    """

    id: str
    url: str
    account_prefix: str
    password_length: int
    result_timeout_ms: int

    @classmethod
    def load(cls) -> "LoginCase":
        """从 entry.yaml 读取单条入口数据。字段缺失或多余时在启动页面操作前失败。"""
        data = load_dataset("entry", expected=dict, directory=ROOT / "testdata" / "baidu")
        # 独立模型只接受自身字段。enabled 是 @pytest.mark.cases 参数行的开关。
        names = [item.name for item in fields(cls) if item.name != "result_timeout_ms"]
        if data.keys() != set(names):
            raise ValueError(f"entry.yaml 字段缺失或多余，需且仅需 {', '.join(names)}")
        # 等待时间取本轮已合并的配置，换环境或修改覆盖文件时无需改数据文件。
        return cls(**data, result_timeout_ms=current_settings().browser.result_timeout_ms)

    def __post_init__(self):
        """构造时统一校验 URL、前缀、长度和时间。直接构造与从文件加载采用同样限制。"""
        if self.url != "https://www.baidu.com/":
            raise ValueError("百度演示的入口应为 https://www.baidu.com/")
        if not isinstance(self.account_prefix, str) or not re.fullmatch(
            "[a-zA-Z][a-zA-Z0-9]{0,11}", self.account_prefix
        ):
            raise ValueError("账号前缀须为字母开头的 1 至 12 位字母或数字")
        # Python 的 bool 属于 int 的子类。这里要求精确整数，防止把 YAML 开关误当毫秒数。
        if type(self.password_length) is not int or not 12 <= self.password_length <= 32:
            raise ValueError("密码长度须为 12 至 32 位整数")
        if type(self.result_timeout_ms) is not int or self.result_timeout_ms <= 0:
            raise ValueError("登录结果等待时间须为正整数毫秒")

    def generate(self) -> Credentials:
        """按当前参数返回新的虚构邮箱和随机密码，不持久化生成结果。"""
        # 不生成手机号，不使用已有账号。每次运行独立生成一对虚构数据。
        return Credentials(
            DataUtils.random_email(self.account_prefix),
            DataUtils.random_password(self.password_length),
        )


class LoginFlow:
    """在同一个用户窗口中组合首页与登录面板的业务操作。

    只检查表单初始状态或要测试特定输入时调用 open_form。需要完整提交与结果观察时
    调用 login。最终是否符合该场景的预期，由各自的测试函数决定。
    """

    def __init__(self, home: HomePage):
        """保留调用方指定的首页对象，支持直接传入由 get_page 获取的其他用户窗口。"""
        self.home = home

    def open_form(self, *, timeout: float | None = None) -> LoginPage:
        """从指定的首页窗口进入表单，返回绑定实际文档的 LoginPage。

        timeout 以毫秒计，只交给入口点击。保留原异常供重跑插件识别超时或网络故障。
        """
        self.home.open(LoginCase.load().url)
        return self.home.open_login(timeout=timeout)

    def login(self, case: LoginCase | None = None, *, timeout_ms: int | None = None) -> LoginResult:
        """按六个报告步骤执行一次登录，并将可判定的页面反馈转换为 LoginResult。

        未传 case 时读取入口数据。timeout_ms 只覆盖提交后的观察时间。参数校验错误
        在页面操作前直接抛出，避免将配置问题归为页面问题。遇到人工验证立即停止。
        """
        case = case or LoginCase.load()
        credentials = case.generate()
        # 核对协议前也可能中断。先标为未知，只有页面完成核对后才更新它。
        agreement: Agreement = "unknown"
        stage = "打开百度首页"
        # 每次进入步骤前都保留对应名称，异常处理可以指出最后未完成的动作。
        try:
            with allure.step(stage):
                self.home.open(case.url)
            stage = "点击右上角登录，切换至用户名登录"
            with allure.step(stage):
                panel = self.home.open_login()
            stage = "填写随机测试账号和密码"
            with allure.step(stage):
                panel.fill_credentials(credentials)
            stage = "检查并勾选协议"
            with allure.step(stage):
                agreement = panel.accept_agreement()
                if agreement == "absent":
                    allure.attach("当前页面未显示协议选项", "协议检查", allure.attachment_type.TEXT)
            stage = "点击登录"
            with allure.step(stage):
                panel.submit(credentials)
            stage = "检查登录状态与页面提示"
            # 从此处开始只观察页面，不因响应慢或 iframe 跳转再次提交。
            with allure.step(stage):
                return self.home.wait_for_login_result(
                    credentials, agreement, timeout_ms or case.result_timeout_ms
                )
        except VerificationRequired as exc:
            return LoginResult("challenge", str(exc), agreement)
        except (Error, RuntimeError) as exc:
            # 原生异常后续行可能含调用参数。摘要只取第一行，再清理页面回显。
            detail = credentials.redact(str(exc).splitlines()[0])
            return LoginResult("page_error", f"{stage}未完成，{detail}", agreement)
