"""Windows 脚本准备好虚拟环境后，在这里按项目配置安装浏览器并执行。"""

import os
import subprocess
import sys
import webbrowser

from core.config import REPORTS, ROOT, load_settings, resolve_browser
from core.report.mail import validate_email


def main(offline: bool) -> int:
    """准备浏览器并启动一轮 Pytest，返回子进程退出码。

    offline 为真时运行离线套件，否则选择一次真实演示。配置检查或浏览器安装
    出错时返回 2，便于 Windows 启动脚本区分准备失败和测试断言失败。
    """
    try:
        settings = load_settings()
        validate_email(settings["email"])
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    demo = settings["demo"]
    browser = resolve_browser(settings["browser"]["name"])
    # 复用启动脚本选好的解释器，保证安装浏览器和执行测试使用同一个虚拟环境。
    python = [sys.executable, "-m"]
    if browser not in ("msedge", "chrome") and not os.getenv("UI_BROWSER_PATH"):
        if subprocess.call([*python, "playwright", "install", browser], cwd=ROOT):
            return 2

    command = [*python, "pytest", "--browser", browser, "-q"]
    if not offline:
        # 真实演示使用独立的显示与慢放配置。离线运行则交给 Pytest 读取 browser 分组。
        mode = "--headed" if demo["headed"] else "--headless"
        command.extend(["--live", mode, "--slowmo", str(demo["slowmo_ms"])])
    result = subprocess.call(command, cwd=ROOT)
    report = REPORTS / "index.html"
    # 正常完成和测试失败均可查看本轮报告。其他退出码可能尚未生成结果。
    if demo["open_report"] and result in (0, 1) and report.is_file():
        webbrowser.open(report.as_uri())
    return result


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["offline"]):
        sys.exit("Usage: run_demo.py [offline]")
    sys.exit(main(offline=bool(sys.argv[1:])))
