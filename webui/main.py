import argparse
import logging
import sys
import webbrowser
from logging.handlers import RotatingFileHandler

from webui.paths import AppPaths
from webui.server import LocalServer
from webui.service import AppService


def init_logging(log_file) -> None:
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    file_handler = RotatingFileHandler(
        log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)
    if sys.stdout is not None:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        root.addHandler(stream_handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description="有道云笔记本地导出界面")
    parser.add_argument("--port", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args(argv)

    paths = AppPaths()
    paths.ensure_dirs()
    init_logging(paths.log_file)

    service = AppService(paths)
    server = LocalServer(service, port=args.port)
    logger = logging.getLogger("webui")
    logger.info("本地服务已启动：http://127.0.0.1:%s", server.port)
    logger.info("配置与日志目录：%s", paths.app_dir)

    if not args.no_browser:
        try:
            webbrowser.open(server.url)
        except Exception:
            logger.exception("自动打开浏览器失败，请重新启动应用")
    elif sys.stdout is not None:
        print("本地访问地址：{}".format(server.url), flush=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
        logger.info("本地服务已关闭")
