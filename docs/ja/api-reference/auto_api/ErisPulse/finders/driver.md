# `ErisPulse.finders.driver` 模块

---

## 模块概述


ErisPulse 驱动发现器（类目参数化）。

发现 ``erispulse.driver.<category>`` 入口点：storage / file / 未来其它驱动模型。
发现时必须声明类目，明确"查找什么驱动"。

---

## 类列表


### `class DriverFinder(BaseFinder)`

按类目发现驱动入口点。

- **category** (`str`): 驱动类目（storage / file / ...）。
- **python_executable** (`str | None`): 目标解释器（跨环境发现），默认当前。


#### 方法列表


##### `category -> str`（property）

驱动类目。

**返回值** (`str`): 类目名。

---


##### `_get_entry_point_group() -> str`

入口点组名 = 前缀 + 类目。

**返回值** (`str`): 组名。

---


##### `get_all_names() -> list[str]`

已发现驱动注册名列表。

**返回值** (`list[str`): ] 注册名。

---

