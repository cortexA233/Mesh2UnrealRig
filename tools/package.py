"""Create the installable ZIP from this checkout using Python 3.10 or later."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "MeshToRig"


def package():
    descriptor = json.loads((PLUGIN / "MeshToRig.uplugin").read_text(encoding="utf-8"))
    archive = ROOT / "dist" / f"MeshToRig-{descriptor['VersionName']}-UE5.8.zip"
    archive.parent.mkdir(exist_ok=True)
    files = [PLUGIN / f for f in ("MeshToRig.uplugin", "README.md", "README.zh-CN.md")]
    for path in ("Content/Python", "Content/Editor", "Tests"):
        files.extend(p for p in (PLUGIN / path).rglob("*")
                     if p.is_file() and p.suffix in {".py", ".uasset"} and "__pycache__" not in p.parts)
    with ZipFile(archive, "w") as output:
        for file in sorted(files):
            data = file.read_bytes()
            if file.suffix == ".py":
                compile(data, file.name, "exec")
            output.writestr(ZipInfo(file.relative_to(ROOT).as_posix()), data, compress_type=ZIP_DEFLATED)
    with ZipFile(archive) as check:
        if check.testzip() or "MeshToRig/Content/Editor/MeshToRig.uasset" not in check.namelist():
            raise RuntimeError("Corrupt ZIP or missing panel asset")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".sha256").write_bytes(f"{digest}  {archive.name}\n".encode("ascii"))
    print(f"{digest}  {archive.name}")


if __name__ == "__main__":
    package()
