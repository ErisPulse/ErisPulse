"""
存储后端一致性夹具执行器（toml-test 式：装驱动 → 跑官方极端用例）

``fixtures.json`` 存放用例数据（verify_items 为发布前真机验证脚本的 12 项，
cases 为 pytest 一致性用例）；本模块按 ``handler`` 名执行共享断言实现，
对任一 SQLStorageBase 后端（sqlite / mysql / postgres）语义一致。

值构造器（仅出现在数据侧）：
  - ``{"$repeat": {"text": ..., "count": n}}``   文本重复（超长文本等）
  - ``{"$bytes": "<hex>"}``                       十六进制字节串（空 bytes 用 ""）
  - ``{"$indexed_keys": {"prefix": ..., "count": n}}``  序号键列表
"""

import asyncio
import json
import time
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

FIXTURES_PATH = Path(__file__).with_name("fixtures.json")

# 哨兵：区分「键不存在」与「存储值为 None」
_MISSING = object()

Handler = Callable[[Any, dict[str, Any]], Coroutine[Any, Any, None]]


def load_fixtures() -> dict[str, Any]:
    """
    读取夹具数据文件

    :return: 解析后的 fixtures 字典（verify_items / cases）
    """
    return json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))


def _decode(value: Any) -> Any:
    """{!--< internal-use >!--} 递归解码值构造器（其余值原样返回）"""
    if isinstance(value, dict):
        if set(value) == {"$repeat"}:
            spec = value["$repeat"]
            return str(spec["text"]) * int(spec["count"])
        if set(value) == {"$bytes"}:
            return bytes.fromhex(str(value["$bytes"]))
        if set(value) == {"$indexed_keys"}:
            spec = value["$indexed_keys"]
            return [f"{spec['prefix']}{i}" for i in range(int(spec["count"]))]
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_decode(item) for item in value]
    return value


def _render(value: Any, backend: str) -> Any:
    """{!--< internal-use >!--} 递归替换字符串中的 ``{backend}`` 占位符"""
    if isinstance(value, str):
        return value.replace("{backend}", backend)
    if isinstance(value, dict):
        return {key: _render(item, backend) for key, item in value.items()}
    if isinstance(value, list):
        return [_render(item, backend) for item in value]
    return value


def _fail(message: str) -> None:
    """{!--< internal-use >!--} 用例断言失败"""
    raise AssertionError(message)


def _assert(condition: bool, message: str) -> None:
    """{!--< internal-use >!--} 条件不成立时抛出断言失败"""
    if not condition:
        raise AssertionError(message)


async def _reset_table(storage: Any, table: str, columns: dict[str, str]) -> None:
    """{!--< internal-use >!--} 删除后重建表（用例可重复执行）"""
    await storage.aDropTable(table)
    ok = await storage.aCreateTable(table, columns)
    _assert(ok is True, f"aCreateTable({table!r}) 返回 {ok!r}")


async def _insert_rows(storage: Any, table: str, rows: list[dict[str, Any]]) -> None:
    """{!--< internal-use >!--} 逐行 Insert（Insert 链的执行路径）"""
    for row in rows:
        await storage.Table(table).Insert(row).aExecute()


def _deep_payload(depth: int, width: int) -> dict[str, Any]:
    """{!--< internal-use >!--} 生成嵌套大 JSON（depth 层、每层 width 个列表元素）"""
    node: dict[str, Any] = {"leaf": "底部🎉" * width}
    for level in range(depth - 1, -1, -1):
        node = {f"level{level}": node, "items": list(range(width))}
    return node


async def _table_value_roundtrip(
    storage: Any, table: str, column: str, column_type: str, value: Any
) -> None:
    """{!--< internal-use >!--} 单值列往返（BLOB / TEXT / NUL 文本共用）"""
    await _reset_table(storage, table, {"id": "INTEGER", column: column_type})
    await storage.Table(table).Insert({"id": 1, column: value}).aExecute()
    rows = await storage.Table(table).Select(column).Where("id = ?", 1).aExecute()
    _assert(len(rows) == 1, f"表 {table!r} 往返查询返回 {rows!r}")
    got = rows[0][0]
    _assert(got == value, f"值往返不一致：{got!r} != {value!r}")
    await storage.aDropTable(table)


