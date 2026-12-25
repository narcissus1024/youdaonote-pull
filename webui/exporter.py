import logging
import os
import platform

from win32_setctime import setctime

from pull import FileActionEnum, FileType, YoudaoNotePull

DOCUMENT_SUFFIXES = (".md", ".note", ".clip", "")


class NoteExporter(YoudaoNotePull):
    """复用原有下载、转换、图片迁移流程，返回可供界面展示的结果"""

    def __init__(
        self,
        api,
        local_root_dir,
        smms_secret_token="",
        is_relative_path=True,
        force=False,
        skip_existing=False,
    ):
        super().__init__()
        self.youdaonote_api = api
        self.root_local_dir = local_root_dir
        self.smms_secret_token = smms_secret_token
        self.is_relative_path = is_relative_path
        self.force = force
        self.skip_existing = skip_existing

    def _get_file_action(self, local_file_path, modify_time) -> FileActionEnum:
        exists = os.path.exists(local_file_path)
        if self.skip_existing and exists:
            logging.info("此文件「%s」已存在，跳过", local_file_path)
            return FileActionEnum.CONTINUE
        if self.force and exists:
            return FileActionEnum.UPDATE
        return super()._get_file_action(local_file_path, modify_time)

    def local_dir_for(self, entry) -> str:
        if entry.relative_dir:
            path = os.path.join(self.root_local_dir, entry.relative_dir)
        else:
            path = self.root_local_dir
        return path.replace("\\", "/")

    def guess_local_path(self, entry) -> str:
        """不下载笔记内容时预估最终本地路径，用于导出前检测已存在文件"""
        file_name = self._optimize_file_name(entry.name)
        suffix = os.path.splitext(file_name)[1]
        local_dir = self.local_dir_for(entry)
        if suffix in DOCUMENT_SUFFIXES:
            file_name = "".join([os.path.splitext(file_name)[0], ".md"])
        return os.path.join(local_dir, file_name).replace("\\", "/")

    def export_entry(self, entry) -> dict:
        file_name = self._optimize_file_name(entry.name)
        suffix = os.path.splitext(file_name)[1]
        local_dir = self.local_dir_for(entry)
        original_file_path = os.path.join(local_dir, file_name).replace("\\", "/")
        local_file_path = self.guess_local_path(entry)
        try:
            os.makedirs(local_dir, exist_ok=True)
            file_type = self._judge_type(entry.file_id, suffix)
            if file_type != FileType.OTHER:
                local_file_path = os.path.join(
                    local_dir,
                    "".join([os.path.splitext(file_name)[0], ".md"]),
                ).replace("\\", "/")
            else:
                local_file_path = original_file_path

            action = self._get_file_action(local_file_path, entry.modify_time)
            if action == FileActionEnum.CONTINUE:
                return self._result("skipped", file_name, local_file_path)
            if action == FileActionEnum.UPDATE and os.path.exists(local_file_path):
                os.remove(local_file_path)

            self._pull_file(
                entry.file_id,
                original_file_path,
                local_file_path,
                file_type,
                suffix,
            )
            if not os.path.exists(local_file_path):
                raise RuntimeError("转换失败，未生成本地文件")
            os.utime(local_file_path, (entry.create_time, entry.modify_time))
            if platform.system() == "Windows":
                setctime(local_file_path, entry.create_time)
            status = "added" if action == FileActionEnum.ADD else "updated"
            return self._result(status, file_name, local_file_path)
        except Exception as error:
            logging.info("导出「%s」失败：%s", original_file_path, error)
            return self._result("failed", file_name, local_file_path, format(error))

    @staticmethod
    def _result(status, name, path, error="") -> dict:
        return {"name": name, "path": path, "status": status, "error": error}
