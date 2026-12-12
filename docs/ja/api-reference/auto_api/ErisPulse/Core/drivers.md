# `ErisPulse.Core.drivers` 模块

---

## 模块概述


ErisPulse 统一驱动注册表。

驱动（driver）是可替换的 I/O 实现后端扩展点，按类目（category）组织：storage / 未来其它。
类目子系统的注册表即本注册表对应类目的视图，单一真相源。
发现与加载见 finders/driver.py 与 loaders/driver.py（类目参数化）。

---

## 类列表


### `class DriverRegistry`

按类目组织的驱动注册表。


#### 方法列表


##### `discover(category: str, legacy_groups: tuple[str, ...] = ()) -> None`

扫描某类目驱动入口点（及兼容旧组）并导入触发自注册。

委托 :class:`~ErisPulse.loaders.driver.DriverLoader`：加载期校验
驱动声明的 min_sdk_version，不满足时明确报错并跳过。

- **category** (`str`): 驱动类目。
- **legacy_groups** (`tuple[str, ...`): ] 兼容扫描的旧入口点组。

**返回值** (`None`): 无返回值。

---


##### `category(category: str) -> dict[str, Any]`

返回某类目的注册字典（不存在则创建），供子系统作为本地注册表视图。

- **category** (`str`): 驱动类目（storage / file / ...）。

**返回值** (`dict[str, Any`): ] 该类目 {注册名: 驱动类} 字典。

---


##### `register(category: str, name: str, driver_cls: Any) -> None`

注册驱动到指定类目。

- **category** (`str`): 驱动类目。
- **name** (`str`): 注册名。
- **driver_cls** (`Any`): 驱动类。

**返回值** (`None`): 无返回值。

---


##### `get(category: str, name: str) -> Any | None`

按类目与注册名取驱动类。

- **category** (`str`): 驱动类目。
- **name** (`str`): 注册名。

**返回值** (`Any | None`): 驱动类，未注册返回 None。

---


##### `list(category: str) -> list[str]`

列出某类目已注册驱动名。

- **category** (`str`): 驱动类目。

**返回值** (`list[str`): ] 排序后的注册名列表。

---


##### `categories() -> list[str]`

列出已有驱动的类目。

**返回值** (`list[str`): ] 排序后的类目列表。

---

