# `ErisPulse.runtime.frame_config` 模块

---

## 模块概述


ErisPulse 框架配置管理模块

提供默认配置定义及配置完整性管理功能

---

## 函数列表


### `_framework_defaults() -> dict[str, Any]`

framework 节默认值（FrameworkConfig 声明折叠，结果缓存）

惰性调用：声明模块自带折叠、零 Core 依赖，可安全用于 Core 装配窗口
内的快照构建（Logger 构造期即读 logger 配置触发本路径）。

---


### `_deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]`

深度合并两个字典，override 中的值覆盖 base 中的对应值

- **base**: 基础字典
- **override**: 覆盖字典

**返回值**: 合并后的新字典

---


### `_iter_leaf_diff(old: dict[str, Any], new: dict[str, Any], prefix: str = '') -> list[tuple[str, Any]]`

递归比较两棵配置字典，返回新增或值变化的叶子键（点分路径）

仅收集 new 中相对 old 发生变化的叶子，用于把整棵配置的持久化
拆分为细粒度叶子写入，避免整棵覆盖导致用户热更新丢失。

**内部方法**
语义：只增改、不处理删除（本模块的合并语义仅新增/覆盖叶子值）。

- **old**: 变更前的配置字典
- **new**: 变更后的配置字典
- **prefix**: 递归时的路径前缀

**返回值** (`(点分路径, 叶子值), ...`):

---


### `_ensure_erispulse_config_structure(config_dict: dict[str, Any]) -> dict[str, Any]`

确保 ErisPulse 配置结构完整，补全缺失的配置项

- **config_dict**: 当前配置

**返回值**: 补全后的完整配置

---


### `get_erispulse_config() -> dict[str, Any]`

获取 ErisPulse 框架配置，自动补全缺失的配置项

默认配置仅在内存中合并返回，不写入配置文件——config.toml 保持最小化，
只包含用户显式设置的键；完整可配置项参考项目内的 config.full.example。
用户显式设置（手动编辑 / update_erispulse_config / set_erispulse_section）
的键不受影响，优先级始终高于内置默认值。

**返回值**: 完整的 ErisPulse 配置字典（快照副本，修改不影响后续调用）

---


### `_config_fingerprint(current: Any) -> tuple`

**内部方法** 配置树浅指纹（对象身份 + 顶层/二级键规模）

---


### `_get_merged_snapshot() -> dict[str, Any]`

**内部方法** 取合并快照模板（指纹变化 / 无缓存时重建并登记失效订阅）

---


### `_build_merged_snapshot() -> dict[str, Any]`

**内部方法** 构建合并快照模板（默认值合并；env 覆盖在返回副本时应用）

---


### `_loaded_storage_package() -> ModuleType | None`

**内部方法** 已导入的 Core.storage 包；未导入时返回 None（不触发导入）

---


### `_backend_registry_revision() -> int`

**内部方法** 存储后端注册表版本号（Core.storage 未导入时为 0）

---


### `_fold_backend_defaults(storage_section: dict[str, Any]) -> dict[str, Any]`

**内部方法**
storage 节并入已注册后端声明的配置默认值（已有值优先，仅补缺失项）

每个后端的字段默认值落在 ``storage.<后端名>`` 子表：子表不存在时整表补入，
已存在时逐字段补缺失项。只读取已导入的 ``Core.storage`` 包，不触发其导入
——包未导入（Core 装配窗口内）或尚无后端声明时只返回节级键。

- **storage_section** (`storage`): 节（节级键 + 已有的后端子表）

**返回值**: 新字典

---


### `_invalidate_merged_snapshot() -> None`

**内部方法** 配置变更时失效合并快照模板（下次调用重建）

---


### `_subscribe_merged_snapshot_invalidation() -> None`

**内部方法**
订阅配置变更事件失效快照模板（外部经 config.setConfig 写入框架节时，
update/set_erispulse 系列函数之外的写路径由此兜底失效）；幂等

---


### `get_event_config_value(section: str, key: str, default: Any) -> Any`

读取 ``ErisPulse.event.<section>.<key>`` 单值（高频热点路径专用，无快照开销）

:func:`get_event_config` 每次调用 deepcopy 整棵配置树——每条回复命中
事件调用两次即制造 MB 级暂态垃圾；仅读单值的调用点用本入口直取。
环境变量覆盖与整树读取同口径生效（``ERISPULSE_EVENT_<SECTION>_<KEY>``）。

