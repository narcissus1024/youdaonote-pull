import copy
import logging
import os
import threading
import uuid
from dataclasses import asdict

from core.api import YoudaoNoteApi
from webui import system
from webui.exporter import NoteExporter
from webui.notes import build_note_tree, collect_entries, find_entry_by_id, find_top_dir
from webui.paths import AppPaths
from webui.storage import (
    ConfigStore,
    CookieError,
    CookieStore,
    WebConfig,
    parse_cookie_header,
)


class AppError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


class AppService:
    """本地 Web 界面的业务层：会话、配置、笔记树和导出任务"""

    def __init__(self, paths=None, api_factory=None):
        self.paths = paths or AppPaths()
        self.paths.ensure_dirs()
        self.config_store = ConfigStore(self.paths)
        self.cookie_store = CookieStore(self.paths)
        self._api_factory = api_factory or (
            lambda cookies_path: YoudaoNoteApi(cookies_path=cookies_path)
        )
        self._lock = threading.RLock()
        self._api = None
        self._root_dir_id = None
        self._tree = None
        self._job = None

    # ---------- 会话与登录 ----------

    def _create_logged_in_api(self, cookies_path):
        api = self._api_factory(cookies_path)
        try:
            error_msg = api.login_by_cookies()
        except Exception as err:
            raise AppError("读取 Cookie 失败：{}".format(err), 401)
        if error_msg:
            raise AppError(error_msg, 401)
        return api

    def _fetch_root_id(self, api) -> str:
        try:
            root_info = api.get_root_dir_info_id()
            root_id = root_info["fileEntry"]["id"]
        except Exception as err:
            logging.warning("验证有道云笔记登录状态失败：%s", err)
            raise AppError("无法连接有道云笔记或 Cookie 已过期，请重新导入 Cookie", 401)
        if not root_id:
            raise AppError("无法获取有道云笔记根目录，请重新导入 Cookie", 401)
        return root_id

    def try_init_session(self) -> str:
        """尝试用本地已保存的 Cookie 建立会话，返回错误信息"""
        with self._lock:
            if self._api is not None:
                return ""
            if not self.cookie_store.exists():
                return "尚未配置 Cookie"
            try:
                api = self._create_logged_in_api(self.paths.cookies_file)
                root_id = self._fetch_root_id(api)
            except AppError as err:
                return err.message
            self._api = api
            self._root_dir_id = root_id
            self._tree = None
            return ""

    def _require_api(self):
        error_msg = self.try_init_session()
        with self._lock:
            if error_msg or self._api is None:
                raise AppError(error_msg or "未登录", 401)
            return self._api

    def get_state(self) -> dict:
        login_error = self.try_init_session()
        with self._lock:
            config = self.config_store.load()
            return {
                "logged_in": self._api is not None,
                "login_error": "" if self._api is not None else login_error,
                "config": asdict(config),
                "data_dir": self.paths.app_dir,
                "log_file": self.paths.log_file,
                "platform": (
                    "windows"
                    if system.is_windows()
                    else "macos"
                    if system.is_macos()
                    else "other"
                ),
            }

    def login(self, cookie_header) -> dict:
        try:
            cookies = parse_cookie_header(cookie_header)
        except CookieError as err:
            raise AppError(str(err), 400)

        temp_path = self.paths.cookies_file + ".tmp"
        with self._lock:
            try:
                self.paths.ensure_dirs()
                self.cookie_store.write_cookies(cookies, temp_path)
                api = self._create_logged_in_api(temp_path)
                root_id = self._fetch_root_id(api)
                os.replace(temp_path, self.paths.cookies_file)
            except AppError:
                self._remove_file(temp_path)
                raise
            except Exception as err:
                self._remove_file(temp_path)
                raise AppError("保存 Cookie 失败：{}".format(err), 500)
            self._api = api
            self._root_dir_id = root_id
            self._tree = None
            logging.info("有道云笔记 Cookie 已更新")
        return {"logged_in": True}

    def logout(self) -> dict:
        with self._lock:
            self._api = None
            self._root_dir_id = None
            self._tree = None
            self.cookie_store.delete()
        return {"logged_in": False}

    @staticmethod
    def _remove_file(path):
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    # ---------- 配置 ----------

    def update_config(self, payload) -> dict:
        current = self.config_store.load()
        local_dir = payload.get("local_dir", current.local_dir)
        smms_token = payload.get("smms_secret_token", current.smms_secret_token)
        is_relative_path = payload.get("is_relative_path", current.is_relative_path)
        if not isinstance(smms_token, str):
            raise AppError("smms_secret_token 必须为字符串", 400)
        if not isinstance(is_relative_path, bool):
            raise AppError("is_relative_path 必须为布尔值", 400)
        try:
            config = self.config_store.save(
                WebConfig(
                    local_dir=str(local_dir),
                    smms_secret_token=smms_token,
                    is_relative_path=is_relative_path,
                )
            )
        except ValueError as err:
            raise AppError(str(err), 400)
        except OSError as err:
            raise AppError("保存配置失败：{}".format(err), 500)
        return asdict(config)

    def _prepare_config(self, payload) -> WebConfig:
        current = self.config_store.load()
        if "local_dir" in payload and payload["local_dir"] is not None:
            try:
                current = self.config_store.save(
                    WebConfig(
                        local_dir=str(payload["local_dir"]),
                        smms_secret_token=current.smms_secret_token,
                        is_relative_path=current.is_relative_path,
                    )
                )
            except ValueError as err:
                raise AppError(str(err), 400)
            except OSError as err:
                raise AppError("保存配置失败：{}".format(err), 500)
        self._ensure_output_dir(current.local_dir)
        return current

    @staticmethod
    def _ensure_output_dir(local_dir):
        if os.path.exists(local_dir) and not os.path.isdir(local_dir):
            raise AppError("输出路径不是目录：{}".format(local_dir), 400)
        try:
            os.makedirs(local_dir, exist_ok=True)
        except OSError as err:
            raise AppError("无法创建输出目录：{}".format(err), 400)

    # ---------- 笔记目录 ----------

    def get_notes(self, refresh=False) -> dict:
        api = self._require_api()
        with self._lock:
            if self._tree is not None and not refresh:
                return self._tree
        try:
            tree = build_note_tree(api, self._root_dir_id)
        except Exception as err:
            logging.warning("获取笔记目录失败：%s", err)
            raise AppError(
                "获取笔记目录失败：{}；请检查网络或重新导入 Cookie".format(err),
                502,
            )
        with self._lock:
            self._tree = tree
        return tree

    def _resolve_entries(self, payload):
        mode = payload.get("mode")
        if mode not in ("single", "directory"):
            raise AppError("不支持的导出模式", 400)
        tree = self.get_notes()

        if mode == "single":
            note_id = str(payload.get("note_id") or "").strip()
            if not note_id:
                raise AppError("请先选择一篇笔记", 400)
            entry = find_entry_by_id(tree, note_id)
            if entry is None:
                raise AppError("未找到所选笔记，请刷新目录后重试", 404)
            return [entry]

        ydnote_dir = str(payload.get("ydnote_dir") or "").strip()
        if not ydnote_dir:
            entries = collect_entries(tree["children"], "")
        else:
            node = find_top_dir(tree, ydnote_dir)
            if node is None:
                raise AppError("有道云笔记指定顶层目录不存在", 404)
            entries = collect_entries(node["children"], "")
        if not entries:
            raise AppError("所选目录下没有可导出的笔记", 400)
        return entries

    # ---------- 导出 ----------

    def precheck(self, payload) -> dict:
        with self._lock:
            config = self._prepare_config(payload)
            entries = self._resolve_entries(payload)
            api = self._require_api()
        exporter = NoteExporter(
            api,
            config.local_dir,
            smms_secret_token=config.smms_secret_token,
            is_relative_path=config.is_relative_path,
        )
        conflicts = []
        for entry in entries:
            path = exporter.guess_local_path(entry)
            if os.path.exists(path):
                conflicts.append(path)
        return {"total": len(entries), "conflicts": conflicts}

    def start_export(self, payload) -> dict:
        force = payload.get("force", False)
        skip_existing = payload.get("skip_existing", False)
        if not isinstance(force, bool) or not isinstance(skip_existing, bool):
            raise AppError("导出参数格式错误", 400)
        if force and skip_existing:
            raise AppError("force 与 skip_existing 不能同时使用", 400)

        with self._lock:
            if self._job and self._job["status"] == "running":
                raise AppError("已有导出任务正在进行，请稍候", 409)
            config = self._prepare_config(payload)
            entries = self._resolve_entries(payload)
            api = self._require_api()
            job = {
                "id": uuid.uuid4().hex,
                "status": "running",
                "mode": payload.get("mode"),
                "total": len(entries),
                "completed": 0,
                "results": [],
                "summary": {"added": 0, "updated": 0, "skipped": 0, "failed": 0},
                "output": config.local_dir,
                "error": "",
            }
            self._job = job

        logging.info("开始导出，共 %s 篇笔记，输出目录：%s", len(entries), config.local_dir)
        thread = threading.Thread(
            target=self._run_job,
            args=(job, api, entries, config, force, skip_existing),
            daemon=True,
        )
        thread.start()
        return {"job_id": job["id"]}

    def _run_job(self, job, api, entries, config, force, skip_existing):
        try:
            exporter = NoteExporter(
                api,
                config.local_dir,
                smms_secret_token=config.smms_secret_token,
                is_relative_path=config.is_relative_path,
                force=force,
                skip_existing=skip_existing,
            )
            for entry in entries:
                result = exporter.export_entry(entry)
                with self._lock:
                    job["results"].append(result)
                    job["completed"] += 1
                    status = result["status"]
                    if status in job["summary"]:
                        job["summary"][status] += 1
            with self._lock:
                job["status"] = "done"
            logging.info("导出完成：%s", job["summary"])
        except Exception as err:
            logging.exception("导出任务失败")
            with self._lock:
                job["status"] = "error"
                job["error"] = format(err)

    def get_job(self, job_id) -> dict:
        with self._lock:
            if not self._job or self._job["id"] != job_id:
                raise AppError("导出任务不存在", 404)
            return copy.deepcopy(self._job)

    # ---------- 系统集成操作 ----------

    def choose_directory(self, current_dir="") -> dict:
        try:
            return system.choose_directory(current_dir)
        except system.SystemIntegrationError as err:
            raise AppError("无法打开目录选择框：{}".format(err), 500)

    @staticmethod
    def _is_path_within(path, root) -> bool:
        normalized_path = os.path.normcase(os.path.normpath(path))
        normalized_root = os.path.normcase(os.path.normpath(root))
        if normalized_path == normalized_root:
            return True
        prefix = (
            normalized_root
            if normalized_root.endswith(os.sep)
            else normalized_root + os.sep
        )
        return normalized_path.startswith(prefix)

    def reveal(self, path) -> dict:
        path = str(path or "").strip()
        if not path:
            raise AppError("缺少要显示的路径", 400)
        path = os.path.abspath(os.path.expanduser(path))
        config = self.config_store.load()
        allowed_roots = [os.path.realpath(config.local_dir)]
        with self._lock:
            if self._job and self._job.get("output"):
                allowed_roots.append(os.path.realpath(self._job["output"]))
        real_path = os.path.realpath(path)
        if not any(self._is_path_within(real_path, root) for root in allowed_roots):
            raise AppError("只能打开输出目录内的文件", 400)
        if not os.path.exists(real_path):
            raise AppError("路径不存在", 404)
        try:
            system.reveal(real_path)
        except system.SystemIntegrationError as err:
            raise AppError("无法打开输出路径：{}".format(err), 500)
        return {"ok": True}

    def tail_logs(self, lines=200) -> dict:
        try:
            line_count = max(1, min(int(lines), 2000))
        except (TypeError, ValueError):
            line_count = 200
        try:
            with open(
                self.paths.log_file, "r", encoding="utf-8", errors="replace"
            ) as f:
                content = "".join(f.readlines()[-line_count:])
        except FileNotFoundError:
            content = ""
        return {"content": content}
