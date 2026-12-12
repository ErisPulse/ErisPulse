# `ErisPulse.loaders.driver` 模块

---

## 模块概述


ErisPulse 驱动加载器（类目参数化，兼容门面）。

加载 ``erispulse.driver.<category>`` 入口点（及兼容旧组）：导入驱动模块触发其自注册，
注册落入统一驱动注册表对应类目。加载编排与加载期 ``min_sdk_version`` 校验
（不满足时明确报错、恢复导入前的注册快照并跳过；未声明放行）位于
:meth:`ErisPulse.Core.drivers.DriverRegistry.discover`；本类委托该实现并返回
该类目已注册驱动名。

---

## 类列表


### `class DriverLoader`

按类目加载驱动入口点并触发自注册（委托 DriverRegistry.discover）。

- **category** (`str`): 驱动类目（storage / file / ...）。
- **legacy_groups** (`tuple[str, ...`): ] 兼容扫描的旧入口点组。
- **python_executable** (`str | None`): 目标解释器（跨环境），默认当前。


#### 方法列表


##### `load() -> list[str]`

加载主组与兼容旧组入口点，返回该类目已注册驱动名。

**返回值** (`list[str`): ] 已注册驱动名（排序）。

---

