import logging
import os
import sys

from plugins.single_note.config import get_options
from plugins.single_note.locator import NoteLocator, NoteLocatorError
from pull import FileActionEnum, YoudaoNotePull


class SingleNotePull(YoudaoNotePull):
    """复用原有导出流程，只增加单篇定位与强制更新能力"""

    def __init__(self, force=False):
        super().__init__()
        self.force = force

    def _get_file_action(self, local_file_path, modify_time) -> FileActionEnum:
        if self.force and os.path.exists(local_file_path):
            return FileActionEnum.UPDATE
        return super()._get_file_action(local_file_path, modify_time)

    def export_note(self, entry) -> None:
        """导出单篇笔记，输出位置与整目录导出保持一致"""
        if entry.relative_dir:
            local_dir = os.path.join(self.root_local_dir, entry.relative_dir).replace(
                "\\", "/"
            )
        else:
            local_dir = self.root_local_dir
        os.makedirs(local_dir, exist_ok=True)
        self._add_or_update_file(
            entry.file_id,
            entry.name,
            local_dir,
            entry.modify_time,
            entry.create_time,
        )


def is_single_note_config(config_dict) -> bool:
    return bool(
        str(config_dict.get("note", "")).strip()
        or str(config_dict.get("note_id", "")).strip()
    )


def run_if_requested() -> bool:
    """config.json 指定单篇笔记时接管导出"""
    puller = SingleNotePull()
    config_dict, error_msg = puller._covert_config()
    if error_msg:
        # 配置错误交由原 pull.py 的统一错误处理流程
        return False

    options, error_msg = get_options(config_dict)
    if error_msg:
        logging.info(error_msg)
        sys.exit(1)
    if not is_single_note_config(config_dict):
        return False
    puller.force = options.force

    ydnote_dir_id, error_msg = puller.get_ydnote_dir_id()
    if error_msg:
        logging.info(error_msg)
        sys.exit(1)

    locator = NoteLocator(puller.youdaonote_api)
    try:
        entry = locator.resolve(
            ydnote_dir_id, selector=options.note, note_id=options.note_id
        )
    except NoteLocatorError as err:
        logging.info(format(err))
        sys.exit(1)

    logging.info("已定位笔记「{}」（id: {}）".format(entry.relative_path, entry.file_id))
    logging.info("正在导出单篇笔记，请稍后 ...")
    puller.export_note(entry)
    return True
