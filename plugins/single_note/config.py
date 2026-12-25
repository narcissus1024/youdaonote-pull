from dataclasses import dataclass
from typing import Tuple


@dataclass
class SingleNoteOptions:
    note: str = ""
    note_id: str = ""
    force: bool = False


def get_options(config_dict) -> Tuple[SingleNoteOptions, str]:
    """从 config.json 读取单篇导出配置"""
    for key in ("note", "note_id"):
        if key in config_dict and not isinstance(config_dict[key], str):
            return (
                SingleNoteOptions(),
                "请检查「config.json」中「{}」是否为字符串".format(key),
            )
    if "force" in config_dict and not isinstance(config_dict["force"], bool):
        return (
            SingleNoteOptions(),
            "请检查「config.json」中「force」是否为 true 或 false",
        )

    options = SingleNoteOptions(
        note=config_dict.get("note", "").strip(),
        note_id=config_dict.get("note_id", "").strip(),
        force=config_dict.get("force", False),
    )
    if options.note and options.note_id:
        return options, "「note」和「note_id」不能同时填写，请二选一"
    return options, ""
