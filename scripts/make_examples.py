from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def main():
    samples = {
        "good.zip": {"demo/main.py": (EXAMPLES / "good.py").read_bytes(), "demo/README.md": b"Demo project"},
        "readme_only.zip": {"README.md": b"There is no code here."},
        "syntax_error.zip": {"main.py": b"def broken(:\n    pass\n"},
    }
    for name, files in samples.items():
        with ZipFile(EXAMPLES / name, "w", ZIP_DEFLATED) as archive:
            for path, content in files.items():
                archive.writestr(path, content)


if __name__ == "__main__":
    main()
