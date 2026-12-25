# Windows 本地 Web 应用：编译与使用说明

本文说明有道云笔记导出工具的 Windows 本地 Web 应用如何编译和日常使用。该应用把 Python 运行时、依赖和页面打包进可执行程序，使用者不需要安装 Python。

macOS 用户请参阅 [macos-webui.md](macos-webui.md)；两端共用同一套界面和导出逻辑，本文重点说明 Windows 编译方式与平台差异。

## 1. 环境要求

- **运行应用**：Windows 10/11，无需安装 Python。
- **编译应用**：Windows、Python 3（含 `venv` 和 `pip`）、PowerShell 5.1 或更高版本；首次构建需要联网安装依赖。
- **架构**：PyInstaller 只能构建当前机器和当前 Python 架构的产物，例如 64 位 Python 生成 `x64` 包。

## 2. 编译应用

### 一键构建

在仓库根目录打开 PowerShell 执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

也可以使用 PowerShell 7：

```powershell
pwsh -File .\scripts\build_windows.ps1
```

脚本会：

1. 创建构建虚拟环境 `.build-venv\`（已忽略提交）。
2. 在虚拟环境中安装 `requirements.txt` 和 `pyinstaller`。
3. 以 `webui\entry.py` 为入口执行 PyInstaller，并把 `webui\static\` 页面资源一起打包。
4. 生成应用目录和分发包：

```text
dist\YoudaoNotePull\YoudaoNotePull.exe
dist\YoudaoNotePull-Windows-<架构>.zip
```

其中 `<架构>` 通常为 `x64`，ARM64 环境为 `arm64`。

脚本可以重复执行；如果依赖发生变化，先删除旧的构建环境后重新构建：

```powershell
Remove-Item -Recurse -Force .build-venv
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

### 指定 Python 或构建参数

脚本支持通过环境变量指定参数：

```powershell
$env:PYTHON = "py"
$env:APP_NAME = "YoudaoNotePullDev"
$env:BUILD_VENV = ".build-venv-dev"
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

如果机器上只有 Python 启动器 `py` 而没有 `python` 命令，可以把 `PYTHON` 设置为 `py`。

### 首次运行提示

当前可执行程序没有代码签名。首次运行时 Windows SmartScreen 可能提示“Windows 已保护你的电脑”，点击“更多信息”后选择“仍要运行”即可。应用无需安装，解压 zip 后直接运行 `YoudaoNotePull.exe`。

### 清理构建产物

```powershell
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
Remove-Item -Force YoudaoNotePull.spec -ErrorAction SilentlyContinue
```

需要彻底清理构建环境时一并删除 `.build-venv`。

## 3. 开发运行与测试

从源码开发调试时，建议创建虚拟环境：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

运行测试：

```powershell
.\.venv\Scripts\python.exe test\test.py
.\.venv\Scripts\python.exe test\test_webui.py
```

启动本地页面：

```powershell
.\.venv\Scripts\python.exe -m webui
```

不自动打开浏览器并获取带访问令牌的访问地址：

```powershell
.\.venv\Scripts\python.exe -m webui --no-browser
```

## 4. 使用说明

### 4.1 启动应用

双击 `YoudaoNotePull.exe`。应用会在本机 `127.0.0.1` 的随机端口启动服务，并自动用默认浏览器打开带访问令牌的本地页面。

- 应用只监听本机回环地址，局域网其他设备无法访问。
- 关闭浏览器页面不会退出程序；需要退出时在页面右上角“设置”中点击“退出程序”。
- 如果页面没有自动打开，请退出应用后重新启动。

### 4.2 登录有道云笔记

首次使用会看到“连接有道云笔记”面板：

1. 在浏览器打开并登录 `https://note.youdao.com/`。
2. 打开浏览器开发者工具，在 Network 中刷新页面，点击任意请求。
3. 从 Request Headers 中复制完整的 `Cookie` 值（可以直接粘贴带 `Cookie:` 前缀的整行内容）。
4. 粘贴到页面输入框，点击“验证并保存”。

Cookie 中必须包含 `YNOTE_CSTK`、`YNOTE_LOGIN` 和 `YNOTE_SESS` 三个字段；其他 `YNOTE_` 字段会一并保留。验证通过后 Cookie 只保存在本机 `%USERPROFILE%\.youdaonotepull\cookies.json`。

需要在设置中更新或清除 Cookie 时，使用右上角“设置”中的“更新 Cookie”或“清除 Cookie”。

### 4.3 导出单篇笔记

