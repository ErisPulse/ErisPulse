# `ErisPulse.loaders.plugin_folder` 模块

---

## 模块概述


ErisPulse 本地插件文件夹加载器

提供本地插件目录加载：无需打包发布到 PyPI，将插件放入项目插件目录
（默认 ``plugins/``，可通过 ``ErisPulse.framework.plugins_dir`` 配置，支持多目录），
框架启动时自动发现并加载。

目录约定:
```
project/
├── main.py
└── plugins/                  # 默认插件目录
    ├── weather/              # 包形式模块插件（含 __init__.py）
    │   ├── __init__.py
    │   └── Core.py           # 定义 class Main(BaseModule)
    ├── my_adapter/           # 包形式适配器插件
    │   ├── __init__.py
    │   └── Core.py           # 定义 BaseAdapter 子类（推荐经 __init__ 导出）
    └── dice.py               # 单文件插件
```

> **提示**
> 1. 单 ``.py`` 文件 → 插件名 = 文件名；子目录（含 ``__init__.py``）→ 插件名 = 目录名
> 2. 模块类识别：优先 ``Main``（BaseModule 子类），兼容首个 BaseModule 子类
> 3. 适配器类识别：优先 ``Main``（BaseAdapter 子类），兼容插件内定义/导出的
> 首个 BaseAdapter 子类；由 :meth:`discover_adapters` 供适配器加载器消费
> 4. 与 PyPI 模块/适配器同名时**本地插件优先**（便于覆盖调试）
> 5. 插件与安装包模块/适配器共用同一套启用状态 / 作用域 / meta / i18n / 上下文

---

## 类列表


### `class PluginFolderLoader`

本地插件文件夹加载器

扫描插件目录、导入插件模块、识别模块类并构造与 entry-point 一致的
``moduleInfo`` 结构，并入 :class:`ModuleLoader` 的加载结果。


#### 方法列表


##### `set_strict_recorder(recorder: Any) -> None`

注入严格模式登记器（宿主加载器在 set_strict_manager 时同步传播）

- **recorder** (`StrictModeManager`): 实例（需提供 record_failure）

---


##### `get_plugins_dirs() -> list[Path]`

获取插件目录列表（从配置读取，相对项目根目录解析）

**返回值**: 插件目录 Path 列表（可能不存在）

---


##### `discover() -> dict[str, Any]`

扫描全部插件目录并加载插件

**返回值**: {插件名: 模块对象（带 moduleInfo 属性)}

---


##### `_plugin_name_of(entry: Path) -> str | None`（staticmethod）

**内部方法**
解析插件名；不符合约定的条目返回 None

- 单文件：必须为 .py，文件名（不含后缀）为插件名
- 子目录：必须含 __init__.py，目录名为插件名
- 忽略 __pycache__ 与 _ 开头的条目

---


##### `_load_plugin(name: str, path: Path) -> Any`

**内部方法**
导入单个插件并构造 moduleInfo

- **name**: 插件名
- **path**: 插件路径（.py 文件或包目录）

**返回值**: 模块对象（带 moduleInfo）；加载失败返回 None

---


##### `_load_shadow_plugin(owner: str, path: Path) -> Any`

**内部方法**
以别名键导入影子源的包目录，构造 moduleInfo

影子源常与已安装包同名（上传同名 whl 的灰度流程）。:meth:`_import_plugin`
的包目录分支经 ``import_module(插件名)`` 导入，同名时 ``sys.modules``
命中已安装的旧版。本方法以 ``SHADOW_MODULE_PREFIX + owner`` 为模块键、
按 ``__init__.py`` 的显式路径构造包规格，包内子模块经该规格的
``__path__`` 解析到影子目录。

- **owner**: 影子 owner 名
- **path**: 影子源的包目录（含 ``__init__.py``）

**返回值**: 模块对象（带 moduleInfo）；加载失败返回 None

---


##### `_guarded_load(name: str, loader: 'Callable[[], Any]') -> Any`

**内部方法**
执行插件装载并统一处理装载期异常（普通插件与影子源共用）

- **name**: 插件名或影子 owner 名（用于日志）
- **loader**: 无参可调用，返回带 moduleInfo 的模块对象或 None

**返回值** (`loader`): 的返回值；装载抛出 SystemExit / Exception 时返回 None

---


##### `_import_plugin(name: str, path: Path) -> Any`

**内部方法**
导入插件模块

- 单文件：``spec_from_file_location`` 显式路径导入；源文件 mtime
  与上次导入一致且 ``sys.modules`` 中仍是本路径导入的模块时直接
  复用（discover 全量扫描不重执行无关插件的模块级代码）
- 包目录：将插件目录加入 sys.path 首位后 import_module
  （路径优先级保证本地包覆盖同名安装包；import 机制天然带缓存）

