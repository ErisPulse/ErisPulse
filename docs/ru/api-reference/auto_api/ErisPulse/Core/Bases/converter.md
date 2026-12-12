# `ErisPulse.Core.Bases.converter` 模块

---

## 模块概述


OneBot12 事件骨架与消息段辅助方法；具体事件字段由适配器转换器填充。

---

## 类列表


### `class BaseConverter`

事件转换器基类，子类实现事件类型映射与具体字段填充。
- **platform** (`str`): 适配器的平台标识。


#### 方法列表


##### `__init__(platform: str) -> None`

初始化转换器。
- **platform** (`str`): 适配器的平台标识。

**返回值** (`None`): 无返回值。

---


##### `build_base_event(raw_event: dict[str, Any], raw_type: str = '') -> dict[str, Any]`

构建公共字段；type、detail_type 及具体事件字段由子类填充。
- **raw_event** (`dict[str, Any`): ] 原始事件；timestamp 为秒级时间，原始数据深拷贝保存。
- **raw_type** (`str`): 平台原始事件类型，默认空字符串。

**返回值** (`dict[str, Any`): ] 保留时间精度、sub_type 默认为空字符串的事件骨架。

---


##### `text(text: str) -> dict[str, Any]`（staticmethod）

构造 OneBot12 文本消息段。
- **text** (`str`): 文本内容。

**返回值** (`dict[str, Any`): ] text 消息段。

---


##### `at(user_id: str) -> dict[str, Any]`（staticmethod）

构造 OneBot12 mention 消息段，亦可通过 mention 调用。
- **user_id** (`str`): 被提及用户的标识。

**返回值** (`dict[str, Any`): ] mention 消息段。

---


##### `image(file: str) -> dict[str, Any]`（staticmethod）

构造 ErisPulse 直传图片段（data.file），不是 OB12 file_id 资源段。
- **file** (`str`): 图片 URL 或本地路径。

**返回值** (`dict[str, Any`): ] 含 file 扩展字段的 image 消息段。

---


##### `convert(raw_event: dict[str, Any]) -> dict[str, Any] | None`

将平台原生事件转换为 OneBot12 事件，由子类实现。
- **raw_event** (`dict[str, Any`): ] 平台原始事件数据。

**返回值** (`dict[str, Any`): | None] 标准事件；无法识别时返回 None。

**异常**: `NotImplementedError` - 子类未实现转换方法。

---