- **section**: 事件配置子节名（如 ``"wait_reply"``）
- **key**: 键名（如 ``"cmdpass"``）
- **default**: 键缺失时的默认值

**返回值**: 配置值

---


### `get_framework_value(key: str, default: Any) -> Any`

读取 ``ErisPulse.framework.<key>`` 单值（高频热点路径专用，无快照开销）

:func:`get_erispulse_config` 每次调用合并整棵配置树——事务/慢处理器
告警等逐调用读取点走本入口直取。声明默认值经 :func:`_framework_defaults`
兜底，Core/constants 同名常量保留为直接引用方的兼容默认。环境变量覆盖与
整树读取同口径生效（``ERISPULSE_FRAMEWORK_<KEY>``，键内点号转下划线）。

- **key** (`framework`): 节键名（如 ``"txn_begin_timeout"``）
- **default**: 键缺失时的兜底值

**返回值**: 配置值

---


### `get_file_value(key: str, default: Any) -> Any`

读取 ``ErisPulse.file.<key>`` 单值（高频热点路径专用，无快照开销）

:func:`get_file_config` 每次调用 deepcopy 整棵配置树；文件模型的逐次
store / resolve 与事件构造期的预取开关判定走本入口直取。环境变量覆盖与
整树读取同口径生效（``ERISPULSE_FILE_<KEY>``）。

- **key** (`file`): 节键名（如 ``"inbound_pin"``）
- **default**: 键缺失时的兜底值

**返回值**: 配置值

---


### `_apply_env_overrides(config: dict[str, Any], root: str = CONFIG_ROOT_KEY) -> None`

**内部方法**
递归对配置字典应用环境变量覆盖

命名规则：``ErisPulse.server.port`` → ``ERISPULSE_SERVER_PORT``
（将点路径大写、``.`` 替换为 ``_``）。仅覆盖叶子值，按原值类型做 coerce。

---


### `_coerce_env_value(original: Any, env_str: str) -> Any`

按原值类型把环境变量字符串转换为对应 Python 类型

---


### `get_config(section: str | None = None) -> dict[str, Any] | Any`

获取 ErisPulse 配置

- **section**: 配置部分名称（如 "server"、"logger" 等），None 表示获取完整配置

**返回值**: 配置字典或配置项

---


### `update_erispulse_config(new_config: dict[str, Any]) -> bool`

更新 ErisPulse 配置，自动补全缺失的配置项

- **new_config**: 新的配置字典

**返回值**: 是否更新成功

---


### `set_erispulse_section(path: str, value: Any) -> bool`

整节替换写入 ErisPulse 配置

与 :func:`update_erispulse_config` 的深合并语义不同，本函数对目标子路径
**整节替换**（支持删除子键，如移除绑定、黑名单移除等场景）。
写入失败时抛出异常。

- **path**: 相对 ``ErisPulse`` 根的配置路径，如 ``"event.overrides.acl"``、``"scope"``
- **value**: 新的配置节内容（通常为 dict）

**返回值**: 是否写入成功

**示例**:

```python
set_erispulse_section("event.overrides.acl", {"roll*": {"allow": ["onebot11:123456"]}})
```

---


### `get_server_config() -> dict[str, Any]`

获取服务器配置，确保结构完整

**返回值**: 服务器配置字典

---


### `get_logger_config() -> dict[str, Any]`

获取日志配置，确保结构完整

**返回值**: 日志配置字典

---


### `get_storage_config() -> dict[str, Any]`

获取存储模块配置

**返回值**: 存储配置字典

---


### `get_file_config() -> dict[str, Any]`

获取文件资源模型配置（``ErisPulse.file`` 节）

**返回值**: 文件配置字典（enabled / dir / quota_mb / max_file_mb / ttl_hours / inbound_pin）

---


### `get_event_config() -> dict[str, Any]`

获取事件系统配置

**返回值**: 事件系统配置字典

---


### `get_framework_config() -> dict[str, Any]`

获取框架配置

**返回值**: 框架配置字典

---


### `get_i18n_config() -> dict[str, Any]`

获取国际化配置

**返回值**: 国际化配置字典

---


### `get_master_config() -> dict[str, Any]`

获取框架主人系统配置

**返回值**: 框架主人配置字典

---