**异常**: `ImportError` - 插件顶层模块名与标准库模块、或与另一来源的已导入

    模块重名（见 :meth:`_import_name_conflict`）

---


##### `_import_name_conflict(name: str, path: Path) -> 'tuple[str, str] | None'`

**内部方法**
判定插件顶层模块名是否与其它来源重名

插件以目录名 / 文件名作为顶层模块名进入 ``sys.modules``：与标准库重名
会全局遮蔽标准库；与已导入的另一来源模块重名时，包目录插件的
``import_module`` 取回的是那个已导入模块（插件代码不执行），单文件
插件则直接覆盖 ``sys.modules`` 条目。本加载器此前导入过的同名插件
（重扫 / 热重载 / 插件在目录间迁移）与任一插件目录下同名插件的残留
（``plugins_dir`` 变更后）不算冲突，按既有导入路径重新导入。

- **name**: 插件名（即顶层模块名）
- **path**: 插件路径（.py 文件或包目录）

**返回值**: ``(文案键, 冲突来源)``；无冲突时为 None

---


##### `helper_modules(plugins_dir: 'str | Path | None') -> 'list[str]'`

列出插件目录下不属于任何插件的已导入顶层模块（插件的辅助模块）

与插件同目录的辅助模块（如 ``plugins/utils.py``）经插件 import 进入
``sys.modules``，不在插件 ``top_level`` 之内。purge 卸载 / 热重载时
一并移除：辅助模块随插件回收，并重导入到磁盘上的新代码。仅匹配该
目录直接子级的 ``.py`` 源文件；插件名（目录内可识别的插件与已登记的
加载路径）不视为辅助模块。

- **plugins_dir**: 插件目录；None 或目录不存在时返回空列表

**返回值**: ``sys.modules`` 中的辅助模块名列表（按名排序）

---


##### `_build_plugin_info(name: str, path: Path, module_obj: Any, module_key: str) -> Any`

**内部方法**
识别模块类并构造 moduleInfo（普通插件与影子源共用）

- **name**: 注册名（插件名或影子 owner 名）
- **path**: 源路径（.py 文件或包目录）
- **module_obj**: 已导入的模块对象
- **module_key**: 模块对象在 ``sys.modules`` 中的键（写入 ``top_level``，

    purge 卸载据此清理）
**返回值**: 模块对象（带 moduleInfo）；无可识别的模块类时返回 None

---


##### `_find_module_class(module_obj: Any) -> type | None`（staticmethod）

**内部方法**
识别插件中的模块类

优先 ``Main``（BaseModule 子类）；否则回落到本模块内定义的
首个 BaseModule 子类。

- **module_obj**: 插件模块对象

**返回值**: 模块类；未找到返回 None

---


##### `_find_adapter_class(module_obj: Any) -> type | None`（staticmethod）

**内部方法**
识别插件中的适配器类

优先 ``Main``（BaseAdapter 子类）；否则回落到插件内定义或经包
``__init__`` 导出的首个 BaseAdapter 子类（``MyAdapter.Core`` 定义、
``MyAdapter.__init__`` 导出为模板惯例，故 ``__module__`` 匹配
插件名自身或其子模块均有效，但不接受外部包的重导出）。

- **module_obj**: 插件模块对象

**返回值**: 适配器类；未找到返回 None

---


##### `discover_adapters() -> dict[str, dict[str, Any]]`

扫描全部插件目录并识别适配器插件

与 :meth:`discover` 共享目录解析与导入机制；模块类插件静默跳过
（由模块加载侧消费）。发现结果同步登记到
:attr:`_loaded_adapter_paths` 供热重载查询源路径。

**返回值**: ``{适配器名: {"name", "path", "adapter_class", "module_obj", "meta"}}``

> **提示**
> meta 结构与 entry-point 加载路径的 ``adapterInfo.meta`` 一致，
> ``source`` 为 ``ADAPTER_SOURCE_PLUGIN_FOLDER``。

---


##### `_load_adapter_plugin(name: str, path: Path) -> dict[str, Any] | None`

**内部方法**
导入单个适配器插件并构造与 entry-point 加载路径一致的描述结构

- **name**: 适配器插件名
- **path**: 插件路径（.py 文件或包目录）

**返回值**: 适配器描述字典；非适配器插件或加载失败返回 None

---


##### `get_loaded_adapter_path(name: str) -> Path | None`

获取已加载适配器插件的源路径（热重载用）

- **name**: 适配器插件名

**返回值**: 插件路径；未知适配器返回 None

---


##### `_get_load_strategy(module_class: type) -> Any`（staticmethod）

**内部方法** 读取模块类的 get_load_strategy()

---


##### `get_loaded_path(name: str) -> Path | None`

获取已加载插件的源路径（热重载用）

- **name**: 插件名

**返回值**: 插件路径；未知插件返回 None

---

