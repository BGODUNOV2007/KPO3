import io
import stat
import zipfile

import pytest

from analysis.checker import MAX_SOURCE, analyze


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as result:
        for name, content in files.items():
            result.writestr(name, content)
    return stream.getvalue()


def passed(data, filename="main.py"):
    return all(item.success for item in analyze(data, filename))


@pytest.mark.parametrize(
    "data", [b"print('hello')", b"raise RuntimeError('must never execute')", b"import nonexistent_library"]
)
def test_static_only(data):
    assert passed(data)


@pytest.mark.parametrize("data", [b"", b"# only comment", b"'docstring'", b"def wrong(:", b"\x00", b"\xff"])
def test_invalid_python(data):
    assert not passed(data)


def test_encoding_cookie():
    assert passed(b"# coding: cp1251\nprint('\xef\xf0\xe8\xe2\xe5\xf2')")


def test_uppercase_extension():
    assert passed(b"x = 1", "main.PY")


def test_nested_project():
    assert passed(archive({"project/main.py": b"print('ok')", "project/helper.py": b"x = 1"}), "project.zip")


@pytest.mark.parametrize(
    "files",
    [
        {"README.md": b"no code"},
        {"utils.py": b"x = 1"},
        {"main.py": b"x = 1", "utils.py": b"def broken(:"},
        {"../main.py": b"x = 1"},
        {"/main.py": b"x = 1"},
        {"C:\\main.py": b"x = 1"},
        {"main.py": b"#" * (MAX_SOURCE + 1)},
        {},
    ],
)
def test_bad_projects(files):
    assert not passed(archive(files), "submission.zip")


def test_invalid_zip_and_format():
    assert not passed(b"not a zip", "project.zip")
    assert not passed(b"hello", "project.txt")


def test_limits():
    assert not passed(b"#" * (MAX_SOURCE + 1))
    assert not passed(archive({f"{index}.py": b"x = 1" for index in range(201)}), "many.zip")
    assert not passed(archive({f"{index}.py": b"#" * MAX_SOURCE for index in range(21)}), "bomb.zip")


def test_symlink():
    info = zipfile.ZipInfo("main.py")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    assert not passed(archive({info: b"/etc/passwd"}), "link.zip")


def test_duplicate_paths():
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as result:
        result.writestr("main.py", "x = 1")
        result.writestr("./main.py", "x = 2")
    assert not passed(stream.getvalue(), "duplicate.zip")
