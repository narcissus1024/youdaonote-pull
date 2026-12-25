import json
import logging
import os
import tempfile
from dataclasses import dataclass
from typing import List

REQUIRED_COOKIE_NAMES = ("YNOTE_CSTK", "YNOTE_LOGIN", "YNOTE_SESS")
COOKIE_DOMAIN = ".note.youdao.com"
COOKIE_PATH = "/"


@dataclass
class WebConfig:
    local_dir: str
    smms_secret_token: str = ""
    is_relative_path: bool = True


def write_private_json(path, data) -> None:
    """原子写入 JSON 文件，权限为 0600"""
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.chmod(temp_path, 0o600)
        os.replace(temp_path, path)
    except Exception:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise


class ConfigStore:
    def __init__(self, paths):
        self.paths = paths

    def default_config(self) -> WebConfig:
        return WebConfig(local_dir=self.paths.default_export_dir())

    def _normalize_local_dir(self, value) -> str:
        value = str(value or "").strip()
        if not value:
            return self.paths.default_export_dir()
        expanded = os.path.expanduser(value)
        if not os.path.isabs(expanded):
            expanded = os.path.join(self.paths.home, expanded)
        return os.path.normpath(expanded)

    def load(self) -> WebConfig:
        if not os.path.isfile(self.paths.config_file):
            return self.default_config()
        try:
            with open(self.paths.config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("配置内容不是 JSON 对象")
            smms_token = data.get("smms_secret_token", "")
            if not isinstance(smms_token, str):
                raise ValueError("smms_secret_token 必须为字符串")
            is_relative_path = data.get("is_relative_path", True)
            if not isinstance(is_relative_path, bool):
                raise ValueError("is_relative_path 必须为布尔值")
            return WebConfig(
                local_dir=self._normalize_local_dir(data.get("local_dir", "")),
                smms_secret_token=smms_token.strip(),
                is_relative_path=is_relative_path,
            )
        except Exception as err:
            logging.warning("读取配置失败，将使用默认配置：%s", err)
            return self.default_config()

    def save(self, config: WebConfig) -> WebConfig:
        if not isinstance(config.is_relative_path, bool):
            raise ValueError("is_relative_path 必须为布尔值")
        normalized = WebConfig(
            local_dir=self._normalize_local_dir(config.local_dir),
            smms_secret_token=str(config.smms_secret_token or "").strip(),
            is_relative_path=config.is_relative_path,
        )
        write_private_json(
            self.paths.config_file,
            {
                "local_dir": normalized.local_dir,
                "smms_secret_token": normalized.smms_secret_token,
                "is_relative_path": normalized.is_relative_path,
            },
        )
        return normalized


class CookieError(ValueError):
    pass


def parse_cookie_header(header: str) -> List[list]:
    """将浏览器请求头中的 Cookie 字符串转换为 cookies.json 的 cookies 列表"""
    header = (header or "").strip()
    if not header:
        raise CookieError("请粘贴 Cookie 字符串")
    if header.lower().startswith("cookie:"):
        header = header.split(":", 1)[1].strip()

    values = {}
    for part in header.split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if name:
            values[name] = value

    missing = [name for name in REQUIRED_COOKIE_NAMES if not values.get(name)]
    if missing:
        raise CookieError("缺少必要的 Cookie 字段：{}".format("、".join(missing)))

    ordered_names = list(REQUIRED_COOKIE_NAMES)
    ordered_names.extend(
        sorted(
            name
            for name in values
            if name not in REQUIRED_COOKIE_NAMES and name.startswith("YNOTE_")
        )
    )
    return [[name, values[name], COOKIE_DOMAIN, COOKIE_PATH] for name in ordered_names]


class CookieStore:
    def __init__(self, paths):
        self.paths = paths

    def exists(self) -> bool:
        return os.path.isfile(self.paths.cookies_file)

    def write_cookies(self, cookies, path=None) -> None:
        write_private_json(path or self.paths.cookies_file, {"cookies": cookies})

    def delete(self) -> None:
        if self.exists():
            os.remove(self.paths.cookies_file)
