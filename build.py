"""Build and smoke-test the Windows release without local absolute paths."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib.metadata import distribution
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
BACKEND_VERSION = "0.12.1"
BACKEND_NAME = f"M-Flasher-{BACKEND_VERSION}-windows.zip"
BACKEND_URL = f"https://github.com/jvitkauskas/m-flasher/releases/download/v{BACKEND_VERSION}/{BACKEND_NAME}"
BACKEND_SHA256 = "a4d6ad803014a08e15350f680e6e01c7e23947f905a82a8f958f09642b63804b"
UPSTREAM = f"https://raw.githubusercontent.com/jvitkauskas/m-flasher/v{BACKEND_VERSION}/"
APP = "FM1 Installer"
ZIP_NAME = "FM1-Installer-Windows-x64.zip"


def download(url):
    with urlopen(url, timeout=60) as response:
        return response.read()


def python(*args):
    subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-zip", type=Path, help="Use an already downloaded upstream archive")
    args = parser.parse_args()
    if sys.platform != "win32" or sys.maxsize <= 2**32 or sys.version_info[:2] != (3, 11):
        parser.error("Build on Windows x64 with Python 3.11.")
    build = ROOT / ".build"
    build.mkdir(exist_ok=True)
    backend = build / "M-Flasher.exe"
    upstream_zip = args.backend_zip or build / BACKEND_NAME
    if not upstream_zip.exists() and not args.backend_zip:
        upstream_zip.write_bytes(download(BACKEND_URL))
    if sha256(upstream_zip.read_bytes()).hexdigest() != BACKEND_SHA256:
        raise ValueError("M-Flasher archive failed SHA-256 verification")
    with ZipFile(upstream_zip) as upstream:
        backend.write_bytes(upstream.read("M-Flasher.exe"))
        backend_license = upstream.read("LICENSE")
    python("-m", "unittest", "-v")
    python("-m", "PyInstaller", "--noconfirm", "--windowed", "--onedir",
           "--exclude-module", "pkg_resources", "--exclude-module", "setuptools",
           "--name", APP, "--distpath", build / "app", "--workpath", build / "tmp",
           "--specpath", build, "--add-data", f"{ROOT / 'previews.json'}:.",
           "--add-data", f"{backend}:backend", ROOT / "app.py")

    stage = build / "app" / APP
    for name in ("README.md", "LICENSE", "THIRD_PARTY.md", "CHANGELOG.md"):
        shutil.copyfile(ROOT / name, stage / name)
    notices = stage / "licenses"
    notices.mkdir()
    (notices / "M-Flasher-LICENSE.txt").write_bytes(backend_license)
    for name in ("Pillow", "PyInstaller"):
        metadata = distribution(name)
        for file in metadata.files:
            if file.name.lower().startswith(("license", "copying")) and ".dist-info" in str(file):
                shutil.copyfile(metadata.locate_file(file), notices / f"{name}-{file.name}")
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", notices / "Python-LICENSE.txt")
    remote = {
        "M-Flasher-NOTICE.md": UPSTREAM + "data/NOTICE.md",
        "M-Flasher-Fonts.md": UPSTREAM + "assets/README.md",
        "Tcl-license.terms": "https://raw.githubusercontent.com/tcltk/tcl/core-8-6-branch/license.terms",
        "Tk-license.terms": "https://raw.githubusercontent.com/tcltk/tk/core-8-6-branch/license.terms",
    }
    for font in ("BarlowCondensed", "IBMPlexMono", "Saira", "ShareTechMono", "VT323"):
        remote[f"OFL-{font}.txt"] = UPSTREAM + f"assets/OFL-{font}.txt"
    with ThreadPoolExecutor(max_workers=5) as executor:
        for name, content in zip(remote, executor.map(download, remote.values())):
            (notices / name).write_bytes(content)

    archive = build / ZIP_NAME
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as output:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                output.write(path, Path(APP) / path.relative_to(stage))
    with ZipFile(archive) as output:
        if output.testzip() is not None:
            raise ValueError("Portable ZIP failed integrity verification")
    python(ROOT / "fm1-frozen-smoke.py", archive)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    archive.replace(dist / ZIP_NAME)
    checksum = sha256((dist / ZIP_NAME).read_bytes()).hexdigest()
    (dist / "SHA256SUMS.txt").write_text(f"{checksum}  {ZIP_NAME}\n", encoding="ascii")


if __name__ == "__main__":
    main()
