"""Windows 脚本准备好虚拟环境后，在这里按项目配置安装浏览器并执行。"""

import os
import subprocess
import sys
import webbrowser

from core.config import REPORTS, ROOT, load_settings, resolve_browser
from core.report.mail import validate_email


def main(offline: bool) -> int:
    try:
        settings = load_settings()
        validate_email(settings["email"])
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    demo = settings["demo"]
    browser = resolve_browser(settings["browser"]["name"])
    python = [sys.executable, "-m"]
    if browser not in ("msedge", "chrome") and not os.getenv("UI_BROWSER_PATH"):
        if subprocess.call([*python, "playwright", "install", browser], cwd=ROOT):
            return 2

    command = [*python, "pytest", "--browser", browser, "-q"]
    if not offline:
        mode = "--headed" if demo["headed"] else "--headless"
        command.extend(["--live", mode, "--slowmo", str(demo["slowmo_ms"])])
    result = subprocess.call(command, cwd=ROOT)
    report = REPORTS / "index.html"
    if demo["open_report"] and result in (0, 1) and report.is_file():
        webbrowser.open(report.as_uri())
    return result


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["offline"]):
        sys.exit("Usage: run_demo.py [offline]")
    sys.exit(main(offline=bool(sys.argv[1:])))
