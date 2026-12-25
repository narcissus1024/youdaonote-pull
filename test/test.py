# -*- coding:utf-8 -*-

from __future__ import absolute_import

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, mock_open, patch

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))

from core.api import YoudaoNoteApi
from core.covert import JsonConvert, YoudaoNoteConvert
from plugins.single_note.config import get_options
from plugins.single_note.locator import (
    AmbiguousNoteError,
    NoteEntry,
    NoteLocator,
    NoteLocatorError,
    NoteNotFoundError,
)
from plugins.single_note.runner import (
    SingleNotePull,
    is_single_note_config,
    run_if_requested,
)
from pull import YoudaoNotePull

# 使用 test_cookies.json 作为 cookies 地址，避免 cookies.json 数据在运行测试用例时被错误覆盖
TEST_COOKIES_PATH = "test_cookies.json"


class MockResponse:
    def __init__(self, json_data, status_code):
        self.json_data = json_data
        self.status_code = status_code

    def json(self):
        return self.json_data


class YoudaoNoteApiTest(unittest.TestCase):
    """
    测试有道云笔记 API
    python test.py YoudaoNoteApiTest
    """

    # 使用 test_cookies.json 作为 cookies 地址，避免 cookies.json 数据在运行测试用例时被错误覆盖
    TEST_COOKIES_PATH = "test_cookies.json"

    def test_cookies_login(self):
        """
        测试 cookies 登录
        python test.py YoudaoNoteApiTest.test_cookies_login
        """

        # 如果 cookies 文件不存在。期待：登录失败
        youdaonote_api = YoudaoNoteApi(cookies_path=self.TEST_COOKIES_PATH)
        message = youdaonote_api.login_by_cookies()
        self.assertTrue("No such file or directory" in message)

        # 如果 cookies 格式不对（少了一个 [）。期待：登录失败
        cookies_json_str = """{
                "cookies": 
                    ["YNOTE_CSTK", "fPk5IkDg", ".note.youdao.com", "/"],
                    ["YNOTE_LOGIN", "3||1591964671668", ".note.youdao.com", "/"],
                    ["YNOTE_SESS", "***", ".note.youdao.com", "/"],
                }"""

        youdaonote_api = YoudaoNoteApi(cookies_path=self.TEST_COOKIES_PATH)
        with patch(
            "builtins.open", mock_open(read_data=cookies_json_str.encode("utf-8"))
        ):
            message = youdaonote_api.login_by_cookies()
            self.assertEqual(message, "转换「{}」为字典时出现错误".format(self.TEST_COOKIES_PATH))

        # 如果 cookies 格式正确，但少了 YNOTE_CSTK。期待：登录失败
        cookies_json_str = """{"cookies": [
                                    ["YNOTE_LOGIN", "3||1591964671668", ".note.youdao.com", "/"],
                                    ["YNOTE_SESS", "***", ".note.youdao.com", "/"]
                                ]}"""
        youdaonote_api = YoudaoNoteApi(cookies_path=self.TEST_COOKIES_PATH)
        with patch(
            "builtins.open", mock_open(read_data=cookies_json_str.encode("utf-8"))
        ):
            message = youdaonote_api.login_by_cookies()
            self.assertEqual(message, "YNOTE_CSTK 字段为空")

        # 如果 cookies 格式正确，并包含 YNOTE_CSTK。期待：登录成功
        cookies_json_str = """{"cookies": [
                                    ["YNOTE_CSTK", "fPk5IkDg", ".note.youdao.com", "/"],
                                    ["YNOTE_LOGIN", "3||1591964671668", ".note.youdao.com", "/"],
                                    ["YNOTE_SESS", "***", ".note.youdao.com", "/"]
                                ]}"""
        youdaonote_api = YoudaoNoteApi(cookies_path=self.TEST_COOKIES_PATH)
        with patch(
            "builtins.open", mock_open(read_data=cookies_json_str.encode("utf-8"))
        ):
            message = youdaonote_api.login_by_cookies()
            self.assertFalse(message)
            self.assertEqual(youdaonote_api.cstk, "fPk5IkDg")

    def test_get_root_dir_info_id(self):
        """
        测试获取有道云笔记根目录信息
        python test.py YoudaoNoteApiTest.test_get_root_dir_info_id
        """

        # 先 mock 登录一下
        youdaonote_api = YoudaoNoteApi(cookies_path=TEST_COOKIES_PATH)
        with patch(
            "pull.YoudaoNoteApi._covert_cookies",
            return_value=[["YNOTE_CSTK", "fPk5IkDg", ".note.youdao.com", "/"]],
        ):
            error_msg = youdaonote_api.login_by_cookies()
            self.assertFalse(error_msg)

        # 接口返回正常时。期待：根目录信息中有根目录 ID
        youdaonote_api.http_post = Mock(
            return_value=MockResponse(
                {"fileEntry": {"id": "test_root_id", "name": "ROOT"}}, 200
            )
        )
        root_dir_info = youdaonote_api.get_root_dir_info_id()
        self.assertEqual(root_dir_info["fileEntry"]["id"], "test_root_id")

    def test_get_dir_info_by_id(self):
        """
        测试根据目录 ID 获取目录下所有文件信息
        python test.py YoudaoNoteApiTest.test_get_dir_info_by_id
        """

        # 先 mock 登录一下
        youdaonote_api = YoudaoNoteApi(cookies_path=TEST_COOKIES_PATH)
        with patch(
            "pull.YoudaoNoteApi._covert_cookies",
            return_value=[["YNOTE_CSTK", "fPk5IkDg", ".note.youdao.com", "/"]],
        ):
            error_msg = youdaonote_api.login_by_cookies()
            self.assertFalse(error_msg)

        # 当目录 ID 存在时。期待获取正常
        youdaonote_api.http_get = Mock(
            return_value=MockResponse(
                {
                    "count": 2,
                    "entries": [
                        {
                            "fileEntry": {
                                "id": "test_dir_id",
                                "name": "test_dir",
                                "dir": True,
                            }
                        },
                        {
                            "fileEntry": {
                                "id": "test_note_id",
                                "name": "test_note",
                                "dir": False,
                            }
                        },
                    ],
                },
                200,
            )
        )
        dir_info = youdaonote_api.get_dir_info_by_id(dir_id="test_dir_id")
        self.assertEqual(dir_info["count"], 2)
        self.assertTrue(dir_info["entries"][0]["fileEntry"]["dir"])
        self.assertFalse(dir_info["entries"][1]["fileEntry"]["dir"])

    def test_get_file_by_id(self):
        """
        测试根据文件 ID 获取文件内容
        python test.py YoudaoNoteApiTest.test_get_file_by_id
        """

        # 先 mock 登录一下
        youdaonote_api = YoudaoNoteApi(cookies_path=TEST_COOKIES_PATH)
        with patch(
            "pull.YoudaoNoteApi._covert_cookies",
            return_value=[["YNOTE_CSTK", "fPk5IkDg", ".note.youdao.com", "/"]],
        ):
            error_msg = youdaonote_api.login_by_cookies()
            self.assertFalse(error_msg)

        # 当文件 ID 存在时。期待获取正常
        youdaonote_api.http_post = Mock(return_value=MockResponse({}, 200))
        file = youdaonote_api.get_file_by_id(file_id="test_note_id")
        self.assertTrue(file)