1. 选择“单篇笔记”页签。
2. 在笔记树中展开目录，或使用搜索框按标题/路径搜索。
3. 点击选中要导出的笔记。
4. 确认“输出目录”，点击“开始导出”。

导出完成后，右侧会显示进度、状态汇总（新增、更新、跳过、失败）和逐文件结果；点击“在资源管理器中显示”可以打开输出目录并定位文件。

### 4.4 导出整个目录

1. 选择“整个目录”页签。
2. 在下拉框选择顶层目录；选择“全部笔记（根目录）”会导出全部笔记。
3. 确认输出目录后点击“开始导出”。

目录模式会保留子目录结构。例如导出顶层目录“工作”时，其下的“2026/报告.md”会写入 `<输出目录>\2026\报告.md`。

### 4.5 输出目录与图片

- 默认输出目录：存在 `%USERPROFILE%\Documents` 时为 `%USERPROFILE%\Documents\youdaonote`，否则为 `%USERPROFILE%\youdaonote`。
- 可以直接修改输入框中的路径，也可以点击“修改”，通过 Windows 文件夹选择框选择。
- 输出目录会保存到 `%USERPROFILE%\.youdaonotepull\config.json`，下次启动继续使用。

导出行为与 macOS 一致：

- Markdown 笔记会转换为 `.md` 文件。
- 图片默认保存在笔记所在目录下的 `images\` 中，Markdown 中使用诸如 `images/demo-image.png` 的相对链接引用。
- 非 Markdown 附件保留原文件名和扩展名，与笔记放在同一目录。
- 如果在“设置”中填写了 SM.MS Token，会尝试把图片上传到 SM.MS；上传失败时自动回退到本地 `images\`。
- “设置”中的“Markdown 中图片和附件使用相对路径”控制是否生成相对链接，默认开启。

### 4.6 本地文件已存在时的处理

点击“开始导出”前，应用会检查本次要导出的文件在输出目录中是否已经存在。如果存在，会弹出冲突提示，列出冲突文件，并提供三种选择：

- **覆盖全部**：重新下载并覆盖已存在的文件。
- **跳过已存在**：已存在的文件保持不动，只导出本地缺少的文件。
- **取消**：不执行本次导出。

### 4.7 设置、日志与退出

右上角“设置”中可以：

- 配置 SM.MS Token（可选）。
- 开关 Markdown 相对路径。
- 查看数据目录位置。
- 更新或清除 Cookie。
- 退出本地应用。

右侧面板右上角的“查看日志”会显示 `%USERPROFILE%\.youdaonotepull\logs\app.log` 的最近内容，排查登录或导出问题时可先查看日志。

### 4.8 本地数据目录

Windows 应用的所有数据都放在 `%USERPROFILE%\.youdaonotepull\`：

```text
%USERPROFILE%\.youdaonotepull\
├── config.json       # 输出目录、SM.MS Token、相对路径配置
├── cookies.json      # 有道云笔记 Cookie
└── logs\
    └── app.log       # 运行日志（自动轮转）
```

`config.json` 示例：

```json
{
  "local_dir": "C:\\Users\\yourname\\Documents\\youdaonote",
  "smms_secret_token": "",
  "is_relative_path": true
}
```

注意：Web 应用读取的是 `%USERPROFILE%\.youdaonotepull\config.json` 和 `%USERPROFILE%\.youdaonotepull\cookies.json`，不会读取仓库根目录下用于原命令行脚本的 `config.json` 和 `cookies.json`。

## 5. 常见问题

- **SmartScreen 阻止运行**：点击“更多信息” → “仍要运行”；分发前也可以自行对可执行程序签名。
- **运行构建脚本提示禁止执行脚本**：使用上面的 `powershell -ExecutionPolicy Bypass -File ...` 命令，或通过 `pwsh -File ...` 执行。
- **提示找不到 Python**：安装 Python 3 并勾选 Python Launcher，或通过 `$env:PYTHON = "py"` 指定启动器。
- **登录失败或提示 Cookie 过期**：重新从浏览器复制完整 Cookie，在“设置”中更新，确认包含 `YNOTE_CSTK`、`YNOTE_LOGIN`、`YNOTE_SESS`。
- **目录树为空或加载失败**：检查网络连接，点击笔记列表右上角的“刷新”；仍然失败时重新导入 Cookie 并查看日志。
- **导出失败**：查看右侧结果表中的失败原因和日志；确认输出目录有写入权限、磁盘空间充足，且路径不被其他程序占用。
- **重置本地数据**：退出应用后删除 `%USERPROFILE%\.youdaonotepull\` 即可恢复初始状态，这会同时清除已保存的 Cookie 和配置。