# ==================== 用例实现（handler 注册表） ====================


async def _kv_roundtrip(storage: Any, params: dict[str, Any]) -> None:
    key = params["key"]
    value = params["value"]
    ok = await storage.aset(key, value)
    _assert(ok is True, f"aset({key!r}) 返回 {ok!r}")
    got = await storage.aget(key, _MISSING)
    if value is None:
        _assert(got is None, f"aget({key!r}) 返回 {got!r}，期望 None")
    else:
        _assert(got == value, f"aget({key!r}) 返回 {got!r}，期望 {value!r}")
    if params.get("cleanup"):
        await storage.adelete(key)


async def _kv_empty_vs_null(storage: Any, params: dict[str, Any]) -> None:
    null_key, empty_key = params["null_key"], params["empty_key"]
    await storage.adelete(null_key)
    await storage.adelete(empty_key)
    _assert(await storage.aset(null_key, None) is True, "aset(None) 失败")
    _assert(await storage.aset(empty_key, "") is True, "aset('') 失败")
    _assert(await storage.aget(null_key, _MISSING) is None, "None 读回不是 None")
    _assert(await storage.aget(empty_key, _MISSING) == "", "空串读回不是空串")
    _assert(await storage.aget(empty_key, _MISSING) is not None, "空串被读回为 None")
    multi = await storage.aget_multi([null_key, empty_key])
    _assert(null_key in multi and multi[null_key] is None, f"批量读 None 不一致：{multi!r}")
    _assert(empty_key in multi and multi[empty_key] == "", f"批量读空串不一致：{multi!r}")
    await storage.adelete_multi([null_key, empty_key])


async def _kv_missing_default(storage: Any, params: dict[str, Any]) -> None:
    key, default = params["key"], params["default"]
    await storage.adelete(key)
    _assert(await storage.aget(key, _MISSING) is _MISSING, "不存在的键未返回哨兵默认值")
    _assert(await storage.aget(key, default) == default, "不存在的键未返回 default")
    multi = await storage.aget_multi([key])
    _assert(multi == {}, f"aget_multi 应省略不存在的键，实际 {multi!r}")


async def _kv_value_rejected(storage: Any, params: dict[str, Any]) -> None:
    from ErisPulse.Core import StorageOperationError

    key, value = params["key"], params["value"]
    await storage.adelete(key)
    try:
        await storage.aset(key, value)
    except StorageOperationError:
        pass
    except Exception as e:
        _fail(f"aset({key!r}, {value!r}) 抛出未包装异常 {type(e).__name__}: {e}")
    else:
        _fail(f"aset({key!r}, {value!r}) 未拒绝不可 JSON 序列化的值")
    _assert(await storage.aget(key, _MISSING) is _MISSING, "失败写入产生残留")


async def _kv_batch(storage: Any, params: dict[str, Any]) -> None:
    prefix, count = params["prefix"], int(params["count"])
    items = {f"{prefix}{i}": {"i": i, "ok": True} for i in range(count)}
    ok = await storage.aset_multi(items)
    _assert(ok is True, f"aset_multi 返回 {ok!r}")
    got = await storage.aget_multi(list(items))
    _assert(len(got) == count, f"aget_multi 返回 {len(got)} 项，期望 {count}")
    sample = f"{prefix}7"
    _assert(got.get(sample) == {"i": 7, "ok": True}, f"{sample!r} 往返不一致：{got.get(sample)!r}")
    missing = [key for key in items if key not in got]
    _assert(not missing, f"批量读缺失键：{missing[:5]!r}")
    if params.get("cleanup"):
        await storage.adelete_multi(list(items))


