"""Статический анализ: никогда не импортирует и не запускает код студента."""

import ast
import io
import stat
import tokenize
import zipfile
import zlib
from pathlib import PurePosixPath

from common.models import Check

MAX_FILES = 200
MAX_UNPACKED = 20 * 1024 * 1024
MAX_SOURCE = 1024 * 1024


def check(name: str, success: bool, message: str) -> Check:
    return Check(name=name, success=success, message=message)


def read_archive(data: bytes) -> dict[str, bytes]:
    result = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > MAX_FILES:
            raise ValueError(f"В архиве больше {MAX_FILES} элементов.")
        if sum(item.file_size for item in members) > MAX_UNPACKED:
            raise ValueError("Распакованный архив превышает 20 МиБ.")
        total = 0
        for item in members:
            name = item.filename
            path = PurePosixPath(name)
            mode = item.external_attr >> 16
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in name
                or ":" in name
                or stat.S_ISLNK(mode)
                or item.flag_bits & 1
            ):
                raise ValueError("Недопустимый путь, символическая ссылка или зашифрованный файл в ZIP.")
            if item.is_dir():
                continue
            normalized = path.as_posix()
            if normalized in result:
                raise ValueError("Архив содержит повторяющиеся имена файлов.")
            if item.file_size > MAX_SOURCE:
                raise ValueError("Один из файлов архива превышает 1 МиБ.")
            with archive.open(item) as stream:
                content = stream.read(MAX_SOURCE + 1)
            total += len(content)
            if len(content) > MAX_SOURCE or total > MAX_UNPACKED:
                raise ValueError("Превышен лимит распаковки.")
            result[normalized] = content
    return result


def analyze(data: bytes, filename: str) -> list[Check]:
    checks = [check("non_empty", bool(data), f"Размер артефакта: {len(data)} байт.")]
    if not data:
        return checks
    extension = PurePosixPath(filename).suffix.lower()
    if extension not in {".py", ".zip"}:
        return checks + [check("format", False, "Поддерживаются отдельный .py и ZIP с Python-проектом.")]
    if extension == ".zip":
        try:
            files = read_archive(data)
        except (
            ValueError,
            zipfile.BadZipFile,
            RuntimeError,
            NotImplementedError,
            OSError,
            EOFError,
            zlib.error,
        ) as exc:
            return checks + [check("archive", False, str(exc))]
        checks.append(check("archive", True, f"Архив проверен, файлов: {len(files)}. На диск не распаковывался."))
    else:
        if len(data) > MAX_SOURCE:
            return checks + [check("source_size", False, "Исходник превышает 1 МиБ.")]
        files = {filename: data}
    sources = {name: content for name, content in files.items() if name.lower().endswith(".py")}
    checks.append(check("python_sources", bool(sources), f"Python-файлов: {len(sources)}."))
    if not sources:
        return checks
    entry = extension == ".py" or any(
        PurePosixPath(name).name in {"main.py", "app.py", "__main__.py"} for name in sources
    )
    checks.append(check("entry_point", entry, "Точка входа: отдельный .py либо main.py, app.py, __main__.py в ZIP."))
    has_code = False
    for name, content in sorted(sources.items()):
        try:
            encoding, _ = tokenize.detect_encoding(io.BytesIO(content).readline)
            tree = ast.parse(content.decode(encoding), filename=name)
            has_code |= any(
                not (
                    isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                )
                for node in tree.body
            )
            checks.append(check("syntax", True, f"{name}: синтаксис корректен."))
        except (SyntaxError, UnicodeError, LookupError, ValueError, RecursionError) as exc:
            checks.append(check("syntax", False, f"{name}: {exc}"))
    checks.append(
        check("executable_statements", has_code, "Есть операторы Python, а не только комментарии или docstring.")
    )
    return checks
