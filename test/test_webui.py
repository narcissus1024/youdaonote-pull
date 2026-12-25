# -*- coding:utf-8 -*-

import json
import os
import stat
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from types import SimpleNamespace
from unittest.mock import patch

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

from plugins.single_note.locator import NoteEntry
from webui.exporter import NoteExporter
from webui.notes import build_note_tree, collect_entries, find_entry_by_id, find_top_dir
from webui.paths import AppPaths
from webui.server import LocalServer
from webui.service import AppError, AppService
from webui.storage import (
    ConfigStore,
    CookieError,
    CookieStore,
    WebConfig,
    parse_cookie_header,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 16


class FakeResponse:
    def __init__(self, content=b"", status_code=200, content_type="", url=""):
        self.content = content
        self.status_code = status_code
        self.headers = {"Content-Type": content_type} if content_type else {}
        self.url = url


class FakeApi:
    def __init__(self, tree=None, files=None, resources=None):
        self.tree = tree if tree is not None else {}
        self.files = files if files is not None else {}
        self.resources = resources if resources is not None else {}
        self.file_calls = []
        self.resource_calls = []
        self.dir_calls = []

    def login_by_cookies(self):
        return ""

    def get_root_dir_info_id(self):
        return {"fileEntry": {"id": "root"}}

    def get_dir_info_by_id(self, dir_id):
        self.dir_calls.append(dir_id)
        return {"entries": self.tree[dir_id]}

    def get_file_by_id(self, file_id):
        self.file_calls.append(file_id)
        return FakeResponse(content=self.files[file_id])

    def http_get(self, url):
        self.resource_calls.append(url)
        return self.resources[url]


def make_file_entry(file_id, name, modify_time=10, create_time=5):
    return {
        "fileEntry": {
            "id": file_id,
            "name": name,
            "dir": False,
            "modifyTimeForSort": modify_time,
            "createTimeForSort": create_time,
        }
    }


def make_dir_entry(file_id, name):
    return {"fileEntry": {"id": file_id, "name": name, "dir": True}}


def make_tree():
    return {
        "root": [
            make_dir_entry("d_work", "工作"),
            make_file_entry("n_root", "根目录笔记.md"),
        ],
        "d_work": [
            make_dir_entry("d_2026", "2026"),
            make_file_entry("n_weekly", "周报.note"),
        ],
        "d_2026": [
            make_file_entry("n_s5000", "摩尔线程s5000适配.md"),
        ],
    }


def make_md_tree():
    return {
        "root": [make_dir_entry("d_work", "工作")],
        "d_work": [
            make_dir_entry("d_2026", "2026"),
            make_file_entry("n_weekly", "周报.md"),
        ],
        "d_2026": [
            make_file_entry("n_s5000", "摩尔线程s5000适配.md"),
        ],
    }


def wait_for_job(service, job_id, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = service.get_job(job_id)
        if job["status"] != "running":
            return job
        time.sleep(0.01)
    raise AssertionError("导出任务超时")


class PathsAndStorageTest(unittest.TestCase):
    def test_paths_are_under_home(self):
        with tempfile.TemporaryDirectory() as home:
            paths = AppPaths(home)
            self.assertEqual(paths.app_dir, os.path.join(home, ".youdaonotepull"))
            self.assertEqual(
                paths.config_file, os.path.join(paths.app_dir, "config.json")
            )
            self.assertEqual(
                paths.cookies_file, os.path.join(paths.app_dir, "cookies.json")
            )
            self.assertEqual(paths.log_file, os.path.join(paths.logs_dir, "app.log"))
            paths.ensure_dirs()
            self.assertTrue(os.path.isdir(paths.logs_dir))

    def test_config_store_save_load_and_permissions(self):
        with tempfile.TemporaryDirectory() as home:
            paths = AppPaths(home)
            paths.ensure_dirs()
            store = ConfigStore(paths)
            default = store.load()
            self.assertEqual(default.local_dir, os.path.join(home, "youdaonote"))

            saved = store.save(
                WebConfig(
                    local_dir="out",
                    smms_secret_token=" token ",
                    is_relative_path=False,
                )
            )
            self.assertEqual(saved.local_dir, os.path.join(home, "out"))
            self.assertEqual(saved.smms_secret_token, "token")
            self.assertFalse(saved.is_relative_path)
            self.assertEqual(store.load(), saved)
            self.assertEqual(stat.S_IMODE(os.stat(paths.config_file).st_mode), 0o600)

    def test_config_invalid_json_falls_back_to_default(self):
        with tempfile.TemporaryDirectory() as home:
            paths = AppPaths(home)
            paths.ensure_dirs()
            with open(paths.config_file, "w", encoding="utf-8") as f:
                f.write("{invalid")
            config = ConfigStore(paths).load()
            self.assertEqual(config.local_dir, paths.default_export_dir())

    def test_parse_cookie_header(self):
        cookies = parse_cookie_header(
            "Cookie: YNOTE_SESS=sess==; YNOTE_CSTK=cstk; " "YNOTE_LOGIN=login; OTHER=x"
        )
        self.assertEqual(cookies[0], ["YNOTE_CSTK", "cstk", ".note.youdao.com", "/"])
        self.assertEqual(cookies[1][0], "YNOTE_LOGIN")
        self.assertEqual(cookies[2], ["YNOTE_SESS", "sess==", ".note.youdao.com", "/"])
        self.assertNotIn("OTHER", [cookie[0] for cookie in cookies])

        with self.assertRaises(CookieError) as context:
            parse_cookie_header("YNOTE_CSTK=c; YNOTE_LOGIN=l")
        self.assertIn("YNOTE_SESS", str(context.exception))
        with self.assertRaises(CookieError):
            parse_cookie_header("   ")

    def test_cookie_store(self):
        with tempfile.TemporaryDirectory() as home:
            paths = AppPaths(home)
            paths.ensure_dirs()
            store = CookieStore(paths)
            self.assertFalse(store.exists())
            cookies = [["YNOTE_CSTK", "c", ".note.youdao.com", "/"]]
            store.write_cookies(cookies)
            self.assertTrue(store.exists())
            with open(paths.cookies_file, "r", encoding="utf-8") as f:
                self.assertEqual(json.load(f)["cookies"], cookies)
            self.assertEqual(stat.S_IMODE(os.stat(paths.cookies_file).st_mode), 0o600)
            store.delete()
            self.assertFalse(store.exists())


class NotesTest(unittest.TestCase):
    def test_build_tree_and_collect_entries(self):
        api = FakeApi(tree=make_tree())
        tree = build_note_tree(api, "root")
        self.assertEqual([d["name"] for d in tree["top_dirs"]], ["工作"])

        entries = collect_entries(tree["children"], "")
        self.assertEqual(
            [entry.relative_path for entry in entries],
            [
                "工作/2026/摩尔线程s5000适配.md",
                "工作/周报.note",
                "根目录笔记.md",
            ],
        )
        self.assertEqual(entries[1].relative_dir, "工作")

        entry = find_entry_by_id(tree, "n_s5000")
        self.assertEqual(entry.relative_dir, "工作/2026")

        work = find_top_dir(tree, "工作")
        scoped = collect_entries(work["children"], "")
        self.assertEqual(
            [(entry.relative_dir, entry.name) for entry in scoped],
            [("2026", "摩尔线程s5000适配.md"), ("", "周报.note")],
        )
        self.assertIsNone(find_top_dir(tree, "不存在"))


class NoteExporterTest(unittest.TestCase):
    def test_export_markdown_with_local_image(self):
        image_url = "https://note.youdao.com/yws/res/1/a"
        api = FakeApi(
            files={"n1": "![图]({})\n".format(image_url).encode("utf-8")},
            resources={
                image_url: FakeResponse(
                    content=PNG_BYTES, content_type="image/png", url=image_url
                )
            },
        )
        entry = NoteEntry("n1", "笔记.md", "工作", modify_time=1000, create_time=900)
        with tempfile.TemporaryDirectory() as tmp:
            result = NoteExporter(api, tmp).export_entry(entry)
            self.assertEqual(result["status"], "added")
            md_path = os.path.join(tmp, "工作", "笔记.md")
            self.assertEqual(result["path"], md_path.replace("\\", "/"))
            with open(md_path, "rb") as f:
                content = f.read().decode("utf-8")
            self.assertIn("![图](images/a.png)", content)
            self.assertTrue(os.path.exists(os.path.join(tmp, "工作", "images", "a.png")))
            self.assertEqual(api.resource_calls, [image_url])

    def test_incremental_skip_force_and_skip_existing(self):
        api = FakeApi(files={"n_md": b"# cloud\n"})
        entry = NoteEntry("n_md", "周报.md", "", modify_time=1000, create_time=900)
        with tempfile.TemporaryDirectory() as tmp:
            local_path = os.path.join(tmp, "周报.md")
            with open(local_path, "wb") as f:
                f.write(b"# local\n")
            os.utime(local_path, (2000, 2000))

            result = NoteExporter(api, tmp).export_entry(entry)
            self.assertEqual(result["status"], "skipped")
            self.assertEqual(api.file_calls, [])

            result = NoteExporter(api, tmp, force=True).export_entry(entry)
            self.assertEqual(result["status"], "updated")
            self.assertEqual(api.file_calls, ["n_md"])
            with open(local_path, "rb") as f:
                self.assertEqual(f.read(), b"# cloud\n")

            newer_entry = NoteEntry(
                "n_md2", "周报2.md", "", modify_time=9999999999, create_time=900
            )
            api.files["n_md2"] = b"# cloud2\n"
            local2 = os.path.join(tmp, "周报2.md")
            with open(local2, "wb") as f:
                f.write(b"# local2\n")
            result = NoteExporter(api, tmp, skip_existing=True).export_entry(
                newer_entry
            )
            self.assertEqual(result["status"], "skipped")

    def test_export_failure_is_reported(self):
        class FailingApi(FakeApi):
            def get_file_by_id(self, file_id):
                raise RuntimeError("download failed")

        entry = NoteEntry("n_bad", "失败.md", "", modify_time=1000, create_time=900)
        with tempfile.TemporaryDirectory() as tmp:
            result = NoteExporter(FailingApi(), tmp).export_entry(entry)
            self.assertEqual(result["status"], "failed")
            self.assertIn("download failed", result["error"])

    def test_guess_local_path(self):
        exporter = NoteExporter(FakeApi(), "/tmp/out")
        md_entry = NoteEntry("n1", "文档.note", "工作", 1, 1)
        other_entry = NoteEntry("n2", "附件.zip", "工作", 1, 1)
        self.assertEqual(exporter.guess_local_path(md_entry), "/tmp/out/工作/文档.md")
        self.assertEqual(exporter.guess_local_path(other_entry), "/tmp/out/工作/附件.zip")

    def test_windows_sets_creation_time(self):
        api = FakeApi(files={"n1": b"# windows\n"})
        entry = NoteEntry("n1", "笔记.md", "", modify_time=1000, create_time=900)
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "笔记.md").replace("\\", "/")
            with patch("webui.exporter.platform.system", return_value="Windows"), patch(
                "webui.exporter.setctime"
            ) as setctime:
                result = NoteExporter(api, tmp).export_entry(entry)
            self.assertEqual(result["status"], "added")
            setctime.assert_called_once_with(target, 900)


class AppServiceTest(unittest.TestCase):
    @staticmethod
    def _build_service(home, api):
        paths = AppPaths(home)
        return AppService(paths, api_factory=lambda cookies_path: api)

    def test_login_config_cache_and_logout(self):
        with tempfile.TemporaryDirectory() as home:
            output_dir = os.path.join(home, "out")
            api = FakeApi(tree=make_tree())
            service = self._build_service(home, api)

            state = service.get_state()
            self.assertFalse(state["logged_in"])
            self.assertEqual(state["login_error"], "尚未配置 Cookie")

            config = service.update_config(
                {
                    "local_dir": output_dir,
                    "smms_secret_token": "",
                    "is_relative_path": True,
                }
            )
            self.assertEqual(config["local_dir"], output_dir)

            service.login("YNOTE_CSTK=c; YNOTE_LOGIN=l; YNOTE_SESS=s")
            self.assertTrue(os.path.isfile(service.paths.cookies_file))
            state = service.get_state()
            self.assertTrue(state["logged_in"])
            self.assertEqual(state["data_dir"], os.path.join(home, ".youdaonotepull"))

            tree = service.get_notes()
            self.assertEqual(tree["top_dirs"][0]["name"], "工作")
            dir_call_count = len(api.dir_calls)
            service.get_notes()
            self.assertEqual(len(api.dir_calls), dir_call_count)
            service.get_notes(refresh=True)
            self.assertGreater(len(api.dir_calls), dir_call_count)

            service.logout()
            self.assertFalse(service.get_state()["logged_in"])
            self.assertFalse(os.path.exists(service.paths.cookies_file))

    def test_login_rejects_invalid_cookie(self):
        with tempfile.TemporaryDirectory() as home:
            service = self._build_service(home, FakeApi(tree=make_tree()))
            with self.assertRaises(AppError) as context:
                service.login("YNOTE_CSTK=c")
            self.assertEqual(context.exception.status, 400)
            self.assertFalse(os.path.exists(service.paths.cookies_file))

    def test_export_single_note_flow(self):
        image_url = "https://note.youdao.com/yws/res/1/a"
        api = FakeApi(
            tree=make_tree(),
            files={"n_root": "![图]({})\n".format(image_url).encode("utf-8")},
            resources={
                image_url: FakeResponse(
                    content=PNG_BYTES, content_type="image/png", url=image_url
                )
            },
        )
        with tempfile.TemporaryDirectory() as home:
            output_dir = os.path.join(home, "out")
            service = self._build_service(home, api)
            service.login("YNOTE_CSTK=c; YNOTE_LOGIN=l; YNOTE_SESS=s")
            payload = {
                "mode": "single",
                "note_id": "n_root",
                "local_dir": output_dir,
            }

            precheck = service.precheck(payload)
            self.assertEqual(precheck["total"], 1)
            self.assertEqual(precheck["conflicts"], [])

            job = wait_for_job(service, service.start_export(payload)["job_id"])
            self.assertEqual(job["status"], "done")
            self.assertEqual(job["summary"]["added"], 1)
            md_path = os.path.join(output_dir, "根目录笔记.md")
            self.assertTrue(os.path.exists(md_path))
            with open(md_path, "rb") as f:
                content = f.read().decode("utf-8")
            self.assertIn("![图](images/a.png)", content)
            self.assertTrue(os.path.exists(os.path.join(output_dir, "images", "a.png")))

            precheck = service.precheck(payload)
            self.assertEqual(precheck["conflicts"], [md_path.replace("\\", "/")])

            job = wait_for_job(
                service,
                service.start_export(dict(payload, skip_existing=True))["job_id"],
            )
            self.assertEqual(job["summary"]["skipped"], 1)

            api.files["n_root"] = b"updated\n"
            job = wait_for_job(
                service,
                service.start_export(dict(payload, force=True, skip_existing=False))[
                    "job_id"
                ],
            )
            self.assertEqual(job["summary"]["updated"], 1)
            with open(md_path, "rb") as f:
                self.assertEqual(f.read(), b"updated\n")

    def test_export_directory_mode(self):
        api = FakeApi(
            tree=make_md_tree(),
            files={"n_weekly": b"# weekly\n", "n_s5000": b"# s5000\n"},
        )
        with tempfile.TemporaryDirectory() as home:
            output_dir = os.path.join(home, "out")
            service = self._build_service(home, api)
            service.login("YNOTE_CSTK=c; YNOTE_LOGIN=l; YNOTE_SESS=s")
            payload = {
                "mode": "directory",
                "ydnote_dir": "工作",
                "local_dir": output_dir,
            }
            precheck = service.precheck(payload)
            self.assertEqual(precheck["total"], 2)
            job = wait_for_job(service, service.start_export(payload)["job_id"])
            self.assertEqual(job["summary"]["added"], 2)
            self.assertTrue(os.path.exists(os.path.join(output_dir, "周报.md")))
            self.assertTrue(
                os.path.exists(os.path.join(output_dir, "2026", "摩尔线程s5000适配.md"))
            )

    def test_reveal_restricts_to_output_directory(self):
        with tempfile.TemporaryDirectory() as home:
            output_dir = os.path.join(home, "out")
            os.makedirs(output_dir)
            target = os.path.join(output_dir, "笔记.md")
            with open(target, "w", encoding="utf-8") as f:
                f.write("x")
            service = self._build_service(home, FakeApi(tree=make_tree()))
            service.update_config({"local_dir": output_dir})
            with patch("webui.system.is_windows", return_value=False), patch(
                "webui.system.is_macos", return_value=True
            ), patch("webui.system.subprocess.Popen") as popen:
                service.reveal(target)
                popen.assert_called_once_with(["open", "-R", os.path.realpath(target)])
                with self.assertRaises(AppError) as context:
                    service.reveal(os.path.join(home, "other.md"))
                self.assertEqual(context.exception.status, 400)

    def test_reveal_uses_windows_explorer(self):
        with tempfile.TemporaryDirectory() as home:
            output_dir = os.path.join(home, "out")
            os.makedirs(output_dir)
            target = os.path.join(output_dir, "笔记.md")
            with open(target, "w", encoding="utf-8") as f:
                f.write("x")
            service = self._build_service(home, FakeApi(tree=make_tree()))
            service.update_config({"local_dir": output_dir})
            with patch("webui.system.is_windows", return_value=True), patch(
                "webui.system.subprocess.Popen"
            ) as popen:
                service.reveal(target)
                command = popen.call_args[0][0]
                self.assertIn("/select,", command)
                self.assertIn(os.path.realpath(target), command)
                popen.reset_mock()
                service.reveal(output_dir)
                popen.assert_called_once_with(
                    ["explorer", os.path.realpath(output_dir)]
                )

    def test_path_containment_rejects_sibling_prefix(self):
        self.assertTrue(AppService._is_path_within("/tmp/out/笔记.md", "/tmp/out"))
        self.assertFalse(AppService._is_path_within("/tmp/out-other/笔记.md", "/tmp/out"))
        self.assertTrue(AppService._is_path_within("/tmp/out", "/tmp/out"))

    def test_choose_directory_handles_success_and_cancel(self):
        with tempfile.TemporaryDirectory() as home:
            service = self._build_service(home, FakeApi(tree=make_tree()))
            success = SimpleNamespace(returncode=0, stdout="/tmp/out/\n", stderr="")
            with patch("webui.system.is_windows", return_value=False), patch(
                "webui.system.is_macos", return_value=True
            ), patch("webui.system.subprocess.run", return_value=success):
                self.assertEqual(
                    service.choose_directory(), {"path": "/tmp/out", "cancelled": False}
                )
            canceled = SimpleNamespace(
                returncode=1, stdout="", stderr="User canceled. (-128)"
            )
            with patch("webui.system.is_windows", return_value=False), patch(
                "webui.system.is_macos", return_value=True
            ), patch("webui.system.subprocess.run", return_value=canceled):
                self.assertEqual(
                    service.choose_directory(), {"path": "", "cancelled": True}
                )

    def test_choose_directory_windows(self):
        with tempfile.TemporaryDirectory() as home:
            service = self._build_service(home, FakeApi(tree=make_tree()))
            success = SimpleNamespace(
                returncode=0, stdout="C:\\Users\\demo\\导出\r\n", stderr=""
            )
            with patch("webui.system.is_windows", return_value=True), patch(
                "webui.system.subprocess.run", return_value=success
            ) as run:
                result = service.choose_directory("C:\\Users\\demo")
            self.assertEqual(
                result, {"path": "C:\\Users\\demo\\导出", "cancelled": False}
            )
            command = run.call_args[0][0]
            self.assertEqual(command[0], "powershell.exe")
            self.assertIn("-STA", command)
            self.assertEqual(
                run.call_args[1]["env"]["YDNOTE_INITIAL_DIR"], "C:\\Users\\demo"
            )

            canceled = SimpleNamespace(returncode=2, stdout="", stderr="")
            with patch("webui.system.is_windows", return_value=True), patch(
                "webui.system.subprocess.run", return_value=canceled
            ):
                self.assertEqual(
                    service.choose_directory(), {"path": "", "cancelled": True}
                )

            failed = SimpleNamespace(returncode=1, stdout="", stderr="boom")
            with patch("webui.system.is_windows", return_value=True), patch(
                "webui.system.subprocess.run", return_value=failed
            ):
                with self.assertRaises(AppError) as context:
                    service.choose_directory()
                self.assertEqual(context.exception.status, 500)
                self.assertIn("boom", context.exception.message)


class LocalServerTest(unittest.TestCase):
    @staticmethod
    def _request(url, method="GET", headers=None, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            url, data=data, method=method, headers=headers or {}
        )
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return (
                    response.status,
                    response.read().decode("utf-8"),
                    response.headers.get("Content-Type", ""),
                )
        except urllib.error.HTTPError as err:
            return (
                err.code,
                err.read().decode("utf-8"),
                err.headers.get("Content-Type", ""),
            )

    def test_static_and_api_token_check(self):
        with tempfile.TemporaryDirectory() as home:
            paths = AppPaths(home)
            service = AppService(
                paths, api_factory=lambda cookies_path: FakeApi(tree=make_tree())
            )
            server = LocalServer(service, port=0, token="test-token")
            server.start_background()
            try:
                base = "http://127.0.0.1:{}".format(server.port)
                status, body, content_type = self._request(base + "/")
                self.assertEqual(status, 200)
                self.assertIn("有道云笔记导出", body)
                self.assertIn("text/html", content_type)

                status, _, _ = self._request(base + "/static/app.js")
                self.assertEqual(status, 200)

                status, _, _ = self._request(base + "/api/state")
                self.assertEqual(status, 403)

                status, body, _ = self._request(
                    base + "/api/state", headers={"X-App-Token": "test-token"}
                )
                self.assertEqual(status, 200)
                payload = json.loads(body)
                self.assertFalse(payload["logged_in"])
                self.assertIn(payload["platform"], ("macos", "windows", "other"))
            finally:
                server.shutdown()
                time.sleep(0.05)
                server.close()


if __name__ == "__main__":
    unittest.main()