async def _kv_cleanup_scan(storage: Any, params: dict[str, Any]) -> None:
    indexed = params["indexed"]
    keys = list(params["keys"]) + [
        f"{indexed['prefix']}{i}" for i in range(int(indexed["count"]))
    ]
    ok = await storage.adelete_multi(keys)
    _assert(ok is True, f"adelete_multi 返回 {ok!r}")
    all_keys = await storage.aget_all_keys()
    leftover = [key for key in all_keys if str(key).startswith(params["scan_prefix"])]
    _assert(not leftover, f"清理后仍残留键：{leftover!r}")


async def _kv_nested_big_json(storage: Any, params: dict[str, Any]) -> None:
    key = params["key"]
    value = _deep_payload(int(params["depth"]), int(params["width"]))
    _assert(await storage.aset(key, value) is True, "aset 嵌套大 JSON 失败")
    got = await storage.aget(key, _MISSING)
    _assert(got == value, "嵌套大 JSON 往返不一致")
    if params.get("cleanup"):
        await storage.adelete(key)


async def _kv_float_precision(storage: Any, params: dict[str, Any]) -> None:
    key = params["key"]
    value = 0.1 + 0.2
    _assert(await storage.aset(key, value) is True, "aset 浮点失败")
    got = await storage.aget(key, _MISSING)
    _assert(isinstance(got, float) and got == value, f"浮点往返失真：{got!r} != {value!r}")
    if params.get("cleanup"):
        await storage.adelete(key)


async def _kv_nested_dotted(storage: Any, params: dict[str, Any]) -> None:
    key, value, root_key = params["key"], params["value"], params["root_key"]
    await storage.adelete(root_key)
    _assert(await storage.aset(key, value) is True, "aset 点号嵌套键失败")
    _assert(await storage.aget(key, _MISSING) == value, "点号嵌套叶子值往返不一致")
    root = await storage.aget(root_key, _MISSING)
    _assert(root == params["expected_root"], f"根键结构不一致：{root!r}")
    await storage.adelete(root_key)


async def _json_value_roundtrip(storage: Any, params: dict[str, Any]) -> None:
    key, value = params["key"], params["value"]
    _assert(await storage.aset(key, value) is True, "aset JSON 值失败")
    _assert(await storage.aget(key, _MISSING) == value, "aget JSON 值往返不一致")
    multi = await storage.aget_multi([key])
    _assert(multi == {key: value}, f"aget_multi JSON 值不一致：{multi!r}")
    if params.get("cleanup"):
        await storage.adelete(key)


async def _table_null_empty(storage: Any, params: dict[str, Any]) -> None:
    table = params["table"]
    await _reset_table(storage, table, {"id": "INTEGER PRIMARY KEY", "name": "TEXT"})
    await _insert_rows(storage, table, params["rows"])
    rows = await storage.Table(table).Select("id", "name").ToDict().OrderBy("id").aExecute()
    _assert(rows == params["expected"], f"NULL/空串读回不一致：{rows!r}")
    null_count = await storage.Table(table).Where("name IS NULL").aCount()
    _assert(null_count == 1, f"IS NULL 计数 {null_count!r}，期望 1")
    empty_count = await storage.Table(table).Where("name = ?", "").aCount()
    _assert(empty_count == 1, f"空串计数 {empty_count!r}，期望 1")
    await storage.aDropTable(table)


async def _table_bind_none(storage: Any, params: dict[str, Any]) -> None:
    table = params["table"]
    await _reset_table(storage, table, {"id": "INTEGER PRIMARY KEY", "name": "TEXT"})
    await storage.Table(table).Insert({"id": 1, "name": None}).aExecute()
    eq_count = await storage.Table(table).Where("name = ?", None).aCount()
    _assert(eq_count == 0, f"参数绑定 None 的等值条件匹配了 {eq_count!r} 行（SQL NULL 语义应为 0）")
    null_count = await storage.Table(table).Where("name IS NULL").aCount()
    _assert(null_count == 1, f"IS NULL 计数 {null_count!r}，期望 1")
    await storage.aDropTable(table)


