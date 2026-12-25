import os

APP_DIR_NAME = ".youdaonotepull"


class AppPaths:
    """应用数据目录，所有配置、Cookie、日志统一放在 ~/.youdaonotepull 下"""

    def __init__(self, home=None):
        self.home = os.path.abspath(os.path.expanduser(home or "~"))
        self.app_dir = os.path.join(self.home, APP_DIR_NAME)
        self.config_file = os.path.join(self.app_dir, "config.json")
        self.cookies_file = os.path.join(self.app_dir, "cookies.json")
        self.logs_dir = os.path.join(self.app_dir, "logs")
        self.log_file = os.path.join(self.logs_dir, "app.log")

    def ensure_dirs(self):
        os.makedirs(self.app_dir, mode=0o700, exist_ok=True)
        os.makedirs(self.logs_dir, mode=0o700, exist_ok=True)

    def default_export_dir(self):
        documents_dir = os.path.join(self.home, "Documents")
        if os.path.isdir(documents_dir):
            return os.path.join(documents_dir, "youdaonote")
        return os.path.join(self.home, "youdaonote")
