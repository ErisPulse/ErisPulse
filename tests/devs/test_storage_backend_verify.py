#!/usr/bin/env python3
"""
存储后端发布前验证脚本（2.8.0 多后端引擎 mysql / postgres 真机验证）

手动开发者工具（pytest 不会收集本文件：无 test_ 前缀用例函数）。
在目标项目的运行目录（含 config/config.toml）执行，对配置的存储后端
（或 --backend 指定的后端）逐项演练 2.8 存储引擎的核心能力并输出 PASS/FAIL：

    python tests/devs/test_storage_backend_verify.py                # 使用 config.toml 的 backend
    python tests/devs/test_storage_backend_verify.py --backend mysql
    python tests/devs/test_storage_backend_verify.py --backend postgres

连接参数取自 config.toml 的 [ErisPulse.storage.mysql] / [ErisPulse.storage.postgres]
（或对应 ERISPULSE_STORAGE_* 环境变量）。

12 项用例数据与断言实现由一致性夹具提供：
tests/conformance/storage/fixtures.json（verify_items）+
tests/conformance/storage/runner.py（handler）。覆盖项：
  KV 基本读写删 / 嵌套键 / JSON 值往返 / 批量读写删 / 全键枚举 /
  事务（提交与回滚）/ 查询构建器（含 ToDict）/ 建表-查在-删表 / 连接释放

退出码：全部通过 0；任一失败 1。

{!--< internal-use >!--}
发布工具脚本，不属于框架运行时。
{!--< /internal-use >!--}
"""

import argparse
import asyncio
import sys
from pathlib import Path

# Windows GBK 控制台兼容
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 仓库根加入 sys.path：导入 tests.conformance.storage 共享夹具
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

PASS = "  [PASS]"
FAIL = "  [FAIL]"
_results: list[tuple[str, bool, str]] = []


def _record(name: str, ok: bool, detail: str = "") -> None:
    _results.append((name, ok, detail))
    print(f"{PASS if ok else FAIL} {name}" + (f" — {detail}" if detail and not ok else ""))


async def _verify(backend: str) -> bool:
    from ErisPulse.Core.storage import storage
    from tests.conformance.storage import runner

    print(f"\n== 后端: {backend} ==\n")

    for item in runner.load_fixtures()["verify_items"]:
        try:
            await runner.execute(storage, item, backend=backend)
        except Exception as e:
            _record(item["label"], False, f"{type(e).__name__}: {e}")
        else:
            _record(item["label"], True)

    failed = [r for r in _results if not r[1]]
    print(f"\n== 结果: {len(_results) - len(failed)}/{len(_results)} 通过 ==")
    return not failed


def main() -> int:
    parser = argparse.ArgumentParser(description="ErisPulse 存储后端发布前验证")
    parser.add_argument("--backend", choices=["sqlite", "mysql", "postgres"], default=None,
                        help="覆盖 config.toml 的 ErisPulse.storage.backend")
    args = parser.parse_args()

    if args.backend:
        import os

        os.environ["ERISPULSE_STORAGE_BACKEND"] = args.backend

    ok = asyncio.run(_verify(args.backend or "config"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