async def _table_blob_roundtrip(storage: Any, params: dict[str, Any]) -> None:
    await _table_value_roundtrip(storage, params["table"], "payload", "BLOB", params["value"])


async def _table_long_text(storage: Any, params: dict[str, Any]) -> None:
    value = params["value"]
    _assert(len(value) > 65536, f"长文本样本长度 {len(value)} 未超过 64KB")
    await _table_value_roundtrip(storage, params["table"], "content", "TEXT", value)


async def _table_text_roundtrip(storage: Any, params: dict[str, Any]) -> None:
    await _table_value_roundtrip(storage, params["table"], "content", "TEXT", params["value"])


async def _txn_commit(storage: Any, params: dict[str, Any]) -> None:
    key, value = params["key"], params["value"]
    await storage.adelete(key)
    async with storage.atransaction():
        _assert(await storage.aset(key, value) is True, "事务内 aset 失败")
        in_tx = await storage.aget(key, _MISSING)
        _assert(in_tx == value, f"事务内读不到未提交写入：{in_tx!r}")
    after = await storage.aget(key, _MISSING)
    _assert(after == value, f"事务提交后读不到写入：{after!r}")
    if params.get("cleanup"):
        await storage.adelete(key)


async def _txn_rollback(storage: Any, params: dict[str, Any]) -> None:
    key, value = params["key"], params["value"]
    await storage.adelete(key)
    try:
        async with storage.atransaction():
            _assert(await storage.aset(key, value) is True, "事务内 aset 失败")
            in_tx = await storage.aget(key, _MISSING)
            _assert(in_tx == value, f"事务内读不到未提交写入：{in_tx!r}")
            raise RuntimeError("intentional rollback")
    except RuntimeError as e:
        _assert("intentional rollback" in str(e), f"回滚路径异常被替换：{e!r}")
    after = await storage.aget(key, _MISSING)
    _assert(after is _MISSING, f"回滚后仍读到值：{after!r}")


async def _txn_rollback_table(storage: Any, params: dict[str, Any]) -> None:
    table, key = params["table"], params["key"]
    await _reset_table(storage, table, {"id": "INTEGER PRIMARY KEY"})
    await storage.adelete(key)
    try:
        async with storage.atransaction():
            await storage.aset(key, "pending")
            await storage.Table(table).Insert({"id": 7}).aExecute()
            in_tx = await storage.Table(table).Where("id = ?", 7).aCount()
            _assert(in_tx == 1, f"事务内读不到未提交行：计数 {in_tx!r}")
            raise RuntimeError("intentional rollback")
    except RuntimeError as e:
        _assert("intentional rollback" in str(e), f"回滚路径异常被替换：{e!r}")
    row_count = await storage.Table(table).Where("id = ?", 7).aCount()
    _assert(row_count == 0, f"回滚后表内仍残留 {row_count!r} 行")
    kv_after = await storage.aget(key, _MISSING)
    _assert(kv_after is _MISSING, f"回滚后 KV 仍残留：{kv_after!r}")
    await storage.aDropTable(table)


async def _txn_nested(storage: Any, params: dict[str, Any]) -> None:
    outer_key, inner_key = params["outer_key"], params["inner_key"]
    await storage.adelete_multi([outer_key, inner_key])
    async with storage.atransaction():
        _assert(await storage.aset(outer_key, "outer-commit") is True, "外层事务写入失败")
        async with storage.atransaction():
            _assert(await storage.aset(inner_key, "inner-commit") is True, "嵌套事务写入失败")
    _assert(await storage.aget(outer_key, _MISSING) == "outer-commit", "嵌套事务提交后外层值缺失")
    _assert(await storage.aget(inner_key, _MISSING) == "inner-commit", "嵌套事务提交后内层值缺失")
    await storage.adelete_multi([outer_key, inner_key])
    try:
        async with storage.atransaction():
            await storage.aset(outer_key, "outer-rollback")
            async with storage.atransaction():
                await storage.aset(inner_key, "inner-rollback")
            raise RuntimeError("intentional rollback")
    except RuntimeError as e:
        _assert("intentional rollback" in str(e), f"回滚路径异常被替换：{e!r}")
    for key in (outer_key, inner_key):
        leftover = await storage.aget(key, _MISSING)
        _assert(leftover is _MISSING, f"嵌套事务回滚后仍残留 {key!r}：{leftover!r}")


