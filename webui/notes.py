from typing import Dict, List, Optional

from plugins.single_note.locator import NoteEntry

DIR_ENTRY_ERROR_MSG = "有道云笔记修改了接口地址，此脚本暂时不能使用！请提 issue"


def _dir_entries(dir_info) -> list:
    try:
        return dir_info["entries"]
    except (KeyError, TypeError):
        raise ValueError(DIR_ENTRY_ERROR_MSG)


def build_note_entry(file_entry, relative_dir) -> NoteEntry:
    return NoteEntry(
        file_id=file_entry["id"],
        name=file_entry["name"],
        relative_dir=relative_dir,
        modify_time=file_entry.get("modifyTimeForSort", 0),
        create_time=file_entry.get("createTimeForSort", 0),
    )


def fetch_children(api, dir_id, relative_dir="") -> List[Dict]:
    """递归获取目录下的目录树节点，只请求元数据，不下载笔记内容"""
    nodes = []
    for entry in _dir_entries(api.get_dir_info_by_id(dir_id)):
        file_entry = entry["fileEntry"]
        name = file_entry["name"]
        if file_entry["dir"]:
            child_relative = (
                "{}/{}".format(relative_dir, name) if relative_dir else name
            )
            nodes.append(
                {
                    "id": file_entry["id"],
                    "name": name,
                    "dir": True,
                    "path": child_relative,
                    "children": fetch_children(api, file_entry["id"], child_relative),
                }
            )
        else:
            note = build_note_entry(file_entry, relative_dir)
            nodes.append(
                {
                    "id": note.file_id,
                    "file_id": note.file_id,
                    "name": note.name,
                    "dir": False,
                    "path": note.relative_path,
                    "relative_dir": relative_dir,
                    "modify_time": note.modify_time,
                    "create_time": note.create_time,
                }
            )
    return nodes


def build_note_tree(api, root_id) -> Dict:
    children = fetch_children(api, root_id, "")
    top_dirs = [
        {"id": node["id"], "name": node["name"]} for node in children if node["dir"]
    ]
    return {"root_id": root_id, "children": children, "top_dirs": top_dirs}


def collect_entries(nodes, relative_dir="") -> List[NoteEntry]:
    entries = []
    for node in nodes:
        if node["dir"]:
            child_relative = (
                "{}/{}".format(relative_dir, node["name"])
                if relative_dir
                else node["name"]
            )
            entries.extend(collect_entries(node["children"], child_relative))
        else:
            entries.append(
                NoteEntry(
                    file_id=node["file_id"],
                    name=node["name"],
                    relative_dir=relative_dir,
                    modify_time=node["modify_time"],
                    create_time=node["create_time"],
                )
            )
    return entries


def find_entry_by_id(tree, file_id) -> Optional[NoteEntry]:
    for entry in collect_entries(tree["children"], ""):
        if entry.file_id == file_id:
            return entry
    return None


def find_top_dir(tree, name) -> Optional[Dict]:
    for node in tree["children"]:
        if node["dir"] and node["name"] == name:
            return node
    return None
