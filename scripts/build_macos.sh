#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"
BUILD_VENV="${BUILD_VENV:-.build-venv}"
APP_NAME="${APP_NAME:-YoudaoNotePull}"

if [ ! -x "$BUILD_VENV/bin/pyinstaller" ]; then
    echo "[build] 创建构建环境：$BUILD_VENV"
    "$PYTHON" -m venv "$BUILD_VENV"
    "$BUILD_VENV/bin/python" -m pip install --upgrade pip
    "$BUILD_VENV/bin/python" -m pip install -r requirements.txt pyinstaller
fi

rm -rf build dist "$APP_NAME.spec"

"$BUILD_VENV/bin/pyinstaller" \
    --noconfirm \
    --clean \
    --windowed \
    --name "$APP_NAME" \
    --osx-bundle-identifier com.narcissus1024.youdaonotepull \
    --paths . \
    --add-data "webui/static:webui/static" \
    --hidden-import markdownify \
    webui/entry.py

APP_PATH="dist/$APP_NAME.app"
if [ ! -d "$APP_PATH" ]; then
    echo "[build] 构建失败：未找到 $APP_PATH" >&2
    exit 1
fi

ARCH="$(uname -m)"
ZIP_PATH="dist/$APP_NAME-macOS-$ARCH.zip"
(cd dist && zip -qry "$APP_NAME-macOS-$ARCH.zip" "$APP_NAME.app")

echo "[build] 应用：$APP_PATH"
echo "[build] 分发压缩包：$ZIP_PATH"