async def _concurrent_contention(storage: Any, params: dict[str, Any]) -> None:
    from ErisPulse.Core.constants import STORAGE_TXN_SLOW_WARN_SECS

    prefix, iterations = params["prefix"], int(params["iterations"])

    async def worker(worker_id: int) -> None:
        for i in range(iterations):
            key = f"{prefix}{worker_id}:{i}"
            ok = await storage.aset(key, {"w": worker_id, "i": i})
            _assert(ok is True, f"并发 aset({key!r}) 返回 {ok!r}")
            got = await storage.aget(key, _MISSING)
            _assert(got == {"w": worker_id, "i": i}, f"并发 aget({key!r}) 返回 {got!r}")

    try:
        await asyncio.wait_for(
            asyncio.gather(worker(0), worker(1)), timeout=STORAGE_TXN_SLOW_WARN_SECS
        )
    except asyncio.TimeoutError:
        _fail(f"双协程争用在 {STORAGE_TXN_SLOW_WARN_SECS:g}s 内未完成（疑似死锁）")
    keys = [f"{prefix}{w}:{i}" for w in (0, 1) for i in range(iterations)]
    await storage.adelete_multi(keys)


async def _cooling_failfast(storage: Any, params: dict[str, Any]) -> None:
    from ErisPulse.Core.constants import (
        STORAGE_POOL_CREATE_BACKOFF_SECS,
        STORAGE_POOL_FAIL_COOLDOWN_SECS,
    )

    key = params["key"]
    await storage.aclose()
    storage._resource_failed_until = time.monotonic() + STORAGE_POOL_FAIL_COOLDOWN_SECS
    started = time.monotonic()
    ok = await storage.aset(key, "during-cooldown")
    got = await storage.aget(key, "fallback")
    elapsed = time.monotonic() - started
    _assert(ok is False, f"冷却期 aset 应快速失败返回 False，实际 {ok!r}")
    _assert(got == "fallback", f"冷却期 aget 应返回默认值，实际 {got!r}")
    _assert(
        elapsed < STORAGE_POOL_CREATE_BACKOFF_SECS,
        f"冷却期快速失败耗时 {elapsed:.3f}s 超过单次重试退避 {STORAGE_POOL_CREATE_BACKOFF_SECS:g}s",
    )
    storage._resource_failed_until = 0.0
    _assert(await storage.aset(key, "recovered") is True, "冷却结束后的重连试探写入失败")
    _assert(await storage.aget(key, _MISSING) == "recovered", "冷却结束后的重连试探读回不一致")
    await storage.adelete(key)


async def _aclose_reopen(storage: Any, params: dict[str, Any]) -> None:
    key, value = params["key"], params["value"]
    await storage.adelete(key)
    _assert(await storage.aset(key, value) is True, "释放前 aset 失败")
    await storage.aclose()
    _assert(await storage.aget(key, _MISSING) == value, "连接释放后重连读不到既有数据")
    _assert(await storage.aset(key, "reopened") is True, "连接释放后重连写入失败")
    await storage.aclose()
    _assert(await storage.aget(key, _MISSING) == "reopened", "二次释放后重连读回不一致")
    await storage.adelete(key)


