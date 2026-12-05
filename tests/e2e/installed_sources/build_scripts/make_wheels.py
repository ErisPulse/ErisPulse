"""
端到端素材生成脚本（手动运行，不入测试收集）

按 PEP 427 用标准库 zipfile 手工构造 wheel（无需 build 后端），把
ErisPulse-Greeter v1 安装到项目内的独立 site-packages 目录，同时产出 v2 的 whl。

用法::

    python tests/e2e/installed_sources/build_scripts/make_wheels.py
"""

import base64
import csv
import hashlib
import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
SITE = ROOT / "site-packages"
DIST_DIR = ROOT / "dist"
PACKAGE = "ErisPulse_Greeter"
DIST_NAME = "ErisPulse_Greeter"
METADATA_NAME = "ErisPulse-Greeter"
V1 = "1.0.0"
V2 = "2.0.0"
WHEEL_FILE = """\
Wheel-Version: 1.0
Generator: erispulse-e2e (1.0)
Root-Is-Purelib: true
Tag: py3-none-any
"""
ENTRY_POINTS = """\
[erispulse.module]
ErisPulse_Greeter = ErisPulse_Greeter:Main

"""


def _metadata(version: str, summary: str) -> str:
    return (
        "Metadata-Version: 2.1\n"
        f"Name: {METADATA_NAME}\n"
        f"Version: {version}\n"
        f"Summary: {summary}\n"
    )


def _sha256(data: bytes) -> str:
    """PEP 376 RECORD 校验和：urlsafe base64 的 sha256，去掉填充符"""
    digest = hashlib.sha256(data).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def build_wheel(version: str, summary: str, pkg_files: dict[str, str]) -> bytes:
    """构造一个合法的 wheel（字节）：包文件 + dist-info（WHEEL / METADATA / entry_points.txt / RECORD）"""
    info = f"{DIST_NAME}-{version}.dist-info"
    entries: dict[str, bytes] = {name: text.encode("utf-8") for name, text in pkg_files.items()}
    entries[f"{info}/WHEEL"] = WHEEL_FILE.encode("utf-8")
    entries[f"{info}/METADATA"] = _metadata(version, summary).encode("utf-8")
    entries[f"{info}/entry_points.txt"] = ENTRY_POINTS.encode("utf-8")
    entries[f"{info}/top_level.txt"] = (PACKAGE + "\n").encode("utf-8")

    record = io.StringIO()
    writer = csv.writer(record, lineterminator="\n")
    for name, data in entries.items():
        writer.writerow([name, f"sha256={_sha256(data)}", str(len(data))])
    writer.writerow([f"{info}/RECORD", "", ""])
    entries[f"{info}/RECORD"] = record.getvalue().encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buf.getvalue()


def install_v1(wheel: bytes) -> None:
    """把 v1 wheel 解包到独立 site-packages 目录（等价于 pip install --target）"""
    SITE.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
        archive.extractall(SITE)


def _package_files(pkg_dir: Path) -> dict[str, str]:
    """读取包目录下的全部 .py 源文件，键为 wheel 内路径"""
    return {
        f"{PACKAGE}/{path.name}": path.read_text(encoding="utf-8")
        for path in sorted(pkg_dir.glob("*.py"))
    }


def main() -> int:
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    pkg_files = _package_files(SRC / PACKAGE / PACKAGE)
    v1_wheel = build_wheel(V1, "端到端场景：已安装的模块包 v1", pkg_files)
    (DIST_DIR / f"{DIST_NAME}-{V1}-py3-none-any.whl").write_bytes(v1_wheel)
    install_v1(v1_wheel)

    v2_files = _package_files(SRC / "v2")
    v2_wheel = build_wheel(V2, "端到端场景：上传灰度用的新版 whl", v2_files)
    (DIST_DIR / f"{DIST_NAME}-{V2}-py3-none-any.whl").write_bytes(v2_wheel)
    print(f"installed v1 -> {SITE}")
    print(f"v2 wheel     -> {DIST_DIR / f'{DIST_NAME}-{V2}-py3-none-any.whl'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
