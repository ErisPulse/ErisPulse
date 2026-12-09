#!/usr/bin/env python3
"""
存储后端拆包验证脚本（entry-points 发现与兼容路径，本地可逆验证）

手动开发者工具（pytest 不会收集本文件：无 test_ 前缀用例函数）。
在任意临时目录执行（sqlite 会在 cwd 下创建 config/config.db）：

    python tests/devs/test_storage_split_verify.py

覆盖项：
  entry-points 发现（不导入兼容垫片即注册 mysql / postgres）/
  默认 sqlite 实例化与读写 / 惰性 re-export 与垫片符号同一性 /
  backend=mysql / postgres 实例化（import 级，不连真实库）/
  配置折叠与 full.example 后端段（含后端未注册时不生成其段、不报错）/
  未注册后端明确报错（不静默回落 sqlite）/ 独立包缺失 ImportError 指引

退出码：全部通过 0；任一失败 1。

{!--< internal-use >!--}
发布工具脚本，不属于框架运行时。
{!--< /internal-use >!--}
"""

import importlib
import importlib.metadata
import sys

# Windows GBK 控制台兼容
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASS = "  [PASS]"
FAIL = "  [FAIL]"
_results: list[tuple[str, bool]] = []


def _record(name: str, ok: bool, detail: str = "") -> None:
    _results.append((name, ok))
    print(f"{PASS if ok else FAIL} {name}" + (f" — {detail}" if detail and not ok else ""))


def main() -> int:
    st = importlib.import_module("ErisPulse.Core.storage")

    # 1. entry-points 发现：未导入兼容垫片即完成注册
    backends = st.get_registered_backends()
    _record("entry-points 发现三后端", {"sqlite", "mysql", "postgres"} <= set(backends), str(backends))
    _record(
        "注册不经兼容垫片",
        "ErisPulse.Core.storage.mysql" not in sys.modules
        and "ErisPulse.Core.storage.postgres" not in sys.modules,
    )
    eps = {e.name: e.value for e in importlib.metadata.entry_points(group="erispulse.driver.storage")}
    _record(
        "entry-points 元数据",
        eps.get("mysql") == "erispulse_storage_mysql" and eps.get("postgres") == "erispulse_storage_postgres",
        str(eps),
    )

    # 2. 默认 sqlite 实例化与读写
    _record("默认后端为 SQLiteStorage", type(st.storage).__name__ == "SQLiteStorage")
    _record("sqlite 读写往返", st.storage.set("split:k", {"ok": True}) and st.storage.get("split:k") == {"ok": True})

    # 3. 惰性 re-export 与垫片同一性
    import erispulse_storage_mysql as mysql_pkg
    import erispulse_storage_postgres as pg_pkg

    _record("惰性 re-export 同一性", st.MySQLStorage is mysql_pkg.MySQLStorage and st.PostgresStorage is pg_pkg.PostgresStorage)
    from ErisPulse.Core.storage.mysql import MySQLStorage
    from ErisPulse.Core.storage.postgres import PostgresStorage

    _record("兼容垫片同一性", MySQLStorage is st.MySQLStorage and PostgresStorage is st.PostgresStorage)

    # 4. backend=mysql / postgres 实例化（import 级；本机端口不通，建池失败进入冷却，不崩溃）
    runtime = importlib.import_module("ErisPulse.runtime")
    original_get = runtime.get_storage_config
    for name, cls in (("mysql", MySQLStorage), ("postgres", PostgresStorage)):
        cls._RESOURCE_CREATE_BACKOFF_SECS = 0.01
        runtime.get_storage_config = lambda n=name: {"backend": n}
        try:
            instance = st.create_storage()
            _record(f"backend={name} 实例化（不连真实库）", isinstance(instance, cls), type(instance).__name__)
        finally:
            runtime.get_storage_config = original_get

    # 5. 配置折叠与 full.example：已注册后端出段，未注册后端不出段、不报错
    from ErisPulse.runtime import example_config, frame_config

    section = runtime.get_storage_config()
    _record("配置折叠含后端子表", section.get("mysql", {}).get("port") == 3306 and section.get("postgres", {}).get("port") == 5432)
    text = example_config.render_full_example()
    _record(
        "full.example 含后端段",
        "[ErisPulse.storage.mysql]" in text and "[ErisPulse.storage.postgres]" in text and "[ErisPulse.storage.sqlite]" in text,
    )

    saved = {n: st._REGISTRY.pop(n) for n in ("mysql", "postgres") if n in st._REGISTRY}
    st._REGISTRY_REVISION += 1
    frame_config._invalidate_merged_snapshot()
    try:
        section = runtime.get_storage_config()
        _record("未注册后端不折叠其段", "mysql" not in section and "postgres" not in section)
        text = example_config.render_full_example()
        _record("未注册后端不生成 example 段", "[ErisPulse.storage.mysql]" not in text and "[ErisPulse.storage.postgres]" not in text)
        runtime.get_storage_config = lambda: {"backend": "mysql"}
        try:
            st.create_storage()
            _record("未注册后端明确报错（不回落 sqlite）", False, "未抛 ValueError")
        except ValueError as e:
            _record("未注册后端明确报错（不回落 sqlite）", "mysql" in str(e))
        finally:
            runtime.get_storage_config = original_get
    finally:
        st._REGISTRY.update(saved)
        st._REGISTRY_REVISION += 1
        frame_config._invalidate_merged_snapshot()

    # 6. 独立包缺失：ImportError 附安装指引
    for pkg_name, symbol, dist in (
        ("erispulse_storage_mysql", "MySQLStorage", "ErisPulse-Storage-MySQL"),
        ("erispulse_storage_postgres", "PostgresStorage", "ErisPulse-Storage-Postgres"),
    ):
        saved_module = sys.modules.get(pkg_name)
        sys.modules[pkg_name] = None
        try:
            st.__getattr__(symbol)
            _record(f"{dist} 缺失 ImportError 指引", False, "未抛 ImportError")
        except ImportError as e:
            _record(f"{dist} 缺失 ImportError 指引", dist in str(e))
        finally:
            if saved_module is not None:
                sys.modules[pkg_name] = saved_module
            else:
                del sys.modules[pkg_name]

    failed = [name for name, ok in _results if not ok]
    print(f"\n== 结果: {len(_results) - len(failed)}/{len(_results)} 通过 ==")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