async def _table_pagination(storage: Any, params: dict[str, Any]) -> None:
    table, row_count = params["table"], int(params["row_count"])
    await _reset_table(storage, table, {"id": "INTEGER PRIMARY KEY"})
    await storage.Table(table).InsertMulti([{"id": i} for i in range(row_count)]).aExecute()
    builder = storage.Table(table).Select("id").OrderBy("id").Limit(int(params["limit"]))
    if params.get("offset") is not None:
        builder = builder.Offset(int(params["offset"]))
    rows = await builder.aExecute()
    ids = [row[0] for row in rows]
    _assert(ids == params["expected_ids"], f"分页返回 {ids!r}，期望 {params['expected_ids']!r}")
    await storage.aDropTable(table)


async def _table_count_limit(storage: Any, params: dict[str, Any]) -> None:
    table, row_count = params["table"], int(params["row_count"])
    await _reset_table(storage, table, {"id": "INTEGER PRIMARY KEY"})
    await storage.Table(table).InsertMulti([{"id": i} for i in range(row_count)]).aExecute()
    count = await storage.Table(table).Limit(int(params["limit"])).aCount()
    _assert(count == params["expected"], f"带 Limit 的计数 {count!r}，期望 {params['expected']!r}")
    await storage.aDropTable(table)


async def _table_lifecycle(storage: Any, params: dict[str, Any]) -> None:
    table = params["table"]
    await _reset_table(storage, table, {"id": "INTEGER PRIMARY KEY", "name": "TEXT"})
    _assert(await storage.aHasTable(table) is True, "建表后 aHasTable 为 False")
    await _insert_rows(storage, table, params["rows"])
    rows = (
        await storage.Table(table)
        .Select("id", "name")
        .ToDict()
        .Where(params["where"], *params["where_params"])
        .OrderBy("id")
        .aExecute()
    )
    _assert(rows == params["expected"], f"查询构建器结果不一致：{rows!r}")
    count = await storage.Table(table).Where(params["count_where"], params["count_param"]).aCount()
    _assert(count == params["count_expected"], f"条件计数 {count!r}，期望 {params['count_expected']!r}")
    _assert(await storage.aDropTable(table) is True, "删表返回 False")
    _assert(await storage.aHasTable(table) is False, "删表后 aHasTable 为 True")


async def _table_create_has(storage: Any, params: dict[str, Any]) -> None:
    table = params["table"]
    ok = await storage.aCreateTable(table, {"id": "INTEGER PRIMARY KEY", "name": "TEXT"})
    _assert(ok is True, f"aCreateTable({table!r}) 返回 {ok!r}")
    _assert(await storage.aHasTable(table) is True, "建表后 aHasTable 为 False")


async def _table_insert_select(storage: Any, params: dict[str, Any]) -> None:
    table = params["table"]
    await _insert_rows(storage, table, params["rows"])
    rows = (
        await storage.Table(table)
        .Select(*params["columns"])
        .ToDict()
        .Where(params["where"], *params["where_params"])
        .OrderBy(params["order_by"])
        .aExecute()
    )
    _assert(rows == params["expected"], f"查询构建器+ToDict 结果不一致：{rows!r}")


async def _table_count_where(storage: Any, params: dict[str, Any]) -> None:
    count = await storage.Table(params["table"]).Where(params["where"], params["param"]).aCount()
    _assert(count == params["expected"], f"条件计数 {count!r}，期望 {params['expected']!r}")


async def _table_drop(storage: Any, params: dict[str, Any]) -> None:
    table = params["table"]
    _assert(await storage.aDropTable(table) is True, "删表返回 False")
    _assert(await storage.aHasTable(table) is False, "删表后 aHasTable 为 True")


async def _close(storage: Any, params: dict[str, Any]) -> None:
    await storage.aclose()


async def _guard_table_identifier(storage: Any, params: dict[str, Any]) -> None:
    name = params["name"]
    try:
        storage.Table(name)
    except ValueError:
        pass
    except Exception as e:
        _fail(f"Table({name!r}) 抛出非 ValueError 异常 {type(e).__name__}: {e}")
    else:
        _fail(f"Table({name!r}) 未拒绝不安全标识符")
    created = await storage.aCreateTable(name, {"id": "INTEGER"})
    _assert(created is False, f"aCreateTable({name!r}) 应返回 False，实际 {created!r}")
    _assert(await storage.aset("conf:guard:alive", 1) is True, "清洗拒绝后存储不可用")
    _assert(await storage.aget("conf:guard:alive", _MISSING) == 1, "清洗拒绝后读写异常")
    await storage.adelete("conf:guard:alive")


