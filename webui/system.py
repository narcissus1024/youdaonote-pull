import os
import subprocess
import sys

MACOS_CHOOSE_FOLDER_SCRIPT = 'POSIX path of (choose folder with prompt "选择导出目录")'

WINDOWS_CHOOSE_FOLDER_SCRIPT = """
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = '选择导出目录'
$initial = $env:YDNOTE_INITIAL_DIR
if ($initial -and (Test-Path -LiteralPath $initial)) { $dialog.SelectedPath = $initial }
if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    Write-Output $dialog.SelectedPath
    exit 0
}
exit 2
""".strip()


class SystemIntegrationError(RuntimeError):
    pass


def is_windows() -> bool:
    return sys.platform.startswith("win")


def is_macos() -> bool:
    return sys.platform == "darwin"


def choose_directory(current_dir="") -> dict:
    if is_windows():
        return _choose_directory_windows(current_dir)
    if is_macos():
        return _choose_directory_macos()
    raise SystemIntegrationError("当前系统暂不支持图形化目录选择，请手动输入输出目录")


def _choose_directory_macos() -> dict:
    try:
        proc = subprocess.run(
            ["/usr/bin/osascript", "-e", MACOS_CHOOSE_FOLDER_SCRIPT],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
    except Exception as err:
        raise SystemIntegrationError(format(err))
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        if "User canceled" in stderr or "-128" in stderr:
            return {"path": "", "cancelled": True}
        raise SystemIntegrationError(stderr or "未知错误")
    path = (proc.stdout or "").strip()
    if len(path) > 1:
        path = path.rstrip("/")
    return {"path": path, "cancelled": False}


def _choose_directory_windows(current_dir) -> dict:
    env = os.environ.copy()
    env["YDNOTE_INITIAL_DIR"] = str(current_dir or "")
    try:
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-STA",
                "-Command",
                WINDOWS_CHOOSE_FOLDER_SCRIPT,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            env=env,
        )
    except Exception as err:
        raise SystemIntegrationError(format(err))
    if proc.returncode == 2:
        return {"path": "", "cancelled": True}
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        raise SystemIntegrationError(
            stderr or "PowerShell 退出码 {}".format(proc.returncode)
        )
    path = (proc.stdout or "").strip().lstrip("\ufeff")
    if not path:
        return {"path": "", "cancelled": True}
    return {"path": path, "cancelled": False}


def reveal(path) -> None:
    if is_windows():
        normalized = os.path.normpath(path)
        if os.path.isfile(path):
            _popen('explorer /select,"{}"'.format(normalized))
        else:
            _popen(["explorer", normalized])
        return
    if is_macos():
        if os.path.isfile(path):
            _popen(["open", "-R", path])
        else:
            _popen(["open", path])
        return
    raise SystemIntegrationError("当前系统暂不支持在文件管理器中显示")


def _popen(command) -> None:
    try:
        subprocess.Popen(command)
    except OSError as err:
        raise SystemIntegrationError(format(err))