class YoudaoNoteCovert(unittest.TestCase):
    """
    python test.py YoudaoNoteCovert
    """

    def test_covert_xml_to_markdown_content(self):
        """
        测试 xml 转换 markdown
        python test.py YoudaoNoteCovert.test_covert_xml_to_markdown_content
        """
        content = YoudaoNoteConvert._covert_xml_to_markdown_content("test/test.note")
        with open("test/test.md", "rb") as f:
            content_target = f.read().decode()
        # CRLF => \r\n, LF => \n
        self.assertEqual(content.replace("\r\n", "\n"), content_target)

    def test_html_to_markdown(self):
        """
        测试 html 转换 markdown
        :return:
        """
        from markdownify import markdownify as md

        new_content = md(
            f"""<div><span style='color: rgb(68, 68, 68); line-height: 1.5; font-family: "Monaco","Consolas","Lucida Console","Courier New","serif"; font-size: 12px; background-color: rgb(247, 247, 247);'><a href="http://bbs.pcbeta.com/viewthread-1095891-1-1.html">http://bbs.pcbeta.com/viewthread-1095891-1-1.html</a></span></div>"""
        )
        expected_content = """<http://bbs.pcbeta.com/viewthread-1095891-1-1.html>"""
        self.assertEqual(new_content, expected_content)

    def test_covert_json_to_markdown_content(self):
        """
        测试 json 转换 markdown
        python test.py YoudaoNoteCovert.test_covert_json_to_markdown_content
        """
        content = YoudaoNoteConvert._covert_json_to_markdown_content("test/test.json")
        with open("test/test-json.md", "rb") as f:
            content_target = f.read().decode()
        # CRLF => \r\n, LF => \n
        self.assertEqual(content.replace("\r\n", "\n"), content_target)

    def test_covert_json_to_markdown_single_line(self):
        """
        测试 json 转换 markdown 单行富文本
        python test.py YoudaoNoteCovert.test_covert_json_to_markdown_single_line
        """
        line = YoudaoNoteConvert._covert_json_to_markdown_content(
            "test/test-convert.json"
        )
        with open("test/test-convert.md", "rb") as f:
            target = f.read().decode()
        # CRLF => \r\n, LF => \n
        self.assertEqual(line.replace("\r\n", "\n"), target)

    def test_covert_json_todo_and_ordered_list(self):
        """
        测试 JSON 待办复选框和有序列表序号
        """
        json_convert = JsonConvert()
        todo_unchecked = {
            "4": {"c": False},
            "5": [{"7": [{"8": "基础镜像"}]}],
        }
        todo_checked = {
            "4": {"c": True},
            "5": [{"7": [{"8": "已完成"}]}],
        }
        self.assertEqual(json_convert.convert_td_func(todo_unchecked), "- [ ] 基础镜像")
        self.assertEqual(json_convert.convert_td_func(todo_checked), "- [x] 已完成")

        old_list = {"lt": "ordered", "ll": 1, "li": "old"}
        first_old = {"4": old_list, "5": [{"7": [{"8": "旧列表 1"}]}]}
        second_old = {"4": dict(old_list), "5": [{"7": [{"8": "旧列表 2"}]}]}
        self.assertEqual(json_convert.convert_l_func(first_old), "1. 旧列表 1")
        self.assertEqual(json_convert.convert_l_func(second_old), "2. 旧列表 2")

        with_base_index_3 = {
            "4": {"lt": "ordered", "ll": 1, "li": "new1", "baseIndex": 3},
            "5": [{"7": [{"8": "检查结果"}]}],
        }
        with_base_index_4 = {
            "4": {"lt": "ordered", "ll": 1, "li": "new2", "baseIndex": 4},
            "5": [{"7": [{"8": "持久化配置"}]}],
        }
        self.assertEqual(json_convert.convert_l_func(with_base_index_3), "3. 检查结果")
        self.assertEqual(json_convert.convert_l_func(with_base_index_4), "4. 持久化配置")

        # 同一个 li 下 baseIndex 重复或倒退时依次递增
        duplicate_base_index = {
            "4": {"lt": "ordered", "ll": 1, "li": "dup", "baseIndex": 3},
            "5": [{"7": [{"8": "测试升级"}]}],
        }
        repeated_base_index = {
            "4": {"lt": "ordered", "ll": 1, "li": "dup", "baseIndex": 3},
            "5": [{"7": [{"8": "升级"}]}],
        }
        next_base_index = {
            "4": {"lt": "ordered", "ll": 1, "li": "dup", "baseIndex": 5},
            "5": [{"7": [{"8": "重启"}]}],
        }
        self.assertEqual(json_convert.convert_l_func(duplicate_base_index), "3. 测试升级")
        self.assertEqual(json_convert.convert_l_func(repeated_base_index), "4. 升级")
        self.assertEqual(json_convert.convert_l_func(next_base_index), "5. 重启")

        # 完整转换时同一个 JsonConvert 实例内计数应连续
        list_items = [
            dict(first_old, **{"6": "l"}),
            dict(second_old, **{"6": "l"}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            json_path = os.path.join(tmp, "note.json")
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump({"5": list_items}, f, ensure_ascii=False)
            content = YoudaoNoteConvert._covert_json_to_markdown_content(json_path)
        self.assertIn("1. 旧列表 1", content)
        self.assertIn("2. 旧列表 2", content)


class YoudaoNotePullTest(unittest.TestCase):
    TEST_CONFIG_PATH = "test_config.json"

    def test_covert_config_json(self):
        """
        测试 config.json 文件
        python test.py YoudaoNotePullTest.test_covert_config_json
        """
        youdaonote_pull = YoudaoNotePull()

        # 当格式错误时。期待：转换失败
        config_json_str = """
                "local_dir": "",
                "ydnote_dir": "",
                "smms_secret_token": "",
                "is_relative_path": true
            }
            """
        with patch(
            "builtins.open", mock_open(read_data=config_json_str.encode("utf-8"))
        ):
            config_dict, error_msg = youdaonote_pull._covert_config(
                self.TEST_CONFIG_PATH
            )
            self.assertFalse(config_dict)
            self.assertEqual(
                error_msg,
                "请检查「config.json」格式是否为 utf-8 格式的 json！建议使用 Sublime 编辑「config.json」",
            )

        # 当 key 被修改时。期待：转换失败
        config_json_str = """{
                        "local_dir": "",
                        "ydnote_dir": "",
                        "smms_secret_token2": "",
                        "is_relative_path": true
                    }
                    """
        with patch(
            "builtins.open", mock_open(read_data=config_json_str.encode("utf-8"))
        ):
            config_dict, error_msg = youdaonote_pull._covert_config(
                self.TEST_CONFIG_PATH
            )
            self.assertFalse(config_dict)
            self.assertEqual(
                error_msg,
                "请检查「config.json」是否包含必填 key：local_dir, ydnote_dir, smms_secret_token, is_relative_path；可选 key 为 note, note_id, force",
            )

        # 当格式正确时。期待：转换成功
        config_json_str = """{
                                "local_dir": "",
                                "ydnote_dir": "",
                                "smms_secret_token": "",
                                "is_relative_path": true
                            }
                            """
        with patch(
            "builtins.open", mock_open(read_data=config_json_str.encode("utf-8"))
        ):
            config_dict, error_msg = youdaonote_pull._covert_config(
                self.TEST_CONFIG_PATH
            )
            self.assertTrue(config_dict)
            self.assertEqual(len(config_dict), 4)

    def test_check_local_dir(self):
        """
        测试检查本地目录
        python test.py YoudaoNotePullTest.test_check_local_dir
        """
        youdaonote_pull = YoudaoNotePull()
        test_default_dir = "test/test_youdaonote"
        # local_dir_expect = os.path.join(os.getcwd(), test_default_dir).replace(
        #     "\\", "/"
        # )

        # 当不指定文件夹时。期待：当前目录新增 youdaonote 目录
        local_dir, error_msg = youdaonote_pull._check_local_dir(
            local_dir="", test_default_dir=test_default_dir
        )
        self.assertEqual(local_dir, "./test/test_youdaonote")
        self.assertTrue(os.path.exists(test_default_dir))
        self.assertEqual(error_msg, "")

        # 当指定文件不存在时。期待：创建文件夹
        local_dir, error_msg = youdaonote_pull._check_local_dir(local_dir="test/test")
        self.assertEqual(local_dir, "test/test")
        self.assertEqual(error_msg, "")

        # 当指定文件夹存在时。期待：正常
        local_dir, error_msg = youdaonote_pull._check_local_dir(
            local_dir=test_default_dir
        )
        self.assertEqual(local_dir, test_default_dir)
        self.assertEqual(error_msg, "")

        try:
            os.removedirs(test_default_dir)
        except:
            pass

    def test_get_dir_id(self):
        """
        测试获取有道云笔记目录 ID
        python test.py YoudaoNotePullTest.test_get_dir_id
        """

        # 先 mock 登录一下
        youdaonote_api = YoudaoNoteApi(cookies_path=TEST_COOKIES_PATH)
        with patch(
            "pull.YoudaoNoteApi._covert_cookies",
            return_value=[["YNOTE_CSTK", "fPk5IkDg", ".note.youdao.com", "/"]],
        ):
            error_msg = youdaonote_api.login_by_cookies()
            self.assertFalse(error_msg)

        youdaonote_pull = YoudaoNotePull()
        youdaonote_pull.youdaonote_api = youdaonote_api
        return_value_json = {
            "fileEntry": {"id": "test_root_id"},
            "entries": [
                {"fileEntry": {"id": "test_dir_id", "name": "test_dir"}},
                {"fileEntry": {"id": "test_dir_2_id", "name": "test_dir_2"}},
            ],
        }

        # 当不指定有道云笔记指定目录时。期待：返回根目录 ID
        youdaonote_api.http_post = Mock(
            return_value=MockResponse(return_value_json, 200)
        )
        dir_id, error_msg = youdaonote_pull._get_ydnote_dir_id(ydnote_dir="")
        self.assertEqual(dir_id, "test_root_id")

        # 指定目录、目录不存在时。期待：返回根目录 ID
        youdaonote_api.http_post = Mock(
            return_value=MockResponse(return_value_json, 200)
        )
        youdaonote_api.http_get = Mock(
            return_value=MockResponse(return_value_json, 200)
        )
        dir_id, error_msg = youdaonote_pull._get_ydnote_dir_id(ydnote_dir="test_dir_3")
        self.assertEqual(dir_id, "")
        self.assertEqual(error_msg, "有道云笔记指定顶层目录不存在")

        # 指定目录、目录存在时。期待：返回目录 ID
        youdaonote_api.http_post = Mock(
            return_value=MockResponse(return_value_json, 200)
        )
        youdaonote_api.http_get = Mock(
            return_value=MockResponse(return_value_json, 200)
        )
        dir_id, error_msg = youdaonote_pull._get_ydnote_dir_id(ydnote_dir="test_dir")
        self.assertEqual(dir_id, "test_dir_id")


class SingleNoteFakeResponse:
    def __init__(self, content=b"", status_code=200, content_type="", url=""):
        self.content = content
        self.status_code = status_code
        self.headers = {"Content-Type": content_type} if content_type else {}
        self.url = url


class SingleNoteFakeApi:
    def __init__(self, files=None, resources=None, tree=None):
        self.files = files if files is not None else {}
        self.resources = resources if resources is not None else {}
        self.tree = tree if tree is not None else {}
        self.file_calls = []
        self.resource_calls = []

    def get_file_by_id(self, file_id):
        self.file_calls.append(file_id)
        return SingleNoteFakeResponse(content=self.files[file_id])

    def http_get(self, url):
        self.resource_calls.append(url)
        return self.resources[url]

    def get_dir_info_by_id(self, dir_id):
        return {"entries": self.tree[dir_id]}


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 16


def _file_entry(file_id, name, modify_time=1, create_time=1):
    return {
        "fileEntry": {
            "id": file_id,
            "name": name,
            "dir": False,
            "modifyTimeForSort": modify_time,
            "createTimeForSort": create_time,
        }
    }


def _dir_entry(file_id, name):
    return {"fileEntry": {"id": file_id, "name": name, "dir": True}}


def _make_tree():
    return {
        "root": [_dir_entry("d_work", "工作"), _file_entry("n_root", "根目录笔记.md")],
        "d_work": [_dir_entry("d_2026", "2026"), _file_entry("n_weekly", "周报.note")],
        "d_2026": [
            _file_entry("n_weekly2", "周报.note"),
            _file_entry("n_unique", "总结.clip"),
        ],
    }


class SingleNoteConfigTest(unittest.TestCase):
    def test_core_config_accepts_optional_keys(self):
        config_json_str = """{
            "local_dir": "",
            "ydnote_dir": "",
            "smms_secret_token": "",
            "is_relative_path": true,
            "note": "工作/周报",
            "note_id": "",
            "force": true
        }"""
        with patch(
            "builtins.open", mock_open(read_data=config_json_str.encode("utf-8"))
        ):
            config_dict, error_msg = YoudaoNotePull()._covert_config("config.json")
        self.assertEqual(error_msg, "")
        self.assertEqual(config_dict["note"], "工作/周报")
        self.assertTrue(config_dict["force"])

    def test_core_config_rejects_unknown_key(self):
        config_json_str = """{
            "local_dir": "",
            "ydnote_dir": "",
            "smms_secret_token": "",
            "is_relative_path": true,
            "unknown": 1
        }"""
        with patch(
            "builtins.open", mock_open(read_data=config_json_str.encode("utf-8"))
        ):
            config_dict, error_msg = YoudaoNotePull()._covert_config("config.json")
        self.assertFalse(config_dict)
        self.assertIn("是否包含必填 key", error_msg)

    def test_get_options(self):
        config = {
            "local_dir": "",
            "ydnote_dir": "",
            "smms_secret_token": "",
            "is_relative_path": True,
            "note": " 配置笔记 ",
            "force": True,
        }
        options, error_msg = get_options(config)
        self.assertEqual(error_msg, "")
        self.assertEqual(options.note, "配置笔记")
        self.assertEqual(options.note_id, "")
        self.assertTrue(options.force)

        config_with_id = dict(config, note="", note_id=" WEB123 ")
        options, error_msg = get_options(config_with_id)
        self.assertEqual(error_msg, "")
        self.assertEqual(options.note, "")
        self.assertEqual(options.note_id, "WEB123")

    def test_get_options_validation(self):
        base = {
            "local_dir": "",
            "ydnote_dir": "",
            "smms_secret_token": "",
            "is_relative_path": True,
        }
        options, error_msg = get_options(base)
        self.assertEqual(error_msg, "")
        self.assertFalse(options.note or options.note_id)

        conflict = dict(base, note="a", note_id="b")
        _, error_msg = get_options(conflict)
        self.assertEqual(error_msg, "「note」和「note_id」不能同时填写，请二选一")

        bad_type = dict(base, note="a", force="yes")
        _, error_msg = get_options(bad_type)
        self.assertEqual(error_msg, "请检查「config.json」中「force」是否为 true 或 false")

        bad_note_type = dict(base, note=123)
        _, error_msg = get_options(bad_note_type)
        self.assertEqual(error_msg, "请检查「config.json」中「note」是否为字符串")


class SingleNoteLocatorTest(unittest.TestCase):
    def test_locate_by_path(self):
        locator = NoteLocator(SingleNoteFakeApi(tree=_make_tree()))
        entry = locator.resolve("root", selector="工作/2026/总结")
        self.assertEqual(entry.file_id, "n_unique")
        self.assertEqual(entry.relative_dir, "工作/2026")
        entry = locator.resolve("root", selector="工作/周报")
        self.assertEqual(entry.file_id, "n_weekly")
        entry = locator.resolve("root", selector="工作/2026/总结.md")
        self.assertEqual(entry.file_id, "n_unique")

    def test_locate_by_name_and_id(self):
        locator = NoteLocator(SingleNoteFakeApi(tree=_make_tree()))
        entry = locator.resolve("root", selector="总结")
        self.assertEqual(entry.file_id, "n_unique")
        entry = locator.resolve("root", note_id="n_weekly2")
        self.assertEqual(entry.relative_path, "工作/2026/周报.note")

        with self.assertRaises(AmbiguousNoteError) as context:
            locator.resolve("root", selector="周报")
        self.assertEqual(len(context.exception.candidates), 2)
        self.assertIn("note_id", format(context.exception))

        with self.assertRaises(NoteNotFoundError):
            locator.resolve("root", note_id="not_exist")
        with self.assertRaises(NoteNotFoundError):
            locator.resolve("root", selector="工作/不存在")
        with self.assertRaises(NoteLocatorError):
            locator.resolve("root")
        with self.assertRaises(NoteLocatorError):
            locator.resolve("root", selector="周报", note_id="WEB123")


class SingleNotePullTest(unittest.TestCase):
    @staticmethod
    def _build_puller(api, root_local_dir, force=False):
        puller = SingleNotePull(force=force)
        puller.youdaonote_api = api
        puller.root_local_dir = root_local_dir
        puller.smms_secret_token = ""
        puller.is_relative_path = True
        return puller

    def test_export_note_with_image_relative_link(self):
        image_url = "https://note.youdao.com/yws/res/1/a"
        note_content = "![图]({})\n".format(image_url).encode("utf-8")
        api = SingleNoteFakeApi(
            files={"n1": note_content},
            resources={
                image_url: SingleNoteFakeResponse(
                    content=PNG_BYTES, content_type="image/png", url=image_url
                )
            },
        )
        entry = NoteEntry("n1", "笔记.md", "工作", modify_time=1000, create_time=900)
        with tempfile.TemporaryDirectory() as tmp:
            puller = self._build_puller(api, tmp)
            puller.export_note(entry)
            md_path = os.path.join(tmp, "工作", "笔记.md")
            self.assertTrue(os.path.exists(md_path))
            with open(md_path, "rb") as f:
                content = f.read().decode("utf-8")
            self.assertIn("![图](images/a.png)", content)
            self.assertTrue(os.path.exists(os.path.join(tmp, "工作", "images", "a.png")))
            self.assertEqual(api.resource_calls, [image_url])

    def test_force_overrides_incremental_skip(self):
        api = SingleNoteFakeApi(files={"n_md": b"# cloud\n"})
        entry = NoteEntry("n_md", "周报.md", "", modify_time=1000, create_time=900)
        with tempfile.TemporaryDirectory() as tmp:
            local_path = os.path.join(tmp, "周报.md")
            with open(local_path, "wb") as f:
                f.write(b"# local\n")
            os.utime(local_path, (2000, 2000))

            self._build_puller(api, tmp, force=False).export_note(entry)
            self.assertEqual(api.file_calls, [])
            with open(local_path, "rb") as f:
                self.assertEqual(f.read(), b"# local\n")

            self._build_puller(api, tmp, force=True).export_note(entry)
            self.assertEqual(api.file_calls, ["n_md"])
            with open(local_path, "rb") as f:
                self.assertEqual(f.read(), b"# cloud\n")


class SingleNoteDispatchTest(unittest.TestCase):
    BASE_CONFIG = {
        "local_dir": "",
        "ydnote_dir": "",
        "smms_secret_token": "",
        "is_relative_path": True,
    }

    def test_is_single_note_config(self):
        self.assertTrue(is_single_note_config(dict(self.BASE_CONFIG, note=" 周报 ")))
        self.assertTrue(is_single_note_config(dict(self.BASE_CONFIG, note_id="WEB1")))
        self.assertFalse(
            is_single_note_config(dict(self.BASE_CONFIG, note="", note_id=""))
        )

    def test_run_if_requested_returns_false_without_note(self):
        config = dict(self.BASE_CONFIG, note="", note_id="", force=False)
        with patch(
            "pull.YoudaoNotePull._covert_config", return_value=(config, "")
        ), patch("pull.YoudaoNotePull.get_ydnote_dir_id") as get_dir_mock:
            self.assertFalse(run_if_requested())
            get_dir_mock.assert_not_called()

    def test_run_if_requested_exports_single_note(self):
        config = dict(self.BASE_CONFIG, note="周报", note_id="", force=True)
        entry = NoteEntry("n1", "周报.md", "工作", 1, 1)
        with patch(
            "pull.YoudaoNotePull._covert_config", return_value=(config, "")
        ), patch(
            "pull.YoudaoNotePull.get_ydnote_dir_id", return_value=("dir_id", "")
        ) as get_dir_mock, patch(
            "plugins.single_note.runner.NoteLocator.resolve", return_value=entry
        ) as resolve_mock, patch.object(
            SingleNotePull, "export_note"
        ) as export_mock:
            self.assertTrue(run_if_requested())
            get_dir_mock.assert_called_once_with()
            resolve_mock.assert_called_once_with("dir_id", selector="周报", note_id="")
            export_mock.assert_called_once_with(entry)


if __name__ == "__main__":
    unittest.main()
