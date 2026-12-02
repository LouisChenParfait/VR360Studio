"""Copy release documentation and archive the complete PyInstaller onedir build."""

from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import zipfile

from vr360 import __version__


ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist" / "VR360Studio"
RELEASE = ROOT / "release"


def main() -> None:
    exe = DIST / "VR360Studio.exe"
    if not exe.is_file():
        raise SystemExit("Build not found. Run build_windows.bat first.")

    for name in ("README.md", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(ROOT / name, DIST / name)
    shutil.copytree(ROOT / "licenses", DIST / "licenses", dirs_exist_ok=True)

    RELEASE.mkdir(exist_ok=True)
    basename = f"VR360Studio-v{__version__}-win-x64"
    archive = RELEASE / f"{basename}.zip"
    if archive.exists():
        archive.unlink()

    files = sorted(path for path in DIST.rglob("*") if path.is_file())
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as output:
        for path in files:
            output.write(path, (Path(DIST.name) / path.relative_to(DIST)).as_posix())

    digest = hashlib.sha256()
    with archive.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    checksum = digest.hexdigest()
    checksum_path = archive.with_suffix(".zip.sha256")
    checksum_path.write_text(f"{checksum}  {archive.name}\n", encoding="ascii")

    size = archive.stat().st_size
    print(f"Release archive: {archive}")
    print(f"Files: {len(files)}")
    print(f"Size: {size} bytes ({size / 1024 / 1024:.2f} MiB)")
    print(f"SHA-256: {checksum}")
    print(f"Checksum file: {checksum_path}")


if __name__ == "__main__":
    main()
