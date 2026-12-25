from dataclasses import dataclass
from typing import Iterator, List

import pull

NOTE_SUFFIXES = (".md", ".note", ".clip")
DIR_ENTRY_ERROR_MSG = "有道云笔记修改了接口地址，此脚本暂时不能使用！请提 issue"
_NAME_OPTIMIZER = pull.YoudaoNotePull()


@dataclass(frozen=True)
class NoteEntry:
    """有道云笔记中的一篇笔记（文件）元数据"""

    file_id: str
    name: str
    relative_dir: str
    modify_time: int
    create_time: int

    @property
    def relative_path(self) -> str:
        if not self.relative_dir:
            return self.name
        return "{}/{}".format(self.relative_dir, self.name)


class NoteLocatorError(Exception):
    """笔记定位失败"""


class NoteNotFoundError(NoteLocatorError):
    def __init__(self, selector):
        super().__init__("未找到笔记「{}」".format(selector))


class AmbiguousNoteError(NoteLocatorError):
    def __init__(self, selector, candidates):
        lines = [
            "笔记「{}」匹配到多篇，请在 config.json 中填写更完整的 note 路径或通过 note_id 指定：".format(selector)
        ]
        for entry in candidates:
            lines.append("  - {}（id: {}）".format(entry.relative_path, entry.file_id))
        super().__init__("\n".join(lines))
        self.candidates = candidates


def _optimize_file_name(name) -> str:
    # 复用核心的文件名清洗规则
    return _NAME_OPTIMIZER._optimize_file_name(name)


def _name_candidates(name) -> set:
    name = _optimize_file_name(name)
    if not name:
        return set()
    candidates = {name}
    lower_name = name.lower()
    for suffix in NOTE_SUFFIXES:
        if lower_name.endswith(suffix) and len(name) > len(suffix):
            candidates.add(name[: -len(suffix)])
    return candidates


def note_name_matches(cloud_name, selector) -> bool:
    return bool(_name_candidates(cloud_name) & _name_candidates(selector))


class NoteLocator:
    """把用户输入的路径、标题或 ID 解析为唯一一篇笔记"""

    def __init__(self, youdaonote_api):
        self.youdaonote_api = youdaonote_api

    def resolve(self, root_dir_id, selector="", note_id="") -> NoteEntry:
        selector = (selector or "").strip().replace("\\", "/")
        note_id = (note_id or "").strip()
        if selector and note_id:
            raise NoteLocatorError("「note」和「note_id」不能同时填写，请二选一")
        if note_id:
            return self._find_by_id(root_dir_id, note_id)
        if not selector:
            raise NoteLocatorError("未指定要导出的笔记")

        if "/" in selector:
            candidates = self._find_by_path(root_dir_id, selector)
        else:
            candidates = self._find_by_name(root_dir_id, selector)
        if not candidates:
            raise NoteNotFoundError(selector)
        if len(candidates) > 1:
            raise AmbiguousNoteError(selector, candidates)
        return candidates[0]

    def _iter_notes(self, dir_id, relative_dir="") -> Iterator[NoteEntry]:
        for entry in self._list_entries(dir_id):
            file_entry = entry["fileEntry"]
            if file_entry["dir"]:
                sub_dir = (
                    "{}/{}".format(relative_dir, file_entry["name"])
                    if relative_dir
                    else file_entry["name"]
                )
                yield from self._iter_notes(file_entry["id"], sub_dir)
            else:
                yield self._build_entry(file_entry, relative_dir)

    def _find_by_id(self, root_dir_id, note_id) -> NoteEntry:
        for entry in self._iter_notes(root_dir_id):
            if entry.file_id == note_id:
                return entry
        raise NoteNotFoundError(note_id)

    def _find_by_name(self, root_dir_id, selector) -> List[NoteEntry]:
        return [
            entry
            for entry in self._iter_notes(root_dir_id)
            if note_name_matches(entry.name, selector)
        ]

    def _find_by_path(self, root_dir_id, selector) -> List[NoteEntry]:
        parts = [part for part in selector.split("/") if part and part != "."]
        if not parts:
            return []
        dir_id = root_dir_id
        relative_parts = []
        for part in parts[:-1]:
            dir_entry = self._find_sub_dir(dir_id, part)
            if not dir_entry:
                return []
            relative_parts.append(dir_entry["name"])
            dir_id = dir_entry["id"]

        relative_dir = "/".join(relative_parts)
        matches = []
        for entry in self._list_entries(dir_id):
            file_entry = entry["fileEntry"]
            if file_entry["dir"]:
                continue
            if note_name_matches(file_entry["name"], parts[-1]):
                matches.append(self._build_entry(file_entry, relative_dir))
        return matches

    def _find_sub_dir(self, dir_id, part):
        entries = self._list_entries(dir_id)
        dirs = [entry["fileEntry"] for entry in entries if entry["fileEntry"]["dir"]]
        for file_entry in dirs:
            if file_entry["name"] == part:
                return file_entry
        optimized_part = _optimize_file_name(part)
        for file_entry in dirs:
            if _optimize_file_name(file_entry["name"]) == optimized_part:
                return file_entry
        return None

    def _list_entries(self, dir_id):
        dir_info = self.youdaonote_api.get_dir_info_by_id(dir_id)
        try:
            return dir_info["entries"]
        except KeyError:
            raise KeyError(DIR_ENTRY_ERROR_MSG)

    @staticmethod
    def _build_entry(file_entry, relative_dir) -> NoteEntry:
        return NoteEntry(
            file_id=file_entry["id"],
            name=file_entry["name"],
            relative_dir=relative_dir,
            modify_time=file_entry.get("modifyTimeForSort", 0),
            create_time=file_entry.get("createTimeForSort", 0),
        )
