"""Build the portable Windows x64 archive from an official CPython runtime."""

import argparse
import os
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / "engine"
RUNTIME_FILES = {"LICENSE.txt", "python312.zip", "python312._pth", "python.exe",
                 "pythonw.exe", "python3.dll", "python312.dll"}


def stage_runtime(source, target):
    if not all((source / name).is_file() for name in RUNTIME_FILES):
        raise ValueError("Use the extracted official CPython 3.12 Windows x64 embeddable package.")
    target.mkdir()
    for file in source.iterdir():
        if file.is_file() and (file.name in RUNTIME_FILES or file.suffix.lower() in {".dll", ".pyd"}):
            shutil.copyfile(file, target / file.name)

def write_keepaside_icon(target):
    """Write an opaque 32-bit Windows icon using the Keepaside mark."""
    size = 48
    pixels = bytearray()
    for row in range(size - 1, -1, -1):
        y = row / size
        for column in range(size):
            x = column / size
            shelf = 0.27 < x < 0.73 and 0.60 < y < 0.68
            bar = 0.33 < x < 0.42 and 0.37 < y < 0.61
            fold = 0.44 < x < 0.67 and abs(y - (0.57 - (x - 0.44) * 0.87)) < 0.046
            pixels.extend((187, 234, 221, 255) if shelf or bar or fold else (35, 42, 16, 255))
    mask = bytes(((size + 31) // 32) * 4 * size)
    bitmap = struct.pack("<IIIHHIIIIII", 40, size, size * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    payload = bitmap + pixels + mask
    directory = struct.pack("<3H4B2H2I", 0, 1, 1, size, size, 0, 0, 1, 32, len(payload), 22)
    target.write_bytes(directory + payload)


def stage_app(target, runtime, compiler):
    (target / "engine").mkdir(parents=True)
    (target / "web").mkdir()
    for name in ("desktop.py", "Launcher.cs"):
        shutil.copyfile(ROOT / name, target / name)
    for name in ("logic.py", "storage.py"):
        shutil.copyfile(ENGINE / name, target / "engine" / name)
    for name in ("index.html", "app.css", "app.js"):
        shutil.copyfile(ROOT / "web" / name, target / "web" / name)
    icon = target / "web" / "Keepaside.ico"
    write_keepaside_icon(icon)
    shutil.copyfile(ROOT / "WINDOWS.md", target / "README.md")
    stage_runtime(runtime, target / "runtime")
    subprocess.run([str(compiler), "/nologo", "/target:winexe", "/platform:x64",
                    "/reference:System.Windows.Forms.dll",
                    "/win32icon:" + str(icon),
                    "/out:" + str(target / "Keepaside.exe"), str(target / "Launcher.cs")],
                   cwd=target, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--python-runtime", required=True, type=Path)
    parser.add_argument("--compiler", type=Path, default=Path(os.environ.get("WINDIR", r"C:\Windows")) /
                        "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe")
    parser.add_argument("--output", type=Path, default=ROOT / "Keepaside-Windows-x64.zip")
    args = parser.parse_args()
    output = args.output.resolve()
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".spendsense-build-") as stage:
        folder = Path(stage) / "Keepaside"
        stage_app(folder, args.python_runtime.resolve(), args.compiler.resolve())
        subprocess.run([str(folder / "runtime" / "python.exe"), "-B", "-c",
                        "import ctypes,http.server,ssl,hashlib,decimal,sys; assert sys.maxsize > 2**32; "
                        "assert hashlib.pbkdf2_hmac('sha256',b'example',b'sample',2)"],
                       cwd=folder, check=True)
        partial = Path(stage) / output.name
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=7) as archive:
            for file in sorted(folder.rglob("*")):
                if file.is_file():
                    archive.write(file, "Keepaside/" + file.relative_to(folder).as_posix())
        with zipfile.ZipFile(partial) as archive:
            assert archive.testzip() is None
        os.replace(partial, output)
    print(output)


if __name__ == "__main__":
    main()
