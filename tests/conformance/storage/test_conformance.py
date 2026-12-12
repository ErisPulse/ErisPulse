"""
存储后端一致性套件（pytest 参数化入口）

对每个已注册后端执行 ``fixtures.json`` 的 ``cases``：sqlite 使用隔离的
临时数据库实例（每用例独立，可 xdist 并行）；mysql / postgres 使用真实
后端包与 DSN 环境变量（``ERISPULSE_STORAGE_<BACKEND>_HOST`` 等），缺省时
按用例 skip 并打印提示。
"""

import importlib.util
import os

import pytest

from tests.conformance.storage import runner

pytestmark = pytest.mark.storage

_FIXTURES = runner.load_fixtures()
_CASES = _FIXTURES["cases"]
_CASE_IDS = [case["id"] for case in _CASES]

# 后端门控：真库后端包与 DSN 环境变量
_BACKEND_GATES: dict[str, dict[str, str] | None] = {
    "sqlite": None,
    "mysql": {
        "package": "erispulse_storage_mysql",
        "extra": "mysql",
        "gate_env": "ERISPULSE_STORAGE_MYSQL_HOST",
    },
    "postgres": {
        "package": "erispulse_storage_postgres",
        "extra": "postgres",
        "gate_env": "ERISPULSE_STORAGE_POSTGRES_HOST",
    },
}


def _skip_reason(backend: str) -> str | None:
    gate = _BACKEND_GATES[backend]
    if gate is None:
        return None
    if importlib.util.find_spec(gate["package"]) is None:
        return f"{backend} 一致性用例跳过：未安装后端包（uv sync --extra {gate['extra']}）"
    if not os.environ.get(gate["gate_env"]):
        return f"{backend} 一致性用例跳过：未配置 {gate['gate_env']} 等 DSN 环境变量"
    return None


def _backend_params() -> list:
    params = []
    for name in _BACKEND_GATES:
        reason = _skip_reason(name)
        if reason:
            print(f"[conformance] {reason}")
            params.append(
                pytest.param(name, id=name, marks=pytest.mark.skip(reason=reason))
            )
        else:
            params.append(pytest.param(name, id=name))
    return params


def _isolated_sqlite(tmp_path) -> object:
    from ErisPulse.Core.Bases.storage import BaseStorage
    from ErisPulse.Core.storage import SQLiteStorage

    # 绕过 _SingletonMixin：一致性用例各自持有独立临时库，不触碰全局单例
    inst = object.__new__(SQLiteStorage)
    BaseStorage.__init__(inst)
    inst.db_path = str(tmp_path / "conformance.db")
    inst._initialized = True
    return inst


@pytest.fixture
async def storage(request, tmp_path, monkeypatch):
    backend = request.param
    if backend == "sqlite":
        inst = _isolated_sqlite(tmp_path)
        await inst._init_kv_table()
    else:
        monkeypatch.setenv("ERISPULSE_STORAGE_BACKEND", backend)
        from ErisPulse.Core.storage import create_storage

        inst = create_storage()
    try:
        yield inst
    finally:
        await inst.aclose()


@pytest.mark.parametrize("storage", _backend_params(), indirect=True)
@pytest.mark.parametrize("case", _CASES, ids=_CASE_IDS)
async def test_storage_conformance(storage, case):
    await runner.execute(storage, case)
