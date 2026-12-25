import json
import logging
import mimetypes
import os
import secrets
import sys
import threading
import urllib.parse
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from webui.service import AppError, AppService

MAX_BODY_BYTES = 1024 * 1024

STATIC_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/static/app.js": "app.js",
    "/static/styles.css": "styles.css",
}


def find_static_dir() -> str:
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, "webui", "static"))
    candidates.append(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    )
    for path in candidates:
        if os.path.isdir(path):
            return path
    raise RuntimeError("找不到静态页面目录")


class LocalServer:
    def __init__(self, service=None, port=0, token=None):
        self.service = service or AppService()
        self.token = token or secrets.token_urlsafe(24)
        self.static_dir = find_static_dir()
        handler_cls = self._build_handler()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), handler_cls)
        self.port = self.httpd.server_address[1]
        self._closed = False

    @property
    def url(self) -> str:
        return "http://127.0.0.1:{}/?token={}".format(self.port, self.token)

    def _build_handler(self):
        owner = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "YoudaoNotePull"

            def log_message(self, fmt, *args):
                logging.getLogger("webui.http").debug(fmt, *args)

            def _send_json(self, status, payload):
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)

            def _send_error_json(self, status, message):
                self._send_json(status, {"error": message})

            def _read_json(self):
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    raise AppError("请求格式错误", 400)
                if length < 0 or length > MAX_BODY_BYTES:
                    raise AppError("请求过大", 413)
                raw = self.rfile.read(length) if length else b""
                if not raw:
                    return {}
                try:
                    data = json.loads(raw.decode("utf-8"))
                except Exception:
                    raise AppError("请求格式错误", 400)
                if not isinstance(data, dict):
                    raise AppError("请求格式错误", 400)
                return data

            def _check_token(self):
                if self.headers.get("X-App-Token") != owner.token:
                    raise AppError("未授权，请通过应用启动页面", 403)

            def _serve_static(self, path) -> bool:
                filename = STATIC_FILES.get(path)
                if not filename:
                    return False
                full_path = os.path.join(owner.static_dir, filename)
                try:
                    with open(full_path, "rb") as f:
                        data = f.read()
                except OSError:
                    self._send_error_json(404, "页面文件不存在")
                    return True
                content_type = (
                    mimetypes.guess_type(full_path)[0] or "application/octet-stream"
                )
                if filename.endswith(".html"):
                    content_type = "text/html; charset=utf-8"
                elif filename.endswith(".js"):
                    content_type = "application/javascript; charset=utf-8"
                elif filename.endswith(".css"):
                    content_type = "text/css; charset=utf-8"
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(data)
                return True

            def do_GET(self):
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                try:
                    if path == "/favicon.ico":
                        self.send_response(204)
                        self.end_headers()
                        return
                    if path in STATIC_FILES:
                        self._serve_static(path)
                        return
                    self._check_token()
                    if path == "/api/state":
                        self._send_json(200, owner.service.get_state())
                        return
                    if path == "/api/notes":
                        query = urllib.parse.parse_qs(parsed.query)
                        refresh = query.get("refresh", ["0"])[0] in ("1", "true")
                        self._send_json(200, owner.service.get_notes(refresh=refresh))
                        return
                    if path == "/api/config":
                        config = owner.service.config_store.load()
                        self._send_json(200, {"config": asdict(config)})
                        return
                    if path == "/api/logs":
                        query = urllib.parse.parse_qs(parsed.query)
                        lines = query.get("lines", ["200"])[0]
                        self._send_json(200, owner.service.tail_logs(lines))
                        return
                    if path.startswith("/api/export/"):
                        job_id = path.rsplit("/", 1)[-1]
                        self._send_json(200, owner.service.get_job(job_id))
                        return
                    self._send_error_json(404, "接口不存在")
                except AppError as err:
                    self._send_error_json(err.status, err.message)
                except Exception as err:
                    logging.exception("处理 GET %s 失败", path)
                    self._send_error_json(500, "服务器内部错误：{}".format(err))

            def do_POST(self):
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                try:
                    self._check_token()
                    data = self._read_json()
                    if path == "/api/login":
                        self._send_json(
                            200, owner.service.login(data.get("cookie", ""))
                        )
                        return
                    if path == "/api/logout":
                        self._send_json(200, owner.service.logout())
                        return
                    if path == "/api/config":
                        self._send_json(
                            200, {"config": owner.service.update_config(data)}
                        )
                        return
                    if path == "/api/choose-dir":
                        self._send_json(
                            200,
                            owner.service.choose_directory(
                                str(data.get("current_dir") or "")
                            ),
                        )
                        return
                    if path == "/api/export/precheck":
                        self._send_json(200, owner.service.precheck(data))
                        return
                    if path == "/api/export":
                        self._send_json(200, owner.service.start_export(data))
                        return
                    if path == "/api/reveal":
                        self._send_json(200, owner.service.reveal(data.get("path", "")))
                        return
                    if path == "/api/quit":
                        self._send_json(200, {"ok": True})
                        owner.shutdown()
                        return
                    self._send_error_json(404, "接口不存在")
                except AppError as err:
                    self._send_error_json(err.status, err.message)
                except Exception as err:
                    logging.exception("处理 POST %s 失败", path)
                    self._send_error_json(500, "服务器内部错误：{}".format(err))

        return Handler

    def start_background(self) -> threading.Thread:
        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        return thread

    def serve_forever(self):
        self.httpd.serve_forever()

    def shutdown(self):
        if not self._closed:
            self._closed = True
            threading.Thread(target=self.httpd.shutdown, daemon=True).start()

    def close(self):
        self.httpd.server_close()