async def _guard_create_table_column(storage: Any, params: dict[str, Any]) -> None:
    table, column = params["table"], params["column"]
    await storage.aDropTable(table)
    created = await storage.aCreateTable(table, {"id": "INTEGER", column: "TEXT"})
    _assert(created is False, f"含不安全列名的建表应返回 False，实际 {created!r}")
    _assert(await storage.aHasTable(table) is False, "被拒绝的建表产生了表")
    _assert(await storage.aset("conf:guard:alive", 1) is True, "清洗拒绝后存储不可用")
    await storage.adelete("conf:guard:alive")


async def _guard_insert_column(storage: Any, params: dict[str, Any]) -> None:
    table, column = params["table"], params["column"]
    await _reset_table(storage, table, {"id": "INTEGER"})
    try:
        await storage.Table(table).Insert({column: 1}).aExecute()
    except ValueError:
        pass
    except Exception as e:
        _fail(f"Insert 不安全列名抛出非 ValueError 异常 {type(e).__name__}: {e}")
    else:
        _fail(f"Insert 未拒绝不安全列名 {column!r}")
    await storage.aDropTable(table)
    _assert(await storage.aset("conf:guard:alive", 1) is True, "清洗拒绝后存储不可用")
    await storage.adelete("conf:guard:alive")


_HANDLERS: dict[str, Handler] = {
    "kv_roundtrip": _kv_roundtrip,
    "kv_empty_vs_null": _kv_empty_vs_null,
    "kv_missing_default": _kv_missing_default,
    "kv_value_rejected": _kv_value_rejected,
    "kv_batch": _kv_batch,
    "kv_cleanup_scan": _kv_cleanup_scan,
    "kv_nested_big_json": _kv_nested_big_json,
    "kv_float_precision": _kv_float_precision,
    "kv_nested_dotted": _kv_nested_dotted,
    "json_value_roundtrip": _json_value_roundtrip,
    "table_null_empty": _table_null_empty,
    "table_bind_none": _table_bind_none,
    "table_blob_roundtrip": _table_blob_roundtrip,
    "table_long_text": _table_long_text,
    "table_text_roundtrip": _table_text_roundtrip,
    "txn_commit": _txn_commit,
    "txn_rollback": _txn_rollback,
    "txn_rollback_table": _txn_rollback_table,
    "txn_nested": _txn_nested,
    "concurrent_contention": _concurrent_contention,
    "cooling_failfast": _cooling_failfast,
    "aclose_reopen": _aclose_reopen,
    "table_pagination": _table_pagination,
    "table_count_limit": _table_count_limit,
    "table_lifecycle": _table_lifecycle,
    "table_create_has": _table_create_has,
    "table_insert_select": _table_insert_select,
    "table_count_where": _table_count_where,
    "table_drop": _table_drop,
    "close": _close,
    "guard_table_identifier": _guard_table_identifier,
    "guard_create_table_column": _guard_create_table_column,
    "guard_insert_column": _guard_insert_column,
}


async def execute(storage: Any, item: dict[str, Any], *, backend: str = "config") -> None:
    """
    执行单条夹具用例

    :param storage: 存储后端实例（SQLStorageBase 子类）
    :param item: 夹具条目（含 handler 与 params）
    :param backend: 后端标签（替换表名等字符串中的 ``{backend}`` 占位符）
    :raises AssertionError: 任一断言失败时
    """
    handler = _HANDLERS.get(item["handler"])
    if handler is None:
        raise AssertionError(f"fixtures.json 引用了未实现的 handler: {item['handler']!r}")
    params = _render(_decode(item.get("params") or {}), backend)
    await handler(storage, params)
