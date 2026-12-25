# 有道云笔记导出 macOS 本地 Web 应用

无需安装 Python，也不需要手动编辑 `config.json`、`cookies.json`。构建完成后得到：

- `dist/YoudaoNotePull.app`：双击运行
- `dist/YoudaoNotePull-macOS-<架构>.zip`：用于分发

## 使用

1. 第一次打开未签名的应用：右键 `YoudaoNotePull.app` →「打开」。
2. 应用会启动本地服务并自动打开浏览器页面。
3. 在页面中粘贴浏览器请求头里的 `Cookie` 字符串验证登录。
4. 选择「单篇笔记」或「整个目录」，确认输出目录后开始导出。

所有本地数据都在 `~/.youdaonotepull/` 下：

```
~/.youdaonotepull/
├── config.json       # 输出目录、SM.MS Token、相对路径配置
├── cookies.json      # 有道云笔记 Cookie（权限 0600）
└── logs/app.log      # 运行日志（自动轮转）
```

## 开发与构建

需要本机有 Python 3（仅开发和构建时需要）：

```bash
make run    # 使用当前 Python 环境启动本地 Web 界面
make test   # 运行测试
make app    # 创建 .build-venv 并打包 macOS 应用
make clean  # 清理构建产物
```

`make app` 会调用 `scripts/build_macos.sh`，通过 PyInstaller 生成 `.app` 和 zip 压缩包，构建环境放在 `.build-venv/`（已忽略提交）。应用未签名，首次打开遇到 Gatekeeper 提示时使用右键 →「打开」。

## 结构

```
webui/
├── main.py       # 启动参数、日志和本地服务
├── server.py     # 127.0.0.1 HTTP 服务与 JSON API
├── service.py    # 会话、配置、笔记树、导出任务
├── exporter.py   # 复用 core/pull.py 的导出与图片处理
├── notes.py      # 有道目录树遍历与元数据
├── storage.py    # ~/.youdaonotepull 配置与 Cookie 读写
├── paths.py      # 应用数据目录定位
├── static/       # 单页界面（HTML/CSS/JS，无外部 CDN 依赖）
└── entry.py      # PyInstaller 入口
```

Web 应用不改动原有 `core/`、`pull.py` 的行为，复用 `plugins/single_note` 的定位模块和原有下载、转换、图片迁移流程，便于跟进原仓库更新。
