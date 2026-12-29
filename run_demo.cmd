@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
rem 双击脚本时工作目录可能不在仓库，先切换到脚本所在目录以解析项目内相对路径。
pushd "%~dp0" || exit /b 2
if not "%~1"=="" if /i not "%~1"=="offline" (
    echo Usage: run_demo.cmd [offline]
    goto :error
)

rem 优先复用项目虚拟环境。首次启动时先尝试 Windows 的 py 启动器，再回退到 python。
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto :error
)
set "PY=.venv\Scripts\python.exe"
rem 检查实际执行测试的解释器版本，后续安装依赖和运行用例始终使用同一个解释器。
"%PY%" -c "import sys; sys.exit(sys.version_info < (3,11))"
if errorlevel 1 (
    echo Please install Python 3.11 or newer and use it for .venv.
    goto :error
)
"%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :error

rem 带 offline 参数时只跑本地测试。无参数时调用单次真实演示入口。
if /i "%~1"=="offline" (
    "%PY%" run_demo.py offline
) else (
    "%PY%" run_demo.py
)
set "RESULT=%ERRORLEVEL%"
rem 先保存退出码，再暂停或恢复原目录，避免后续命令改变调用方看到的结果。
if %RESULT% GTR 1 pause
popd
exit /b %RESULT%

:error
echo Could not prepare the demo. Check the messages above.
pause
popd
exit /b 2
