PYTHON ?= python3
APP_NAME ?= YoudaoNotePull
BUILD_VENV ?= .build-venv
DIST_APP := dist/$(APP_NAME).app

.PHONY: help run test app clean

help:
	@echo "make run    启动本地 Web 界面（使用当前 Python 环境）"
	@echo "make test   运行单元测试"
	@echo "make app    构建 macOS 应用 dist/$(APP_NAME).app 和 zip 分发包"
	@echo "make clean  清理构建产物"
	@echo "Windows 构建：powershell -ExecutionPolicy Bypass -File scripts/build_windows.ps1"

run:
	$(PYTHON) -m webui

test:
	$(PYTHON) test/test.py
	$(PYTHON) test/test_webui.py

app:
	PYTHON=$(PYTHON) BUILD_VENV=$(BUILD_VENV) APP_NAME=$(APP_NAME) ./scripts/build_macos.sh

clean:
	rm -rf build dist $(APP_NAME).spec
