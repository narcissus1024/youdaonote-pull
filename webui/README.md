# 有道云笔记导出本地 Web 应用

无需安装 Python，也不需要手动编辑 `config.json`、`cookies.json`。支持 macOS 和 Windows：

- **macOS**：`dist/YoudaoNotePull.app`（双击运行）和 `dist/YoudaoNotePull-macOS-<架构>.zip`
- **Windows**：`dist\YoudaoNotePull\YoudaoNotePull.exe` 和 `dist\YoudaoNotePull-Windows-<架构>.zip`

## 使用

1. 启动应用：
   - macOS：第一次打开未签名应用时右键 `YoudaoNotePull.app` →「打开」。
   - Windows：SmartScreen 拦截时点击“更多信息” → “仍要运行”。
2. 应用会启动本地服务并自动打开浏览器页面。
3. 在页面中粘贴浏览器请求头里的 `Cookie` 字符串验证登录。
4. 选择「单篇笔记」或「整个目录」，确认输出目录后开始导出。

所有本地数据都在用户主目录的 `.youdaonotepull/` 下（Windows 为 `%USERPROFILE%\.youdaonotepull\`）：

```text
~/.youdaonotepull/
├── config.json       # 输出目录、SM.MS Token、相对路径配置
├── cookies.json      # 有道云笔记 Cookie
└── logs/app.log      # 运行日志（自动轮转）
```

## 构建

**macOS（需要 Python 3）：**

```bash
make app
```

**Windows（PowerShell，需要 Python 3）：**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

构建环境放在 `.build-venv/`（已忽略提交）。完整说明见：

- [macOS 编译与使用说明](../doc/macos-webui.md)
- [Windows 编译与使用说明](../doc/windows-webui.md)

## 开发与测试

```bash
make run    # 使用当前 Python 环境启动本地 Web 界面
make test   # 运行测试
make app    # 创建 .build-venv 并打包 macOS 应用
make clean  # 清理构建产物
```

Windows 源码运行：

```powershell
.\.venv\Scripts\python.exe -m webui
.\.venv\Scripts\python.exe test\test.py
.\.venv\Scripts\python.exe test\test_webui.py
```

## 结构

```
webui/
├── main.py       # 启动参数、日志和本地服务
├── server.py     # 127.0.0.1 HTTP 服务与 JSON API
├── service.py    # 会话、配置、笔记树、导出任务
├── system.py     # 目录选择、文件管理器定位等平台适配
├── exporter.py   # 复用 core/pull.py 的导出与图片处理
├── notes.py      # 有道目录树遍历与元数据
├── storage.py    # ~/.youdaonotepull 配置与 Cookie 读写
├── paths.py      # 应用数据目录定位
├── static/       # 单页界面（HTML/CSS/JS，无外部 CDN 依赖）
└── entry.py      # PyInstaller 入口
```

Web 应用不改动原有 `core/`、`pull.py` 的行为，复用 `plugins/single_note` 的定位模块和原有下载、转换、图片迁移流程，便于跟进原仓库更新。
