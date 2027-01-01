以下是 ErisPulse SDK 模块开发文档（知识库）。请基于文档内容回答；
文档未覆盖的 API 以 SDK 源码 docstring 为准，不要编造不存在的接口或行为。


---



================
ErisPulse 模块开发指南
================




====
框架理解
====


### 架构概览

# 架构概览

> [!TIP]
> **什么时候需要读这篇**：想搞懂框架在背后做了什么——一条消息如何流转、模块按什么顺序初始化、热重载时发生了什么，或排查"框架为什么这样表现"时读。只想写处理器的话，看 [事件处理入门](getting-started/event-handling.md) 就够；不需要则跳过。

一条消息从用户发出到机器人回复，要经过适配器转换、中间件、作用域过滤、优先级调度好几道环节；模块也不是启动时就全部加载。这篇用图表把这条链路画清楚，并说明每个环节你能干预什么。

## SDK 核心架构

下图展示了 SDK 的核心模块组成及其关系：

```mermaid
graph TB
    SDK["sdk<br/>统一入口"]

    SDK --> Event["Event<br/>事件系统"]
    SDK --> Lifecycle["Lifecycle<br/>生命周期管理"]
    SDK --> Logger["Logger<br/>日志管理"]
    SDK --> Storage["Storage / env<br/>存储管理"]
    SDK --> Config["Config<br/>配置管理"]
    SDK --> AdapterMgr["Adapter<br/>适配器管理"]
    SDK --> ModuleMgr["Module<br/>模块管理"]
    SDK --> Router["Router<br/>路由管理"]
    SDK --> Client["Client<br/>HTTP 客户端"]
    Event --> Command["command"]
    Event --> Message["message"]
    Event --> Notice["notice"]
    Event --> Request["request"]
    Event --> Meta["meta"]
    Event --> Conversation["Conversation<br/>分支 + 持久化"]

    AdapterMgr --> BaseAdapter["BaseAdapter"]
    BaseAdapter --> P1["云湖"]
    BaseAdapter --> P2["Telegram"]
    BaseAdapter --> P3["OneBot11/12"]
    BaseAdapter --> PN["..."]

    ModuleMgr --> BaseModule["BaseModule"]
    BaseModule --> CM["自定义模块"]

    BaseAdapter -.-> SendDSL["SendDSL<br/>消息发送"]
```

### 核心模块说明

| 模块 | 说明 |
|------|------|
| **Event** | 事件系统，提供 command / message / notice / request / meta 五类事件处理，以及 Conversation 多轮对话 |
| **Adapter** | 适配器管理器，管理多平台适配器的注册、启动和关闭 |
| **Module** | 模块管理器，管理插件的注册、加载和卸载，支持依赖声明和拓扑排序 |
| **Lifecycle** | 生命周期管理器，提供事件驱动的生命周期钩子 |
| **Storage** | 基于 SQLite 的键值存储系统，支持通用 SQL 链式查询 |
| **Config** | TOML 格式的配置文件管理 |
| **Logger** | 模块化日志系统，支持子日志器 |
| **Router** | HTTP/WebSocket 路由管理，通过抽象层封装底层后端（当前为 FastAPI + Uvicorn），支持装饰器路由、中间件、分组、限流、CORS |
| **Client** | 统一 HTTP/WS 客户端（2.8.0 前为 `HttpClient`，保留兼容别名），通过抽象层封装底层请求库（当前为 aiohttp），提供请求统计、重试、日志、WebSocket 客户端、ErisPulse 异常体系等功能。客户端和服务端 WebSocket 共享 `WebSocketConnectionBase` 基类 |

## 初始化流程

下图展示了 `sdk.init()` 的完整初始化过程：

```mermaid
flowchart TD
    A["sdk.init()"] --> B["准备运行环境"]
    B --> B1["加载配置文件"]
    B1 --> B2["设置全局异常处理"]
    B2 --> C["适配器 & 模块发现"]
    C --> D{"并行加载"}
    D --> D1["从 PyPI 加载适配器"]
    D --> D2["从 PyPI 加载模块"]
    D1 & D2 --> E["注册适配器"]
    E --> E1["启动适配器"]
    E1 --> F["注册模块"]
    F --> F1{"依赖验证"}
    F1 -->|"缺失依赖"| F2["跳过该模块并记录警告"]
    F1 -->|"依赖满足"| F3["拓扑排序<br/>（Kahn 算法 + 优先级）"]
    F3 --> G["按序初始化模块<br/>（实例化 + on_load）"]
    F2 --> G
    G --> H["启动路由服务器"]
    H --> K["运行就绪"]
```

### 初始化阶段详解

> 完整的初始化链路拆解（Finder / Loader / Manager / Router）、底层入口（`init()` / `init_task()` / `init_sync()`）与手动完整启动见 [启动流程与手动控制](advanced/startup.md)。

## 事件处理流程

下图展示了消息从平台到处理器的完整流转路径：

```mermaid
flowchart LR
    A["平台原始消息"] --> B["适配器接收"]
    B --> C["转换为 OneBot12 标准"]
    C --> D["adapter.emit()"]
    D --> E["执行中间件链"]
    E --> F{"事件分发"}
    F --> G1["command<br/>命令处理器"]
    F --> G2["message<br/>消息处理器"]
    F --> G3["notice<br/>通知处理器"]
    F --> G4["request<br/>请求处理器"]
    F --> G5["meta<br/>元事件处理器"]
    G1 & G2 & G3 & G4 & G5 --> H["处理器回调执行"]
    H --> I["event.reply()<br/>通过 SendDSL 回复"]
    I --> J["适配器发送至平台"]
```

### 事件处理链路详解

上面这张图是「结果」；下面拆开 `adapter.emit()` 之后框架**在背后做了什么**——这是一条三层分发的链路：

```mermaid
sequenceDiagram
    participant P as 平台
    participant A as 适配器总线层<br/>AdapterManager.emit
    participant T as 处理器 Task 层<br/>_dispatch_handler_task
    participant E as Event 模块层<br/>_process_event

    P->>A: 原生事件
    A->>A: 提取 platform/type/detail_type + 原始字段
    A->>A: [Recv] 接收日志
    A->>A: lifecycle.adapter.event.receive（最早期钩子）
    A->>A: 处理 self 字段（meta 分支 / Bot 自动注册）
    A->>A: 中间件链（串行，可改写事件数据）
    A->>A: 收集 handler（具体类型 + 通配符 *）
    A->>A: 身份准入 + 作用域过滤（创建 Task 前，静默丢弃/跳过）
    A->>T: asyncio.create_task（fire-and-forget）
    A->>A: lifecycle.adapter.event.dispatched（最末钩子）
    T->>T: 获取并发信号量（默认上限 64）
    T->>E: 调用 Event 模块挂载的处理器
    E->>E: lifecycle.event.pre_process
    E->>E: ignore_self（消息事件默认忽略自身）
    E->>E: 按优先级分组：高→低、组间串行、组内并发
    E->>E: 组内副本执行 + 字段合并（冲突告警）
    E->>E: 组后检查 stop() 阻断更低优先级
    T->>T: 慢日志（超 framework.handler_slow_threshold 告警，默认 10s；wait_reply 时间白名单）
```

**每一步框架做了什么、你能干预什么：**

| 阶段 | 框架做了什么 | 你能干预的 |
|------|-------------|-----------|
| 接收 | 提取标准字段，保留 `{platform}_raw` 原始数据；写 `[Recv]` 日志 | 监听 `adapter.event.receive` 拿到最早期事件 |
| self 字段 | meta 事件走 connect/disconnect/heartbeat 分支；普通事件自动注册 Bot 并触发 `adapter.bot.online` | 监听 `adapter.bot.online` / `bot.offline` |
| 中间件 | **串行**执行，返回值非 None 则替换事件数据 | 注册中间件改写/拦截事件 |
| 分发收集 | 先取具体类型 handler，再取 `*` 通配符 handler | — |
| 身份维度 | 分发入口按 用户>会话>Bot>适配器 判定事件收不收（`scope.is_identity_allowed`），**拒绝则整个事件丢弃** | `ErisPulse.scope.identity` 绑定 |
| 作用域过滤 | 按模块 owner 判定 `scope.is_allowed`（会话级>Bot级>平台级），**不通过则静默跳过** | 配置作用域白名单/黑名单 |
| 调度 | 每个匹配 handler 独立 `asyncio.Task`，`emit()` **不等待** handler 完成即返回 | — |
| 优先级 | 高优先级组先执行；**组间串行、组内并发**（组内各自持有事件副本，改字段合并回原事件，冲突打 WARNING） | `@command(..., priority=N)` / 注册时指定 priority |
| 阻断 | 每处理完一组检查 `event.is_stopped()`，命中则**不再执行更低优先级** | `event.mark_processed(stop=True)` / `event.done()` |

> **常见误区**：
> 1. **作用域过滤是静默的**——被屏蔽的 handler 不报错不响应，只在 TRACE 级日志可见（`core.scope.denied`）。「我的模块没收到消息」优先排查作用域绑定。
> 2. **handler 天然并发**——框架已为每个 handler 建独立 Task，你**不需要**再自己 `asyncio.create_task` 包一层。
> 3. **同优先级组内不阻断**——`mark_processed(stop=True)` 只阻止更低优先级组，同组内已并发的 handler 不会中途被打断。
> 4. **慢日志阈值可配置**——处理器耗时超过 `ErisPulse.framework.handler_slow_threshold`（默认 10 秒，热更新生效）会在日志打 WARNING（`wait_reply` 等待时间已从耗时中剔除），但不中断执行；事件处理器、生命周期钩子共用该阈值。

> 作用域（scope）的模块维度三级绑定、身份维度准入与出站动作限制细节见 [作用域（scope）](advanced/scope.md)；事件作用域文本过滤与命令用户 ACL 见 [事件处理入门](getting-started/event-handling.md)；并发上限配置见 [配置指南](user-guide/configuration.md#框架配置)。

## 生命周期事件

下图展示了框架各组件的生命周期事件触发顺序：

```mermaid
flowchart LR
    subgraph Core["核心"]
        direction LR
        C1["core.init.start"] --> C2["core.init.complete"]
    end

    subgraph AdapterLife["适配器"]
        direction LR
        A1["adapter.start"] --> A2["adapter.status.change"] --> A3["adapter.stop"] --> A4["adapter.stopped"]
    end

    subgraph ModuleLife["模块"]
        direction LR
        M1["module.load"] --> M2["module.init"] --> M3["module.unload"]
    end

    subgraph BotLife["Bot"]
        direction LR
        B1["adapter.bot.online"] --> B2["adapter.bot.offline"]
    end

    Core --> AdapterLife
    AdapterLife --> ModuleLife
    AdapterLife -.-> BotLife
```

### 监听生命周期事件

> 完整的事件监听方法（`lifecycle.on()` / `once()` / `has_handlers()`）、全部生命周期事件列表与数据格式见 [生命周期管理](advanced/lifecycle.md)。

## 模块加载策略

ErisPulse 支持三种模块加载策略，由 `get_load_strategy()` 返回的 `ModuleLoadStrategy` 声明：

```mermaid
flowchart TD
    A["模块注册到 ModuleManager"] --> B{"加载策略"}
    B -->|"lazy_load = true<br/>+ activate_on 声明"| C["创建 ModuleActivator 代理"]
    B -->|"lazy_load = true<br/>无 activate_on"| D["创建 LazyModule 代理"]
    B -->|"lazy_load = false"| E["立即创建实例"]
    C --> F["注册事件/命令 stub 到分发器"]
    F --> G["挂载到 sdk 属性"]
    G --> H["事件到达触发激活"]
    H --> I["实例化 + on_load() + 注销 stub"]
    D --> J["挂载到 sdk 属性"]
    J --> K["首次属性访问时初始化"]
    E --> L["调用 on_load()"]
    L --> M["挂载到 sdk 属性"]
```

> 更多详情请参考 [懒加载系统](advanced/lazy-loading.md)、[生命周期管理](advanced/lifecycle.md) 与模块文档。

### 事件驱动懒激活（`activate_on`）触发架构

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

`activate_on` 允许模块在**首个匹配事件/命令到达时**才加载，避免常驻内存，同时保证事件不丢失：

```mermaid
flowchart LR
    subgraph Declare["模块声明"]
        S1["get_load_strategy() 返回<br/>ModuleLoadStrategy(activate_on=...)"] --> S2["activate_on 语法：<br/>str / dict / list 自由混合"]
        S2 --> S2a["'message' → 事件类型级"]
        S2 --> S2b["{'notice': 'group_member_increase'}<br/>→ 类型 + detail_type"]
        S2 --> S2c["{'command': 'roll'}<br/>→ 命令触发（简写/列表）"]
        S2 --> S2d["{'command': {'name': 'dice', 'help': ...,<br/>'aliases': [...], 'hidden': ...}}<br/>→ 命令触发（dict 声明）"]
    end

    subgraph Runtime["运行期"]
        R1["ModuleActivator 注册 stub"] --> R1a["事件 stub → message/notice/request/meta 管理器<br/>优先级 ACTIVATION_STUB_PRIORITY（极低）"]
        R1 --> R1b["命令 stub → 命令管理器<br/>占位命令（镜像 dict 声明的 help/usage/group/aliases/hidden）"]
        R1a --> R2{"触发事件到达"}
        R1b --> R2
        R2 --> R3["按 owner 过作用域过滤"]
        R3 --> R4["asyncio.Lock 防止重复激活"]
        R4 --> R5["实例化模块 + 调用 on_load()"]
        R5 --> R6["注销全部 stub"]
        R6 --> R7["事件转发到真实处理器"]
    end

    Declare --> Runtime
```

**触发语义要点：**

> 完整的 `activate_on` 语法（str / dict / list）、命令 dict 声明、占位命令 help 回退链、作用域过滤与失败语义见 [懒加载系统](advanced/lazy-loading.md#事件驱动懒激活activate_on)。

## 本地插件文件夹架构

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

本地插件（`plugins/` 目录）无需打包发布，框架启动时自动发现并加载：

```mermaid
flowchart TD
    A["项目 plugins/ 目录<br/>（ErisPulse.framework.plugins_dir，支持多目录）"] --> B{"PluginFolderLoader.discover()"}
    B --> C["单文件：dice.py → 插件名 = 文件名"]
    B --> D["包形式：weather/（含 __init__.py）→ 插件名 = 目录名"]
    B --> E["忽略：__pycache__ / _ 开头 / 非 .py / 无 __init__.py 目录"]
    C --> F["导入模块（spec_from_file_location）"]
    D --> G["导入模块（sys.path + import_module）"]
    F --> H["识别模块类：Main（BaseModule 子类）优先，回落首个子类"]
    G --> H
    H --> I["构造与 entry-point 一致的 moduleInfo"]
    I --> J["ModuleLoader.load() 合并<br/>本地优先覆盖 PyPI 同名安装包"]
    J --> K["与安装包模块共用：<br/>启用状态 / 作用域 / meta / i18n / 上下文"]
```

**约定与特性：**

- 插件名来源：单文件取文件名，包形式取目录名
- 本地插件 `moduleInfo.meta.source == "plugin_folder"`，与 PyPI 安装包模块无缝共存
- 同名时本地优先（便于本地覆盖调试），被禁用时同时移除同名 entry-point 条目
- 插件名即顶层模块名：与标准库模块、或与另一来源的已导入模块重名时拒绝加载并告警（前者会全局遮蔽标准库，后者取回的是别的模块）
- 与插件同目录的辅助模块（`_` 前缀的 `.py`，被插件 import）随插件的 purge 卸载 / 热重载一并从 `sys.modules` 移除，重载时重导入磁盘上的新代码

## 模块热重载架构

热重载对**全部模块来源**一致：本地插件（`plugins/` 目录）、运行时注册（`sdk.module.register()`）、PyPI 安装包模块均可通过 `sdk.reload_module()` / `sdk.module.reload()` 热重载——**默认即全量重载**（按顶层包名清理 import 缓存并重导依赖者代码，`full=False` 为轻量逃生门）；`sdk.reload_all_modules()` / `sdk.module.reload_all()` 可一次全量重载所有已注册模块（pip 批量升级后调用即可全部生效）：

```mermaid
flowchart TD
    A["sdk.enable_plugin_hot_reload()<br/>（自动监控，仅本地插件目录）"] --> B["PluginReloadWatcher 启动"]
    B --> C["PollingObserver（后台守护线程）<br/>定期比较 .py 文件 mtime"]
    C --> D{"插件文件变更"}
    D --> E["变更去抖（默认 1 秒）"]
    E --> F["_handle_change 解析插件名<br/>（单文件 / 包形式）"]
    F --> G["asyncio.run_coroutine_threadsafe<br/>调度回主事件循环"]
    G --> H["sdk.reload_module(name, full=True 默认)<br/>（也可对任意模块手动调用）"]
    H --> I["语法预检（逐文件解析）<br/>失败即拒绝重载，旧实例继续服务"]
    I --> J["卸载旧实例（on_before_unload → on_unload）<br/>收集依赖者准备级联重载"]
    J --> K{"模块来源？"}
    K -->|"plugin_folder"| L["清理注册与插件 sys.modules<br/>重扫描 plugins/ 目录"]
    K -->|"runtime 运行时注册"| M["按定义模块清缓存重导<br/>按类名重取（__main__ 守卫）"]
    K -->|"PyPI 安装包"| N["清理注册 + 按 top_level 清理包<br/>sys.modules 子树 + __pycache__ 字节码<br/>（元数据缺失时按旧模块对象顶层段兜底）<br/>刷新导入缓存后重查 entry-point"]
    L --> O["重新 register + load"]
    M --> O
    N --> O
    O --> P["挂载新实例到 sdk 属性<br/>核对新旧类身份（假重载告警）"]
    P --> Q["级联重载依赖者<br/>（插件/运行时完整重载；<br/>PyPI 依赖者默认同样重导代码）"]
    L -.->|"文件已删除"| R["从加载结果移除"]
    M -.->|"定义不可安全重导"| R
    N -.->|"entry-point 已消失（已卸载）"| R
```

**三种来源的差异仅在发现阶段**，预检、卸载、级联重载完全一致：

- **本地插件**（`moduleInfo.meta.source == "plugin_folder"`）：清理插件名对应 `sys.modules`（连同同目录的辅助模块）后重扫描 `plugins/` 目录；文件已删除则从加载结果移除
- **运行时注册**（`source == "runtime"`）：按定义模块重导、按类名重取并重建注册；定义于 `__main__` / 无源文件的类拒绝重导（守卫告警，避免重执行入口脚本）
- **PyPI 安装包**：按 `meta.top_level` 清理包的 `sys.modules` 子树，刷新导入缓存（突破 entry-point 60 秒缓存）后重查并重新导入；entry-point 已消失（pip 卸载）则从加载结果移除

**默认语义与可靠性保障（2.11）：**

- **reload 即全量重载**：默认按顶层包名清理 `sys.modules` 并重导依赖者代码；`full=False` 仅按元数据清理、PyPI 依赖者直接重新实例化（超大依赖树的性能逃生门）
- **语法预检闸门**：进入卸载流程之前逐文件语法解析，失败即拒绝重载——旧实例未卸载、继续服务，语法错误永远不会把模块推进"半死状态"（超大包超过文件数上限时跳过预检）
- **缓存兜底**：`top_level` 元数据缺失时按「旧模块对象 `__name__` 前缀 → 模块类 `__module__` 前缀」两级推导清理范围；重载同时清除源文件字节码缓存（`__pycache__`），同秒同长度的小改写也能生效
- **身份核对**：重载成功后断言新旧类身份变化，未变化（C 扩展等清不掉的缓存）显式告警并随 `module.reload` 事件携带 `identity_changed: false`；`module.get_info()` 以 `running_identity` / `stale` 字段暴露"注册版本 ≠ 运行版本"
- **失败可查**：load 失败现场（异常 + traceback）可经 `module.last_error(名字)` / `get_info()["last_error"]` 直接查询，失败路径同时清洗该模块 import 缓存——"改完代码再 reload 一次"必定读到新代码
- 重载会把原本懒加载的模块强制激活（显式日志）；`reload_all_modules()` 则保持懒加载策略、仅将重载前处于已加载态的模块重新激活，归眠（休眠）中的模块保持归眠
- `reload_all_modules()` 按依赖拓扑序重新加载，单模块失败仅记录诊断并跳过（无整体回滚——on_unload 副作用不可撤销，与单模块热重载的尽力而为语义一致）；重载失败已回滚的场景同样如此，日志会明确提示旧实例处于已收尾状态

## 适配器热重载架构

适配器代码级热重载（2.11）与模块管线同构：`sdk.adapter.reload(平台名)` / `sdk.reload_adapter(平台名)` 对**本地插件**与 **PyPI 安装包**两种来源执行——

```mermaid
flowchart TD
    A["sdk.adapter.reload(平台名)"] --> B["语法预检（逐文件解析）<br/>失败即拒绝重载，旧适配器继续服务"]
    B --> C["快照：adapterInfo / 实例 / 启动态 /<br/>启动任务 / bots / sys.modules 条目"]
    C --> D["unload（shutdown 即清理：<br/>路由/事件/命令/任务/连接/bot offline + 注销）"]
    D --> E["清缓存：__pycache__ 字节码 →<br/>sys.modules 子树 → invalidate_caches<br/>→ finder 缓存 → 插件路径记录"]
    E --> F{"来源？"}
    F -->|"插件目录"| G["重扫描 plugins/（discover_adapters）"]
    F -->|"PyPI 安装包"| H["重查 entry-point 并重导入<br/>（top_level 清理 + 类 __module__ 兜底）"]
    G --> I["重新 register + startup（原运行态）<br/>核对类身份（假重载告警）"]
    H --> I
    I --> J["adapter.reload 事件<br/>identity_changed / version_old→new / was_started"]
    G -.->|"插件已删除"| K["从加载结果移除"]
    H -.->|"entry-point 已消失"| K
    I -.->|"失败"| L["回滚：恢复 sys.modules /<br/>注册存根 / 实例 / 启动态"]
```

**与模块管线的差异：**

- 适配器无懒加载与依赖级联：重载**不级联**依赖它的其它适配器（仅告警——依赖方经注册表间接消费，无实例级联语义）
- 启动是异步链（`startup` 经 `_run_adapter` 派发，含依赖跳过与指数退避重试）：启动暂时失败**不判重载失败**（代码已换新），结果经 `adapter.status.change` 播报
- `register()` 的实例重用陷阱（类同对象则旧实例被复用）由「pyc 清理 + sys.modules 清除 + 身份核对」三件套兜底
- 生命周期事件：`adapter.reload`（payload 携带 `adapter_name` / `success` / `full` / `duration_ms` / `identity_changed` / `version_old→new` / `was_started` / `source`）



====
快速上手
====


### 快速开始

# 快速开始

> **这是你的第一步。** 5 分钟从零跑起一个 ErisPulse 机器人——先看效果，再展开每一步。

## 60 秒效果：先让机器人回你一句话

**1. 安装**（Python >= 3.11）：

```bash
pip install ErisPulse
```

**2. 初始化项目**。向导会让你设置项目名、选择要接入的平台适配器并完成配置，然后生成 `main.py` 和 `config/config.toml`：

```bash
epsdk init
```

**3. 打开 `main.py`，替换为这 9 行代码**：

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("ping", help="测试机器人是否在线")
async def ping_handler(event):
    await event.reply("Pong！机器人运行正常。")

if __name__ == "__main__":
    import asyncio
    asyncio.run(sdk.run(keep_running=True))
```

**4. 运行**：

```bash
epsdk run main.py
```

终端会输出框架启动日志和适配器的连接信息。这时在你接入的平台里给机器人发 `/ping`，它会回复：

> Pong！机器人运行正常。

看到这条回复，说明框架、适配器、事件处理这条链路已经打通。没跑通？直接翻到文末[遇到问题](#遇到问题)；跑通了，往下看每一步还有哪些选择。

## 安装 ErisPulse：三种方式

上面用的是最直接的 pip。按你的环境选择：

### 使用 pip 安装

确保你的 Python 版本 >= 3.11，然后使用 pip 安装：

```bash
pip install ErisPulse
```

如果你已安装 [uv](https://github.com/astral-sh/uv)，也可以使用 `uv pip install ErisPulse`，安装速度更快。

只想把 `epsdk` 命令行工具装到全局、不污染项目环境时，推荐 `uv tool install`：

```bash
uv tool install ErisPulse
```

安装后 `epsdk` 全局可用：在项目目录内运行时会自动感知项目 `.venv`（`epsdk install` 装进项目环境、`epsdk run` 用项目环境运行），框架本体由工具环境提供。详见[安装参考](user-guide/installation.md)。

### 一键安装脚本（新环境推荐）

安装脚本会自动检测您的环境（Docker、Python、uv），并引导您选择最适合的安装方式，支持多语言（中文/English/日本語/Русский/繁體中文）。

Windows (PowerShell):
```powershell
irm https://get.erisdev.com/install | iex
```

macOS / Linux:
```bash
curl -fsSL https://get.erisdev.com/install | bash
```

> [!NOTE]
> macOS 自带的 bash 为 3.2，需先执行 `brew install bash`。

脚本会引导您完成：

- **Docker 安装**（检测到 Docker 时推荐）：选择镜像源（Docker Hub / GHCR）、版本通道（稳定版 / 预发布版）、Dashboard 管理面板配置、端口设置
- **全局 CLI 安装（uv tool，推荐）**：将 `epsdk` 安装为全局命令，无需虚拟环境，uv 自动管理 Python（系统版本过低亦可）；项目目录内运行时自动感知项目 `.venv`
- **传统安装**：自动创建虚拟环境、选择 ErisPulse 版本、可选安装 Dashboard 管理面板模块

### 使用 Docker

Docker 镜像已内置 ErisPulse 框架和 Dashboard 管理面板，支持 `linux/amd64` 和 `linux/arm64` 架构。

```bash
# 下载 docker-compose.yml
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# 设置 Dashboard 令牌并启动
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

<details>
<summary>Docker Hub 不可用？</summary>

使用 GitHub Container Registry 镜像，修改 `docker-compose.yml` 中的 image：

```yaml
image: ghcr.io/erispulse/erispulse:latest
```

</details>

启动后访问 `http://<host>:8000/Dashboard`，使用设置的令牌登录。

## 初始化项目

### 交互式初始化（推荐）

```bash
epsdk init
```

这将启动一个交互式向导，引导您完成：
- 项目名称设置
- 日志级别配置
- 服务器配置（主机和端口）
- 适配器选择和配置
- 项目结构创建

### 快速初始化

```bash
# 指定项目名称的快速模式
epsdk init -q -n my_bot

# 或者只指定项目名称
epsdk init -n my_bot
```

### 手动创建项目

如果更喜欢手动创建项目：

```bash
mkdir my_bot && cd my_bot
epsdk init
```

## 安装模块

### 通过 CLI 安装

```bash
epsdk install Yunhu AIChat
```

### 查看可用模块

```bash
epsdk list-remote
```

### 交互式安装

不指定包名时进入交互式安装界面：

```bash
epsdk install
```

## 运行项目

```bash
# 普通运行
epsdk run main.py

# 热重载模式（开发时推荐）
epsdk run main.py --reload
```

## 启用 IDE 补全（可选）

ErisPulse 动态发现模块/适配器，IDE 默认无法补全平台特有方法。
运行以下命令生成类型存根：

```bash
epsdk types
```

生成后用导入的类型作为变量标注即可获得精确补全（详见 [IDE 补全指南](./getting-started/ide-completion.md)）：

```python
from _ep_types import Yunhu
from ErisPulse import sdk

adapter: Yunhu = sdk.adapter.get("yunhu")
await adapter.Send.To("group", "123").Board(...)  # 补全平台特有方法
```

## 项目结构

初始化后的项目结构：

```
my_bot/
├── config/
│   └── config.toml          # 配置文件
└── main.py                  # 入口文件

```

## 配置文件

基本的 `config.toml` 配置：

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000

[ErisPulse.logger]
level = "INFO"

[Yunhu_Adapter]
# 适配器配置
```



### 创建第一个机器人

# 创建第一个机器人

> [!TIP]
> **什么时候需要读这篇**：机器人已经能跑，想写出第一个 `/hello` 命令处理器、搞懂 `sdk.run` 与命令装饰器各自在做什么。如果还没装好 ErisPulse、初始化项目，先完成 [5 分钟快速开始](../quick-start.md) 的「安装」「初始化项目」「运行项目」三步；不需要则跳过。

跑通快速开始只是第一步——这篇带你写出第一个命令处理器，并解释每一行代码在框架里发生了什么。

## 第一步：编写第一个命令

打开 `main.py`，编写一个简单的命令处理器：

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("hello", help="发送问候消息")
async def hello_handler(event):
    """处理 hello 命令"""
    user_name = event.get_user_nickname() or "朋友"
    await event.reply(f"你好，{user_name}！我是 ErisPulse 机器人。")

@command("ping", help="测试机器人是否在线")
async def ping_handler(event):
    """处理 ping 命令"""
    await event.reply("Pong！机器人运行正常。")

async def main():
    """主入口函数"""
    print("正在启动 ErisPulse...")
    
    # keep_running=True（默认）：框架阻塞维持运行，直到收到关闭信号（如 Ctrl+C）
    await sdk.run(keep_running=True)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
```

### `keep_running` 参数

`sdk.run(keep_running)` 控制框架是否阻塞维持运行：

- **`keep_running=True`（默认）**：`run()` 会一直阻塞，直到收到关闭信号（如 Ctrl+C），适合纯 bot 应用。
- **`keep_running=False`**：`run()` 初始化完成后立即返回，**框架并不会卸载**——已启动的适配器/模块仍作为后台任务继续处理消息事件，你可以接着执行自己的逻辑，直到事件循环结束框架才随之关闭。例如：

```python
async def main():
    await sdk.run(keep_running=False)   # 初始化后立即返回
    # 框架已在后台运行，这里可以继续做别的事
    while True:
        await asyncio.sleep(3600)
        print("每小时检查一次")
```

> 除了 `run()` 的两种模式，还有 `init()`/`uninit()` 手动控制生命周期、单独启停适配器/路由等更精细的方式，见 [启动流程与手动控制](../advanced/startup.md)。

## 第二步：运行机器人

```bash
# 普通运行
epsdk run main.py

# 开发模式（支持热重载）
epsdk run main.py --reload
```

## 第三步：测试机器人

在你的聊天平台中发送命令：

```
/hello
```

你应该会收到机器人的回复。

## 代码说明

### 命令装饰器

```python
@command("hello", help="发送问候消息")
```

- `hello`：命令名称，用户通过 `/hello` 调用
- `help`：命令帮助说明，在 `/help` 命令中显示

### 事件参数

```python
async def hello_handler(event):
```

`event` 参数是一个 Event 对象，包含：
- 消息内容：`event.get_text()`
- 发送者信息：`event.get_user_id()`、`event.get_user_nickname()`
- 平台信息：`event.get_platform()`
- 群组信息：`event.get_group_id()`
- 原始数据：`event.get_raw()`

> 完整的 Event 对象方法请参考 [Event 包装类详解](../developer-guide/modules/event-wrapper.md)。

### 发送回复

```python
await event.reply("回复内容")
```

`event.reply()` 是一个便捷方法，用于向发送者发送消息。

## 扩展：添加更多功能

ErisPulse 提供了丰富的事件处理和数据处理能力：

- **消息监听**：使用 `@message.on_message()` 监听各类消息 → [事件处理入门](event-handling.md)
- **通知监听**：使用 `@notice.on_friend_add()` 等监听系统通知 → [事件处理入门](event-handling.md)
- **数据存储**：使用 `sdk.storage.get/set` 持久化数据 → [常见任务示例](common-tasks.md)

## 常见问题

### 命令没有响应？

1. 检查适配器是否正确配置，确认 `config/config.toml` 中适配器的 `status` 为 `true`
2. 查看终端日志输出，确认是否有错误信息（特别是 `ERROR` 级别日志）
3. 确认命令前缀是否正确（默认是 `/`），可在配置文件中查看 `[ErisPulse.event.command]` 部分
4. 确认命令名称拼写正确，注意大小写敏感性设置

### 如何修改命令前缀？

在 `config.toml` 中添加：

```toml
[ErisPulse.event.command]
prefix = "!"
case_sensitive = false
```

### 如何支持多平台？

ErisPulse 使用 OneBot12 标准统一了不同平台的事件格式，`@command` 和 `@message` 注册的处理器会自动接收所有平台的事件。通过 `event.get_platform()` 可以区分来源平台：

```python
@command("hello")
async def hello_handler(event):
    platform = event.get_platform()
    
    if platform == "yunhu":
        await event.reply("你好！来自云湖")
    elif platform == "telegram":
        await event.reply("Hello! From Telegram")
    else:
        await event.reply("你好！")
```

> 更多多平台适配技巧请参考 [常见任务示例](common-tasks.md#多平台适配)。



### 基础概念

# 基础概念

> [!NOTE]
> **L1 核心必读**——文档首页「L1 核心五篇」中的第 2 篇（模块开发入门 → **基础概念** → Event 包装类 → 配置文件说明 → 异常捕获）。

一条消息从用户发出到机器人回复，中间经过了哪些组件？适配器和模块各自负责什么？读完这篇，写处理器时遇到的设计问题你都能自己回答，而不是只能照抄示例。

## 事件驱动架构

ErisPulse 采用事件驱动架构，所有的交互都通过事件来传递和处理。

### 事件流程

```
用户发送消息
      │
      ▼
平台接收
      │
      ▼
适配器接收平台原生事件
      │
      ▼
转换为 OneBot12 标准事件
      │
      ▼
提交到事件系统
      │
      ▼
分发给已注册的处理器
      │
      ▼
模块处理事件
      │
      ▼
通过适配器发送响应
      │
      ▼
平台显示给用户
```

### OneBot12 标准

ErisPulse 使用 OneBot12 作为核心事件标准。OneBot12 是一个通用的聊天机器人应用接口标准，定义了统一的事件格式。

所有适配器都将平台特定的事件转换为 OneBot12 格式，确保代码的一致性。

## 核心组件

### 1. SDK 对象

SDK 是所有功能的统一入口点，提供对核心组件的访问。

```python
from ErisPulse import sdk

# 访问核心模块
sdk.storage    # 存储系统
sdk.config     # 配置系统
sdk.logger     # 日志系统
sdk.adapter    # 适配器系统
sdk.module     # 模块系统
sdk.router     # 路由系统
sdk.client     # HTTP 客户端
sdk.lifecycle  # 生命周期系统
```

> [!WARNING]
> **统一从根导入**：`from ErisPulse.Core import adapter` / `import ErisPulse.Core.adapter`
> 这类写法绑定到的是**管理器实例**（`AdapterManager` 单例）而非子模块——`ErisPulse.Core`
> 包的 re-export 会遮蔽同名子模块。写测试、patch 或需要模块对象本身时，请一律使用
> `from ErisPulse import sdk` 根导入（`sdk.adapter` 即管理器实例）。

### 2. Event 对象

Event 对象封装了事件数据，提供了便捷的访问方法。

```python
@command("info")
async def info_handler(event):
    # 获取事件信息
    event_id = event.get_id()
    user_id = event.get_user_id()
    platform = event.get_platform()
    text = event.get_text()
    
    # 发送回复
    await event.reply(f"用户: {user_id}, 平台: {platform}")
```

### 3. 适配器

适配器是 ErisPulse 与外部平台之间的桥梁。

**职责：**
- 接收平台原生事件
- 转换为 OneBot12 标准格式
- 将标准格式事件发送到平台

**示例适配器：**
- Yunhu 适配器：与云湖平台通信
- Telegram 适配器：与 Telegram Bot API 通信
- OneBot11 适配器：与 OneBot11 兼容的应用通信
- Email 适配器：处理邮件收发

### 4. 模块

模块是功能扩展的基本单位，可以：

- 注册事件处理器
- 实现业务逻辑
- 调用适配器发送消息
- 使用核心模块提供的服务

#### 模块发现机制

ErisPulse 通过 Python 的 `importlib.metadata.entry_points` 发现已安装的模块。模块在 `pyproject.toml` 中声明入口点：

```toml
[project.entry-points."erispulse.module"]
MyModule = "my_package:Main"
```

SDK 初始化时会扫描所有 `erispulse.module` 组的入口点，将模块类注册到 `ModuleManager`，然后按依赖关系拓扑排序后依次初始化。

#### 最小可用模块

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse import sdk

class Main(BaseModule):
    def __init__(self):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")

    async def on_load(self, event):
        self.logger.info("模块已加载")

    async def on_unload(self, event):
        self.logger.info("模块已卸载")
```

#### 模块生命周期

- **注册**：SDK 发现模块类并注册到管理器
- **加载**：创建模块实例，调用 `on_load(event)`（`event = {"module_name": "MyModule"}`）
- **卸载**：调用 `on_unload(event)`，清理资源

#### 加载策略

通过 `get_load_strategy()` 声明模块的加载行为：

```python
from ErisPulse.loaders import ModuleLoadStrategy

class Main(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,   # 是否懒加载（默认 True）
            priority=0        # 加载优先级，数值越大越先初始化
        )
```

- **`lazy_load=True`（默认）**：模块在首次被 `sdk.MyModule` 访问时才初始化，减少启动时间
- **`lazy_load=False`**：SDK 启动时立即初始化，适合需要监听生命周期事件或执行定时任务的模块
- **`priority`**：同优先级的模块按注册顺序加载；数值越大越先初始化

> 详细的懒加载机制说明请参考 [懒加载系统](../advanced/lazy-loading.md)。

## 事件类型

ErisPulse 支持 5 类事件：

| 事件类型 | 装饰器 | 说明 |
|---------|--------|------|
| 消息事件 | `@message.on_message()` | 用户发送的任何消息（私聊、群聊） |
| 命令事件 | `@command("name")` | 以命令前缀开头的消息（如 `/hello`） |
| 通知事件 | `@notice.on_friend_add()` 等 | 系统通知（好友添加、群成员变化等） |
| 请求事件 | `@request.on_friend_request()` 等 | 用户请求（好友请求、群邀请） |
| 元事件 | `@meta.on_connect()` 等 | 系统级事件（连接、断开、心跳） |

> 各事件类型的详细用法和代码示例请参考 [事件处理入门](event-handling.md)。

## 核心模块说明

### Storage（存储）

基于 SQLite 的键值存储系统，用于持久化数据。

```python
# 设置值
await sdk.storage.aset("key", "value")

# 获取值
value = await sdk.storage.aget("key", "default_value")

# 批量操作
await sdk.storage.aset_multi({
    "key1": "value1",
    "key2": "value2"
})

# 事务
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
```

### Config（配置）

TOML 格式的配置文件管理。

```python
# 获取配置
config = sdk.config.getConfig("MyModule", {})

# 设置配置
sdk.config.setConfig("MyModule", {"key": "value"})

# 读取嵌套配置
value = sdk.config.getConfig("MyModule.subkey", "default")
```

### Logger（日志）

模块化日志系统。

```python
# 记录日志
sdk.logger.info("这是一条信息")
sdk.logger.warning("这是一条警告")
sdk.logger.error("这是一条错误")

# 获取子日志记录器
child_logger = sdk.logger.get_child("submodule")
child_logger.info("子模块日志")
```

**属性访问语法糖**

除了使用 `get_child()` 方法外，你还可以通过**属性访问**的方式创建子logger，这是一种更简洁的**语法糖**写法：

```python
# 通过属性访问创建子logger
sdk.logger.mymodule.info("模块消息")

# 支持嵌套访问
sdk.logger.mymodule.database.info("数据库消息")
```

### Router（路由）

HTTP 和 WebSocket 路由管理，基于 FastAPI + Uvicorn。支持装饰器路由、中间件、分组、限流、CORS。

```python
from ErisPulse.Core import HttpRequest

@sdk.router.get("MyModule", "/api")
async def handler(request: HttpRequest):
    data = await request.json()
    return {"status": "ok"}
```

> 完整的路由 API（WebSocket、中间件、速率限制、CORS 等）请参考 [路由管理器](../advanced/router.md)。

### Client（网络客户端）

统一的网络客户端，聚合了 HTTP 请求、WebSocket 连接、连接池管理、自动重试、超时控制、请求统计和生命周期事件集成。

```python
from ErisPulse.Core import client

# HTTP 请求
resp = await client.get("https://api.example.com/users")
data = await resp.json()

# 带重试和超时
resp = await client.get(url, timeout=30, max_retries=3)

# WebSocket 连接
ws = await client.ws_connect("wss://example.com/ws")
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

> 完整的网络客户端 API 请参考 [网络客户端](../advanced/client.md)。

## SendDSL 消息发送

适配器提供链式调用的消息发送接口。

### 基础发送

```python
# 获取适配器实例
yunhu = sdk.adapter.get("yunhu")

# 发送消息
await yunhu.Send.To("user", "U1001").Text("Hello")

# 指定发送账号
await yunhu.Send.Using("bot1").To("group", "G1001").Text("群消息")
```

### 链式修饰

```python
# @用户
await yunhu.Send.To("group", "G1001").At("U2001").Text("@消息")

# 回复消息
await yunhu.Send.To("group", "G1001").Reply("msg123").Text("回复")

# @全体
await yunhu.Send.To("group", "G1001").AtAll().Text("公告")
```

### Event 回复方法

Event 对象提供了便捷的回复方法：

```python
@command("test")
async def test_handler(event):
    # 简单文本回复
    await event.reply("回复内容")
    
    # 发送图片
    await event.reply("http://example.com/image.jpg", method="Image")
    
    # 发送语音
    await event.reply("http://example.com/voice.mp3", method="Voice")
```

## 懒加载系统

ErisPulse 默认启用模块懒加载，模块只在首次被访问（如 `sdk.MyModule`）时才初始化，显著提高启动速度。

```python
from ErisPulse.loaders import ModuleLoadStrategy

class Main(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,   # 启用懒加载（默认）
            priority=0        # 加载优先级，数值越大越先初始化
        )
```

**需要禁用懒加载的场景（`lazy_load=False`）：**
- 监听生命周期事件的模块（如 `core.init.complete`）
- 启动定时任务或后台服务的模块
- 需要在其他模块加载前完成初始化的模块

> 详细的懒加载机制和注意事项请参考 [懒加载系统](../advanced/lazy-loading.md)。



### 事件处理入门

# 事件处理入门

> [!TIP]
> **什么时候需要读这篇**：想让机器人响应消息、命令、通知、请求，或要实现等待回复 / 多轮对话、排查"命令为什么没触发"时读。只想了解框架设计，看 [基础概念](basic-concepts.md) 即可；不需要则跳过。

事件处理器就是机器人"听懂"用户并作出反应的地方——这篇按五类事件给出可直接复制的写法，并覆盖参数解析、权限、节流、多轮交互这些实战场景。

## 事件类型概览

ErisPulse 支持以下事件类型：

| 事件类型 | 说明 | 适用场景 |
|---------|------|---------|
| 消息事件 | 用户发送的任何消息 | 聊天机器人、内容过滤 |
| 命令事件 | 以命令前缀开头的消息 | 命令处理、功能入口 |
| 通知事件 | 系统通知（好友添加、群成员变化等） | 欢迎消息、状态通知 |
| 请求事件 | 用户请求（好友请求、群邀请） | 自动处理请求 |
| 元事件 | 系统级事件（连接、心跳） | 连接监控、状态检查 |

> 各类型均有泛型注册器：`notice.on_notice()` / `request.on_request()` / `meta.on_meta()`
> （接收该类型全部事件）；细分装饰器（如 `on_group_increase`）只订阅对应子类型，优先使用细分装饰器。

## 消息事件处理

> **强烈建议**：为事件处理器的 `event` 参数添加 `Event` 类型注解——运行时不写也能跑（框架分发时传入的就是 Event 实例），注解服务于 IDE 补全与静态检查；为获得**模块/适配器自定义方法**的补全，在项目根目录跑一次 `epsdk types` 生成类型存根（见 [IDE 补全](../getting-started/ide-completion.md)）。

### 监听所有消息

```python
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def message_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    sdk.logger.info(f"收到 {user_id} 的消息: {text}")
```

### 监听私聊消息

```python
from ErisPulse.Core.Event import Event
@message.on_private_message()
async def private_handler(event: Event):
    user_id = event.get_user_id()
    await event.reply(f"你好，{user_id}！这是私聊消息。")
```

### 监听群聊消息

```python
from ErisPulse.Core.Event import Event
@message.on_group_message()
async def group_handler(event: Event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"群 {group_id} 中 {user_id} 发送了消息")
```

### 监听@消息

```python
from ErisPulse.Core.Event import Event
@message.on_at_message()
async def at_handler(event: Event):
    # 获取被@的用户列表
    mentions = event.get_mentions()
    await event.reply(f"你@了这些用户: {mentions}")
```

### 通配符与正则监听

四个消息装饰器（`on_message` / `on_private_message` / `on_group_message` /
`on_at_message`）均支持 `pattern`（glob 通配符）与 `regex`（正则），不匹配的消息
**不会触发**处理器：

```python
from ErisPulse.Core.Event import Event
# glob 通配符：* 任意串、? 单字符、[seq] 字符集
@message.on_message(pattern="签到*")
async def signin_handler(event: Event):
    await event.reply("签到成功")

# 正则：匹配金额
@message.on_message(regex=r"\d+\s*元")
async def price_handler(event: Event):
    await event.reply(f"收到金额：{event.get_text()}")

# pattern 与 regex 同时给出 → 两者都须匹配
@message.on_message(pattern="*元", regex=r"\d+\s*元")
async def combined_handler(event: Event):
    pass
```

`wait_reply` 同样支持这两个参数（见[等待回复](../developer-guide/modules/event-wrapper.md#等待回复功能)）。

## 命令事件处理

### 基本命令

```python
from ErisPulse.Core.Event import command

@command("help", help="显示帮助信息")
async def help_handler(event):
    help_text = """
可用命令：
/help - 显示帮助
/ping - 测试连接
/info - 查看信息
    """
    await event.reply(help_text)
```

### 命令别名

```python
@command(["help", "h"], aliases=["帮助"], help="显示帮助信息")
async def help_handler(event):
    await event.reply("帮助信息...")
```

用户可以使用以下任何方式调用：
- `/help`
- `/h`
- `/帮助`

### 命令参数

```python
@command("echo", help="回显消息")
async def echo_handler(event):
    # 获取命令参数
    args = event.get_command_args()
    
    if not args:
        await event.reply("请输入要回显的消息")
    else:
        await event.reply(f"你说了: {' '.join(args)}")
```

参数保留用户输入的原始大小写（即使配置为大小写不敏感，
命令名匹配归一也不会影响参数内容）。

### 声明式参数与选项（args= / options=）

手动解析参数需要自己处理类型转换与错误提示。声明 `args=` / `options=` 后，
框架在权限检查通过后自动解析命令参数并**按名注入处理器**；用户输入错误时
自动回复本地化提示与用法（不会抛异常崩溃），`/help <命令>` 也会自动展示用法：

```python
@command(
    "roll",
    args="<count:int> [sides:int=6]",
    options={"verbose": "-v/--verbose", "label": "--label"},
    help="掷骰子",
)
async def roll_handler(event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
    total = sum(random.randint(1, sides) for _ in range(count))
    await event.reply(f"掷了 {count} 次 {sides} 面骰，总点数：{total}")
```

`args=` 位置参数语法：`<count:int>` 必填、`[sides:int=6]` 可选（含默认值）。支持类型：

| 类型 | 示例输入 | 说明 |
|------|---------|------|
| `str` | `hello` | 文本（缺省类型） |
| `int` / `float` | `3` / `0.5` | 数值 |
| `bool` | `是` / `yes` / `はい` / `да` / `true` / `no` / `取消` | 布尔值，复用交互确认（`Event.confirm()`）的确认词表 |
| `literal` | `<mode:literal=fast|slow>` | 枚举，仅接受列出的值；可选形式默认取首个 |
| `duration` | `90s`、`1h30m`、`1d` | 时长，按秒折算为 float |
| `rest` | `<text:rest>` | 剩余全部文本（必须位于最后） |

`options=` 选项为字典式声明：键为处理器参数名，值为旗标形式（多个别名以 `/` 分隔）。
注解为 `bool` 的参数是布尔旗标（出现即 `True`）；其余（缺省按 `str`）是带值选项，
支持 `--label hello` 与 `--label=hello` 两种取值，类型跟随处理器注解。
选项先被识别剔除，剩余 token 再按 `args=` 解析（`rest` 覆盖剔除选项后的剩余文本）。

**行为要点**：

- 权限检查先于参数解析——无权限用户不会触发解析
- 解析失败（类型不符 / 缺少参数 / 参数过多 / 未知选项）自动回复本地化错误 + 用法，命令仍被认领
- 声明的参数名必须存在于处理器签名中，否则注册期抛 `ValueError`
- 不声明 `args=` / `options=` 的命令行为完全不变（向后兼容）

### 命令治理（cooldown= / rate_limit= / usage_limit= / deprecated=）

手写冷却计时、限流窗口、使用配额、废弃提示可用声明替代，四者可任意组合。

**冷却**——时长语法与 `args=` 的 `duration` 类型一致（如 `"30s"`、`"1h30m"`、`"1d"`）：

```python
@command("daily", cooldown="1d", cooldown_key="user", cooldown_reply="今天已签到")
async def daily_handler(event):
    await event.reply("签到成功！")
```

**限流**——滑动窗口声明 `"次数/窗口"`（如 `"5/minute"`、`"10/s"`、`"3/2m"`）：

```python
@command("search", rate_limit="5/minute", rate_limit_key="user")
async def search_handler(event):
    await event.reply("搜索结果")
```

**配额**——周期内总次数上限（如 `"100/day"`、`"10/hour"`、`"500/30d"`），超限拒绝执行：

```python
@command("translate", usage_limit="100/day", usage_limit_key="user",
         usage_limit_reply="今日翻译次数已用完")
async def translate_handler(event):
    ...
```

与冷却/限流不同，配额计数**经存储持久化**（KV 键 `erispulse.usage.<key>`，重启不丢）：
存储不可达时自动退化为纯内存计数并告警（此时配额重启清零）。计数随配额周期
切换自动清零，模块卸载时清理。

**废弃**——调用时自动回复废弃文案，`deprecated_reject=True` 拒绝执行：

```python
@command("oldcmd", deprecated="请用 /newcmd", deprecated_reject=True)
async def old_handler(event): ...
```

键粒度（`cooldown_key=` / `rate_limit_key=`）：`"user"`（默认，同一用户共享）、
`"session"`（同一会话共享，如同一群）、`"global"`（所有用户所有会话共享）。

**行为要点**：

- 冷却 / 限流 / 配额命中默认**静默丢弃**（对称于作用域静默）；声明 `cooldown_reply=` / `rate_limit_reply=` / `usage_limit_reply=` 后命中即回复该文案
- 命令命中即认领——治理命中的命令不会漏给低优先级消息处理器
- 治理判定位于全部权限检查与参数解析通过、实际执行前：无权限用户不触发，参数错误不消耗
- 同时声明冷却与限流时冷却先判（冷却命中不占限流窗口）；配额在冷却/限流判定之后
- `deprecated=` 默认回复文案后**继续执行**；`deprecated_reject=True` 拒绝执行（`command.executed` 钩子记 `success=False, error="deprecated"`）
- `/help` 列表与单命令帮助自动显示废弃标记与文案
- 冷却与限流状态为进程内内存，模块卸载时自动清理；跨进程共享 / 重启持久化不在范围内（**usage 配额计数除外**——经存储持久化，见上节）
- 声明在注册期校验（fail-fast）：语法非法、键粒度非白名单值、reply 未搭配主声明均抛 `ValueError`

### 处理器节流（throttle=）与防抖（debounce=）

消息处理器防刷屏声明——同键事件在间隔内至多处理一条，其余静默丢弃：

```python
from ErisPulse import sdk

@sdk.message.on_message(throttle="2s", throttle_key="user")
async def handler(event): ...
```

防抖与节流互补：**窗口内只执行最后一条**，前序待执行任务自动取消（适合
"停止输入后再处理"的搜索联想类场景）：

```python
@sdk.message.on_message(debounce="2s", debounce_key="user")
async def search(event): ...
```

`on_message` / `on_private_message` / `on_group_message` / `on_at_message`
均支持；`throttle_key=` / `debounce_key=` 与命令治理同一套键粒度
（user / session / global），时长语法与 `duration` 一致。节流与 `pattern=` /
`regex=` 等既有条件叠加生效（全部满足才触发）；间隔内丢弃仅记 TRACE 日志；
声明在注册期校验；`throttle=` 与 `debounce=` 语义互斥（同时声明抛 `ValueError`）。

> **防抖不半途掐断业务**：只有尚未越过等待窗口的待执行任务会被取消；已经
> 越窗、正在执行中的处理器不会被新事件取消（避免停在任意 await 点产生
> 部分副作用）。

### 依赖注入（Depends）

公共依赖（数据库会话、配置读取等）可抽为依赖函数，处理器以
`Depends(依赖函数)` 作为参数默认值声明，框架在调用前自动以上下文对象
调用依赖函数并按名注入：

```python
from ErisPulse.Core import Depends

async def get_session(event):
    return await sdk.module.call("DB", "get_session")

@command("admin")
async def admin_handler(event, db=Depends(get_session)):
    ...
```

默认开启**请求级缓存**：同一次事件分发内，相同依赖函数只解析一次、所有
注入点共享结果（如 `get_db` 在一次事件中只建一次数据库会话）；跨请求自动
不复用。可用 `Depends(get_db, use_cache=False)` 关闭单条依赖的缓存。

覆盖全部框架注入点——命令处理器、事件处理器（`message.on_message()` 等）、
生命周期钩子（`sdk.lifecycle.on`）、SSE 路由处理器。依赖函数的第一个参数
是注入点上下文对象（事件场景为 `Event`，生命周期为事件 `data`，
路由为 `HttpRequest` / `SseEmitter`）；同步与异步依赖函数均可声明。

**声明其它模块的服务**（语法糖）：

```python
@command("query")
async def query_handler(event, session=Depends.module("DB", "get_session")):
    ...
```

`Depends.module(模块名, 方法名, *固定参数)` 等价于在依赖函数内调用
`sdk.module.call(...)`。模块实例化（`__init__`）不在覆盖范围——实例化时无
上下文对象；FastAPI 承载的 HTTP 路由请用 FastAPI 原生 `fastapi.Depends`。

**行为要点**：

- 声明在注册期校验（fail-fast）：依赖不可调用、或与 `args=` / `options=` 参数重名时抛 `ValueError`
- 依赖函数抛出的异常与处理器自身异常同口径处理（命令自动回复错误）
- 不声明 `Depends` 的处理器零开销（分发期无任何反射）
- 生命周期钩子经 `lifecycle.emit_sync` 触发且声明了异步依赖（含 `Depends.module`）时，钩子整体调度到事件循环执行，`emit_sync` 返回时不保证已执行完；同步入口 `sdk.module.disable()` 调用的 `on_unload` 须使用同步依赖
- FastAPI 承载的 HTTP 路由请使用 FastAPI 原生 `fastapi.Depends`

### 命令组

```python
@command("admin.reload", group="admin", help="重新加载模块")
async def reload_handler(event):
    await event.reply("模块已重新加载")

@command("admin.stop", group="admin", help="停止机器人")
async def stop_handler(event):
    await event.reply("机器人已停止")
```

`group` 参数仅用于帮助列表归类；上面示例中的 `admin.reload` 是一个**整体命令名**
（点号只是命名风格，用户需输入 `/admin.reload`）。

### 子命令

命令名支持**空格分隔**的多 token 形式，实现 `/admin add`、`/admin user ban` 这样的子命令：

```python
@command("admin", help="管理命令")
async def admin_handler(event):
    await event.reply("用法：/admin add | /admin remove")

@command("admin add", help="添加管理员")
async def admin_add_handler(event):
    target = event.get_command_args()[0]
    await event.reply(f"已添加 {target}")

@command("admin remove", aliases=["a remove"], help="移除管理员")
async def admin_remove_handler(event):
    await event.reply("已移除")
```

匹配规则（**最长前缀匹配**）：

- `/admin add x` 优先命中 `admin add`，`event.get_command_args()` 返回 `["x"]`（子命令名之后的参数）
- 仅注册了 `admin` 时，`/admin add x` 命中 `admin`，`get_command_args()` 返回 `["add", "x"]`（历史行为不变）
- 别名支持多 token 形式（如 `a remove`），也可用单 token 别名（如 `a`）指向子命令
- 父子命令同时注册时，未注册的子命令输入（如 `/admin list x`）回落到父命令

**权限继承**：子命令未声明 `permission` 时，自动继承父链上最近声明了权限的祖先命令——
保护 `/admin` 即自动保护其下全部子命令；子命令自身声明的权限优先：

```python
def is_admin(event):
    return event.get_user_id() in {"user123"}

@command("admin", permission=is_admin, help="管理命令")
async def admin_handler(event):
    ...

# 无需重复声明 permission，自动继承 is_admin
@command("admin add", help="添加管理员")
async def admin_add_handler(event):
    ...
```

注意：`master=True` 与 `hidden` **不会**继承，需要时请在子命令上单独声明；
用户 ACL（黑白名单）按命令全名匹配，glob 规则如 `"admin*"` 可覆盖整组子命令。

`/help` 的命令总览中，子命令会自动挂到可见的父命令下缩进展示
（`admin` → `admin add` 缩进一级，`admin user` → `admin user ban` 缩进两级）。

### 命令权限与访问控制

命令权限分三层，从上到下逐层判定（**上层拒绝则不再看下层**）：

```python
# ① 命令权限 ACL（用户侧配置）：按命令的用户黑白名单，拒绝时回复"权限不足"
# ② master=True —— 仅框架主人可执行（框架自动检查，拒绝时回复"权限不足"）
@command("restart", master=True, help="重启模块")
async def restart_handler(event):
    await event.reply("模块已重启")

# ③ permission=调用函数 —— 命令自身的控制逻辑（返回 True 才执行）
def is_admin(event):
    return event.get_user_id() in {"user123", "user456"}

@command("panel", permission=is_admin, help="管理面板")
async def panel_handler(event):
    await event.reply("欢迎来到管理面板")
```

**命令用户 ACL**（`ErisPulse.event.overrides.acl`）：用户可为任意命令配置用户黑白名单，
命令名与用户标识条目均支持精确 / glob / `re:` 正则（如命令名 `"roll*"`、用户标识
`"onebot11:u_vip*"`），拒绝时回复"权限不足"：

```toml
# config.toml —— 仅允许 123456 执行 restart；666 一律拒绝
[ErisPulse.event.overrides.acl.restart]
allow = ["onebot11:123456"]
deny = ["onebot11:666"]
```

写在 `event.command.acl` / `event.command.default_allow` 下不生效：命令装载时检测到这两个键会告警提示迁移到 `event.overrides.*`。

判定顺序：`deny` 命中 → 拒绝；`allow` 非空且未命中 → 拒绝；未配置 ACL 时遵循
`event.overrides.acl_default_allow`（`false` = 严格模式，无 ACL 即拒；`true` 时交给开发者默认
`master=True` / `permission`）。运行时 API（命令名支持 glob）：

```python
from ErisPulse.Core.Event import command

command.allow_user("restart", "onebot11", "123456")   # 允许名单
command.deny_user("restart", "onebot11", "666")       # 拒绝名单
command.remove_acl("restart")                          # 清除黑白名单
command.get_acl("restart")                             # 查询当前名单
```

> 命令处理器从事件包导入：`from ErisPulse.Core.Event import command`；
> 也可经 SDK 事件包访问：`sdk.Event.command`（两者为同一单例）。
> 在模块内通常已随命令装饰器导入（`from ErisPulse.Core.Event import command`）。

跨命令 / 跨用户的**事件级**访问控制（某人 / 某群 / 某 Bot 的消息收不收）
走作用域**身份维度**（`scope.identity`）；**模块级**可用性（哪些模块能用）
走作用域**模块维度**（`scope.platforms / bots / sessions`）。
详见[作用域（scope）](../advanced/scope.md)。

> 建议：命令内部需要联动业务逻辑的用 `master=True` / `permission`；纯按用户 / 群做
> 访问控制的用作用域身份维度；控制模块可用性的用作用域模块维度。

### 命令优先级

```python
# 优先级数值越大，执行越早
@message.on_message(priority=10)
async def high_priority_handler(event):
    await event.reply("高优先级处理器")

@message.on_message(priority=1)
async def low_priority_handler(event):
    await event.reply("低优先级处理器")
```

### 并行事件处理

ErisPulse 事件系统采用**同优先级并行、不同优先级串行**的调度模型：

```
事件到达
    ↓
priority=10 组: [处理器C || 处理器D] 并行 → 合并结果
    ↓ (如未中断)
priority=0 组: [处理器A || 处理器B] 并行 → 合并结果
    ↓
...
```

- **同优先级并行**：优先级相同的多个处理器会同时执行，提高吞吐量
- **跨级串行**：不同优先级的组按顺序执行（数值越大越先执行），确保高优先级处理器先运行
- **Copy-On-Write**：处理器无修改时不创建副本，确保零开销
- **冲突处理**：同优先级多处理器修改同一字段时，使用最后修改值并记录警告日志
- **中断机制**：任意处理器调用 `event.done()`（默认）或 `event.done(claim=False)` 后，跳过后续低优先级组。认领与阻断的区别见下文[「链路控制：认领与阻断」](#链路控制认领与阻断)

```python
# 示例：同优先级处理器并行执行
@message.on_message(priority=0)
async def handler_a(event):
    # 处理任务A
    event['result_a'] = process_a()

@message.on_message(priority=0)
async def handler_b(event):
    # 与 handler_a 并行执行
    event['result_b'] = process_b()

# 不同优先级串行执行
@message.on_message(priority=10)
async def handler_c(event):
    # 优先级最高，最先执行
    pass
```

> **并发上限**：所有匹配 handler 的 Task 会**立即创建**，但通过一个信号量限制**同时在途执行数**，默认上限 **64**（`ErisPulse.framework.handler_max_concurrency`，支持热更新）。超过上限的 Task 在信号量上排队，等前面的完成后再进。事件洪峰时这就是你的「泄压阀」。
>
> **慢日志**：单个处理器耗时超过 **1 秒**时，框架会在日志打 WARNING（`handler_slow`）。`wait_reply` 的等待时间会从耗时里剔除，不会因为「等人回复」误报慢。

## 中间件：分发前改写与否决

中间件在事件分发**之前**顺序执行，防火墙、限流、事件脱敏等场景的正统实现点：

```python
from ErisPulse.Core import adapter

@adapter.middleware
async def firewall(data):
    if _is_banned(data.get("user_id")):
        return False          # 否决：事件被丢弃，不进入任何处理器，无出站副作用
    data["checked"] = True    # 返回 dict：改写载荷（与历史行为一致）
    # 返回 None：放行，载荷不变（历史行为）
    return data
```

| 返回值 | 行为 |
|--------|------|
| `False` | **否决**：事件立即丢弃，不进入任何处理器 |
| `dict` | 改写事件载荷后继续分发 |
| `None` | 放行，载荷不变 |

否决时框架输出 TRACE 日志并触发 `adapter.event.blocked` 生命周期钩子（携带中间件名与完整事件），供审计「事件为什么没响应」。

## 命令分发决策链：为什么命令没触发

一条命令消息依次经过：**命令文本判定（前缀匹配，随后是点名归属：`must_at_bot` 要求点名本账户，`ignore_other_mentions` 默认开启——消息以 @ 其它账户开头时不匹配，命令参数里的 @ 如 `/ban @某人` 不受影响）→ 命令名/别名命中（未命中附拼写建议）→ 命中即认领 → 作用域 → 用户 ACL → 主人 → 权限 → 冷却/限流 → 配额（usage）→ 废弃（deprecated，notice/rejected）→ 参数解析 → 执行**（中间件可在事件层否决，见上一节）。任何一步不满足即终止；治理命中（冷却/限流/配额）默认静默丢弃，权限类拒绝会回复用户，废弃按声明回复或拒绝。

测试中 `ErisPulse-Testing` 的 `dispatch()` 直接返回这条决策链（`DispatchTrace`，`trace.explain()` 输出逐行因果），生产环境可用 `ErisPulse.Core.Event.start_dispatch_trace()` 采集同样的记录。trace 显示 `must_at_bot` / 点名归属拒绝时，先确认适配器转换层是否产出了 mention 段（带 `user_id`）与事件 `self` 字段——两者的缺失行为见[事件转换器 - 点名归属判定的事件契约](../developer-guide/adapters/converter.md#点名归属判定的事件契约)。

此外 `ErisPulse.runtime` 提供三组排查诊断 API：`explain_module(模块名)` 回答"模块为什么没加载"（未注册 / 懒加载 / 配置禁用 / 依赖缺失 / SDK 版本不满足，逐项给原因），`explain_event(事件)` 回答"事件为什么没响应"（适配器未注册 / 身份拉黑 / 模块会话屏蔽 / 命令未命中），`explain_trace(trace_id)` 回答"这条消息收到后为什么没回"——按 trace-id 从会话 transcript 聚合完整出入站时间线并给出结论（收到未回 / 已回 / transcript 未启用）；配 `format_report()` 渲染人类可读结论。`explain_trace` 依赖[会话转录](../advanced/transcript.md)，未启用时明确返回该结论而不是空结果。

## 作用域过滤：为什么我的模块没收到消息

事件到达后有两道**静默**过滤（都不回复、不报错）：

1. **身份维度**（`ErisPulse.scope.identity`）：事件进入分发入口时，按 用户 > 群 > Bot > 适配器 判定收不收。
   被拒绝的**整个事件**直接丢弃，任何处理器（含命令分发器）都不会触发。
2. **模块维度**（`ErisPulse.scope`）：事件到达某模块的处理器/命令时，按 会话 > Bot > 平台 判定
   该模块是否可用，**不通过就静默跳过**。

```toml
# 例1：某群所有消息不传播
[ErisPulse.scope.identity.sessions.onebot11."group_123"]
deny = true

# 例2：把 MyModule 屏蔽在某个 Bot
[ErisPulse.scope.bots.onebot11."123456"]
blocked = ["MyModule"]
```

此时该群的消息到达时，`MyModule` 的命令与事件处理器**都不会被调度**。这不是 bug，是过滤机制——排查「模块没反应」时优先检查作用域的身份与模块绑定。

- 过滤日志只在 **TRACE** 级可见（`core.scope.identity_denied` / `core.scope.denied`），默认 INFO 看不到任何痕迹
- 框架级处理器（如命令分发器 `scope_exempt=True`）不受**模块维度**影响，但受**身份维度**影响（整个事件已丢弃）
- 命令执行前还有第三道：命令用户 ACL（拒绝时回复"权限不足"，见上节）
- 第四道是**事件覆写**（见下节）

> [!NOTE]
> **作用域过滤与事件认领（claim）的关系**：两道静默过滤都发生在处理器
> **调度之前**——被过滤跳过的处理器没有机会执行，自然也不参与
> `event.done()` / `mark_processed()` 的认领状态。事件是否已被认领，
> 只由**实际执行**的处理器（命令命中认领、回复命中认领、显式调用）决定；
> 作用域拒绝本身既不认领也不阻断（静默跳过，消息继续走完剩余分发链）。

> 作用域配置、匹配语法、运行时 API 见 [作用域（scope）](../advanced/scope.md)。

## 事件覆写：不改模块代码，覆写任意事件类型的行为

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

事件处理器在注册时声明的参数（`pattern` / `regex` / `master` / `hidden` 等）只是**开发者默认**。
统一覆写系统让用户按**事件类型**覆写任意模块的行为——OneBot12 标准类型
（meta / message / notice / request）与 ErisPulse 扩展类型（command）各自拥有专属的可覆写参数：

| 事件类型 | 可覆写参数 | 作用 |
|---------|-----------|------|
| `message` | `pattern` / `regex` / `detail_types` | 文本触发条件 + 消息子类型白名单 |
| `notice` | `detail_types` / `pattern` / `regex` | 通知子类型白名单 + 文本条件 |
| `request` | `detail_types` / `pattern` / `regex` | 请求子类型白名单 + 文本条件 |
| `meta` | `detail_types` | 元事件子类型白名单（connect / heartbeat 等） |
| `command` | `master` / `hidden` / `aliases` / `prefix` / `help` / `usage` | 命令实现参数（用户优先） |
| `acl`（command 专属） | `allow` / `deny` | 命令用户黑白名单（命令名与用户标识支持统一匹配语法） |

```toml
# message：覆写文本触发条件（与代码内条件 AND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice：只响应特定通知子类型
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command：覆写实现参数（用户优先——可收紧或放开开发者默认）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
hidden = true

# acl：命令用户黑白名单（命令名与用户标识条目支持精确 / glob / re: 正则）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]

# ACL 兜底（false = 严格模式：无 ACL 即拒）
acl_default_allow = true
```

运行时 API（`from ErisPulse.Core.Event import overrides` 或 `sdk.Event.overrides`，
**类型子命名空间**——每类型对称的 `set` / `get` / `delete` 三件套）：

```python
from ErisPulse.Core.Event import overrides

overrides.message.set("ChatModule", pattern="闲聊*")   # message 文本条件
overrides.notice.set("MyModule", detail_types=["group_increase"])
overrides.command.set("MyModule", "restart", master=True)  # 命令参数
overrides.acl.set("roll*", deny=["onebot11:u_bad"])    # 命令用户黑名单

overrides.message.get("ChatModule")     # {"pattern": "闲聊*"}
overrides.message.delete("ChatModule")  # 恢复开发者默认
```

- 覆写条件与处理器代码内条件**同时生效**（AND 语义）；`command` 参数与开发者声明**深合并**（覆写优先）
- `detail_types`：事件缺 `detail_type` 时放行（不误杀未知事件）
- `pattern` / `regex`：无文本的事件（connect / heartbeat 等）不受约束，直接放行
- `command` 覆写键 `master` 同步映射存储键 `must_master`；禁用命令统一走 `acl` deny
- **键名映射说明**：`overrides.command.set("My", "restart", master=True)` 的参数名
  `master` 仅为配置别名，实际存储键与 `get()` 返回值中的键名统一为 **`must_master`**
  （`get()` 返回 `{"must_master": true}`）——运行时判断读取的是存储键，请勿按
  `master` 键名读取
- 配置改了立即生效（热更新），格式校验告警（未知参数 / 坏条目忽略）

## 链路控制：认领与阻断

> [!NOTE]
> `event.done()` / `event.mark_processed()` 的 `claim=` / `stop=` 参数本特性需要 ErisPulse **2.7.1+**。

ErisPulse 将「认领」与「阻断」两个正交语义解耦，通过 `event.done()` 统一控制，便于在命令处理周围叠加日志、审计、权限等观察层。

**两个概念的准确定义：**

- **认领（claim）**：标记事件已被本处理器处理（写入 `_processed`）。命令分发器看到已认领的事件会**跳过去重**——避免同一消息被多个命令处理器重复处理。典型场景：命令匹配成功后认领，阻止命令分发器再介入。
- **阻断（stop）**：阻止事件向**更低优先级**处理器传播（写入 `_propagation_stopped`）。低优先级处理器（如 `on_message`）将不再看到该事件。典型场景：高优先级处理器已完整处理事件，不希望低优先级再执行。

| `event.done(...)` | 认领 | 阻断 | 场景 |
|-------------------|------|------|------|
| `event.done()` | ✔ | ✔ | 命令 / 处理器处理完的标准做法 |
| `event.done(stop=False)` | ✔ | ✘ | 仅认领，让低优先级观察者（日志 / 统计）继续看到 |
| `event.done(claim=False)` | ✘ | ✔ | 仅阻断（如防火墙 / 限流），但不做命令去重 |

`event.done(claim=, stop=)` 是 `event.mark_processed(claim=, stop=)` 的别名，二者参数与行为完全等价。

```python
@command("help")
async def help_cmd(event):
    event.done()            # 认领 + 阻断（命令处理完的标准做法）

@message.on_message(priority=50)
async def observer(event):
    event.done(stop=False)  # 仅认领：低优先级仍会执行（日志 / 统计）

@message.on_message(priority=100)
async def firewall(event):
    if denied(event):
        event.done(claim=False)  # 仅阻断：低优先级不执行，但不做去重
```

### 命令与回复的 block 配置

**命令命中即认领**：消息一旦匹配到已注册命令名（含子命令/别名），无论后续作用域或权限判定结果如何，都会被认领并默认阻断传播——被权限拒绝的命令不会再漏给低优先级消息处理器（消除"命令被拒后 on_message 又响应一次"的双重响应）。

可通过配置放行阻断，让低优先级观察者（日志 / 审计 / 权限）也能看到这些消息：

```toml
[ErisPulse.event.command]
block = false   # 命令消息继续流向低优先级处理器（认领不受影响，不会重复消费）

[ErisPulse.event.wait_reply]
block = false   # 被 wait_reply 消费的回复继续流向低优先级处理器
```

> 注意：`block` 只控制**阻断**（stop），不影响**认领**（claim）——命中的命令永远不会被消息处理器重复消费；未命中任何命令的消息照常流向消息处理器。

## 通知事件处理

### 好友添加

```python
from ErisPulse.Core.Event import notice

@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname() or "新朋友"
    await event.reply(f"欢迎添加我为好友，{nickname}！")
```

### 群成员增加

```python
@notice.on_group_increase()
async def member_increase_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"欢迎新成员 {user_id} 加入群 {group_id}")
```

### 群成员减少

```python
@notice.on_group_decrease()
async def member_decrease_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    await event.reply(f"成员 {user_id} 离开了群 {group_id}")
```

## 请求事件处理

### 好友请求

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    
    sdk.logger.info(f"收到好友请求: {user_id}, 附言: {comment}")
    
    # 可以通过适配器 API 处理请求
    # 具体实现请参考各适配器文档
```

### 群邀请请求

```python
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"收到群 {group_id} 的邀请，来自 {user_id}")
```

## 元事件处理

### 连接事件

```python
from ErisPulse.Core.Event import meta

@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"{platform} 平台已连接")

@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.warning(f"{platform} 平台已断开连接")
```

### 心跳事件

```python
@meta.on_heartbeat()
async def heartbeat_handler(event):
    platform = event.get_platform()
    sdk.logger.debug(f"{platform} 心跳检测")
```

### Bot 状态查询

当适配器发送 meta 事件后，框架自动追踪 Bot 状态，你可以随时查询：

```python
from ErisPulse import sdk

# 检查某个 Bot 是否在线
if sdk.adapter.is_bot_online("telegram", "123456"):
    telegram = sdk.adapter.get("telegram")
    await telegram.Send.To("user", "123456").Text("Bot 在线")

# 列出当前所有在线 Bot
bots = sdk.adapter.list_bots()
for platform, bot_list in bots.items():
    for bot_id, info in bot_list.items():
        print(f"{platform}/{bot_id}: {info['status']}")

# 获取完整状态摘要
summary = sdk.adapter.get_status_summary()
```

## 交互式处理

### 使用 reply 方法发送回复

`event.reply()` 方法支持多种修饰参数，方便发送带有 @、回复等功能的消息：

```python
# 简单回复
await event.reply("你好")

# 发送不同类型的消息
await event.reply("http://example.com/image.jpg", method="Image")  # 图片
await event.reply("http://example.com/voice.mp3", method="Voice")  # 语音

# @单个用户
await event.reply("你好", at_users=["user123"])

# @多个用户
await event.reply("大家好", at_users=["user1", "user2", "user3"])

# 回复消息
await event.reply("回复内容", reply_to="msg_id")

# @全体成员
await event.reply("公告", at_all=True)

# 组合使用：@用户 + 回复消息
await event.reply("内容", at_users=["user1"], reply_to="msg_id")
```

### 等待用户回复

```python
@command("ask", help="询问用户")
async def ask_handler(event):
    await event.reply("请输入你的名字:")
    
    # 等待用户回复，超时时间 30 秒
    reply = await event.wait_reply(timeout=30)
    
    if reply:
        name = reply.get_text()
        await event.reply(f"你好，{name}！")
    else:
        await event.reply("等待超时，请重新输入。")
```

> [!TIP]
> **等待期间命令仍然可用**（2.8.3+）：以命令前缀开头且命中已注册命令的
> 消息（如 `/cancel`）会**执行命令**而非作为回复内容，等待继续挂起——
> 用户可以随时取消/切换，命令执行完仍可继续回复。需要"等待吞掉一切文本"
> 的旧行为时：配置 `ErisPulse.event.wait_reply.cmdpass = true`，或单次
> `wait_reply(cmdpass=True)`。

### 带验证的等待回复

```python
@command("age", help="询问年龄")
async def age_handler(event):
    def validate_age(event_data):
        """验证年龄是否有效"""
        try:
            age = int(event_data.get_text())
            return 0 <= age <= 150
        except ValueError:
            return False
    
    await event.reply("请输入你的年龄 (0-150):")
    
    reply = await event.wait_reply(
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"你的年龄是 {age} 岁")
    else:
        await event.reply("输入无效或超时")
```

### 带回调的等待回复

```python
@command("confirm", help="确认操作")
async def confirm_handler(event):
    async def handle_confirmation(reply_event):
        text = reply_event.get_text().lower()
        
        if text in ["是", "yes", "y"]:
            await event.reply("操作已确认！")
        else:
            await event.reply("操作已取消。")
    
    await event.reply("确认执行此操作吗？(是/否)")
    
    await event.wait_reply(
        timeout=30,
        callback=handle_confirmation
    )
```

### 确认对话 (confirm)

等待用户确认或否定，自动识别内置中英文确认词：

```python
@command("confirm", help="确认操作")
async def confirm_handler(event):
    if await event.confirm("确定要执行此操作吗？"):
        await event.reply("已确认，执行中...")
    else:
        await event.reply("已取消")

# 自定义确认词
if await event.confirm("继续吗？", yes_words={"go", "继续"}, no_words={"stop", "停止"}):
    pass
```

### 选择菜单 (choose)

用户可回复选项编号或选项文本：

```python
@command("choose", help="选择")
async def choose_handler(event):
    choice = await event.choose(
        "请选择颜色：",
        ["红色", "绿色", "蓝色"]
    )
    
    if choice is not None:
        colors = ["红色", "绿色", "蓝色"]
        await event.reply(f"你选择了：{colors[choice]}")
    else:
        await event.reply("超时未选择")
```

**合并模式**：`merge_prompt=True` 时将选项拼入提示消息，用用户指定的 `method` 一条消息发送：

```python
# 用 Markdown 发送合并后的提示 + 选项
choice = await event.choose(
    "## 请选择颜色\n{options}\n请回复编号",
    ["红色", "绿色", "蓝色"],
    method="Markdown",
    merge_prompt=True,
)
```

> `{options}` 占位符控制选项插入位置；不写则追加到 prompt 末尾。
> 可通过 `placeholder` 参数自定义占位符（如 `placeholder="[choices]"`）。
> `options_format="auto"`（默认）根据 method 自动选择样式：Markdown→无序列表，Html→有序列表，其他→纯文本列表。
> 文本类方法（Text/Markdown/Html 等）默认合并选项到末尾；非文本方法（Image 等）默认拆分为两条消息。

### 收集表单 (collect)

多步骤收集用户输入：

```python
@command("register", help="注册")
async def register_handler(event):
    data = await event.collect([
        {"key": "name", "prompt": "请输入姓名："},
        {"key": "age", "prompt": "请输入年龄：", 
         "validator": lambda e: e.get_text().isdigit()},
        {"key": "email", "prompt": "请输入邮箱："}
    ])
    
    if data:
        await event.reply(f"注册成功！\n姓名：{data['name']}\n年龄：{data['age']}\n邮箱：{data['email']}")
    else:
        await event.reply("注册超时或输入无效")
```

### 等待任意事件 (wait_for)

等待满足条件的任意事件，不限于同一用户：

```python
@command("wait_member", help="等待新成员")
async def wait_member_handler(event):
    await event.reply("等待群成员加入...")
    
    evt = await event.wait_for(
        event_type="notice",
        condition=lambda e: e.get_detail_type() == "group_member_increase",
        timeout=120
    )
    
    if evt:
        await event.reply(f"欢迎新成员：{evt.get_user_id()}")
    else:
        await event.reply("等待超时")
```

### 多轮对话 (conversation)

创建可交互的多轮对话上下文：

```python
@command("survey", help="问卷调查")
async def survey_handler(event):
    conv = event.conversation(timeout=60)
    
    await conv.say("欢迎参与问卷调查！")
    
    while conv.is_active:
        reply = await conv.wait()
        
        if reply is None:
            await conv.say("对话超时，再见！")
            break
        
        text = reply.get_text()
        
        if text == "退出":
            await conv.say("再见！")
            break
        
        await conv.say(f"你说了：{text}，继续输入或回复'退出'结束")
```

### 内置确认词

ErisPulse 内置了中英文确认词集合：

- **确认词** (`CONFIRM_YES_WORDS`): 是、yes、y、确认、确定、好、好的、ok、true、对、嗯、行、同意、没问题...
- **否定词** (`CONFIRM_NO_WORDS`): 否、no、n、取消、不、不要、不行、cancel、false、错、拒绝、不可以...

## 事件数据访问

### Event 对象常用方法

```python
@command("info")
async def info_handler(event):
    # 基础信息
    event_id = event.get_id()
    event_time = event.get_time()
    event_type = event.get_type()
    detail_type = event.get_detail_type()
    
    # 发送者信息
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    
    # 消息内容
    message_segments = event.get_message()
    alt_message = event.get_alt_message()
    text = event.get_text()
    
    # 群组信息
    group_id = event.get_group_id()
    
    # 机器人信息
    self_id = event.get_self_user_id()
    self_platform = event.get_self_platform()
    
    # 原始数据
    raw_data = event.get_raw()
    raw_type = event.get_raw_type()
    
    # 平台信息
    platform = event.get_platform()
    
    # 消息类型判断
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    
    # 命令信息
    if event.is_command():
        cmd_name = event.get_command_name()
        cmd_args = event.get_command_args()
        cmd_raw = event.get_command_raw()
```

### 平台扩展方法

除了内置方法外，各平台适配器还会注册平台专有方法，方便你访问平台特有的数据。

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # 根据平台调用专有方法
    if platform == "telegram":
        chat_type = event.get_chat_type()      # Telegram 专有方法
    elif platform == "email":
        subject = event.get_subject()           # 邮件专有方法
```

如果不确定平台是否注册了某个方法，可以查询某个平台注册了哪些方法：

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("telegram")
# ["get_chat_type", "is_bot_message", ...]
```

> 各平台注册的专有方法请参阅对应的 [平台文档](../platform-guide/)。

## 事件附件直取

用户发来的图片 / 语音 / 视频 / 文件，不需要自己遍历消息段、区分 file_id 与 URL、再桥接下载。事件对象提供三件套：

| 接口 | 返回 | 解析与 I/O |
|------|------|------------|
| `event.files` | 原始媒体段引用列表 | 零解析、零 I/O |
| `await event.get_files(type="data")` | 全部附件项列表 | 首次解析并落盘为 `ep:` 资源，之后复用事件实例缓存 |
| `await event.get_file(type="data")` | 首个附件项；无媒体段返回 `None` | 与 `get_files` 共享缓存 |

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import message, Event

@message.on_message()
async def handle_file(event: Event):
    for seg in event.files:              # 原始媒体段引用，零解析零 I/O
        sdk.logger.debug(seg["type"])

    files = await event.get_files()      # 全部附件（字节内容）
    for f in files:
        if "error" in f:                 # 单段解析失败不影响其余附件
            sdk.logger.warning(f"附件解析失败: {f['error']}")
            continue
        sdk.logger.info(f"{f['segment_type']} {f['name']}: {f['size']} 字节")

    first = await event.get_file()               # 首个附件（无附件时 None）
    paths = await event.get_files(type="path")   # 全部附件落盘为本地路径
    urls = await event.get_files(type="url")     # 全部附件的平台源 URL
```

框架收集 message 顶层的 `image` / `audio` / `video` / `file` 媒体段，逐段按来源解析并存入框架文件后端（内容寻址，`sdk.file`）：

| 段来源 | 解析方式 |
|--------|---------|
| `data.file_id` 为 `ep:` 前缀 | 框架文件后端（`sdk.file`）解析，跨适配器可用 |
| `data.file_id` 为平台 id | 本事件适配器 `adapter.Api.get_file`；失败时回退段内自带的 http(s) 源 URL（`data.url` / `data.file`），仍失败（如无段内 URL）该项标 `error` |
| `data.file` 为 bytes | 直接存储 |
| `data.file` 为本地路径 | 读取后存储 |
| `data.file` 为 URL | 经框架 HTTP 客户端下载后存储 |

每个附件项恒含 `segment_type` / `name` / `file_id`（恒为 `ep:` 规范 id）/ `source_file_id`（平台原始 id，无则空串）/ `sha256` / `size`，并按 `type` 附载荷之一：

| type | 附加载荷 | 说明 |
|------|---------|------|
| `data`（默认） | `data`（bytes） | 附件字节内容 |
| `path` | `path` | 框架文件后端的本地路径 |
| `url` | `url` | 平台源 URL；该段无平台源 URL 时以 `error` 留痕 |
| `ref` | 无 | 仅 id / 元数据 / `size` / `sha256`，不携带载荷 |

解析失败的项以 `error`（str）留痕，**不会炸掉整批**；事件无媒体段时 `get_files()` 返回空列表、`get_file()` 返回 `None`。同一事件实例的解析结果缓存复用，重复调用不重复下载。

`inbound_pin = true` 时为「到达预取」：事件构造时若存在运行中事件循环，即后台解析全部媒体段并存入框架文件后端；`get_files` / `get_file` 优先等待该预取任务（共享结果，不重复下载），预取失败的段在首次消费时按需重试一次。默认关闭，关闭时在消费时按需解析。

```toml
[ErisPulse.file]
inbound_pin = true   # 入站媒体到达预取：事件构造时后台解析并落盘，签发 ep: file_id
```

> 文件后端的配额 / TTL / 目录配置见 [配置指南](../user-guide/configuration.md)。

## 事件处理最佳实践

### 1. 异常处理

```python
@command("process")
async def process_handler(event):
    try:
        # 业务逻辑
        result = await do_some_work()
        await event.reply(f"结果: {result}")
    except ValueError as e:
        # 预期的业务错误
        await event.reply(f"参数错误: {e}")
    except Exception as e:
        # 未预期的错误
        sdk.logger.error(f"处理失败: {e}")
        await event.reply("处理失败，请稍后重试")
```

### 2. 日志记录

```python
@message.on_message()
async def message_handler(event):
    user_id = event.get_user_id()
    text = event.get_text()
    
    sdk.logger.info(f"处理消息: {user_id} - {text}")
    
    # 使用模块自己的日志
    from ErisPulse import sdk
    logger = sdk.logger.get_child("MyHandler")
    logger.debug(f"详细调试信息")
```

### 3. 条件处理

```python
@message.on_message(priority=0)
async def conditional_handler(event):
    """条件处理 - 在处理器内部判断"""
    # 只处理特定用户的消息
    if event.get_user_id() in ["bot1", "bot2"]:
        return
    
    # 只处理包含特定关键词的消息
    if "关键词" not in event.get_text():
        return
    
    await event.reply("条件满足，处理消息")
```



### IDE 补全

# 类型存根生成（IDE 补全）

> [!TIP]
> **什么时候需要读这篇**：IDE 补全不出适配器的平台特有方法（如云湖的 `Board`）或模块的自定义方法时，跑一条 `epsdk types` 命令生成类型存根即可解决；不需要则跳过。

ErisPulse 通过 entry-points 动态发现模块/适配器，入口点无法在静态层面获知用户类的具体类型。
`epsdk types` 命令通过扫描已安装的模块/适配器，生成一个类型存根文件，让用户可以用这些类型作为变量标注，从而获得 IDE 补全。

## 核心设计原则

存根文件**只导出类型**，不提供任何运行时实例：

- 所有导入都在 ``TYPE_CHECKING`` 下，**零运行时开销、零行为改变**
- 类型名采用 entry-point 名的 PascalCase 形式（如 ``yunhu`` → ``Yunhu``），与传入 ``sdk.adapter.get()`` / ``sdk.module.get()`` 的名称对应
- 用户在代码里照常用 ``sdk.module.get(...)`` / ``sdk.adapter.get(...)`` 获取实例，只是用导入的类型做**变量标注**

## 基本用法

在项目根目录运行：

```bash
epsdk types
```

会在当前目录生成 `_ep_types.py`，包含所有已安装模块/适配器的类型。

## 在代码中使用

```python
from _ep_types import MyModule, Yunhu
from ErisPulse import sdk

# 用导入的类型作为变量标注，即可让 IDE 补全该类的方法
my_mod: MyModule = sdk.module.get("MyModule")
my_mod.hello()                  # ← IDE 补全 hello

my_adapter: Yunhu = sdk.adapter.get("yunhu")
await my_adapter.Send.To("group", "123").Board(...)   # ← 补全平台特有方法
```

## 工作原理

1. 扫描 `erispulse.adapter` / `erispulse.module` entry-points
2. 通过子进程在目标 Python 环境中内省，收集每个适配器/模块的实际类信息（包含模块路径与限定名）
3. 生成 `.py` 文件，其中：
   - 所有 ``from xxx import Yyy as Zzz`` 都在 ``TYPE_CHECKING`` 下
   - ``Zzz`` 是 entry-point 名的 PascalCase 形式
4. IDE 读取 ``TYPE_CHECKING`` 部分提供补全；运行时不执行任何代码

生成的存根示例：

```python
# _ep_types.py（自动生成）
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # 适配器
    from MyAdapter.Core import MyAdapter as MyAdapter
    from YunhuAdapter.Core import YunhuAdapter as Yunhu

    # 模块
    from MyModule.Core import Main as MyModule

    __all__ = ['MyAdapter', 'Yunhu', 'MyModule']
```

## 命令选项

| 选项 | 说明 |
|------|------|
| `-o, --output PATH` | 指定输出文件路径（默认 `./_ep_types.py`） |
| `--force` | 覆盖已存在的存根文件 |
| `--adapters-only` | 仅扫描适配器 |
| `--modules-only` | 仅扫描模块 |

## 何时重新生成

- 安装/卸载新的模块或适配器后
- 模块/适配器更新了公开 API 后
- IDE 补全失效或类型过期时

## 与 SendDSL 标准方法的关系

`SendDSL` 基类已内置标准发送方法（Text/Image/Voice/Video/File），任何方式获取的 SendDSL 实例都能补全这些方法。
`types` 命令主要用于补全**平台特有方法**（如云湖的 `Board`、沙盒的 `Dice`）和**模块特有方法**。



====
模块开发
====


### 模块开发入门

# 模块开发入门

> [!NOTE]
> **L1 核心必读**——首页"阅读路径"中的五篇核心文档之一，模块开发必备。


跟着这篇走完，你会得到一个能响应 `/hello` 命令的可运行模块，并了解模块的项目结构、注册方式与加载 / 卸载钩子——后续所有模块文档都建立在这套骨架上。

## 项目结构

一个标准的模块结构：

```
MyModule/
├── pyproject.toml
├── README.md
├── LICENSE
└── MyModule/
    ├── __init__.py
    └── Core.py
```

## pyproject.toml 配置

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "模块功能描述"
readme = "README.md"
requires-python = ">=3.11"
license = { file = "LICENSE" }
authors = [ { name = "yourname", email = "your@mail.com" } ]
dependencies = []

[project.urls]
"homepage" = "https://github.com/yourname/MyModule"

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

## __init__.py

```python
from .Core import Main
```

## Core.py - 基础模块

```python
from ErisPulse import sdk
# 推荐根导入（2.10+）：常用符号直接从根包导入，深路径仍兼容
from ErisPulse import BaseModule, command

class Main(BaseModule):
    def __init__(self, sdk):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")
        self.storage = sdk.storage
    
    @staticmethod
    def get_load_strategy():
        """返回模块加载策略"""
        from ErisPulse.loaders import ModuleLoadStrategy
        return ModuleLoadStrategy(
            lazy_load=True,
            priority=0,
            depends=[],  # 可选：依赖的其他模块列表
            # 可选：事件驱动懒激活——声明触发器，首个匹配事件/命令到达时自动加载
            # activate_on=[{"command": {"name": "hello", "help": "发送问候"}}],
        )
    
    async def on_load(self, event):
        """模块加载时调用"""
        @command("hello", help="发送问候")
        async def hello_command(event):
            name = event.get_user_nickname() or "朋友"
            await event.reply(f"你好，{name}！")
        
        self.logger.info("模块已加载")
    
    async def on_unload(self, event):
        """模块卸载时调用"""
        self.logger.info("模块已卸载")
```

> **配置读取**：上面的基础示例未使用配置。需要读取配置时，推荐声明嵌套的 `ConfigClass` 并通过 `self.cfg` 实时读取（见 [模块核心概念](core-concepts.md#声明式配置推荐)）。手动调用 `_load_config()` 的旧写法已废弃。

## 测试模块

### 本地测试

```bash
# 在项目目录安装模块
epsdk install ./MyModule

# 运行项目
epsdk run main.py --reload
```

### 测试命令

发送命令测试：

```
/hello
```

## 核心概念

### BaseModule 基类

所有模块必须继承 `BaseModule`，提供以下方法：

| 方法 | 说明 | 必须 |
|------|------|------|
| `__init__(self, sdk)` | 构造函数（框架传入 `sdk` 实例） | 否 |
| `get_load_strategy()` | 返回加载策略 | 否 |
| `get_meta()` | 返回模块介绍元信息（可选） | 否 |
| `on_load(self, event)` | 模块加载时调用 | 是 |
| `on_unload(self, event)` | 模块卸载时调用 | 是 |

### 模块介绍 meta

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

通过 `get_meta()` 声明模块的介绍元信息（这个模块是干什么的、属于哪一类等）。
元信息是模块的**通用介绍数据**，供 help 模块、Dashboard 模块列表、模块商店等各类界面/生态模块消费。

与 `get_load_strategy()` 返回 `ModuleLoadStrategy` 一致，**推荐返回 `ModuleMeta` 配置类实例**（属性键入、IDE 补全），也兼容直接返回 dict：

```python
class MyModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="天气",               # 显示名（默认注册名）
            description="查询城市天气",  # 模块简介
            version="1.0.0",
            author="ErisDev",
            group="工具",               # 功能分组
            tags=["天气", "查询"],
        )
```

兼容写法（dict）：

```python
class MyModule(BaseModule):
    @staticmethod
    def get_meta() -> dict:
        return {
            "name": "天气",
            "description": "查询城市天气",
            "version": "1.0.0",
            "author": "ErisDev",
            "group": "工具",
            "tags": ["天气", "查询"],
        }
```

- `module.get_meta("MyModule")` 读取已解析的元信息（类声明 > 注册 info，自动补全该模块的命令名）。
- `module.get_commands_overview()` 聚合「模块 meta + 其注册的命令（别名/分组/帮助）」，按模块组织的命令总览。
- 命令归属模块通过 `cmd_info["owner"]` 获取（注册时由上下文系统自动注入）。

#### meta 字段的 i18n 支持

元信息字段值可用纯字符串，或 i18n 字典 `{"i18n": "key.path", "default": "兜底文本"}`（与配置 `description` 约定一致）。
翻译键通过 `I18nClass` 声明注册，`module.get_meta()` 读取时自动解析为当前语言文本：

```python
class MyModule(BaseModule):
    class I18nClass(BaseI18n):
        meta_description: I18nKey = I18nKey(
            default="Weather lookup",
            zh_CN="查询城市天气",
            en="Weather lookup",
        )

    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="天气",
            description={"i18n": "MyModule.meta_description", "default": "Weather lookup"},
        )
```

### SDK 对象

通过 `sdk` 对象访问核心功能：

```python
from ErisPulse import sdk

sdk.storage    # 存储系统
sdk.config     # 配置系统
sdk.logger     # 日志系统
sdk.adapter    # 适配器系统
sdk.router     # 路由系统
sdk.lifecycle  # 生命周期系统
```

### 附件直取与文件动作

> [!NOTE]
> 本特性需要 ErisPulse **2.13.0+**。

事件中的媒体段（图片 / 语音 / 视频 / 文件）经 Event 包装类直取，框架逐段解析为 `ep:` 规范资源（内容寻址存储）：

```python
# 取当前消息全部附件（data 字节载荷）；结果按事件实例缓存，重复调用不重复下载
attachments = await event.get_files()
# 取首个附件（无附件时返回 None），与 get_files() 共享同一份解析缓存
first = await event.get_file()
if first is not None:
    # 每项恒含 segment_type / name / file_id（ep: 规范 id）/ sha256 / size
    # 回发 ep: 资源：Send.Image 经框架文件映射归一为本地资源后交适配器上传
    await event.send_chain().Image(first["file_id"])
```

- `type` 取 `data`（字节）/ `path`（本地路径）/ `url`（平台源 URL）/ `ref`（仅 id 与元数据），默认 `data`。
- `ErisPulse.file.inbound_pin = true` 时事件构造即后台预取，直取优先复用预取结果；默认关闭，消费时按需解析。
- 文件动作 `upload_file` / `get_file` 由适配器 `Api` 提供：适配器无原生文件能力时返回 `10002`，框架默认文件后端（`sdk.file`）兜底存储与解析。`[ErisPulse.file]` 配置节详见 [配置指南](../../user-guide/configuration.md)。



### 模块核心概念

# 模块核心概念

> [!NOTE]
> **L1 核心必读**——首页"阅读路径"中的五篇核心文档之一，模块开发必备。


这篇讲清模块从加载到卸载的完整生命周期、声明式配置与存储的用法——哪些事框架自动替你做、你只需要写什么，看完就有数。

## 模块生命周期

### 加载策略

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        """返回模块加载策略"""
        return ModuleLoadStrategy(
            lazy_load=True,   # 懒加载还是立即加载
            priority=0,       # 加载优先级（数值越大越先加载）
            depends=["OtherModule"]  # 可选：声明依赖的其他模块
        )
```

> `depends` 声明的模块如果未注册，当前模块将被跳过并记录警告。加载顺序由拓扑排序决定，同层级按 `priority` 降序。

> [!NOTE]
> **级联卸载 / 级联重载**（ErisPulse **2.8.0+**）：卸载被其它模块依赖的模块时，依赖它的模块会**先被级联卸载**（日志说明级联链）；热重载任意模块（本地插件 / 运行时注册 / PyPI 安装包）时，依赖它的模块同样**级联重载**，避免依赖者持有失效实例引用继续运行。声明循环依赖会在加载时以 `RuntimeError` 拒绝。
>
> **reload 即全量重载**（ErisPulse **2.11.0+**）：`reload()` 默认按顶层包名清理 import 缓存并重导依赖者代码，卸载前自动语法预检（失败拒绝卸载、旧实例继续服务），成功后核对代码身份（假重载告警 / `stale` 标记）；load 失败现场可经 `sdk.module.last_error(名字)` 直接查询（含 traceback）。

### on_load 方法

模块加载时调用，用于初始化资源和注册事件处理器：

```python
async def on_load(self, event):
    # 注册事件处理器
    @command("hello", help="问候命令")
    async def hello_handler(event):
        await event.reply("你好！")
    
    # 使用 SDK 内置 HTTP 客户端（自动管理连接池，无需手动创建 session）
    # 通过 sdk.client 即可发送请求
```

### on_unload 方法

模块卸载时调用，用于清理资源：

```python
async def on_unload(self, event):
    # 清理自定义资源
    # sdk.client 由框架管理，无需手动关闭
    
    # 取消事件处理器（框架会自动处理）
    self.logger.info("模块已卸载")
```

> 后台任务的创建与清理（`self.spawn()` / 框架兜底取消）详见 [生命周期管理](../../advanced/lifecycle.md#后台任务归属与自动取消)。

### on_before_unload 方法

> [!NOTE]
> 本钩子需要 ErisPulse **2.11.0+**。

卸载流水线**第一步**（先于 `on_unload` 与资源回收）触发的可选钩子——此时模块的一切
资源仍然完好，适合在卸载 / 归眠 / 重载前把状态保存到 `sdk.storage`，下次 `on_load`
恢复（懒加载休眠的状态接续即基于此）：

```python
async def on_before_unload(self, event):
    # event["reason"] 标注来意：unload / reload / disable / cascade / dormant
    if event["reason"] in ("reload", "dormant"):
        await self.state.aset("snapshot", self.collect_state())
```

钩子失败仅告警，不阻塞卸载流程；未声明该钩子的模块行为不变。归眠 / 唤醒语义详见
[懒加载休眠](../../advanced/lazy-loading.md#懒加载休眠dormant_after)。

### 卸载与彻底卸载（purge）

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

`unload()` 默认只**取消加载**（卸载实例与资源），但保留注册存根（模块类与元信息）——模块仍可被 discover 重新发现、`load()` 重新实例化，无需重新 `register()`。

当需要**彻底卸载**（释放模块类引用、清理 `sys.modules`，让插件及其独占依赖可被 GC 回收）时，传入 `purge=True`：

```python
# 只取消加载：保留注册存根，可随时重新 load()
await sdk.module.unload("MyModule")

# 彻底卸载：删除注册存根 + 清理 sys.modules（插件来源）
await sdk.module.unload("MyModule", purge=True)
```

| 语义 | `unload()` 默认 | `unload(purge=True)` |
|------|-----------------|----------------------|
| 卸载实例与资源（事件/task/路由/lifecycle/i18n） | ✅ | ✅ |
| 保留注册存根（模块类与元信息） | ✅ | ❌ 删除 |
| 清理 `sys.modules`（仅插件文件夹来源） | ❌ | ✅ |
| 模块类可被 GC 回收 | ❌ | ✅ |
| 重新加载 | `load()` 直接可用 | 需先 `register()` + `load()` |

> `purge=True` 时级联卸载的依赖者同样被 purge；卸载后框架会 `gc.collect()` 并检查模块类/实例是否可回收，残留引用会在日志中告警（含引用方，DEBUG 级）。

### 生命周期全景

把上面的方法串起来，框架在加载与卸载一个模块时，**在背后为你做的全部事情**：

```mermaid
flowchart TD
    subgraph Load["加载（register → load）"]
        L1["register：登记模块类与元信息"] --> L2["依赖校验<br/>缺失则跳过"]
        L2 --> L3["拓扑排序（Kahn + priority）"]
        L3 --> L4["owner 注入 current_owner"]
        L4 --> L5["生成配置模板 + 注册 i18n 翻译键"]
        L5 --> L6["实例化模块（注入 sdk）"]
        L6 --> L7["调用 on_load()"]
        L7 --> L8["挂载到 sdk 属性 + emit module.load"]
    end

    subgraph Unload["卸载（unload）"]
        U1["调用 on_unload()"] --> U2["兜底取消后台任务（self.spawn 归属）"]
        U2 --> U3["清理 i18n 翻译键"]
        U3 --> U4["移除路由 / 命令 / 事件处理器（按 owner）"]
        U4 --> U5["清理 lifecycle 钩子（按 owner）"]
        U5 --> U6["移除 SDK 属性 + 懒加载代理"]
        U6 --> U7["emit module.unload"]
    end

    Load --> Unload
```

**加载时框架帮你做了什么**（你只需写 `on_load`，其余自动完成）：

| 环节 | 框架自动做的 |
|------|-------------|
| owner 注入 | 实例化期间用 `owner_scope` 包住模块名——你 `on_load` 里注册的命令/事件/钩子/后台任务**自动归属本模块**，卸载时按 owner 一键清理 |
| 配置模板 | 声明了 `ConfigClass` 的模块，框架自动生成/填充 `ErisPulse.<ModuleName>` 配置段 |
| i18n 翻译键 | 声明了 `I18nClass` 的模块，翻译键自动注册（卸载时自动注销） |
| 依赖拓扑 | 按 `depends` 声明排序，确保被依赖模块先加载；循环依赖以 `RuntimeError` 拒绝 |
| SDK 挂载 | 实例化后挂到 `sdk.<ModuleName>`，你才能 `sdk.MyModule.xxx` 访问 |

**卸载时框架帮你清理的**（对应上面的 U1→U7）：`on_unload` 跑完后再兜底清理——后台任务强制取消（`self.spawn` 创建的，优雅收尾请在 `on_unload` 自行做）、i18n 键、路由、命令/事件处理器、lifecycle 钩子，最后移除 SDK 属性。`purge=True` 额外删除注册存根 + 清理 `sys.modules`。

> 这些自动清理就是「你只需写 `on_load`/`on_unload`，不用手动 unregister」的底气——框架用 owner 归属把「谁注册的谁清理」做成了一键式。

## SDK 对象

### 访问核心模块

```python
from ErisPulse import sdk

# 通过 sdk 对象访问所有核心模块
sdk.logger.info("日志")
await sdk.storage.aset("key", "value")

# 模块自有小状态（计数器/开关/上次运行时间）优先用 self.state——
# 键自动带 module.state.<模块名>. 前缀，模块卸载重载后仍在：
count = self.state.get("runs", 0) + 1
self.state.set("runs", count)            # 同步（任意上下文）
await self.state.aset("runs", count)     # 异步路径
await self.state.aget("runs", 0)
config = sdk.config.getConfig("MyModule")
```

### 模块间通信

```python
# 访问其他模块
other_module = sdk.OtherModule
result = await other_module.some_method()
```

## 适配器发送方法查询

由于新的标准规范要求使用重写 `__getattr__` 方法来实现兜底发送机制，导致无法使用 `hasattr` 方法来检查方法是否存在。从 `2.3.5` 开始，新增了查询发送方法的功能。

### 列出支持的发送方法

```python
# 列出平台支持的所有发送方法
methods = sdk.adapter.list_sends("onebot11")
# 返回: ["Text", "Image", "Voice", "Markdown", ...]
```

### 获取方法详细信息

```python
# 获取某个方法的详细信息
info = sdk.adapter.send_info("onebot11", "Text")
# 返回:
# {
#     "name": "Text",
#     "parameters": [
#         {"name": "text", "type": "str", "default": null, "annotation": "str"}
#     ],
#     "return_type": "Awaitable[Any]",
#     "docstring": "发送文本消息..."
# }
```

## 配置管理

### 声明式配置（推荐）

从 v2.5.2 起，模块可通过 `ConfigClass` 声明配置类，与适配器使用同一套配置 Schema 系统。配置通过 `self.cfg` 实时读取，修改后立即生效：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_key: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_module.api_key", "default": "API 密钥"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 1},
        },
    )
    timeout: int = field(
        default=30,
        metadata={
            "description": {"i18n": "my_module.timeout", "default": "超时时间（秒）"},
            "ui": {"widget": "number", "group": "advanced", "order": 2},
        },
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def __init__(self, sdk):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("MyModule")

    async def on_load(self, event):
        self.logger.info("模块已加载")

    async def on_unload(self, event):
        pass

    async def do_something(self):
        cfg = self.cfg  # 实时读取，类型安全
        api_key = cfg.api_key
        timeout = cfg.timeout
```

`BaseConfig` 是通用配置基类，适用于适配器、模块、外部项目等任何场景。配置字段支持 i18n 多语言描述（详见 [i18n 文档](../../advanced/i18n.md#配置字段多语言)）。

> [!NOTE]
> 模块（含适配器）的加载、卸载、启停等生命周期由框架统一管理（`module manager` / `scope` 提供查询与控制 API）。`ConfigClass` 只应承载业务参数，模块无需在内部再次嵌套判断"自己要不要启动"的逻辑。

配置 Schema 系统还支持（v2.8.0+，详见 [适配器 core-concepts](../adapters/core-concepts.md#metadata-约定)）：

- **docstring 自动生成字段描述**：未声明 metadata `description` 时，自动从 docstring 的 `:ivar 字段: 说明` 或 `Attributes:` 段提取兜底
- **嵌套 dataclass 配置**：字段类型为嵌套 dataclass 时，schema/模板/校验递归处理，WebUI 渲染为嵌套分组
- **`example` 不落盘字段**：`metadata={"example": True}` 的字段不写入 config.toml，仅记录在 `config.full.example`（适合冗杂又很少触碰的高级配置项），用户手动设置后正常持久化

### 配置热更新（on_config_update）

模块与适配器实现 `on_config_update(old, new)` 方法后，框架在**本模块相关配置实际变化**
时自动路由调用（无需自行订阅配置事件），改 token / 开关 / 限流参数**免重启**生效：

```python
class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def on_config_update(self, old_config, new_config):
        # 声明了 ConfigClass 时为类型安全配置对象（未声明则为 dict）；
        # 运行时 setConfig() 触发时 old_config 为 None（仅 new 有值）
        if old_config is None or new_config.api_key != old_config.api_key:
            self.logger.info("API key 已更新，重建客户端")
            self._client = build_client(new_config.api_key)
```

触发来源与路由规则：

- **运行时写入**（代码或 Dashboard 调用 `setConfig()`）：按配置键前缀匹配路由——只有
  落在本模块配置键（或其子键）内的写入才触发，此时 `old_config` 为 `None`
- **配置文件编辑**（文件监听触发整树对比）：新旧配置节不相等才触发，此时 `old` / `new`
  分别为变更前后的配置对象
- 回调内抛出的异常被框架捕获记录，不影响配置写入本身

使用口径：

- `self.cfg` 是实时读取——不需要重建状态的简单参数（如超时秒数）在下一行代码就是新值，
  无需在此钩子手动同步
- 需要重建的**有状态资源**（客户端连接、连接池、定时器）才在此钩子处理

### 声明式翻译键（v2.7.0+）

从 v2.7.0 起，模块还可以像声明 `ConfigClass` 一样，通过嵌套类 `I18nClass` 集中声明翻译键。框架会在加载时**自动注册**所有声明的翻译键，无需手动调用 `i18n.register()`，且注册时机早于配置模板生成，确保配置描述中引用的 i18n 键已可用。

```python
from ErisPulse.Core.Bases import BaseConfig, BaseI18n, I18nKey

class MyModule(BaseModule):
    # 配置类（可选）
    @dataclass
    class ConfigClass(BaseConfig):
        welcome_msg: str = field(
            default="欢迎",
            metadata={
                "description": {"i18n": "mymodule.welcome_msg", "default": "欢迎消息"},
            },
        )

    # 翻译键集合类（可选）
    class I18nClass(BaseI18n):
        # 属性名自动拼接为完整键路径：<模块名>.<属性名>
        welcome_msg: I18nKey = I18nKey(
            default="Welcome Message",   # 语言无关的兜底
            zh_CN="欢迎消息",
            zh_TW="歡迎訊息",
            en="Welcome Message",
            ja="ウェルカムメッセージ",
            ru="Приветственное сообщение",
        )
        hello: I18nKey = I18nKey(
            default="Hello, {name}!",
            zh_CN="你好，{name}！",
            zh_TW="你好，{name}！",
            en="Hello, {name}!",
            ja="こんにちは、{name}！",
            ru="Привет, {name}!",
        )
```

详情见 [i18n 推荐写法](../../advanced/i18n.md#推荐写法通过-i18nclass-声明翻译键-v270)。

### 手动读取配置（已废弃）

> **已废弃**：请改用 [声明式配置](#声明式配置推荐) + `self.cfg` 实时读取。

```python
class MyModule(BaseModule):
    def __init__(self, sdk):
        self.sdk = sdk

    def _load_config(self):
        config = self.sdk.config.getConfig("MyModule")
        if not config:
            self.sdk.config.setConfig("MyModule", {"api_key": "", "timeout": 30})
            return {"api_key": "", "timeout": 30}
        return config
```

## 存储系统

### 基本使用

```python
# 存储数据
await sdk.storage.aset("user:123", {"name": "张三"})

# 获取数据
user = await sdk.storage.aget("user:123", {})

# 删除数据
sdk.storage.delete("user:123")
```

### 事务使用

```python
# 使用事务确保数据一致性
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
    # 如果任何操作失败，所有更改都会回滚
```

## 事件处理

### 事件处理器注册

```python
from ErisPulse.Core.Event import command, message

# 注册命令
@command("info", help="获取信息")
async def info_handler(event):
    await event.reply("这是信息")

# 注册消息处理器
@message.on_group_message()
async def group_handler(event):
    sdk.logger.info(f"收到群消息: {event.get_text()}")
```

### 事件处理器生命周期

框架会自动管理事件处理器的注册和注销，你只需要在 `on_load` 中注册即可。

## 懒加载机制

### 工作原理

```python
# 模块首次被访问时才会初始化
result = await sdk.my_module.some_method()
# ↑ 这里会触发模块初始化
```

### 立即加载

对于需要立即初始化的模块（如监听器、定时器）：

```python
@staticmethod
def get_load_strategy():
    return ModuleLoadStrategy(
        lazy_load=False,  # 立即加载
        priority=100
    )
```

## 错误处理

### 异常捕获

```python
async def handle_event(self, event):
    try:
        # 业务逻辑
        await self.process_event(event)
    except ValueError as e:
        self.logger.warning(f"参数错误: {e}")
        await event.reply(f"参数错误: {e}")
    except Exception as e:
        self.logger.error(f"处理失败: {e}")
        raise
```

### 日志记录

```python
# 使用不同的日志级别
self.logger.debug("调试信息")    # 详细调试信息
self.logger.info("运行状态")      # 正常运行信息
self.logger.warning("警告信息")  # 警告信息
self.logger.error("错误信息")    # 错误信息
self.logger.critical("致命错误") # 致命错误
```



### Event 包装类详解

# Event 包装类详解

> [!NOTE]
> **L1 核心必读**——首页"阅读路径"中的五篇核心文档之一，模块开发必备。


处理器里的 `event` 参数之所以能直接 `.get_text()` / `.reply()` / `.wait_reply()`，靠的就是 Event 包装类。本篇是它的完整方法清单——写事件处理器时按需查阅，方法签名与行为都以这里为准。

## 为 event 参数添加类型注解

事件处理器的 `event` 参数是 **Event 包装类**（dict 子类）。**强烈建议**为它添加 `Event` 类型注解（运行时无注解也能跑，注解服务于 IDE 补全与静态检查）：

```python
from ErisPulse.Core.Event import Event

@message.on_private_message()
async def handler(event: Event):
    text = event.get_text()   # IDE 自动补全所有便捷方法
    await event.reply(text)   # 拼写错误在静态检查时即可发现
```

不加注解时 IDE 无法识别 Event 上的方法（`get_text()` / `reply()` / `wait_reply()` / 平台扩展方法均不提示），只能靠记忆拼写。

> **注意区分**：事件处理器回调的 `event` 是 **Event 包装类**（注解为 `Event`）；模块生命周期方法 `on_load` / `on_unload` 的 `event` 是普通 **dict**（注解为 `dict`），二者不要混淆。

## 核心特性

- **完全兼容字典**：Event 继承自 dict
- **便捷方法**：提供大量便捷方法
- **点式访问**：支持使用点号访问事件字段
- **向后兼容**：所有方法都是可选的

## 核心字段方法

```python
from ErisPulse.Core.Event import command, Event

@command("info")
async def info_command(event: Event):
    event_id = event.get_id()
    platform = event.get_platform()
    time = event.get_time()
    print(f"ID: {event_id}, 平台: {platform}, 时间: {time}")
```

## 消息事件方法

```python
from ErisPulse.Core.Event import message, Event

@message.on_private_message()
async def private_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"你好，{nickname}！")
```

## 消息类型判断

```python
from ErisPulse.Core.Event import message, Event

@message.on_group_message()
async def group_handler(event: Event):
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    await event.reply(f"类型: {'私聊' if is_private else '群聊'}")
```

## 回复功能

```python
from ErisPulse.Core.Event import command, Event

@command("ask")
async def ask_command(event: Event):
    await event.reply("请输入你的名字:")
    reply = await event.wait_reply(timeout=30)
    if reply:
        name = reply.get_text()
        await event.reply(f"你好，{name}！")

@command("price")
async def price_command(event: Event):
    await event.reply("请输入金额（如：5元）:")
    # 回复必须匹配正则，否则继续等待直到超时
    reply = await event.wait_reply(timeout=30, regex=r"\d+\s*元")
    if reply:
        await event.reply(f"收到金额：{reply.get_text()}")
```

#### reply 之外：send_chain

`reply()` 覆盖不了的场景——平台专有修饰方法（如 Expire/Board 类）、连续多个修饰、
无内容参数的动作型发送——用 `event.send_chain` 获取已设置好目标与发送账号的发送链，
自由追加修饰后发送：

```python
await event.send_chain.At(event.user_id).Text("内容")     # 链式修饰 + 发送
```

修饰方法清单见 [发送方法规范](../../standards/send-method-spec.md)。

## 交互会话进阶

> [!NOTE]
> 本节能力需要 ErisPulse **2.8.0+**。

```python
# 会话定时提醒：5 分钟无回复则提醒，用户回复后自动取消
reminder = event.remind(300, "还在吗？不想聊了回复「退出」")
reminder.cancel()  # 也可手动取消

# 超时升级：到点必达（不被回复取消），如长时间未处理通知主人
event.escalate(1800, lambda e: notify_master("工单超时"))

# 多路等待：同时等"同意"与"拒绝"，先到先得
which, reply = await event.select(
    event.expect(pattern="同意*", user="10001"),
    event.expect(pattern="拒绝*", user="10002"),
    timeout=60,
)
if which is None:
    await event.reply("超时未收到审批")

# 会话级等待：同群任何人的回复均可命中（群协作）
reply = await event.wait_reply(session=True, prompt="哪位大佬帮忙答一下？")

# 会话收件箱：当前会话最近 20 条消息（含机器人，AI 上下文 / 防复读底座）
messages = await event.history(20)

# 消息事务：异常时自动撤回事务内已发送的消息
async with event.message_tx():
    await event.reply("处理中，请稍候...")
    result = await do_something()
    await event.reply(f"完成：{result}")
```

## 命令信息获取

```python
from ErisPulse.Core.Event import command, Event

@command("cmdinfo")
async def cmdinfo_command(event: Event):
    cmd_name = event.get_command_name()
    cmd_args = event.get_command_args()
    await event.reply(f"命令: {cmd_name}, 参数: {cmd_args}")
```

## 链路与聚合上下文

Event 把运行时的链路上下文直接挂在事件上，跨服调用与聚合排查不必 import runtime：

| 属性 / 方法 | 说明 |
|------|------|
| `event.trace_id` | 事件链路追踪 ID（与事件 `id` 一致；经 `restore_context` 恢复时为发起链路的值） |
| `event.correlation_id` | 当前链路的聚合关联 ID（`aggregate()` 等待期间、`restore_context()` 内有值，否则为 None） |
| `event.session_key` | 会话域键 `platform:bot:send_type:target`；与 `get_session_id()` 的区别是并入 Bot 与标准发送类型，缺失 `detail_type` 时按 ID 字段推断 |
| `event.capture_context(correlation_id=None)` | 捕获链路上下文为纯字符串字典，随请求带给响应方 |
| `event.restore_context(bundle)` | 在当前任务内恢复链路上下文；None / 空字典为空操作，缺失键保留当前值 |
| `event.aggregate_result(cid)` | 读取某次聚合最近一次结算的结论（保留期内有效） |
| `event.pending_aggregates()` | 当前事件链路正在等待的聚合条目 |
| `event.in_serial_turn` / `event.serial_depth` | 是否在会话级串行回合内 / 所在会话的在途回合数（不在回合内为 None） |
| `event.interaction_owner` | 当前会话被哪个模块占用（交互等待 / 租约的归属模块名），无则为 None |

```python
bundle = event.capture_context()
await rpc_client.send({"payload": data, "context": bundle})   # 响应方 with event.restore_context(bundle)

for pending in event.pending_aggregates():
    await event.reply(f"还在等：{','.join(pending['missing'])}")
```

聚合与串行的完整语义见[跨事件聚合与会话串行](../../advanced/aggregation.md)。

## 通知事件方法

```python
from ErisPulse.Core.Event import notice, Event

@notice.on_friend_add()
async def friend_add_handler(event: Event):
    await event.reply("欢迎添加我为好友！")
```

## 方法速查表

### 核心方法

#### 事件基础信息
- `get_id()` - 获取事件ID
- `get_time()` - 获取事件时间戳（Unix秒级）
- `get_type()` - 获取事件类型（message/notice/request/meta）
- `get_detail_type()` - 获取事件详细类型（private/group/friend等）
- `get_platform()` - 获取平台名称

#### 机器人信息
- `get_self_platform()` - 获取机器人平台名称
- `get_self_user_id()` - 获取机器人用户ID
- `get_self_bot_id()` - 获取入站 Bot 标识（作用域 / 身份 / 记录口径：`self.user_id` 优先，缺失时回退 `self.account_id`）
- `get_self_account_id()` - 获取机器人账户ID（出站路由口径：`self.account_id` 优先，`get_file` / `Using` 等出站调用据此绑定账户）
- `get_self_info()` - 获取机器人完整信息字典

#### 会话标识
- `get_target_id()` - 获取统一目标 ID（群聊返回 `group_id`，频道返回 `channel_id`，私聊返回 `user_id`，按 group → channel → guild → thread → user 顺序取首个非空值）
- `get_session_id()` - 获取会话唯一标识，格式为 `{platform}:{detail_type}:{target_id}`

### 消息事件方法

#### 消息内容
- `get_message()` - 获取消息段数组（OneBot12格式）
- `get_alt_message()` - 获取消息备用文本
- `get_text()` - 获取纯文本内容（`get_alt_message()` 的别名）
- `get_message_text()` - 获取纯文本内容（`get_alt_message()` 的别名）

#### 发送者信息
- `get_user_id()` - 获取发送者用户ID
- `get_user_nickname()` - 获取发送者昵称
- `get_sender()` - 获取发送者完整信息字典

#### 群组/频道信息
- `get_group_id()` - 获取群组ID（群聊消息）
- `get_channel_id()` - 获取频道ID（频道消息）
- `get_guild_id()` - 获取服务器ID（服务器消息）
- `get_thread_id()` - 获取话题/子频道ID（话题消息）

#### @消息相关
- `has_mention()` - 是否包含@机器人
- `get_mentions()` - 获取所有被@的用户ID列表

### 消息类型判断

#### 基础判断
- `is_message()` - 是否为消息事件
- `is_private_message()` - 是否为私聊消息
- `is_group_message()` - 是否为群聊消息
- `is_at_message()` - 是否为@消息（`has_mention()` 的别名）

### 通知事件方法

#### 通知操作者
- `get_operator_id()` - 获取操作者ID
- `get_operator_nickname()` - 获取操作者昵称

#### 通知类型判断
- `is_notice()` - 是否为通知事件
- `is_group_member_increase()` - 群成员增加事件
- `is_group_member_decrease()` - 群成员减少事件
- `is_friend_add()` - 好友添加事件（匹配 `detail_type == "friend_increase"`）
- `is_friend_delete()` - 好友删除事件（匹配 `detail_type == "friend_decrease"`）

### 请求事件方法

#### 请求信息
- `get_comment()` - 获取请求附言

#### 请求类型判断
- `is_request()` - 是否为请求事件
- `is_friend_request()` - 是否为好友请求
- `is_group_request()` - 是否为群组请求

#### 请求审批（approve / reject）

注册请求处理器并对请求做出决策：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend(event):
    request_id = event.get_request_id()   # 请求标识（缺失时 approve/reject 抛 ValueError）
    if event.get_comment() == "暗号":
        result = await event.approve()    # 同意（可带备注：approve(comment="欢迎")）
    else:
        result = await event.reject()     # 拒绝
    if result.get("status") != "ok":
        # 标准响应格式，失败时 message 说明原因（如 34001 请求已过期）
        pass

@request.on_group_request()               # 群申请 / 群邀请
async def handle_group(event):
    await event.approve()
```

> 审批动作经适配器 `Request` DSL 执行；返回值、错误码与适配器实现要求见
> [请求操作规范](../../standards/request-action-spec.md)。通用注册器
> `request.on_request()`（不区分类型）同样可用。

#### 链路控制（done / is_processed / is_stopped）

- `done(claim=True)` - 认领（默认）或仅阻断后续低优先级处理器
- `is_processed()` - 当前事件是否已被认领
- `is_stopped()` - 当前事件处理链是否已被阻断

认领与阻断的完整语义（优先级交互、命令认领）见
[事件处理入门 · 链路控制：认领与阻断](../../getting-started/event-handling.md#链路控制认领与阻断)。

### 回复功能

#### 基础回复
- `reply(content, method="Text", at_sender=False, quote=False, at_users=None, reply_to=None, at_all=False, via=None, **kwargs)` - 通用回复方法
  - `content`: 发送内容（文本、URL等）
  - `method`: 发送方法，默认 "Text"，可选 "Image"/"Voice"/"Video"/"File" 等
  - `at_sender`: 是否@发送者（自动提取 user_id）
  - `quote`: 是否引用回复当前消息（自动提取 message_id）
  - `at_users`: @用户列表，如 `["user1", "user2"]`
  - `reply_to`: 手动指定回复的消息 ID
  - `at_all`: 是否@全体成员
  - `**kwargs`: 额外参数（如 Mention 方法的 user_id）

- `reply_ob12(message)` - 使用 OneBot12 消息段回复
  - `message`: OneBot12 消息段列表或字典，可配合 MessageBuilder 构建

#### 平台能力查询
- `supports(method)` - 检查当前平台是否支持某发送方法（如 `"Image"`、`"Voice"`），返回 `bool`
- `available_methods()` - 列出当前平台所有可用发送方法，返回方法名列表

#### 转发功能

> **注意**：转发功能需要通过适配器的 Send DSL 实现，Event 包装类本身不提供直接的转发方法。

```python
# 转发消息到群组
adapter = sdk.adapter.get(event.get_platform())
target_id = event.get_group_id()  # 或指定其他群组ID
await adapter.Send.To("group", target_id).Text(event.get_text())
```

> **多账户部署**：处理事件的链路内发送**无需显式指定账户**——框架在事件分发入口把触发事件的账户标识注入调用上下文，`Send` / `Api` / `Request` 链路未显式指定时自动绑定触发事件的账户（显式 `Using()` 永远优先；定时器等无事件上下文场景走默认账户）。即上例转发会从「收到这条事件的账户」发出，无需额外代码。

#### 跨账户重复受理

多账户同群时，同一物理消息可能经多个账户各收到一遍。框架按 `ErisPulse.framework.cross_account_policy` 处理（默认 `off` 不关联）：

- `mark`：后续副本照常分发，但事件顶层注入 `multi_receipt` 字段（`{"event_id": 首个受理事件id, "self_id": 首个受理账户}`）——模块读取该字段自行裁决是否跳过响应
- `drop`：副本在分发入口直接丢弃，模块无感
- **at 点名优待**：mention 目标命中本账户身份（`self.user_id` / `self.account_id`）的副本不参与关联（不注入 `multi_receipt`、不被 `drop`）——被 @ 的账户模块（`on_at_message` 驱动）始终能收到自己的事件
- **会话账户绑定**：`ErisPulse.framework.session_accounts` 可把会话精确绑定到唯一归属账户（绑定会话仅归属账户分发，其他账户副本丢弃；独立于策略生效，at 点名优待同样保留）

> 配置格式、前缀键写法与三层去重分工详见[适配器核心概念](../adapters/core-concepts.md)与[配置文件说明](../../user-guide/configuration.md)。

### 等待回复功能

- `wait_reply(prompt=None, timeout=60.0, callback=None, validator=None, method="Text", pattern=None, regex=None, cmdpass=None, session=False)` - 等待用户回复
  - `prompt`: 提示消息，如果提供会发送给用户
  - `timeout`: 等待超时时间（秒），默认60秒
  - `callback`: 回调函数，当收到回复时执行
  - `validator`: 验证函数，用于验证回复是否有效
  - `method`: 发送提示消息的方法，默认 "Text"
  - `pattern`: glob 通配符（`*` / `?` / `[seq]`），回复文本必须匹配，不匹配则继续等待
  - `regex`: 正则表达式，回复文本必须匹配（`pattern` 与 `regex` 二选一），不匹配则继续等待
  - `cmdpass`: 等待期间是否跳过命令匹配的三态（None 跟随全局配置；True 时命中命令的消息也作为回复消费）
  - `session`: 会话级等待——同会话任何人的回复均可命中（默认仅等待原回复者）
  - 返回用户回复的 Event 对象，超时返回 None

#### 交互方法

- `confirm(prompt=None, timeout=60.0, yes_words=None, no_words=None, method="Text", hint=False, *, session=False, cmdpass=None)` - 确认对话
  - 返回 `True`（确认）/ `False`（否定）/ `None`（超时）
  - 内置中英文确认词自动识别，可自定义词集
  - `method`: 发送方法，默认 "Text"；支持 "Image"/"Markdown" 等非文本方式发送提示
  - `hint`: 是否在提示末尾自动追加确认词提示（如 "（是/否）"），默认 False

- `choose(prompt, options, timeout=60.0, method="Text", options_format="auto", merge_prompt=False, placeholder="{options}", *, session=False, cmdpass=None)` - 选择菜单
  - `options`: 选项文本列表
  - 返回选项索引（0-based），超时返回 `None`
  - `method`: 发送方法，默认 "Text"；文本类方法 (Text/Markdown/md/Html/h5) 默认合并选项到末尾
  - `options_format`: 选项格式（默认: "auto"，根据 method 自动选择内置样式）
    - `"auto"`：Markdown→无序列表（`- 1.选项`），Html→有序列表（`<ol>`），其他→纯文本列表
    - `"list"`：每行一个，如 ``1. 选项A\n2. 选项B``
    - `"inline"`：单行展示，如 ``1.A | 2.B``
    - `"md"`：Markdown 无序列表
    - `"html"`：Html 有序列表
    - `callable`：自定义函数，接收 ``list[str]`` 返回 ``str``
  - `merge_prompt`: 是否强制合并为一条消息发送，默认 False
    - `False`（默认）：文本类方法自动合并；非文本方法先发 prompt 再发 Text 选项
    - `True`：无论什么 method 都合并为一条消息，用用户指定的 method 发送
  - `placeholder`: 选项插入占位符，默认 `{options}`；prompt 中出现该标记的位置替换为选项文本，设为空字符串则始终追加到末尾

- `collect(fields, timeout_per_field=60.0, *, session=False, cmdpass=None)` - 表单收集（字段字典可用 `session` / `cmdpass` 覆盖整体设置）
  - `fields`: 字段列表，每项包含 `key`、`prompt`、可选 `validator`、可选 `method`
  - 返回 `{key: value}` 字典，任一字段超时返回 `None`
  - 每个 field 支持 `method` 键指定发送方法，例如收集图片时用 `{"key": "avatar", "prompt": "请发送头像", "method": "Image"}`
  - 每个 field 可选 `options` 键（列表），提供时该字段变为选择题（自动调用 choose 逻辑）
  - 每个 field 可选 `options_format`、`merge_prompt`、`placeholder` 键，控制选项格式、消息合并行为和占位符

- `wait_for(event_type="message", condition=None, timeout=60.0)` - 等待任意事件
  - `condition`: 过滤函数，返回 `True` 时匹配
  - 返回匹配的 Event 对象，超时返回 `None`

- `conversation(timeout=60.0)` - 创建多轮对话上下文；其 `wait()` 同样支持 `pattern` / `regex` / `session` / `cmdpass`
  - 返回 `Conversation` 对象，支持 `say()`/`wait()`/`confirm()`/`choose()`/`collect()`/`stop()`
  - `is_active` 属性表示对话是否活跃

#### 交互方法示例

**confirm() - 确认对话：**

```python
from ErisPulse.Core.Event import Event
@command("delete", help="删除数据")
async def delete_handler(event: Event):
    if await event.confirm("确定要删除所有数据吗？"):
        sdk.storage.delete("all_data")
        await event.reply("数据已删除")
    else:
        await event.reply("已取消")
```

**confirm() - 带提示词：**

```python
# hint=True 会在提示末尾追加 "（是/否）"
if await event.confirm("确定继续？", hint=True):
    await event.reply("已继续")
# 用户看到：确定继续？（是/否）
```

**choose() - 选择菜单：**

```python
from ErisPulse.Core.Event import Event
@command("color", help="选择颜色")
async def color_handler(event: Event):
    choice = await event.choose("请选择颜色：", ["红色", "绿色", "蓝色"])
    if choice is not None:
        colors = ["红色", "绿色", "蓝色"]
        await event.reply(f"你选择了：{colors[choice]}")
```

**choose() - 选项格式化与消息合并：**

```python
# inline 格式：选项显示在同一行
choice = await event.choose("请选择：", ["A", "B", "C"], options_format="inline")
# 输出：1.A | 2.B | 3.C

# 自定义格式
choice = await event.choose("请选择：", ["猫", "狗"],
    options_format=lambda opts: " / ".join(opts))
# 输出：猫 / 狗

# options_format="auto"（默认）：根据 method 自动选择内置样式
# Markdown → 无序列表
choice = await event.choose(
    "## 请选择", ["猫", "狗"],
    method="Markdown",  # auto 自动识别为 md 列表
)
# 输出：
# ## 请选择
# - 1. 猫
# - 2. 狗

# Html → 有序列表
choice = await event.choose(
    "<h2>请选择</h2>", ["猫", "狗"],
    method="Html", merge_prompt=True,  # auto 自动识别为 html 列表
)
# 输出：
# <h2>请选择</h2>
# <ol><li>1. 猫</li><li>2. 狗</li></ol>

# 合并模式 + 占位符
choice = await event.choose(
    "## 请选择\n{options}\n请回复编号",
    ["猫", "狗"],
    method="Markdown", merge_prompt=True,
)

# 自定义占位符
choice = await event.choose(
    "请选择: [choices]",
    ["猫", "狗"],
    placeholder="[choices]",
)
```

**collect() - 表单收集：**

```python
from ErisPulse.Core.Event import Event
@command("register", help="注册")
async def register_handler(event: Event):
    data = await event.collect([
        {"key": "name", "prompt": "请输入姓名："},
        {"key": "age", "prompt": "请输入年龄：",
         "validator": lambda e: e.get_text().isdigit()},
    ])
    if data:
        await event.reply(f"注册成功！{data['name']}，{data['age']}岁")
```

**非 Text 方法的 reply：**

```python
await event.reply("http://example.com/img.jpg", method="Image")
await event.reply("http://example.com/audio.mp3", method="Voice")

from ErisPulse.Core.Event import MessageBuilder
segments = MessageBuilder.text("看这张图：").image("http://example.com/img.jpg").build()
await event.reply_ob12(segments)
```

> 完整的 Conversation 多轮对话用法请参考 [Conversation 多轮对话](../../advanced/conversation.md)。

### 命令信息

#### 命令基础
- `get_command_name()` - 获取命令名称
- `get_command_args()` - 获取命令参数列表
- `get_command_raw()` - 获取命令原始文本
- `get_command_info()` - 获取完整命令信息字典
- `is_command()` - 是否为命令

### 原始数据

- `get_raw()` - 获取平台原始事件数据
- `get_raw_type()` - 获取平台原始事件类型

### 平台扩展方法

适配器可以为 Event 包装类注册平台专有方法。方法仅在对应平台的 Event 实例上可用，其他平台访问时抛出 `AttributeError`。

平台方法通过 `Event.__getattribute__` 优先于内置方法生效，因此可以覆写 `confirm`、`choose`、`collect`、`wait_reply` 等内置交互方法，提供平台特色实现（如按钮、卡片等）。内置实现作为 `_builtin_*` 函数导出供覆写方调用。

```python
# 邮件事件 - 只有邮件方法
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ 返回 "Hello"
event.get_chat_type()    # ❌ AttributeError

# Telegram 事件 - 只有 Telegram 方法
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ 返回 "private"
event.get_subject()      # ❌ AttributeError

# 内置方法始终可用
event.get_text()         # ✅ 任何平台
event.reply("hi")        # ✅ 任何平台
```

### 查询已注册方法

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("email")
# ["get_subject", "get_from", ...]
```

### `hasattr` 和 `dir` 支持

```python
hasattr(event, "get_subject")   # 仅当 platform="email" 时返回 True
"get_subject" in dir(event)     # 同上
```

### 跨平台扩展（通配符）

`register_event_method` 和 `register_event_mixin` 支持传 `"*"` 作为平台名，注册的方法在**所有平台**的 Event 实例上都可用。适合 AI 对话、上下文管理等需要跨平台复用的功能。

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    # self 为 Event 实例，可访问事件数据和内置方法
    await self.reply(f"AI: {prompt}")
```

注册后，任何平台的事件处理器都能调用 `event.ai_chat(...)`。

方法解析优先级（从高到低）：平台特定方法 → 通配符方法 → 内置方法 → 字典键访问。

> 适配器开发者注册扩展方法的方式请参阅 [事件系统 API - 跨平台扩展](../../api-reference/event-system.md#跨平台扩展通配符)。



### 模块开发最佳实践

# 模块开发最佳实践

> [!TIP]
> **什么时候需要读这篇**：写完第一个模块后建议阅读（工程化最佳实践）。不需要则跳过，不影响其它功能的使用。


这里汇总模块开发的工程写法约定：异步操作不阻塞事件循环、配置用声明式、托管别人的资源要随卸载释放——照着写能避开内存泄漏、后台任务残留、热重载失效这些模块开发最常见的坑。

## 模块设计

### 1. 单一职责原则

每个模块应该只负责一个核心功能：

```python
# 好的设计：每个模块只负责一个功能
class WeatherModule(BaseModule):
    """天气查询模块"""
    pass

class NewsModule(BaseModule):
    """新闻查询模块"""
    pass

# 不好的设计：一个模块负责多个不相关的功能
class UtilityModule(BaseModule):
    """包含天气、新闻、笑话等多个功能"""
    pass
```

### 2. 模块命名规范

```toml
[project]
name = "ErisPulse-ModuleName"  # 使用 ErisPulse- 前缀
```

### 3. 清晰的配置管理

推荐使用声明式配置（`ConfigClass` + `BaseConfig`），获得类型安全、自动模板生成、WebUI 表单支持等能力：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_url: str = field(default="https://api.example.com", metadata={
        "description": {"i18n": "my_module.api_url", "default": "API 地址"},
    })
    timeout: int = field(default=30, metadata={
        "description": {"i18n": "my_module.timeout", "default": "超时时间（秒）"},
    })
    cache_ttl: int = field(default=3600, metadata={
        "description": {"i18n": "my_module.cache_ttl", "default": "缓存存活时间（秒）"},
    })

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    async def do_something(self):
        cfg = self.cfg  # 类型安全，实时读取
        await self._fetch(cfg.api_url, timeout=cfg.timeout)
```

也可以在继续使用手动方式读写配置存储（见[模块核心概念](core-concepts.md#配置管理)）。

### 声明式翻译键（v2.7.0+）

模块可以通过 `I18nClass` 集中声明翻译键，框架自动注册到 i18n 系统，无需手动调用 `i18n.register()`。

```python
from ErisPulse.Core.Bases import BaseI18n, I18nKey

class MyModule(BaseModule):
    class I18nClass(BaseI18n):
        # 带占位符的业务翻译键
        welcome: I18nKey = I18nKey(
            default="Welcome, {name}!",
            zh_CN="欢迎你，{name}！",
            zh_TW="歡迎你，{name}！",
            en="Welcome, {name}!",
            ja="ようこそ、{name}！",
            ru="Добро пожаловать, {name}!",
        )
        # 配置字段描述的翻译
        api_url: I18nKey = I18nKey(
            default="API URL",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API URL",
            ja="API URL",
            ru="API URL",
        )
```

详细用法见 [i18n 文档](../../advanced/i18n.md#推荐写法通过-i18nclass-声明翻译键-v270)。

## 异步编程

### 1. 使用异步库

```python
# 推荐使用 SDK 内置 HTTP 客户端（异步，自动日志和统计）
from ErisPulse.Core import client

class MyModule(BaseModule):
    async def fetch_data(self, url):
        resp = await client.get(url)
        return await resp.json()

# 也可通过 sdk.client 使用（效果相同）
from ErisPulse import sdk

class MyModule(BaseModule):
    async def fetch_data(self, url):
        resp = await sdk.client.get(url)
        return await resp.json()

# 不要使用 aiohttp 直接导入（不便于框架统一管理）
import aiohttp

class MyModule(BaseModule):
    async def fetch_data(self, url):
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                return await response.json()

# 不要使用 requests（同步，会阻塞事件循环）
import requests

class MyModule(BaseModule):
    def fetch_data(self, url):
        return requests.get(url).json()  # 会阻塞事件循环
```

### 2. 正确的异步操作

```python
from ErisPulse.Core.Event import Event  # event: Event 注解强烈建议；自定义方法补全见 epsdk types

async def handle_command(self, event: Event):
    # 需要等待结果的耗时操作：直接 await（生命周期明确）
    result = await self._long_operation()

async def on_load(self, event: dict):
    # 后台任务（轮询/定时/fire-and-forget）：用 self.spawn()，
    # 模块卸载时框架在 on_unload 之后兜底取消，避免持有 self 导致泄漏
    self.spawn(self._poll())
```

> [!NOTE]
> 后台任务推荐 `self.spawn()`（ErisPulse **2.8.0+**）。**2.8.3 起**裸 `asyncio.create_task`
> 也会自动隐式归属模块（Task Factory 自动登记，卸载时兜底取消，不再泄漏 `self` 引用）；
> `self.spawn()` 仍是推荐写法——支持非主循环线程调度回主循环、显式 `owner=` 指定。
> **2.8.3 之前**的版本裸任务不归属、会持有 `self` 引用导致模块实例无法被回收
> （热重载泄漏），必须用 `self.spawn()`。详见 [生命周期管理](../../advanced/lifecycle.md#后台任务归属与自动取消)。

### 3. 资源管理

```python
async def on_load(self, event):
    # SDK 客户端已自动管理连接池，无需手动创建 session
    pass
    
async def on_unload(self, event):
    # 如需自定义客户端，记得清理资源
    pass
```

## 事件处理

### 1. 使用 Event 包装类

```python
from ErisPulse.Core.Event import Event
# 使用 Event 包装类的便捷方法
@command("info")
async def info_command(event: Event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"你好，{nickname}！")

# 而非直接访问字典
@command("info")
async def info_command(event: Event):
    user_id = event["user_id"]  # 不够清晰，容易出错
```

### 2. 合理使用懒加载

```python
# 低频命令模块：声明 activate_on 触发器，首个匹配命令到达时自动激活（保持懒加载）
class CommandModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True, activate_on=[
            {"command": {"name": "dice", "help": "掷一个骰子", "aliases": ["d"]}},
        ])

# 低频监听器模块：声明事件触发器，事件到达时自动激活
class ListenerModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True, activate_on=[
            {"notice": "group_member_increase"},
        ])

# 高频触发（每条消息都要处理）或启动时就必须就绪的模块：立即加载
class HotListenerModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=False)

# 工具模块适合懒加载
class UtilityModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True)
```

> `activate_on` 的完整语法（事件三形式 / 命令简写与 dict 声明 / help 回退链）见
> [懒加载模块系统](../../advanced/lazy-loading.md#事件驱动懒激活activate_on)。

### 3. 事件处理器注册

```python
from ErisPulse.Core.Event import Event
async def on_load(self, event):
    # 在 on_load 中注册事件处理器
    @command("hello")
    async def hello_handler(event: Event):
        await event.reply("你好！")
    
    @message.on_group_message()
    async def group_handler(event: Event):
        self.logger.info("收到群消息")
    
    # 不需要手动注销，框架会自动处理
```

## 工具模块：托管别人东西时要接住"卸载通知"

**什么时候需要**：你的模块替其他模块保管东西（定时回调、订阅者、连接、缓存条目……）。这些引用在对方模块卸载后如果一直不丢弃，对方实例就永远无法被回收——这是工具模块最常见的内存泄漏来源。

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.runtime import off_cleanup, on_cleanup

class MyToolModule(BaseModule):
    def __init__(self):
        self._entries = {}  # {模块名: 托管的东西}

    def register(self, entry):
        owner = on_cleanup(self._drop)   # ① 登记时挂入清理链，自动识别调用方
        self._entries.setdefault(owner, []).append(entry)

    def _drop(self, owner: str):
        self._entries.pop(owner, None)   # ② 对方卸载时框架自动调用：丢弃它的东西

    async def on_unload(self, event):
        off_cleanup(self._drop)          # ③ 自己卸载前注销钩子
```

就这么多，框架保证：

- 对方模块被**卸载 / 禁用**（或适配器关闭）时，`_drop("对方模块名")` 一定会被调用
- **调用方识别全自动**：对方在 `on_load` 里直接调 `sdk.MyToolModule.register(...)`，或经 `sdk.module.call("MyToolModule", "register", ...)` 调用，都能正确识别是谁
- 不用操心时机——钩子在框架清理链内触发，早于泄漏诊断，不会误报

不接入的后果：对方 `purge` 彻底卸载时实例无法回收（泄漏诊断报"不可回收"）；若对方自己也不在 `on_unload` 里向你注销，泄漏就是永久性的。

**普通模块（不托管别人东西）不需要关心这个**——框架资源（命令 / 处理器 / 路由 / 后台任务……）的卸载清理是全自动的。

> 触发时机、调用方识别规则、超时与容错等细节见
> [归属权系统 · 工具模块指南](../../advanced/ownership.md#工具模块指南托管其它模块的句柄)。

## 错误处理

### 1. 分类异常处理

```python
from ErisPulse.Core.Event import Event
from ErisPulse.Core.Bases.errors import ClientError

async def handle_event(self, event: Event):
    try:
        result = await self._process(event)
    except ValueError as e:
        # 预期的业务错误
        self.logger.warning(f"业务警告: {e}")
        await event.reply(f"参数错误: {e}")
    except ClientError as e:
        # 网络错误（sdk.client 的底层 aiohttp 异常已自动转换）
        self.logger.error(f"网络错误 {e.method} {e.url}: {e}")
        await event.reply("网络请求失败，请稍后重试")
    except Exception as e:
        # 未预期的错误
        self.logger.error(f"未知错误: {e}", exc_info=True)
        await event.reply("处理失败，请联系管理员")
        raise
```

### 2. 超时处理

```python
# 推荐使用 SDK 内置客户端（自带超时和重试）
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import ClientTimeoutError

async def fetch_with_timeout(self, url, timeout=30):
    try:
        resp = await client.get(url, timeout=timeout)
        return await resp.json()
    except ClientTimeoutError:
        self.logger.warning(f"请求超时: {url}")
        raise
```

## 存储系统

### 1. 使用事务

```python
# 使用事务确保数据一致性
async def update_user(self, user_id, data):
    with self.sdk.storage.transaction():
        self.sdk.storage.set(f"user:{user_id}:profile", data["profile"])
        self.sdk.storage.set(f"user:{user_id}:settings", data["settings"])

# ❌ 不使用事务可能导致数据不一致
async def update_user(self, user_id, data):
    self.sdk.storage.set(f"user:{user_id}:profile", data["profile"])
    # 如果这里出错，上面的设置无法回滚
    self.sdk.storage.set(f"user:{user_id}:settings", data["settings"])
```

### 2. 批量操作

```python
# 使用批量操作提高性能
def cache_multiple_items(self, items):
    self.sdk.storage.set_multi({
        f"item:{k}": v for k, v in items.items()
    })

# ❌ 多次调用效率低
def cache_multiple_items(self, items):
    for k, v in items.items():
        self.sdk.storage.set(f"item:{k}", v)
```

## 日志记录

### 1. 合理使用日志级别

```python
# DEBUG: 详细的调试信息（仅开发时）
self.logger.debug(f"输入参数: {params}")

# INFO: 正常运行信息
self.logger.info("模块已加载")
self.logger.info(f"处理请求: {request_id}")

# WARNING: 警告信息，不影响主要功能
self.logger.warning(f"配置项 {key} 未设置，使用默认值")
self.logger.warning("API 响应慢，可能需要优化")

# ERROR: 错误信息
self.logger.error(f"API 请求失败: {e}")
self.logger.error(f"处理事件失败: {e}", exc_info=True)

# CRITICAL: 致命错误，需要立即处理
self.logger.critical("数据库连接失败，机器人无法正常运行")
```

### 2. 结构化日志

```python
# 使用结构化日志，便于解析
self.logger.info(f"处理请求: request_id={request_id}, user_id={user_id}, duration={duration}ms")

# ❌ 使用非结构化日志
self.logger.info(f"处理请求了，来自用户 {user_id}，用时 {duration} 毫秒")
```

## 性能优化

### 1. 使用缓存

```python
class MyModule(BaseModule):
    def __init__(self):
        self._cache = {}
        self._cache_lock = asyncio.Lock()
    
    async def get_data(self, key):
        async with self._cache_lock:
            if key in self._cache:
                return self._cache[key]
            
            # 从数据库获取
            data = await self._fetch_from_db(key)
            
            # 缓存数据
            self._cache[key] = data
            return data
```

### 2. 避免阻塞操作

```python
from ErisPulse.Core.Event import Event
# 使用异步操作
async def process_message(self, event: Event):
    # 异步处理
    await self._async_process(event)

# ❌ 阻塞操作
async def process_message(self, event: Event):
    # 同步操作，阻塞事件循环
    result = self._sync_process(event)
```

## 安全性

### 1. 敏感数据保护

```python
# 敏感数据存储在配置中（声明式 ConfigClass，secret 字段不进入日志/导出）
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseModule, BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_key: str = field(
        default="",
        metadata={"description": "API 密钥", "secret": True},
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def check_api_key(self):
        if not self.cfg.api_key or self.cfg.api_key == "YOUR_API_KEY_HERE":
            raise ValueError("请在 config.toml 中配置有效的 API 密钥")

# ❌ 敏感数据硬编码
class MyModule(BaseModule):
    API_KEY = "sk-1234567890"  # 不要这样做！
```

### 2. 输入验证

```python
from ErisPulse.Core.Event import Event
# 验证用户输入
async def process_command(self, event: Event):
    user_input = event.get_text()
    
    # 验证输入长度
    if len(user_input) > 1000:
        await event.reply("输入过长，请重新输入")
        return
    
    # 验证输入格式
    if not re.match(r'^[a-zA-Z0-9]+$', user_input):
        await event.reply("输入格式不正确")
        return
```

## 测试

### 1. 单元测试

```python
import pytest
from ErisPulse.Core.Bases import BaseModule

class TestMyModule:
    def test_config_defaults(self):
        """测试配置默认值"""
        config = MyModule.ConfigClass()
        assert config.timeout == 30
```

### 2. 集成测试

```python
@pytest.mark.asyncio
async def test_command_handling():
    """测试命令处理"""
    module = MyModule()
    await module.on_load({})
    
    # 模拟命令事件
    event = create_test_command_event("hello")
    await module.handle_command(event)
```

## HTTP 路由生命周期

模块通过 `router` 注册的 HTTP/WebSocket 路由，其生命周期由框架按**归属原则**自动管理：

- 注册时的命名空间即归属标识；**reload / unload 时框架会自动清理该归属下的全部路由与连接资源**，无需手动注销
- 因此 **`on_load` 中必须无条件重新注册路由**。不要用实例级布尔标志做"只注册一次"的优化：配置热重载会触发 stop/start 并**复用同一实例**，标志残留会导致路由被清理后**永久丢失**，表现为接口 404 且重启进程才恢复

```python
class MyModule(BaseModule):
    async def on_load(self):
        # 每次加载无条件重注册
        router.register_http_route("MyModule", "/api/panel", self._panel, methods=["GET"])
```

需要提前手动卸载路由（如动态下线某个入口）时，可主动注销：

```python
from ErisPulse.Core import router

router.unregister_http_route("MyModule", "/api/panel")
```

- 前端/调用方在热重载窗口可能收到路由 404，属瞬时现象；面向浏览器的交互页建议对 404 做有限次自动重试

## 部署

### 1. 版本管理

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
```

遵循语义化版本：
- MAJOR.MINOR.PATCH
- 主版本：不兼容的 API 变更
- 次版本：向下兼容的功能新增
- 修订号：向下兼容的问题修正

### 2. README 头部

`epsdk create` 生成的 README 已内置 ErisPulse 头部标识（Logo + 徽章行）。两种推荐模式：

**模式 A — 仅 ErisPulse Logo（默认）：**

```markdown
<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="MyModule" />

# MyModule

**一句话描述**

<p>
  <a href="https://pypi.org/project/ErisPulse-MyModule/"><img src="https://img.shields.io/pypi/v/ErisPulse-MyModule?style=for-the-badge&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://pypi.org/project/ErisPulse-MyModule/"><img src="https://img.shields.io/badge/Python-3.11+-FFD43B?style=for-the-badge&logo=python&logoColor=blue" alt="Python"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <a href="https://github.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/Powered_by-ErisPulse-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="ErisPulse"></a>
</p>

</div>
```

**模式 B — 模块图标 × ErisPulse Logo（有自定义图标时）：**

```markdown
<div align="center">

<img src=".github/assets/MyModuleIcon.svg" width="120" alt="MyModule" />
<span style="font-size:44px;color:#c8c8c8;margin:0 18px;vertical-align:middle;">×</span>
<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" height="120" alt="ErisPulse" />

# MyModule
（徽章行同上）
</div>
```

可按需追加 GitHub Stars、Downloads 等徽章。Logo 也可下载到项目本地（`.github/assets/ErisPulseLogo.png`）改为相对路径引用。



### 数据模型层（ORM）

# 数据模型层（ORM）

> [!TIP]
> **什么时候需要读这篇**：需要数据模型、自动建表或关系映射时。不需要则跳过，不影响其它功能的使用。

> [!NOTE]
> **ORM 是异步原生的**：全部 CRUD 方法（`create` / `get` / `save` / `delete` / `create_table` / QuerySet 终结操作）都是 `async def`，直接在事件循环内 `await` 调用即可——底层驱动为 aiosqlite / aiomysql / asyncpg（随存储后端切换），不存在同步阻塞。KV 存储的同步 `get`/`set` 是兼容层，与 ORM 无关。


2.9.0 起框架内置声明式数据模型层：继承 `Model` 并用 `Field` 声明字段，即可获得自动建表与增删改查能力。模型直接构建在内置存储层之上——SQLite / MySQL / PostgreSQL 由 `ErisPulse.storage.backend` 配置决定，**切换后端无需修改模型代码**。

## 声明模型

```python
from ErisPulse.Core.Bases import Model, Field

class User(Model):
    id: int = Field(primary_key=True, autoincrement=True)
    name: str = Field(max_length=64)
    age: int = Field(default=0, ge=0, le=150)
    role: str = Field(default="user", choices=["user", "admin"])
    tags: list = Field(default_factory=list)          # JSON 列，读写自动序列化
    bio: str = Field(default="", description={"i18n": "user.bio", "default": "简介"})
```

- 表名默认取类名 snake_case（`UserProfile → user_profile`），可用 `__tablename__ = "xxx"` 覆写
- `Field` 的约束词表与声明式配置类一致（`choices` / `ge` / `le` / `max_length`，`description` 同样支持 i18n 字典）；校验器引擎与配置校验同源

## 字段参数

| 参数 | 说明 |
|------|------|
| `default` | 默认值（未提供且非自增 → 必填 NOT NULL） |
| `default_factory` | 可变默认值工厂（如 `list`） |
| `primary_key` | 主键（多个即复合主键，收敛为表级 `PRIMARY KEY (a, b)`） |
| `autoincrement` | 自增主键（隐含主键，`create` 后自动回填；单列主键专用，与复合主键互斥） |
| `max_length` | 字符串最大长度（生成 `VARCHAR(n)`，写入校验） |
| `nullable` | 是否允许 NULL（默认 False） |
| `index` | 生成普通索引 |
| `unique` | 唯一约束 |
| `choices` / `ge` / `le` | 枚举 / 数值范围（写入校验） |
| `description` | 描述（i18n 字典，与配置类同格式） |
| `column_type` | 覆写 SQL 列类型定义 |
| `foreign_key` | 列级外键约束（`"表.列"`，生成 `REFERENCES`） |
| `on_delete` | 外键删除动作：`CASCADE` / `SET NULL` / `RESTRICT` / `NO ACTION` / `SET DEFAULT` |
| `auto_now_add` | 插入时自动写入当前时间戳（浮点纪秒） |
| `auto_now` | 插入与实例 `save()` 更新时均自动写入（`QuerySet.update` 批量路径不触发） |

## 复合主键与联合唯一

多个 `primary_key=True` 字段组成复合主键，`get` / `save` / `delete` 按全部主键列定位；
`__unique_together__` 声明联合唯一分组（可多组）：

```python
class Membership(Model):
    __tablename__ = "memberships"
    __unique_together__ = (("user_id", "group_id"),)

    user_id: int = Field(primary_key=True)
    group_id: int = Field(primary_key=True)
    role: str = Field(default="member")

m = await Membership.get(user_id=1, group_id=2)
```

- `autoincrement` 与复合主键互斥，共存时模型定义即报错
- `__unique_together__` 以唯一索引实现（`uq_` 前缀索引名）：新建表随建表生成，**已存在的表执行 `create_table()` 自动补建**，无需重建
- 复合主键模型暂不支持关系映射（has-many / belongs-to），实例访问时明确报错

## 建表与 CRUD

```python
await User.create_table()                      # 幂等（IF NOT EXISTS）

user = await User.create(name="Alice", age=20) # 插入（自增主键自动回填）
got = await User.get(id=user.id)               # 等值查询首条

users = await User.where(User.age > 18).order_by("-age").limit(10).all()
first = await User.where(User.name == "Alice").first()
total = await User.count(User.age > 18)

user.age = 21
await user.save()                              # 按主键更新（先约束校验）；主键缺失时退化为插入（自增主键同样回填到实例）
await user.save(update_fields=["age"])         # 部分列更新（白名单，其余列不写入）
await user.delete()                            # 按主键删除

user, created = await User.get_or_create({"age": 20}, name="Alice")      # 查得即返回；无则创建
user, created = await User.update_or_create({"age": 21}, name="Alice")   # 查得更新 defaults 并保存；无则创建

await User.update_all(User.age > 18, role="adult")  # 批量更新
await User.delete_all(User.age > 100)               # 批量删除
```

> [!NOTE]
> `get_or_create` / `update_or_create` 在并发竞争下两个协程可能同时走到创建分支——唯一约束（主键 / `unique` / `__unique_together__`）会让后到者收到 `StorageOperationError`；需要幂等语义时捕获后重查一次。

查询表达式支持 `> >= < <= == !=`，以及 `&`（与）/ `|`（或）组合；IN 条件使用 `where_in`：

```python
await User.where(User.age > 18).all()
await User.where_in("name", ["Alice", "Bob"]).all()                       # IN 条件（类型检查友好）
await User.where((User.age > 18) & User.name.in_(["Alice", "Bob"])).all() # IN 与其他条件组合（in_ 为运行时能力）
```

> [!TIP]
> **类型检查友好**：字段按值类型注解（`age: int = Field(...)`）声明时，类访问比较（`User.age > 18`）在 mypy / pyright / ty 视角是 `bool`，运行时实际产物是条件对象——条件入口（`where` / `count` / `delete_all` / `update_all`）已兼容该形态，调用点无需任何 `ignore` 注释；真正的布尔值入参（无法编译为 SQL）会在运行时被明确拒绝。查询返回值已静态类型化：`first()` / `all()` / `get()` / `create()` 的结果即为模型实例，字段访问有完整类型提示。
>
> 条件对象不可做真值判断（`if User.age > 18:` 抛错），多条件组合请用 `&` / `|` 而非 `and` / `or`。条件构建辅助函数的返回类型建议标注 `Condition | bool`。

## 事务

ORM 读写与框架存储层共用同一事务路由：处于 `storage.atransaction()` 环境事务内时，`create` / `save` / `delete` 与查询自动复用事务连接，随事务统一提交或回滚，不会独立提交。

```python
async with storage.atransaction():
    await User.create(name="Alice")
    ...  # 块内抛异常时，上面的 INSERT 一并回滚
```

## 与声明式配置类的关系

模型声明与 `ConfigClass`（`@dataclass + field(metadata=...)`）**共享同一套底层**——约束词表、校验器引擎（`validate_field_constraints`）、类型类别注册表（`python_type_category`）；但类基座有意分立：配置字段是普通值（TOML 往返、一次加载热更新），模型字段是列描述符（类访问 = 查询表达式、逐行实例）。一份声明语法，两个各司其职的基座。

### 两种声明何时用哪个

| 维度 | 配置类 `field(metadata=...)` | 模型字段 `Field()` |
|------|------------------------------|---------------------|
| 适用场景 | 模块行为参数（少量、人工可读、需热更新） | 业务数据记录（多行、程序读写、需查询） |
| 存储形态 | `config.toml`（注释保留、TOML 往返） | 数据库表（自动建表、SQL 方言） |
| 值形态 | 普通值（`dataclass` 属性直读） | 描述符（类访问 = 列表达式，实例访问 = 行值） |
| 约束声明 | `metadata={"choices": ..., "min": ..., "max": ...}` | `Field(choices=..., ge=..., le=..., max_length=...)` |
| 共享底层 | 校验器引擎 + 约束词表 + 类型类别注册表（同一套） | 同左 |

经验法则：**"模块怎么运转"用配置类，"用户产生了什么数据"用模型**。

## 边界与注意事项

- 后端由全局存储配置决定；模型可用 `__storage__` 类属性覆写为自定义 SQL 存储后端实例（`SQLStorageBase`，测试注入用）
- `list` / `dict` 字段（含参数化泛型如 `list[int]`、`dict[str, int]`）按容器类别以 JSON 文本列存储，读写自动序列化
- 写入（`create` / `save`）前自动执行约束校验，失败抛 `ValueError`（本地化消息）
- 自动迁移已交付**新增列**场景（见下文）；列类型变更与删列需手工处理
- 触发存储连接失败时的行为与存储层一致：不崩溃框架，冷却后自动重连

## 自动迁移（阶段二）

`create_table()` 在表已存在时自动对比现有列与模型字段：**新增字段**自动执行
`ALTER TABLE ADD COLUMN`（迁移列剔除 `NOT NULL` 约束，存量行回填 NULL），
声明了 `index=True` 的新字段同步建索引。无需手工写迁移脚本。

```python
# v1 上线后模型演进：新增 email / bio 字段
class User(Model):
    __tablename__ = "orm_users"

    id: int = Field(primary_key=True, autoincrement=True)
    name: str = Field(max_length=64)
    age: int = Field(default=0)
    email: str = Field(default="")     # 新增：下次 create_table() 自动 ADD COLUMN
    bio: str = Field(default="")

await User.create_table()              # 幂等：仅迁移新增列
```

**边界**：仅支持新增列；主键变更、列类型变更、删列需手工处理（避免破坏性
ALTER 误操作）。

## 外键（关系映射基础）

`foreign_key="表.列"` 声明列级外键约束，DDL 生成 `REFERENCES` 子句；`on_delete`
声明删除动作（如 `"CASCADE"` 级联删除引用行）：

```python
class Post(Model):
    __tablename__ = "posts"

    id: int = Field(primary_key=True, autoincrement=True)
    author: int = Field(foreign_key="orm_users.id", on_delete="CASCADE")

    content: str = Field(max_length=255)
```

## 关系映射（relationship）

在模型类体中以类属性声明 `relationship()`，**方向按外键列声明在哪张表自动判定**：

```python
from ErisPulse.Core.Bases import Model, Field, relationship

class User(Model):
    __tablename__ = "orm_users"

    id: int = Field(primary_key=True, autoincrement=True)
    name: str = Field(max_length=64)

    posts = relationship("Post", foreign_key="author")   # 外键在对方表 → has-many

class Post(Model):
    __tablename__ = "posts"

    id: int = Field(primary_key=True, autoincrement=True)
    author: int = Field(foreign_key="orm_users.id")
    content: str = Field(max_length=255)

    writer = relationship("User", foreign_key="author")  # 外键在本表 → belongs-to
```

**has-many**：实例属性返回查询集，`QuerySet` 全部链式能力可用，
`create` 自动回填本表主键到对方外键列：

```python
alice = await User.get(name="Alice")

posts = await alice.posts.all()                          # 该用户的全部文章
latest = await alice.posts.order_by("-id").first()
total = await alice.posts.count()
hot = await alice.posts.where(Post.content != "").all()  # 追加对方表字段条件
await alice.posts.delete()                               # 只删该用户的

new_post = await alice.posts.create(content="hi")        # author 自动 = alice.id
```

**belongs-to**：直接 `await` 得到对方实例（无匹配或外键为 NULL 返回 `None`）：

```python
post = await Post.get(id=1)
writer = await post.writer          # User 实例或 None
await writer.posts.count()          # 双向互通
```

**要点**：

- `related` 传类名字符串（按模型类名注册表惰性解析，两侧定义顺序无关）或直接传模型类
- 关系查询与对方模型使用各自的存储后端（不支持跨后端 JOIN——关系查询是独立的两条 SQL）
- 关系查询不缓存，每次访问都是即时查询；改用 `User.where(...)` 仍可做任意自定义查询



=====
发布与工具
=====


### 发布模块到模块商店

# 发布与模块商店指南

> [!TIP]
> **什么时候需要读这篇**：将作品发布到 PyPI / 模块商店时。不需要则跳过，不影响其它功能的使用。


将你开发的模块或适配器发布到 ErisPulse 模块商店，让其他用户可以方便地发现和安装。

## 模块商店概述

ErisPulse 模块商店是一个集中式的模块注册表，用户可以通过 CLI 工具浏览、搜索和安装社区贡献的模块、适配器。

### 浏览与发现

```bash
# 列出远程可用的所有包
epsdk list-remote

# 只查看模块
epsdk list-remote -t modules

# 只查看适配器
epsdk list-remote -t adapters

# 强制刷新远程包列表
epsdk list-remote -r
```

你也可以访问 [ErisPulse 官网](https://www.erisdev.com/#market) 或 [ErisPulse Workbench](https://workbench.erisdev.com/) 的「模块列表」在线浏览模块商店。工作台的账号、模块管理与托管域名等全部功能见 [ErisPulse 工作台](../ecosystem/workbench.md)。

### 支持的提交类型

| 类型 | 说明 | Entry-point 组 |
|------|------|----------------|
| 模块 (Module) | 扩展机器人功能、实现业务逻辑 | `erispulse.module` |
| 适配器 (Adapter) | 连接新的消息平台 | `erispulse.adapter` |

## 快速发布

整个过程只需要三步：配置项目 → 发布到 PyPI → 提交到模块商店。

### 1. 配置 pyproject.toml

确保项目目录包含 `pyproject.toml`、`README.md`，并根据类型配置 entry-points：

#### 模块

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "模块功能描述"
requires-python = ">=3.11"
license = { text = "MIT" }
authors = [ { name = "yourname" } ]
dependencies = [
    "ErisPulse>=2.0.0",
]

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

#### 适配器

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "适配器功能描述"
requires-python = ">=3.11"

[project.entry-points."erispulse.adapter"]
"myplatform" = "MyAdapter:MyAdapter"
```

> **注意**：包名建议以 `ErisPulse-` 开头，便于用户识别。Entry-point 的键名（如 `"MyModule"`）将作为模块在 SDK 中的访问名称。

### 2. 发布到 PyPI

```bash
# 构建 + 发布（需要 PyPI 账号）
pip install build twine
python -m build
python -m twine upload dist/*
```

发布成功后验证安装：

```bash
pip install ErisPulse-MyModule
```

### 3. 提交到模块商店（ErisPulse Workbench）

模块收录与认证统一由 **ErisPulse Workbench** 承载：**[https://workbench.erisdev.com/](https://workbench.erisdev.com/)**。提交后经 `repository_dispatch` 下发到模块索引仓库，workflow 完成即入商店（通常数分钟）。工作台的登录、令牌、归属认领与托管域名见 [ErisPulse 工作台](../ecosystem/workbench.md)。

#### 方式一：网页提交（推荐首次使用）

1. 打开工作台，用 **GitHub / Codeberg** 账号登录（历史时期的模块可在模块详情页走「认领此模块」找回归属）
2. 左侧「提交新模块」→ 按表单填写：名称 / 类型（module · adapter）/ PyPI 包名 / 描述（≥10 字符）/ 作者 / 仓库地址（github.com 或 codeberg.org）/ 分类（1 工具 · 2 娱乐 · 3 管理 · 4 通知 · 5 AI · 6 平台 · 7 分析）/ 标签 / 最低 SDK 版本
3. 提交即生效并标记「未验证」（仅表示尚未官方审核，用户安装时会收到风险提示需确认）；「认证审核」通过后转为「已验证」

#### 方式二：API 自主提交（CLI / CI 场景）

**① 生成访问令牌**：工作台「开放接口 → 访问令牌」页 → 填写名称 →「生成令牌」。格式为 `epat_` + 40 位十六进制，**仅生成时显示一次**；开启两步验证的账户可勾选「免动态码」，之后敏感接口不再要求 `totp_code`。

**② 调用约定**：

```http
Authorization: Bearer epat_…
Content-Type: application/json
```

请求体必须为 **UTF-8 编码的 JSON**。Windows 终端默认 GBK，中文会被写成非 UTF-8 字节，服务端直接拒绝（报错 `415 ENCODING_INVALID` 并指出问题字段）——先执行 `chcp 65001`，或把请求体存成 UTF-8 文件后用 `curl --data-binary @body.json` 提交。

**③ 提交模块**：

```bash
curl -X POST https://workbench.erisdev.com/api/modules/submit \
  -H "Authorization: Bearer epat_…" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "MyModule",
    "type": "module",
    "package": "ErisPulse-MyModule",
    "description": "模块描述，至少 10 字符",
    "author": "Your Name",
    "repository": "https://github.com/you/MyModule",
    "category": 1,
    "tags": ["工具"],
    "i18n": ["zh", "en"],
    "min_sdk_version": ">=2.7.0"
  }'
```

**④ 查询与管理**：`GET /api/modules/ops?name=MyModule&type=module` 查提交/审核进度；`POST /api/modules/manage` 编辑 / 转正 / 删除；`POST /api/modules/batch` 批量操作。完整端点表见工作台内置「使用文档」（令牌 / 归属认领 / 模块管理 / FAQ）。

### 4. 管理已发布的模块

登录工作台「模块列表」→ 自己的模块详情页，可编辑描述、仓库、标签等（版本号自动从 PyPI 同步）、删除模块、发起归属认领；API 侧走 `manage` / `batch` 端点。

> 刚提交的模块可能需要几分钟才会出现在列表中。

## 更新已发布模块

1. 更新 `pyproject.toml` 中的 `version`
2. 重新构建并上传：`python -m build && python -m twine upload dist/*`
3. 模块商店会自动同步 PyPI 上的最新版本

用户通过 `epsdk upgrade MyModule` 即可升级。

## 发布前检查清单

在推送到 PyPI 之前，请逐项确认以下内容：

### 代码质量

- [ ] 所有公开 API 有类型注解（函数签名和返回值）
- [ ] 所有公开方法有文档字符串（`"""..."""` 格式，包含 `:param` / `:return` / `:raises`）
- [ ] 通过 `ruff check`（无警告）
- [ ] 测试覆盖率 ≥ 80%
- [ ] 通过 `pytest` 全部用例

### 兼容性

- [ ] `pyproject.toml` 声明了最低 SDK 版本：`dependencies = ["ErisPulse>=x.y.z"]`
- [ ] 模块在 `get_meta()` 的 `ModuleMeta(min_sdk_version="x.y.z")` 声明了运行时最低 SDK 版本（适配器用类属性 `min_sdk_version`；驱动用包模块级属性；CLI 扩展用 `Command` 子类类属性）——用户环境 SDK 过低时框架在加载期明确报错并跳过，而非报出难以定位的运行时异常
- [ ] 测试了 Python 3.11 / 3.12 / 3.13 / 3.14 / 3.15
- [ ] 测试了目标操作系统（Windows / Linux / macOS，如适用）
- [ ] 无循环导入依赖

### 配置

- [ ] 如果使用声明式配置（`ConfigClass` + `BaseConfig` / `BotAccountConfig`），配置字段有 `description`（推荐 i18n 格式）和 `ui` 元数据
- [ ] 如果注册了 i18n 翻译键，已覆盖所有 5 种语言（zh-CN / zh-TW / en / ja / ru）
- [ ] 敏感字段标记了 `secret=True`

### 文档

- [ ] `README.md` 有安装说明和基本使用示例
- [ ] `README.md` 说明了配置方式（配置文件示例 + 环境变量）
- [ ] `CHANGELOG.md` 记录了所有变更
- [ ] 适配器更新了平台特性文档（支持的 Send 类型、事件类型等）

### 发布

- [ ] `pyproject.toml` 版本号已更新
- [ ] 构建通过：`python -m build`
- [ ] 已推送到 PyPI：`python -m twine upload dist/*`
- [ ] 安装验证通过：`pip install ErisPulse-xxx && epsdk run`

## 开发模式测试

在正式发布前，可以使用可编辑模式在本地测试：

```bash
epsdk install -e /path/to/MyModule
# 或
pip install -e /path/to/MyModule
```

## 常见问题

### 包名必须以 `ErisPulse-` 开头吗？

不强制，但强烈推荐。这有助于用户在 PyPI 上识别 ErisPulse 生态的包。

### 一个包可以注册多个模块吗？

可以。在 `entry-points` 中配置多个键值对即可：

```toml
[project.entry-points."erispulse.module"]
"ModuleA" = "MyPackage:ModuleA"
"ModuleB" = "MyPackage:ModuleB"
```

### 审核需要多长时间？

通常在 1-3 个工作日内完成。你可以在模块商店「我的模块」中查看验证状态。

## 通过 Docker 镜像分发应用

如果你的应用不适合发布到 PyPI（如包含私有依赖、需要预配置环境），可以通过 **GitHub Container Registry (GHCR)** 发布 Docker 镜像，让其他用户 `docker pull` 一键启动。

### 适用场景

- 你有一个**完整的机器人应用**（模块 + 配置 + 入口脚本），想一键分发
- 模块/适配器依赖**私有包**或有特殊安装流程，不适合 PyPI
- 想提供**开箱即用**的部署方案，降低用户使用门槛

### 1. 创建 Dockerfile

基于 ErisPulse 官方镜像构建，只需添加你的模块即可：

```dockerfile
FROM erispulse/erispulse:latest

LABEL org.opencontainers.image.title="ErisPulse-MyModule" \
      org.opencontainers.image.description="模块描述" \
      org.opencontainers.image.url="https://github.com/yourname/ErisPulse-MyModule" \
      org.opencontainers.image.source="https://github.com/yourname/ErisPulse-MyModule"

COPY pyproject.toml README.md ./
COPY MyModule/ ./MyModule/

RUN uv pip install --system -e .
```

如果模块需要额外的系统依赖（如 SSH 客户端等），在 `RUN uv pip install` 之后添加：

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*
```

> `erispulse/erispulse:latest` 已包含 ErisPulse、ErisPulse-Dashboard、Python 运行时和 uv，无需重复安装。

### 2. 创建 GitHub Actions 工作流

在 `.github/workflows/docker-publish.yml` 中创建：

```yaml
name: 发布 Docker 镜像

on:
  workflow_dispatch:
  push:
    branches:
      - main
    tags:
      - "v*"

permissions:
  contents: read
  packages: write

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: ${{ github.repository_owner }}/my-bot

jobs:
  docker-publish:
    runs-on: ubuntu-latest

    steps:
      - name: 检出代码
        uses: actions/checkout@v4

      - name: 设置 QEMU (多架构支持)
        uses: docker/setup-qemu-action@v3

      - name: 设置 Docker Buildx
        uses: docker/setup-buildx-action@v3

      - name: 登录 GitHub Container Registry
        uses: docker/login-action@v3
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: 提取 Docker 元数据
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}
          tags: |
            type=semver,pattern={{version}}
            type=semver,pattern={{major}}.{{minor}}
            type=raw,value=latest

      - name: 构建并推送 Docker 镜像
        uses: docker/build-push-action@v6
        with:
          context: .
          file: ./Dockerfile
          platforms: linux/amd64,linux/arm64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
```

> `GITHUB_TOKEN` 由 GitHub Actions 自动提供，无需手动创建密钥。

### 3. 触发构建

推送代码或打 Tag 即可自动构建：

```bash
# 推送到 main 分支触发
git push origin main

# 或打 Tag 触发
git tag v1.0.0
git push origin v1.0.0
```

也可在 GitHub 仓库的 **Actions** 页面手动触发。

### 4. 设置镜像为公开

GHCR 镜像默认为 **private**，需要在 GitHub 设置为 Public 后其他用户才能免登录拉取：

1. 进入仓库 → **Packages** → 点击对应 Package
2. **Package settings** → **Danger Zone** → **Change visibility** → **Public**

### 5. 用户使用

构建完成后，用户可以用 `docker run` 一行启动：

```bash
docker run -d \
  --name my-bot \
  -p 8000:8000 \
  -v $(pwd)/config:/app/config \
  -e TZ=Asia/Shanghai \
  -e ERISPULSE_DASHBOARD_TOKEN=your-token \
  --restart unless-stopped \
  ghcr.io/<your-username>/my-bot:latest
```

或使用 `docker-compose.yml`：

```yaml
services:
  my-bot:
    image: ghcr.io/<your-username>/my-bot:latest
    container_name: my-bot
    ports:
      - "8000:8000"
    volumes:
      - ./config:/app/config
    environment:
      - TZ=Asia/Shanghai
      - ERISPULSE_DASHBOARD_TOKEN=${ERISPULSE_DASHBOARD_TOKEN:-}
    restart: unless-stopped
```

### 同时发布到 Docker Hub

扩展工作流，在登录步骤前添加 Docker Hub 登录，并在 `images` 中增加 Docker Hub 地址：

```yaml
      - name: 登录 Docker Hub
        uses: docker/login-action@v3
        with:
          registry: docker.io
          username: ${{ secrets.DOCKERHUB_USERNAME }}
          password: ${{ secrets.DOCKERHUB_TOKEN }}

      - name: 提取 Docker 元数据
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: |
            docker.io/<your-dockerhub-username>/my-bot
            ghcr.io/${{ github.repository_owner }}/my-bot
```

> 需要在仓库 **Settings → Secrets** 中添加 `DOCKERHUB_USERNAME` 和 `DOCKERHUB_TOKEN`。

### Docker 镜像 vs PyPI 发布

| 特性 | Docker 镜像 (GHCR) | PyPI 发布 |
|------|---------------------|-----------|
| 分发方式 | `docker pull` 一键运行 | `pip install` + 手动配置 |
| 适用范围 | 完整应用/解决方案 | 单个模块/适配器 |
| 私有依赖 | 天然支持 | 需要私有 PyPI 源 |
| 模块商店 | 不适用 | 可提交到模块商店 |
| 多架构 | 支持 amd64/arm64 | 与架构无关 |

两种方式不冲突——你可以同时通过 PyPI 发布模块到模块商店，又通过 GHCR 提供开箱即用的 Docker 镜像。



### 模块测试（ErisPulse-Testing）

# 模块测试（ErisPulse-Testing）

> [!TIP]
> **什么时候需要读这篇**：为自己的模块编写自动化测试时。不需要则跳过，不影响其它功能的使用。


[ErisPulse-Testing](https://github.com/ErisPulse/ErisPulse-Testing) 是官方测试工具包：
提供 `TestBot`、测试事件工厂、出站消息捕获与断言面，让模块测试像写普通 pytest 一样简单。

```bash
pip install ErisPulse-Testing
```

> 单向依赖框架的开发期工具，运行时零介入。真连适配器平台的冒烟测试请使用框架仓库的 `tests/devs/test_adapter.py`。

## 快速开始

```python
import pytest
from ErisPulse.Core.Event.command import command
from ErisPulse_Testing import TestBot, create_command_event

async def test_daily(make_testbot):
    async with make_testbot(prefix="/") as bot:
        @command("daily", cooldown="1d", cooldown_reply="今天已签到")
        async def daily(event):
            await event.reply("签到成功！")

        await bot.dispatch(create_command_event("daily", user_id="123"))
        assert bot.last_reply.text == "签到成功！"

        await bot.dispatch(create_command_event("daily", user_id="123"))
        bot.assert_reply_contains("今天已签到")   # 第二次命中冷却
```

`TestBot` 推荐以 `async with` 使用：启动时注册 MockAdapter（捕获全部出站）、
关闭事件去重、应用配置覆写；退出时自动清理框架全局状态，用例之间互不污染。

配套 pytest fixtures（安装后自动可用）：

- `testbot`：function 级标准 TestBot（platform=`test`、前缀 `/`）
- `make_testbot(**kwargs)`：自定义参数工厂（`prefix` / `config` / `platform` / `bot_id` ...）

建议在测试项目配置 `asyncio_mode = "auto"`（`[tool.pytest.ini_options]`），
或给用例加 `@pytest.mark.asyncio`。

## 事件工厂

| 函数 | 说明 |
|------|------|
| `create_message_event(text, user_id=..., group_id=None, ...)` | 消息事件；`group_id` 为空即私聊 |
| `create_command_event("roll 3", prefix="/")` | 命令消息（自动加前缀，已带前缀不重复） |
| `create_notice_event(type, ...)` | 通知事件（如 `friend_add`） |
| `create_request_event(type, ...)` | 请求事件（如好友申请） |
| `create_meta_event("connect", ...)` | meta 事件（connect 可让 Bot 上线） |

所有事件使用 uuid 唯一 `id`，天然避开框架的事件去重。

注意：合成事件**不含平台原始报文**（`event.get_raw()` 返回空 dict）。判断群聊 /
私聊等场景请用 `event.is_group_message()` / `event.get_detail_type()` /
`event.get_group_id()` 等访问器，不要读 raw。

## TestBot API

### 分发

```python
trace = await bot.dispatch(event)          # 分发并等待处理器落地，返回决策链
await bot.dispatch(event, drain=False)     # 交互首消息：不等待（wait_reply 处理器长驻）
await bot.send_message("你好")             # 消息分发快捷方式
await bot.reply_as("18", user_id="u1")     # 模拟 wait_reply 用户回复（自动等 waiter 就绪）
```

`dispatch()` 在 emit 后 gather 全部在途处理器 Task，返回即处理完成——**测试里不需要 sleep**。

### 出站断言

```python
bot.replies                # 全部出站（SentMessage 列表）
bot.last_reply.text        # 最近一条回复的文本
bot.replies_to("123")      # 按目标过滤
bot.clear_replies()        # 阶段间隔离断言
bot.assert_replied()                       # 存在出站
bot.assert_replied(contains="签到", to="123")
bot.assert_not_replied()                   # 无任何出站
bot.assert_reply_contains("签到成功")       # 存在包含指定文本的出站
await bot.wait_for_reply(timeout=2)        # 等待异步回复出现
```

`SentMessage` 字段：`text`（首个 text 段）、`segments`（完整消息段）、
`target_type` / `target_id` / `bot_id`（发送上下文）、`has_modifier("at")` 等。

### 模块加载

```python
await bot.load_module("MyModule")   # 已注册的模块名（需框架 sdk.init() 完成 entry-point 发现）
await bot.load_module(MyModule)     # 或 BaseModule 子类（自动 register + load，推荐）
await bot.unload_module("MyModule")
```

`on_load` 内注册的命令 / 事件处理器随模块归属，卸载时自动清理，可直接断言"卸载后命令失效"。
注意：字符串形式**不做 entry-point 扫描**（TestBot 不初始化框架发现流程）；测试软依赖
模块请直接传类对象（或自行 `module.register` 后传名字）。

### 依赖替换（需 EP>=2.9.0-dev）

```python
with bot.patch_dependency(get_session, fake_session) as mock:
    await bot.dispatch(create_command_event("query"))
    assert mock.called
```

替换的是命令注册表中 `Depends(get_session)` 声明引用的函数，with 退出自动还原。

### 配置覆写

```python
bot = TestBot(prefix="//", config={
    "ErisPulse.event.command.case_sensitive": False,
    "MyModule.api_key": "test-key",     # 模块配置（self.cfg 可读）
})
```

经配置内存层注入，命令前缀等随热更新立即生效。两点注意：

1. **落盘**：覆写会随框架的延迟写盘策略（默认约 5 秒）落到 cwd 的
   `config/config.toml`——被测项目仓库请把 `config/` 加入 `.gitignore`；
2. **与模块运行时写回的冲突（已知限制）**：被测模块以整节写回配置
   （`self.cfg = ...`，如订阅列表）与这里的点分覆写并存时，存在 ConfigManager
   的读写一致性问题——模块整节读取可能看不到覆写值，覆写也可能在落盘时被
   整节写回覆盖（已在 ErisPulse 2.9.0-dev.2 修复，2.8.x 仍受影响）。涉及
   "运行时写回配置"的用例，在 2.8.x 上建议在 fixture 里以整节写回方式重置
   相关配置节。

## 分发决策链（排查"命令为什么没触发"；需 EP>=2.9.0-dev）

`dispatch()` 返回 `DispatchTrace`——本次分发经过的每个判定点的因果链：

```python
trace = await bot.dispatch(create_command_event("dailyx", user_id="123"))

trace.verdict        # executed / rejected / dropped / failed / no_match / passed
trace.explain()      # 逐行因果说明（当前语言）
trace.command        # 命中的命令名（未命中为 None）
trace.steps("cooldown")  # 按阶段过滤判定记录

trace.assert_executed("daily")  # 断言执行（失败时附完整因果链）
trace.assert_rejected()         # 断言被权限类判定拒绝
trace.assert_dropped()          # 断言被静默丢弃（冷却等）
trace.assert_no_match()         # 断言未命中命令
```

判定覆盖：命令文本判定、命令命中（未命中附拼写建议）、作用域、用户 ACL、
主人检查、权限函数、冷却静默丢弃、参数解析、执行结果、中间件否决。

生产环境同样可用框架内置的 `ErisPulse.Core.Event.trace`（`start_dispatch_trace()` /
`format_dispatch_trace()`）采集与渲染决策链。



### CLI 命令参考

# CLI 命令参考

> [!TIP]
> **什么时候需要读这篇**：忘记某个 `epsdk` 命令的参数、想把组件管理写进脚本，或要控制 run / stop / restart 行为时查阅。日常只用 `init` / `install` / `run` 的话，记住一条就够：`epsdk <命令> --help` 随时可查参数说明，不需要通读本文。

`epsdk` 是 ErisPulse 的命令行工具：初始化项目、安装 / 升级模块与适配器、交互式配置组件、运行与停止机器人、诊断环境，都在这一条命令下。

> **提示**：`epsdk`（不带命令）的主帮助按类别分组展示：**项目**（init / create / run）、**组件管理**（install / uninstall / upgrade / list / list-remote / types）、**配置与诊断**（config / doctor / i18n）、**其他**（self-update / version）。

---

## 包管理命令

| 命令 | 别名 | 参数 | 说明 |
|------|------|------|------|
| `install` | `i`, `add` | `[package]... [--upgrade/-U] [--pre] [-e PATH] [--user] [--no-deps] [-t DIR] [--index-url URL] [--extra-index-url URL] [--no-cache-dir] [-r FILE] [-c FILE] [--force-reinstall] [--ignore-installed] [--compile/--no-compile] [--prefix DIR] [--src DIR] [--config-settings SETTINGS] [--no-binary FORMAT] [--only-binary FORMAT] [--prefer-binary] [--build-isolation/--no-build-isolation] [--upgrade-strategy {eager,only-if-needed,to-satisfy-only}] [--break-system-packages] [--no-uv]` | 安装模块/适配器 |
| `uninstall` | `rm`, `remove` | `<package>... [--no-uv]` | 卸载模块/适配器 |
| `upgrade` | `up` | `[package]... [--force/-f] [--pre] [--no-uv]` | 升级指定模块或全部 |
| `self-update` | `su`, `update` | `[version] [--pre] [--force/-f] [--no-uv]` | 更新 SDK 本身 |

## 诊断命令

| 命令 | 别名 | 参数 | 说明 |
|------|------|------|------|
| `doctor` | `diag` | `[--verbose] [--fix]` | 诊断环境并输出健康报告；`--fix` 尝试自动修复 |

### install

安装 ErisPulse 模块或适配器包。若不指定包名则进入交互式安装界面。

**别名：** `i`, `add`

> **uv 项目联动**（2.11.1+）：在 uv 管理的项目内（存在 `uv.lock` 或 `[tool.uv]`），
> `install` / `upgrade` / `uninstall` 自动改走 `uv add` / `uv remove`——依赖同步写入
> `pyproject.toml` 与 `uv.lock`，`uv sync` 不再清掉 epsdk 装的组件；失败自动回退
> uv pip / pip 通道。`--user` 等 uv 不支持的参数直接走 pip。目标环境解析顺序：
> `ERISPULSE_PYTHON` → `UV_PROJECT_ENVIRONMENT` → 项目 `.venv` → `UV_PYTHON` →
> `VIRTUAL_ENV` → 当前解释器（`epsdk doctor` 可查看完整决策链）。

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `[package]...` | | 要安装的包名称，可指定多个 |
| `--upgrade` | `-U` | 安装时升级到最新版本 |
| `--pre` | | 允许安装预发布版本 |
| `--editable` | `-e` | 以可编辑模式安装（需指定路径） |
| `--user` | | 安装到用户 site-packages 目录 |
| `--no-deps` | | 不安装依赖 |
| `--target` | `-t` | 安装到指定目录 |
| `--index-url` | | 指定 PyPI 镜像源地址 |
| `--extra-index-url` | | 额外 PyPI 镜像源地址（可多次指定） |
| `--no-cache-dir` | | 禁用缓存 |
| `--requirement` | `-r` | 从 requirements 文件安装 |
| `--constraint` | `-c` | 从约束文件安装 |
| `--force-reinstall` | | 强制重新安装 |
| `--ignore-installed` | | 忽略已安装的包 |
| `--compile` | | 安装后编译 .pyc 文件 |
| `--no-compile` | | 安装后不编译 .pyc 文件 |
| `--prefix` | | 安装到指定前缀目录 |
| `--src` | | 可编辑安装时使用的源码目录 |
| `--config-settings` | | 传递给构建后端的配置（可多次指定） |
| `--no-binary` | | 限制不使用二进制包（格式如 `:all:`） |
| `--only-binary` | | 限制仅使用二进制包（格式如 `:all:`） |
| `--prefer-binary` | | 优先选择二进制包 |
| `--build-isolation` | | 启用构建隔离 |
| `--no-build-isolation` | | 禁用构建隔离 |
| `--upgrade-strategy` | | 升级策略：`eager`、`only-if-needed`、`to-satisfy-only` |
| `--break-system-packages` | | 允许修改系统包管理器管理的 Python 包 |
| `--no-uv` | | 使用 pip 代替 uv |

**示例：**

```bash
# 安装单个模块
epsdk install Weather

# 安装多个模块
epsdk install Yunhu Weather

# 从镜像源安装并升级
epsdk install Weather -U --index-url https://pypi.tuna.tsinghua.edu.cn/simple

# 可编辑模式安装（开发模式）
epsdk install -e ./my-adapter
```

### uninstall

卸载已安装的 ErisPulse 模块或适配器包。若不指定包名则进入交互式卸载界面。

**别名：** `rm`, `remove`

**参数：**

| 参数 | 说明 |
|------|------|
| `<package>...` | 要卸载的包名称，可指定多个 |
| `--no-uv` | 使用 pip 代替 uv |

**示例：**

```bash
# 卸载单个模块
epsdk uninstall Weather

# 卸载多个模块
epsdk uninstall Yunhu Weather
```

### upgrade

升级已安装的 ErisPulse 组件。不指定包名则交互式升级全部。

**别名：** `up`

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `[package]...` | | 要升级的包名称，可指定多个 |
| `--force` | `-f` | 强制升级，跳过确认 |
| `--pre` | | 允许升级到预发布版本 |
| `--no-uv` | | 使用 pip 代替 uv |

**示例：**

```bash
# 升级所有包
epsdk upgrade

# 升级指定包
epsdk upgrade Weather

# 强制升级（跳过确认）
epsdk upgrade -f
```

### self-update

更新 ErisPulse SDK 本身到最新版本。

**别名：** `su`, `update`

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `[version]` | | 指定要更新的目标版本号 |
| `--pre` | | 允许更新到预发布版本 |
| `--force` | `-f` | 强制更新，跳过确认 |
| `--no-uv` | | 使用 pip 代替 uv |

**示例：**

```bash
# 更新到最新稳定版
epsdk self-update

# 更新到指定版本
epsdk self-update 1.2.3

# 允许预发布版本
epsdk self-update --pre

# 强制更新
epsdk self-update -f
```

> [!NOTE]
> 通过 `uv tool install ErisPulse` 安装时，本命令自动改走 `uv tool upgrade ErisPulse`（指定版本时为 `uv tool install ErisPulse==<版本> --force`），直接 pip 升级工具环境会被 uv 的清单还原抹掉。
> Windows 下更新在新控制台窗口中进行：当前 CLI 需先退出以解除工具环境文件占用，窗口提示完成后重新打开终端即可。

---

## 信息查询命令

| 命令 | 别名 | 参数 | 说明 |
|------|------|------|------|
| `list` | `l`, `ls` | `[--type/-t {modules,adapters,all}] [--outdated/-o]` | 列出已安装的组件 |
| `list-remote` | `lsr` | `[--type/-t {modules,adapters,all}] [--refresh/-r]` | 列出远程可用的组件 |
| `version` | `ver` | | 显示 SDK 与 Python 版本信息（与 `-V` 等效） |

### list

列出已安装的 ErisPulse 模块和适配器。

**别名：** `l`, `ls`

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `--type` | `-t` | 指定类型：`modules`、`adapters`、`all`（默认） |
| `--outdated` | `-o` | 仅显示可升级的包 |

**示例：**

```bash
# 列出所有已安装的组件
epsdk list

# 只列出模块
epsdk list -t modules

# 只列出适配器
epsdk list -t adapters

# 只显示可升级的包
epsdk list -o
```

### list-remote

列出远程仓库中可用的 ErisPulse 模块和适配器。

**别名：** `lsr`

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `--type` | `-t` | 指定类型：`modules`、`adapters`、`all`（默认） |
| `--refresh` | `-r` | 强制刷新远端包列表缓存 |

**示例：**

```bash
# 列出所有远程可用组件
epsdk list-remote

# 只列出远程模块
epsdk list-remote -t modules

# 强制刷新缓存后列出
epsdk list-remote -r
```

---

## 配置命令

| 命令 | 别名 | 参数 | 说明 |
|------|------|------|------|
| `config` | `cfg`, `conf` | `[name] [--list/-l] [--json]` | 交互式配置适配器/模块的声明式配置项 |

### config

交互式填写适配器/模块的声明式配置项。向导由适配器/模块声明的配置类（`ConfigClass` / `AccountConfigClass`）驱动，自动生成表单并校验，无需手写 config.toml。

适配器额外支持多账户（bot 账户）管理：添加/编辑/删除账户，以及启用/禁用开关。

**别名：** `cfg`, `conf`

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `[name]` | | 目标名称（适配器平台名或模块名），留空进入交互选择 |
| `--list` | `-l` | 仅列出所有目标的配置状态，不进入向导 |
| `--json` | | 以 JSON 输出全部目标及其配置状态（供 CI / 脚本消费），不进入向导 |

**示例：**

```bash
# 查看所有适配器/模块的配置状态
epsdk config --list

# 以 JSON 输出配置状态（CI / 脚本消费）
epsdk config --json

# 交互选择目标进行配置
epsdk config

# 直接配置指定适配器
epsdk config yunhu

# 直接配置指定模块
epsdk config MyModule
```

**说明：**

- 配置状态分为四档：`已就绪`（校验通过）、`待完善`（必填项缺失或校验失败）、`未配置`（从未生成）、`无配置`（目标未声明配置类）
- 字段值带来源标注：已有配置显示 `（当前:值）`，未配置时显示 schema 默认值 `（默认:值）`；直接回车即保留该值
- 密钥类字段（声明 `secret`）输入时不回显，回车保留已设置的值
- 交互选择模式下，单个向导结束后会回到选择菜单（状态已刷新），可连续配置多个目标，留空退出
- 全局表单校验失败且放弃重新填写时，本次向导中止且不写入任何配置（避免产生"已启用但配置不完整"的半成品状态）
- 保存后立即写入 `config/config.toml`，Dashboard 与运行中的 SDK 均可见；运行中的适配器如需应用新账户配置，重启进程即可
- `epsdk install`（交互式安装）与 `epsdk init` 安装适配器成功后，若检测到配置声明会自动引导进入本向导；命令行直接指定包名安装时仅打印配置提示

---

## 运行控制命令

> [!TIP]
> `epsdk run` 会自动检测并使用项目目录下的 `.venv` 虚拟环境运行机器人
> （也可通过 `ERISPULSE_PYTHON` 环境变量显式指定解释器）。`epsdk install` /
> `uninstall` / `upgrade` / `list` 同样作用于项目虚拟环境。

| 命令 | 别名 | 参数 | 说明 |
|------|------|------|------|
| `run` | `r` | `[script] [--reload] [--strict/--no-strict]` | 运行指定脚本或 SDK |
| `stop` | — | `[--force] [--pid PID]` | 停止正在运行的实例（由 `epsdk run` 启动） |
| `restart` | — | `[--force] [--pid PID]` | 重启正在运行的实例（停止后按原参数重新启动） |

### run

运行 ErisPulse 项目脚本或直接启动 SDK。支持热重载模式。

**别名：** `r`

**参数：**

| 参数 | 说明 |
|------|------|
| `[script]` | 要运行的脚本文件，不指定则运行 SDK |
| `--reload` | 启用热重载模式：监控文件变化自动触发组件级代码热重载（无需整进程重启）；默认忽略 `.venv`/`.git` 等目录（可经 `ErisPulse.framework.watch_ignore_dirs` 配置），插件目录交给插件热重载 watcher 精确处理 |
| `--strict` / `--no-strict` | 临时开启 / 关闭严格模式（仅本次生效，不写入配置）；缺省跟随 `ErisPulse.framework.strict_mode` |

**示例：**

```bash
# 直接运行 SDK
epsdk run

# 运行指定脚本文件
epsdk run main.py

# 热重载模式运行（文件变更自动触发代码级热重载）
epsdk run main.py --reload

# SDK 热重载模式
epsdk run --reload

# 临时严格模式：启动前自检失败即退出，框架严格级别本次提升为至少 1
epsdk run main.py --strict

# 临时宽松模式（配置里开了 strict_mode 但本次想先跑起来）
epsdk run main.py --no-strict
```

**启动前自检：** `run` 启动前会快速检查 `config/config.toml` 可解析性与已安装组件的必填配置完整性，严格性默认跟随 `ErisPulse.framework.strict_mode`（非 0 时检查失败即退出，0 时仅警告继续）。配置文件缺失视为正常首次启动，仅提示不判失败。`--strict` 临时开启：预检失败即退出，同时框架严格级别本次提升为至少 1（跳过不合规组件，经 `ERISPULSE_FRAMEWORK_STRICT_MODE` 环境变量传导到运行进程，不写入配置文件）；`--no-strict` 反之临时压到宽松。自检自身异常时自动跳过，不含网络探测，不会阻塞启动。

> **`--reload` 的监督结构**（2.11.1 起）：`epsdk run --reload` 以「监督进程 + 重载 worker 子进程」运行。保存 `.py` 文件触发的热重载全部在 worker 内完成（互斥串行、风暴合并）；模块侧语法错误会被整体预检拒绝，旧实例继续服务。`sdk.hard_restart()` 时 worker 以退出码 42 退出，监督进程展示原因后自动重拉全新 worker——升级框架本体后新代码即刻生效。

### stop

停止正在运行的 ErisPulse 实例（由 `epsdk run` 启动、并在同一项目目录下执行）。
`run` 启动时会把监督进程 PID、当前框架子进程 PID 与原始启动命令写入
`.erispulse/runtime.json`，`stop` 据此定位实例。

**停止顺序：** POSIX 下先向监督进程发 SIGINT（与 Ctrl+C 同款优雅收尾路径——
finally 链自动终止框架子进程），超时逐级升级 SIGTERM / SIGKILL；Windows 无
进程信号语义，先终止框架子进程再终止监督进程（避免监督者把强杀误判为崩溃
重新拉起）。

**参数：**

| 参数 | 说明 |
|------|------|
| `--force` | 跳过优雅停止，直接强制终止 |
| `--pid PID` | 直接指定目标进程 PID（覆盖运行状态文件，用于非标启动方式） |

**示例：**

```bash
# 停止当前项目的运行实例
epsdk stop

# 强制终止
epsdk stop --force
```

### restart

重启正在运行的 ErisPulse 实例：按 `stop` 的语义停止后，以状态文件中记录的
**原始启动命令**重新启动（前台接管当前终端，新实例会写入新的运行状态文件）。

**容器内实例（PID 1）**：状态文件记录的实例为容器主进程（`pid == 1`，如官方
镜像 `CMD ["epsdk", "run"]`）时，终止重拉不可用——PID 1 退出即容器退出。此时
改为向框架进程发送 `SIGUSR1`，触发**进程内热重启**（`sdk.restart()`）：
模块与适配器代码级热重载，`ep i` 新装的适配器即刻生效，容器保持在线。整进程重启
（框架自身更新、结构性配置变更）请重启容器（`docker restart <容器>`）。详见
[部署 → 容器内重启](deployment.md#容器内重启pid-1-实例)。

**参数：** 同 `stop`（`--force` / `--pid PID`）。

**示例：**

```bash
# 优雅重启（pip 升级适配器/模块后让代码生效；运行中模块也可用
# sdk.reload_module / sdk.adapter.reload 代码级热重载，无需重启）
epsdk restart
```

> [!NOTE]
> `python main.py` 等绕过 `epsdk run` 的启动方式不会写运行状态文件——此类
> 进程请用系统工具管理，或用 `epsdk stop --pid <PID>` 指定 PID。

---

## 项目管理命令

| 命令 | 别名 | 参数 | 说明 |
|------|------|------|------|
| `init` | — | `[path] [--project-name/-n <name>] [--path <dir>] [--adapter/-a <name>] [--quick/-q] [--force/-f] [--here] [--no-uv] [--no-venv]` | 初始化 ErisPulse 项目 |
| `create` | — | `{module,adapter,cli,driver,pack} [--name/-n <name>] [--description/-d <desc>] [--author/-a <name>] [--email/-e <mail>] [--homepage <url>] [--output/-o <dir>] [--force/-f] [--local] [--driver-category <storage\|client\|server>]` | 创建模块/适配器/CLI 扩展/驱动脚手架；`pack` 将本地插件转换为可发布项目 |

### init

初始化一个新的 ErisPulse 项目。支持交互式与快速模式，2.8.4 起生成 `pyproject.toml`（依赖清单）、可选创建项目 `.venv` 虚拟环境并安装框架与适配器，并支持**指定任意目录**。

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `[path]` | | 目标路径（可包含父目录，如 `../apps/mybot`；纯名称等价 `--project-name`） |
| `--project-name` | `-n` | 项目名称 |
| `--path` | | 项目父目录（与 `-n` 组合指定创建位置） |
| `--adapter` | `-a` | 预选要安装的适配器（可重复传参或逗号分隔），传入时跳过适配器问询与选择 |
| `--quick` | `-q` | 快速模式，跳过交互式向导（默认创建 `.venv` 并安装依赖） |
| `--force` | `-f` | 强制覆盖现有配置文件 |
| `--here` | | 在当前目录初始化，不创建子目录 |
| `--no-uv` | | 使用 pip 代替 uv |
| `--no-venv` | | 跳过虚拟环境创建与依赖安装 |

**示例：**

```bash
# 交互式初始化
epsdk init

# 快速初始化（当前目录下创建 my_bot/，含 pyproject.toml + .venv）
epsdk init -q -n my_bot

# 快速初始化并预装适配器（免交互，脚本 / CI 场景）
epsdk init -q -n my_bot --adapter yunhu,telegram

# 指定任意目录初始化（../apps/mybot）
epsdk init ../apps/mybot

# 组合父目录与项目名
epsdk init -n my_bot --path ../apps

# 强制覆盖已有配置
epsdk init -f

# 在当前目录初始化
epsdk init --here -n my_bot

# 只生成项目结构，不创建虚拟环境
epsdk init --no-venv -n my_bot
```

init 产物：`main.py`、`pyproject.toml`（依赖清单）、`config/config.toml` + `config.full.example`、`config/ssl/`、`logs/`、`.gitignore`、`README.md`；选择创建虚拟环境时额外生成 `.venv` 并将 `erispulse` 与所选适配器安装其中。

> [!NOTE]
> `.gitignore` 为分组式模板：Python 字节码与构建产物、虚拟环境与 `.env`、工具缓存、编辑器与系统文件，并**整体排除 `config/` 与 `logs/` 运行时目录**——`config.toml` 含适配器令牌等敏感信息，不建议入库；共享配置骨架请使用 `config.full.example`。

> [!WARNING]
> **不要使用 `uv run epsdk run` 运行机器人**。`uv run` 在无 `pyproject.toml` 的目录执行时创建**一次性隔离环境**——在其中通过 `epsdk install` 安装的适配器不会持久化。请在项目目录内使用 `epsdk run`（自动使用项目 `.venv`），或先激活虚拟环境再运行。

### create

创建 ErisPulse 模块、适配器、CLI 扩展或驱动的脚手架项目；`pack` 子命令将本地插件（`plugins/` 目录）转换为可发布的标准项目。`driver` 需二级选择驱动类目：`storage` 生成存储驱动骨架，`client` / `server` 规划中（提示暂未开放，不生成项目）。

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `{module,adapter,cli,driver,pack}` | | 要创建的类型：`module` / `adapter` / `cli`（CLI 扩展命令）/ `driver`（驱动）/ `pack`（插件转项目）|
| `--name` | `-n` | 项目名称（PascalCase） |
| `--description` | `-d` | 项目描述 |
| `--author` | `-a` | 作者名称 |
| `--email` | `-e` | 作者邮箱 |
| `--homepage` | | 项目主页 URL |
| `--output` | `-o` | 输出目录（默认当前目录） |
| `--force` | `-f` | 强制覆盖已存在的目录 |
| `--local` | | 创建本地插件（`module` / `adapter` 可用）：生成 `plugins/<name>/` 包结构，免打包安装 |
| `--driver-category` | | 驱动类目（`driver` 可用）：`storage`（可用）/ `client` / `server`（规划中）；缺省时交互选择 |

**示例：**

```bash
# 交互式创建（引导选择类型和填写信息）
epsdk create

# 直接创建 Module 项目
epsdk create module -n MyModule

# 创建本地插件（放入项目 plugins/ 目录，启动时自动发现）
epsdk create module -n MyModule --local

# 创建本地适配器插件（同上，免打包开发）
epsdk create adapter -n MyAdapter --local

# 直接创建 Adapter 项目
epsdk create adapter -n MyAdapter

# 创建 CLI 扩展项目（Command 子类 + erispulse.cli.commands 入口点 + 离线测试）
epsdk create cli -n MyCommand

# 创建存储驱动项目（四件套 + register + erispulse.driver.storage 入口点 + 离线测试）
epsdk create driver -n MyStorage --driver-category storage

# 将本地插件转换为可发布项目（交互选择插件 → 补全元信息 → 生成标准项目）
epsdk create pack

# 完整参数
epsdk create module -n MyModule -d "模块描述" -a "作者" -e "mail@example.com"

# 指定输出目录
epsdk create module -n MyModule -o ./projects

# 强制覆盖已有目录
epsdk create module -n MyModule -f
```

---

## 语言命令

| 命令 | 别名 | 参数 | 说明 |
|------|------|------|------|
| `i18n` | `language`, `lang` | `[lang] [--list/-l]` | 查看或切换 CLI 显示语言 |

### i18n

查看当前 CLI 语言、列出支持的语言、切换显示语言。若不指定参数则进入交互式选择界面。

**别名：** `language`, `lang`

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `[lang]` | | 要切换的语言代码（如 `zh-CN`、`en`、`ja`、`ru`） |
| `--list` | `-l` | 列出所有支持的语言 |

**示例：**

```bash
# 交互式选择语言
epsdk i18n

# 切换到英文
epsdk i18n en

# 切换到日文
epsdk i18n ja

# 列出所有支持的语言
epsdk i18n --list
```

---

## 类型存根命令

| 命令 | 别名 | 参数 | 说明 |
|------|------|------|------|
| `types` | `t`, `stub` | `[--output/-o <path>] [--force] [--adapters-only] [--modules-only]` | 生成类型存根文件以启用 IDE 补全 |

### types

扫描已安装的 ErisPulse 模块和适配器，为它们生成 `.pyi` 类型存根文件，从而在 IDE 中获得准确的代码补全与类型检查支持。

**别名：** `t`, `stub`

**参数：**

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `--output` | `-o` | 输出路径（默认当前目录下的 `ep-stubs/`） |
| `--force` | | 强制覆盖已存在的存根文件 |
| `--adapters-only` | | 仅生成适配器的类型存根 |
| `--modules-only` | | 仅生成模块的类型存根 |

> **注意：** `--adapters-only` 与 `--modules-only` 互斥，同时指定时后者生效。

**示例：**

```bash
# 为所有已安装的模块和适配器生成类型存根
epsdk types

# 仅生成适配器存根
epsdk types --adapters-only

# 输出到指定目录
epsdk types -o ./typings

# 强制覆盖已有文件
epsdk types --force
```

---

## 全局参数

以下参数适用于所有命令：

| 参数 | 短参数 | 说明 |
|------|--------|------|
| `--help` | `-h` | 显示帮助信息 |
| `--version` | `-V` | 显示版本信息 |
| `--verbose` | `-v` | 显示详细输出（可叠加 `-vv`/`-vvv`） |
| `--no-color` | | 禁用彩色输出（适合 CI / 日志采集） |
| `--no-banner` | | 跳过启动 Banner（脚本化调用 / CI 场景；非交互终端与 `ERISPULSE_NO_BANNER=1` 下自动静默） |
| `--yes` | `-y` | 自动确认所有交互提示（非交互式运行） |

---

## 环境诊断

### doctor

> [!NOTE]
> 本命令需要 ErisPulse **2.7.0+**。

诊断当前 CLI 运行环境，输出健康报告。用于排查"为什么装不上 / 连不上"类问题。

| 参数 | 说明 |
|------|------|
| `--verbose` | 显示详细诊断信息 |
| `--fix` | 诊断后尝试自动修复可修复的问题 |

**检查项**：
- **Python**：解释器版本与路径
- **安装后端**：使用 `uv` 还是 `pip`
- **目标解释器**：包实际安装到的目标 Python 环境
- **配置文件**：`config/config.toml` 是否存在
- **组件配置**：已安装组件的声明式配置完整性（"装好了跑不起来"多因必填项缺失）
- **配置污染**（2.11.1+）：扫描历史升级遗留的残留键（旧版运行时绑定的影子状态键、游离配置节），检出即提示
- **PyPI 连通性**：能否访问 PyPI（并显示发现的组件数）
- **系统代理**：是否检测到代理

**自动修复（`--fix`）**：
- `config.toml` 缺失 → 按当前语言生成初始配置文件（与 `init` 建项同源）
- 组件配置"待完善" → 逐个拉起交互式配置向导补全必填项（非交互环境提示改用 `epsdk config <名称>`）
- 配置污染残留键 → 列明来源并经确认后删除（tomlclass 无损路径，注释与顺序保真）
- Python 版本过低、PyPI 无法访问等需人工介入的问题 → 仅输出行动建议

```bash
# 运行环境诊断
epsdk doctor

# 使用别名
epsdk diag

# 诊断并尝试自动修复
epsdk doctor --fix
```

---

## 交互式安装

运行 `epsdk install` 不指定包名时进入交互式安装：

```bash
epsdk install
```

交互界面提供：
1. 适配器选择
2. 模块选择
3. 自定义安装

## 常见用法

### 安装模块

```bash
# 安装单个模块
epsdk install Weather

# 安装多个模块
epsdk install Yunhu Weather

# 升级模块
epsdk install Weather -U
```

### 列出组件

```bash
# 列出所有组件
epsdk list

# 只列出适配器
epsdk list -t adapters

# 只列出可升级的组件
epsdk list -o

# 查看远程可用组件
epsdk list-remote
```

### 卸载组件

```bash
# 卸载单个组件
epsdk uninstall Weather

# 卸载多个组件
epsdk uninstall Yunhu Weather
```

### 配置组件

```bash
# 查看配置状态
epsdk config --list

# 交互选择目标配置
epsdk config

# 配置指定适配器
epsdk config yunhu
```

### 升级组件

```bash
# 升级所有组件
epsdk upgrade

# 升级指定组件
epsdk upgrade Weather

# 强制升级
epsdk upgrade -f
```

### 运行项目

```bash
# 普通运行
epsdk run main.py

# 热重载模式
epsdk run main.py --reload
```

### 切换语言

```bash
# 交互式选择语言
epsdk i18n

# 直接切换到英文
epsdk i18n en

# 列出支持的语言
epsdk i18n --list
```

### 生成类型存根

```bash
# 生成所有类型存根
epsdk types

# 仅生成模块类型存根
epsdk types --modules-only
```

### 初始化项目

```bash
# 交互式初始化
epsdk init

# 快速初始化
epsdk init -q -n my_bot
```

### 创建脚手架

```bash
# 交互式创建（引导选择类型和填写信息）
epsdk create

# 直接创建 Module 项目
epsdk create module -n MyModule

# 直接创建 Adapter 项目
epsdk create adapter -n MyAdapter

# 创建 CLI 扩展 / 存储驱动项目
epsdk create cli -n MyCommand
epsdk create driver -n MyStorage --driver-category storage

# 完整参数
epsdk create module -n MyModule -d "模块描述" -a "作者" -e "mail@example.com"

# 强制覆盖已有目录
epsdk create module -n MyModule -f
```



======
API 参考
======


### 核心模块 API

# 核心模块 API

> [!TIP]
> **什么时候需要读这篇**：当你需要用存储、配置、日志、模块管理、路由、HTTP 客户端等核心能力，记不清具体方法签名时快速查阅本文。不需要则跳过。

本文档提供 ErisPulse 核心模块的 API 快速参考，包含方法签名和简要说明。详细用法和示例请点击各模块的"完整文档"链接。

## Storage 模块

基于可配置后端（SQLite/MySQL/PostgreSQL）的键值存储系统，支持通用 SQL 链式查询，后端通过配置一键切换，详见 [存储后端](../advanced/storage-backends.md)。

### 基本操作

```python
from ErisPulse import sdk

await sdk.storage.aset("key", "value")
value = await sdk.storage.aget("key", default_value)
keys = sdk.storage.keys()
sdk.storage.delete("key")
```

### 批量操作

```python
await sdk.storage.aset_multi({"key1": "val1", "key2": "val2"})
values = sdk.storage.get_multi(["key1", "key2"])
sdk.storage.delete_multi(["key1", "key2"])
```

### 事务操作

```python
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", "value2")
```

### 属性访问

```python
sdk.storage.my_key          # 等价于 await sdk.storage.aget("my_key")
sdk.storage.my_key = "val"  # 等价于 await sdk.storage.aset("my_key", "val")
```

### SQL 链式查询

Storage 模块提供链式调用风格的通用 SQL 查询构建器，支持自定义表的 CRUD 操作。

```python
sdk.storage.CreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
})

sdk.storage.Table("users").Insert({"name": "Alice"}).Execute()
rows = sdk.storage.Table("users").Select("name").Where("id > ?", 0).Execute()
```

> 完整的链式查询 API（Select/Insert/Update/Delete/Where/OrderBy/Limit、AlterTable、事务等）请参考 [SQL 查询构建器](../advanced/sql-builder.md)。

### 存储后端抽象

`StorageManager` 继承自 `BaseStorage` 抽象基类，支持扩展其他存储介质（Redis、MySQL 等）。

```python
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder
```

### 异步接口

Storage 和 Config 模块均提供异步方法（前缀 `a`）：**异步为原生主接口，同步方法为兼容层**（内部桥接到后台事件循环执行）。现有同步代码无需修改；新代码在异步处理器中请优先使用异步方法。

```python
# 异步存储
value = await sdk.storage.aget("key")
await sdk.storage.aset("key", "value")
await sdk.storage.adelete("key")
keys = await sdk.storage.aget_all_keys()
await sdk.storage.aclear()

# 异步批量操作
values = await sdk.storage.aget_multi(["k1", "k2"])
await sdk.storage.aset_multi({"k1": "v1", "k2": "v2"})
await sdk.storage.adelete_multi(["k1", "k2"])

# 异步配置
value = await sdk.config.agetConfig("MyModule.key")
await sdk.config.asetConfig("MyModule.key", "value")
await sdk.config.aforce_save()
await sdk.config.areload()
```

## Config 模块

TOML 格式的配置文件管理，支持点号分隔的键路径。

### API 概览

| 方法 | 说明 |
|------|------|
| `getConfig(key, default)` | 读取配置，支持点号路径如 `"MyModule.subkey"` |
| `getAllConfig()` | 全量配置快照（深拷贝，含未落盘的待写值视图） |
| `setConfig(key, value, immediate=False)` | 写入配置。`immediate=True` 时立即保存到文件 |
| `delConfig(key, immediate=False)` | 删除配置键（区别于置空），从文件中移除；触发 `config.set` 事件（`new_value=None`） |
| `force_save()` | 强制将内存中的配置写入文件 |
| `reload()` | 从文件重新加载配置 |
| `agetConfig(key, default)` | 异步读取配置 |
| `agetAllConfig()` | 异步获取全量配置快照 |
| `asetConfig(key, value, immediate)` | 异步写入配置 |
| `adelConfig(key, immediate)` | 异步删除配置键（行为同 `delConfig`） |
| `aforce_save()` | 异步强制保存 |
| `areload()` | 异步重新加载 |

### 示例

```python
config = sdk.config.getConfig("MyModule", {})
value = sdk.config.getConfig("MyModule.timeout", 30)

snapshot = sdk.config.getAllConfig()          # 全量快照（深拷贝）
sdk.config.delConfig("MyModule.deprecated")  # 删除键（延迟写入）

sdk.config.setConfig("MyModule", {"key": "value"})
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)

# 异步接口（异步处理器中优先使用）
snapshot = await sdk.config.agetAllConfig()
await sdk.config.adelConfig("MyModule.deprecated")  # 异步删除键
```

> `setConfig` 默认采用延迟写入（每 5 秒批量保存），设置 `immediate=True` 可立即持久化到配置文件。配置变更会触发 `config.set` 生命周期事件。
> `delete` 同样支持延迟写入与 `config.set` 事件（`new_value=None`），现有 `on_config_update` 监听方零改动即可感知删除。

## Logger 模块

模块化日志系统，基于 Rich 输出，支持子日志器和模块级别控制。

### 基本用法

```python
sdk.logger.debug("调试信息")
sdk.logger.info("运行信息")
sdk.logger.warning("警告信息")
sdk.logger.error("错误信息")
sdk.logger.critical("致命错误")
```

### 子日志器

```python
child_logger = sdk.logger.get_child("MyModule")
child_logger.info("子模块日志")

child_logger.get_child("utils")  # 支持嵌套
```

### 日志级别控制

```python
sdk.logger.set_level("DEBUG")                          # 全局级别
sdk.logger.set_module_level("MyModule", "DEBUG")       # 模块级别

# 支持的级别（从低到高）：
# TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL
# TRACE 为最低级别，输出框架内部详细调试信息（事件分发、路由注册等）
sdk.logger.set_level("TRACE")                          # 开启全部日志
```

### 日志订阅（推模式）

供 Dashboard 等模块实时接收结构化日志，支持等级筛选和历史补发。

> **显式订阅低级别日志**：订阅器的 `min_level` 可低于全局日志级别。此时低级别日志**仅推送给匹配的订阅器**，不会输出到控制台，也不会写入内存，从而避免污染主日志流。
>
> ```python
> # 全局为 INFO，仍可单独订阅 DEBUG 日志
> @sdk.logger.handler("debug-tracer", min_level="DEBUG")
> def on_debug(log_data: dict): ...
> ```

```python
# 装饰器方式
@sdk.logger.handler("my-handler", min_level="INFO")
def on_log(log_data: dict):
    # log_data = {
    #     "timestamp": "2026-06-29T22:00:00.123456",
    #     "level": "WARNING", "level_num": 30,
    #     "module": "ErisPulse.Core.adapter",
    #     "message": "严格模式：...",
    # }
    pass

# 直接调用方式
sdk.logger.handler("my-handler", min_level="INFO")(on_log)
sdk.logger.remove_handler("my-handler")
```

| 方法 | 说明 |
|------|------|
| `handler(id, *, min_level)(func)` | 装饰器/直接调用两用。`id` 为空时取函数名。`min_level` 可低于全局级别（低级别日志仅推送订阅器，不进控制台/内存）。注册时自动补发历史日志 |
| `remove_handler(id)` | 移除订阅器 |

### 输出控制

```python
sdk.logger.set_output_file("app.log")
sdk.logger.save_logs("log.txt")
sdk.logger.get_logs("MyModule")
sdk.logger.set_memory_limit(1000)
```

## Adapter 模块

适配器管理器，管理多平台适配器的注册、启动和关闭。

### API 概览

| 方法 | 说明 |
|------|------|
| `get(platform)` | 获取适配器实例 |
| `exists(platform)` | 检查适配器是否已注册 |
| `enable(platform)` / `disable(platform)` | 启用/禁用适配器 |
| `is_enabled(platform)` | 检查是否启用 |
| `startup(platforms)` / `shutdown(platforms)` | 启动/关闭适配器 |
| `is_running(platform)` | 检查适配器是否正在运行 |
| `list_running()` | 列出所有正在运行的适配器 |
| `platforms` | 获取所有平台名称列表 |
| `get_info(platform)` | 适配器注册信息（json-safe：meta + 类名） |
| `get_meta(platform, resolve_i18n=True)` | 适配器介绍元信息（对齐 `module.get_meta`，支持 i18n 解析） |

### 适配器事件

```python
@sdk.adapter.on("message")
async def handle_message(event):
    pass

@sdk.adapter.on("message", platform="yunhu")
async def handle_yunhu_message(event):
    pass
```

### Bot 状态查询

```python
sdk.adapter.get_bot_info("telegram", "123456")
sdk.adapter.list_bots("telegram")
sdk.adapter.is_bot_online("telegram", "123456")
sdk.adapter.get_status_summary()
```

> 完整的适配器管理 API 请参考 [适配器系统 API](adapter-system.md)。

## Module 模块

模块管理器，管理插件的注册、加载和卸载。

### API 概览

| 方法 | 说明 |
|------|------|
| `get(name)` | 获取模块实例或懒加载代理（已注册但未加载时返回代理） |
| `exists(name)` | 检查是否已注册 |
| `is_loaded(name)` | 检查是否已加载 |
| `is_enabled(name)` | 检查是否启用 |
| `enable(name)` / `disable(name)` | 启用/禁用模块 |
| `load(name)` / `unload(name)` | 加载/卸载模块 |
| `call(module, method, *args, timeout=None, **kwargs)` | 跨模块调用目标模块的服务方法（协议化 RPC） |
| `list_registered()` | 列出已注册模块 |
| `list_loaded()` | 列出已加载模块 |
| `get_info(name)` | 获取模块信息 |
| `get_status_summary()` | 获取模块状态摘要 |

### 属性访问

```python
module = sdk.module.get("ModuleName")
module = sdk.module.ModuleName
module = sdk.ModuleName  # 等价快捷方式
```

### 模块间调用（RPC）

```python
# 协议化调用：类型化错误 / 懒模块自动唤醒 / owner 归因 / 超时语义
result = await sdk.module.call("Chat", "get_history", session_id, n=20)
```

与服务方裸属性访问 `sdk.module.Chat.get_history(...)` 的差异：

| | `module.call()` | 裸属性访问 |
|---|---|---|
| 目标未注册/未启用 | 抛 `ModuleNotAvailableError` | 抛 `AttributeError` |
| 懒加载模块 | 自动唤醒 | 异步初始化模块抛 RuntimeError |
| `current_owner` | 归因到目标模块 | 保持调用方 |
| 超时 | 默认 30s，可覆盖 | 无 |
| scope 审计 | `actions.<调用方>.call` | 无 |

### 服务契约（meta.services）

服务方在 `get_meta()` 的 `services` 字段声明对外白名单（与 `commands` 对称），声明后调用面收紧：

```python
class ChatModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(services=["get_history", "translate"])

    async def get_history(self, session_id, n=20): ...
```

- **缺省 = 开发者无感**：未声明 `services` 时任意**公开**方法可被调用（向后兼容），下划线私有方法始终禁止；限制的主控制权在用户侧 scope 配置
- 声明后：仅白名单内方法可调，越界抛 `ServiceNotProvidedError`
- 调用方限制：`scope.set_action("CallerModule", "call", deny="Chat.get_history")`

**服务介绍（description）**：`services` 支持 dict 形态为每个服务声明介绍
（支持纯字符串或 i18n 字典），供服务目录 / AI 调用点描述消费：

```python
return ModuleMeta(
    services=[
        "get_history",                              # 简单形态：介绍自动取方法 docstring 首行
        {"name": "translate", "description": "把文本翻译成指定语言"},
        {"name": "summarize", "description": {"i18n": "Chat.meta.svc.summarize", "default": "摘要对话"}},
    ],
)
```

介绍解析优先级：**显式 description（i18n 解析为当前语言）> 方法 docstring 首行 > 空串**。

### 服务目录（services）

```python
sdk.module.services()
# {'Chat': [{'name': 'get_history', 'signature': '(session_id, n=20)',
#            'description': '获取会话历史'}]}

sdk.module.services("Chat")  # 仅查询指定模块
```

仅列出**显式声明** `meta.services` 的模块；每个服务附方法签名字符串
与介绍文本，为 MCP 化（调用点暴露给 AI）提供数据基础。

> 定向事件投递属于生命周期层：`lifecycle.emit(event, data, to="ModuleName")`，
> 详见 [模块间通信](../advanced/module-communication.md)。

## Lifecycle 模块

事件驱动的生命周期管理器，提供事件提交和监听功能。

### API 概览

| 方法 | 说明 |
|------|------|
| `on(event, priority=0)` | 装饰器注册事件处理器，支持点号匹配和通配符 `*` |
| `register(event, handler, priority=0)` | 函数式注册处理器 |
| `unregister(event, handler=None)` | 移除处理器 |
| `emit(event, data, to=None)` | 异步触发事件；`to` 指定 owner 时定向投递 |
| `emit_sync(event, data, to=None)` | 同步触发事件（异步处理器以 create_task 调度） |
| `submit_event(event_type, msg, data, source, to=None)` | 提交标准格式事件（兼容旧版） |
| `start_timer(id)` / `stop_timer(id)` | 性能计时器 |

### 示例

```python
@sdk.lifecycle.on("module.init")
async def handle_module_init(event_data):
    print(f"模块初始化: {event_data}")

@sdk.lifecycle.on("module")
async def handle_any_module_event(event_data):
    print(f"模块事件: {event_data}")

await sdk.lifecycle.emit("custom.event", {"key": "value"})

# 定向投递：仅分发给 Chat 模块注册的钩子
await sdk.lifecycle.emit("message_received", {"text": "hi"}, to="Chat")
```

> 完整的标准事件列表和详细用法请参考 [生命周期管理](../advanced/lifecycle.md)。

## Router 模块

HTTP/WebSocket 路由管理器，基于 FastAPI + Uvicorn，支持装饰器路由、中间件、分组、限流、CORS。

> 完整的路由 API 文档（装饰器路由、WebSocket、中间件、速率限制、CORS、安全头等）请参考 [路由管理器](../advanced/router.md)。

### 快速参考

```python
# HTTP 路由
@sdk.router.get("MyModule", "/api")
async def handler(request: HttpRequest):
    return {"status": "ok"}

# WebSocket 路由
@sdk.router.ws("MyModule", "/ws")
async def ws_handler(ws: WebSocketConnection):
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")

# 路由分组
group = sdk.router.group("MyModule", prefix="/v1")
@group.get("/users")
async def list_users(request: HttpRequest):
    return {"users": []}
```

## HTTP Client 模块

统一网络客户端，聚合 HTTP 请求、WebSocket 连接、连接池管理、自动重试、请求统计和生命周期事件集成。

> 完整的网络客户端文档（请求方法、响应对象、WebSocket 客户端、异常体系等）请参考 [网络客户端](../advanced/client.md)。

### 快速参考

```python
from ErisPulse.Core import client

# HTTP 请求
resp = await client.get("https://api.example.com/users")
data = await resp.json()

# WebSocket
ws = await client.ws_connect("wss://example.com/ws")
async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

## SDK 调试

### dump_state()

导出框架当前运行状态的快照，用于调试和诊断。

```python
import json
state = sdk.dump_state()
print(json.dumps(state, indent=2, ensure_ascii=False, default=str))
```

返回结构包含以下子系统的状态：

| 字段 | 说明 |
|------|------|
| `sdk` | SDK 初始化状态、Python 版本、运行平台、时间戳 |
| `adapters` | 已注册/已启动的适配器列表、各平台 Bot 在线状态 |
| `modules` | 已注册/已启用/已禁用/懒加载的模块列表 |
| `events` | 各类事件处理器数量（message/notice/request/meta/commands） |
| `router` | 服务器运行状态、HTTP/WebSocket 路由数量 |

> [!NOTE]
> 新增于 ErisPulse **2.5.2+**

## Interaction 交互会话

管理 wait_reply 挂起等待与会话互斥租约（`sdk.interaction`）。

### 常用方法

```python
# 会话定时提醒：5 分钟无回复则提醒，用户回复自动取消
reminder = event.remind(300, "还在吗？")
reminder.cancel()  # 手动取消

# 超时升级：到点必达（不被回复取消）
event.escalate(1800, lambda e: notify_master("30 分钟未处理"))

# 多路等待：先到先得
which, reply = await event.select(
    event.expect(pattern="同意*", user="A"),
    event.expect(pattern="拒绝*", user="B"),
    timeout=60,
)

# 会话级等待：同群任何人的回复均可命中
reply = await event.wait_reply(session=True, prompt="谁能帮忙答一下？")

# 查询会话当前归属（谁正在与该用户交互）
owner = sdk.interaction.get_owner_of(event)

# 声明会话互斥租约（被占用返回 None）
lease = sdk.interaction.acquire(event)
if lease:
    try:
        ...  # 独占交互
    finally:
        lease.release()

# 上下文管理器形式（被占用抛 SessionOccupiedError）
with sdk.interaction.hold(event) as lease:
    ...

# 挂起会话统计
sdk.interaction.counts()  # {'waits': 2, 'leases': 1, 'timers': 3, 'owners': {'Chat': 3}}
```

模块卸载 / 适配器关闭时其挂起的等待与定时器自动取消（等待方立即返回 `None`），
回复命中时自动复查 scope 权限（用户被拉黑 / 模块被解绑则终止等待）。

> [!NOTE]
> 本节能力新增于 ErisPulse **2.8.0+**

## Transcript 会话收件箱

每会话近期消息流的自动记录与查询（`sdk.transcript`），作为 AI 对话、
防复读等上下文记忆类模块的公共底座。

### 常用方法

```python
# 便捷查询（推荐）：当前会话最近 20 条（含用户与机器人，时间升序）
messages = await event.history(20)
for m in messages:
    print(m["role"], ":", m["text"])

# 管理器 API
sdk.transcript.append(event, "user", "文本")
sdk.transcript.get(event, n=20)
sdk.transcript.clear(event)
```

配置（`ErisPulse.transcript`）：`enabled`（默认开启）、`max_per_session`（每会话上限，默认 50）、
`ttl_hours`（全局过期时间，默认 168 小时）。数据存独立 SQLite 表，超限/过期惰性清理。

> [!NOTE]
> 本节能力新增于 ErisPulse **2.8.0+**



### 事件系统 API

# 事件系统 API

> [!TIP]
> **什么时候需要读这篇**：当你需要注册命令、监听消息/通知/请求事件，或使用 `event.reply()` / `wait_reply()` / `confirm()` 等事件交互方法时查阅本文。不需要则跳过。

本文档详细介绍了 ErisPulse 事件系统的 API。

事件系统将平台事件按类型分发到五类处理器：

```mermaid
flowchart LR
    A["平台事件<br/>（OneBot12 标准）"] --> B{"事件类型"}
    B --> C["command<br/>命令处理器"]
    B --> D["message<br/>消息处理器"]
    B --> E["notice<br/>通知处理器"]
    B --> F["request<br/>请求处理器"]
    B --> G["meta<br/>元事件处理器"]
    C & D & E & F & G --> H["Event 包装类<br/>reply / get_text / done 等"]
```

## Command 命令模块

### 注册命令

```python
from ErisPulse.Core.Event import command

# 基本命令
@command("hello", help="发送问候")
async def hello_handler(event):
    await event.reply("你好！")

# 带别名的命令
@command(["help", "h"], aliases=["帮助"], help="显示帮助")
async def help_handler(event):
    pass

# 带权限的命令
def is_admin(event):
    return event.get("user_id") in admin_ids

@command("admin", permission=is_admin, help="管理员命令")
async def admin_handler(event):
    pass

# 隐藏命令
@command("secret", hidden=True, help="秘密命令")
async def secret_handler(event):
    pass

# 命令组
@command("admin.reload", group="admin", help="重新加载模块")
async def reload_handler(event):
    pass

# 子命令（空格分隔的多 token 命令名）
# 匹配采用最长前缀：/admin add x 优先命中 admin add（args 为 ["x"]）；
# 子命令未声明 permission 时继承父链上最近声明权限的祖先命令
@command("admin add", help="添加管理员")
async def admin_add_handler(event):
    pass
```

**命名冲突规则**：命令名优先于别名。注册与既有命令重名的别名时该别名不生效并输出
告警；注册与既有别名重名的命令时命令名优先生效、死别名自动移除——两类冲突均有
WARNING 日志，不会静默劫持。

### 命令信息

所有命令查询 API 均支持可选的**会话上下文**：传 `event=`（Event 或 dict）或
显式 `platform=` / `bot_id=` / `session_id=`（与 event 叠加时显式参数优先），
即按作用域模块维度过滤当前会话不可用模块的命令（详见 advanced/scope.md）；
全部为可选关键字参数，不传时保持原有全量行为。

```python
# 获取命令帮助
help_text = command.help()

# 会话感知帮助：只列出当前会话可用的命令
help_text = command.help(event=event)

# 获取特定命令（返回合并覆盖后的生效参数；会话不可用时返回 None）
cmd_info = command.get_command("admin")
cmd_info = command.get_command("admin", event=event)

# 获取所有命令（会话感知时过滤不可用模块的命令）
all_commands = command.get_commands()
all_commands = command.get_commands(event=event)

# 获取命令组中的所有命令（支持会话感知过滤）
admin_commands = command.get_group_commands("admin")
admin_commands = command.get_group_commands("admin", event=event)

# 获取所有可见命令
visible_commands = command.get_visible_commands()

# 会话感知的可见命令（event 或显式关键字任一即可）
visible_commands = command.get_visible_commands(event=event)
visible_commands = command.get_visible_commands(
    platform=event.get("platform"),
    bot_id=event.get_self_bot_id(),
    session_id=event.get_session_id(),
)
```

### 等待回复

```python
# 等待用户回复
@command("ask", help="询问用户信息")
async def ask_command(event):
    reply = await command.wait_reply(
        event,
        prompt="请输入你的名字:",  # 已在上面发送
        timeout=30.0
    )
    
    if reply:
        name = reply.get_text()
        await event.reply(f"你好，{name}！")

# 带验证的等待回复
def validate_age(event_data):
    try:
        age = int(event_data.get_text())
        return 0 <= age <= 150
    except ValueError:
        return False

@command("age", help="询问用户年龄")
async def age_command(event):
    await event.reply("请输入你的年龄:")
    
    reply = await command.wait_reply(
        event,
        timeout=60,
        validator=validate_age
    )
    
    if reply:
        age = int(reply.get_text())
        await event.reply(f"你的年龄是 {age} 岁")

# 带回调的等待回复
async def handle_confirmation(reply_event):
    text = reply_event.get_text().lower()
    if text in ["是", "yes", "y"]:
        await event.reply("操作已确认！")
    else:
        await event.reply("操作已取消。")

@command("confirm", help="确认操作")
async def confirm_command(event):
    await command.wait_reply(
        event,
        prompt="请输入'是'或'否':",
        callback=handle_confirmation
    )
```

## Message 消息模块

### 消息事件

```python
from ErisPulse.Core.Event import message

# 监听所有消息
@message.on_message()
async def message_handler(event):
    sdk.logger.info(f"收到消息: {event.get_text()}")

# 监听私聊消息
@message.on_private_message()
async def private_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"私聊来自: {user_id}")

# 监听群聊消息
@message.on_group_message()
async def group_handler(event):
    group_id = event.get_group_id()
    sdk.logger.info(f"群聊来自: {group_id}")

# 监听@消息
@message.on_at_message()
async def at_handler(event):
    mentions = event.get_mentions()
    sdk.logger.info(f"被@的用户: {mentions}")
```

### 条件监听

```python
# 使用优先级控制执行顺序
@message.on_message(priority=10)  # 数值越大优先级越高
async def high_priority_handler(event):
    pass

# 在处理器内部实现条件过滤
@message.on_message()
async def filtered_handler(event):
    if "关键词" not in event.get_text():
        return
    # 处理包含关键词的消息
    pass
```

## Notice 通知模块

### 通知事件

```python
from ErisPulse.Core.Event import notice

# 好友添加
@notice.on_friend_add()
async def friend_add_handler(event):
    user_id = event.get_user_id()
    await event.reply("欢迎添加我为好友！")

# 好友删除
@notice.on_friend_remove()
async def friend_remove_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"好友删除: {user_id}")

# 群成员增加
@notice.on_group_increase()
async def member_increase_handler(event):
    user_id = event.get_user_id()
    await event.reply(f"欢迎新成员！")

# 群成员减少
@notice.on_group_decrease()
async def member_decrease_handler(event):
    user_id = event.get_user_id()
    sdk.logger.info(f"群成员离开: {user_id}")
```

## Request 请求模块

### 请求事件

```python
from ErisPulse.Core.Event import request

# 好友请求
@request.on_friend_request()
async def friend_request_handler(event):
    user_id = event.get_user_id()
    comment = event.get_comment()
    sdk.logger.info(f"好友请求: {user_id}, 备注: {comment}")

# 群邀请请求
@request.on_group_request()
async def group_request_handler(event):
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    sdk.logger.info(f"群邀请: {group_id}, 来自: {user_id}")
```

## Meta 元事件模块

### 元事件

```python
from ErisPulse.Core.Event import meta

# 连接事件
@meta.on_connect()
async def connect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"平台 {platform} 连接成功")

# 断开连接事件
@meta.on_disconnect()
async def disconnect_handler(event):
    platform = event.get_platform()
    sdk.logger.info(f"平台 {platform} 断开连接")

# 心跳事件
@meta.on_heartbeat()
async def heartbeat_handler(event):
    sdk.logger.debug("收到心跳")
```

### Bot 状态查询

当适配器发送 meta 事件后，框架会自动追踪 Bot 状态。查询 API 和生命周期事件监听请参考 [适配器系统 API - Bot 状态管理](adapter-system.md#bot-状态管理)。

## Event 包装类

Event 模块的事件处理器接收一个 Event 包装类实例，它继承自 dict 并提供了便捷方法。完整方法清单、参数签名与行为以 [Event 包装类详解](../developer-guide/modules/event-wrapper.md) 为准，本节仅作速览。

### 能力速览

- **事件基础信息**：`get_id()` / `get_time()` / `get_type()` / `get_detail_type()` / `get_platform()`
- **机器人信息**：`get_self_platform()` / `get_self_user_id()` / `get_self_bot_id()` / `get_self_account_id()` / `get_self_info()`
- **会话标识**：`get_target_id()`（统一目标 ID，按 `group_id` → `channel_id` → `guild_id` → `thread_id` → `user_id` 取首个非空值）；`get_session_id()`（格式 `{platform}:{detail_type}:{target_id}`，如 `"telegram:private:12345"`）
- **消息内容与发送者**：`get_message()` / `get_alt_message()` / `get_text()` / `get_user_id()` / `get_sender()` / `get_group_id()` 等
- **消息类型判断**：`is_message()` / `is_private_message()` / `is_group_message()` / `is_at_message()` / `has_mention()` / `get_mentions()`
- **回复**：`reply(content, method=..., at_sender=..., quote=..., at_users=..., reply_to=..., at_all=..., via=...)` / `reply_ob12()`；平台能力查询 `supports()` / `available_methods()`；自由发送链 `send_chain()` 见 [SendDSL 详解](../developer-guide/adapters/send-dsl.md#方式二eventsend_chain)
- **命令信息**：`get_command_name()` / `get_command_args()` / `is_command()` 等
- **交互会话**：`wait_reply()` / `confirm()` / `choose()` / `collect()` / `wait_for()` / `conversation()`
- **工具**：`to_dict()`（过滤内部键）/ `get_raw()` / `get_raw_type()`

> 各方法的完整参数说明与示例见 [Event 包装类详解](../developer-guide/modules/event-wrapper.md)；
> 多轮对话进阶见 [Conversation 多轮对话](../advanced/conversation.md)。

### 链路控制

`event.done(claim=, stop=)` 统一控制「认领」与「阻断」两个正交语义：

- **认领（claim）**：标记事件已被处理（`_processed`），命令分发器据此跳过去重
- **阻断（stop）**：阻止向低优先级处理器传播（`_propagation_stopped`）

```python
# 认领 + 阻断（默认）
event.done()

# 仅认领，不阻断（低优先级观察者仍能看到）
event.done(stop=False)

# 仅阻断，不认领（如防火墙 / 限流）
event.done(claim=False)

# mark_processed 是主方法，done 是其别名
event.mark_processed()             # 等价 event.done()
event.mark_processed(stop=False)   # 等价 event.done(stop=False)

# 查询状态
event.is_processed()  # 是否已认领
event.is_stopped()    # 是否已阻断传播
```

### 平台扩展方法

适配器可以为 Event 注册平台专有方法，仅在对应平台的实例上可用。

#### 用户：使用平台扩展方法

当适配器注册了平台专有方法后，你可以在事件处理器中直接调用。各平台的方法不同，请参阅对应的 [平台文档](../platform-guide/)。

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    platform = event.get_platform()

    # 根据平台调用专有方法
    if platform == "email":
        subject = event.get_subject()           # 邮件专有
        attachments = event.get_attachments()   # 邮件专有
```

#### 查询平台已注册方法

```python
from ErisPulse.Core.Event import get_platform_event_methods

# 查看某平台注册了哪些方法
methods = get_platform_event_methods("email")
# ["get_subject", "get_from", "get_attachments", ...]

# 动态判断并调用
for method_name in get_platform_event_methods(event.get_platform()):
    method = getattr(event, method_name)
    print(f"{method_name}: {method()}")
```

#### 平台方法隔离

不同平台注册的方法互不干扰：

```python
# 邮件事件 - 只有邮件方法
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ "Hello"
event.get_chat_type()    # ❌ AttributeError

# Telegram 事件 - 只有 Telegram 方法
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ "private"
event.get_subject()      # ❌ AttributeError
```

#### `hasattr` / `dir` 支持

```python
hasattr(event, "get_subject")   # 仅当 platform="email" 时返回 True
"get_subject" in dir(event)     # 同上
```

### 适配器：注册平台扩展方法

适配器可以通过装饰器为 Event 注册平台专有方法，方法的第一个参数为 `self`（Event 实例），可以自由访问事件数据。

#### 单个方法注册

```python
from ErisPulse.Core.Event import register_event_method

@register_event_method("email")
def get_subject(self):
    """获取邮件主题"""
    return self.get("email_raw", {}).get("subject", "")

@register_event_method("email")
def get_from(self):
    """获取发件人"""
    return self.get("email_raw", {}).get("from", {})
```

#### 批量注册（Mixin 类）

当方法较多时，推荐使用 Mixin 类批量注册：

```python
from ErisPulse.Core.Event import register_event_mixin

class EmailEventMixin:
    def get_subject(self):
        return self.get("email_raw", {}).get("subject", "")

    def get_from(self):
        return self.get("email_raw", {}).get("from", {})

    def get_attachments(self):
        return self.get("email_raw", {}).get("attachments", [])

# 一次性注册所有方法
register_event_mixin("email", EmailEventMixin)
```

#### 返回值规范

| 场景 | 返回值 | 用户使用方式 |
|------|--------|------------|
| 返回数据（文本、字典等） | 直接返回值 | `subject = event.get_subject()` |
| 执行操作（发送消息等） | 返回 `asyncio.Task` | `task = event.do_something()` 可选 `await` |

> **建议**：非数据返回的方法返回 `asyncio.Task`，这样用户可以自行决定是否 `await`，即使不 `await` 操作也会执行完成。

```python
@register_event_method("email")
def forward_email(self, to_address: str):
    """转发邮件 — 返回 Task，用户可自行决定是否 await"""
    import asyncio
    return asyncio.create_task(
        self._do_forward(to_address)
    )

# 用户可以 await 等待结果
await event.forward_email("user@example.com")

# 也可以不 await，操作在后台执行
event.forward_email("user@example.com")
```

#### 注销方法

```python
from ErisPulse.Core.Event import unregister_event_method, unregister_platform_event_methods

# 注销单个方法
unregister_event_method("email", "get_subject")

# 注销某平台全部方法（适配器 shutdown 时调用）
unregister_platform_event_methods("email")
```

#### 覆写内置方法

`register_event_mixin` / `register_event_method` 支持覆写 Event 内置方法（如 `confirm`、`choose`、`collect`、`wait_reply`、`reply` 等）。注册的平台方法通过 `Event.__getattribute__` 优先于内置方法生效，因此适配器可以提供平台特色的交互实现。

内置实现作为 `_builtin_*` 函数导出，覆写方可以调用它们作为回退：

```python
from ErisPulse.Core.Event import register_event_mixin, _builtin_choose

class YunhuEventMixin:
    async def choose(self, prompt, options, timeout=60, method="Text"):
        # 云湖平台使用按钮组件
        buttons = [[{"text": opt} for opt in options]]
        await self.reply(prompt)
        # ...等待按钮回调或文本回复...
        # 回退到内置逻辑
        return await _builtin_choose(self, None, options, timeout, "Text")

register_event_mixin("yunhu", YunhuEventMixin)
```

## 跨平台扩展（通配符）

`register_event_method` 和 `register_event_mixin` 支持传 `"*"` 作为平台名，注册的方法在**所有平台**的 Event 实例上都可用。适合 AI 对话、上下文管理等需要跨平台复用的功能模块。

### 注册跨平台方法

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    """self 为 Event 实例，可自由访问事件数据和内置方法"""
    await self.reply(f"AI: {prompt}")
```

注册后，所有平台的事件处理器都能调用：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handler(event):
    await event.ai_chat(event.get_text())
```

### 方法解析优先级

通过属性访问 Event 方法时，解析顺序为：

1. **平台特定方法**（当前平台的覆写）
2. **通配符方法**（`"*"` 注册的跨平台方法）
3. **内置方法**（`reply`、`confirm` 等）
4. **字典键访问**

> 因此通配符方法可以覆写内置方法（如 `reply`），但会被同名的平台特定方法进一步覆写。

## 优先级系统

事件处理器支持优先级，数值越大优先级越高：

```python
# 高优先级处理器先执行
@message.on_message(priority=10)
async def high_priority_handler(event):
    pass

# 低优先级处理器后执行
@message.on_message(priority=0)
async def low_priority_handler(event):
    pass
```



====
高级主题
====


### Conversation 多轮对话

# Conversation 多轮对话

> [!TIP]
> **什么时候需要读这篇**：需要多轮对话状态机与检查点恢复时。不需要则跳过，不影响其它功能的使用。


当一条命令需要连续追问用户多步信息（注册收集资料、问卷、设置向导），用 `Conversation` 在同一会话里串起「提问 → 等回复 → 校验 → 下一步」，超时或重启后可从检查点恢复。

## 创建对话

通过 `Event` 对象的 `conversation()` 方法创建：

```python
from ErisPulse.Core.Event import command

@command("quiz")
async def quiz_handler(event):
    conv = event.conversation(timeout=30)

    await conv.say("🎮 欢迎参加知识问答！")

    answer = await conv.choose("第一题：Python 的创造者是谁？", [
        "Guido van Rossum",
        "James Gosling",
        "Dennis Ritchie",
    ])

    if answer is None:
        await conv.say("超时了，下次再来吧！")
        return

    if answer == 0:
        await conv.say("正确！")
    else:
        await conv.say("错误了，正确答案是 Guido van Rossum")

    conv.stop()
```

## 核心 API

### say(content, **kwargs)

发送消息，返回 `self` 支持链式调用：

```python
await conv.say("第一行").say("第二行").say("第三行")
```

也可以指定发送方法：

```python
await conv.say("https://example.com/image.jpg", method="Image")
```

### wait(prompt=None, timeout=None)

等待用户回复，返回 `Event` 对象或 `None`（超时）：

```python
# 简单等待
resp = await conv.wait()
if resp:
    text = resp.get_text()

# 发送提示后等待
resp = await conv.wait(prompt="请输入你的名字：")

# 使用自定义超时（覆盖对话默认超时）
resp = await conv.wait(prompt="请在10秒内回复：", timeout=10)
```

### confirm(prompt=None, **kwargs)

等待用户确认（是/否），返回 `True` / `False` / `None`（超时）：

```python
result = await conv.confirm("确定要删除所有数据吗？")
if result is True:
    await conv.say("已删除")
elif result is False:
    await conv.say("已取消")
else:
    await conv.say("超时未回复")
```

内置识别的确认词：`是/yes/y/确认/确定/好/ok/true/对/嗯/行/同意/没问题/可以/当然...`

内置识别的否定词：`否/no/n/取消/不/不要/不行/cancel/false/错/不对/别/拒绝...`

### choose(prompt, options, **kwargs)

等待用户从选项中选择，返回选项索引（0-based）或 `None`：

```python
choice = await conv.choose("请选择颜色：", ["红色", "绿色", "蓝色"])
if choice is not None:
    colors = ["红色", "绿色", "蓝色"]
    await conv.say(f"你选择了 {colors[choice]}")
```

用户可以通过输入编号（`1`/`2`/`3`）或选项文本（`红色`）来选择。

`options_format="auto"`（默认）根据 method 自动选择内置样式：Markdown→无序列表，Html→有序列表，其他→纯文本列表。
也支持 `"list"`、`"inline"`、`"md"`、`"html"` 或自定义函数。

支持 `merge_prompt=True` 合并为一条消息，以及占位符控制选项插入位置（默认 `{options}`，可通过 `placeholder` 自定义）：

```python
choice = await conv.choose(
    "## 请选择\n{options}",
    ["选项A", "选项B"],
    method="Markdown",
    merge_prompt=True,
)

# 自定义占位符
choice = await conv.choose(
    "请选择: [choices]",
    ["选项A", "选项B"],
    placeholder="[choices]",
)
```

### collect(fields, **kwargs)

多步骤收集信息，返回数据字典或 `None`：

```python
data = await conv.collect([
    {"key": "name", "prompt": "请输入姓名"},
    {"key": "age", "prompt": "请输入年龄",
     "validator": lambda e: e.get("alt_message", "").strip().isdigit(),
     "retry_prompt": "年龄必须是数字，请重新输入"},
    {"key": "city", "prompt": "请输入城市"},
])

if data:
    await conv.say(f"注册成功！\n姓名: {data['name']}\n年龄: {data['age']}\n城市: {data['city']}")
else:
    await conv.say("注册过程中断")
```

字段配置：

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `key` | 字段键名（必须） | - |
| `prompt` | 提示消息 | `"请输入 {key}"` |
| `validator` | 验证函数，接收 Event，返回 bool | 无 |
| `retry_prompt` | 验证失败重试提示 | `"输入无效，请重新输入"` |
| `max_retries` | 最大重试次数 | 3 |
| `condition` | 条件函数，接收已收集数据 dict，返回 bool | 无 |

**条件字段**：使用 `condition` 可以实现动态表单，只有条件满足时才收集该字段：

```python
data = await conv.collect([
    {"key": "has_car", "prompt": "你有车吗？（是/否）"},
    {"key": "car_brand", "prompt": "请输入车型",
     "condition": lambda d: d.get("has_car", "").lower() in ("是", "yes", "y")},
])
```

### stop()

手动结束对话，设置 `is_active` 为 `False`：

```python
conv.stop()
```

### is_active

对话是否处于活跃状态：

```python
if conv.is_active:
    await conv.say("对话还在进行中")
```

## 活跃状态管理

```mermaid
stateDiagram-v2
    state "活跃" as active
    state "非活跃" as inactive
    [*] --> active: event.conversation()
    active --> active: say / wait / confirm / choose / collect
    active --> inactive: stop()
    active --> inactive: wait() 超时
    active --> inactive: collect() 超时或重试耗尽
    inactive --> [*]
```

对话在以下情况会自动变为非活跃状态：

1. 调用 `stop()` 方法
2. `wait()` 超时返回 `None`
3. `collect()` 因任何步骤超时或重试耗尽而返回 `None`

非活跃后，所有交互方法（`wait`/`confirm`/`choose`/`collect`）会立即返回 `None`，不会继续等待用户输入。

## 分支与跳转

### @conv.branch(name) 装饰器

使用 `branch()` 注册对话分支，通过 `goto()` 在分支间跳转：

```python
@command("menu")
async def menu_handler(event):
    conv = event.conversation(timeout=60)

    @conv.branch("main")
    async def main_menu():
        await conv.say("=== 主菜单 ===\n1. 个人信息\n2. 设置\n3. 退出")
        resp = await conv.wait()
        if resp is None:
            return
        text = resp.get_text().strip()
        if text == "1":
            await conv.goto("profile")
        elif text == "2":
            await conv.goto("settings")
        elif text == "3":
            await conv.say("再见！")
            conv.stop()

    @conv.branch("profile")
    async def profile():
        await conv.say("=== 个人信息 ===\n姓名: Alice\n0. 返回")
        resp = await conv.wait()
        if resp and resp.get_text().strip() == "0":
            await conv.goto("main")

    @conv.branch("settings")
    async def settings():
        await conv.say("=== 设置 ===\n1. 通知开关\n0. 返回")
        resp = await conv.wait()
        if resp and resp.get_text().strip() == "0":
            await conv.goto("main")

    await conv.start()  # 从第一个注册的分支开始
```

### conv.start(name=None)

启动对话，默认从第一个注册的分支开始：

```python
await conv.start()          # 从第一个分支开始
await conv.start("settings") # 从指定分支开始
```

## 上下文与持久化

### conv.context

每个对话实例内置 `context` 字典，用于在分支间共享状态：

```python
@conv.branch("step1")
async def step1():
    conv.context["username"] = resp.get_text().strip()
    await conv.goto("step2")

@conv.branch("step2")
async def step2():
    name = conv.context.get("username", "未知")
    await conv.say(f"你好，{name}！")
```

### save() / resume() / clear_saved()

对话支持持久化，可在超时或中断后恢复：

```python
# 保存对话状态（通常无需手动调用，见下方"自动检查点"）
await conv.save()

# ... 之后在同一会话中恢复 ...
conv2 = event.conversation()
if await conv2.resume():
    await conv2.say("欢迎回来！继续之前的对话")
else:
    await conv2.say("没有找到之前的对话")

# 清除保存的对话
await conv.clear_saved()
```

存储键含 target 维度（`conversation:{platform}:{user_id}:{target_id}`），同一用户在不同会话中的对话互不覆盖；旧格式（不含 target）的存档在 `resume()` 时自动迁移。

## 自动检查点与重启恢复

### 自动存档

框架在以下时机自动维护检查点，通常无需手动调用 `save()`：

| 时机 | 行为 |
|------|------|
| `goto()` / `start()` 跳转分支 | 自动保存（当前分支 + context） |
| `stop()` / `wait()` 超时 / `collect()` 失败 | 自动清除（对话终态） |

### 检查点 TTL

存档带时间戳，超过 `ErisPulse.interaction.checkpoint_ttl`（默认 24 小时）的存档会被清理：

- **惰性丢弃**：恢复时发现存档已过期，自动丢弃
- **后台主动清理**：框架有周期 GC 任务（首次使用检查点后惰性启动）主动枚举并删除过期存档，避免长期运行时 storage 中过期检查点无限累积。被主动清理的存档若之后收到会话消息，按"无检查点"处理

```toml
[ErisPulse.interaction]
checkpoint_ttl = 86400  # 秒
```

### 重启自动恢复

框架重启后，进行中的对话（内存中的等待协程）会丢失，但检查点仍在。通过 `register_resume_handler` 注册**恢复工厂**，框架即可在重启后收到该会话首条消息时自动续接对话：

```python
from ErisPulse.Core.Event.wrapper import Conversation

@Conversation.register_resume_handler()  # 可传 platform="onebot11" 限定平台
def make_conversation(event) -> Conversation:
    # 工厂职责：重建对话并重新注册所有分支
    conv = event.conversation(timeout=60)

    @conv.branch("menu")
    async def menu(conv, event):
        ...

    return conv
```

注册后，重启前处于 `menu` 分支的用户发来首条消息时，框架自动：恢复 context → 认领该消息 → 从存档分支继续对话。未注册工厂时此机制零开销。

### 恢复即接管

`resume()` 成功时框架自动完成两件事：

1. **会话接管**：自动 acquire 该会话的互斥租约——其他模块可通过 `sdk.interaction.get_owner_of(event)` 感知"这个用户正被对话占用"；会话已被其他模块占用时放弃恢复（返回 False），避免两个对话打架
2. **历史带回**：从会话收件箱取最近 10 条消息到 `conv.recent_history`（AI 模块恢复后 LLM 上下文不断档）；`resume(with_history=0)` 可关闭

```python
if await conv.resume(with_history=20):
    for m in conv.recent_history:
        print(m["role"], ":", m["text"])
```

### 手动恢复（不用自动机制时）

```python
@command("continue")
async def continue_handler(event):
    conv = event.conversation()
    # ... 注册分支 ...
    if await conv.resume():
        conv.goto(conv.get_current_branch())
```

## 典型流程模式

### 引导式注册

```python
@command("register")
async def register_handler(event):
    conv = event.conversation(timeout=60)

    await conv.say("欢迎注册！")

    data = await conv.collect([
        {"key": "username", "prompt": "请输入用户名（3-20个字符）",
         "validator": lambda e: 3 <= len(e.get_text().strip()) <= 20},
        {"key": "email", "prompt": "请输入邮箱地址",
         "validator": lambda e: "@" in e.get_text() and "." in e.get_text(),
         "retry_prompt": "邮箱格式不正确，请重新输入"},
    ])

    if not data:
        await event.reply("注册已取消")
        return

    confirmed = await conv.confirm(
        f"确认注册信息？\n用户名: {data['username']}\n邮箱: {data['email']}"
    )

    if confirmed:
        await conv.say("✅ 注册成功！")
    else:
        await conv.say("❌ 已取消注册")
```

### 循环对话

```python
@command("chat")
async def chat_handler(event):
    conv = event.conversation(timeout=120)
    await conv.say("进入对话模式，输入「退出」结束")

    while conv.is_active:
        resp = await conv.wait()
        if resp is None:
            await conv.say("超时，对话结束")
            break

        text = resp.get_text().strip()

        if text == "退出":
            await conv.say("再见！")
            conv.stop()
        elif text == "帮助":
            await conv.say("可用命令：退出、帮助、状态")
        elif text == "状态":
            await conv.say("对话活跃中")
        else:
            await conv.say(f"你说的是：{text}")
```



### 交互会话系统

# 交互会话系统

> [!TIP]
> **什么时候需要读这篇**：需要 wait_reply、多轮对话、定时提醒、会话互斥或链路追踪时。不需要则跳过，不影响其它功能的使用。

> **读完你会知道**：`wait_reply` 的全参数用法与取消原因、`.got()` 声明式多轮链、
> 会话定时器（remind / escalate）、多路等待（expect / select）与会话互斥租约。
>
> **本篇不涉及**：多轮对话的分支状态机与重启恢复（见[Conversation 多轮对话](conversation.md)）；
> 收件箱保留策略旋钮与运行时覆盖（见[会话收件箱](transcript.md)）；跨事件聚合与同会话串行队列（见[跨事件聚合与会话串行](aggregation.md)）。

> [!NOTE]
> 本章内容需要 ErisPulse **2.8.0+**。

ErisPulse 把"与用户的持续交互"做成了框架级基础设施：从一条 `wait_reply`，
到定时提醒、多路等待、会话互斥、重启恢复，全部由统一的
**交互会话管理器**（`Core/Event/interaction.py`，`sdk.interaction`）调度。

{!--< tips >!--}
本文覆盖的每一项能力都自带**归属（owner）**：交互等待、租约、定时器全部记录
注册时的模块名，模块卸载 / 适配器关闭时由框架自动清理，等待方立即得到通知
而非干等超时——这是归属权系统在交互维度的延伸（见 [归属权系统](ownership.md)）。
{!--< /tips >!--}

## 等待回复：wait_reply

**一句话**：挂起当前协程等目标用户的下一条消息，命中返回回复事件、超时或被取消返回 `None`，`pattern` / `regex` / `validator` 可过滤不合格回复。

`wait_reply` 是交互会话的基石——挂起当前协程，等待目标用户在下一条消息中"回复"。

```python
from ErisPulse.Core.Event import command

@command("ask")
async def ask_command(event):
    reply = await event.wait_reply(prompt="请输入你的名字:", timeout=30)
    if reply is None:
        await event.reply("超时了")
        return
    await event.reply(f"你好，{reply.get_text()}！")
```

### 全参数一览

| 参数 | 说明 | 默认 |
|------|------|------|
| `prompt` | 挂起前发送的提示消息 | None |
| `timeout` | 等待超时（秒） | 60 |
| `pattern` | glob 过滤（`*` / `?` / `[seq]`），不匹配继续等待 | None |
| `regex` | 正则过滤（与 pattern 同时给定时须都匹配），不匹配继续等待 | None |
| `validator` | 校验函数（接收 Event，返回 bool），失败继续等待 | None |
| `callback` | 收到回复时的回调（替代返回值式的另一种写法） | None |
| `method` | prompt 的发送方法 | "Text" |
| `session` | **会话级等待**：同会话（群 / 频道）中任何人的回复均可命中 | False |

```python
# 只接受数字金额，否则继续等
reply = await event.wait_reply("请输入金额:", regex=r"\d+\s*元", timeout=30)

# 会话级等待：群协作场景，任何群友回答均可
reply = await event.wait_reply(session=True, prompt="哪位大佬帮忙答一下？")
```

### 等待与命令的边界（命令穿透）

等待期间收到**已注册命令**（如 `/cancel`）的消息时，默认放行给命令分发器执行、
不作为回复消费（配置项 `ErisPulse.event.wait_reply.cmdpass`，`True` 则反转——
消息一律作为回复）。判定文本口径与命令分发一致：`alt_message` 优先、
缺失时回退消息段拼接（2.10.1 起纯 message 段适配器同样生效）。

### 等待会在什么时候被取消

等待不再是"只能等超时"——以下情况会让等待**立即终止**（`wait_reply` 返回 `None`），
而不是让调用方干等到超时：

| 触发 | 取消原因（`InteractionCancelled.reason`） | 说明 |
|------|------|------|
| 归属模块被卸载 / 禁用 | `owner_unload` | 归属清理：谁注册的等待，谁消失时一并回收 |
| 适配器关闭 / 重启 | `platform_stop` | 该平台挂起的等待全部取消 |
| 同会话被新的等待 / 租约取代 | `conflict` | 见下方"会话仲裁" |
| 回复者被拉黑 / owner 模块被解绑 | `revoked` | 回复命中的**权限复查**：scope 身份维度 + 模块维度 |
| 用户回复命中 | —— | 正常路径，返回回复事件 |

底层异常为 `InteractionCancelled`（挂在 `InteractionError` 异常体系下），
`wait_reply` 已将其转换为返回 `None`；需要原因的调用方可直接使用
`sdk.interaction.register()` 低层 API。

### 回复命中的完整判定链

一条回复消息到达时，交互管理器按以下顺序判定（在命令匹配**之前**执行，
对话连续性优先——即使消息已被其他高优先级处理器认领，挂起的对话也能完成）：

```
会话键命中（精确 user 维度 → 会话级回退）
  → pattern / regex 文本过滤（不匹配继续等）
  → validator 校验（失败继续等）
  → 权限复查（scope 身份维度 + owner 模块维度，失败则终止等待）
  → 唤醒等待方 + 认领事件（mark_processed）
```

## 声明式多轮：`.got()` 链（2.11+）

`@command` 返回**多轮流控代理**，用 `.got()` 逐步声明收集步骤——步骤函数按
参数名接收已收集的值（含命令入口参数），类型跟随 `type=` / 注解自动解析。
底层编译到 Conversation：每步一个分支、跳转自动保存检查点，**重启后用户
回复会从存档步骤继续**（恢复工厂在装饰期自动注册，随模块卸载自动注销）。

```python
@command("weather")
async def weather(event):
    pass  # 入口：首个 .got 的 prompt 会自动发送，无需手动提问

@weather.got("city", prompt="请直接回复城市名")
async def weather_city(event, city: str):
    await event.reply(f"{city}：晴，25℃")

@weather.got("days", prompt="预报几天？", type=int, retry_prompt="请输入数字")
async def weather_days(event, city: str, days: int):
    await event.reply(f"{city} 未来 {days} 天……")
```

### 参数说明

| 参数 | 说明 |
|------|------|
| `name` | 收集值名称（注入后续步骤函数的参数名；流程内唯一，重复声明注册期报错） |
| `prompt` | 进入该步骤时自动发送的提问 |
| `timeout` | 单步等待超时（秒数或 `"90s"` / `"1h30m"` 时长串，默认 60s） |
| `type` | 值类型（`int` / `float` / `str`…；解析失败自动重发 `retry_prompt`，最多 `max_retries` 次） |
| `validator` / `pattern` / `regex` | 回复过滤与校验（语义与 [`wait_reply`](#等待回复wait_reply) 一致） |
| `session` | 会话级等待（同会话任何人可命中） |
| `cmdpass` | 命令放行三态（默认 `/cancel` 等命令在等待期间照常执行） |

### 语义与边界

- **任一步超时 / 被打断 → 整条流程结束**并清除检查点（与 `wait_reply` 语义一致）；
  步骤函数内可随时 `event.reply(...)` 输出中间结果
- **同一用户同时只能有一条挂起交互**——第二个流程的等待会顶掉前一个
  （`InteractionCancelled("conflict")`）；需要互斥提示请配合
  [会话租约](#会话互斥acquire--hold--get_owner_of)
- 收集值仅存在于流程内；需要跨重启携带复杂状态的编排请直接使用
  [Conversation](conversation.md)（`context` + `branch/goto` + 手动检查点）
- `@command` 返回的是代理对象：调用行为、`__name__`、docstring、自定义属性
  与原函数完全一致；`command.unregister(代理)` 自动解包

## 会话定时器：remind / escalate

把"超时"从返回值变成可编排的原语。定时器挂在交互会话上，
随模块卸载 / 适配器关闭自动取消，单会话活跃 remind 上限 5 个。

### remind：没回复就提醒

```python
@command("ticket")
async def ticket_command(event):
    await event.reply("工单已提交，处理结果会在这里通知")
    # 5 分钟无回复则温和催一次；用户任何回复都会自动取消它
    event.remind(300, "还在吗？有结果了会第一时间告诉你")
    reply = await event.wait_reply(timeout=3600)
    ...
```

- `event.remind(delay, text=None, *, callback=None)`：到期向当前会话发送 `text`
  （或执行 `callback(event)`，支持同步 / 异步）。**强制校验**：`text` 与
  `callback` 必须二选一（都不给抛 `ValueError`）
- 返回 `Reminder` 句柄：`reminder.cancel()` 手动取消、`reminder.expired` 查询状态
- 用户在该会话**回复后自动取消**——这正是"提醒"语义：
  提醒只在用户沉默时出现
- `Conversation` 内同样可用：`conv.remind(120, "还在考虑吗？")`

### escalate：到点必达的升级

```python
event.escalate(1800, lambda e: notify_master(f"工单 30 分钟未处理：{event.get_command_args()}"))
```

与 `remind` 的唯一区别：**不被用户回复取消**——升级动作（通知主人、转人工）
是"超时必达"承诺，仅手动 `cancel()` / 模块卸载 / 适配器关闭才取消。

| | `remind` | `escalate` |
|---|---|---|
| 到期行为 | 发文本 / 执行 callback | 执行 callback |
| 用户回复 | **自动取消** | 不受影响 |
| 归属清理（卸载 / 关平台） | 取消 | 取消 |
| 单会话上限 | 5 | 不限（随归属清理兜底） |

## 多路等待：expect + select

**一句话**：`expect` 只描述期望不注册等待，`select` 统一挂起多条期望，任一先命中即返回 `(下标, 回复事件)`，未命中的自动清理。

同时挂起多条期望，**先到先得**——典型场景：等管理员审批的同时等用户撤回、
多人协作投票。

```python
which, reply = await event.select(
    event.expect(pattern="同意*", user="10001"),
    event.expect(pattern="拒绝*", user="10002"),
    event.expect(validator=lambda e: e.get_text() == "搁置", session=True),
    timeout=60,
)
if which is None:
    await event.reply("60 秒内未收到任何审批结果")
elif which == 0:
    await event.reply("已同意")
elif which == 1:
    await event.reply("已拒绝")
```

- `event.expect(...)` 构造**期望描述**（不注册任何等待）：支持
  `pattern` / `regex` / `validator` / `user`（限定回复者）/ `session`（任何人可答）
- `event.select(*expectations, timeout=60)`：统一注册 → 任一命中即返回
  `(下标, 回复事件)` → 未命中的等待自动取消；全部超时返回 `(None, None)`。
  **强制校验**：至少传入一条 expectation，否则抛 `ValueError`
- 命中的事件已被框架认领（`mark_processed`），不会被其他处理器重复消费

{!--< tips >!--}
`select` 与多线程 `asyncio.wait` 手工编排相比：期望未命中时自动清理、
命中事件自动认领、权限复查与归属清理全部生效——不需要自己管任何 Future。
{!--< /tips >!--}

> [!NOTE]
> 2.10.1 起 `select` 为**聚合等待**：全部期望合并为单条目 + 自定义命中判定，
> 同键多路（如同一 user 挂两条不同 pattern）不再互相取消，任一路先命中即返回。
> 回复文本的判定口径为 `alt_message` 优先 + 消息段回退（与命令分发一致）。
>
> 边界说明：`event.wait_for(...)` 直挂在适配器事件总线上，**不经过**中间件与
> detail_type 条件过滤（身份准入由分发入口兜底）；需要完整管线的等待请用
> `wait_reply` / `select`。
>
> 跨事件「全部到齐再融合」不是 `select` 的语义——用[跨事件聚合与会话串行](aggregation.md)
> 的 `event.aggregate` / `event.contribute`。

## 会话互斥：acquire / hold / get_owner_of

归属权从"资源"走向"会话"——"这个用户当前正被谁占用"成为一等查询。

```python
# 查询：这个会话正被谁交互？（空闲返回 None）
owner = sdk.interaction.get_owner_of(event)
if owner and owner != "MyModule":
    return  # 其他模块正在对话中，避免打扰

# 互斥租约：独占会话（deny 策略，被占用返回 None）
lease = sdk.interaction.acquire(event)          # 默认 TTL 1 小时，可传 ttl=
if lease is None:
    return  # 已被占用
try:
    ...  # 独占交互
finally:
    lease.release()
```

上下文管理器形式（获取失败抛 `SessionOccupiedError`）：

```python
with sdk.interaction.hold(event) as lease:
    ...  # 退出自动释放
```

租约支持 `renew(ttl)` 续期；TTL 惰性过期——过期的租约在下次访问时自动清理。

`Conversation.resume()` 恢复对话时框架会自动 acquire 租约（见
[Conversation 多轮对话](conversation.md)的"恢复即接管"）——
恢复的对话天然持有会话，其他模块不会插入。

## 会话收件箱：event.history

> 保留策略（7 天 / 条数上限）与运行时覆盖 API、风险与审计见[会话收件箱](transcript.md)专题。

每会话近期消息流的统一记录（用户 + 机器人双方），作为 AI 上下文、
防复读、行为分析类模块的**共享事实底座**——各模块不再各自存历史。

```python
messages = await event.history(20)   # 当前会话最近 20 条，时间升序
for m in messages:
    print(m["role"], ":", m["text"])  # role: "user" / "bot"
```

- 自动记录：入站消息（role=user）+ 机器人出站文本（role=bot）
- 存储：独立 SQLite 表，保留策略 = 每会话上限（默认 50）+ 全局 TTL（默认 7 天）
- 写入方式：内存缓冲 + 后台批量落盘（延迟至多 1 秒），查询接口自动合并未落盘的缓冲行——同进程"读你的写"不受影响；正常退出（`sdk.uninit` / 进程退出）自动刷盘。**硬崩溃 / 强杀时最近约 1 秒的记录可能丢失**：该底座定位为近期上下文缓存，不适合作为审计级持久化
- 配置：`ErisPulse.transcript = {enabled = true, max_per_session = 50, ttl_hours = 168}`
- 管理器 API：`sdk.transcript.append() / get() / clear()`，`aflush()` / `flush()` 手动刷盘

## 消息事务：message_tx

事务内的所有出站发送自动记账；**异常退出时逆序自动撤回**已发送的消息
（适配器未实现 `delete_message` 时跳过，账本仍正常记录）。

```python
async with event.message_tx():
    await event.reply("正在处理，请稍候")
    result = await do_something()          # 这里抛异常 →
    await event.reply(f"完成: {result}")   # 前面的"处理中"自动撤回
```

事务外发送不记账（零开销）；事务内随时可读回执账本，典型用途是**自删机器人**
（发出即安排延时撤回）与发送审计：

```python
import asyncio
from ErisPulse.runtime import get_send_receipts

async def delayed_delete(adapter, message_id: str, delay: float):
    await asyncio.sleep(delay)
    await adapter.delete_message(message_id)

async with event.message_tx():
    await event.reply("临时提示")
    for r in get_send_receipts() or []:
        # 每条回执含 platform / bot_id / message_id / trace_id
        asyncio.create_task(delayed_delete(adapter, r["message_id"], 30))
```

回执读取是**事务作用域**的：仅在 `message_tx()` 事务内返回非 `None`，
事务外恒为 `None`；需要捕获全部出站（含事务外）请用 `message.sending/sent`
钩子（见[链路追踪](#链路追踪trace-id)的 `trace_id` 字段）。

## 链路追踪：trace-id

每个入站事件自动获得追踪 ID（复用 `event["id"]`，缺失则生成），贯穿：

- handler 上下文（`get_current_trace_id()` 读取）
- 出站发送（`[Send]` 日志行附加 `[trace:...]`，`message.sending/sent` 钩子的 `trace_id` 字段）
- 生命周期钩子数据（dict 自动补 `_trace_id`）
- 定向事件（`lifecycle.emit(..., to=...)`）与消息事务回执

一条消息被多个模块接力处理时，全链路可用同一 ID 串联（日志 / 慢查询 / 审计）。

## 与其他系统的关系

- **归属权**：等待 / 租约 / 定时器全部记录 owner，卸载即回收（[归属权系统](ownership.md)）
- **作用域**：回复命中复查身份 + 模块维度；跨模块调用审计走出站维度（[作用域](scope.md)）
- **Conversation**：多轮对话是交互会话之上的分支状态机（[Conversation](conversation.md)），
  其等待同样享有本页全部取消 / 复查 / 归属语义



### 跨事件聚合与会话串行

# 跨事件聚合与会话串行

> [!TIP]
> **什么时候需要读这篇**：两条消息 / 跨服 RPC 的结果要等全部到齐再融合（`event.aggregate`），或同一会话的消息必须严格按到达顺序处理（`framework.serial_sessions`）时。不需要则跳过，不影响其它功能的使用。

> **读完你会知道**：`event.aggregate` / `event.contribute` 按 `correlation_id` 跨事件聚合（先到暂存、超时降级与报错、取消与归属）、`capture_context` / `restore_context` 跨服上下文透传、`framework.serial_sessions` 会话级串行队列与交互等待的让出语义，以及聚合状态的观测入口。
>
> **本篇不涉及**：单事件内的多路等待（`expect` / `select`）与会话互斥租约（见[交互会话系统](interaction.md)）；跨模块 RPC 协议（见[模块间通信](module-communication.md)）。

事件总线保证**投递与单事件调度**（同一事件内同优先级处理器并行、不同优先级按序执行），不保证**跨事件的业务时序**：两条消息分别触发 AI（慢）与跨服 RPC 时，谁先返回不确定；同一会话先后到达的两条消息，处理器默认并发。跨事件时序由两个原语补齐：

| 要解决的问题 | 原语 | 实现位置 |
|------|------|------|
| 多条消息 / 异步链路的结果全部到齐后融合一次 | `event.aggregate` + `event.contribute` | `Core/Event/aggregation.py`（`sdk.aggregation`） |
| 同一会话的消息事件按到达顺序处理 | `framework.serial_sessions` | `Core/Event/serial.py` |

## 跨事件聚合：aggregate + contribute

**一句话**：发起方 `await event.aggregate("ai", "rpc", correlation_id=cid)` 挂起等待全部期望部分到齐；响应方 `event.contribute("rpc", value, correlation_id=cid)` 只投递不等待。融合逻辑只在发起方执行一次，与各部分到达顺序无关。

```python
from ErisPulse.Core.Event import command


@command("merge")
async def merge_command(event):
    # 发起方：投递自己负责的部分，再等 ai 与 rpc 全部到齐（默认时限 60 秒）
    cid = f"merge:{event.get_user_id()}"  # 业务约定的关联 ID
    event.contribute("ai", "AI 结果", correlation_id=cid)
    result = await event.aggregate("ai", "rpc", correlation_id=cid)
    if result.complete:
        await event.reply(f"融合结果：{result['ai']} + {result['rpc']}")
    else:
        await event.reply(f"未到齐（缺少 {','.join(result.missing)}）")


@command("rpc_result")
async def rpc_result_command(event):
    # 响应方：只投递不等待
    cid = f"merge:{event.get_user_id()}"
    accepted = event.contribute("rpc", "RPC 结果", correlation_id=cid)
    await event.reply("已投递" if accepted else "未接受（重复部分或条目已结算）")
```

### 全参数一览

`event.aggregate(*parts, correlation_id=None, timeout=60, on_timeout="partial")`

| 参数 | 说明 | 默认 |
|------|------|------|
| `*parts` | 期望的部分名（至少一个，重复名去重） | 必填 |
| `correlation_id` | 聚合关联 ID；None 时依次取 `current_correlation_id` 上下文、当前事件 `id` | None |
| `timeout` | 等待超时（秒）；None 不限时 | 60 |
| `on_timeout` | 超时行为：`"partial"` 返回降级结论；`"error"` 抛 `AggregateTimeoutError` | `"partial"` |

`event.contribute(part, value=None, *, correlation_id=None) -> bool`

| 参数 | 说明 | 默认 |
|------|------|------|
| `part` | 部分名（与发起方 `aggregate()` 的期望部分名一致） | 必填 |
| `value` | 部分结果值（任意类型） | None |
| `correlation_id` | 聚合关联 ID；解析顺序与 `aggregate()` 一致 | None |

`contribute()` 返回是否被接受：`False` 表示条目已结算、该部分重复投递或参数为空。

### 关联 ID 的取值顺序

`aggregate()` 与 `contribute()` 的 `correlation_id` 按同一顺序解析：

1. 显式传入的 `correlation_id`
2. 当前上下文的 `current_correlation_id`（可经 `restore_context()` 恢复，见[跨服 RPC 上下文透传](#跨服-rpc-上下文透传capture_context--restore_context)）
3. 当前事件的 `id`（事件链路 ID）

仍为空时抛出 `ValueError`。跨事件场景（两条消息是不同的 `id`）务必显式传入或恢复上下文。

{!--< tips >!--}
- 关联 ID 是全局命名空间：不同平台 / 不同会话使用相同文本会互相以 `conflict` 取消，业务约定的 ID 应带上平台与会话维度
- 同一事件的多个并行处理器不传 `correlation_id` 时都会回退到该事件的 `id` 而互相冲突，并行场景须显式传入不同的关联 ID
- 关联 ID 每轮唯一（如附带 `message_id`）可避免上一轮的迟到投递串入下一轮
{!--< /tips >!--}

### 先到先存、重复忽略、额外部分保留

| 行为 | 说明 |
|------|------|
| 先于等待方到达 | `contribute()` 暂存该部分（保留 60 秒），等待方注册时自动合并——不依赖双方谁先返回；暂存记录归属与平台，模块卸载 / 适配器关闭时一并清理 |
| 期望部分已齐 | `aggregate()` 立即返回 `complete=True` 的结论，不进入等待 |
| 同一轮内重复投递同一部分 | 返回 `False`，首次投递生效（幂等，重试安全） |
| 条目已结算后投递 | 开启下一轮：返回 `True`、暂存为下一轮的先到部分，上一轮结论清除；上一轮的迟到重复投递因此会串入下一轮——可能迟到重试的场景请使用每轮唯一的关联 ID |
| 投递了未声明的部分 | 接受并保留在 `result.parts` 中；到齐判定只看 `aggregate()` 声明的期望部分 |
| 同一 `correlation_id` 被新等待复用 | 旧等待以 `reason="conflict"` 取消并唤醒，新等待接管并继承旧条目已收到的部分 |

### 结论对象：AggregateResult

`event.aggregate(...)` 总是返回结论对象（超时默认不抛异常；仅 `on_timeout="error"` 时抛 `AggregateTimeoutError`）：

| 字段 / 属性 | 说明 |
|------|------|
| `correlation_id` | 本次聚合的关联 ID |
| `parts` | 已到达的部分（`dict[部分名, 值]`），支持 `result["ai"]` / `result.get("ai")` / `"ai" in result` / `result.keys()` / `result.items()` / `result.as_dict()` |
| `missing` | 期望但未到达的部分名元组（超时 / 取消时非空） |
| `status` | `completed`（到齐）/ `timeout`（超时）/ `cancelled`（取消） |
| `reason` | 仅取消时有值：`owner_unload` / `platform_stop` / `conflict` / `cancelled` / `cleared` |
| `complete` / `timed_out` / `cancelled` | 三个状态布尔属性 |

### 超时：降级还是报错

```python
from ErisPulse.Core import AggregateTimeoutError


async def collect(event, cid: str):
    # 默认 on_timeout="partial"：超时返回降级结论，由业务决定融合策略
    result = await event.aggregate("ai", "rpc", correlation_id=cid, timeout=30)
    if not result.complete:
        await event.reply(f"未到齐（缺少 {','.join(result.missing)}）")

    # on_timeout="error"：超时抛 AggregateTimeoutError（挂 .correlation_id / .missing）
    try:
        result = await event.aggregate(
            "ai", "rpc", correlation_id=cid, timeout=30, on_timeout="error"
        )
    except AggregateTimeoutError as e:
        await event.reply(f"聚合超时：{e.correlation_id}，缺少 {','.join(e.missing)}")
```

`timeout=None` 表示不限时，直到部分到齐或被取消。未提供任何部分名、`on_timeout` 取值非法或关联 ID 为空时抛出 `ValueError`。

### 取消与归属

聚合条目记录发起时的归属（`owner`）与事件平台，与交互等待共用同一套清理链路：

| 触发 | 结论 |
|------|------|
| 归属模块卸载 / 禁用 | `status="cancelled"`，`reason="owner_unload"` |
| 适配器关闭 / 重启 | `status="cancelled"`，`reason="platform_stop"` |
| 同一 `correlation_id` 被新等待取代 | `status="cancelled"`，`reason="conflict"` |
| `sdk.aggregation.cancel(cid)` / 框架全量清理 | `reason="cancelled"` / `"cleared"` |
| 等待方任务被取消 | 条目按 `cancelled` 收尾，向上传播 `CancelledError` |

归属卸载与适配器关闭先结算聚合等待（等待方读到 `owner_unload` / `platform_stop` 结论），再取消归属任务；该归属名下尚未等到等待方的先到暂存同时清除。

等待时长与 `wait_reply` 同口径计入 handler 等待表——慢日志扣除等待时间，不把正常等待误报为慢处理器。

## 跨服 RPC 上下文透传：capture_context / restore_context

**一句话**：调用方 `capture_context(correlation_id=cid)` 取得纯字符串字典随请求带出；响应方 `with restore_context(bundle):` 恢复后，日志链路与 `event.contribute()` 自动关联回原聚合条目。

```python
from ErisPulse.runtime import capture_context, restore_context


async def call_remote(rpc_client, payload: dict, cid: str) -> dict:
    # 发起方：采集当前链路上下文（纯字符串字典，可直接序列化进请求体）
    bundle = capture_context(correlation_id=cid)
    # {"trace_id": "evt-abc123", "correlation_id": "merge:42",
    #  "event_account": "bot1", "origin_owner": "MyModule"}
    return await rpc_client.send({"payload": payload, "context": bundle})


def handle_remote(event, request: dict) -> None:
    # 响应方：恢复后 contribute / aggregate 无需再传 correlation_id
    with restore_context(request["context"]):
        event.contribute("rpc", "计算结果")
```

- `capture_context()` 返回纯字符串字典（缺失项为空字符串），协议字段名由业务自定；框架不做自动透传（跨服协议千差万别）
- `restore_context()` 只恢复 `trace_id` 与 `correlation_id`；`current_owner` 与触发账户保持接收方自身上下文不变，外部数据不影响资源归属与出站路由
- `bundle` 为 None / 空字典时为空操作；其中缺失或为空字符串的键保留调用方当前值（只带 `correlation_id` 的 bundle 不会清掉本地 `trace_id`）
- 恢复期间 `event.aggregate()` / `event.contribute()` 未传 `correlation_id` 时自动取恢复值

## 会话级串行队列

**一句话**：开启后，同一会话键的消息事件按到达顺序执行——前一个事件的处理器全部结束、或全部停在交互等待上，下一个事件的处理器才开始。

```toml
[ErisPulse.framework]
serial_sessions = true   # 默认 false：同会话事件并发处理
serial_scope = "user"    # user = 同用户在会话内保序；session = 同群/同频道全部用户共用一个队列
serial_max_hold = 300    # 单回合连续占用会话的上限（秒），0 = 不限
```

| 配置项 | 默认 | 说明 |
|------|------|------|
| `serial_sessions` | `false` | 关闭时零开销（不创建队列）；下一事件读取新值，热更新生效 |
| `serial_scope` | `"user"` | `user`：键为 `platform:bot:send_type:target:user`（同用户在会话内保序）；`session`：键为 `platform:bot:send_type:target`（同群 / 同频道全部用户共用一个队列）；`send_type` 为标准发送目标类型（私聊 `user`、群 `group` 等，缺失 `detail_type` 时按 ID 字段推断），非法值按 `user` 处理 |
| `serial_max_hold` | `300` | 处理器既未结束也未停在等待上、连续占用超过该时长时强制放行同会话后续事件并告警（此后该事件不再保序）；`0` 表示不限；非数值 / 非有限值回落默认值并告警 |

### 交互等待自动让出（不死锁）

串行模式下，`wait_reply` / `select` / `aggregate` / `wait_for` 在等待期间**自动让出会话执行权**——能解开等待的下一条消息才进得来；结果到达（或超时 / 取消）后重新排回会话队列继续执行：

```python
from ErisPulse.Core.Event import command


@command("verify")
async def verify_command(event):
    # 串行开启时：等待期间同会话下一条消息照常进入并命中回复，
    # 处理器被唤醒后排回队列，不会出现「占着会话等回复」的死锁
    reply = await event.wait_reply(prompt="请输入验证码：", timeout=60)
    if reply is None:
        await event.reply("超时了")
        return
    await event.reply(f"验证码已收到：{reply.get_text()}")
```

同优先级处理器组（同一事件内并行执行的多个处理器）由桥接层统一让出：组内各处理器各自持有回合成员资格，全部停在交互等待上时释放会话执行权。

「到达顺序」按事件进入分发入口（中间件处理之前）的时刻排定，异步中间件耗时不改变同会话事件的先后。回合等锁失败（事件循环关闭、内部任务被取消）时排队的处理器收到取消，不会越过前一回合并发执行。

{!--< tips >!--}
- 只作用于消息事件（同次派发的原生事件与所属消息事件同回合）；notice / request / meta 事件不受影响
- 缺少平台或会话维度的消息事件不参与串行
- 作用域为「事件」：一次事件内同优先级处理器的并发行为不变，串行发生在事件与事件之间
- 群聊要把不同用户的消息也排进同一队列时设 `serial_scope = "session"`
{!--< /tips >!--}

## 可观测性

| 观测面 | 内容 |
|------|------|
| 指标计数（`/metrics`，`ErisPulse.server.metrics_enabled = true`） | `events.aggregate.created` / `events.aggregate.completed` / `events.aggregate.timed_out` / `events.aggregate.cancelled`；`events.serial.hold_timeouts` |
| 健康检查（`/health`） | `aggregates_inflight`：当前等待中的聚合条目数 |
| 管理器查询（`sdk.aggregation`） | `counts()` → `inflight` / `buffered` / `retained` / `owners`；`get_result(cid)` 读保留期内的结算结论；`cancel(cid)` 手动取消 |
| 链路诊断（`explain_trace`） | 返回值的 `aggregates` 列出等待中条目的 `correlation_id` / `missing` / `received` / `owner` / `session_key`；`reasons` 与结论标明「正在等待聚合伙伴」 |
| 内存快照容器计数 | `aggregation.inflight` / `aggregation.buffered` / `aggregation.retained` |

```python
from ErisPulse.runtime import explain_trace, format_report

report = explain_trace("evt-abc123")
print(report["aggregates"])
print(format_report(report))
```

## 与其他系统的关系

- **归属权**：聚合条目按 `owner` / `platform` 登记，模块卸载 / 适配器关闭自动取消（[归属权（owner）系统](ownership.md)）
- **交互会话**：`select` 是单事件内「任一命中」，`aggregate` 是跨事件「全部到齐」；`wait_reply` 的取消 / 复查语义同样适用于聚合等待（[交互会话系统](interaction.md)）
- **链路追踪**：`trace_id` 随 `capture_context` 跨服透传，`explain_trace` 据此定位等待中的聚合（[链路追踪](interaction.md#链路追踪trace-id)）



### 模块间通信

# 模块间通信

> [!TIP]
> **什么时候需要读这篇**：需要跨模块调用（RPC）、服务契约、定向事件或冷启动回放时。不需要则跳过，不影响其它功能的使用。

> **读完你会知道**：三层通信模型（RPC / 定向事件 / 广播）的选型口诀、
> `meta.services` 服务契约与服务目录、出站审计的配置方式、懒唤醒与冷启动回放。
>
> **本篇不涉及**：生命周期事件系统本身的注册 / 触发 / 优先级机制
> （见[生命周期管理](lifecycle.md)）；懒加载的配置与 activate_on 声明
> （见[懒加载系统](lazy-loading.md)）。

> [!NOTE]
> 本章内容需要 ErisPulse **2.8.0+**。

ErisPulse 的模块之间有**三层通信模型**，按"点对点 → 定向 → 广播"排列：

| 层 | API | 语义 | 典型场景 |
|---|---|---|---|
| **RPC** | `await sdk.module.call("Chat", "get_history", ...)` | 点对点请求-响应，带契约 / 审计 / 超时 | 调用另一模块的能力（查历史、翻译、退款） |
| **定向事件** | `await lifecycle.emit("message_received", {...}, to="Chat")` | 仅分发给指定模块注册的生命周期钩子 | 上游状态变化通知下游（"收到新消息了"） |
| **广播** | `await lifecycle.emit("config.updated", {...})` | 全框架可见的生命周期事件 | 配置热更新、模块上下线 |

{!--< tips >!--}
选型口诀：**要返回值用 `call`，只通知一个模块的钩子用 `emit(..., to=...)`，通知所有人用 `emit(...)`**。
{!--< /tips >!--}

## RPC：module.call

```python
result = await sdk.module.call("Chat", "get_history", session_id, n=20)
```

与裸属性访问 `sdk.module.Chat.get_history(...)`（保留不变）的差异：

| | `module.call()` | 裸属性访问 |
|---|---|---|
| 目标未注册 / 未启用 | 抛 `ModuleNotAvailableError` | 抛 `AttributeError` |
| 懒加载模块 | **自动唤醒**（事件驱动模块走激活锁） | 异步初始化模块抛 RuntimeError |
| `current_owner` | 归因到**目标模块**（其内部 wait_reply / 发送 / 日志正确归属） | 保持调用方 |
| 超时 | 默认 30 秒（`timeout=` 覆盖，None 不限时） | 无 |
| scope 审计 | 调用方过出站闸口 `actions.<调用方>.call` | 无 |
| 契约校验 | `meta.services` 白名单 | 无 |

### 异常体系

```
ModuleError                      # 模块系统异常基类
└── ModuleCallError              # 跨模块调用基类（含 module / method 属性）
    ├── ModuleNotAvailableError  # 目标未注册 / 未启用 / 唤醒失败
    ├── ServiceNotProvidedError  # 方法不在 services 白名单 / 私有方法 / 不存在
    └── ModuleCallTimeoutError   # 协程方法超时
```

均挂在 `ErisPulseError` 体系下，可 `from ErisPulse.Core import ModuleCallError` 捕获。

## 服务契约：meta.services

服务方在 `get_meta()` 声明对外提供的白名单（与 `commands` 字段对称）：

```python
from ErisPulse.Core.Bases import BaseModule, ModuleMeta

class ChatModule(BaseModule):
    @staticmethod
    def get_meta() -> ModuleMeta:
        return ModuleMeta(
            name="聊天",
            services=[
                "get_history",                                       # 简单形态
                {"name": "translate", "description": "把文本翻译成指定语言"},  # 带介绍
            ],
        )

    async def get_history(self, session_id, n=20): ...
    async def translate(self, text, target_lang): ...
    def _internal_helper(self): ...   # 下划线方法始终禁止被外部调用
```

**开发者无感是默认**：

- 未声明 `services` → 所有**公开**方法天然可被 `module.call()` 调用（与裸属性访问一致），
  无需任何声明
- 声明后 → 收紧为白名单，越界调用抛 `ServiceNotProvidedError`——用于标记
  "这些方法才是对外承诺"
- 限制的**主控制权在用户侧**：`scope.actions` 配置决定"谁能调用谁"（见下文审计），
  模块作者的 `services` 只是服务面声明，两层互不替代

**服务介绍**：给每个服务配上人类 / AI 可读的描述——不需要就什么都不写，
介绍自动取**方法 docstring 首行**（框架本就要求 docstring 风格）：

```python
async def translate(self, text, target_lang):
    """把文本翻译成指定语言"""    # ← 这一行自动成为服务介绍
    ...
```

**参数提示**：调用方（尤其是 AI 智能体）需要知道每个参数的含义。不需要就什么都不写，
提示自动取方法 docstring 的 **`:param:` 行**：

```python
async def render_card(self, html, width=800, height=0):
    """渲染 HTML 为图片文件

    :param html: 要渲染的 HTML 文本          ← 自动成为参数提示
    :param width: 画布宽度像素，0 为按内容自适应
    :param height: 画布高度像素，0 为按内容自适应
    """
```

需要精细控制（覆盖 docstring / 多语言）时用 dict 形态声明 description 与 parameters
（均支持 i18n 字典；`parameters` 按**参数**与 docstring 合并，单参数内显式声明优先，
声明了签名中不存在的参数会被过滤）：

```python
services=[
    {"name": "translate", "description": "把文本翻译成指定语言"},
    {"name": "summarize", "description": {"i18n": "Chat.meta.svc.summarize", "default": "摘要对话"}},
    {
        "name": "render_card",
        "description": "渲染 HTML 为图片文件",
        "parameters": {"html": "HTML 文本", "width": "宽度像素，0 为自适应"},
    },
]
```

## 服务目录：services()

```python
sdk.module.services()
# {'Chat': [{'name': 'get_history', 'signature': '(session_id, n=20)',
#            'description': '把文本翻译成指定语言',
#            'parameters': {'session_id': '会话 ID', 'n': '返回条数'}}]}

sdk.module.services("Chat")   # 仅查询指定模块
```

- 只列出**显式声明** `meta.services` 的模块（未声明模块不出现在目录中）
- 每个服务带方法签名字符串（`inspect.signature` 提取）、介绍文本与参数提示
- **懒加载模块同样进入目录**（服务发现先于加载发生）——调用方可据此决定是否
  `call()` 唤醒目标模块
- 同时进入拓扑：`sdk.module.get_topology()` 的各模块条目带 `services` 字段

{!--< tips >!--}
**MCP 化路线**：服务目录（名称 + 签名 + 描述 + 参数提示）即 MCP tool 的形状——
每个服务天然长成 ``{"name", "description", "parameters"}``。
未来框架可把 ``services()`` 直接暴露为 MCP server 端点，让 AI 发现并调用模块能力；
``scope.actions.call`` 审计天然成为 AI 调用的安全闸口。
{!--< /tips >!--}

## 出站审计：谁能调用谁

每次 `module.call()` 都以**调用方模块**的身份过 scope 出站闸口：

```toml
[ErisPulse.scope.actions.CallerModule.call]
deny = ["Chat.get_history"]        # 禁止 CallerModule 调 Chat 的 get_history
# allow = ["Chat.get_*"]           # 或白名单：只允许调 Chat 的 get 开头服务
```

- `name` 格式为 `<目标模块>.<方法名>`，支持精确 / glob / `re:` 正则
- 框架层调用（无 owner 上下文，如启动脚本）不受审计约束
- 被拒调用抛 `ModuleCallError`（TRACE 日志 `core.module.call_denied`）

配置方式详见 [作用域（scope）](scope.md)的出站维度。

## 定向事件：lifecycle.emit 的 to 参数

生命周期事件支持定向传播：`to` 指定目标拥有者（owner）后，事件只分发给以该
owner 身份注册的钩子（模块在 `on_load` 内注册的钩子自动归属本模块），
其它模块与通配符 `*` 处理器不感知。

```python
from ErisPulse.Core.lifecycle import lifecycle

# 投递方：事件只投给 Chat 模块注册的钩子
await lifecycle.emit("message_received", {"text": "hi", "from": "u1"}, to="Chat")

# 订阅方（Chat 模块内）：注册同名钩子，owner 在注册时自动记录
@lifecycle.on("message_received")
async def on_message_received(data): ...

@lifecycle.on("message")          # 点式父级前缀同样生效（按 owner 过滤）
async def on_any(data): ...
```

语义细节：

- 目标 owner 无已注册钩子 → 事件**静默丢弃**（**不发往不存在的地方**），
  可用 `lifecycle.has_handlers("message_received")` 提前探测
- `data` 为 dict 时自动携带 `_trace_id`（不覆盖已有值），与全链路追踪打通
- 广播与定向共用一套钩子注册：`emit(...)` 不带 `to` 即全框架广播，
  带 `to` 则同一事件只对目标模块可见
- `emit_sync` / `submit_event`（兼容 API）同样支持 `to=` 参数

> [!NOTE]
> 定向事件是轻量通知，**不做目标校验与懒唤醒**；需要目标存在性校验、
> 契约审计或返回值时，改用 [RPC：module.call](#rpcmodulecall)。

## 懒加载与调用

`module.call()` 对懒加载模块是**透明唤醒**：

- 事件驱动懒模块（`activate_on` 声明）→ 走激活锁 `_activate()`，激活后触发器 stub 自动注销
- 普通懒模块 → 同步初始化或常规加载路径（幂等）
- 唤醒失败 → `ModuleNotAvailableError`

即：**调用方不需要关心目标模块是否已加载**，也无需为唤醒它而等待某条事件。

定向事件（`lifecycle.emit(..., to=...)`）不做懒唤醒——目标未加载即无钩子，
事件静默丢弃；需要确保送达时改用 `module.call()`。

## 冷启动回放

新装 / 重启的模块错过了一段聊天——`get_load_strategy(replay=...)` 让框架在模块
就绪后，把会话收件箱里最近的消息**回放给该模块自己**：

```python
from ErisPulse.loaders import ModuleLoadStrategy

class MyAIModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=False,
            priority=100,
            replay="5m",        # 回放最近 5 分钟（"1h" / "300" 秒写法均可）
        )

    async def on_load(self, event):
        @message.on_message()
        async def handle(e):
            if e.get("replayed"):
                # 合成事件：仅补上下文，不要触发发送等副作用
                ...
```

语义细节：

- 数据源是[会话收件箱](interaction.md#会话收件箱eventhistory)（`sdk.transcript.recent()`），
  模块加载完成后后台执行，不阻塞启动
- 合成事件带 `replayed: True` 标志、完整 `platform / detail_type / user_id / alt_message`，
  **只分发给本模块的处理器**——其他模块不受回放影响
- 收件箱未启用 / 无记录 / 时长声明非法（`replay_invalid` 告警）时静默跳过

## 事件幂等去重

平台 websocket 重连后经常重推同一事件（相同 `event["id"]`）——分发入口按 id 做
LRU 去重（容量 4096），同 id 事件只分发一次。

```toml
[ErisPulse.framework]
event_dedupe = true   # 默认开启；测试环境固定 id 合成事件可关闭
```

适配器**注册**（新连接生命周期起点）时自动重置去重缓存。



### MessageBuilder 详解

# MessageBuilder 详解

> [!TIP]
> **什么时候需要读这篇**：构建复杂 / 多段消息时。不需要则跳过，不影响其它功能的使用。


`MessageBuilder` 是 ErisPulse 提供的 OneBot12 标准消息段构建工具，用于构建结构化的消息内容，配合 `Send.Raw_ob12()` 使用。

## 导入方式

`MessageBuilder` 支持以下两种导入方式（效果相同，推荐使用第一种）：

```python
from ErisPulse.Core.Event import MessageBuilder        # 推荐，通过包导出
from ErisPulse.Core.Event.message_builder import MessageBuilder  # 直接导入模块
```

## 双模式机制

MessageBuilder 提供两种使用模式，通过 Python 描述符机制（`__get__`）实现类级别和实例级别的不同行为：当通过类调用方法时，`__get__` 返回静态方法的执行结果；当通过实例调用时，返回 `self` 以支持链式调用。

### 链式调用模式（实例）

通过实例化 `MessageBuilder()` 使用，每个方法返回 `self`，支持链式调用，最后用 `.build()` 获取消息段列表：

```python
from ErisPulse.Core.Event.message_builder import MessageBuilder

segments = (
    MessageBuilder()
    .text("你好！")
    .image("https://example.com/photo.jpg")
    .build()
)
# [
#     {"type": "text", "data": {"text": "你好！"}},
#     {"type": "image", "data": {"file": "https://example.com/photo.jpg"}}
# ]
```

### 快速构建模式（静态）

通过类直接调用方法，每个方法直接返回消息段列表，适合单段消息：

```python
# 直接返回 list[dict]，无需 .build()
segments = MessageBuilder.text("你好！")
# [{"type": "text", "data": {"text": "你好！"}}]
```

## 消息段类型

| 方法 | 类型 | 数据参数 | 说明 |
|------|------|---------|------|
| `text(text)` | text | `text` | 文本消息 |
| `image(file)` | image | `file` | 图片消息 |
| `audio(file)` | audio | `file` | 音频消息 |
| `video(file)` | video | `file` | 视频消息 |
| `file(file, filename?)` | file | `file`, `filename` | 文件消息 |
| `mention(user_id, user_name?)` | mention | `user_id`, `user_name` | @提及用户 |
| `at(user_id, user_name?)` | mention | `user_id`, `user_name` | `mention` 的别名 |
| `reply(message_id)` | reply | `message_id` | 回复消息 |
| `at_all()` | mention_all | - | @全体成员 |
| `custom(type, data)` | 自定义 | 自定义 | 自定义消息段 |

## 配合 Send 使用

构建的消息段列表通过 `Send.Raw_ob12()` 发送：

```python
from ErisPulse import sdk
from ErisPulse.Core.Event.message_builder import MessageBuilder

# 链式构建 + 发送
segments = (
    MessageBuilder()
    .mention("user123", "张三")
    .text(" 请查看这张图片")
    .image("https://example.com/photo.jpg")
    .build()
)
await sdk.adapter.myplatform.Send.To("group", "group456").Raw_ob12(segments)
```

### 配合 Event 回复

```python
from ErisPulse.Core.Event import command

@command("report")
async def report_handler(event):
    await event.reply_ob12(
        MessageBuilder()
        .text("📊 日报汇总\n")
        .text("今日完成任务: 5\n")
        .text("进行中任务: 3")
        .build()
    )
```

## 工具方法

### copy()

复制当前构建器，用于基于同一基础内容创建多个消息变体：

```python
base = MessageBuilder().text("基础内容").mention("admin")

# 基于相同前缀构建不同消息
msg1 = base.copy().text(" 变体A").build()
msg2 = base.copy().text(" 变体B").image("img.jpg").build()
```

### clear()

清空已添加的消息段，复用同一个构建器：

```python
builder = MessageBuilder()

for user_id in ["user1", "user2", "user3"]:
    builder.clear()
    msg = builder.mention(user_id).text(" 你好！").build()
    await adapter.Send.To("user", user_id).Raw_ob12(msg)
```

### len() / bool()

```python
builder = MessageBuilder()
print(bool(builder))   # False

builder.text("Hello")
print(len(builder))    # 1
print(bool(builder))   # True
```

## 自定义消息段

使用 `custom()` 方法添加平台扩展消息段：

```python
# 添加平台特有的消息段
segments = (
    MessageBuilder()
    .text("请填写表单：")
    .custom("yunhu_form", {"form_id": "12345"})
    .build()
)
```

> 自定义消息段只在对应平台的适配器中有效，其他适配器会忽略不认识的消息段。

## 完整示例

### 多元素消息

```python
segments = (
    MessageBuilder()
    .reply(event.get_id())                    # 回复原消息
    .mention(event.get_user_id())             # @发送者
    .text(" 这是你的查询结果：\n")             # 文本
    .image("https://example.com/chart.png")   # 图片
    .text("\n详细数据见附件：")
    .file("https://example.com/data.csv", filename="data.csv")
    .build()
)
await event.reply_ob12(segments)
```

### 静态工厂 + 链式混合

```python
# 快速构建单段消息
simple_msg = MessageBuilder.text("简单文本")

# 链式构建复杂消息
complex_msg = (
    MessageBuilder()
    .at_all()
    .text(" 📢 公告：")
    .text("今天下午3点开会")
    .build()
)
```



### 网络客户端

# 网络客户端

> [!TIP]
> **什么时候需要读这篇**：需要出站 HTTP / WebSocket / SSE 请求时。不需要则跳过，不影响其它功能的使用。


ErisPulse 提供了统一的网络客户端，聚合了 HTTP 请求、WebSocket 连接、SSE 事件流和连接池管理。客户端公共访问面（响应、消息、事件、头映射、异常族）均为 ErisPulse 自有抽象类型（后端无关），模块和适配器**必须优先使用**此客户端，而非自行导入第三方 HTTP 库；当前内部实现基于 aiohttp，底层对象仅通过 `raw` 逃生舱暴露。

## 概述

网络客户端的主要功能：

- **统一接口**：提供 `get` / `post` / `put` / `delete` / `patch` / `request` 方法
- **WebSocket 客户端**：通过 `ws_connect` 建立客户端 WebSocket 连接，统一产出自有 `WSMessage`
- **SSE 客户端**：通过 `sse` 建立 `text/event-stream` 长连接，增量解析为自有 `SseEvent`
- **自动日志**：所有请求自动记录日志和统计信息
- **生命周期集成**：每次请求触发 `client.request` 生命周期事件，WS 连接触发 `client.ws.connect` 事件
- **重试支持**：可配置自动重试次数和间隔
- **超时控制**：独立的连接超时和请求超时
- **连接池复用**：内置 HTTP 会话连接池管理（当前实现基于 aiohttp）
- **异常体系**：底层请求库异常自动转换为 ErisPulse 异常 (`ClientError` 体系)

## 快速开始

### HTTP 请求

```python
from ErisPulse.Core import client

# GET 请求
resp = await client.get("https://httpbin.org/get")
data = await resp.json()
print(resp.status)  # 200

# POST 请求
resp = await client.post(
    "https://httpbin.org/post",
    json={"key": "value"},
)
data = await resp.json()
```

### WebSocket 连接

```python
from ErisPulse import client   # 2.10+ 根导入（ErisPulse.Core.client 深路径仍兼容）

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### 出站连接自动入池（2.10+）

`ws_connect` 建立的连接**默认自动登记**进框架连接池（`track=False` 可关闭）：
可被 `connections.list(owner=...)` 查看、向其广播；连接关闭 / 远端断开自动注销；
**模块卸载 / 适配器停止时框架统一关闭**其名下全部出站连接，杜绝泄漏。

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # 已登记：连接 id 与归属

# owner 上下文不可用（如工具线程回调）时显式指定归属，卸载才能自动回收：
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

详见[连接池与广播](connections.md)。

## HttpResponse

所有请求方法返回 `HttpResponse` 对象，公共访问面均为 ErisPulse 自有类型：

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP 状态码 (如 200, 404)
resp.reason       # str | None - 状态描述 (如 "OK")
resp.headers      # HttpHeaders - 只读、大小写不敏感的响应头映射
resp.content      # bytes - 响应体原始字节（已预读缓存）
resp.content_type # str | None - Content-Type
resp.charset      # str | None - 字符编码
resp.url          # str - 最终 URL (可能因重定向变化)
resp.raw          # 底层原生响应对象（逃生舱，非稳定契约）

# 标准读取面
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # 解析 JSON
text = await resp.text("gbk")  # 指定编码
```

**标准面与逃生舱**：

- **标准面**：`status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` 与 `read()` / `text()` / `json()`。其中 `headers` 为 ErisPulse 自有只读大小写不敏感映射（支持 `headers["Content-Type"]`、`in`、`.get()`），`url` 为字符串，`content` 为 `bytes`；业务代码不接触底层库类型。
- **逃生舱**：`raw` 保留底层原生响应对象（逃生舱，非稳定契约），仅在抽象面表达不了时使用；框架更换后端实现时 `raw` 的结构可能破坏性变更。`read()` / `text()` / `json()` 与 `content` 始终是推荐访问面。

## 请求方法

### GET

```python
from ErisPulse.Core import client

resp = await client.get(
    "https://api.example.com/users",
    params={"page": "1", "limit": "10"},
    headers={"Authorization": "Bearer token"},
)
```

### POST

```python
from ErisPulse.Core import client

# JSON 请求体
resp = await client.post(
    "https://api.example.com/users",
    json={"name": "Alice", "age": 30},
)

# 表单请求体
resp = await client.post(
    "https://api.example.com/login",
    data={"username": "admin", "password": "123"},
)

# 原始数据
resp = await client.post(
    "https://api.example.com/upload",
    data=b"raw bytes",
    headers={"Content-Type": "application/octet-stream"},
)

# 文件上传 (使用 files 参数，无需导入底层请求库)
# 格式: {字段名: 文件对象/bytes/(filename, file)/(filename, file, content_type)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "头像"},            # 可选: 同时携带普通表单字段
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# 简化写法: 直接传文件对象
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# 内存数据直接上传 (无需落盘)
import io

resp = await client.post(
    "https://api.example.com/upload",
    files={"file": ("data.txt", io.BytesIO(b"file content"), "text/plain")},
)
```

### PUT / DELETE / PATCH

```python
from ErisPulse.Core import client

resp = await client.put("https://api.example.com/users/1", json={"name": "Bob"})
resp = await client.delete("https://api.example.com/users/1")
resp = await client.patch("https://api.example.com/users/1", json={"age": 31})
```

### 通用 request

```python
from ErisPulse.Core import client

resp = await client.request(
    "OPTIONS",
    "https://api.example.com/resource",
    headers={"Origin": "https://example.com"},
)
```

## 参数说明

### HTTP 请求参数

| 参数 | 类型 | 说明 |
|------|------|------|
| `url` | `str` | 请求 URL |
| `params` | `dict[str, str]` | 查询参数 (可选) |
| `headers` | `dict[str, str]` | 额外请求头 (可选) |
| `data` | `Any` | 请求体 (表单或原始数据) (可选) |
| `json` | `Any` | JSON 请求体 (可选) |
| `files` | `dict[str, Any]` | 文件上传字段 (可选, 自动构建 multipart/form-data) |
| `timeout` | `float` | 本次请求超时 (秒) (可选, 覆盖默认值) |
| `max_retries` | `int` | 本次最大重试次数 (可选, 覆盖默认值) |

### ws_connect 参数

| 参数 | 类型 | 说明 |
|------|------|------|
| `url` | `str` | WebSocket 服务器 URL |
| `headers` | `dict[str, str]` | 额外请求头 (可选) |
| `heartbeat` | `float` | 心跳间隔秒数 (可选) |

## 超时与重试

```python
from ErisPulse.Core import Client

# 创建带自定义超时的客户端
client = Client(
    timeout=60,           # 请求总超时 60s
    connect_timeout=5,    # 连接超时 5s
    max_retries=3,        # 失败自动重试 3 次
    retry_delay=2,        # 重试间隔 2s
)

# 单次请求覆盖超时
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> 客户端类从 2.8.0 起更名为 `Client`（`sdk.client` 属性名不变）；旧名 `HttpClient` 保留为兼容别名，老代码无需修改。

## 自定义默认头

```python
client = Client(
    headers={
        "Authorization": "Bearer token",
        "X-App-Id": "my-app",
    },
    user_agent="MyBot/1.0",
)
```

## 请求统计

```python
from ErisPulse.Core import client

# 查看统计
stats = client.stats
# {"total_requests": 42, "total_errors": 1, "total_bytes_sent": 0, "total_bytes_received": 0}

# 重置统计
client.reset_stats()
```

## 生命周期事件

### HTTP 请求事件

每次请求完成后触发 `client.request` 事件，可用于监控：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### WebSocket 连接事件

每次 WebSocket 连接建立后触发 `client.ws.connect` 事件：

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS 连接: {event_data['url']}")
```

## 上下文管理

```python
# 作为上下文管理器，自动关闭会话
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket 客户端

通过 `client.ws_connect()` 建立 WebSocket 客户端连接，返回 `ClientWebSocket` 对象。客户端和服务端 WebSocket 共享相同的 `WebSocketConnectionBase` 基类，send/receive/iter 接口完全一致；客户端公共面均为 ErisPulse 自有类型（`WSMessage` / `HttpHeaders` / `str` / `WSMessage.type` 语义），底层对象仅经 `raw` 逃生舱暴露。

### 基本用法

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### 接收消息

#### 高级方法 (推荐)

自动过滤消息类型，断开时抛出 `WebSocketDisconnect`（属于 `ClientError` 家族）：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# 单条接收
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# 迭代接收 (自动在断开时停止)
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### 低级方法

使用 `receive()` 和 `iter_messages()` 处理原始消息类型，可区分 `text` / `bytes` / `close` / `error`：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# 单条接收原始消息
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BYTES / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# 迭代原始消息 (CLOSE/ERROR 时自动停止)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"文本: {msg.data}")
    elif msg.type == WSMessage.BYTES:
        print(f"二进制: {len(msg.data)} bytes")
    elif msg.type == WSMessage.CLOSE:
        print(f"关闭: code={msg.close_code}, reason={msg.reason}")
```

### WSMessage

`WSMessage` 是统一的 WebSocket 消息类型，不依赖底层库：

| 属性 | 类型 | 说明 |
|------|------|------|
| `type` | `str` | 消息类型: `WSMessage.TEXT` / `WSMessage.BYTES` / `WSMessage.CLOSE` / `WSMessage.ERROR`（`WSMessage.BINARY` 为 `BYTES` 兼容别名） |
| `data` | `Any` | 文本为 `str`、二进制为 `bytes`、关闭为 `None`、错误为描述字符串 |
| `close_code` | `int \| None` | 关闭码（仅 `CLOSE` 消息提供） |
| `reason` | `str \| None` | 关闭原因（仅 `CLOSE` 消息提供） |

### ClientWebSocket 属性

| 属性 | 类型 | 说明 |
|------|------|------|
| `url` | `str` | 握手请求 URL |
| `headers` | `HttpHeaders` | 握手请求头（只读大小写不敏感映射） |
| `closed` | `bool` | 连接是否已关闭 |
| `close_code` | `int \| None` | 关闭码（未知或未关闭时为 `None`） |
| `raw` | `object` | 底层原生对象（逃生舱，非稳定契约） |

### 生命周期钩子

与 `服务端 WebSocketConnection` 一致，支持 `on_disconnect` 和 `on_error` 回调：

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws")

@ws.on_disconnect
async def handle_disconnect(ws, reason="unknown"):
    print(f"连接断开: {reason}")

@ws.on_error
async def handle_error(ws, error=""):
    print(f"连接错误: {error}")
```

### 关闭连接

```python
await ws.close(code=1000, reason="Normal closure")
```

## SSE 客户端

通过 `client.sse()` 建立 `text/event-stream` 长连接，返回 `ClientSseStream`：同时是异步上下文管理器与异步迭代器，按顺序产出 `SseEvent`。

### 基本用法

```python
from ErisPulse.Core import client

async with client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
        if event.event == "close":
            break
```

### 断线重连

`last_event_id` 会作为 `Last-Event-ID` 请求头发送（请求头中已有同名头时不覆盖）；`stream.last_event_id` 记录已接收事件的最近有效事件 ID：

```python
async with client.sse(
    "https://example.com/events",
    last_event_id=last_seen_id,
) as stream:
    async for event in stream:
        last_seen_id = stream.last_event_id or last_seen_id
```

### SseEvent

`SseEvent` 是统一的事件模型，不依赖底层 HTTP 库：

| 属性 | 类型 | 说明 |
|------|------|------|
| `event` | `str` | 事件类型，默认 `message` |
| `data` | `str` | 事件数据（多行 `data:` 以换行符拼接） |
| `id` | `str \| None` | 当前帧的 `id:` 字段值 |
| `retry` | `int \| None` | 当前帧的 `retry:` 重连间隔（毫秒） |

### 解析与生命周期

- 支持 LF / CRLF / CR 行尾与跨 chunk 行重组；字节输入按 UTF-8 增量解码
- `data:` 多行拼接；注释/心跳行（以 `:` 开头）忽略；空行分帧，无 data 的块不分发
- 非 2xx（>= 400）响应抛 `HTTPStatusError`，传输失败抛 `ClientConnectionError` / `ClientTimeoutError` 等 `ClientError` 家族异常
- 退出 `async with`、提前 `break` 后离开上下文或任务取消都会关闭底层连接；`aclose()` 幂等

## 异常体系

ErisPulse 定义了统一的异常层级，通过 `sdk.client` 发起的请求会自动将底层请求库异常转换为 ErisPulse 异常。

> **向后兼容**：直接使用底层库（当前为 aiohttp）的旧模块/适配器完全不受影响。异常转换仅在通过 `sdk.client` 发起请求时生效，直接使用底层库的代码仍按其原生异常捕获；两种方式可以共存。
>
> **后端无关**：客户端公共面（HTTP 响应、WS 消息与连接属性、SSE 事件与流）与异常体系不暴露底层库类型；`raw` 为原生对象逃生舱。当前实现基于 aiohttp，后续可替换底层请求实现而保持公共契约不变。

### 异常层级

```
ErisPulseError
└── ClientError                  # 所有 HTTP/WS/SSE 客户端请求异常的基类
    ├── ClientConnectionError    # 连接失败 (DNS 解析失败、连接被拒绝、网络不可达)
    ├── ClientTimeoutError       # 连接超时或请求超时
    ├── HTTPStatusError          # HTTP 4xx/5xx 状态码错误
    └── WebSocketError           # WebSocket 异常基类
        ├── WebSocketDisconnect  # WebSocket 连接断开 (客户端和服务端通用)
        └── WebSocketHandshakeError  # WebSocket 握手失败 (status / url)
```

### 异常捕获

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import (
    ClientError,
    ClientConnectionError,
    ClientTimeoutError,
    HTTPStatusError,
    WebSocketDisconnect,
    WebSocketError,
    WebSocketHandshakeError,
)

# HTTP 请求异常处理
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("无法连接到服务器")
except ClientTimeoutError:
    print("请求超时")
except ClientError as e:
    print(f"请求失败: {e}")

# WebSocket 异常处理
try:
    ws = await client.ws_connect("wss://example.com/ws")
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")
except WebSocketDisconnect as e:
    print(f"连接断开: code={e.code}, reason={e.reason}")
except WebSocketHandshakeError as e:
    print(f"握手失败: status={e.status}, url={e.url}")
except WebSocketError as e:
    print(f"WebSocket 错误: {e}")
```

### 统一捕获

使用 `ClientError` 统一捕获所有 HTTP/WS 客户端请求异常：

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"客户端错误: {e}")
```

### HTTPStatusError

当需要在请求后检查状态码并抛出异常时，可手动使用：

```python
from ErisPulse.Core.Bases.errors import HTTPStatusError

resp = await client.get("https://api.example.com/data")
if resp.status >= 400:
    raise HTTPStatusError(resp.status, await resp.text())
```

## 适配器中使用

适配器可使用全局客户端或自行创建客户端实例发送平台 API 请求：

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases import BaseAdapter
from ErisPulse.Core.Bases.errors import ClientError

class MyAdapter(BaseAdapter):
    async def call_api(self, endpoint, **params):
        try:
            resp = await client.post(
                f"https://api.platform.com/{endpoint}",
                json=params,
                headers={"Authorization": f"Bearer {self.token}"},
            )
            return await resp.json()
        except ClientError as e:
            self.logger.error(f"API 调用失败: {e}")
            raise
```

> 也可通过 `from ErisPulse import sdk` 使用 `sdk.client`，效果相同。

## 最佳实践

1. **优先使用全局客户端**：使用 `from ErisPulse.Core import client` 获取全局单例，便于框架统一管理和监控
2. **使用客户端标准面**：用 `text()` / `json()` / `content` 与 `headers` / `url` 等自有类型访问响应，未来更换底层实现无需修改代码；仅在抽象面表达不了时使用 `raw` 逃生舱
3. **使用 ErisPulse 异常体系**：通过 `sdk.client` 请求时捕获 `ClientError` 而非底层库异常，确保代码不依赖特定 HTTP 库。直接使用底层库的旧代码不受影响
4. **合理设置超时**：根据 API 响应速度设置合理的超时时间，避免长时间阻塞
5. **使用重试机制**：对不稳定的 API 启用重试，提高可靠性
6. **监控请求统计**：通过 `sdk.client.stats` 或 `client.request` 生命周期事件监控请求情况
7. **WebSocket 使用高级方法**：优先使用 `iter_text` / `iter_json` 等高级方法，仅在需要区分消息类型时使用 `iter_messages`；WS/SSE 公共面只使用自有类型与 `ClientError` 家族异常
8. **SSE 使用异步上下文**：用 `async with client.sse(url) as stream` 管理生命周期，提前退出或取消时自动释放连接



### SQL 查询构建器

# SQL 查询构建器

> [!TIP]
> **什么时候需要读这篇**：需要链式 SQL 查询或自定义存储后端时。不需要则跳过，不影响其它功能的使用。


ErisPulse 的 Storage 模块提供链式调用风格的通用 SQL 查询构建器，支持自定义表的创建、查询、更新和删除操作。

## 架构设计

```
Bases/storage.py                    Core/storage.py
┌─────────────────────┐             ┌──────────────────────────┐
│  BaseStorage (ABC)  │◄────────────│  StorageManager          │
│  BaseQueryBuilder   │             │  (backend dispatch:      │
│    (ABC)            │             │   sqlite/mysql/postgres) │
└─────────────────────┘             │  SQLiteQueryBuilder      │
                                    │  AlterTableBuilder       │
                                    └──────────────────────────┘
```

- `BaseStorage` / `BaseQueryBuilder` 是抽象基类，定义统一接口；框架内置 SQLite / MySQL / PostgreSQL 三种实现（自定义后端亦可按此扩展，见[存储后端](storage-backends.md)）
- `StorageManager` 按 `ErisPulse.storage.backend` 配置调度具体后端，默认 SQLite，完全向后兼容

## 导入

```python
from ErisPulse import sdk
# 或
from ErisPulse.Core import storage

# ABC 基类（用于类型标注或自定义实现）
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder
```

## 表管理

### 创建表

```python
sdk.storage.CreateTable("users", {
    "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "name": "TEXT NOT NULL",
    "age": "INTEGER DEFAULT 0",
    "email": "TEXT"
})
```

### 检查表是否存在

```python
if sdk.storage.HasTable("users"):
    print("users 表已存在")
```

### 删除表

```python
sdk.storage.DropTable("users")
```

### 修改表结构

```python
# 添加列
sdk.storage.AlterTable("users").AddColumn("email", "TEXT").Execute()

# 重命名表
sdk.storage.AlterTable("users").RenameTo("members").Execute()

# 链式多个操作
sdk.storage.AlterTable("users") \
    .AddColumn("phone", "TEXT") \
    .AddColumn("address", "TEXT") \
    .Execute()
```

## 链式查询

### 插入数据

```python
# 单行插入（传入字典）
sdk.storage.Table("users").Insert({"name": "Alice", "age": 30}).Execute()

# 批量插入（传入字典列表）
sdk.storage.Table("users").InsertMulti([
    {"name": "Bob", "age": 25},
    {"name": "Charlie", "age": 35},
    {"name": "Dave", "age": 40}
]).Execute()
```

### 查询数据

> **重要**：`Select()` 返回的是 `list[tuple]`（元组列表），不是字典。你需要按列顺序用索引访问。

```python
# 查询所有列
rows = sdk.storage.Table("users").Select().Execute()
# rows: [(1, "Alice", 30), (2, "Bob", 25), ...]

# 查询指定列
rows = sdk.storage.Table("users").Select("name", "age").Execute()
# rows: [("Alice", 30), ("Bob", 25), ...]

# 按索引取值
for row in rows:
    name = row[0]   # "Alice"
    age = row[1]    # 30
```

#### 将元组转为字典

推荐直接在链上调用 `ToDict()`，SELECT 结果自动以字典返回（列名 → 值）：

```python
# ToDict 链：结果为 list[dict]，列名自动取自查询元数据（SELECT * 同样支持）
rows = sdk.storage.Table("users").Select("name", "age").ToDict().Execute()
# rows: [{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}, ...]

for row in rows:
    print(row["name"], row["age"])

# ExecuteOne 同样生效
row = sdk.storage.Table("users").Select("name", "age") \
    .Where("id = ?", 1) \
    .ToDict() \
    .ExecuteOne()
# row: {"name": "Alice", "age": 30} 或 None
```

> `ToDict()` 是链式标记（返回 self）：未调用它的链保持原有 `list[tuple]` 行为，完全向后兼容；`copy()` 会保留该标志。

手动 zip 方式（与 ToDict 等价，适合无法改链的场景）：

```python
columns = ["id", "name", "age"]
rows = sdk.storage.Table("users").Select(*columns).Execute()

# 方式一：循环中 zip
for row in rows:
    record = dict(zip(columns, row))
    print(record["name"], record["age"])

# 方式二：一次性转为字典列表
records = [dict(zip(columns, row)) for row in rows]
```

#### 获取单条记录

```python
row = sdk.storage.Table("users").Select("name", "age") \
    .Where("id = ?", 1) \
    .ExecuteOne()

# row 是 tuple 或 None
if row is not None:
    name = row[0]  # "Alice"
    age = row[1]   # 30
```

### 条件过滤

> `Where(condition, *params)` 支持传入多个参数，对应多个 `?` 占位符。

```python
# 单条件（一个占位符，一个参数）
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ?", 18) \
    .Execute()

# 一个 Where 中使用多个占位符
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ? AND age < ?", 20, 40) \
    .Execute()

# 多次调用 Where（AND 连接）
rows = sdk.storage.Table("users").Select("name") \
    .Where("age > ?", 20) \
    .Where("age < ?", 40) \
    .Execute()
```

### 排序、分页

```python
# 升序
rows = sdk.storage.Table("users").Select("name", "age") \
    .OrderBy("name") \
    .Execute()

# 降序
rows = sdk.storage.Table("users").Select("name") \
    .OrderBy("age", desc=True) \
    .Execute()

# 分页
rows = sdk.storage.Table("users").Select("name") \
    .OrderBy("id") \
    .Limit(10) \
    .Offset(20) \
    .Execute()
```

### 更新数据

```python
# 条件更新
sdk.storage.Table("users") \
    .Update({"age": 31}) \
    .Where("name = ?", "Alice") \
    .Execute()

# 全量更新
sdk.storage.Table("users") \
    .Update({"status": "active"}) \
    .Execute()
```

### 删除数据

```python
# 条件删除
sdk.storage.Table("users") \
    .Delete() \
    .Where("name = ?", "Bob") \
    .Execute()

# 全量删除
sdk.storage.Table("users").Delete().Execute()
```

### 计数与存在性检查

```python
# 计数
count = sdk.storage.Table("users").Count()
count = sdk.storage.Table("users").Where("age > ?", 18).Count()

# 存在性检查
exists = sdk.storage.Table("users").Where("name = ?", "Alice").Exists()
```

## 复用查询条件

使用 `copy()` 深拷贝构建器，复用基础条件：

```python
base = sdk.storage.Table("users").Where("age > ?", 20)

# 基于相同条件查询
rows = base.copy().Select("name").OrderBy("name").Limit(5).Execute()

# 基于相同条件计数
count = base.copy().Count()

# 基于相同条件检查存在性
exists = base.copy().Where("name = ?", "Alice").Exists()
```

## 重置构建器

```python
builder = sdk.storage.Table("users").Select("name").Where("age > ?", 18)
builder.clear()

# 重新构建查询
builder.Select("name", "age").Where("name = ?", "Alice")
rows = builder.Execute()
```

## 事务中使用

链式操作完全支持事务：

```python
# 提交事务
async with sdk.storage.atransaction():
    sdk.storage.Table("users").Insert({"name": "Eve", "age": 22}).Execute()
    sdk.storage.Table("users").Update({"age": 23}).Where("name = ?", "Eve").Execute()

# 回滚示例
try:
    async with sdk.storage.atransaction():
        sdk.storage.Table("users").Delete().Where("name = ?", "Alice").Execute()
        raise Exception("force rollback")
except Exception:
    pass
# Alice 的记录仍然存在
```

## 异步原生 API

2.8.0 起存储层以异步为原生主接口，所有终止方法都有对应的 a 前缀异步版本，
异步 handler 内推荐使用（避免同步兼容层短暂阻塞事件循环）：

```python
# 异步事务
async with sdk.storage.atransaction():
    await sdk.storage.aset("key1", "value1")
    await sdk.storage.aset("key2", {"nested": True})

# 异步链式查询
rows = await sdk.storage.Table("users").Select("name", "age").ToDict().aExecute()
row = await sdk.storage.Table("users").Select("*").Where("id = ?", 1).aExecuteOne()
total = await sdk.storage.Table("users").Where("age > ?", 18).aCount()
exists = await sdk.storage.Table("users").Where("name = ?", "Alice").aExists()

# 异步 KV
await sdk.storage.aset("app.name", "MyApp")
value = await sdk.storage.aget("app.name")
keys = await sdk.storage.aget_all_keys()
```

| 同步（兼容层） | 异步原生 |
|------|------|
| `get` / `set` / `delete` | `aget` / `aset` / `adelete` |
| `get_all_keys` / `clear` | `aget_all_keys` / `aclear` |
| `get_multi` / `set_multi` / `delete_multi` | `aget_multi` / `aset_multi` / `adelete_multi` |
| `transaction()` | `atransaction()` |
| `CreateTable` / `DropTable` / `HasTable` | `aCreateTable` / `aDropTable` / `aHasTable` |
| `Execute` / `ExecuteOne` / `Count` / `Exists` | `aExecute` / `aExecuteOne` / `aCount` / `aExists` |

## 返回值说明

| 操作 | 返回类型 | 说明 |
|------|---------|------|
| `Select().Execute()` | `list[tuple]` | 元组列表，按列顺序排列 |
| `Select().ExecuteOne()` | `tuple \| None` | 单条元组或 None |
| `Insert().Execute()` | `int` | 受影响行数 |
| `InsertMulti().Execute()` | `int` | 插入行数 |
| `Update().Execute()` | `int` | 受影响行数 |
| `Delete().Execute()` | `int` | 受影响行数 |
| `Count()` | `int` | 匹配行数 |
| `Exists()` | `bool` | 是否存在 |

### 返回值处理示例

```python
# Select 返回元组，按索引取值
rows = sdk.storage.Table("users").Select("name", "age").Execute()
first_name = rows[0][0]  # 第一行第一列 name
first_age = rows[0][1]   # 第一行第二列 age

# 推荐：用列名列表 + zip 转为字典，代码更可读
cols = ["name", "age"]
rows = sdk.storage.Table("users").Select(*cols).Execute()
for row in rows:
    d = dict(zip(cols, row))
    print(d["name"], d["age"])

# ExecuteOne 返回单条元组或 None
row = sdk.storage.Table("users").Select("name").Where("id = ?", 1).ExecuteOne()
name = row[0] if row else None

# Insert/Update/Delete 返回受影响行数
affected = sdk.storage.Table("users").Delete().Where("age < ?", 18).Execute()
print(f"删除了 {affected} 条记录")
```

## 参数化查询

所有 WHERE 参数使用 `?` 占位符，参数作为 `Where()` 的后续参数传入（**不是**元组或列表）：

```python
# 正确 ✓ — 多个参数逐一传入
sdk.storage.Table("users").Where("age > ? AND name = ?", 18, "Alice").Execute()

# 正确 ✓ — 多次 Where 调用
sdk.storage.Table("users").Where("age > ?", 18).Where("name = ?", "Alice").Execute()

# 错误 ✗ — 不要传入元组
sdk.storage.Table("users").Where("age > ? AND name = ?", (18, "Alice")).Execute()
# 这会把整个元组当成第一个占位符的值

# 错误 ✗ — 存在 SQL 注入风险
sdk.storage.Table("users").Where(f"name = '{user_input}'").Execute()
```

### Where 参数传递规则

```python
# Where(condition: str, *params: Any)
# params 是可变参数，逐个传入即可

# 单个参数
.Where("name = ?", "Alice")

# 多个参数
.Where("age > ? AND age < ?", 18, 60)

# LIKE 查询
.Where("name LIKE ?", "A%")

# IN 查询（需要手动构造占位符）
.Where("name IN (?, ?, ?)", "Alice", "Bob", "Charlie")
```

## 自定义存储后端

2.8.0 起抽象层以**异步方法为原生契约**：继承 `BaseStorage` 实现异步抽象方法，
同步 `get/set/Execute` 等由基类自动桥接提供：

```python
from ErisPulse.Core.Bases.storage import BaseStorage, BaseQueryBuilder

class MyQueryBuilder(BaseQueryBuilder):
    async def aExecute(self):
        # 实现具体执行逻辑
        ...

    async def aExecuteOne(self):
        ...

    async def aCount(self):
        ...

    async def aExists(self):
        ...


class MyStorage(BaseStorage):
    async def aget(self, key, default=None):
        ...

    async def aset(self, key, value):
        ...

    # 实现其他异步抽象方法与事务连接 hook ...
    def Table(self, table_name):
        return MyQueryBuilder(self, table_name)
```

> [!TIP]
> 若不想实现事务连接路由（`conn` 关键字参数），保持类属性
> `_SUPPORTS_CONN_ROUTING = False`（默认）即可，事务功能仍可用（隔离性受限）。
> 纯 SQL 后端可直接继承 `Core/Bases/sql_base.py` 的 `SQLStorageBase` +
> `SQLQueryBuilder`，只需提供连接管理与方言执行漏斗，详见
> [存储后端](storage-backends.md)。



### 路由系统

# 路由管理器

> [!TIP]
> **什么时候需要读这篇**：需要 HTTP / WebSocket / SSE 路由（含连接池广播）时。不需要则跳过，不影响其它功能的使用。


ErisPulse 路由管理器提供统一的 HTTP、WebSocket 和 SSE 路由管理，支持多适配器路由注册和生命周期管理。路由、请求、WebSocket/SSE 与响应均通过 ErisPulse 自有抽象层表达（后端无关），边界层负责翻译到当前 web 栈（当前为 FastAPI + Uvicorn）。

## 概述

路由管理器的主要功能：

- **装饰器路由**：支持 `@http` / `@get` / `@post` / `@put` / `@delete` / `@ws` / `@sse` 装饰器快捷注册
- **自动注入**：路由处理器无需导入 FastAPI 类型，框架自动注入抽象对象
- **响应抽象**：处理器返回 ErisPulse 自有响应类（JSON / 文本 / HTML / 重定向 / 文件 / 流），后端无关、统一翻译
- **路由分组**：支持带前缀和版本号的 `RouteGroup`
- **路由中间件**：支持 glob 模式匹配的请求拦截
- **速率限制**：内置滑动窗口限流
- **CORS 支持**：一键开启跨域资源共享
- **安全头**：自动添加安全响应头
- **自动文档**：基于 OpenAPI 的交互式文档
- **WebSocket 支持**：完整的 WebSocket 连接管理、自定义认证和生命周期钩子
- **生命周期集成**：与 ErisPulse 生命周期系统深度集成
- **SSL/TLS 支持**：支持 HTTPS 和 WSS 安全连接
- **主页入口**：支持模块在根路由 `/` 注册快捷入口按钮，支持国际化

## 抽象类型

ErisPulse 提供了服务端抽象类型，使模块无需直接依赖底层 web 框架：

| 抽象类型 | 说明 |
|---------|------|
| `HttpRequest` | HTTP 请求封装（后端无关，`.raw` 为逃生舱） |
| `WebSocketConnection` | 服务端 WebSocket 连接抽象（自有收发方法 / 载荷模型 / 生命周期钩子） |
| `WebSocketDisconnect` | WebSocket 断开异常（自有异常体系，属性 `code` / `reason`） |
| `WSMessage` | WebSocket 消息载荷模型（`TEXT` / `BINARY` / `CLOSE` / `ERROR`） |
| `WebSocketCloseCode` | WebSocket 关闭码常量（`NORMAL` / `GOING_AWAY` / `POLICY_VIOLATION` / `INTERNAL_ERROR` 等） |
| `ClientAddress` | 客户端地址（`host` / `port`） |
| `ConnectionState` | 连接级状态存储（属性与字典访问） |
| `SseEmitter` | SSE 事件发送器（后端无关，`request` 为 `HttpRequest \| None`） |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | JSON / 纯文本 / HTML 响应语义模型 |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | 重定向 / 文件 / 流式响应语义模型 |

> `WebSocketConnection` 继承自 `WebSocketConnectionBase`，与客户端 WebSocket (`ClientWebSocket`) 共享相同的 send/receive/iter/close 接口。客户端和服务端 WebSocket 可以使用相同的业务逻辑代码。
>
> 请求、WebSocket 与 SSE 的公共契约全部为 ErisPulse 自有类型；底层原生对象仅通过 `.raw` 访问，或由处理器标注原生 `fastapi.WebSocket` / 返回原生 `fastapi.Response` 时透传。这些原生透传均为**逃生舱**（非稳定契约），业务代码应优先使用自有抽象类型。

### 响应模型（后端无关）

路由处理器可直接返回 ErisPulse 自有响应类（从根包导入），由路由边界统一翻译为当前 web 栈响应；公共契约不依赖任何具体 web 框架的响应类型。所有响应类共用 `status_code`（默认 200）、`headers`（`dict[str, str]`）与 `media_type` 字段。

| 响应类 | 构造参数 | 说明 |
|--------|---------|------|
| `JsonResponse` | `content, status_code=200, headers=None` | JSON 数据，默认 `application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | 纯文本，默认 `text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTML 文本，默认 `text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | 重定向，默认 307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | 文件响应，可指定下载文件名 |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | 流式响应，同步/异步字节迭代器均可 |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | 原始字节响应基类（`ErisPulse.Core.Bases.HttpResponse`） |

```python
from ErisPulse import (
    JsonResponse,
    TextResponse,
    HtmlResponse,
    RedirectResponse,
    FileResponse,
    StreamResponse,
)

@router.get("/json")
async def get_json():
    return JsonResponse({"ok": True}, status_code=200, headers={"X-Custom": "1"})

@router.get("/text")
async def get_text():
    return TextResponse("plain text")

@router.get("/page")
async def get_page():
    return HtmlResponse("<h1>Hello</h1>")

@router.get("/old")
async def old_path():
    return RedirectResponse("/new", status_code=307)

@router.get("/file")
async def download():
    return FileResponse("/srv/files/report.pdf", filename="report.pdf")

@router.get("/stream")
async def stream():
    async def gen():
        yield b"chunk1"
        yield b"chunk2"
    return StreamResponse(gen(), media_type="application/octet-stream")
```

> 状态码、响应头与媒体类型在边界翻译时原样保留；`FileResponse` / `StreamResponse` 由当前 web 栈的对应传输实现承载。

## 装饰器路由（推荐）

### 注册形态：单参（推荐）与双参

装饰器路由支持两种形态，**推荐单参**——与命令 / 事件触发器一致，命名空间自动归属当前模块：

```python
from ErisPulse import router

# 单参（推荐）：自动归属 模块名/hello → 实际路径 /my_module/hello
@router.get("/hello")
async def hello():
    return {"ok": True}

# 单参 WebSocket：@ws("chat") → /my_module/chat
@router.ws("chat")
async def chat(ws):
    ...

# 双参：显式指定模块名（规则不变，跨模块/工具代码注册时使用）
@router.get("other_module", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]
> 单参形态要求在模块/适配器**加载上下文**中注册（加载期框架已注入归属）；
> 在无归属上下文处调用会抛 `ValueError` 并提示显式传入模块名。

### HTTP 装饰器

```python
from ErisPulse import router, HttpRequest

# 也可显式标注抽象类型
@router.post("/data")
async def post_data(request: HttpRequest):
    data = await request.json()
    return {"received": data}

@router.put("/data/{item_id}")
async def update_data(request):
    return {"updated": True}

@router.delete("/data/{item_id}")
async def delete_data(request):
    return {"deleted": True}
```

> **自动注入规则**：当处理器第一个参数名为 `request` 或 `req` 且无 FastAPI 类型注解时，框架自动注入 `HttpRequest`。无参数或非请求参数名的处理器不受影响。

#### 响应返回约定（2.10+）

处理器可返回自有响应对象、元组约定或 `respond()` 帮助函数，边界层统一翻译：

```python
from ErisPulse import JsonResponse, TextResponse, respond

# 直接返回自有响应对象（推荐）
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# 元组约定：按 body 类型智能落型
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → 文本响应；bytes/bytearray → 原始字节响应；dict/list → JSON 响应
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# respond() 返回自有 JsonResponse，message 仅合并进 dict 响应体
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **元组约定**：`(body, status_code)` / `(body, status_code, headers)`；`str` → `TextResponse`、`bytes` / `bytearray` → 原始字节 `HttpResponse`、`dict` / `list` → `JsonResponse`，其余类型按 JSON 处理
- **裸返回**：dict / str 保持既有原生行为不变
- **原生透传**：返回当前 web 栈的原生 `Response` 对象时原样透传，作为**逃生舱**（非稳定契约，优先使用自有响应类）

路径 / 查询参数直接用 FastAPI 原生注解即可（`item_id: int`、`page: int = 1`），
中间件见[路由中间件](#路由中间件)一节。

### WebSocket 装饰器

```python
from ErisPulse import (
    WebSocketConnection,
    WebSocketDisconnect,
    WebSocketCloseCode,
    WSMessage,
)

# 基本 WebSocket（单参形态）：显式捕获自有断开异常
@router.ws("ws")
async def websocket_handler(ws: WebSocketConnection):
    while True:
        try:
            msg = await ws.receive_text()
        except WebSocketDisconnect as e:
            print(f"断开: code={e.code}, reason={e.reason}")
            break
        await ws.send_text(f"Echo: {msg}")

# 带生命周期钩子的 WebSocket
@router.ws("/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_disconnect(ws, reason="unknown"):
        print(f"用户断开: {reason}")

    @ws.on_error
    async def on_error(ws, error=""):
        print(f"连接错误: {error}")

    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# 自有消息载荷模型：按类型分发文本 / 二进制 / 关闭事件
@router.ws("/ws/room")
async def room(ws: WebSocketConnection):
    async for msg in ws.iter_messages():
        if msg.type == WSMessage.TEXT:
            await ws.send_text(msg.data)
        elif msg.type == WSMessage.BINARY:
            await ws.send_bytes(msg.data)
    print(f"连接已关闭: code={ws.close_code}, reason={ws.close_reason}")

# 主动关闭：关闭码使用自有常量
@router.ws("/ws/guarded", auto_accept=False)
async def guarded(ws: WebSocketConnection):
    if ws.query_params.get("token") != "secret":
        await ws.close(code=WebSocketCloseCode.POLICY_VIOLATION, reason="denied")
        return
    await ws.accept()

# 带认证的 WebSocket（令牌从环境变量读取，勿在代码中硬编码）
import os

async def ws_auth(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    expected = os.environ.get("ERISPULSE_WS_TOKEN", "")
    return bool(expected) and token == expected

@router.ws("secure_ws", auth_handler=ws_auth)
async def secure_ws_handler(ws):
    while True:
        data = await ws.receive_text()
        await ws.send_text(f"Echo: {data}")
```

`WebSocketConnection` 的公共属性与状态：

| 属性 / 方法 | 类型 | 说明 |
|-------------|------|------|
| `ws.url` / `ws.base_url` | `str` | 连接 URL / 基础 URL |
| `ws.headers` | `HttpHeaders` | 请求头（只读、大小写不敏感） |
| `ws.query_params` / `ws.path_params` / `ws.cookies` | `dict` | 查询参数 / 路径参数 / Cookie |
| `ws.client` | `ClientAddress \| None` | 客户端地址（`host` / `port`） |
| `ws.state` | `ConnectionState` | 连接级状态（属性与字典读写） |
| `ws.closed` / `ws.close_code` / `ws.close_reason` | `bool` / `int \| None` / `str \| None` | 连接关闭状态与关闭原因 |
| `receive_text` / `receive_bytes` / `receive_json` | `str` / `bytes` / `dict` | 语义接收；断开时抛出 `WebSocketDisconnect` |
| `receive_message` / `iter_messages` | `WSMessage` | 自有载荷模型接收（`TEXT` / `BINARY` / `CLOSE` / `ERROR`） |
| `send_text` / `send_bytes` / `send_json` | `None` | 语义发送 |
| `close(code=1000, reason=None)` | `None` | 关闭连接，默认校验归属权限 |
| `accept(subprotocol=None, headers=None)` | `None` | 接受连接 |
| `ws.raw` | `object` | 底层原生对象（逃生舱，非稳定契约） |

> **注意**：WebSocket 处理器和认证处理器也支持自动注入。无需参数注解即可获得 `WebSocketConnection`；仅在逃生舱场景才标注原生 WebSocket 类型（如 `fastapi.WebSocket`，非稳定契约），推荐始终使用抽象类型。

### SSE（Server-Sent Events）

```python
from ErisPulse import HttpRequest, SseEmitter

@router.sse("/events")
async def event_stream(sse: SseEmitter):
    await sse.send({"msg": "hello"}, event="update")
    await sse.close()

# 处理器第一参声明 request / HttpRequest 时注入 HttpRequest
@router.sse("/logs")
async def log_stream(request: HttpRequest, sse: SseEmitter):
    token = request.query_params.get("token")
    # sse.request 与会话请求同为 HttpRequest 抽象
    client_token = sse.request.query_params.get("token")
    await sse.send(f"token={token == client_token}", event="log")
```

`SseEmitter` 公共面只使用自有类型（`request` 为 `HttpRequest | None`）：

| 方法 / 属性 | 说明 |
|-------------|------|
| `sse.send(data, event=None, id=None, retry=None)` | 发送 SSE 事件；非 `str` 的 `data` 自动 JSON 序列化 |
| `sse.close(force=False)` | 关闭 SSE 连接（默认校验归属权限，可多次调用） |
| `sse.closed` | 连接是否已关闭 |
| `sse.request` | 客户端请求抽象（`HttpRequest \| None`，可读取查询参数、请求头等） |

### 连接自动登记（连接池，2.10+）

`@ws` / `@sse` 建立的连接**默认自动登记**进框架连接池（`track=False` 可关闭）：
handler 内 `ws.id` / `ws.join_group(...)` 可用，任意模块可
`connections.list(namespace=...)` 查看本模块连接、向分组广播。
详见[连接池与广播](connections.md)。

## 传统注册方式

```python
async def hello_handler(request):
    return {"message": "Hello World"}

# 基本注册
router.register_http_route(
    module_name="my_module",
    path="/hello",
    handler=hello_handler,
    methods=["GET"],
)

# 带限流和文档信息
router.register_http_route(
    module_name="my_module",
    path="/api/data",
    handler=data_handler,
    methods=["POST"],
    rate_limit="10/minute",
    summary="数据接口",
    tags=["API"],
)
```

### WebSocket 注册

```python
from ErisPulse.Core import WebSocketConnection

async def websocket_handler(ws: WebSocketConnection):
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# 基本注册
router.register_websocket(
    module_name="my_module",
    path="/ws",
    handler=websocket_handler,
)

# 带认证的注册（推荐）
async def auth_handler(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    return token == "secret"

router.register_websocket(
    module_name="my_module",
    path="/secure_ws",
    handler=websocket_handler,
    auth_handler=auth_handler,
)
```

**参数说明：**

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `module_name` | 模块名称（必须） | - |
| `path` | WebSocket 路径 | - |
| `handler` | 处理函数 | - |
| `auth_handler` | 认证函数，返回 `False` 会自动关闭连接 | `None` |
| `auto_accept` | 是否自动 `accept()` | `True` |

> **推荐**：使用 `auth_handler` 进行连接确认，而非关闭 `auto_accept`。仅在你需要完全控制连接流程时才设置 `auto_accept=False`。

## WebSocket 生命周期钩子

`WebSocketConnection` 提供了断开连接和错误的回调注册，无需手动 try/catch：

```python
from ErisPulse.Core import WebSocketConnection

@router.ws("my_module", "/ws")
async def my_ws(ws: WebSocketConnection):
    # 装饰器方式注册
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"断开原因: {reason}")

    # 也可直接调用
    async def on_err(ws, error=""):
        print(f"错误: {error}")
    ws.on_error(on_err)

    # 正常业务逻辑
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")
```

## 路由分组

```python
# 创建带前缀的路由组
group = router.group("my_module", prefix="/v1")

@group.get("/users")
async def list_users(request):
    return {"users": []}

@group.post("/users")
async def create_user(request):
    return {"created": True}

# 实际路径: /my_module/v1/users
```

## 路由中间件

中间件支持 glob 模式匹配路径，按参数自动区分前置 / 后置：参数中含名为 `response` 的项（且参数数 ≥ 2）即为后置中间件，否则为前置中间件。

```python
from ErisPulse import JsonResponse

# 前置中间件：(request) -> request | Response
# 返回 Response（自有响应类或原生响应）即短路：后续中间件与处理器不再执行
@router.middleware("/my_module/*")
async def auth_middleware(request):
    if not request.headers.get("Authorization"):
        return JsonResponse({"error": "Unauthorized"}, status_code=401)
    return request

# 后置中间件：(request, response) -> response
# 返回 Response（自有响应类或原生响应）即替换响应；返回 None 表示保持原响应
@router.middleware("/my_module/admin/*")
async def admin_middleware(request, response):
    return response
```

执行顺序：全局前置 → 路由前置 → 处理器 → 路由后置（逆序）→ 全局后置（逆序）。

## 请求关联 ID（X-Request-ID）

从 2.7.0 起，每个 HTTP 请求都会携带一个 `X-Request-ID` 关联 ID，用于日志 / 链路追踪串联：

- **生成规则**：优先沿用客户端传入的 `X-Request-ID` 请求头（分布式追踪场景）；否则自动生成 UUID
- **响应头**：响应会回写 `X-Request-ID`，方便客户端把请求与日志对应
- **生命周期事件**：`server.request` 与 `server.response` 事件数据中新增 `request_id` 字段

```python
# 在模块中监听请求事件，按 request_id 串联请求-响应
@sdk.lifecycle.on("server.request")
async def on_request(data):
    print(f"[{data['request_id']}] {data['method']} {data['path']}")

@sdk.lifecycle.on("server.response")
async def on_response(data):
    print(f"[{data['request_id']}] -> {data['status_code']}")
```

客户端可自定义 ID 以便跨服务追踪：

```bash
curl -H "X-Request-ID: my-trace-id" http://localhost:8080/my_module/health
```

## 速率限制

使用滑动窗口算法对路由进行限流：

```python
@router.get("my_module", "/limited", rate_limit="10/minute")
async def limited_endpoint(request):
    return {"ok": True}

@router.post("my_module", "/submit", rate_limit="5/minute")
async def submit_data(request):
    return {"submitted": True}
```

速率限制格式：`{次数}/{时间窗口}`，如 `10/minute`、`100/hour`。

## CORS 配置

```python
router.setup_cors(
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

也可通过 `config.toml` 配置：

```toml
[router.cors]
allow_origins = ["https://example.com"]
allow_methods = ["GET", "POST"]
allow_headers = ["*"]
```

## 安全头

```python
router.setup_security_headers()
```

自动添加 `X-Content-Type-Options`、`X-Frame-Options`、`X-XSS-Protection` 等安全头。

也可通过 `config.toml` 配置：

```toml
[router.security]
enabled = true
```

## 自动文档

Router 默认启用 OpenAPI 交互式文档：

```python
# 禁用文档
router.disable_docs()

# 自定义文档信息
router.set_docs_info(
    title="My API",
    description="API 文档",
    version="1.0.0"
)
```

## 路径处理

路由路径会自动添加模块名称作为前缀，避免冲突：

```python
# 注册路径 "/api" 到模块 "my_module"
# 实际访问路径为 "/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]
> 路由路径（含模块名前缀）**大小写敏感**。注册时的模块名是什么大小写，实际路径就是什么大小写：模块名为 `Test` 时注册 `/api` 的实际路径是 `/Test/api`，访问 `/test/api` 将返回 404。

## 系统路由

路由管理器自动提供以下系统路由：

### 健康检查

```
GET /health
# 返回:
{"status": "ok", "service": "ErisPulse Router"}
```

### 根页面

```
GET /
# 返回 ErisPulse 品牌页
```

根路由 `/` 显示 ErisPulse 品牌页面，自动检测 Dashboard 可用性并添加入口按钮。

## 主页入口

路由管理器允许外部模块在根路由 `/` 上注册快捷入口按钮，方便用户快速访问各模块的管理页面。

### 注册入口

```python
# 简单注册
router.register_home_entry(
    name="我的面板",
    url="/mymodule/admin",
)

# 带图标的注册（SVG）
router.register_home_entry(
    name="控制台",
    url="/console",
    icon_svg='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 17l6-6-6-6"/><path d="M12 19h8"/></svg>',
)

# 支持国际化的注册（项目 i18n 字典格式）
router.register_home_entry(
    name={"i18n": "mymodule.home.entry", "default": "我的面板"},
    url="/mymodule/admin",
)
```

**参数说明：**

| 参数 | 类型 | 说明 | 必填 |
|------|------|------|------|
| `name` | `str` / `dict` | 按钮显示文本；传入 `{"i18n": "key", "default": "文本"}` 字典时使用国际化 | 是 |
| `url` | `str` | 按钮链接地址 | 是 |
| `icon_svg` | `str` | 可选 SVG 图标标记 | 否 |

### Dashboard 自动注册

当检测到 `sdk.Dashboard` 可用时，路由管理器自动在入口列表首位添加 Dashboard 按钮，无需手动注册。

## 生命周期集成

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("server.start")
async def on_server_start(event):
    print(f"服务器已启动: {event['data']['base_url']}")

@lifecycle.on("server.stop")
async def on_server_stop(event):
    print("服务器正在停止...")
```

## 请求对象高阶属性

`HttpRequest` 除 `method` / `query` / `headers` / `json` / `body` 基础面外，
还透出高阶能力（鉴权中间件、断连感知长任务常用）：

| 属性 / 方法 | 说明 |
|-------------|------|
| `request.session` | 会话 dict（需会话中间件支持），跨请求保持 |
| `request.auth` | 认证信息（认证中间件写入） |
| `request.user` | 当前用户对象（认证中间件写入） |
| `request.url_for(name, **params)` | 反向路由：按路由名生成 URL |
| `await request.is_disconnected()` | 客户端是否已断连（SSE / 长任务轮询退出用） |
| `request.raw` | 底层 Starlette 请求对象（逃生舱，见下节兼容性说明） |

## 逃生舱：router.app 与原生对象

`router.app` 直接暴露底层 FastAPI 应用实例（惰性创建，首次访问加载 web
栈并注册核心路由），覆盖装饰器表达不了的场景——挂载子应用、全局中间件、
接入当前 web 生态：

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # 依赖当前 FastAPI/Starlette 原生能力
```

> [!WARNING]
> **兼容性边界**：`router.app`、`.raw` 属性（`request.raw` / `ws.raw` / `sse.request.raw`）、
> 处理器标注原生 WebSocket 类型（`fastapi.WebSocket`）以及直接返回原生 `fastapi.Response`
> 都是逃生舱而非稳定契约——拿到的是当前 web 栈（FastAPI/Starlette）的实例/响应。
> 框架日后若迁移底层 web 实现，依赖 `app` 内部结构（中间件顺序、Starlette 特定 API）
> 或原生类型构造的代码会遇到**破坏性变更**。优先使用 `@router.http` / `HttpRequest` /
> `WebSocketConnection` / `SseEmitter` 与自有响应类（`JsonResponse` / `TextResponse` 等）
> 抽象层，把原生调用的使用收敛在模块的独立适配层里——迁移时只需改一处。

## 最佳实践

1. **优先使用抽象类型**：使用 `HttpRequest` / `WebSocketConnection` / `SseEmitter` / `WSMessage` / `WebSocketCloseCode` 与自有响应类（`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`），避免硬依赖底层框架
2. **利用自动注入**：处理器第一个参数命名为 `request` 或 `req`，无需任何类型注解即可获得 `HttpRequest`
3. **单参形态优先**：模块加载上下文中优先单参形态（自动归属命名空间）；跨模块/工具代码注册时显式传模块名
4. **使用路由分组**：对同一模块的多个路由使用 `group()` 组织
5. **安全性考虑**：为敏感操作实现认证机制和安全头
6. **合理限流**：对高频接口设置速率限制
7. **使用生命周期钩子与自有异常**：通过 `@ws.on_disconnect` / `@ws.on_error` 处理 WebSocket 生命周期，收发断开统一捕获 `WebSocketDisconnect`
8. **逃生舱收敛使用**：`router.app` / `.raw` / 原生类型标注 / 原生响应透传仅在抽象层表达不了时使用，并把依赖收敛到单点，降低框架底层迁移时的适配面



### 生命周期管理

# 生命周期管理

> [!TIP]
> **什么时候需要读这篇**：需要订阅框架生命周期事件（启动 / 加载 / 状态变化）时。不需要则跳过，不影响其它功能的使用。

> **读完你会知道**：生命周期事件的注册 / 触发 / 定向传播机制，四套触发 API 的
> 差异与选用，以及框架预埋的全部钩子断点（core / module / adapter / server / message
> 等）各自的数据格式。
>
> **本篇不涉及**：模块自身要实现的生命周期方法（`on_load` / `on_unload`，见
> [模块开发指南](../developer-guide/modules/getting-started.md)）；启动链路各阶段的
> 来龙去脉（见[启动流程与手动控制](startup.md)）。


想在模块加载失败、配置被修改、消息发出、命令执行这些节点上收到通知并执行自己的
逻辑（审计、统计、告警、联动），订阅框架生命周期事件即可——框架在每个关键节点
预埋了钩子断点，`@sdk.lifecycle.on("事件名")` 一行接入，本文末尾附全部断点一览。

系统支持三种触发方式：
- `await lifecycle.emit("event", data)` — 精简版，传递任意数据（`to="Owner"` 时定向投递）
- `lifecycle.emit_sync("event", data)` — 同步版（用于非异步上下文）
- `await lifecycle.submit_event("event", ...)` — 兼容旧版，自动构建标准事件格式

## 事件处理机制

### 注册处理器

```python
from ErisPulse import sdk

# 装饰器模式
@sdk.lifecycle.on("module.load")
async def on_module_load(data):
    print(f"模块加载: {data}")

# 编程式注册
sdk.lifecycle.register("module.load", on_module_load, priority=10)

# 取消注册
sdk.lifecycle.unregister("module.load", on_module_load)

# 按所有者批量取消注册（模块/适配器卸载时框架自动调用）
removed = sdk.lifecycle.unregister_by_owner("MyModule")
print(f"清理了 {removed} 个生命周期钩子")
```

### 优先级

处理器支持 `priority` 参数，数值越大越先执行（与模块加载器一致）：

```python
@sdk.lifecycle.on("adapter.event.receive", priority=10)  # 最先执行
async def first_handler(data):
    pass

@sdk.lifecycle.on("adapter.event.receive", priority=0)  # 后执行
async def second_handler(data):
    pass
```

### 点式结构事件

触发具体事件时，也会触发其父级事件：
- 触发 `module.load` 时，也会触发 `module`
- 触发 `adapter.event.receive` 时，也会触发 `adapter.event` 和 `adapter`

### 通配符

注册 `*` 捕获所有事件：

```python
@sdk.lifecycle.on("*")
async def on_anything(data):
    print(f"收到事件: {data}")
```

### 定向传播（emit to=）

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

`emit()` 指定 `to` 参数后进入定向传播：事件只分发给以该拥有者（owner）身份注册的
处理器（模块在 `on_load` 内注册的钩子自动归属本模块），其它模块与通配符 `*`
处理器不感知。

```python
# 投递方：事件只投给 Chat 模块注册的钩子
await sdk.lifecycle.emit("message_received", {"text": "hi"}, to="Chat")

# 订阅方（Chat 模块内）：注册同名钩子，owner 在注册时自动记录
@sdk.lifecycle.on("message_received")
async def on_message_received(data): ...

@sdk.lifecycle.on("message")   # 点式父级前缀同样生效（按 owner 过滤）
async def on_any(data): ...
```

- 目标 owner 无已注册钩子 → 事件**不被消费**（可用 `has_handlers()` 提前探测）
- `data` 为 dict 时自动携带 `_trace_id`（不覆盖已有值）
- `emit_sync` / `submit_event` 同样支持 `to=` 参数
- 模块间通信的三层模型（RPC / 定向 / 广播）见
  [模块间通信](module-communication.md)

### 一次性注册（once）

从 2.7.0 起，`lifecycle.once()` 注册的处理器在**触发一次后自动注销**，适合"首次就绪"这类一次性钩子：

```python
@sdk.lifecycle.once("core.init.complete")
async def on_first_ready(data):
    print("首次就绪，后续不再触发")
```

- 与 `on()` 同优先级参数语义（`priority` 数值越大越先执行）
- 自动注销，无需手动 `unregister`
- 同步/异步处理器均支持

### 监听者查询（has_handlers）

热路径短路场景可先用 `has_handlers()` 判断是否有监听者，避免无谓的事件遍历与任务调度：

```python
if sdk.lifecycle.has_handlers("message.sending"):
    await sdk.lifecycle.emit("message.sending", send_ctx)
```

- 覆盖**精确事件名、通配符 `*`、父级事件**三种匹配
- 无任何监听者时返回 `False`，可安全跳过 `emit`

## 钩子断点一览

一条消息从平台进入框架到处理完成的典型生命周期事件时序：

```mermaid
sequenceDiagram
    participant P as 平台
    participant A as 适配器
    participant F as 框架核心
    participant M as 模块处理器

    P->>A: 原生事件到达
    A->>F: adapter.event.receive（最早期）
    F->>F: event.pre_process（处理器执行前）
    F->>M: 分发到处理器（命令/消息/通知等）
    M->>M: command.matched / command.executed
    M->>F: event.reply()
    F->>F: message.sending（发送前）
    F->>A: SendDSL 发送
    A->>P: 发送到平台
    A->>F: message.sent（发送完成）
    F->>F: adapter.event.dispatched（分发完成）
```

框架内置了以下钩子断点，用户可以通过 `@sdk.lifecycle.on()` 监听任意断点实现自定义逻辑。

### 核心初始化

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `core.init.start` | SDK 初始化开始 | `{}` |
| `core.init.stage` | 初始化各阶段开始（后台发射） | `{"stage": str}`，取值 `discovery` / `adapter_register` / `adapter_start` / `module_register` / `module_init` / `adapter_start_deferred` / `router_start` |
| `core.init.complete` | SDK 初始化完成 | `{"duration": float, "success": bool, "stages": {stage: float}, "adapters": {"enabled": [str], "disabled": [str]}, "modules": {"enabled": [str], "disabled": [str]}, "error": str(仅失败时)}` |
| `core.uninit.complete` | SDK 反初始化完成 | `{"duration": float, "success": bool, "adapters_closed": int, "modules_unloaded": int, "module_properties_cleared": int, "module_properties_to_clear": [str], "error": str(仅失败时)}` |

**示例：启动进度展示**

```python
@sdk.lifecycle.on("core.init.stage")
def show_stage(data):
    print(f"[启动] 进入阶段: {data['stage']}")
```

### 配置变更

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `config.set` | 配置项被修改 | `{"key": str, "old_value": Any, "new_value": Any}` |
| `config.updated` | 外部编辑 config.toml 后检测到整树变更 | `{"old_config": dict, "new_config": dict, "config_file": str}` |

**示例：配置审计**

```python
@sdk.lifecycle.on("config.set")
def audit_config(data):
    print(f"[审计] {data['key']}: {data['old_value']} -> {data['new_value']}")
```

### 模块生命周期

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `module.register` | 模块类注册到管理器 | `{"module_name": str, "success": bool}` |
| `module.load` | 模块加载完成（实例化成功）；失败时 payload 额外携带 `"error": str, "traceback": str`（失败现场亦可经 `module.last_error(名字)` 查询） | `{"module_name": str, "success": bool}` |
| `module.init` | 模块初始化完毕（含懒加载） | `{"module_name": str, "success": bool}` |
| `module.before_unload` | 卸载流水线第一步（先于 `on_unload` 与资源回收；模块实例钩子 `on_before_unload` 同步触发） | `{"module_name": str, "reason": str}`；`reason` 取值：`unload` / `reload` / `disable` / `cascade` / `dormant` |
| `module.sleep` | 模块归眠完成（懒加载休眠：资源已释放，访问时自动唤醒） | `{"module_name": str, "success": bool}` |
| `module.unload` | 模块卸载或禁用（`disable` 与 `unload` 对等通知依赖方，`on_dependency_lost` 契约含"禁用"） | `{"module_name": str, "success": bool, "reason": str}`；`reason` 取值：`unload` / `reload` / `disable` / `cascade` / `dormant` |
| `module.rollback` | 热重载失败回滚完成（快照恢复 + 重放旧实例 `on_load` 之后） | `{"module_name": str, "success": bool}`；`success` 表示重放 `on_load` 是否成功（False 时旧实例停留在已收尾态） |
| `module.reload` | 模块热重载完成（含级联重载依赖者） | `{"module_name": str, "success": bool, "full": bool, "duration_ms": int}`；单模块额外携带 `"identity_changed": bool`（False = 进程内可能仍运行旧代码，如 C 扩展缓存）与 `"version_old": str, "version_new": str`；全量重载（`reload_all`）时 `module_name` 为 `"All"`，payload 额外携带 `"results": dict[str, bool]` |

> **模块实例钩子 `on_before_unload`**：与 `module.before_unload` 事件对应的可选生命周期方法——`event["reason"]` 标注来意，适合在资源释放前把状态保存到 `sdk.storage`，唤醒 / 重载后在 `on_load` 中恢复（懒加载休眠的状态接续即基于此）。钩子失败仅告警，不阻塞卸载流程。

### 适配器生命周期

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `adapter.load` | 适配器注册完成 | `{"platform": str, "success": bool}` |
| `adapter.reload` | 适配器代码级热重载完成 | `{"adapter_name": str, "success": bool, "full": bool, "duration_ms": int, "identity_changed": bool, "version_old": str, "version_new": str, "was_started": bool, "source": str}`；`identity_changed=False` = 进程内可能仍运行旧代码 |
| `adapter.rollback` | 适配器热重载失败回滚完成（恢复旧注册态之后） | `{"adapter_name": str, "replayed": bool, "success": bool}`；`replayed=True` 表示已重放旧实例的 `start()`，`success` 表示重放是否成功 |
| `adapter.start` | 适配器启动 | `{"platforms": [str]}` |
| `adapter.status.change` | 适配器状态变化 | `{"platform": str, "status": str, "retry_count": int, "error": str(仅失败时)}`；status 完整取值：`starting` / `started` / `start_failed` / `stopping` / `stopped` / `stop_failed` / `skipped-dependency` / `disabled` |
| `adapter.stop` | 适配器关闭 | `{"platforms": [str]}` |
| `adapter.stopped` | 适配器关闭完成 | `{"platforms": [str]}` |
| `adapter.bot.online` | Bot 上线 | `{"platform": str, "bot_id": str, "info": dict, "status": str}` |
| `adapter.bot.offline` | Bot 下线 | `{"platform": str, "bot_id": str, "status": str}` |

### 事件接收与处理

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `adapter.event.receive` | 收到外部平台事件（最早期） | `{"platform": str, "event_type": str, "raw_event_type": str}` |
| `adapter.event.blocked` | 中间件否决事件（返回 `False`，事件被丢弃不进入任何处理器） | `{"middleware": str, "platform": str, "event_type": str, "detail_type": str, "event": dict, "_trace_id": str}` |
| `adapter.event.dispatched` | 事件分发完成 | `{"platform": str, "event_type": str, "raw_event_type": str, "onebot_handlers_count": int}` |
| `event.pre_process` | 事件处理器开始执行前 | `{"event_type": str, "platform": str, "detail_type": str}` |

**示例：事件统计**

```python
event_counter = {}

@sdk.lifecycle.on("adapter.event.receive")
def count_events(data):
    platform = data["platform"]
    event_counter[platform] = event_counter.get(platform, 0) + 1

@sdk.lifecycle.on("adapter.event.dispatched")
def log_unhandled(data):
    if data["onebot_handlers_count"] == 0:
        print(f"[未处理] {data['platform']}/{data['event_type']}")
```

### 消息发送

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `message.sending` | 消息即将发送 | `{"platform": str, "method": str, "detail_type": str, "target_id": str, "bot_id": str}` |
| `message.sent` | 消息发送完成 | `{"platform": str, "method": str, "detail_type": str, "target_id": str, "bot_id": str}` |

**示例：消息发送审计**

```python
@sdk.lifecycle.on("message.sending")
def log_sending(data):
    print(f"[发送] -> {data['platform']}/{data['detail_type']}/{data['target_id']} via {data['method']}")
```

### 命令系统

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `command.matched` | 命令被匹配并即将执行 | `{"command": str, "args": list[str], "platform": str, "user_id": str}` |
| `command.executed` | 命令执行完成 | `{"command": str, "args": list[str], "platform": str, "user_id": str, "success": bool, "error": str(仅失败时)}` |

**示例：命令统计**

```python
@sdk.lifecycle.on("command.matched")
def count_commands(data):
    print(f"[命令] /{data['command']} from {data['user_id']}@{data['platform']}")
```

### HTTP 路由

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `server.request` | HTTP 请求接收 | `{"method": str, "path": str, "client_ip": str, "request_id": str}` |
| `server.response` | HTTP 响应发送 | `{"method": str, "path": str, "status_code": int, "client_ip": str, "request_id": str}` |

> `request_id` 即 [X-Request-ID 请求关联 ID](router.md#请求关联-idx-request-id)：优先沿用客户端请求头，否则自动生成 UUID，可用它把请求与响应两条事件串联。

**示例：请求日志**

```python
@sdk.lifecycle.on("server.response")
def log_http(data):
    print(f"[HTTP] {data['method']} {data['path']} -> {data['status_code']}")
```

### WebSocket

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `server.start` | 路由服务器启动 | `{"base_url": str, "host": str, "port": int, "success": bool, "error": str(仅失败时)}` |
| `server.stop` | 路由服务器停止 | `{}` |
| `server.websocket.connect` | WebSocket 连接建立 | `{"path": str, "module_name": str, "client_ip": str}` |
| `server.websocket.disconnect` | WebSocket 连接断开 | `{"path": str, "module_name": str, "reason": str, "error": str(仅异常时)}` |

**示例：WebSocket 连接监控**

```python
@sdk.lifecycle.on("server.websocket.connect")
def on_ws_connect(data):
    print(f"[WS] 连接: {data['path']} from {data['client_ip']}")

@sdk.lifecycle.on("server.websocket.disconnect")
def on_ws_disconnect(data):
    print(f"[WS] 断开: {data['path']} ({data['reason']})")
```

### 存储连接状态

存储后端连接池的建立、故障与恢复（均后台发射，不阻塞存储操作）：

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `storage.ready` | 存储后端连接池就绪（每事件循环首次建池成功） | `{"backend": str}` |
| `storage.unreachable` | 连接重试耗尽进入冷却期（期间操作快速失败） | `{"backend": str, "error": str, "cooldown": float}` |
| `storage.recovered` | 冷却结束重连成功，存储恢复可用 | `{"backend": str}` |

**示例：存储故障告警**

```python
@sdk.lifecycle.on("storage.unreachable")
def alert_storage_down(data):
    print(f"[告警] 存储后端 {data['backend']} 不可达: {data['error']}，{data['cooldown']}s 后自动重连")

@sdk.lifecycle.on("storage.recovered")
def notify_storage_back(data):
    print(f"[恢复] 存储后端 {data['backend']} 已恢复可用")
```

### HTTP 客户端

`sdk.client` 的请求与连接事件（均后台发射）：

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `client.request.success` | HTTP 请求成功 | `{"method": str, "url": str, "status": int, "elapsed": float}` |
| `client.request.failed` | HTTP 请求重试耗尽最终失败 | `{"method": str, "url": str, "error": str, "attempts": int, "elapsed": float}` |
| `client.ws.connect` | WebSocket 连接建立 | `{"url": str}` |

### 国际化

| 钩子名称 | 触发时机 | 数据 |
|---------|---------|------|
| `i18n.language.changed` | 框架语言切换（`i18n.set_language`） | `{"language": str, "previous": str}` |

## 标准事件定义

```python
STANDARD_EVENTS = {
    "core": ["init.start", "init.stage", "init.complete", "uninit.complete"],
    "module": ["load", "before_unload", "init", "sleep", "unload", "register", "reload"],
    "adapter": [
        "load", "start", "status.change", "reload", "stop", "stopped",
        "event.receive", "event.blocked", "event.dispatched",
        "bot.online", "bot.offline",
    ],
    "server": [
        "start", "stop",
        "request", "response",
        "websocket.connect", "websocket.disconnect",
    ],
    "event": ["pre_process"],
    "message": ["sending", "sent"],
    "command": ["matched", "executed"],
    "config": ["set", "updated"],
    "storage": ["ready", "unreachable", "recovered"],
    "client": ["request.success", "request.failed", "ws.connect"],
    "i18n": ["language.changed"],
}
```

## 完整 API 参考

### 注册与取消

| 方法 | 说明 |
|------|------|
| `@lifecycle.on(event, *, priority=0)` | 装饰器注册处理器 |
| `lifecycle.register(event, handler, *, priority=0)` | 编程式注册 |
| `lifecycle.unregister(event, handler=None)` | 取消注册（handler=None 时取消该事件全部处理器） |

### 触发

| 方法 | 说明 |
|------|------|
| `await lifecycle.emit(event, data=None, *, to=None)` | 异步触发，处理器**并行执行**（互不阻塞，返回时全部完成），返回非 None 值按优先级顺序回放链式替换 data；`to` 指定 owner 时定向投递 |
| `lifecycle.fire(event, data=None, *, to=None)` | **后台发射（扔桶即走）**：处理器在后台任务中并行执行、不等待、无返回值；无监听者时零开销。适用于高频热路径与纯观测事件；关停序列与顺序敏感消费（如 `config.set`）请用 `emit` |
| `lifecycle.emit_sync(event, data=None, *, to=None)` | 同步触发，异步处理器以 create_task 调度 |
| `await lifecycle.submit_event(event_type, *, source, msg, data, to=None, background=False)` | 兼容旧版，自动构建标准事件格式；`background=True` 时走 `fire` 后台发射 |

**四套触发 API 对照**：

| 方法 | 调用形态 | 是否等待处理器完成 | 典型场景 |
|------|---------|------------------|---------|
| `emit` | `await`（异步） | **等待**——处理器并行执行，返回时全部完成，返回值链式回放 | 常规触发；顺序敏感消费（`config.set`）与关停序列必须用它 |
| `fire` | 直接调用（同步返回） | **不等待**——后台任务并行执行，无返回值；无监听者时零开销 | 高频热路径与纯观测事件（`server.request` / `storage.ready`） |
| `emit_sync` | 直接调用（同步） | 同步处理器立即完成；异步处理器以 `create_task` 调度（返回值无法回传） | 非异步上下文（同步代码）中触发事件 |
| `submit_event` | `await`（异步） | 等待（`background=True` 时同 `fire` 不等待） | 兼容旧版：自动构建标准事件格式（`source` / `msg` / `timestamp`） |

### 工具

| 方法 | 说明 |
|------|------|
| `lifecycle.start_timer(timer_id)` | 开始计时 |
| `lifecycle.get_duration(timer_id)` | 获取已持续时间（秒） |
| `lifecycle.stop_timer(timer_id)` | 停止计时并返回持续时间 |
| `lifecycle.list_hooks()` | 列出所有已注册钩子及处理器数量 |
| `lifecycle.clear()` | 清除所有处理器和计时器 |

## 模块中使用示例

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse import sdk

class Main(BaseModule):
    async def on_load(self, event):
        # 实现简单的消息统计
        self.msg_count = 0
        
        @sdk.lifecycle.on("adapter.event.receive")
        async def count(data):
            if data["event_type"] == "message":
                self.msg_count += 1
        
        # 监控所有命令
        @sdk.lifecycle.on("command.matched")
        async def log_cmd(data):
            sdk.logger.info(f"命令执行: /{data['command']} by {data['user_id']}")
        
        # 配置变更审计
        @sdk.lifecycle.on("config.set")
        def audit(data):
            sdk.logger.info(f"配置变更: {data['key']} = {data['new_value']}")
```

## 后台任务归属与自动取消

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

模块创建的 asyncio 后台任务若未在 `on_unload` 中取消，会持有 `self` 引用导致模块实例无法被回收（热重载后旧实例残留）。框架提供以下兜底机制：

- **`self.spawn(coro)`**（模块内推荐）：任务自动归属模块名，模块卸载时框架在 `on_unload` **之后**兜底取消未结束的任务并记录警告
- **`spawn_background(coro)`**（`ErisPulse.runtime`）：自动捕获当前 `owner_scope` 上下文；`cancel_owner_tasks(owner)` 按归属取消，`cancel_all_background_tasks()` 供 `sdk.uninit()` 兜底
- **`await_with_timeout(awaitable, timeout)`**（`ErisPulse.runtime`）：到点即返回的带超时等待——超时后对内部任务发起取消并立即抛 `TimeoutError`，不像 `asyncio.wait_for` 那样等吞掉取消的协程退出；关闭 / 卸载链路里的框架超时统一走它
- **适配器**：关闭时对平台名下的后台任务同样兜底取消

**主循环注册前的任务**（2.12+）：`spawn_background()` 与 `run_main_loop()`
在无可用主循环时不再创建临时事件循环，而是进入待发队列（上限
`PENDING_TASK_QUEUE_MAX`，默认 1024）；`sdk.run()` 注册主循环时统一冲队列。
队列满时丢弃新任务并告警；按 owner 取消会同时移除该 owner 的待发任务；
退出时仍有滞留任务会告警并丢弃。`run_main_loop()` 在入队路径返回 `None`。

```python
async def on_load(self, event):
    # 推荐：后台任务用 self.spawn()，卸载时框架自动兜底取消
    self.spawn(self._poll())

async def on_unload(self, event):
    # 精细控制的场景仍建议自行取消并等待收尾
    if self._poll_task:
        self._poll_task.cancel()
        await asyncio.gather(self._poll_task, return_exceptions=True)

async def _poll(self):
    while True:
        await asyncio.sleep(60)
        ...
```

> [!IMPORTANT]
> 框架兜底是**强制 cancel**（`cancel_owner_tasks`），它发生在 `on_unload` 返回之后。因此需要优雅收尾的任务（flush 缓冲、持久化状态、关闭连接）**必须**在 `on_unload` 里自行 `cancel()` + `await` 完成——别指望兜底能保留收尾逻辑。框架只保证「不残留持有 `self` 的任务」，不保证「优雅」。需要 `await` 结果的任务请直接 `await`，不要丢给后台任务。

## 注意事项

1. **处理器可以是同步或异步**：系统自动识别并正确调用
2. **数据传递**：`emit()` 模式下，处理器返回非 None 值会修改传递给后续处理器的 data
3. **事件命名规范**：建议使用点式结构命名事件，便于使用父级监听
4. **错误隔离**：单个处理器异常不会影响其他处理器执行
5. **同步触发限制**：`emit_sync()` 中异步处理器以 fire-and-forget 方式调度，返回值无法回传
6. **生命周期清理**：调用 `sdk.uninit()` 时，所有已注册的处理器和计时器会被清理
7. **加载优先性**：如需在框架初始化阶段就监听事件，建议设置高优先级并禁用懒加载



### 懶加载系统

# 懒加载模块系统

> [!TIP]
> **什么时候需要读这篇**：使用懒加载模块或 activate_on 事件驱动激活时。不需要则跳过，不影响其它功能的使用。


ErisPulse SDK 的懒加载模块系统让模块推迟到**实际被访问时**才初始化——启动阶段只登记占位代理，未被用到的模块不占用启动时间与内存。

## 概述

懒加载模块系统是 ErisPulse 的核心特性之一，它通过以下方式工作：

- **延迟初始化**：模块只有在第一次被访问时才会实际加载和初始化
- **透明使用**：对于开发者来说，懒加载模块与普通模块在使用上几乎没有区别
- **自动依赖管理**：模块依赖会在被使用时自动初始化
- **生命周期支持**：对于继承自 `BaseModule` 的模块，会自动调用生命周期方法

## 工作原理

### LazyModule 类

懒加载系统的核心是 `LazyModule` 类，它是一个包装器，在第一次访问时才实际初始化模块。

### 初始化过程

当模块首次被访问时，`LazyModule` 会执行以下操作：

1. 获取模块类的 `__init__` 参数信息
2. 根据参数决定是否传入 `sdk` 引用
3. 设置模块的 `moduleInfo` 属性
4. 对于继承自 `BaseModule` 的模块，调用 `on_load` 方法
5. 触发 `module.init` 生命周期事件

## 事件驱动懒激活（activate_on）

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

`lazy_load=True` 的模块默认只在**首次属性访问**时加载。若模块注册了命令/事件处理器，
传统做法只能 `lazy_load=False` 立即加载。`activate_on` 提供了第三种选择：**声明触发器，
首个匹配事件/命令到达时自动激活模块**——既不常驻内存，又不丢失触发入口。

```python
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(
            lazy_load=True,
            activate_on=[
                # ---- 事件触发（被动到达，无需用户感知）----
                "message",                                    # 类型级：任何消息事件
                {"notice": "group_member_increase"},          # 类型 + 单个 detail_type
                {"message": ["private", "group"]},            # 类型 + 多个 detail_type

                # ---- 命令触发（主动输入，占位命令对 Help 可见）----
                {"command": "roll"},                          # 简写：命令名
                {"command": ["roll", "dice"]},                # 命令名列表
                {"command": {                                 # dict 声明（name 必填）
                    "name": "dice",
                    "help": "掷一个骰子",
                    "usage": "/dice",
                    "group": "娱乐",
                    "aliases": ["d"],
                    "hidden": False,
                }},
            ],
        )
```

### 命令 dict 声明参数

dict 形式镜像 `@command()` 装饰器的用户级参数，用于在模块加载前就注册占位命令：

| 参数 | 类型 | 默认 | 说明 |
|------|------|------|------|
| `name` | `str` | **必填** | 命令名；须与 `on_load` 中 `@command(name)` 一致，否则激活后占位注销、命令不存在 |
| `help` | `str` | 回退链 | Help 中显示的介绍；未声明时按回退链取值（见下） |
| `usage` | `str` | 自动生成 | 用法行，默认 `{prefix}{name}` |
| `group` | `str` | `None` | 命令分组 |
| `aliases` | `list[str]` | `[]` | 别名同时注册，**输入别名同样触发激活** |
| `hidden` | `bool` | `False` | `True` 时占位命令同样隐藏（与激活后真实命令的隐藏语义对齐）；知道命令名的用户输入仍可触发 |

**不支持** `priority` / `permission` / `master`：占位命令的使命只是触发激活，
权限检查由激活后的真实命令执行（占位阶段拦截权限反而会让"输入命令激活"失效）。

### 占位命令 help 回退链

模块未加载时 Help 显示的命令介绍，按以下顺序取值（取到即止）：

1. dict 声明的命令级 `help`（最精确）
2. 模块 `get_meta()` 的 `description`
3. 模块 `__description__` 属性
4. 包元数据的 `Summary`（PyPI 包简介）
5. 通用提示：「此命令来自懒加载模块 X，首次使用将自动加载该模块」

### 触发语义

- **事件 stub**：以极低优先级（`ACTIVATION_STUB_PRIORITY`）注册到对应事件管理器，
  在所有普通处理器之后兜底触发；激活后将当前事件转发给模块的真实处理器
- **命令 stub**：注册占位命令；激活后占位注销、真实命令接管当次触发
- **防重入**：`asyncio.Lock` 保证并发触发下只激活一次
- **作用域过滤**：stub 带模块 owner 身份，模块未对该 Bot / 会话 / 平台启用时不触发
- **失败语义**：激活失败进入冷却期（`ACTIVATE_RETRY_COOLDOWN_SECS`，30 秒），
  冷却内事件短路避免重复尝试；冷却结束后再次触发自动重试，stub 全程保留
- **去重**：同名命令以简写 + dict 混合声明时去重（dict 优先）；dict 缺 `name`
  或事件 `detail_type` 误写 dict 时告警并忽略

> 架构图与完整语义详见 [架构概览](../architecture.md#事件驱动懒激活activate_on触发架构)。

## 懒加载休眠（dormant_after）

> [!NOTE]
> 本特性需要 ErisPulse **2.11.0+**。

懒激活的模块长期闲置后，框架可将其**归眠**：释放运行时资源（归属任务 / 连接 / 事件注册），
但保留懒加载代理与注册存根——模块回到"已注册未加载"状态，下次属性访问 /
`module.call` / `activate_on` 事件**透明唤醒**（重新实例化并执行 `on_load`），
无需任何唤醒 API。归眠后的系统状态与"从未激活"完全一致。

### 声明方式

```python
@staticmethod
def get_load_strategy():
    return ModuleLoadStrategy(
        lazy_load=True,
        dormant_after="30m",   # 闲置 30 分钟自动归眠；不声明 = 永不休眠（默认）
    )
```

时长语法与命令治理的 `cooldown` 完全一致（`90s` / `1h30m` / `1d`）。清扫器按固定间隔
（60 秒）扫描，实际归眠时点 = 阈值 + 最多一个扫描间隔；也可随时手动归眠：
`await sdk.module.sleep("模块名")`。显式 `unload` 仍是彻底卸载（懒代理一并移除）。

### 状态接续

归眠前框架触发 `on_before_unload(reason="dormant")`（卸载流水线第一步，资源仍完好），
模块把状态保存到 `sdk.storage`；唤醒后在 `on_load` 中恢复：

```python
async def on_before_unload(self, event):
    if event["reason"] in ("dormant", "reload", "disable"):
        await self.sdk.storage.aset(f"{self._module_name}:counter", self._count)

async def on_load(self, event):
    self._count = await self.sdk.storage.aget(f"{self._module_name}:counter") or 0
```

### 语义与边界

- **依赖方安全**：懒模块的依赖方经由持久代理（`sdk.<Name>`）或 `module.call` 访问，
  归眠前后行为一致；直接持有真实实例引用属反模式（泄漏审计器可见）
- **事件不达**：归眠模块不再接收事件——需要事件唤醒的模块请同时声明 `activate_on`
  （事件先唤醒再转发）；排查"命令没反应"时注意确认模块是否处于归眠态
- **唤醒失败可自愈**：唤醒（重新初始化）失败进入 30 秒冷却，冷却后再次访问自动重试，
  不会永久失效

## 配置懒加载

### 全局配置

在配置文件中启用/禁用全局懒加载：

```toml
[ErisPulse.framework]
enable_lazy_loading = true  # true=启用懒加载(默认)，false=禁用懒加载
```

### 模块级别控制

模块可以通过实现 `get_load_strategy()` 静态方法来控制加载策略：

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.loaders import ModuleLoadStrategy

class MyModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        """返回模块加载策略"""
        return ModuleLoadStrategy(
            lazy_load=False,  # 返回 False 表示立即加载
            priority=100      # 加载优先级，数值越大优先级越高
        )
```

## 使用懒加载模块

### 基本使用

对于开发者来说，懒加载模块与普通模块在使用上几乎没有区别：

```python
# 通过SDK访问懒加载模块
from ErisPulse import sdk

# 以下访问会触发模块懒加载
result = await sdk.my_module.my_method()
```

### 统一的模块获取入口

无论是通过 SDK 属性、模块管理器属性访问，还是通过 `module.get()` 查询，
对于“已注册但尚未加载”的懒加载模块，都会返回同一个懒加载代理，访问其属性才会真正触发初始化：

```python
# 三种方式拿到的都是懒加载代理（在模块未加载时），行为一致、对用户透明
sdk.my_module          # 触发加载的入口
sdk.module.my_module   # 同样返回懒加载代理
sdk.module.get("my_module")  # 也返回懒加载代理，本身不会触发加载

# 访问代理的任意属性才会真正初始化模块
result = await sdk.my_module.my_method()
```

`module.get()` 是**查询**接口，本身不触发加载：
- 模块已加载 → 返回真实实例
- 模块已注册但未加载 → 返回懒加载代理（访问属性才初始化）
- 模块未注册 → 返回 `None`

如需显式触发加载，请使用 `await sdk.load_module("my_module")`。

### 异步初始化

对于需要异步初始化的模块，建议先显式加载：

```python
# 先显式加载模块
await sdk.load_module("my_module")

# 然后使用模块
result = await sdk.my_module.my_method()
```

### 同步初始化

对于不需要异步初始化的模块，可以直接访问：

```python
# 直接访问会自动同步初始化
result = sdk.my_module.some_sync_method()
```

## 最佳实践

选择加载策略时，可参考以下决策流程：

```mermaid
flowchart TD
    A["模块声明<br/>get_load_strategy()"] --> B{"需要启动即就绪<br/>或高频触发？"}
    B -->|"是"| C["lazy_load=False<br/>立即加载"]
    B -->|"否"| D{"注册了命令 / 事件处理器？"}
    D -->|"是"| E["lazy_load=True + activate_on<br/>事件/命令到达时激活"]
    D -->|"否"| F["lazy_load=True<br/>首次属性访问时加载"]
    C --> G["启动时调用 on_load()"]
    E --> H["注册 stub → 触发时实例化"]
    F --> I["LazyModule 代理"]
```

### 推荐使用懒加载的场景（lazy_load=True）

- 被动调用的工具类（如数据查询模块，格式转换器等，仅只在其他模块调用时才需要）
- 注册命令/事件处理器但非高频使用的模块——配合 `activate_on` 声明触发器，首个匹配事件/命令到达时自动激活，无需放弃懒加载

### 推荐禁用懒加载的场景（lazy_load=False）

- 需要在启动时立即就绪的模块（如为其它模块提供基础服务的核心模块）
- 高频触发的监听器（每条消息都要处理）——`activate_on` 转发有一次激活开销，高频场景立即加载更直接
- 定时任务模块
- 需要在应用启动时就初始化的模块

> `priority` 参数控制立即加载模块间的初始化顺序，数值越大越先初始化。同优先级的模块按注册顺序加载。

## 注意事项

1. 如果您的模块使用了懒加载，如果其它模块从未在ErisPulse内进行过调用，则您的模块永远不会被初始化。
2. 如果您的模块中包含了诸如监听Event的模块，或其它主动监听类似模块，有两种选择：声明 `activate_on` 触发器（保持懒加载，事件到达时自动激活），或声明需要立即被加载（`lazy_load=False`），否则会影响您模块的正常业务。
3. 我们不建议您禁用懒加载，除非有特殊需求，否则它可能为您带来诸如依赖管理和生命周期事件等的问题。
4. `activate_on` 的命令 dict 声明中，`name` 必须与模块 `on_load` 中 `@command()` 注册的真实命令名一致——否则模块激活后占位命令注销，声明与实现不一致的命令将不存在。



### 国际化（i18n）系统

# 国际化 (i18n) 系统

> [!TIP]
> **什么时候需要读这篇**：需要多语言文案、翻译注册或语言检测时。不需要则跳过，不影响其它功能的使用。


ErisPulse v2.5.0 起内置了完整的国际化支持。框架核心及 CLI 界面均可根据您的系统语言自动切换显示文本，也支持外部模块注册自己的翻译。

## 支持的语言

| 语言 | 代码 | 说明 |
|------|------|------|
| 简体中文 | `zh-CN` | 默认语言（框架原生语言） |
| 繁體中文 | `zh-TW` | 繁体中文（香港/澳门/台湾） |
| English | `en` | 英文（通用回退语言） |
| 日本語 | `ja` | 日文 |
| Русский | `ru` | 俄文 |

## 快速体验

### 通过环境变量切换

```bash
# Windows PowerShell
$env:ERISPULSE_LANG = "en"
epsdk run

# macOS / Linux
ERISPULSE_LANG=ja epsdk run
```

### 通过配置文件切换

在 `config/config.toml` 中添加：

```toml
[ErisPulse.i18n]
language = "zh-TW"
```

设为 `"auto"`（默认值）则自动检测系统语言。

### 在代码中手动切换

```python
from ErisPulse import i18n

# 手动设置语言
i18n.set_language("en")
print(i18n.get_language())  # "en"

# 重置为自动检测
i18n.reset_language()
```

---

## 语言检测机制

框架按以下优先级检测用户语言：

1. **环境变量 `ERISPULSE_LANG`** — 最高优先级，用于测试和临时切换
2. **Windows API** — `GetUserDefaultLocaleName`（仅 Windows，不受 Git Bash 等工具覆盖 `LANG` 的影响）
3. **环境变量** — `LANGUAGE` > `LC_ALL` > `LC_MESSAGES` > `LANG`（Unix/macOS 标准）
4. **系统 Locale** — `locale.getlocale()` / `locale.getdefaultlocale()`
5. **兜底** — en（英文）

### 就近映射原则

当检测到的语言不是精确匹配时，按就近原则映射到支持的语言：

- `zh-TW`, `zh-HK`, `zh-MO`, `zh-Hant` → **繁体中文**
- 其他所有 `zh-*`（如 `zh-CN`, `zh-SG`）→ **简体中文**
- `en-US`, `en-GB`, `en-AU` 等 → **英文**
- `ja-JP` → **日文**
- `ru-RU` → **俄文**
- 其他未识别语言 → **简体中文（兜底）**

---

## 在模块中使用 i18n

您可以为自己的模块注册翻译文本，让您的模块也支持多语言。

### 推荐写法：通过 I18nClass 声明翻译键（v2.7.0+）

从 v2.7.0 起，模块/适配器可以像声明 `ConfigClass` 一样，通过嵌套类 `I18nClass` 声明翻译键。框架会在加载时**自动注册**所有声明的翻译键，无需手动调用 `i18n.register()`。

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases import BaseConfig, BaseI18n, BaseModule, I18nKey


class MyModule(BaseModule):
    # 配置类（可选）
    @dataclass
    class ConfigClass(BaseConfig):
        welcome_msg: str = field(
            default="欢迎",
            metadata={
                # 这里引用了 i18n 键 mymodule.welcome_msg
                "description": {"i18n": "mymodule.welcome_msg", "default": "欢迎消息"},
            },
        )

    # 翻译键集合类（可选）
    # 声明的键会被框架自动注册，优先级早于 ConfigClass 生成默认配置
    class I18nClass(BaseI18n):
        # 属性名自动拼接为完整键路径：<模块名>.<属性名>
        welcome_msg: I18nKey = I18nKey(
            default="Welcome Message",   # 语言无关的兜底，不注册到任何语言
            zh_CN="欢迎消息",
            en="Welcome Message",
            ja="ウェルカムメッセージ",
            ru="Приветственное сообщение",
            zh_TW="歡迎訊息",
        )
        # 业务用到的其他翻译键
        hello: I18nKey = I18nKey(
            default="Hello, {name}!",
            zh_CN="你好，{name}！",
            zh_TW="你好，{name}！",
            en="Hello, {name}!",
            ja="こんにちは、{name}！",
            ru="Привет, {name}!",
        )

        # 也可以显式指定完整键路径（不使用属性名拼接）
        custom: I18nKey = I18nKey(
            key="mymodule.deep.nested.key",
            default="Default text",
            zh_CN="默认文本",
            zh_TW="預設文本",
            en="Default text",
            ja="デフォルトテキスト",
            ru="Текст по умолчанию",
        )
```

#### 为什么推荐 I18nClass？

| 场景 | 手动 i18n.register() | I18nClass 声明式 |
|------|-----------------------|------------------|
| 配置描述引用的 i18n 键 | 需手动注册，且要赶在配置生成前 | 框架自动在配置生成前注册 |
| 多语言翻译声明 | 散落在各个 on_load() 中 | 集中在类里，一目了然 |
| 键名命名一致性 | 容易拼写错误 | 属性名作为键名后缀，IDE 可补全 |
| 卸载时清理 | 需手动 unregister_domain() | 框架使用统一 domain 注册 |

#### I18nClass 的键路径规则

- **默认**：使用 ``<模块注册名>.<属性名>`` 作为完整键路径
  - 示例：模块名为 ``MyModule``，属性 ``welcome`` → 键路径 ``MyModule.welcome``
- **显式**：通过 ``I18nKey(key="...")`` 参数指定任意点分路径
  - 适合深层嵌套的键名（如 ``mymodule.config.basic.token``）

#### 在适配器中使用

适配器同样支持 `I18nClass`，使用方式完全一致：

```python
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BaseI18n, I18nKey


class MyAdapter(BaseAdapter):
    @dataclass
    class ConfigClass(BaseConfig):
        endpoint: str = field(
            default="",
            metadata={
                # 配置描述引用了 adapter.MyAdapter.endpoint 键
                "description": {"i18n": "MyAdapter.endpoint", "default": "API 地址"},
            },
        )

    class I18nClass(BaseI18n):
        # 集中声明配置描述引用的键与其他业务键的多语言译文
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
        )
```

适配器的 `I18nClass` 会在 `__init__` 阶段（即配置模板生成之前）自动注册，确保配置描述引用的 i18n 键已可用。

### 手动注册自定义翻译（旧写法）

如果不使用 `I18nClass`，也可以直接调用 `i18n.register()` 注册翻译文本。

```python
from ErisPulse import i18n

# 注册中文翻译
i18n.register("zh-CN", {
    "my_module.welcome": "欢迎使用我的模块！",
    "my_module.goodbye": "再见！",
    "my_module.hello": "你好，{name}！",
}, domain="my_module")

# 注册英文翻译
i18n.register("en", {
    "my_module.welcome": "Welcome to my module!",
    "my_module.goodbye": "Goodbye!",
    "my_module.hello": "Hello, {name}!",
}, domain="my_module")
```

### 使用翻译

```python
from ErisPulse import i18n

# 简单翻译
i18n.t("my_module.welcome")  # 自动使用当前语言

# 带格式化参数
i18n.t("my_module.hello", name="Alice")

# 指定默认值（翻译键不存在时返回）
i18n.t("my_module.unknown_key", default="默认文本")
```

### 在模块类中使用

```python
from dataclasses import dataclass, field
from ErisPulse import i18n
from ErisPulse.Core.Bases import BaseConfig, BaseModule

@dataclass
class MyModuleConfig(BaseConfig):
    welcome_msg: str = field(
        default="欢迎",
        metadata={
            "description": {"i18n": "my_module.welcome_msg", "default": "欢迎消息"},
            "ui": {"widget": "text", "group": "basic", "order": 1},
        },
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    async def on_load(self, event):
        # 实时读取配置（每次访问都反映最新值）
        self.logger.info(self.cfg.welcome_msg)
        self.logger.info(i18n.t("my_module.welcome"))

    @command("hello")
    async def hello_handler(self, event):
        name = event.get_user_nickname() or "friend"
        await event.reply(i18n.t("my_module.hello", name=name))

    async def on_unload(self, event):
        pass
```

### 卸载翻译

```python
# 卸载整个域的翻译
i18n.unregister_domain("my_module")
```

---

## 配置字段多语言

从 v2.5.2 起，配置 Schema 全面支持 i18n。所有用户可见的文本字段均可引用 i18n 键，WebUI 和其他消费者会自动根据当前语言解析为对应文本。

### 支持的 i18n 字段

| 字段 | 位置 | 说明 |
|------|------|------|
| `description` | field metadata | 字段描述 |
| `options[].label` | `ui.options` | select 控件选项标签 |
| `placeholder` | `ui.placeholder` | 输入框占位符 |
| `group_labels` | `_schema_meta` | 分组显示名（Dashboard 分区标题） |

统一采用 `{"i18n": "key", "default": "文本"}` 格式，纯字符串则原样透传（向后兼容）。

### 声明 i18n 字段

所有用户可见文本字段都支持 i18n：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyAdapterConfig(BaseConfig):
    # description i18n
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "平台 Token"},
            "required": True,
            "secret": True,
            "ui": {
                "widget": "password",
                "group": "basic",
                "order": 1,
                # placeholder i18n
                "placeholder": {"i18n": "my_adapter.token.ph", "default": "请输入 Token"},
            },
        },
    )
    # options label i18n
    mode: str = field(
        default="a",
        metadata={
            "description": {"i18n": "my_adapter.mode", "default": "运行模式"},
            "ui": {
                "widget": "select",
                "group": "basic",
                "order": 2,
                "options": [
                    {"label": {"i18n": "my_adapter.mode.a", "default": "模式A"}, "value": "a"},
                    {"label": {"i18n": "my_adapter.mode.b", "default": "模式B"}, "value": "b"},
                ],
            },
        },
    )

    # group_labels i18n（分组显示名）
    _schema_meta = {
        "group_labels": {
            "basic": {"i18n": "my_adapter.group.basic", "default": "基本设置"},
        }
    }
```

`default` 是兜底文本——当翻译未注册或查找失败时显示。

### secret 脱敏与配置校验

标记为 `"secret": True` 的字段会自动获得**脱敏保护**（2.7.0 起）：

- **模板生成脱敏**：`dataclass_to_toml_with_comments()` 生成配置模板时，secret 字段的真实值不会写入文件（显示为空占位），避免敏感信息落盘
- **通用脱敏工具**：`redact_secret(value)` 将非空值替换为 `***`，空值原样返回，可用于日志输出等场景

```python
from ErisPulse.Core.Bases.config_schema import redact_secret

redact_secret("sk-xxxxxx")  # '***'
redact_secret("")           # ''
```

**配置校验**（`validate_config()`）除 `required` 非空检查外，2.7.0 起支持：

| 校验项 | 元数据 | 示例 |
|--------|--------|------|
| 类型匹配 | 字段声明类型 | `int` 字段传入字符串报错 |
| 枚举约束 | `ui.options` 或顶层 `options` | 值必须属于允许选项 |
| 数值范围 | 顶层 `min` / `max` | `metadata={"min": 1, "max": 65535}` |

```python
from ErisPulse.Core.Bases.config_schema import validate_config

@dataclass
class C(BaseConfig):
    mode: str = field(default="a", metadata={"ui": {"widget": "select", "options": ["a", "b"]}})
    port: int = field(default=80, metadata={"min": 1, "max": 65535})

errors = validate_config(C(mode="x", port=70000))  # 两条错误：枚举 + 范围
```

### 注册配置翻译

配置字段的 i18n 键和普通翻译键一样，使用 `i18n.register()` 注册：

```python
from ErisPulse import i18n

# 注册中文（与 default 一致，也可以不同）
i18n.register("zh-CN", {
    "my_adapter.token": "平台 Token",
}, domain="my_adapter")

# 注册英文
i18n.register("en", {
    "my_adapter.token": "Platform Token",
}, domain="my_adapter")
```
> **推荐写法**：使用 `I18nClass` 声明翻译键，框架会自动注册（详见上文「推荐写法」章节），
> 无需手动调用 `i18n.register()` 或 `register_config_i18n()`。

也提供了便捷函数 `register_config_i18n()`，可自动从配置类提取键并注册：

```python
from ErisPulse.Core.Bases.config_schema import register_config_i18n

# 自动提取 description.default 作为 zh-CN 翻译
register_config_i18n(MyAdapterConfig, "zh-CN")

# 手动提供英文翻译
register_config_i18n(MyAdapterConfig, "en", {
    "my_adapter.token": "Platform Token",
})
```

### WebUI 如何消费

`get_config_schema()` 返回的 schema 中，i18n 字典会原样透传。WebUI 前端可以根据当前语言调用 `i18n.t()` 解析。

如果需要服务端直接解析为字符串（如返回给不支持 i18n 的前端），使用 `resolve_config_schema()`，它会将 `description`、`options[].label`、`placeholder`、`group_labels` 全部解析为当前语言的文本：

```python
from ErisPulse.Core.Bases.config_schema import resolve_config_schema

# 所有 i18n 字段已解析为当前语言的字符串
schema = resolve_config_schema(MyAdapterConfig)
print(schema["fields"]["token"]["description"])    # "平台 Token" 或 "Platform Token"
print(schema["fields"]["token"]["placeholder"])   # "请输入 Token" 或 "Enter Token"
print(schema["fields"]["mode"]["options"][0]["label"])  # "模式A" 或 "Mode A"
print(schema["group_labels"]["basic"])             # "基本设置" 或 "Basic"
```

> `BaseConfig`、`BotAccountConfig`、`register_config_i18n()`、`resolve_config_schema()`
> 等类型与工具函数的实际定义位于 `ErisPulse.Core.Bases.config_schema`。
> `ErisPulse.runtime.config_schema` 保留为兼容性 shim，
> **推荐从 `ErisPulse.Core.Bases` 统一导入**（i18n 翻译键相关类型除外，
> 它们位于 `ErisPulse.Core.Bases.i18n_schema`）。

## API 参考

### I18nManager

#### 核心方法

| 方法 | 说明 |
|------|------|
| `t(key, default=None, **kwargs)` | 获取翻译文本（`gettext()` 是别名） |
| `set_language(lang)` | 手动设置语言 |
| `get_language()` | 获取当前语言 |
| `reset_language()` | 重置为自动检测（并重新检测环境） |
| `get_supported_languages()` | 获取所有支持的语言列表 |
| `has_translation(key, lang=None)` | 检查翻译键是否存在 |
| `register(lang, translations, domain)` | 注册自定义翻译 |
| `unregister_domain(domain)` | 卸载指定域的所有翻译 |
| `reload()` | 重新加载内置翻译并重新检测语言 |

#### `t()` 方法详解

```python
def t(self, key, /, default=None, **kwargs):
```

- `key` — 翻译键（仅位置参数，不与 `**kwargs` 中的 `key=` 冲突）
- `default` — 翻译不存在时返回的默认值，默认为 `None`（返回键名本身）
- `**kwargs` — 格式化参数，用于填充翻译值中的 `{placeholder}`

示例：

```python
# 翻译定义: "greeting": "你好，{name}！欢迎来到{place}。"
i18n.t("greeting", name="Alice", place="ErisPulse")
# 返回: "你好，Alice！欢迎来到ErisPulse。"
```

### BaseI18n / I18nKey（声明式翻译键）

从 v2.7.0 起，`ErisPulse.Core.Bases` 提供了基于类属性的翻译键声明工具（推荐从 `ErisPulse.Core.Bases` 统一导入）：

> ``I18nKey.default`` 是**语言无关的兜底文本**，不会注册到任何语言。
> 要让翻译生效，必须显式传入至少一个语言参数（``zh_CN=`` / ``en=`` / ``ja=`` 等）。
> 这样各国开发者可以自由使用自己母语填写 ``default``，框架不做任何假设。

| 名称 | 说明 |
|------|------|
| `I18nKey(default, *, key=None, zh_CN, zh_TW, en, ja, ru)` | 单个翻译键声明，`default` 为语言无关的兜底 |
| `BaseI18n` | 翻译键集合基类（命名对齐 `BaseConfig`），子类以类属性声明多个 `I18nKey` |
| `BaseI18n.register(prefix="", domain="app")` | 类方法：注册所有声明的键到 i18n系统 |
| `key` | `I18nKey` 的别名（书写更简洁） |

使用示例：

```python
from ErisPulse.Core.Bases import BaseI18n, key

class MyKeys(BaseI18n):
    # 简洁别名写法
    hello = key(
        default="Hello",
        zh_CN="你好",
        zh_TW="你好",
        en="Hello",
        ja="こんにちは",
        ru="Привет",
    )
    bye = key(
        default="Bye",
        zh_CN="再见",
        zh_TW="再見",
        en="Bye",
        ja="さようなら",
        ru="До свидания",
    )

# 独立使用（手动注册）
MyKeys.register(prefix="myapp.", domain="myapp")
```

### 从 SDK 实例访问

```python
from ErisPulse import sdk

# sdk.i18n 与直接导入的 i18n 是同一个对象
sdk.i18n.set_language("en")
print(sdk.i18n.t("core.sdk.init.starting"))
```

---

## 运行时配置

### 通过配置 API 读取 i18n 配置

```python
from ErisPulse.Core.Bases import I18nConfig
from ErisPulse.runtime import get_i18n_config

config = get_i18n_config()
print(config["language"])  # "auto" 或具体语言代码

# I18nConfig 是 dataclass，可用于生成配置模板
schema = I18nConfig.__dataclass_fields__
```

### 配置项说明

在 `config/config.toml` 的 `[ErisPulse.i18n]` 部分：

```toml
[ErisPulse.i18n]
# 显示语言，可选值:
# - "auto"      — 自动检测系统语言（默认）
# - "zh-CN"     — 简体中文
# - "zh-TW"     — 繁体中文
# - "en"        — 英文
# - "ja"        — 日文
# - "ru"        — 俄文
language = "auto"
```

---

## 最佳实践

### 翻译键命名

建议使用点号分隔的命名空间格式：

```
<模块名>.<类别>.<描述>
```

例如：`my_module.command.hello_desc`、`core.adapter.start_failed`

### 多语言覆盖

不必一次性提供所有语言的翻译，缺失的语言会自动回退到英文，如果英文也没有则显示键名本身。

### 动态内容

对于动态生成的内容（如用户名、数量等），使用 `{placeholder}` 格式化：

```python
# 翻译定义
"user_count": "当前在线用户：{count} 人"

# 使用
i18n.t("user_count", count=len(users))
```

### 日志消息

如果您的模块使用了框架的 Logger，这些消息也会自动使用当前语言：

```python
self.logger.info(i18n.t("my_module.startup"))
```

---

## 与 CLI i18n 的关系

CLI 拥有**独立**的国际化模块（`ErisPulse.CLI.i18n`），与框架核心的国际化模块完全解耦。

- **Core i18n** — 框架核心模块使用，外部模块可注册翻译
- **CLI i18n** — 命令行界面内部使用，不与 Core 共享翻译数据

这种设计确保 CLI 的翻译变更不会影响框架核心的稳定性。



### 统一控制面（scope）

# 作用域（scope）

> [!TIP]
> **什么时候需要读这篇**：需要控制模块可用性、事件准入或出站动作限制时。不需要则跳过，不影响其它功能的使用。

> **读完你会知道**：三个作用域维度（模块可用性 / 事件准入 / 出站动作）各自的配置路径、
> 判定优先级与拒绝行为，运行时 API 的用法，以及拦截如何可观测（`scope.blocked` 事件）。
>
> **本篇不涉及**：资源的归属与卸载回收（见[归属权（owner）系统](ownership.md)）；
> 命令 ACL 与事件覆写（见[事件处理入门](../getting-started/event-handling.md)）。

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

作用域回答四个问题：**哪些模块可用、谁的事件收不收、某模块处理什么文本、
模块能向外做什么**。
控制权完全交给用户：在模块 / 适配器 / 处理器 / 出站调用注册的**上层**（配置
`ErisPulse.scope` 或运行时 `sdk.scope`）统一声明，事件管线在入口、处理器过滤
与出站闸口自动读取并执行。

| 维度 | 控制什么 | 拒绝行为 | 配置路径 |
|------|---------|---------|---------|
| **① 模块** | 哪些模块可用（平台 / Bot / 会话三级） | 被过滤模块不触发、不回复（拦截广播 `scope.blocked` 事件；命中的命令仍被认领阻断） | `scope.platforms / bots / sessions` |
| **② 身份** | 事件收不收（适配器 / Bot / 会话 / 用户四级） | 入口完全丢弃（拦截广播 `scope.blocked` 事件） | `scope.identity.*` |
| **③ 出站** | 模块能发起哪些出站调用（消息 / API / 请求，方法级白黑名单） | 失败响应（`retcode=34601`） | `scope.actions` |

> **相关系统**：命令是特殊的消息事件处理器，其用户黑白名单（ACL）与
> 实现参数覆写由命令系统自持（`ErisPulse.event.command`），
> 见 [事件处理入门](../getting-started/event-handling.md) 与 [配置指南](../user-guide/configuration.md)。

> **Bot 级键口径**：`scope.bots` / `scope.identity.bots` 的键为平台 Bot 用户 ID
> （事件 `self.user_id`，缺失时回退 `self.account_id`）。事件里的 `self.account_id`
> （账户名）属出站账户路由口径（`Using` / `Api` / `get_file`），不用于入站 Bot 级绑定；
> 运行时可经 `event.get_self_bot_id()` / `scope.bot_id_from_event(event)` 取绑定键，
> 出站账户标识经 `event.get_self_account_id()` / `scope.account_id_from_event(event)` 取。
> 历史按账户名写的 Bot 级绑定在主键未命中时回退命中（每平台每账户名告警一次提示迁移），
> 迁移到用户 ID 后告警消失。

{!--< tips >!--}
1. 通过 `from ErisPulse.Core import scope` 导入单例（`sdk.scope` 同对象）
2. 判定：`scope.is_allowed(...)` / `scope.is_identity_allowed(...)` /
   `scope.is_action_allowed(...)` 对应 ①②③ 三个闸口
3. 读写：维度化参数方法（IDE 可补全）——
   `scope.set_module(...)` / `scope.set_identity(...)` / `scope.set_action(...)`；
   另有字典式兜底 `scope.get(path)` / `scope.set(path, v)` / `scope.delete(path)`
4. 事件处理器文本条件覆写见
   [事件处理入门 · 事件覆写](../getting-started/event-handling.md#事件覆写不改模块代码覆写任意事件类型的行为)；
   命令 ACL / 参数覆写见[事件处理入门](../getting-started/event-handling.md)
{!--< /tips >!--}

## 匹配条目语法（全系统统一）

作用域所有"名字列表"（模块名、身份键、出站条目）共用同一套匹配语法
（`ErisPulse.Core.text_match`）：

| 语法 | 示例 | 说明 |
|------|------|------|
| 精确名 | `"Chat"` | 全值比较，**大小写不敏感** |
| glob | `"Tool*"`、`"spam_*"` | `*` 任意串 / `?` 单字符 / `[seq]` 字符集，大小写不敏感 |
| 正则 | `"re:^Danger.*"` | 以 `re:` 前缀声明，正则 `search` 匹配，默认大小写不敏感 |

- 非法正则**静默降级**为"不匹配"（不抛错、不崩溃）
- 装饰器参数（`pattern=` / `regex=`）为固定语义：`pattern` 是 glob、`regex` 是正则源码
  （不加 `re:` 前缀）；作用域配置里的正则条目**必须**带 `re:` 前缀

## 全局兜底：`default_allow`

`default_allow` 是**全局唯一**的兜底开关（默认 `true`），
对两个判定维度统一生效：

- **模块维度**：未命中任何绑定 → `default_allow` 决定放行 / 拒绝
- **身份维度**：未命中任何策略 → `default_allow` 决定放行 / 拒绝

设为 `false` 即开启"隐式拒绝"严格模式：白名单式管理，
**没显式允许的一律拒绝**。

> **例外**：③ 出站维度**不受** `default_allow` 影响——它是独立的收紧开关，
> 默认全允许，仅显式规则才限制（框架层 owner 为空的调用恒放行）。
> 这样严格的全局模式不会意外掐断所有模块的消息回复。
> 命令 ACL 有独立的 `ErisPulse.event.overrides.acl_default_allow` 兜底，互不影响。

## 配置文件

```toml
[ErisPulse.scope]
default_allow = true        # 全局兜底（false = 隐式拒绝严格模式）
cache_size = 1024           # LRU 缓存大小

# ── ① 模块维度（优先级：会话 > Bot > 平台）──
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]   # 白名单：精确名 / glob / re: 正则
blocked = ["re:^Danger"]
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Chat"]
merge = true                  # 在平台级绑定基础上追加（默认整体覆盖）
[ErisPulse.scope.sessions.onebot11."789012345"]
modules = ["Chat"]

# ── ② 身份维度（优先级：用户 > 会话 > Bot > 适配器）──
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                   # 整个适配器的事件全部丢弃
[ErisPulse.scope.identity.bots.onebot11."123456"]
deny = true
[ErisPulse.scope.identity.sessions.onebot11."g_blocked"]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true
[ErisPulse.scope.identity.users.onebot11."u_bad"]
deny = true
[ErisPulse.scope.identity.users.onebot11."spam_*"]   # 表名支持 glob / re: 正则
deny = true

# ── ③ 出站维度（默认全允许，显式收紧才禁）──
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                    # 全禁发送
api = { allow = ["get_*"] }                               # 仅允许查询类标准 API
request = { deny = true }                                 # 禁止处理请求
```

## ① 模块维度

**一句话**：按平台 / Bot / 会话三级绑定控制"这个上下文里哪些模块可用"，被过滤模块不触发、不回复（命中的命令仍被认领阻断）。

回答"某个上下文里，哪些模块可用"。默认全部开放；配置绑定后才开始过滤，
**模块与适配器无需任何改动**。

```mermaid
flowchart TD
    A["事件到达某模块的处理器/命令"] --> B{"scope.is_allowed<br/>(platform, bot, module, session)"}
    B --> C{"解析链：会话级 > Bot 级 > 平台级<br/>（子级 merge = true 时逐级并集）"}
    C -->|"命中"| D["blocked 命中 → 拒绝<br/>modules 非空 → 仅白名单放行<br/>都空 → default_allow"]
    C -->|"未命中"| E["default_allow（默认 true = 放行）"]
    D -->|"拒绝"| Z["不回复<br/>（拦截广播 `scope.blocked` 事件；命中的命令仍被认领阻断）"]
```

- **解析优先级：会话级 > Bot 级 > 平台级**，高优先级绑定**整体覆盖**低优先级；
  子级绑定写 `merge = true` 时改为与低优先级**逐条目并集**（modules / blocked 各自合并，
  `merge` 本身是控制键，不算条目）
- **默认语义**：被过滤模块的命令与处理器不触发、不回复，TRACE 级日志可见
  （`core.scope.denied`）；拦截同时广播 `scope.blocked` 生命周期事件（订阅
  即可观测谁被拦、为何被拦）；命中的**命令**仍会被认领阻断——命令文本不再漏给
  低优先级消息处理器，消除"命令被拒后消息处理器又响应一次"的双重响应歧义
- **框架级处理器**（`scope_exempt=True` 或 owner 为空）不受影响；模块名为空（框架层资源）始终放行
- **会话感知帮助与命令查询**：命令查询 API（`command.help` /
  `get_command` / `get_commands` / `get_group_commands` / `get_visible_commands`，
  以及 `module.get_commands_overview`）均支持可选 `event=` 或显式
  `platform=` / `bot_id=` / `session_id=` 关键字——当前会话不可用模块的命令
  不再出现在结果中（`get_command` 返回 None、单命令帮助按"未注册"处理，
  与默认语义一致）；不传上下文则保持全量行为

### 绑定继承（merge）

默认整体覆盖的语义清晰可预测；需要在上级基础上**追加**时，在子级写 `merge = true`：

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool"]      # 平台级：允许 Chat、Tool

[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true                    # 该 Bot 实际生效 = ["Chat", "Tool", "Music"]
```

- 合并规则：`modules` 与 `blocked` 各自取**并集**；绑定内 `blocked` 仍优先于 `modules`
- 链式合并：平台 → Bot → 会话逐级叠加，每一级独立决定 `merge` 或覆盖

## ② 身份维度（事件准入）

**一句话**：按用户 / 会话 / Bot / 适配器四级策略在分发入口完全丢弃"不该收的事件"，deny 优先于 allow。

回答"谁的事件收不收"。被拒绝的事件在**分发入口完全丢弃**——
不进入中间件与任何处理器（含框架级），仅 TRACE 级日志可见（`core.scope.identity_denied`）。

- **解析优先级：用户 > 会话 > Bot > 适配器**，取最具体的已配置策略；deny 优先于 allow
- 每个身份一条绑定，绑定为二元策略：`allow = true` 或 `deny = true`；身份 ID（适配器名 / Bot ID / 会话 ID / 用户 ID）作表名
- 身份 ID 作表名时支持 glob / 正则（如 `"spam_*"` 拉黑一批垃圾用户）
- 典型用法——上级 deny、个人 allow 做"例外放行"：

```toml
[ErisPulse.scope.identity.adapters.onebot11]
deny = true
[ErisPulse.scope.identity.users.onebot11."u_admin"]
allow = true   # 即使适配器级拒绝，u_admin 的事件仍然放行
```

## ③ 出站维度（限制模块发起出站调用）

**一句话**：以方法级白黑名单约束模块发起的消息 / API / 请求调用，被拒调用不发起任何网络请求、直接返回 `retcode=34601`。

约束模块**发起的出站动作**：消息发送 / 标准 API 动作 / 请求操作。
三类动作对应底层 DSL：`Event.reply` 与 `Send`（send）、`Api` / `call_api`（api）、
`Request` 的 accept/reject（request）。模块在事件 handler 执行期发起的出站调用
携带模块 owner，由本维度统一判定。

### 规则形态（内联表）

每个动作的规则是一张内联表：`{ allow = [...], deny = true|[...] }`。
同一动作只能有一种规则（TOML 键不可重复，全禁与细粒度二选一）：

```toml
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                                  # 全禁发送（Event.reply / Send DSL）
# 或方法级细粒度：send = { allow = ["Text", "Image*"], deny = ["File"] }
api = { allow = ["get_*"] }                             # 仅放行查询类标准 API
# 或动作级黑名单：api = { deny = ["set_*", "leave_*"] }
request = { deny = true }                               # 禁止处理请求 accept/reject
```

- `send` 的条目匹配**发送方法名**（`Text` / `Image` / `File` ...），
  `api` 的条目匹配**标准动作名**（`get_group_info` / `set_group_name` ...）
- 条目支持精确名 / glob / `re:` 正则（与全系统统一语法一致，大小写不敏感）
- `allow` 写单个字符串等价于单条目列表：`send = { allow = "Text" }`

### 判定语义

**默认全允许**——未配置、或 owner 为空（框架层内部调用）均放行。
配置规则后按以下顺序判定：

1. `deny = true` → 拒绝
2. `deny` 列表命中调用名 → 拒绝
3. `allow` 列表非空且调用名未命中（或调用无名称）→ 拒绝
4. 其余放行

被拒调用不发起任何网络请求，直接返回标准失败响应
（`retcode = 34601`，见 [api-response §5.3](../standards/api-response.md#53-框架扩展返回码34xxx-平台错误段的低三位自定义)）。
三个动作互相独立，可只限其一。

```python
# 运行时 API
sdk.scope.set_action("MyModule", "send", deny=True)              # 全禁发消息
sdk.scope.set_action("MyModule", "send", allow=["Text"])         # 仅允许发文本
sdk.scope.is_action_allowed("MyModule", "send", name="Image")    # False
sdk.scope.is_action_allowed("MyModule", "api", name="get_user_info")  # 按规则判定
sdk.scope.delete_action("MyModule", "send")                      # 恢复允许
sdk.scope.get_action("MyModule", "send")                         # 该动作当前规则
```

## 运行时 API

作用域运行时 API 分三层：**判定**（三问）、**维度化读写**（每维 `set` / `get` / `delete`
参数化方法，签名全类型标注，IDE 可补全）、**字典式兜底**（点分路径直达任意节）。

```python
from ErisPulse import sdk

scope = sdk.scope
```

### 判定（三问）

```python
scope.is_allowed("onebot11", "123456", "Chat")                 # ① 模块维度
scope.is_allowed("onebot11", "123456", "Chat", "789012345")    # 含会话级
scope.is_allowed("onebot11", "123456", None)                   # 框架层资源 -> True

scope.is_identity_allowed("onebot11", "123456", "group_9", "u1")   # ② 身份维度

scope.is_action_allowed("MyModule", "send")                    # ④ 出站维度
scope.is_action_allowed("MyModule", "send", name="Image")      # 方法级细粒度
```

### ① 模块维度

```python
# 绑定（层级由参数决定：session_id > bot_id > 平台级）
scope.set_module("onebot11", bot_id="123456", modules=["Chat", "Tool*"])
scope.set_module("onebot11", blocked=["re:^Danger"])                       # 平台级
scope.set_module("onebot11", bot_id="123456", session_id="g9", modules=["Chat"])  # 会话级
scope.set_module("onebot11", bot_id="123456", modules=["Music"], merge=True)      # 与现有条目并集
scope.set_module("onebot11", bot_id="123456", modules=["Chat"], persist=False)    # 仅运行时

# 读 / 删
scope.get_module("onebot11", bot_id="123456")   # {"modules": ["Chat"], "blocked": []}
scope.delete_module("onebot11", bot_id="123456")
```

> `merge=True` 是**写时并集**（与该级现有绑定合并条目）；跨级解析期的
> `merge = true` 配置键见上文[绑定继承](#绑定继承merge)——两者是独立机制。

> **运行时绑定（`persist=False`）语义**：运行时绑定保存在独立的覆盖层中，
> **任意后续配置写入 / 配置文件热更新都不会冲掉它们**（配置树重建后按写入顺序
> 自动重放，含运行时删除）。它们不落盘，进程重启后丢失；模块卸载时该模块写入的
> 运行时绑定会被兜底清理。随后对同一路径执行 `persist=True` 写入（用户持久化语义）
> 将取代运行时规则。

### ② 身份维度

```python
# 绑定策略（层级由参数决定：user > session > bot > adapter；allow / deny 二选一）
scope.set_identity("onebot11", user_id="u_bad", deny=True)
scope.set_identity("onebot11", user_id="spam_*", deny=True)    # 键支持 glob / re: 正则
scope.set_identity("onebot11", bot_id="123456", session_id="g9", allow=True)

# 读 / 删
scope.get_identity("onebot11", user_id="u_bad")   # {"deny": True}
scope.delete_identity("onebot11", user_id="u_bad")
```

### ③ 出站维度

```python
# 设置限制规则（allow: str|list；deny: bool|str|list；整规则替换语义）
scope.set_action("MyModule", "send", deny=True)                    # 全禁发送
scope.set_action("MyModule", "send", allow=["Text"])               # 仅允许发文本
scope.set_action("MyModule", "api", deny=["set_*", "leave_*"])     # 禁管理类 API

# 读 / 删
scope.get_action("MyModule", "send")       # {"allow": ["Text"]} 原始规则
scope.delete_action("MyModule", "send")    # 移除单动作
scope.delete_action("MyModule")            # 移除该模块全部动作限制
```

### 通用

```python
scope.get("platforms")   # 字典式兜底：点分路径读任意节
scope.topology()         # 全量配置树（供 Dashboard）
scope.stats()
# {"module_calls": .., "module_filtered": .., "identity_checks": .., "identity_denied": ..,
#  "action_checks": .., "action_denied": .., "cache_hits": .., "cache_misses": ..}
scope.reset_stats()
scope.clear()           # 清空全部配置（仅内存生效）
```

### 高级：字典式点分路径兜底

维度化方法覆盖日常场景；需要直达任意节点（或未来新增的维度）时，
可用字典式 API——`get` / `set` / `delete` 接受点分路径（dict 深合并、写后立读），
并提供 `scope[path]` / `scope[path] = v` / `del scope[path]` / `path in scope` 协议：

```python
scope.set("bots.onebot11.123456", {"modules": ["Chat"], "blocked": []})
scope.set("identity.users.onebot11.u_bad", {"deny": True})
scope.get("actions.MyModule.send")

scope["platforms.onebot11"]        # 读（不存在抛 KeyError）
scope["platforms.onebot11"] = {...}  # 写
del scope["platforms.onebot11"]      # 删
"actions.MyModule" in scope          # 存在性
```

## 拦截可观测：`scope.blocked` 事件

作用域拦截（模块过滤 / 身份拒绝）发生时会广播生命周期事件 **`scope.blocked`**，
让"谁被拦、在哪一层被拦"可订阅、可统计、可在 Dashboard 呈现——拦截默认
不回复，但不再是不可知的黑盒。

| 字段 | 说明 |
|------|------|
| `dimension` | `"module"`（模块维度过滤）/ `"identity"`（身份准入拒绝） |
| `module` | 被过滤的模块名（仅模块维度） |
| `platform` / `bot_id` / `session_id` / `user_id` | 拦截发生的来源上下文 |

```python
from ErisPulse.Core.lifecycle import lifecycle

@lifecycle.on("scope.blocked")
def on_blocked(data):
    print(f"已拦截：{data['dimension']} {data.get('module') or data.get('user_id')}")
```

- 事件经 `fire` 后台广播（无监听者时零开销，不拖热路径）
- 缓存命中的重复拦截**不**重复广播——同一组合只在缓存失效时广播一次
- 与 `adapter.event.blocked`（中间件否决）相区分：那个是事件级丢弃，本
  事件是作用域准入门的模块 / 身份过滤

## 缓存与热更新

- `is_allowed` / `is_identity_allowed` / `is_action_allowed` 结果带 **LRU 缓存**
  （`scope.cache_size` 可调），`set` / `delete` /
  配置热更新（`config.updated` / `config.set`）自动失效
- 所有维度配置改了**立即生效**，无需重启
- 作用域是"逐事件"判断，不跨事件记忆：配置变了，下一条事件即按新规则

## 配置格式校验

加载 / 热更新时逐节校验配置格式：类型错误的节（如 `platforms` 写成了字符串）、
非法的出站规则（如 `allow` 写成数字）、未知动作名、未知的顶层键（如 `alow` 拼写错误）
会输出 **WARNING** 并忽略对应节 / 条目，其余合法配置照常生效——写错不再静默失效。

## 常见问题与注意事项

### 1. 配置层级与覆盖

- 模块维度：会话级 > Bot 级 > 平台级，**整体覆盖**（子级 `merge = true` 时逐条目并集）。
  想"平台允许 Chat，Bot 再加 Music"，可在 Bot 级写 `merge = true`，或同时列出两者
- 身份维度：用户 > 会话 > Bot > 适配器，取**最具体**的已配置策略（可做例外放行）
- 命令用户黑白名单：精确命令名优先于 glob 键（见 `event.overrides.acl`）

### 2. 模块/命令没反应

先怀疑作用域而不是模块本身：

```python
from ErisPulse import sdk

print(sdk.scope.is_allowed(event.get_platform(), bot_id, "MyModule", session_id))
print(sdk.scope.is_identity_allowed(event.get_platform(), bot_id, session_id, user_id))
print(sdk.scope.stats())   # module_filtered / identity_denied > 0 说明有拦截记录
```

被过滤默认不回复（模块维度与身份维度，避免暴露规则），但会广播 `scope.blocked` 生命周期事件、统计持续累计；
命令维度被 ACL 拒绝会显式回复"权限不足"。

### 3. 出站动作被拒时排查

```python
from ErisPulse import sdk

print(sdk.scope.get("actions.MyModule"))
print(sdk.scope.stats())   # action_denied > 0 说明有调用被拦截
```

拦截是**显式**的：被拒调用返回 `retcode = 34601` 的标准失败响应（不发起网络请求）。

### 4. 会话标识跨平台隔离

`(platform, session_id)` 组合才是唯一标识。`scope.sessions.onebot11."789"`
只作用于 onebot11，不影响 telegram 上同为 `789` 的会话。身份维度的用户键同理。

## 拓扑树 API

`ModuleManager.get_topology()` 与 `AdapterManager.get_topology()` 提供模块/适配器归属关系数据，
`sdk.get_topology()` 一键聚合（含作用域 `scope`）：

```python
from ErisPulse import sdk

topology = sdk.get_topology()
# {
#   "modules": {                                   # 模块 → 拥有的资源
#     "Chat": {
#       "loaded": True, "enabled": True,
#       "commands": ["chat", "translate"],
#       "handlers": {"message": 2, "notice": 1},
#       "routes": {"http": ["/Chat/api"], "ws": [], "sse": []},
#       "lifecycle_hooks": 3,
#     }
#   },
#   "adapters": {                                  # 适配器 → Bot → 作用域
#     "onebot11": {
#       "status": "started", "enabled": True,
#       "bots": {"123456": {"status": "online", "scope": {...}}},
#       "scope": {"modules": [...], "blocked": [...]},
#     }
#   },
#   "scope": {                                     # 作用域（模块 / 身份 / 出站动作）
#     "platforms": {...}, "bots": {...}, "sessions": {...},
#     "identity": {"adapters": {...}, "bots": {...}, "sessions": {...}, "users": {...}},
#     "actions": {...},
#   },
# }
```

- 模块拓扑聚合了该模块注册的命令、事件处理器、HTTP/WS/SSE 路由与生命周期钩子，便于绘制模块资源树。
- 适配器拓扑聚合了各适配器状态、下属 Bot 状态及平台级/Bot 级作用域绑定（模块维度）。
- **JSON 安全输出**：`get_topology(json_safe=...)` 默认 `True`，返回的结构可直接 `json.dumps`——模块 `info` 仅保留纯数据的 `meta` 子表（丢弃 `module_class` / `strategy` 等运行时对象），并对其余节点（含适配器作者塞入 Bot `info` 的任意对象）做兜底净化（类对象取 `__name__`、不可序列化对象退化 `str()`）。Dashboard / WebUI 可直接序列化返回；需要原始对象时传 `json_safe=False`。



### 归属权（owner）系统

# 归属权（owner）系统

> [!TIP]
> **什么时候需要读这篇**：排查资源泄漏、理解卸载清理链路或声明归属资源时。不需要则跳过，不影响其它功能的使用。

> **读完你会知道**：owner 上下文如何自动归属资源、归属资源全景表、卸载/禁用时
> 清理链的完整时序，以及哪些资源不随卸载清理（设计边界）。
>
> **本篇不涉及**：资源"何时生效"的权限判定（见[作用域（scope）](scope.md)）；
> 后台任务的推荐写法与强制取消边界（见[生命周期管理 · 后台任务归属与自动取消](lifecycle.md#后台任务归属与自动取消)）。


归属权是模块"即插即用"的基石：模块在加载期间注册的一切框架资源自动记名，
卸载/禁用时按记名一键回收——模块作者只需声明资源，无需手写清理逻辑。

> **相关系统**：作用域（scope）在事件分发时决定"资源是否生效"，
> 归属权在生命周期中决定"资源归谁、谁卸载时被回收"。
> 作用域详见[统一控制面（scope）](scope.md)，后台任务详见
> [生命周期管理](lifecycle.md#后台任务归属与自动取消)。

{!--< tips >!--}
1. 归属在**注册瞬间**按 `current_owner` 自动记录，模块代码零改动
2. 卸载/禁用共用同一条清理链（`_cleanup_module_registrations`），每步失败仅告警不中断
3. 用户配置语义的资源（持久化覆写 / scope 规则 / 命令 ACL）**不**随模块卸载清理
4. 工具模块托管的外部句柄可用 `on_cleanup(cb)` 挂入清理链，对方模块卸载时自动回调（见[工具模块指南](#工具模块指南托管其它模块的句柄)）
{!--< /tips >!--}

## owner 上下文机制

owner 通过上下文变量 `current_owner` 传递（`ErisPulse.runtime.context`）：

```python
from ErisPulse.runtime import owner_scope, get_current_owner

with owner_scope("MyModule"):
    # 此区间内注册的一切资源自动归属 MyModule
    assert get_current_owner() == "MyModule"
```

框架在以下时机自动注入 owner（模块/适配器代码无需手动包裹）：

| 时机 | owner 值 | 位置 |
|------|----------|------|
| 模块 `load()` | 模块名 | 实例化 + `on_load` 全程 |
| 适配器 `start()` / `restart()` | 平台名 | 适配器启动全程 |
| `activate_on` 懒加载 stub 注册 | 模块名 | 占位命令/处理器注册 |
| 事件处理器执行期 | 处理器归属模块名 | handler / 命令入口重注入 |
| 入口脚本（`__main__`）顶层直接调用注册型 API | `__main__`（入口 owner） | 无 owner 上下文时的隐式归属，见下节 |

执行期重注入意味着：模块在 `on_load` 里声明的命令处理器**运行中**调用
注册型 API（如 `sdk.adapter.on()`、`overrides.*.set(persist=False)`），
同样会自动归属本模块。

### 入口脚本的隐式归属

嵌入式写法（直接在 `main.py` 里写处理器）没有模块 / 适配器承载。入口脚本
顶层**直接调用**的注册型 API 在无 owner 上下文时归属入口 owner `__main__`，
覆盖：命令、事件处理器、`sdk.adapter.on()` / `middleware`、路由（装饰器与
`register_*_route`）、路由中间件与首页入口、生命周期钩子、日志订阅、主人身源
provider、自定义会话类型、平台事件方法注入、对话恢复工厂、连接登记。

- **回收**：`ownership.reclaim("__main__")` 一次性回收；`sdk.uninit()` 自动执行，
  同进程反复 `init()` / `uninit()` 不会叠加
- **可见性**：`ownership.counts("__main__")` 查看在册资源；入口 owner 随进程存活，
  不计入孤儿扫描
- **作用域**：入口脚本资源不参与模块维度的作用域过滤（与归属前行为一致）
- **执行期**：入口处理器运行期间 `current_owner == "__main__"`，其内派生的后台
  任务归属入口 owner

边界：归属只认**直接调用方**——只有在入口脚本顶层、或入口脚本内定义的函数 /
处理器里直接注册才归属。经入口脚本导入的其它文件（如 `handlers.py`）里注册的
资源仍无归属，需要回收时用 `owner_scope("名字")` 显式包住；处理器之外直接
创建的后台任务无归属，由 `sdk.uninit()` 的全局兜底取消；路由装饰器仍需显式
命名空间（`@sdk.router.get("MyApi", "/path")`）。

### bind_owner：把归属缝进回调与线程入口

`owner_scope` 作用于代码块；`bind_owner(fn)` 把上下文"缝进"函数本身——
包装瞬间捕获 `current_owner`，此后无论谁、从哪个线程或事件循环调用，都以
原 owner 身份执行。新线程默认空上下文（Timer / watcher / 第三方线程池的
触发路径 `current_owner` 为 None），其内创建的任务不进归属表、模块卸载时
取消不掉（跨 loop 残留的来源之一），经包装后归属随身携带：

```python
from ErisPulse.runtime import bind_owner

class MyModule(BaseModule):
    async def on_load(self, event):
        # 交给第三方调度器 / 线程池前先包装：
        external_scheduler.submit(bind_owner(self._poll))

    async def _poll(self):
        # 运行期间 current_owner == "MyModule"，卸载时可被正确回收
        ...
```

- `async` 函数保持 `async`，owner 跨全部 `await` 生效；普通函数仅在同步
  执行期间生效
- 框架自有入口（`self.spawn()` / 命令处理器）已自动携带归属，本函数只用于
  **框架之外的触发路径**（外部调度器、`threading.Timer`、回调注册表等）

## 归属资源全景

模块在加载上下文内注册的以下资源均记录归属，卸载/禁用时自动回收：

| 资源 | 注册方式 | 清理调用 |
|------|----------|----------|
| 命令 | `@command()` / 命令 dict 声明 | `command.unregister_by_owner()` |
| 事件处理器 | `@message` / `@notice` / `@request` / `@meta` | `handler.unregister_by_owner()` |
| 适配器事件监听 | `sdk.adapter.on()` / `raw=True` | `adapter.unregister_handlers_by_owner()` |
| 适配器中间件 | `@sdk.adapter.middleware` | 同上 |
| 路由（HTTP/WS/SSE） | `router.http()` / `websocket()` / `sse()` | 按命名空间 + 按 owner 双重兜底 |
| 路由中间件 | `@router.middleware()` / `add_middleware()` | `router.unregister_all_by_owner()` |
| Dashboard 首页入口 | `router.register_home_entry()` | `unregister_home_entries_by_owner()` |
| 自定义会话类型 | `register_custom_type()` | `unregister_custom_types_by_owner()` |
| 平台事件方法注入 | `register_event_method()` / `register_event_mixin()` | `unregister_event_methods_by_owner()`（模块卸载自动回收，旧闭包不再泄漏） |
| 后台任务 | `self.spawn()` | `cancel_owner_tasks()` |
| 外部归属清理钩子（工具模块托管） | `runtime.on_cleanup(cb)` | `run_owner_cleanups()`（卸载/禁用/适配器关闭链内触发） |
| 生命周期钩子 | `lifecycle.register()` | `lifecycle.unregister_by_owner()` |
| 主人身源 provider | `master.provider` | `master.unregister_by_owner()` |
| i18n 翻译键 | `I18nClass` 声明（domain=模块名） | `i18n.unregister_domain()` |
| 事件覆写（运行时） | `overrides.*.set(persist=False)` | `overrides.unregister_by_owner()` |
| 交互会话（wait_reply 等待 / 租约） | `event.wait_reply()` / `sdk.interaction.acquire()` | `interaction.cancel_by_owner()`（等待方立即收到取消） |
| 上下文数据 | `runtime/context` 按 owner 记录 | 按模块精确清理 |

适配器侧的对应资源（以平台名为 owner）在适配器 `shutdown()` / `restart()`
时由 `_cleanup_adapter_resources` 回收，另含：

| 资源 | 清理调用 |
|------|----------|
| 适配器自有的 `on()` 处理器与中间件 | `adapter.unregister_handlers_by_owner(platform)` |
| 平台事件方法扩展（`EventMixin`） | `unregister_platform_event_methods(platform)` |
| 自定义会话类型 | `unregister_custom_types_by_owner(platform)` |
| 交互会话（该平台挂起的 wait_reply / 租约） | `interaction.cancel_by_platform(platform)` |
| i18n 翻译域（domain=配置键） | `i18n.unregister_domain(配置键)` |
| 细颗粒命名空间路由 | `router.unregister_all_by_owner(platform)` |
| 外部归属清理钩子 | `run_owner_cleanups(platform)` |
| 经 `track()` 登记的外部资源 | `release_owner_tracked(platform)` |

## 卸载/禁用清理序列

`unload()` 与 `disable()` 共用同一条清理链（每步独立 try/except，
失败仅记日志，**不中断后续清理**）：

```mermaid
flowchart TD
    A["unload / disable"] --> B["on_unload()（超时保护）"]
    B --> C["兜底取消后台任务（cancel_owner_tasks）"]
    C --> C1["外部归属清理钩子<br/>（工具模块 on_cleanup 登记，run_owner_cleanups 触发）"]
    C1 --> D["_cleanup_module_registrations<br/>＝ 归属权门面 ownership.reclaim_sync()"]
    D --> D1["i18n 翻译域"]
    D1 --> D2["路由：命名空间 + owner 兜底<br/>（按路由对象同一性精确删除，<br/>含中间件 / 首页入口）"]
    D2 --> D3["适配器事件处理器 / 中间件"]
    D3 --> D4["命令 + 事件处理器"]
    D4 --> D5["自定义会话类型"]
    D5 --> D5b["平台事件方法注入"]
    D5b --> D6["运行时事件覆写（persist=False）"]
    D6 --> D7["主人身源 provider"]
    D7 --> D8["生命周期钩子"]
    D8 --> E["移除 SDK 属性 + 懒加载代理"]
    E --> F["自动轻审计：孤儿 owner 告警"]
```

`sdk.uninit()` 退出时另有全局兜底：全部适配器 shutdown → 全部模块 unload →
`router.stop()`（清空路由/中间件/首页入口）→ `cancel_all_background_tasks()` →
清空事件处理器与钩子。

## 归属权统一门面（ownership）

清理链的十六个步骤收敛在归属权统一门面 `ErisPulse.Core.ownership` 下，
四个动词覆盖"注销、计数、扫描、审计"——子系统各自的 `*_by_owner` 注销
函数保持不变，作为门面的内部实现：

| 动词 | 用途 |
|------|------|
| `ownership.reclaim(owner)` | 统一注销 owner 名下全部资源（任务取消 → 清理钩子 → 注册类资源；异步完整版） |
| `ownership.reclaim_sync(owner)` | 注册类资源注销（同步版，供同步卸载路径） |
| `ownership.counts(owner=None)` | 只读统计 owner 在册资源（None 为全部 owner） |
| `ownership.orphans()` | 孤儿扫描：资源在册而 owner 已注销（泄漏实锤清单） |
| `ownership.audit(owner, deep=)` | 泄漏审计报告（计数 + 孤儿 + 可选 gc 实例普查） |

```python
from ErisPulse.Core import ownership

ownership.reclaim_sync("MyModule")       # {'commands': 1, 'routes_http': 2, ...}
ownership.counts("MyModule")             # 在册资源计数
ownership.orphans()                      # [{"owner": "ghost", "total": 2, ...}]
```

**审计入口**：

- 卸载 / 重载后**自动轻审计**：发现孤儿 owner 资源即 WARNING 告警（零开销计数扫描）
- `sdk.module.audit(name, deep=True)`：模块实例 gc 普查——实例不可回收时
  给出引用方类型（定位"谁攥着旧实例"）；有全局暂停开销，仅显式排障使用
- 深普查属显式操作，不设配置键、不做自动修复

## 嵌套生命周期（ownership.nest）

> 本节特性需要 ErisPulse **2.12+**。

允许一个模块（父）托管另一批 owner（子），父被回收时子整体回收。典型场景：
脚本引擎模块内跑子插件、Dashboard 托管面板扩展、工具模块代管外部注册表条目。

```python
from ErisPulse.Core import ownership

ownership.nest("ScriptEngine", "ScriptEngine.plugin_a")
ownership.nest("ScriptEngine", "ScriptEngine.plugin_b")

ownership.nested_children("ScriptEngine")
# frozenset({"ScriptEngine.plugin_a", "ScriptEngine.plugin_b"})

ownership.unnest("ScriptEngine", "ScriptEngine.plugin_a")
```

| 项 | 约定 |
|----|------|
| 回收顺序 | 子先于父；同级按注册逆序（后注册的先回收） |
| 回收范围 | 资源级（任务 / 连接 / 路由 / 命令 / tracked 资源 / 清理钩子），**不触发子的模块级 `on_unload`** |
| 环检测 | `nest` 拒绝自环与已存在的反向链，返回 `False` 并告警 |
| 子先亡 | 子被独立回收（`reclaim` / `reclaim_sync`）时自动 `unnest`，父侧不保留悬挂关系 |
| 超时 | 单个子回收受 `CLEANUP_CALLBACK_TIMEOUT_SECS` 约束；超时告警、移除父子关系并继续 |
| 可观测 | `ownership.counts(parent)` 增加 `nested` 计数；`ownership.orphans()` 对嵌套关系做传递闭包，父已消失的残留关系仍会暴露 |

**为什么不触发子的 `on_unload`**：模块完整卸载需要走管理器级流程（懒代理、
sdk 属性、事件广播），而 `ownership` 门面只负责资源回收，跨层调用会引入
卸载锁重入风险。需要子的 `on_unload` 时，由父在自己的 `on_unload` 里显式调用：

```python
await self.sdk.module.unload(child, reason="cascade")
```

同步入口（如 `sdk.module.disable`）会先标记异步级联，后台任务回收子资源；
`reclaim_sync` 只在没有异步级联进行时自行级联子的注册类资源。

## 热重载失败回滚

热重载为"**卸载前快照 → 失败自动恢复 → 重放 on_load**"：新版本语法错误、
依赖缺失、加载失败时，旧实例与注册状态（注册表条目、sdk 属性、sys.modules
条目）自动还原，随后在归属上下文内**重放旧实例的 `on_load`**（`reason`
为 `"rollback"`），让卸载阶段断开的外部资源重新建立；结束后发射
`module.rollback` 事件（载荷 `{module_name, success}`）。

适配器热重载失败同样恢复旧注册态；旧实例原处于运行态且旧启动任务已结束时，
回滚后会重放 `start()`，并发射 `adapter.rollback` 事件（载荷
`{adapter_name, replayed, success}`）。断连 / bot offline 等 unload 副作用
仍不可撤销。重放与 `adapter.rollback` 事件需要 ErisPulse **2.12+**。

边界说明：

- 重放失败或超时**只告警**，不回滚回滚——旧实例停留在"已收尾"状态
  （与 2.11.2 及更早行为一致），日志会明确提示
- 第三方在运行期手动缓存的对旧实例的引用不在恢复范围
- 目标包已被卸载（entry-point 消失）视作卸载成功，不做回滚
- `on_unload` 载荷携带 `reason`（`unload` / `reload` / `disable` /
  `cascade` / `dormant` / `load-failed`），模块可在 `reload` 时推迟关闭
  需要跨重载存活的资源

热重载的完整能力边界、跨循环语义与模块侧守则见下节。

## 热重载边界

热重载能替换代码、重建注册、回滚失败的重载——但它**不是进程重启**。
回收的是**归属权系统登记在册的运行时资源**；不属任何 owner 的资源、用户
配置语义的数据、第三方库内部缓存的引用，都不会随重载消失。

### 能力边界

| 对象 | 重载后行为 | 说明 |
|------|-----------|------|
| 模块代码 / 类定义 | 支持，重新导入 | 旧 `sys.modules` 条目被清理 |
| `on_unload` / `on_load` | 支持，按序触发 | 失败回滚时重放 `on_load`（见上节） |
| 命令 / 处理器 / 路由 / 生命周期钩子 | 支持，自动注销再注册 | 经归属回收链清理 |
| `spawn_background` / `spawn_later` / `spawn_thread` | 支持，按 owner 取消 | 线程只登记观测、无法强杀 |
| 主循环上任何 `asyncio.create_task` | 支持，自动归属取消 | 任务工厂拦截（含第三方库内部创建） |
| 存储桥接循环上派生的任务 | 支持，自动归属取消 | 桥接循环同样装了任务工厂 |
| `ownership.track()` 登记的资源 | 支持，调用 `release()` | 任务工厂够不着的 Loop-bound 资源 |
| `on_cleanup` 钩子 | 支持，触发 | 工具模块借此抛弃托管的句柄 |
| 持久化覆写（`persist=True`）/ 配置文件 | 不处理，保留 | 用户资产 |
| 第三方库内部缓存的对象引用 | 不处理 | 框架看不到，需模块自行解引用 |
| 模块自己 `new` 的事件循环 / 裸线程 | 不回收 | 见下方守则 |

### 三层资源治理

1. **无感拦截层**——事件循环级任务工厂。owner 上下文内任何任务创建自动归属，
   覆盖主循环与存储桥接循环。
2. **归属化调度层**——`spawn_background` / `spawn_later` / `spawn_thread`。
3. **合作式登记层**——`ownership.track()` / `on_cleanup()`，用于结构性
   够不着的资源（Loop-bound 连接池、第三方 client）。

### 事件循环边界

| 循环 | 谁创建 | 装任务工厂 | 用途 |
|------|--------|-----------|------|
| 主循环 | `sdk.run()` / `sdk.init()` | 已安装 | 全部业务代码 |
| 存储桥接循环 | `AsyncBridge`（首次同步存储调用） | 已安装 | 同步存储 API 的后台执行 |
| 临时循环 | `spawn_background` 兜底 | 未安装，用完即关 | 主循环未就绪时的最后手段 |

**临时循环是最后手段**：它会同步阻塞调用线程，且循环关闭后协程内部再派生的
子任务会丢失（日志有 `temp_loop_fallback` 警告）。看到该警告说明模块在错误
的时机调度了后台任务。

**跨循环取消是尽力而为**：`cancel_owner_tasks` 发现任务在其它仍在运行的循环
上时，用 `call_soon_threadsafe` 投递取消并打 `cross_loop_task_residual`
警告，但**不等待**其结束（跨循环等待不安全）。看到该警告应检查是否自建了
事件循环。

**取消等待有上限**：`cancel_owner_tasks` 对同循环任务发出取消后，最多等待
超时时间即返回。任务吞掉 `CancelledError` 时不会被无限等待，该任务会残留到
自行结束或进程退出——处理器与后台任务不应吞掉取消。

### 模块侧守则

```python
# 推荐
spawn_background(self._poll())            # 归属化后台任务
spawn_later(30, lambda: self._cleanup())  # 归属化延迟任务
spawn_thread("poller", self._loop_body)   # 归属化线程（入口自动带 owner）
ownership.track(pool)                     # 显式登记 Loop-bound 资源
await sdk.storage.aget(key)               # 异步上下文直接用异步 API

# 避免
asyncio.create_task(self._poll())         # 裸调用：无引用易被 GC
asyncio.new_event_loop()                  # 自建循环：归属体系完全够不着
threading.Thread(target=self._loop_body)  # 裸线程：入口无 owner 上下文
self._storage.get(key)                    # 异步上下文里同步调存储：阻塞主循环
```

### 排查清单

1. 日志有 `cross_loop_task_residual`？→ 有资源落在自建循环上
2. 日志有 `temp_loop_fallback`？→ 后台任务在主循环就绪前被调度
3. 报 `attached to a different loop`？→ 检查是否自建循环或跨循环复用连接对象
4. `ownership.orphans()` 有输出？→ 有 owner 名下资源在卸载后仍存活

## 设计边界：哪些资源不随卸载清理

归属权只回收**模块代码注册的运行时资源**。以下资源属**用户配置语义**
（控制权在用户，可能刻意配置），模块卸载后随配置持久保留：

| 资源 | 语义 | 说明 |
|------|------|------|
| `overrides.*.set(persist=True)` | 持久化覆写 | 写入配置文件，跨重启生效；模块卸载不删（用户显式配置） |
| `scope.set_action()` 等作用域规则 | 权限控制面 | 由用户/Dashboard 管理，卸载模块不回收规则 |
| `overrides.acl.set(persist=True)` | 命令 ACL | 同上 |
| Conversation `save()` 持久化 | 多轮对话存档 | 数据资产不清理 |

运行时临时写入（`persist=False`）则随 owner 回收——**持久化与否即
"用户资产"与"模块运行时状态"的分界线**。

## 内部实现：归属如何工作

**一句话**：归因链（contextvar 传播）决定"记在谁头上"，取消链（任务登记表）决定"卸载时能否被取消"——两条链路独立运作，资源被正确清理需二者兼备。

归属系统由**两条独立链路**构成，理解它们的分工是排查归属问题的前提：

### 归因链（contextvar 传播）

`runtime/context.py` 的 `current_owner` 等 ContextVar 负责**归因**——
"此刻这段代码注册的资源/发起的调用记在谁头上"。传播规则遵循 Python
contextvars 语义：

| 执行路径 | context 是否传播 | 归因结果 |
|---------|----------------|---------|
| 同步调用链 / `await` 链 | ✅ 传播 | 正确归因 |
| `owner_scope` 内 `asyncio.create_task` | ✅ 传播（task 拷贝创建时刻的 context） | 任务**内部**的框架调用正确归因 |
| `run_in_executor` / 裸线程 | ❌ 不传播 | 归因丢失 |
| 自建事件循环 | ❌ 不传播 | 归因丢失 |

> 归因 ≠ 登记：context 传播只影响"记在谁头上"，资源能否被清理
> 取决于是否进入了下述取消链。

### 取消链（任务登记表）

`runtime/tasks.py` 的 `_owner_tasks` 登记表负责**生命周期**——
"owner 名下有哪些未完成任务，卸载时统一取消"。任务进入登记表的途径：

1. **显式调度**：`spawn_background()` / `self.spawn()` → 创建时捕获
   `current_owner`（或显式 `owner=` 参数）→ 登记入表；
2. **Task Factory 自动登记**（2.8.3）：`install_owner_task_factory()`
   在框架启动时安装到主事件循环——**任何**任务创建（含第三方库内部的
   `create_task`）经过工厂时读取 `current_owner`，非 None 即登记。

登记表自清理：每个任务带 `done_callback`，完成即从表中移除，无泄漏。

### 取消时序（模块卸载）

```
module.unload()
  → on_unload(event)                    # 模块自行清理（兜底超时保护）
  → 框架注销该 owner 的命令/事件/钩子/路由
  → cancel_owner_tasks(owner)           # 任务登记表兜底取消
      → 逐个 task.cancel()              # 排除当前执行取消逻辑的任务自身
      → await gather(pending, timeout)  # 等待回收（超时不再阻塞）
```

### 排查思路

- **资源没被清理** → 查登记表：`get_owner_tasks("MyModule")` 是否含该任务；
  不含即注册路径未经过归属链（import 期 / 线程 / 独立循环），对照上表定位。
- **归因错误** → 查 `get_current_owner()` 在出错时刻的值；异步延迟执行
  （回调/任务）的归因取自创建时刻 context，而非执行时刻。

## 模块作者指南

### 推荐写法

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command
from ErisPulse.runtime import owner_scope, spawn_background

class MyModule(BaseModule):
    async def on_load(self, event):
        # 框架资源：自动归属，无需手动清理
        self.task = self.spawn(self.polling())      # 后台任务
        sdk.router.register_home_entry("我的模块", "/my")  # 首页入口

        # 模块自有资源：包进 owner_scope 即纳入归属体系
        with owner_scope("MyModule"):
            self.client.on_event(self._handle)      # 假想的自定义注册

    async def on_unload(self, event):
        # 框架资源已被自动回收，只需清理 owner_scope 覆盖不到的自有资源
        await self.client.close()
```

### 注意事项

- **import 期注册无归属**：模块顶层（import 时）注册的钩子/处理器发生在
  `owner_scope` 之前，会被视为框架级资源（owner=None）而**不被清理**。
  一律放到 `on_load()` 内注册。入口脚本 `__main__` 的顶层注册是例外：隐式
  归属入口 owner（见上文[入口脚本的隐式归属](#入口脚本的隐式归属)）。
- **自定义 domain 的 i18n 注册**：`i18n.register(domain=...)` 的 domain
  不等于模块名时不会被自动回收，请保持 domain=模块名。
- **后台任务推荐 `self.spawn()`**：2.8.3 起裸 `asyncio.create_task` 也会**自动隐式归属**
  （Task Factory 自动登记，卸载时兜底取消）；但 `self.spawn()` 仍是推荐写法——
  支持非主循环线程调度回主循环、显式 `owner=` 指定与 fire-and-forget 防 GC。
  **2.8.3 之前**的版本裸任务不归属，必须用 `self.spawn()`。
- 清理链"失败仅告警"：单步清理异常不会阻断其余资源回收，日志 DEBUG/WARNING
  级别可见，排障时可开启 TRACE。

### 注册时机 → 归属结果对照表

| 注册场景 | 归属结果 | 说明 |
|---------|---------|------|
| `on_load()` 内经框架 API（命令/事件/lifecycle/路由装饰器）注册 | 归属模块 | 卸载时自动注销 |
| 模块顶层（import 期）注册 | **无归属**（owner=None） | 不被清理，请勿使用 |
| 入口脚本（`__main__`）顶层直接注册 | 归属入口 owner `__main__` | `sdk.uninit()` 回收；见[入口脚本的隐式归属](#入口脚本的隐式归属) |
| `self.spawn()` 创建的后台任务 | 归属模块 | 卸载时自动取消 |
| `owner_scope("Name")` 内经第三方 API 注册 | 归属模块 | 依赖第三方回调在 scope 内同步执行 |
| 裸 `asyncio.create_task`（含 `loop.create_task` / `ensure_future`） | **自动归属**（Task Factory，2.8.3+） | 创建瞬间读取 `current_owner`，owner 上下文内自动登记、卸载兜底取消；见下文[内部实现](#内部实现归属如何工作) |
| 第三方库异步回调（aiohttp / APScheduler 等）内部创建的任务 | **自动归属**（Task Factory，2.8.3+） | 回调执行时若 `current_owner` 已注入（如框架处理器执行期间），任务自动登记 |
| `run_in_executor`（线程池） | **无归属**（非 asyncio.Task） | 线程不受任务工厂管辖，须自行管理生命周期 |
| 独立事件循环（自建 loop）中的注册 | **无归属** | Task Factory 仅安装于主循环；contextvars 也不跨事件循环传播 |

> 原则：**归属跟随注册瞬间的 `current_owner` 上下文**；任何异步延迟、
> 线程池、独立循环都会脱离该上下文——需要归属时请显式进入 `owner_scope`。

## 工具模块指南：托管其它模块的句柄

**场景**：定时任务、注册表、连接池这类"工具模块"会替其它模块保管东西——
对方在 `on_load` 里调用 `sdk.Cron.on_trigger(handler)`，你的容器里就存下了
一个指向对方实例的回调。框架会自动清理对方注册的一切框架资源，但清理不了
你**私有容器里的引用**：对方卸载后你的容器还拉着它的实例，它就无法被
GC 回收（内存泄漏，`purge` 泄漏诊断报"不可回收"）。

**解法**：在登记对方东西的同一个函数里调用 `on_cleanup()`，
框架会在对方卸载 / 禁用时自动回调你的清理函数：

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.runtime import off_cleanup, on_cleanup

class CronModule(BaseModule):
    def __init__(self):
        self._entries = {}  # {模块名: 该模块托管的回调列表}

    def on_trigger(self, handler):
        # 自动识别调用方模块名（on_load 直接调用 / module.call 均正确），
        # 返回值是解析出的 owner，可直接用作记名键
        owner = on_cleanup(self._drop)
        self._entries.setdefault(owner, []).append(handler)

    def _drop(self, owner: str):
        """对方模块被卸载/禁用时由框架自动调用：抛弃它的句柄即可"""
        self._entries.pop(owner, None)

    async def on_unload(self, event):
        off_cleanup(self._drop)  # ③ 自己卸载前注销钩子，避免钩子表持有 self
```

框架保证的行为：

| 关注点 | 行为 |
|--------|------|
| 触发时机 | 对方模块 unload / disable，或适配器关闭——均在框架清理链内触发，早于 purge 泄漏诊断 |
| 调用方识别 | 直接调用取 `current_owner`；经 `module.call()` 被调用取调用方（`current_caller`）；也可 `on_cleanup(cb, owner="模块名")` 显式指定。**强制校验**：owner 无法解析（三种来源均缺失）时抛 `ValueError`——私有工具模块应在自身加载上下文内登记钩子 |
| 回调签名 | `cb(owner: str)`，同步 / 异步均可；异步带超时保护（`CLEANUP_CALLBACK_TIMEOUT_SECS`，默认 10 秒） |
| 容错 | 单个回调异常 / 超时只记日志，不影响其余钩子与清理链 |
| 重复登记 | 同一 `(owner, callback)` 幂等去重 |

**什么时候不需要**：如果对方注册的是框架资源（命令、事件处理器、路由、
后台任务……），框架已全自动清理（见上文[归属资源全景](#归属资源全景)）。
只有你私有容器里持有的对方句柄才需要 `on_cleanup`。
模块开发视角的速查版见
[最佳实践 · 工具模块](../developer-guide/modules/best-practices.md#工具模块托管别人东西时要接住卸载通知)。



### 影子模块与灰度转正

# 影子模块与灰度转正

> [!TIP]
> **什么时候需要读这篇**：需要灰度发布——新版本并行试运行、行为对比与转正回滚时。不需要则跳过，不影响其它功能的使用。

> **读完你会知道**：影子模块的五道隔离闸、行为 diff 的对齐方式、
> `promote` 转正与失败回滚流程，以及框架拦不住的诚实边界。
>
> **本篇不涉及**：普通模块的热重载与归属清理通用机制
> （见[归属权（owner）系统](ownership.md)）。


影子 = 同一模块的**新版本**，以独立 owner（如 `roll_shadow`）与线上旧版
并存试运行：它收到真实事件的**副本**、其出站被**拦截记账**而非真正发出——
在 `shadow_diff` 里对比两个版本的行为，确认无害后 `promote` 一键转正，
`dismiss` 随时放弃。**模块代码零改动，全程运行时 API 驱动**：与
`load / unload / reload` 同类的运维动作，Dashboard / 自定义管理模块直接
调用，没有任何配置项要写。

{!--< tips >!--}
1. 启动：``await sdk.module.shadow_start("roll", source="路径/到/v2")``
   ——新版代码以独立 owner（默认取路径名）与旧版并存
2. 影子不参与真实分发与依赖图：同名命令进影子目录、路由只登记不挂载、
   生命周期广播静默、平台事件方法注入不生效、`module.call` 与依赖解析仍指向 v1
3. 转正永远由人确认：``await sdk.module.promote_shadow("roll")``，失败
   自动回滚旧实例继续服务；``dismiss_shadow`` 随时放弃
{!--< /tips >!--}

影子 owner 默认取源路径名；路径名为空、非法或**与被灰度的模块名相同**时
（上传同名 whl 时源目录即包名），owner 回退为 ``<模块名>_shadow``。

## 快速上手

```python
# v2 代码：普通模块写法，零影子感知（任意目录，如 downloads/roll_v2/）
```

```python
# 线上机器人里（Dashboard / 管理模块调用），一行启动灰度：
await sdk.module.shadow_start("roll", source="downloads/roll_v2")
# → 影子以独立 owner "roll_v2" 与 v1 并存，出站被拦截记账

# 试运行期间对比行为：
report = sdk.module.shadow_diff("roll")
# {"shadow_owner": "roll_v2", "count": 3, "aligned": [...]}
```

- **v1 实际发送**：来自收件箱（transcript）的 bot 时间线
- **v2 意向发送**：影子账本（出站闸记录的"想发什么"）
- 两者按 `trace_id` 对齐——同一条消息，两个版本各自为什么触发/没触发、
  想发什么/实际发了什么，一目了然

确认无误后转正：

```python
await sdk.module.promote_shadow("roll")   # 转正，失败自动回滚 v1
await sdk.module.dismiss_shadow("roll")   # 或：放弃影子
```

## 五道隔离闸

| 闸 | 机制 |
|----|------|
| 事件副本 | 影子处理器收到事件的**独立副本**（带 `shadow` 标记）——影子的改写 / 认领 / 停止传播只作用于副本，不影响原事件链 |
| 出站闸门 | 影子的 `Send` DSL 与 `Api` 调用全部拦截记账（成功形状假响应），不真正发出——影子不会重复回复 |
| 存储覆盖层 | 影子的 KV 写进入内存覆盖层并丢弃落库；读先查覆盖层、未命中透传真库（灰度对着真实数据跑）；删除记墓碑 |
| 路由屏蔽 | 影子的 HTTP/WS/SSE 路由只登记不挂载；同名命令进影子命令目录、平台事件方法注入不生效 |
| 生命周期静默 | 影子不广播自身的生命周期事件、不参与生态依赖图（`module.call` 与依赖解析仍指向 v1，避免半成品被依赖） |

配置继承：影子默认**继承原模块的配置节**（否则灰度失真），转正后配置原地生效。

## 诚实边界（拦不住的）

- 走框架的发送 / API / KV 存储 / 统一 HTTP 客户端**全部拦得住**；
  模块绕过框架裸起 `aiohttp`、开线程写外部系统——框架拦不住
- **ORM 读写不在覆盖层语义内**（按行 overlay 无法在 SQL 层干净实现）——
  影子期间建议避免依赖 ORM 写隔离
- **影子源为本地路径**：新版代码以路径导入、独立 owner 装载。源与已安装的
  同名包并存——影子以带前缀的别名键导入，包内子模块解析到影子目录，
  已安装包不受影响（上传同名 whl 的灰度即此路径）
- 影子源包内若以**绝对导入自身包名**（`from mypkg import x`、`import mypkg.y`），
  解析到的仍是已安装的旧版子模块——只有相对导入（`from . import x`）解析到
  影子目录。包内互引用相对导入的模块灰度才是完整的新版行为
- 泄漏审计器（`sdk.module.audit`）可见影子资源归属；绕过框架的副作用
  至少不会无声

## 转正与回滚

`promote` 流程：快照当前版本（含级联依赖者）→ 完全卸载 → 影子实例退场 →
影子以真名注册加载 → 任一步失败自动回滚、旧实例继续服务（尽力而为语义：
`on_unload` 已执行的副作用不可撤销，回滚后旧实例处于已收尾态）。转正成功的
影子资源被回收、绑定解除；原模块配置节原地生效。`dismiss` 同样走标准卸载
（执行影子的 `on_unload`），不留残留实例。

**持久化提醒**：promote 是运行时切换——重启后仍以 v2 运行，需要把新版本
**持久化安装**（`pip install -U` 新版本 / 替换插件文件）。运行时切换不会
替你完成包管理。Dashboard 的「转正并持久化」会在转正成功后后台 pip 安装
上传时落盘的 whl 原件，把这一步自动化；普通 `promote` 不落盘。

## 三条硬边界

| 边界 | 说明 |
|------|------|
| pip 排他 | 影子期**只解包不安装**：whl 原件落盘到 `shadows/<module>/`，仅供转正后持久化；影子运行期间不会 pip 安装，避免覆盖已装包导致线上行为漂移 |
| promote 不落盘 | `promote_shadow` 只做运行时切换，不写包管理器；重启后回退 v1（配置中仍指向旧版本）。需要重启保持 v2 时用「转正并持久化」或手动 `pip install` |
| 第三方依赖 = 进程已装版本 | 影子 import 的第三方库用的是**当前进程已安装的版本**；whl 声明的新依赖不会自动安装，缺依赖时影子装载失败（错误原样抛出） |

> whl 摄取、`list_shadows` 与「转正并持久化」（`shadow_ingest_whl` /
> `shadow_promote_persist` / `shadow_persist_status`）需要 ErisPulse **2.12+**；
> 旧版 SDK 自动降级为基础影子（仅解包启动，无持久化），Dashboard 能力探测自动切换。

运维查询面：`sdk.module.list_shadows()` 返回当前全部绑定
`{原模块名: 影子 owner 名}`，供 Dashboard / 脚本聚合展示。

whl 摄取与「转正并持久化」的实现归属 SDK：解包 / 落盘 / pip
编排跟随 SDK 版本演进，Dashboard 只是调用入口。



### 启动流程与手动控制

# 启动流程与手动控制

> [!TIP]
> **什么时候需要读这篇**：需要手动驱动启动链路、定制启动顺序或排查启动失败时。不需要则跳过，不影响其它功能的使用。


ErisPulse 的 `await sdk.run()` / `await sdk.init()` 把一整条启动链路封装成了"一行代码"。但当你需要完全自定义启动流程（例如部分加载、动态注册、热插拔、注入自定义加载策略）时，就需要了解这条链路内部到底发生了什么、以及如何手动驱动每一步。

本文把启动链路拆解成独立的环节，说明各自的职责、调用顺序，并给出手动完整启动的示例。

> 本文假设你已经跑通过 [第一个机器人](../getting-started/first-bot.md)，了解 `sdk.run(keep_running=True/False)` 两种模式。本文聚焦于 `init()` **内部**的链路拆解，以及 `init()`/`init_task()`/`init_sync()` 等更底层的入口。

## SDK 顶层入口一览

除了 `run()` 的两种 `keep_running` 模式，SDK 还提供几个更底层的初始化入口，区别在于**异步性、返回值、以及是否包装异常**：

| 入口 | 异步性 | 返回值 | 异常处理 | 适用场景 |
|------|--------|--------|----------|----------|
| `await sdk.run(True)` | async，阻塞维持 | `None`（关闭时自动 `uninit`） | 模块/适配器错误被拦截，不拖垮进程 | 纯 bot 应用 |
| `await sdk.run(False)` | async，不阻塞 | `None`（不自动卸载） | 同上 | 初始化后执行自定义逻辑 |
| `await sdk.init()` | async，需 await | `bool` | 内部捕获组件异常，失败返回 `False` | 手动控制生命周期（配 `uninit()`） |
| `sdk.init_task()` | async，返回 Task 不阻塞 | `asyncio.Task` | 同 `init()` | 并发执行别的初始化、或事件循环尚未运行 |
| `sdk.init_sync()` | **同步**，阻塞当前线程 | `bool` | 同 `init()` | 命令行脚本、无事件循环的同步入口 |

> **常见误区**：`await sdk.init()` **并不等价于** `await sdk.run(keep_running=False)`。两点不同：① `init()` 返回 `bool`（失败时返回 `False`），`run()` 返回 `None`；② `init()` 只做初始化、**不自动卸载**，`run()` 在事件循环结束时自动 `uninit()`。因此需要手动配对卸载或自定义生命周期时，用 `init()` + `uninit()`。

## 启动链路总览

`sdk.init()`（确切说是其内部的 `Initializer.init()`）按以下顺序拉起整个框架：

```mermaid
flowchart TD
    A[0. 准备环境<br/>配置加载 / 异常处理] --> B
    B[1. 并行发现与加载<br/>AdapterLoader.load / ModuleLoader.load<br/>内部调用 Finder.find_all] --> C
    C[2. 注册适配器<br/>AdapterLoader.register_to_manager] --> D
    D[3. 启动适配器<br/>adapter.startup] --> E
    E[4. 注册模块<br/>ModuleLoader.register_to_manager] --> F
    F[5. 初始化模块<br/>ModuleLoader.initialize_modules<br/>实例化并挂载到 sdk] --> G
    G[6. 启动路由服务器<br/>router.start]
```

对应的核心组件：

| 层 | 组件 | 职责 |
|----|------|------|
| 发现 | `AdapterFinder` / `ModuleFinder` | 从已安装包的 entry-points 中**发现**适配器/模块 |
| 加载 | `AdapterLoader` / `ModuleLoader` | 发现 + 导入 + 读取元数据 + 判断启用/禁用，返回对象清单 |
| 注册 | `*Loader.register_to_manager` | 把对象登记到对应管理器 |
| 管理 | `sdk.adapter` / `sdk.module` | 维护适配器/模块实例，提供启停接口 |
| 初始化 | `ModuleLoader.initialize_modules` | 创建模块实例并挂载到 `sdk`（处理依赖拓扑排序） |
| 路由 | `sdk.router` | HTTP / WebSocket 服务器 |

> **重要**：`Finder` 和 `Loader` 是两层。`Loader` 内部**已经持有**一个 `Finder`（`AdapterLoader` 自带 `AdapterFinder`，`ModuleLoader` 自带 `ModuleFinder`）。绝大多数场景你只需要用 `Loader`，只有需要"只列出不导入"时才会单独用 `Finder`。

## 各环节详解

### 1. 发现层：Finder

Finder 只负责"找到有哪些包提供了适配器/模块"，不导入、不实例化。

```python
from ErisPulse.finders import AdapterFinder, ModuleFinder

adapter_finder = AdapterFinder()
module_finder = ModuleFinder()

# 查找所有已安装的适配器/模块 entry-points
adapter_entries = adapter_finder.find_all()    # list[EntryPoint]
module_entries = module_finder.find_all()      # list[EntryPoint]

# 按名称查找单个
entry = module_finder.find_by_name("MyModule")  # EntryPoint | None
```

每个 `EntryPoint` 可以 `.load()` 得到对应的类，但通常不用你手动调——Loader 会做。

#### 可插拔扩展点：entry-points

Finder 的发现协议就是 Python 的 entry-points：任何已安装的包在 `pyproject.toml` 里声明对应分组，装上即被发现、卸载即消失，框架零改动。框架开放的分组：

| 分组 | 发现方 | 登记内容 |
|------|--------|----------|
| `erispulse.adapter` | `AdapterFinder`（加载期读取） | 适配器类 |
| `erispulse.module` | `ModuleFinder`（加载期读取） | 模块类 |
| `erispulse.driver.storage` | `create_storage()`（创建存储实例前扫描；旧组 `erispulse.storage.backends` 兼容扫描） | 存储后端类 |

以自定义存储后端为例，包只需声明分组与导入路径：

```toml
[project.entry-points."erispulse.driver.storage"]
mydb = "my_erispulse_backend:MyStorage"
```

```toml
# 用户侧：改一行配置即启用
[ErisPulse.storage]
backend = "mydb"
```

适配器 / 模块同样只需声明分组，写法见 [发布指南](../developer-guide/publishing.md)。不走 entry-points 的场景（运行时动态注册）可在导入后直接调用注册函数：

```python
from ErisPulse.Core.storage import register_storage_backend

from my_erispulse_backend import MyStorage

register_storage_backend("mydb", MyStorage)
```

存储后端的完整契约（基类、方言、能力声明、配置声明）见 [存储后端](storage-backends.md)。

### 2. 加载层：Loader

Loader 在 Finder 之上做了"导入 + 读元数据 + 判断启用/禁用"。

```python
from ErisPulse.loaders import AdapterLoader, ModuleLoader
from ErisPulse import sdk

adapter_loader = AdapterLoader()
module_loader = ModuleLoader()

# load() 内部：调用 finder.find_all() → 逐个处理 entry-point → 返回三元组
adapter_objs, enabled_adapters, disabled_adapters = await adapter_loader.load(sdk.adapter)
module_objs, enabled_modules, disabled_modules = await module_loader.load(sdk.module)
```

`load()` 返回的三元组：

| 返回值 | 含义 |
|--------|------|
| `objs` (`dict`) | 名称 → 对象（适配器类 / 模块包装对象） |
| `enabled` (`list[str]`) | 被启用的名称（配置中未禁用） |
| `disabled` (`list[str]`) | 被禁用的名称 |

#### 加载失败时的诊断信息

当某个模块/适配器在加载或初始化阶段抛出异常时，框架会跳过该组件并继续加载其他组件，同时输出**用户代码帧摘要**，让你在默认 INFO 级别下即可定位出错位置，无需手动重开 DEBUG：

```
[ERROR] [ModuleLoader] 从 entry-point 加载模块 MyModule 失败，已跳过: 'NoneType' object has no attribute 'platform'
  → MyModule/Core.py:42 in on_load
      adapter = sdk.platform
  → AttributeError: 'NoneType' object has no attribute 'platform'
  → 提示: 将日志级别提高到 DEBUG 可查看完整堆栈；检查模块 MyModule 的实现代码
```

诊断信息通过 `ErisPulse.runtime.diagnostics` 模块生成，会自动过滤掉框架内部帧，只保留你的代码帧。如需在自定义加载逻辑中复用：

```python
from ErisPulse.runtime import log_diagnostic

try:
    risky_init()
except Exception as e:
    log_diagnostic(e)  # 自动提取用户代码帧并写入 ERROR 日志
```

该模块还提供 `extract_user_frame()`（返回结构化帧信息）和 `format_diagnostic_block()`（返回多行文本）两个底层函数。

### 3. 注册层：register_to_manager

把 Loader 产出的对象登记到管理器，让 `sdk.adapter` / `sdk.module` 能识别它们。

```python
# 注册适配器（返回 bool，表示是否全部成功）
await adapter_loader.register_to_manager(enabled_adapters, adapter_objs, sdk.adapter)

# 注册模块
await module_loader.register_to_manager(enabled_modules, module_objs, sdk.module)
```

注册后，适配器已登记到适配器管理器、模块已登记到模块管理器，但**都还未启动/实例化**。

### 4. 启动适配器

```python
# 启动所有已注册的适配器
await sdk.adapter.startup()
# 或指定平台
await sdk.adapter.startup("yunhu")
await sdk.adapter.startup(["yunhu", "telegram"])
```

> 注册 ≠ 启动。`register_to_manager` 只是登记；`startup` 才会调用适配器的 `start()`，建立与平台的连接。

### 5. 初始化模块

模块比适配器多一步——需要**实例化**并挂载到 `sdk` 上（这样你才能 `sdk.MyModule.xxx` 调用）。这一步还处理模块间的依赖声明与拓扑排序。

```python
success = await module_loader.initialize_modules(
    enabled_modules, module_objs, sdk.module, sdk
)
```

实例化成功后，模块会出现在 `sdk.<ModuleName>` 上。

### 6. 启动路由服务器

```python
await sdk.router.start(
    host="0.0.0.0",
    port=8000,
    ssl_certfile=None,
    ssl_keyfile=None,
)
```

路由服务器负责接收适配器的 Webhook / WebSocket 回调。不启动它，server 模式的适配器无法收消息。

## 完整手动启动示例

下面这段代码**等价于** `await sdk.init()` 的核心流程，但每一步都暴露在你手里，可以在任意环节插入自定义逻辑：

```python
import asyncio
from ErisPulse import sdk
from ErisPulse.loaders import AdapterLoader, ModuleLoader

async def manual_startup():
    # 0. 准备环境（加载配置、注册全局异常处理）
    #    _prepare_environment 是 init() 内部的前置步骤；手动流程也需先调用，
    #    否则 Loader 读不到配置，会把所有适配器/模块误判为禁用。
    if not await sdk._prepare_environment():
        print("环境准备失败")
        return False

    # 1. 创建加载器（内部各自持有 Finder）
    adapter_loader = AdapterLoader()
    module_loader = ModuleLoader()

    # 2. 并行发现与加载（与 init() 内部一致用 gather）
    (adapter_objs, enabled_adapters, disabled_adapters), \
    (module_objs, enabled_modules, disabled_modules) = await asyncio.gather(
        adapter_loader.load(sdk.adapter),
        module_loader.load(sdk.module),
    )

    # 3. 注册适配器
    await adapter_loader.register_to_manager(
        enabled_adapters, adapter_objs, sdk.adapter
    )

    # 4. 启动适配器
    if enabled_adapters:
        await sdk.adapter.startup()

    # 5. 注册模块
    await module_loader.register_to_manager(
        enabled_modules, module_objs, sdk.module
    )

    # 6. 初始化模块（实例化 + 挂载到 sdk）
    if enabled_modules:
        await module_loader.initialize_modules(
            enabled_modules, module_objs, sdk.module, sdk
        )

    # 7. 启动路由服务器
    await sdk.router.start(host="0.0.0.0", port=8000)

    print("手动启动完成")
    return True

async def main():
    ok = await manual_startup()
    if ok:
        # 阻塞维持运行（手动流程不会自动阻塞）
        await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
```

### 何时该手动启动？

绝大多数情况下**不需要**手动启动，`await sdk.run()` 已经把上面这些都做好了。手动启动仅在这些场景才有价值：

- **部分加载**：只加载指定的适配器/模块，跳过其他
- **动态注册**：运行时根据条件注册新的适配器/模块
- **自定义顺序**：需要打乱默认的加载顺序（如先启动某模块再启动适配器）
- **注入策略**：对 Loader 注入自定义的严格模式管理器、加载策略等
- **调试/诊断**：在某个环节失败时，手动驱动以定位问题

## 运行时细粒度控制

### 本地插件热重载

`sdk.enable_plugin_hot_reload()` 监控本地插件目录（`plugins/`）的源码变更并自动重载：
`epsdk run` 已自动开启，无需手动调用；**裸 `sdk.run()` 启动**时如需插件热重载，
在 `run()` 之前调用一次（只覆盖本地插件目录，不影响 pip 安装的模块/适配器）：

```python
sdk.enable_plugin_hot_reload()
sdk.run()
```


即使用了 `sdk.run()` 完成启动，你仍然可以在运行时单独控制各子系统，而不必重启整个 SDK：

### 适配器热启停

```python
# 热重启某个适配器（修复连接，不影响其他平台）
await sdk.adapter.shutdown("yunhu")
await sdk.adapter.startup("yunhu")

# 运行中拉起一个新平台
await sdk.adapter.startup("telegram")

# 临时下线某平台
await sdk.adapter.shutdown("telegram")
```

> `adapter.startup()` 要求适配器**已被注册**到管理器。注册发生在 `init()`/`run()` 内部，所以这是启动**之后**的细粒度控制。

### 路由服务器

```python
# 临时下线 webhook 服务器
await sdk.router.stop()

# 重新启动（例如换了端口）
await sdk.router.start(host="0.0.0.0", port=9000)
```

### 模块按需加载

```python
# 手动加载一个（可能是懒加载的）模块
await sdk.load_module("MyModule")
```

## 优雅关闭

从 2.7.0 起，`sdk.shutdown()` 提供**程序化优雅关闭**：设置关闭事件，让正在 `await sdk.run(keep_running=True)` 挂起的主循环返回，进而触发 `uninit()` 完成资源清理。

```python
# 在任意协程中调用，触发优雅退出（run() 挂起返回并自动 uninit）
sdk.shutdown()
```

典型用途：

```python
async def shutdown_after_idle():
    await asyncio.sleep(3600)
    sdk.shutdown()  # 空闲 1 小时后优雅退出
```

**信号处理**：`run()` 内部会注册 `SIGTERM` / `SIGHUP` 处理器，将系统信号转为优雅关闭——容器编排（Docker `docker stop`）或 `systemd` 停止服务时，进程会走完 `uninit()` 清理而非被强杀。另注册 `SIGUSR1` 处理器转为进程内软重启（`sdk.restart()`）——`epsdk restart` 对容器内 PID 1 实例（终止即容器退出，无法外部重拉）改发此信号触发组件热重载。SIGUSR1 热重启通道需要 ErisPulse **2.12+**。

- Windows 不支持 `loop.add_signal_handler`，信号处理器会自动跳过（仍可用 `sdk.shutdown()` 或 Ctrl+C 触发关闭）
- 反复调用 `sdk.shutdown()` 是安全的（事件已设置后再次调用为无操作）

## 卸载流程

启动的反向操作是 `await sdk.uninit()`，它按相反顺序清理：

1. 关闭所有适配器（`adapter.shutdown()`）
2. 卸载所有模块
3. 清理所有事件处理器
4. 清理管理器与 SDK 上的模块属性

手动启动场景下，记得在退出前调用 `uninit()` 保证优雅关闭：

```python
try:
    await asyncio.Event().wait()   # 维持运行
finally:
    await sdk.uninit()
```

## 重启

SDK 提供两种重启方式，都不需要你自己先卸载——框架会自行处理：

| 方式 | 调用 | 行为 | 适用场景 |
|------|------|------|----------|
| 热重启 | `await sdk.restart()` | 同一进程内**组件层代码级热重载**：全部模块走统一重载管线（整体语法预检 / 快照回滚 / 身份核对），适配器先**重发现 entry-point**（运行中新装/卸载的适配器即刻生效）再逐个代码级重载 | pip 升级或安装组件后让代码生效、热更新模块 |
| 硬重启 | `await sdk.hard_restart()` | `uninit()` 后以**退出码 42** 退出进程，由外部监督者拉起全新进程 | 框架自身升级（升级后的框架代码只有新进程生效）、C 扩展副作用、怀疑资源泄漏 |

```python
# 热重启：组件层代码级热重载（最常用；pip 新装的适配器也会被拉起）
await sdk.restart()

# 硬重启：退出进程，交由外部监督者重启（见下方「监督者指南」）
await sdk.hard_restart("sdk self-update")  # 可选 reason 供监督者展示
```

> **两点注意**：
> 1. 这两个方法都用后台任务执行重启，**立即返回 `True` 表示「重启任务已调度」**，而非「重启已完成」。实际重启在后台进行，避免中断当前事件链路。
> 2. `hard_restart()` 的原理是：卸载并刷盘配置后，以**退出码 42**（`HARD_RESTART_EXIT_CODE`）退出进程——**它自身不拉起新进程**，必须由外部监督者检测到退出码 42 后重新启动。若直接 `python main.py` 运行且无任何监督者，进程以码 42 退出后就结束了，**不会自动重启**（框架会打警告提示）。

> **热重启的互斥与合并**（2.11.1 起）：所有热重载操作（单模块重载 / 全量重载 / 适配器重载 / 归眠 / 新插件热装载）全程互斥——保存风暴下连续触发不会并发交叉，进行中的 restart 收到新请求时自动合并（请求落在普通重载持锁期间同样合并排队），完成后至多补跑一轮。保存含语法错误的文件时，整轮重载会在卸载前被**汇总式语法预检**拒绝（一次性列出全部错误文件与行号），适配器层跳过本轮重载、`restart` 判定失败，所有旧实例继续服务；修复后再次 `restart` 即可。

### 什么时候该用硬重启？

热重启已经覆盖了绝大多数场景（pip 升级/安装组件、热更新模块代码，**含运行中新装的适配器**）。以下场景才需要硬重启：

- **框架自身升级**：升级 ErisPulse 本体后，新的框架代码只有全新进程才会生效（Python 不会重新 import 已加载的框架代码）。
- **二进制库（C 扩展）副作用**：热重启在同一进程内进行，无法释放 C 扩展、打开的文件描述符、线程等进程级资源；硬重启换一个全新进程，这些副作用随之彻底清零。
- **资源泄漏排查**：怀疑存在内存或句柄泄漏时，硬重启能拿到一个干净的环境。

> Dashboard 管理面板里的「框架重启」功能，底层调用的就是 `hard_restart()`。

### 退出码 42 契约

硬重启是跨进程协作：**SDK 负责退出（码 42），监督者负责拉起**。

| 角色 | 行为 |
|------|------|
| SDK（被硬重启时） | `uninit()` → 刷盘配置 → 写入硬重启标记（原因 / PID，供监督者展示）→ `os._exit(42)` |
| 监督者 | 检测到子进程退出码为 42 → 展示硬重启原因 → 重新启动同一命令 |

> `sdk.is_supervised()` 可查询当前进程是否由监督者启动（检测环境变量 `ERISPULSE_SUPERVISED`）。CLI `run` 命令启动子进程时会自动注入该标记；systemd / Docker 等外部监督者不会注入，`is_supervised()` 返回 `False`，此时硬重启后框架会打「未检测到监督者」警告。

### 监督者指南

选择适合你的监督者，让硬重启真正生效：

#### 1. CLI run 命令（开发/简单部署，推荐）

`epsdk run main.py` 内置监督循环：检测子进程退出码，42 时立即重启（并展示硬重启原因）；其它异常退出码按指数退避自动重试；`Ctrl+C` 会先优雅终止子进程（码 0 视为正常退出，不再拉起）。

```bash
epsdk run main.py
```

`epsdk run --reload`（开发热重载模式，2.11.1 起）同样走「监督进程 + 重载 worker 子进程」结构：worker 内保存 `.py` 文件即触发**组件级热重载**（不整框架重启）；硬重启由监督进程重拉全新 worker，升级框架后新代码即刻生效。

#### 细粒度重载判定（2.12+）

保存 `.py` 后按运行时源码归属选择最小重载单元，不按路径字符串猜：

| 变更文件 | 处理 |
|----------|------|
| 插件目录（`ErisPulse.framework.plugins_dir`）内 | 由插件热重载 watcher 处理，dev watcher 不重复触发 |
| 已加载模块的源码（含 `pip install -e` 与 site-packages） | `sdk.reload_module(模块名)` |
| 已注册适配器的源码 | `sdk.reload_adapter(平台名)` |
| 入口脚本 | 进程级重启（退出码 42，由监督者重拉） |
| 框架自身源码（`ErisPulse` 包内） | 进程级重启 |
| 同时匹配多个 owner / 无法归属 | 保守走进程级重启 |

`epsdk upgrade` 等批量升级场景可用 `sdk.reload_all_modules()` 一次重载全部已注册
模块（按依赖拓扑序，单模块失败跳过不回滚），无需重启进程。

脚本模式（`epsdk run main.py --reload`）不把脚本 worker 化：脚本子进程内挂载
dev watcher，并把 `component_reload_pid` 写入 `.erispulse/runtime.json`；父进程
看到该标记后，模块/适配器/插件变更交给子进程处理，只有入口脚本或框架源码
变更才重启脚本进程。

#### 2. systemd（Linux 服务器）

`RestartForceExitStatus=42` 让退出码 42 也触发重启（默认 `on-failure` 只对非零码生效）：

```ini
[Service]
ExecStart=/usr/bin/python3 /opt/mybot/main.py
Restart=on-failure
RestartForceExitStatus=42
RestartSec=2
User=mybot
```

#### 3. Docker / docker-compose

容器内 PID 1 是应用进程，退出码 42 后容器退出——用 `restart` 策略让它自动重启：

```yaml
services:
  bot:
    build: .
    restart: unless-stopped   # 任何退出（含 42）都重启
```

> 容器内 `epsdk restart` 对 PID 1 实例走 SIGUSR1 进程内热重启，不会退出容器；
> 整进程重启由 `restart` 策略承载。详见 [部署 → 容器内重启](../user-guide/deployment.md#容器内重启pid-1-实例)。

#### 4. PM2（Node 生态运维）

```bash
pm2 start main.py --name mybot --interpreter python3
# 42 被视为退出码，PM2 默认重启；设置 restart_delay 防抖
pm2 set mybot.restart_delay 2000
```

#### 5. supervisord

```ini
[program:mybot]
command=python3 /opt/mybot/main.py
autorestart=true
exitcodes=0,2,42    # 42 也视为"正常退出需重启"
```

#### 6. 纯 Python 自定义监督者

```python
import subprocess, sys, time

while True:
    p = subprocess.Popen([sys.executable, "main.py"])
    code = p.wait()
    if code == 42:          # 硬重启请求
        time.sleep(0.5)
        continue
    if code == 0:           # 正常退出
        break
    time.sleep(3)           # 异常退出，退避重试
```

> **无监督者时的行为**：直接 `python main.py` 运行，调用 `hard_restart()` 后进程以码 42 退出、不会重启。此时应接入上述任一监督者。



### 性能基准与调优

# 性能基准与调优

> [!TIP]
> **什么时候需要读这篇**：关心事件吞吐与延迟数字、部署前容量评估、版本升级前后想对比性能回归时。不需要则跳过，不影响其它功能的使用。

## 实测基准（2026-10-05，Python 3.13.14）

同一台机器前后两轮实测（预热 + 多轮采样取百分位），NoneBot2 2.5.0 为独立环境对照。
全部数字可用仓库自带基准复现：`python tests/performance/benchmark.py`。

### 事件分发（ops/s，越高越好）

| 基准项 | ErisPulse | NoneBot2 2.5.0 | 对比 |
|---|---|---|---|
| 总线单处理器串行延迟 | **9,189** | 3,021 | 3.0× |
| 总线洪泛吞吐（1000 事件/轮） | **9,877** | 2,055 | 4.8× |
| 10 处理器/事件吞吐 | **4,309** | 435 | 9.9× |
| 命令命中（/命令） | **2,165** | 677 | 3.2× |
| 命令 miss（非命令消息） | **10,818** | 921 | 11.7× |
| 消息桥单处理器（默认全链路） | **2,804** | 2,144 | 1.3× |

### 其它子系统能力（优化后）

| 基准项 | ops/s | 基准项 | 数值 |
|---|---|---|---|
| getConfig 热读 | 1,086,957 | ORM 单条 create | 407/s |
| KV aset（sqlite） | 1,659 | GET /health（ASGI） | 1,188/s |
| KV aget（sqlite） | 3,333 | module.call RPC | 148,905/s |
| 端到端消息往返 | 298 | 混合负载 | 142/s |

### 启动耗时

| 阶段 | ErisPulse | NoneBot2 |
|---|---|---|
| 解释器空转对照 | 59.5ms | — |
| 冷导入 | 241.7ms | 249.6ms |
| sdk.init / NoneBot init | 30.8ms | 162.3ms |

## 自跑基准与回归对比

```bash
# 快速档（样本数约 1/4，冒烟用）
python tests/performance/benchmark.py --quick

# 完整基线落盘（8 套件：config/event/storage/send/router/module/overall/startup）
python tests/performance/benchmark.py --json baseline.json

# 与旧基线对比（差值 ±5% 阈值内视为噪声）
python tests/performance/benchmark.py --compare baseline.json

# HTML 报告 / 指定存储套件后端
python tests/performance/benchmark.py --html report.html
python tests/performance/benchmark.py --backend mysql
```

> CI 注意：基准数字随机器浮动，`--compare` 的 ±5% 阈值只适合**同一台机器**的前后对比（升级验证），不适合跨机器门禁。

## 调优要点

1. **消息桥全链路瓶颈在会话记录**：默认开启 transcript 记录（2.9 起内存缓冲 + 后台批量落盘）；无审计需求时可关闭，全链路吞吐约 2,804 → 3,774 ops/s
2. **GC 治理**：`ErisPulse.framework` 的 proactive_gc 配置组（interval / full_every / memory_growth_mb / `idle_only`）——事件洪峰期自动跳过 GC；init 阶段 `gc.freeze()` 已内建
3. **存储后端**：本地单机 sqlite（WAL）足够；多实例共享数据层切 mysql / postgres（见[存储后端](storage-backends.md)）
4. **热路径已内建优化**（2.9 起，无需配置）：transcript 批量落盘、i18n 缓存、日志级别守卫、匹配器预编译、配置延迟写入统一刷盘
5. **命令治理状态上限**：冷却/限流/配额状态表上限 4096 条（超限淘汰最旧），超大群规模部署无需调整

## 内存诊断

排查"越跑越吃内存"时，在可疑路径前后各打一个带 label 的快照，同名 label
自动计算增量（RSS + tracemalloc 双指标）：

```python
from ErisPulse.runtime import log_snapshot, snapshot

class MyModule(BaseModule):
    async def on_load(self, event):
        snapshot("MyModule.load")            # 采集并返回 dict（含按 label 的 RSS delta）

    async def on_unload(self, event):
        log_snapshot("MyModule.unload")      # 同口径采集并落 TRACE 级日志
```

- `snapshot(label)` 返回机器可读 dict，适合断言与上报；`log_snapshot(label)`
  直接写日志（TRACE 级），适合临时排查
- label 缓存有界，不会随调用次数增长泄漏；配合 `/metrics` 端点的进程指标
  可做长期趋势观察
- 模块卸载后的残留增长通常指向归属缺失（见[归属权系统](ownership.md)的
  `bind_owner` 后台任务条目）



### runtime 工具带

# runtime 工具带

> [!TIP]
> **什么时候需要读这篇**：想一站式了解 `ErisPulse.runtime` 包提供了哪些
> 可直接 import 的运行时工具时。各能力的详细用法在对应主题文档，本页是
> 速查索引 + 少量无主题归属能力的用法说明。

`ErisPulse.runtime` 是框架的聚合导出层：把散落在各模块的运行时工具收进
单一入口，脚本、模块、适配器代码统一 `from ErisPulse.runtime import X`
取用，不必记深层路径。

## 能力速查表

| 类别 | 名字 | 用途 | 详见 |
|------|------|------|------|
| 归属权 | `bind_owner` | 把 owner 上下文缝进回调 / 线程入口 | [归属权系统](ownership.md) |
| 归属权 | `owner_scope` / `get_current_owner` | 代码块级归属上下文 | [归属权系统](ownership.md) |
| 归属权 | `get_owner_tasks` / `cancel_owner_tasks` | 查询 / 取消某 owner 的后台任务 | [归属权系统](ownership.md) |
| 后台任务 | `spawn_background` / `spawn_later` / `spawn_thread` | 后台协程 / 延迟任务 / 线程任务 | [生命周期管理](lifecycle.md) |
| 后台任务 | `cancel_all_background_tasks` / `run_main_loop` | 后台任务收口与主循环注册 | [生命周期管理](lifecycle.md) |
| 事件上下文 | `get_current_trace_id` | 读取当前链路追踪 ID | [链路追踪](interaction.md#链路追踪trace-id) |
| 事件上下文 | `get_send_receipts` | 读取消息事务的发送回执账本 | [消息事务](interaction.md#消息事务message_tx) |
| 事件上下文 | `get_current_event_account` / `get_current_caller` / `get_handler_waits` | 事件账户 / 调用方 / 等待表读取 | [交互会话系统](interaction.md) |
| 事件上下文 | `capture_context` / `restore_context` | 跨服 / 跨进程调用透传 trace_id 与 correlation_id | [跨事件聚合与会话串行](aggregation.md) |
| 内存 | `snapshot` / `log_snapshot` | 带 label 的 RSS + tracemalloc 快照（自动算增量） | [内存诊断](performance.md#内存诊断) |
| 内存 | `get_rss_mb` / `get_traced_mb` | 当前进程内存读数 | [内存诊断](performance.md#内存诊断) |
| 配置解析 | `dict_to_dataclass` | dict → 类型安全 dataclass 实例 | 见下节 |
| 配置解析 | `dataclass_to_defaults_dict` / `dataclass_to_toml_with_comments` | dataclass → 默认值 dict / 带 TOML 序列化 | [声明式配置](../developer-guide/configuration.md) |
| 排障 | `explain_module` / `explain_event` / `explain_trace` | 模块 / 事件 / 消息链路诊断 | [启动排查](startup.md) 与 [事件处理](../getting-started/event-handling.md) |
| 排障 | `format_diagnostic_block` / `log_diagnostic` / `extract_user_frame` | 异常诊断块渲染与用户帧提取 | [启动流程](startup.md) |
| 异常兜底 | `setup_exception_handling` / `global_exception_handler` | 全局异常处理器挂载 | [启动流程](startup.md) |
| 安全 | `redact_secret` | 日志 / 报告中的敏感值脱敏 | [启动流程](startup.md) |
| 指标 | `metrics` / `MetricsRegistry` | 运行指标注册表（`/metrics` 端点数据源） | [部署指南](../user-guide/deployment.md) |

## dict_to_dataclass：dict → 类型安全对象

声明式 dataclass 配置的"反方向"——把任意 dict（API 响应、webhook
payload、用户输入）按声明解析成类型安全实例，替代手写
`data.get("x", default)` 链：

```python
from dataclasses import dataclass, field
from ErisPulse.runtime import dict_to_dataclass

@dataclass
class WebhookPayload:
    order_id: str
    amount: float = 0.0
    tags: list = field(default_factory=list)
    remark: str = ""

payload = dict_to_dataclass(WebhookPayload, {
    "order_id": "A-1024",
    "amount": "99.5",          # str → float 自动转换
    "unknown_key": "忽略",      # 未声明字段自动忽略
})
payload.amount                   # 99.5（float）
```

- 类型转换（str → int/float 等）、默认值填充、嵌套 dataclass 递归填充
- 环境变量覆盖：字段 `metadata={"env": "NAME"}` 时优先级 环境变量 > 数据 > 默认值
- 声明式配置类（`ConfigClass` / `BaseConfig`）的热更新回调内部即由它完成
  dict → 配置对象的转换



====
技术标准
====


### 会话类型标准

# ErisPulse 会话类型标准

> [!TIP]
> **什么时候需要读这篇**：当你在适配器中把平台原生会话映射到标准类型（private/group/channel/guild/thread），或在模块中不确定 `Send.To()` 该传什么目标类型、想搞清 `event.reply()` 的自动转换时对照本文。不需要则跳过。

本文档定义了 ErisPulse 支持的会话类型标准，包括接收事件类型和发送目标类型。

## 1. 核心概念

### 1.1 接收类型 && 发送类型

ErisPulse 区分两种会话类型：

- **接收类型（Receive Type）**：用于接收的事件的 `detail_type` 字段
- **发送类型（Send Type）**：用于发送消息时 `Send.To()` 方法的目标类型

### 1.2 类型映射关系

```
接收类型 (detail_type)     发送类型 (Send.To)
─────────────────        ────────────────
private                 →        user
group                   →        group
channel                 →        channel
guild                   →        guild
thread                  →        thread
user                    →        user
```

**关键点**：
- `private` 是 OB12 私聊消息的接收类型与 `send_message.detail_type`；`user` 是 ErisPulse `Send.To()` 的便利目标名，协议适配器发送到 OB12 后端时须映射回 `private`
- `group`、`channel`、`guild`、`thread` 在接收和发送时类型相同
- **推荐路径**：直接使用 `event.reply()`——自动完成类型转换与目标推断，无需手动处理（`private` → `user` 的自动转换即在此发生）
- **手动发送时**：请直接传发送类型（如 `Send.To("user", ...)`）；手动 `Send.To("private", ...)` 传接收类型虽也能被自动转换，但不推荐（见 §6.1）

## 2. 标准会话类型

### 2.1 OneBot12 标准类型

#### private
- **接收类型**：`private`
- **发送类型**：`user`
- **说明**：一对一私聊消息
- **ID 字段**：`user_id`
- **适用平台**：所有支持私聊的平台

#### group
- **接收类型**：`group`
- **发送类型**：`group`
- **说明**：群聊消息，包括各种形式的群组（如 Telegram supergroup）
- **ID 字段**：`group_id`
- **适用平台**：所有支持群聊的平台

#### channel
- **接收类型**：`channel`
- **发送类型**：`channel`
- **说明**：OneBot12 标准频道消息，包含所属 guild 与 channel 标识
- **事件 ID 字段**：`guild_id`、`channel_id`、`user_id`
- **发送定位字段**：`guild_id`、`channel_id`
- **适用平台**：具有对应频道模型的平台；无法提供的标准字段按规范保留对应类型空值

### 2.2 ErisPulse 扩展类型

#### user
- **接收类型**：`user`（框架接受的扩展类型，OB12 私聊事件使用 `private`）
- **发送类型**：`user`（`Send.To()` 的便利目标名）
- **说明**：不是 OneBot12 标准 detail_type；OB12 协议发送端应转换为 `private`
- **ID 字段**：`user_id`

#### guild
- **接收类型**：`guild`
- **发送类型**：`guild`
- **说明**：服务器/社区消息，通常用于 Discord Guild 级别的事件
- **ID 字段**：`guild_id`
- **适用平台**：Discord 等

#### thread
- **接收类型**：`thread`
- **发送类型**：`thread`
- **说明**：话题/子频道消息，用于社区中的子讨论区
- **ID 字段**：`thread_id`
- **适用平台**：Discord Threads, Telegram Topics 等

## 3. 平台类型映射

### 3.1 映射原则

适配器负责将平台的原生类型映射到 ErisPulse 标准类型：

```
平台原生类型 → ErisPulse 标准类型 → 发送类型
```

### 3.2 常见平台映射示例

#### Telegram
```
Telegram 类型          ErisPulse 接收类型    发送类型
─────────────────      ────────────────       ───────────
private                private                 user
group                  group                   group
supergroup             group                   group  # 映射到 group
channel                channel                 channel
```

#### Discord
```
Discord 类型          ErisPulse 接收类型    发送类型
─────────────────      ────────────────       ───────────
Direct Message         private                user
Text Channel           channel                channel
Guild                  guild                  guild
Thread                 thread                 thread
```

#### OneBot11
```
OneBot11 类型        ErisPulse 接收类型    发送类型
─────────────────      ────────────────       ───────────
private                private                user
group                  group                  group
discuss                group                  group  # 映射到 group
```

## 4. 自定义类型扩展

### 4.1 注册自定义类型

适配器可以注册自定义会话类型：

```python
from ErisPulse.Core.Event import register_custom_type

# 注册自定义类型
register_custom_type(
    receive_type="my_custom_type",
    send_type="custom",
    id_field="custom_id",
    platform="MyPlatform"
)
```

### 4.2 使用自定义类型

注册后，系统会自动处理该类型的转换和推断：

```python
# 自动推断
receive_type = infer_receive_type(event, platform="MyPlatform")
# 返回: "my_custom_type"

# 转换为发送类型
send_type = convert_to_send_type(receive_type, platform="MyPlatform")
# 返回: "custom"

# 获取对应ID
target_id = get_target_id(event, platform="MyPlatform")
# 返回: event["custom_id"]
```

### 4.3 注销自定义类型

```python
from ErisPulse.Core.Event import unregister_custom_type

unregister_custom_type("my_custom_type", platform="MyPlatform")
```

## 5. 自动类型推断

当事件没有明确的 `detail_type` 字段时，系统会根据存在的 ID 字段自动推断类型：

> [!NOTE]
> **2.7.0+ 行为变更**：`detail_type` 只有在是**已知会话类型**（标准或自定义）时才直接采用。notice/request 事件的 `detail_type`（如 `group_member_increase`、`friend_increase`）是**语义子类型**而非会话类型，会转而根据 ID 字段推断正确的会话类型。

### 5.1 推断优先级

```
优先级（从高到低）：
1. group_id     → group
2. channel_id   → channel
3. guild_id     → guild
4. thread_id    → thread
5. user_id      → private
```

### 5.2 使用示例

```python
# 事件只有 group_id
event = {"group_id": "123", "user_id": "456"}
receive_type = infer_receive_type(event)
# 返回: "group"（优先使用 group_id）

# 事件只有 user_id
event = {"user_id": "123"}
receive_type = infer_receive_type(event)
# 返回: "private"

# notice 事件的 detail_type 是语义子类型，2.7.0+ 会从 ID 字段推断
event = {"type": "notice", "detail_type": "group_member_increase", "group_id": "123"}
receive_type = infer_receive_type(event)
# 返回: "group"（而非 "group_member_increase"）
```

## 6. API 使用示例

### 6.1 发送消息

```python
from ErisPulse import adapter

# 发送给用户
await adapter.myplatform.Send.To("user", "123").Text("Hello")

# 发送给群组
await adapter.myplatform.Send.To("group", "456").Text("Hello")

# 自动转换 private → user：手动传接收类型属不推荐写法（可能有兼容性问题）
await adapter.myplatform.Send.To("private", "789").Text("Hello")
# 内部自动转换为: Send.To("user", "789")
# 推荐做法：手动发送时直接用发送类型 user，或用 event.reply() 自动完成转换（见 6.2）
```

### 6.2 事件回复

```python
from ErisPulse.Core.Event import Event

# Event.reply() 自动处理类型转换（推荐路径）
await event.reply("回复内容")
# 内部自动使用正确的发送类型（private → user 等转换在此自动完成）
```

### 6.3 命令处理

```python
from ErisPulse.Core.Event import command

@command(name="test")
async def handle_test(event):
    # 系统自动处理会话类型
    # 无需手动判断 group_id 还是 user_id
    await event.reply("命令执行成功")
```

## 7. 核心 API 参考

### 7.1 类型转换

```python
from ErisPulse.Core.Event import convert_to_send_type, convert_to_receive_type

# 接收类型 → 发送类型
convert_to_send_type("private")  # → "user"
convert_to_send_type("group")    # → "group"

# 发送类型 → 接收类型
convert_to_receive_type("user")   # → "private"
convert_to_receive_type("group")  # → "group"
```

### 7.2 ID 字段查询

```python
from ErisPulse.Core.Event import get_id_field, get_receive_type

get_id_field("group")    # → "group_id"
get_id_field("private")  # → "user_id"

get_receive_type("group_id")  # → "group"
get_receive_type("user_id")   # → "private"
```

### 7.3 一步获取发送信息

```python
from ErisPulse.Core.Event import get_send_type_and_target_id

event = {"detail_type": "private", "user_id": "123"}
send_type, target_id = get_send_type_and_target_id(event)
# send_type = "user", target_id = "123"

# 直接用于 Send.To()
await adapter.Send.To(send_type, target_id).Text("Hello")
```

### 7.4 获取目标 ID

```python
from ErisPulse.Core.Event import get_target_id

event = {"detail_type": "group", "group_id": "456"}
get_target_id(event)  # → "456"
```

## 8. 工具方法

```python
from ErisPulse.Core.Event import (
    is_standard_type,
    is_valid_send_type,
    get_standard_types,
    get_send_types,
    clear_custom_types,
)

is_standard_type("private")     # True
is_standard_type("custom_type") # False

is_valid_send_type("user")      # True
is_valid_send_type("invalid")   # False

get_standard_types()  # {"private", "group", "channel", "guild", "thread", "user"}
get_send_types()      # {"user", "group", "channel", "guild", "thread"}

clear_custom_types()                # 清除所有
clear_custom_types(platform="discord")  # 只清除指定平台的
```

## 9. 最佳实践

### 7.1 适配器开发者

1. **使用标准映射**：尽可能映射到标准类型，而非创建新类型
2. **正确转换**：确保接收类型和发送类型的映射关系正确
3. **保留原始数据**：在 `{platform}_raw` 中保留原始事件类型
4. **文档说明**：在适配器文档中说明类型映射关系

### 7.2 模块开发者

1. **使用工具方法**：使用 `get_send_type_and_target_id()` 等工具方法
2. **避免硬编码**：不要写 `if group_id else "private"` 这样的代码
3. **考虑所有类型**：代码要支持所有标准类型，不仅是 private/group
4. **灵活设计**：使用事件包装器的方法，而非直接访问字段

### 7.3 类型推断

- **优先使用 detail_type**：如果有明确字段，不进行推断
- **合理使用推断**：只在没有明确类型时使用
- **注意优先级**：了解推断优先级，避免意外结果

## 10. 常见问题

### Q1: 为什么发送时 private 要转换为 user？

A: 这是 OneBot12 标准的要求。`private` 是接收时的概念，发送时使用 `user` 更符合语义。

### Q2: 如何支持新的会话类型？

A: 通过 `register_custom_type()` 注册自定义类型，或直接使用标准类型中的 `channel`、`guild` 等。

### Q3: 事件没有 detail_type 怎么办？

A: 系统会根据存在的 ID 字段自动推断。优先级为：group > channel > guild > thread > user。

### Q4: 适配器如何映射 Telegram supergroup？

A: 在适配器的转换逻辑中，将 `supergroup` 映射为标准的 `group` 类型。

### Q5: 邮箱等特殊平台如何处理？

A: 对于不通用或平台特有的类型，使用 `{platform}_raw` 和 `{platform}_raw_type` 保留原始数据，适配器自行处理。

## 11. 相关文档

**适配器侧（映射与转换）**：
- [事件转换标准](event-conversion.md) - 完整的事件转换规范
- [发送方法规范](send-method-spec.md) - Send 类的方法命名和参数规范
- [适配器开发指南](../developer-guide/adapters/) - 适配器开发完整指南

**模块侧（不想手动处理类型转换）**：
- 用 `event.reply()` 即可自动完成类型转换与目标推断，详见 [Event 包装类详解](../developer-guide/modules/event-wrapper.md)



====
生态模块
====


### ErisPulse-App 安装与使用

# ErisPulse-App

> [!TIP]
> **什么时候需要读这篇**：当你想在手机或电脑上用图形界面创建、运行、管理机器人实例——不碰终端、不单独装 Python 环境时读这篇。不需要则跳过。

[ErisPulse-App](https://github.com/ErisPulse/ErisPulse-App) 是 ErisDev 直接维护的 **官方多端客户端**（Android / Windows / Linux / macOS 均已发布），
提供完全原生的图形化管理界面：在手机或电脑上创建、运行、管理多个机器人实例，
无需终端，也无需单独安装 Python 环境。

> [!IMPORTANT]
> ErisPulse-App 是**独立安装的客户端程序**，不是 `epsdk install` 安装的模块。
> 它内置了 Python 运行时与 ErisPulse SDK，安装即用——**手机上也能直接运行**。

## 功能速览

- **多实例管理**：创建 / 启动 / 停止 / 删除多个实例，端口与访问令牌自动分配，支持全新环境或克隆已有环境
- **概览仪表盘**：适配器 / 模块 / 在线机器人 / 事件总数统计，CPU / 内存占用告警变色
- **模块商店**：搜索与标签筛选、一键安装 / 升级 / 卸载、指定版本安装、pip 镜像源与 Git 包支持
- **事件流 + 事件构建器**：实时事件查看，可视化构造测试事件并提交到适配器
- **监控**：日志 / 生命周期 / 审计三合一视图
- **命令管理**：前缀与别名等全局设置、启停与平台黑白名单
- **机器人总览 / 配置 / 文件管理**：原生界面直接操作实例
- **后台常驻**：Android 前台服务保活；Windows 最小化到系统托盘，关闭窗口不中断实例
- **模块动态视窗**：模块注册的页面自动出现在侧边导航（与 Dashboard 同分组），点击直达

## 支持平台

所有平台的安装包均从 [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) 下载，按需选择即可：

| 平台 | 安装包 | 说明 |
|------|--------|------|
| Android | `online-*.apk` / `offline-*.apk` | **手机直接运行**，无需电脑 |
| Windows | `windows-x64-setup.exe` / `windows-x64.zip` | 安装版 / 免安装版 |
| Linux | `linux-x64.tar.gz` | 解压即用 |
| macOS | `macos-arm64.zip` | Apple Silicon（arm64） |

一个 Flutter 代码库覆盖所有平台。

---

## 安装方式（Android / 手机直接运行）

从 [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) 下载 APK 安装即可，有两种构建：

| 构建 | 运行时镜像 | 适用场景 |
|------|-----------|---------|
| `erispulse-app-online-*.apk` | 首次启动时下载 | 安装包更小，适合网络良好 |
| `erispulse-app-offline-*.apk` | 已打包进 APK | 离线自包含，安装后无需联网 |

两种构建安装步骤相同：

1. 下载并安装 APK，启动时允许通知权限（用于保持后台服务存活）
2. 首页出现初始化横幅后点击运行首次初始化（含进度与日志视图）
3. 创建一个实例并启动
4. 在 App 内置的管理界面配置适配器与模型 API Key

> 离线包自包含——安装后无需网络。如果首次启动下载慢或不稳定，
> 可在设置页将下载源切换为镜像（ghfast / gh-proxy）。

### 安装方式（桌面端：Windows / Linux / macOS）

1. 从 [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) 下载对应平台安装包
   （Windows `setup.exe` 或免安装 `zip`、Linux `tar.gz`、macOS `zip`）
2. 安装并启动
3. 在欢迎页选择要安装的 ErisPulse SDK 版本（默认最新）并安装
4. 创建实例并启动

---

## 工作原理

```
┌────────────────────────────────────────────────────┐
│  ErisPulse-App (Flutter)                            │
│                                                    │
│  原生 UI ── Dashboard REST / WS API                │
│       │                                            │
│       ├── Android：前台服务 + proot + Ubuntu rootfs│
│       │        + Python + ErisPulse 实例           │
│       └── 桌面端：内置 Python + 直接进程管理         │
└────────────────────────────────────────────────────┘
```

- **Android**：实例运行在前台服务（background isolate）托管的 proot（用户态 chroot）
  内，UI 关闭后机器人仍持续运行，崩溃自动重启
- **桌面端**：实例作为 App 的直接子进程运行；Windows 支持最小化到系统托盘后台常驻
  （关闭窗口不中断实例），App 重启后自动恢复对仍在运行实例的管理，退出时统一停止全部实例
- 所有平台的原生 UI 都通过 `127.0.0.1:<port>/Dashboard/*` 的 REST / WebSocket API
  与实例通信，与 [ErisPulse-Dashboard](dashboard.md) 共用同一套 API

---

## 与 SDK 的关系

- App 内置 ErisPulse SDK：Android 端打包在 Ubuntu 镜像中，桌面端从 PyPI 安装
  （欢迎页可选版本，默认最新）
- App 中的实例与命令行 `epsdk` 创建的实例等价，可使用相同的模块 / 适配器
- 模块开发者可通过 [Dashboard 视窗注册 API](dashboard.md) 注册自定义页面：
  视窗会自动出现在 App 侧边导航（分组与 Dashboard 一致），点击跳转对应页面渲染

---



### 工作台使用指南

# ErisPulse 工作台

> [!TIP]
> **什么时候需要读这篇**：当你要把模块 / 适配器提交到模块商店、为模块申请一个 `plugin-xxx.erisdev.com` 网站地址、用脚本或 CI 自动提交模块、或让自己的网站支持「用 ErisPulse 账号登录」时读这篇。不需要则跳过。

[ErisPulse 工作台](https://workbench.erisdev.com/) 是生态的**统一账号中心与创作者后台**：一个账号贯通模块商店、托管域名与开放接口。它是纯在线服务，**无需安装任何包**——打开网页、登录即可使用。

```text
GitHub / Codeberg / 云湖 / 邮箱 登录
            │
            ▼
      ErisPulse 账号 ──── 两步验证（可选）
            │
   ┌────────┼─────────────┬──────────────┐
   ▼        ▼             ▼              ▼
模块管理   托管域名      访问令牌      OAuth 应用
（商店）  （网站地址）  （脚本/CI）  （第三方登录）
```

---

## 登录与账号

工作台支持四种登录方式，未配置的登录方式不会显示在登录页：

| 方式 | 适用场景 |
|------|---------|
| GitHub | 模块代码托管在 GitHub 的作者 |
| Codeberg | 模块代码托管在 Codeberg 的作者 |
| 云湖 | 使用云湖平台的用户 |
| 邮箱 | 没有上述账号的用户：用户名 + 邮箱 + 密码，注册时需填邮件收到的 6 位验证码 |

> [!NOTE]
> 同一账号可以在「个人资料」页绑定多个登录身份。用不同方式登录后绑定到一起，下次用任意一种都能进同一个账号。

**两步验证**：在「个人资料」页可开启基于动态口令（TOTP）的两步验证，用任意验证器 App 扫码即可。开启后，登录以及删除模块、删除域名这类敏感操作都需要输入动态码。

> [!WARNING]
> 动态口令的密钥**只在开启时显示一次**。丢失密钥将无法登录，请务必妥善保存。

---

## 模块管理

模块商店收录的全部模块与适配器都在工作台管理。

### 提交模块

1. 左侧进入「提交新模块」
2. 填写表单：

| 字段 | 说明 |
|------|------|
| 名称 | 模块名，与 entry-point 的键名一致 |
| 类型 | `module`（功能模块）或 `adapter`（适配器） |
| PyPI 包名 | 如 `ErisPulse-MyModule` |
| 描述 | 至少 10 个字符 |
| 作者 | 显示在商店中的作者名 |
| 仓库地址 | `github.com` 或 `codeberg.org` 上的仓库 |
| 分类 | 工具 / 娱乐 / 管理 / 通知 / AI / 平台 / 分析 |
| 标签、多语言、最低 SDK 版本 | 可选 |

3. 提交后经模块索引仓库下发，**通常数分钟内**出现在商店中

新提交的模块初始为「未验证」——表示尚未通过官方审核，用户安装时会收到风险提示。审核通过后转为「已验证」。

### 编辑与批量操作

在「模块列表」进入自己的模块详情页，可以修改描述、仓库地址、分类、标签等全部元数据，上传模块图标；也可以开启多选模式，对多个模块**批量认证 / 取消认证 / 删除**（整批操作只需输入一次动态码）。

### 归属认领

模块商店里已有、但不是经你手提交的模块（例如早期由他人代为收录），可以认领回自己的账号：

- **自动认领**：用与模块仓库相同的 GitHub / Codeberg 账号登录，系统识别到仓库归属一致时自动完成认领
- **手动认领**：在模块详情页点「认领此模块」并填写理由，由管理员审核后转移

---

## 托管域名

每个已收录的模块可以申请一个免费的网站地址，形如 `plugin-模块名.erisdev.com`，用于放模块主页、文档或演示站。

| 限制 | 数值 |
|------|------|
| 每个模块 | 2 个域名 |
| 每个账号 | 10 个域名 |
| 未完成验证 | 7 天后释放，域名可被他人再次申请 |

### 四种接入方式

| 方式 | 怎么用 | 适合 |
|------|--------|------|
| **仓库分支**（推荐） | 填仓库地址 + 分支名，工作台直接读取该分支下的静态文件 | 站点源码就在模块仓库里，推送即更新 |
| **重定向** | 访问该域名时 301 跳转到你指定的 `https://` 地址 | 已有自己的网站，只想要一个好记的入口 |
| **自有服务器** | 添加一条 CNAME / A / AAAA 记录指向你的服务器 | 自己部署了站点 |
| 上传静态站点 | 上传 zip 包，由平台对象存储托管 | 暂仅限内测，未全面开放 |

「仓库分支」的分支名默认填 `ep-site`——约定俗成的站点分支名，建议把站点文件放在这个独立分支里，不污染主分支代码。

### 申请流程

1. 左侧进入「托管域名」，选择要挂域名的模块（只能选自己名下的模块）
2. 填写前缀，输入时会即时检查是否可用。前缀只允许小写字母、数字和中间的连字符
3. 选择接入方式并填写对应信息，提交

**审核规则**：每个模块的**第 1 个域名直接生效**；从第 2 个起需要管理员审核，审核结果会通过邮件通知。

### 所有权验证

为防止有人把域名指到不属于自己仓库或服务器，「仓库分支」与「自有服务器」两种方式需要验证所有权：

| 方式 | 验证方法 |
|------|---------|
| 仓库分支 | 在该分支根目录放一个文件 `erisdev-site-verify.txt`，内容为工作台给出的验证码 |
| 自有服务器 | 在你的服务器上提供 `/.well-known/erisdev-verify.txt`，内容同上 |

放好文件后回到工作台点「完成验证」。验证通过前，访问该域名会显示「等待所有权验证」的提示页。

### 管理操作

每个域名卡片上可以：

- **暂停 / 恢复**：暂停后访问显示「站点已暂停」，内容保留
- **删除**：释放该域名与全部托管资源，需输入动态码
- **更换仓库或分支**：修改后回到待验证状态，重新验证即可生效

---

## 开放接口

工作台同时是一个 OAuth 2.0 授权服务器，对外提供两类能力。

### 访问令牌

脚本或 CI 里调用工作台接口（如自动提交模块）时，用访问令牌代替账号密码：

1. 进入「开放平台 → 访问令牌」，填名称后点「生成令牌」
2. 令牌格式为 `epat_` + 40 位十六进制，**只在生成时显示一次**
3. 请求时放在 `Authorization: Bearer epat_…` 头里

每个账号最多 10 个令牌。开启了两步验证的账号可以勾选「免动态码」——之后用这个令牌调用敏感接口时不再要求动态码，适合无人值守的 CI。

> [!TIP]
> 请求体必须是 UTF-8 编码的 JSON。Windows 终端默认 GBK，直接传中文会被服务端拒绝——先执行 `chcp 65001`，或把请求体存成文件后用 `curl --data-binary @body.json` 提交。

### OAuth 应用

想让你自己的网站或工具支持「用 ErisPulse 账号登录」：

1. 进入「开放平台」，注册一个应用：填名称和回调地址（可以多个）
2. 得到 `client_id` 和 `client_secret`——**密钥只显示一次**，可随时重置
3. 按标准 OAuth 2.0 授权码流程接入：

| 端点 | 用途 |
|------|------|
| `/oauth/authorize` | 引导用户授权 |
| `/oauth/token` | 用授权码换令牌 |
| `/api/userinfo` | 用令牌获取用户信息（不含邮箱） |

每个账号最多注册 5 个应用。

---

## 其它页面

- **生态动态**：汇总 ErisPulse 主仓库与模块索引仓库的版本发布和议题
- **使用文档**：工作台内置的使用说明，与本文内容对应，支持五种语言

---

## 常见问题

### 提交后模块没有立刻出现在商店里？

模块收录经模块索引仓库异步下发，通常数分钟内生效。可在模块列表查看操作状态，显示「已应用」即为成功。

### 域名验证一直不通过？

确认验证文件的**路径和内容**都与工作台显示的完全一致（路径区分大小写、内容不要有多余空格或换行）。仓库分支方式还需确认文件在**你填写的那个分支**上。

### 域名申请后多久生效？

「仓库分支」和「重定向」不需要等待，验证通过后立即生效。「自有服务器」方式还需要等 DNS 记录在全球传播，通常几分钟。

---



### Dashboard 使用与视窗注册

# ErisPulse-Dashboard

> [!TIP]
> **什么时候需要读这篇**：当你想用网页可视化管理机器人（启停模块、编辑配置、看日志、监控事件流），或想为自己的模块注册一个 Dashboard 管理页面时读这篇。不需要则跳过。

[ErisPulse-Dashboard](https://pypi.org/project/ErisPulse-Dashboard/) 是ErisDev直接维护的 **Web 管理面板模块**，为 ErisPulse 提供可视化的运行时管理界面：模块启停、配置编辑、日志查看、事件流监控等。

> [!IMPORTANT]
> Dashboard **不是** ErisPulse 框架的内置功能，需要单独安装：
>
> ```bash
> epsdk install Dashboard
> ```

Dashboard 还支持其他 ErisPulse 模块将自定义的管理页面注册到侧边栏。注册后，用户可以直接在 Dashboard 中切换到该模块的专属视窗页面，无需额外开发独立的前端界面。

> [!NOTE]
> 视窗注册是**可选功能**。
>
> - 如果 Dashboard 模块**未安装**或**未加载**，调用 `sdk.Dashboard.register_view()` 会抛出异常
> - 请务必使用 `try/except` 包裹注册代码，确保模块本身的其他功能不受影响
> - 建议在注册前检查 Dashboard 是否可用：`hasattr(sdk, 'Dashboard') and sdk.Dashboard`

---

## 工作原理

```
模块 on_load()
  → 调用 sdk.Dashboard.register_view(...)
  → Dashboard 后端存储视窗信息
  → WebSocket 通知前端
  → 前端动态创建侧边栏导航项 + 页面容器
  → 用户点击即可查看模块视窗
```

---

## 注册 API

```python
sdk.Dashboard.register_view(
    id="MyModule",                    # 必填，唯一标识
    title="我的模块",                  # 中文名称
    title_en="My Module",             # 英文名称
    icon_svg='<svg>...</svg>',        # 侧边栏图标 SVG
    html_content='<div>...</div>',     # 页面 HTML 内容
    js_content='function xxx() {}',    # 页面 JavaScript 逻辑
    css_content='.my-style {}',        # 可选自定义 CSS
    iframe_url='',                     # iframe 模式 URL（与 html_content 二选一）
    loader="loadMyModuleView",         # 切换到该页面时调用的 JS 函数名
    group="group_extensions",          # 侧边栏分组
    group_title="",                    # 自定义分组中文名
    group_title_en="",                 # 自定义分组英文名
)
```

### 参数说明

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `id` | `str` | 是 | 视窗唯一标识，建议使用模块名称 |
| `title` | `str` | 否 | 中文显示名称，默认使用 `id` |
| `title_en` | `str` | 否 | 英文显示名称，默认使用 `title` |
| `icon_svg` | `str` | 否 | 侧边栏图标的完整 SVG 字符串 |
| `html_content` | `str` | 否* | 注入模式的页面 HTML 内容 |
| `js_content` | `str` | 否 | 页面 JavaScript 代码 |
| `css_content` | `str` | 否 | 页面自定义 CSS 样式 |
| `iframe_url` | `str` | 否* | iframe 模式的 URL，设置后忽略 `html_content` |
| `loader` | `str` | 否 | 页面激活时自动调用的 JS 函数名 |
| `group` | `str` | 否 | 侧边栏分组标识，默认 `group_extensions` |
| `group_title` | `str` | 否 | 自定义分组的中文标题 |
| `group_title_en` | `str` | 否 | 自定义分组的英文标题 |

> *`html_content` 和 `iframe_url` 至少提供一个，否则页面为空白。

---

## 两种注入模式

### 模式一：HTML/JS 注入（推荐）

直接提供 HTML、JS、CSS 字符串，Dashboard 会将内容注入到页面中。该模式与 Dashboard 样式完全一致，推荐使用 Dashboard 提供的 CSS 类名。

```python
sdk.Dashboard.register_view(
    id="HelloPage",
    title="你好页面", title_en="Hello",
    icon_svg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/></svg>',
    html_content='<h1 class="page-title">Hello World</h1><div class="card"><div class="card-body">这是一个示例页面</div></div>',
    group="group_tools",
)
```

> 完整的天气模块示例（包含 API 路由、JS 交互等）请见下方 [完整模块示例](#完整模块示例)。

### 模式二：iframe 嵌入

模块提供自己的 HTML 页面 URL（需自行注册路由），Dashboard 以 iframe 方式嵌入。适合需要完全独立 UI 或复杂交互的场景。

```python
sdk.Dashboard.register_view(
    id="MyVisualizer",
    title="数据可视化", title_en="Data Visualizer",
    iframe_url="/MyVisualizer/view",
    group="group_tools",
)
```

> iframe 模式会自动在 URL 后追加 `token` 参数用于认证。

---

## 侧边栏分组

模块可指定视窗所在的侧边栏分组。Dashboard 内置以下分组：

| 分组标识 | 中文名 | 位置 |
|---------|--------|------|
| `group_overview` | 概览 | 第1组 |
| `group_events` | 事件 | 第2组 |
| `group_extensions` | 扩展 | 第3组（默认） |
| `group_system` | 系统 | 第4组 |
| `group_tools` | 工具 | 第5组 |

指定内置分组名，模块视窗会追加到该分组末尾：

```python
group="group_tools"  # 追加到"工具"分组
```

也可以使用自定义分组名（不以 `group_` 开头），Dashboard 会自动创建新分组：

```python
group="my_group",
group_title="我的分组",
group_title_en="My Group",
```

---

## 常用 CSS 类名

模块视窗使用 HTML 注入模式时，可直接使用 Dashboard 已有的 CSS 类名来保持视觉一致性：

| 类名 | 用途 |
|------|------|
| `page-title` | 页面标题，如 `<h1 class="page-title">标题</h1>` |
| `card` | 卡片容器 |
| `card-header` | 卡片标题栏 |
| `card-body` | 卡片内容区域 |
| `grid-2` | 两列网格布局 |
| `grid-3` | 三列网格布局 |
| `btn` | 基础按钮 |
| `btn-primary` | 主按钮（蓝色） |
| `btn-secondary` | 次要按钮 |
| `btn-icon` | 图标按钮 |
| `btn-danger` | 危险操作按钮 |

Dashboard 使用 CSS 变量控制主题色，你可以在模块视窗中直接引用：

| CSS 变量 | 用途 |
|----------|------|
| `var(--bg-p)` | 主背景色 |
| `var(--bg-s)` | 次背景色 |
| `var(--bg-t)` | 三级背景色（卡片等） |
| `var(--tx-p)` | 主文字色 |
| `var(--tx-s)` | 次文字色 |
| `var(--tx-t)` | 辅助文字色 |
| `var(--bd)` | 边框色 |
| `var(--accent)` | 强调色 |
| `var(--ok-c)` | 成功色 |
| `var(--er-c)` | 错误色 |

这些变量会根据 Dashboard 的亮色/暗色主题自动切换，模块无需额外处理。

---

## 认证与 API 调用

在模块视窗的 JS 中调用模块自己的 API 时，需要携带 Dashboard 的 Token 进行认证：

```javascript
var token = localStorage.getItem('__ep_tk__');
var resp = await fetch('/YourModule/api/data', {
    headers: { 'Authorization': 'Bearer ' + token }
});
var data = await resp.json();
```

模块的 API 端点可以自行决定是否验证 Token。如果需要验证，可以从请求头中提取：

```python
async def _api_data(self, request):
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    if not token:
        return {"error": "Unauthorized"}, 401
    return {"data": "hello"}
```

---

## 完整模块示例

以下是一个完整的天气模块示例，展示如何注册视窗、提供 API 数据、以及在卸载时清理资源：

```python
from ErisPulse import sdk
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.Core.Event import command


class Main(BaseModule):
    def __init__(self):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("Weather")
        self.config = self._load_config()

    @staticmethod
    def get_load_strategy():
        from ErisPulse.loaders import ModuleLoadStrategy
        return ModuleLoadStrategy(lazy_load=False, priority=50)

    async def on_load(self, event):
        self._register_routes()
        self._register_dashboard_view()
        self.logger.info("天气模块已加载")

    async def on_unload(self, event):
        self._unregister_routes()
        if hasattr(self.sdk, 'Dashboard') and self.sdk.Dashboard:
            self.sdk.Dashboard.unregister_view("Weather")
        self.logger.info("天气模块已卸载")

    def _load_config(self):
        config = self.sdk.config.getConfig("Weather")
        if not config:
            default = {"city": "北京", "api_key": ""}
            self.sdk.config.setConfig("Weather", default)
            return default
        return config

    def _register_routes(self):
        r = self.sdk.router
        r.register_http_route("Weather", "/api/current",
                              handler=self._api_current, methods=["GET"])

    def _unregister_routes(self):
        r = self.sdk.router
        try:
            r.unregister_http_route("Weather", "/api/current")
        except Exception:
            pass

    async def _api_current(self, request):
        return {
            "city": self.config.get("city", "北京"),
            "temp": 25,
            "humidity": 60,
        }

    def _register_dashboard_view(self):
        try:
            dashboard = self.sdk.Dashboard
            dashboard.register_view(
                id="Weather",
                title="天气", title_en="Weather",
                icon_svg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>',
                html_content='''
                    <h1 class="page-title">天气查询</h1>
                    <p style="color:var(--tx-s);margin-bottom:16px">查看当前天气信息</p>
                    <div class="grid-2">
                        <div class="card">
                            <div class="card-header">当前天气</div>
                            <div class="card-body">
                                <div id="weather-info" style="font-size:14px;color:var(--tx-s)">点击刷新加载</div>
                            </div>
                        </div>
                        <div class="card">
                            <div class="card-header">操作</div>
                            <div class="card-body">
                                <button class="btn btn-primary" onclick="refreshWeather()">刷新</button>
                            </div>
                        </div>
                    </div>
                ''',
                js_content='''
                    async function loadWeatherView() { await refreshWeather(); }
                    async function refreshWeather() {
                        var el = document.getElementById('weather-info');
                        if (!el) return;
                        el.textContent = '加载中...';
                        try {
                            var resp = await fetch('/Weather/api/current', {
                                headers: { 'Authorization': 'Bearer ' + localStorage.getItem('__ep_tk__') }
                            });
                            var data = await resp.json();
                            el.innerHTML = '<p>城市: ' + (data.city || '--') + '</p>' +
                                           '<p>温度: ' + (data.temp || '--') + '°C</p>' +
                                           '<p>湿度: ' + (data.humidity || '--') + '%</p>';
                        } catch (e) {
                            el.textContent = '加载失败: ' + e.message;
                        }
                    }
                ''',
                loader="loadWeatherView",
                group="group_tools",
            )
        except Exception as e:
            self.logger.warning(f"注册 Dashboard 视窗失败: {e}")
```

---

## 注销视窗

模块卸载时应调用 `unregister_view()` 清理已注册的视窗：

```python
async def on_unload(self, event):
    if hasattr(self.sdk, 'Dashboard') and self.sdk.Dashboard:
        self.sdk.Dashboard.unregister_view("Weather")
```

注销后 Dashboard 前端会通过 WebSocket 实时移除侧边栏导航项和页面内容，无需用户刷新。

---

## 注意事项

1. **加载顺序** — Dashboard 的加载优先级为 `99999`（高优先级），你的模块优先级应低于此值（如 `50`），确保 Dashboard 先加载完成
2. **防御性编程** — 注册视窗时使用 `try/except` 包裹，因为 Dashboard 模块可能未安装或未加载
3. **资源清理** — 在 `on_unload` 中调用 `unregister_view()` 移除已注册的视窗
4. **ID 唯一性** — `id` 参数在整个 Dashboard 中必须唯一，建议直接使用模块名称
5. **SVG 图标** — `icon_svg` 应为完整的 `<svg>` 标签，建议尺寸使用 `viewBox="0 0 24 24"`，使用 `stroke="currentColor"` 继承 Dashboard 主题色
6. **JS 函数命名** — `js_content` 中的函数名应具有唯一性（如 `loadWeatherView`），避免与其他模块冲突
7. **动态更新** — 模块注册/注销视窗后，Dashboard 前端会通过 WebSocket 实时更新侧边栏，无需刷新页面

---



### Cron 定时任务

# ErisPulse-Cron

> [!TIP]
> **什么时候需要读这篇**：当你的模块需要定时/延时触发逻辑（定时提醒、周期监控、Cron 表达式调度），且希望任务在框架重启后不丢失时读这篇。不需要则跳过。

[ErisPulse-Cron](https://github.com/wsu2059q/ErisPulse-Cron) 是 ErisPulse 生态的**定时任务调度模块**，为其他模块提供统一的定时任务 API：支持一次性定时、间隔循环、Cron 表达式三种任务类型，回调传参，SQLite 持久化（重启不丢任务）。

> [!IMPORTANT]
> Cron **不是** ErisPulse 框架的内置功能，需要单独安装：
>
> ```bash
> epsdk install Cron
> ```

安装后通过 `sdk.Cron` 访问全部接口。

---

## 功能速览

- **三种定时类型**：一次性（`once`）、间隔循环（`interval`）、Cron 表达式（`cron`）
- **回调传参**：创建时传入 `callback_data`，触发时原样返回，方便识别任务来源
- **持久化**：任务存储在 SQLite（经 `sdk.storage`），框架重启后自动恢复
- **错过策略**：立即触发 / 跳过 / 重新调度，可按任务选择
- **任务管理**：暂停、恢复、取消、手动触发、清理过期任务
- **Dashboard 集成**：已安装 [ErisPulse-Dashboard](dashboard.md) 时自动注册管理视窗

---

## 快速开始

```python
from ErisPulse import sdk

# 1. 注册回调处理器
@sdk.Cron.on_trigger
async def handle_trigger(info):
    data = info["callback_data"]
    print(f"任务触发: {info['task_id']}, 数据: {data}")

# 2. 创建定时任务
task_id = sdk.Cron.once(
    delay=60,
    callback_data={"type": "reminder", "msg": "该喝水了"},
)
```

---

## API 概览

### 创建任务

```python
# 一次性：延迟 600 秒触发
sdk.Cron.once(delay=600, callback_data={"order_id": "123"}, label="订单超时提醒")

# 间隔循环：每 300 秒触发，最多 100 次
sdk.Cron.interval(interval_seconds=300, callback_data={"monitor": "server-1"}, max_runs=100)

# Cron 表达式：工作日每天 9:30
sdk.Cron.cron(expression="30 9 * * 1-5", callback_data={"type": "daily_report"})

# 通用可选参数：trigger_at（绝对时间戳）、delay（首次延迟）、timezone、
# max_runs（0=无限）、label、source（创建者模块名）、missed_policy（错过策略）
```

常用 Cron 表达式：`*/5 * * * *`（每 5 分钟）、`0 8 * * *`（每天早 8 点）、`30 9 * * 1-5`（工作日 9:30）、`0 0 1 * *`（每月 1 号）。

### 回调

```python
@sdk.Cron.on_trigger
async def my_handler(info):
    # info 含 task_id / task_type / callback_data / label / source /
    # run_count / max_runs / created_at / last_run / trigger_time
    ...
```

支持注册多个 handler，全部依次调用，单个 handler 异常不影响其他 handler。

### 管理任务

```python
sdk.Cron.cancel(task_id)                  # 取消
sdk.Cron.pause(task_id)                   # 暂停
sdk.Cron.resume(task_id)                  # 恢复（reschedule=True 重新计算下次触发）
await sdk.Cron.trigger_now(task_id)       # 手动立即触发（不影响原计划）
sdk.Cron.get_task(task_id)                # 查看单个任务
sdk.Cron.list_tasks(source="MyModule")    # 列出任务（支持 source/status/task_type 过滤）
sdk.Cron.delete_task(task_id)             # 删除任务记录
sdk.Cron.cleanup()                        # 清理 7 天前的已完成/已取消任务
```

### 错过策略（missed_policy）

框架重启后，对于错过触发时间的任务：

| 策略 | 行为 |
|------|------|
| `fire_immediately` | 立即触发（默认） |
| `skip` | 跳过本次，等下次 |
| `reschedule` | 从当前时间重新计算下次触发 |

---

## 模块卸载时的行为

Cron 的任务数据是**持久化资产**：任务创建方模块被卸载或禁用不会删除已创建的任务。但该模块注册的回调句柄会被清理——基于归属权系统的[外部清理钩子](../advanced/ownership.md#工具模块指南托管其它模块的句柄)，Cron 在替其他模块托管回调时会自动记名，对方模块被卸载/禁用时自动抛弃其回调句柄，保证对方模块实例可以被正常回收。

- 任务创建方**重载**后重新 `on_trigger` 即恢复接收触发
- 不再需要的任务可用 `sdk.Cron.cancel(task_id)` / `delete_task(task_id)` 清理

---



### Takumi 图片渲染

# ErisPulse-Takumi

> [!TIP]
> **什么时候需要读这篇**：当你需要把 HTML / 节点树 / Jinja 模板渲染成图片发到聊天平台（统计卡片、排行榜、图文长文）时读这篇。不需要则跳过。

[ErisPulse-Takumi](https://pypi.org/project/ErisPulse-Takumi/) 是 ccd2s 维护的 **第三方图片渲染模块**，基于 [takumi-py](https://github.com/BalconyJH/takumi-py)，让 Bot 能够将 HTML、节点树、Jinja 模板、SVG、动画渲染为图片。模块 **内置中英文字体**（Noto Sans SC / Roboto / Source Code Pro），无需额外配置。

> [!IMPORTANT]
> Takumi **不是** ErisPulse 框架的内置功能，需要单独安装：
>
> ```bash
> epsdk install Takumi
> ```

适用场景：

- 将数据/统计渲染为卡片图片
- 将 Markdown / 长文本渲染为排版稳定的图片，规避平台样式差异
- 生成 SVG / 动画，实现动态视觉效果
- 中英混排图文（内置字体开箱即用）

---

## 安装与启用

```bash
epsdk install Takumi
```

安装后模块自动加载，在配置中确认启用：

```toml
[Takumi]
enabled = true
```

---

## 快速上手

模块自动加载后，通过模块管理器获取，或使用 `sdk` 快捷方式：

```python
from ErisPulse import sdk

takumi = sdk.module.get("Takumi")
# 等价写法：takumi = sdk.Takumi
```

### 渲染 HTML

```python
png = takumi.render_html(
    """
    <div class="card">
      <h1>你好，ErisPulse</h1>
      <p>由 Takumi 渲染</p>
    </div>
    """,
    stylesheets=["""
    .card {
      width: 800px;
      padding: 48px;
      color: white;
      background: #111827;
      font-family: "Noto Sans SC";
    }
    """],
    width=800,
    height=None,   # 按内容自动撑高
    lang="zh-CN",
)
```

### 渲染节点树

```python
png = takumi.render_node(
    {
        "type": "text",
        "text": "中文和 English 都可直接渲染",
        "style": {"fontSize": 48, "color": "#111827"},
    },
    width=800,
    height=None,
    lang="zh-CN",
)
```

`png` 是 `bytes`，可通过 `event.reply(png, method="Image")` 发送（详见 [发送渲染结果](#发送渲染结果)）。

---

## 渲染 API

`sdk.Takumi` 代理了底层 `takumi_py.Renderer` 的全部能力：所有渲染、测量、SVG、动画、模板方法都可直接在 `sdk.Takumi` 上调用。对这些方法，模块会在调用时**自动注入内置字体回退栈**（`takumi.families`），无需手动传 `font_families`；若显式传入则尊重调用方设置。

### 方法总览

| 类别 | 方法 | 返回 | 说明 |
|------|------|------|------|
| 静态渲染 | `render_html(html, ...)` | `bytes` | 渲染 HTML 字符串 |
| | `render_node(node, ...)` | `bytes` | 渲染节点树（dict） |
| | `render_template(name, ctx, ...)` | `bytes` | 渲染 Jinja 模板 |
| | `render_compiled(node, ...)` | `bytes` | 渲染预编译节点 |
| SVG 输出 | `render_svg_html(html, ...)` | `str` | 输出 SVG（HTML 输入） |
| | `render_svg_node(node, ...)` | `str` | 输出 SVG（节点树输入） |
| | `render_svg_template(name, ctx, ...)` | `str` | 输出 SVG（模板输入） |
| | `render_svg_compiled(node, ...)` | `str` | 输出 SVG（预编译输入） |
| 动画 | `render_animation(scenes, ...)` | `bytes` | 编码多帧动画 |
| | `render_sequence_at_time(scenes, time_ms, ...)` | `bytes` | 取序列某一时刻帧 |
| 测量 | `measure_node(node, ...)` | `dict` | 测量节点树布局 |
| | `measure_html(html, ...)` | `dict` | 测量 HTML 布局 |
| | `measure_compiled(node, ...)` | `dict` | 测量预编译节点 |
| 编译 | `compile_node(node)` | `CompiledNode` | 编译节点树 |
| | `compile_html(html, ...)` | `CompiledNode` | 编译 HTML |
| 字体 | `register_font(font)` | `list[str]` | 注册自定义字体，返回 family 列表 |
| | `register_fonts(fonts)` | `list[str]` | 批量注册 |

> `CompiledNode` 暴露 `resource_urls()` 方法，可预先发现待加载的 HTTP(S) 图片引用，便于提前准备资源。

### 通用参数

以下参数适用于静态渲染与 SVG 方法（动画方法另有 `fps` 等，见对应示例）：

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `stylesheets` | `list[str]` | `None` | 文档级 CSS 字符串列表；内联 `style` 仍随 HTML 一起解析 |
| `width` | `int \| None` | `1200` | 视口宽度（像素）；`None` 按布局推断 |
| `height` | `int \| None` | `630` | 画布高度（像素）；`None` 按内容自动撑高（见 [视口与输出格式](#视口与输出格式)） |
| `lang` | `str \| None` | `None` | BCP-47 语言标签（如 `zh-CN`），影响文本整形与换行 |
| `font_families` | `list[str]` | 自动注入 | 字体回退栈；便捷方法默认注入内置字体 |
| `format` | `str` | `"png"` | 输出格式（见 [视口与输出格式](#视口与输出格式)） |
| `device_pixel_ratio` | `float` | `1.0` | 设备像素比，控制输出分辨率 |
| `time_ms` | `int` | `0` | 动画采样时刻（毫秒） |
| `dithering` | `str` | `"none"` | 抖动算法：`none` / `ordered-bayer` / `floyd-steinberg` |
| `quality` | `int \| None` | `None` | 有损编码质量 |
| `lossless` | `bool \| None` | `None` | 是否无损编码 |
| `images` | `list` | `None` | 本次渲染的图片资源（`ImageResource` 或 `(src, bytes)` 元组） |
| `keyframes` | `Mapping` | `None` | 结构化关键帧，无需写入 `@keyframes` |
| `options` | `RenderOptions` | — | 以 `RenderOptions(...)` 聚合传参，字段与上表一致 |

完整字段定义见 `takumi_py.RenderOptions`。

### 节点树示例

```python
png = takumi.render_node(
    {
        "type": "container",
        "style": {"padding": "32px", "backgroundColor": "#111827"},
        "children": [
            {"type": "text", "text": "标题", "style": {"fontSize": 32, "color": "white"}},
            {"type": "text", "text": "正文", "style": {"fontSize": 18, "color": "#9ca3af"}},
        ],
    },
    width=800,
    height=None,
    lang="zh-CN",
)
```

### Jinja 模板示例

```python
png = takumi.render_template(
    "card.html.jinja",
    {"title": "Takumi", "subtitle": "Jinja to image"},
    stylesheets=["""
    .card {
      width: 800px;
      padding: 48px;
      color: white;
      background: #111827;
    }
    """],
    width=800,
    height=None,
    lang="zh-CN",
)
```

> 可通过 `filters={...}` 注入自定义 Jinja 过滤器，或 `environment=...` 传入完整 `jinja2.Environment`。模板目录与环境配置详见 [takumi-py 模板文档](https://github.com/BalconyJH/takumi-py/blob/main/docs/guides/templates.md)。

### SVG 输出示例

```python
svg = takumi.render_svg_html(
    '<div class="card">Hello</div>',
    stylesheets=[".card { width: 800px; color: black; }"],
    width=800,
    height=None,
)
```

### 动画示例

```python
from takumi_py import AnimationScene

webp = takumi.render_animation(
    [
        AnimationScene(
            {"type": "container", "style": {"width": "100%", "height": "100%", "backgroundColor": "black"}},
            duration_ms=100,
        ),
        AnimationScene(
            {"type": "container", "style": {"width": "100%", "height": "100%", "backgroundColor": "white"}},
            duration_ms=100,
        ),
    ],
    width=64,
    height=64,
    fps=20,
    format="webp",
)
```

> 每帧由 `AnimationScene(node, duration_ms=...)` 构成，`duration_ms` 必须为正数。

---

## 视口与输出格式

### 输出格式

| 场景 | `format` 取值 |
|------|---------------|
| 静态图片 | `png`（默认） / `jpeg` / `jpg` / `webp` / `ico` / `raw` |
| 动画 | `webp`（默认） / `apng` / `gif` |

`format="raw"` 返回行主序 RGBA 字节流，用于自定义像素级处理。

### 关于 width 与 height

`width` 与 `height` 的角色不对称：

- `width` 是**视口宽度**，文本与布局按它换行、回流。**应固定**为具体数值（如 `800`），否则画布会按内容自然宽度拉伸、文字不换行，尺寸不可控。
- `height` 是**画布高度**，随内容增长。`height` 默认值为 `630`；传入 `height=None` 时，Takumi 会**根据内容自动撑高画布**（auto viewport）。

> [!TIP]
> **推荐组合：固定 `width` + `height=None`。** 仅当需要固定尺寸画布或裁切效果时，才传入具体的 `height`。

> [!NOTE]
> `width` / `height` 任一在技术上都可传 `None` 让其按布局推断（如节点自身已声明尺寸时）；两者都给定时，输出尺寸为确定值。

---

## 字体

### 内置字体

| 字体 | family | 类别 |
|------|--------|------|
| Noto Sans SC | `Noto Sans SC` | sans-serif |
| Roboto | `Roboto` | sans-serif |
| Roboto Italic | `Roboto` | sans-serif（italic） |
| Source Code Pro | `Source Code Pro` | monospace |
| Source Code Pro Italic | `Source Code Pro` | monospace（italic） |

模块属性：

| 属性 | 说明 |
|------|------|
| `takumi.fonts` | 内置字体文件名列表 |
| `takumi.families` | 已注册的字体 family 列表 |

### 自动注入

`sdk.Takumi` 上的全部渲染、测量、SVG、动画、模板方法会自动注入 `takumi.families` 作为字体回退栈。若直接调用 `takumi.renderer`（原生实例）或通过 `create_renderer()` 创建的独立实例，则需手动传 `font_families=takumi.families`。

### 自定义字体

```python
from takumi_py import FontResource

families = takumi.renderer.register_font(
    FontResource(
        font_bytes,
        name="MyFont",
        weight=400,
        style="normal",
        generic_family="sans-serif",
    )
)
```

`register_font` 返回注册的 family 名称列表，可在后续渲染时作为 `font_families` 传入。

---

## 渲染器实例

### 原生 Renderer

`takumi.renderer` 是原始的 `takumi_py.Renderer` 实例。直接调用时需手动传 `font_families`：

```python
png = takumi.renderer.render_html(
    "<div>你好</div>",
    font_families=takumi.families,
    lang="zh-CN",
)
```

### 独立 Renderer

需要隔离字体 / 图片 / 资源缓存时（长生命周期进程、多租户场景），可创建独立的 `Renderer`，内置字体会自动注册：

```python
renderer = takumi.create_renderer(cache_max_bytes=64 * 1024 * 1024)

png = renderer.render_html(
    "<div>独立 Renderer</div>",
    font_families=takumi.families,
    width=800,
    height=None,
    lang="zh-CN",
)
```

`create_renderer()` 接受 `takumi_py.Renderer` 的构造参数：

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `load_default_fonts` | `bool` | `False` | 是否加载 takumi-py 自带字体（内置字体始终加载） |
| `fonts` | `list[FontResource]` | `None` | 额外注册的自定义字体 |
| `cache_max_bytes` | `int \| None` | `None` | 资源缓存上限（字节）；`0` 禁用 |
| `persistent_images` | `list` | `None` | 持久化图片资源 |

> 独立实例不经过模块代理，因此若要保留统一的内置字体回退栈，需显式传入 `font_families=takumi.families`。若显式传入 `font_families`，模块会尊重调用方设置，不再注入默认回退栈；`RenderOptions(font_families=...)` 同样有效。

---

## 发送渲染结果

渲染得到的图片为 `bytes`，可通过事件回复直接发送：

```python
from ErisPulse import sdk

takumi = sdk.Takumi
png = takumi.render_html("<div>hello</div>", lang="zh-CN")

# 方式一：以 Image 方法回复
await event.reply(png, method="Image")

# 方式二：通过 OneBot12 消息段回复
from ErisPulse.Core.Event import MessageBuilder
await event.reply_ob12(
    MessageBuilder().image(png).build()
)
```

> 不同平台对图片的封装由适配器统一处理。详见 [MessageBuilder 详解](../advanced/message-builder.md) 与 [发送方法规范](../standards/send-method-spec.md)。

---

## 配置

```toml
[Takumi]
enabled = true
```

---



====
平台概览
====


### 平台特性与 SendDSL 通用语法

# ErisPulse PlatformFeatures 文档

> 基线协议：[OneBot12](https://12.onebot.dev/) 
> 
> 本文档为**平台特定功能指南**，包含：
> - 各适配器支持的Send方法链式调用示例
> - 平台特有的事件/消息格式说明
> 
> 通用使用方法请参考：
> - [基础概念](../getting-started/basic-concepts.md)
> - [事件转换标准](../standards/event-conversion.md)  
> - [API响应规范](../standards/api-response.md)

---

## 平台特定功能

此部分由各适配器开发者维护，用于说明该适配器与 OneBot12 标准的差异和扩展功能。请参考以下各平台的详细文档：

- [维护说明](maintain-notes.md)

- [云湖平台特性](yunhu.md)
- [云湖用户平台特性](yunhu_user.md)
- [Oopz平台特性](oopz.md)
- [Telegram平台特性](telegram.md)
- [OneBot11平台特性](onebot11.md)
- [OneBot12平台特性](onebot12.md)
- [SnowLuma平台特性](snowluma.md)
- [邮件平台特性](email.md)
- [Kook(开黑啦)平台特性](kook.md)
- [Matrix平台特性](matrix.md)
- [企业微信平台特性](wecom.md)
- [Bilibili 平台特性](bilibili.md)
- [Minecraft 平台特性](minecraft.md)
- [QQ官方机器人平台特性](qqbot.md)
- [花枫咖啡馆](ideaura.md)
- [Discord](discord.md)
- [Webhook协议桥](webhook.md)
- [微信公众号](wechatmp.md)
- [微信ClawBot](wechatclaw.md)
- [Sandbox 沙盒](sandbox.md)
- [Terminal 终端](terminal.md)

---

## 通用接口

### Send 链式调用
所有适配器都支持以下标准调用方式：

> **注意：** 文档中的 `{AdapterName}` 需替换为实际适配器名称（如 `yunhu`、`telegram`、`onebot11`、`email` 等）。

1. 指定类型和ID: `To(type,id).Func()`
   ```python
   # 获取适配器实例
   my_adapter = adapter.get("{AdapterName}")
   
   # 发送消息
   await my_adapter.Send.To("user", "U1001").Text("Hello")
   
   # 例如：
   yunhu = adapter.get("yunhu")
   await yunhu.Send.To("user", "U1001").Text("Hello")
   ```
2. 仅指定ID: `To(id).Func()`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.To("U1001").Text("Hello")
   
   # 例如：
   telegram = adapter.get("telegram")
   await telegram.Send.To("U1001").Text("Hello")
   ```
3. 指定发送账号: `Using(account_id)`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.Using("bot1").To("U1001").Text("Hello")
   
   # 例如：
   onebot11 = adapter.get("onebot11")
   await onebot11.Send.Using("bot1").To("U1001").Text("Hello")
   ```
4. 直接调用: `Func()`
   ```python
   my_adapter = adapter.get("{AdapterName}")
   await my_adapter.Send.Text("Broadcast message")
   
   # 例如：
   email = adapter.get("email")
   await email.Send.Text("Broadcast message")
   ```

#### 异步发送与结果处理

Send DSL 的方法返回 `asyncio.Task` 对象，这意味着您可以选择是否立即等待结果：

```python
# 获取适配器实例
my_adapter = adapter.get("{AdapterName}")

# 不等待结果，消息在后台发送
task = my_adapter.Send.To("user", "123").Text("Hello")

# 如果需要获取发送结果，稍后可以等待
result = await task
```

#### 发送规则装饰器

在实际开发中，经常需要：发送成功后才执行后续逻辑、失败自动重试、超时取消、发送进度监控等。Send DSL 内置了一套发送规则装饰器，通过链式方法附加规则：

| 方法 | 说明 |
|--------|------|
| `.Hook(callback)` | 发送成功后执行的回调（可多次调用） |
| `.Retry(times=1)` | 失败自动重试 N 次（含首次共 N+1 次） |
| `.Timeout(seconds)` | 单次发送超时，超时取消（可与 Retry 叠加） |
| `.Defer(seconds)` | 延迟发送（进程内定时，不持久化） |
| `.OnProgress(callback)` | 各阶段进度回调，传入 SendContext |
| `.OnError(callback)` | 最终失败时的错误回调（仅触发一次） |

```python
yunhu = adapter.get("yunhu")

# 发送成功后才扣积分
await (yunhu.Send.To("user", "123")
       .Hook(lambda r: deduct_points("123"))
       .Text("消费成功"))

# 失败重试 + 超时取消 + 进度监控
def on_progress(ctx):
    print(f"阶段: {ctx.stage}, 尝试: {ctx.attempt + 1}/{ctx.max_attempts}")

task = (yunhu.Send.To("user", "123")
        .Retry(3)              # 最多重试 3 次
        .Timeout(10)           # 每次超时 10 秒
        .OnProgress(on_progress)
        .OnError(lambda ctx: notify_admin(ctx.error))
        .Text("重要通知"))
```

规则方法返回 `self`，必须放在发送方法（Text/Image 等）之前调用。`SendContext` 包含 `stage`（pending/sending/retrying/success/failed/timeout）、`attempt`、`elapsed`、`error`、`result` 等字段，便于监控。

#### 批量构建模式（Build）

一条链路中构建多个发送方法，最后统一执行。适用于“一口气发多条消息”的场景：

```python
yunhu = adapter.get("yunhu")

# 构建多条消息，统一发送
results = await (yunhu.Send.To("user", "123")
                .Build()                     # 进入构建模式
                .Text("通知一")
                .Image("pic.jpg")
                .Text("通知二")
                .send_all())                 # 统一执行
# results = [Text结果, Image结果, Text结果]
```

`.send_all()` 默认**并行**执行（并发发送，效率高）。需要保证消息到达顺序时调用 `.Sequential()` 串行执行：

```python
# 串行执行（保证顺序）+ 失败重试
await (yunhu.Send.To("group", "456")
       .Build()
       .Sequential()                # 按顺序依次发送
       .Retry(2)                     # 失败的条目各自重试
       .Text("第一条").Text("第二条")
       .send_all())
```

批量执行采用**失败继续**策略：某条失败不会中断其他条，失败的条目自动重试。批量也支持整批的 `Hook`（全部成功后触发）、`OnError`（有失败时触发）、`OnProgress`（进度回调）。

> 更详细的规则与批量构建说明请参考 [SendDSL 详解](../developer-guide/adapters/send-dsl.md)。

### 事件监听
有三种事件监听方式：

1. 平台原生事件监听：
   ```python
   from ErisPulse.Core import adapter, logger
   
   @adapter.on("event_type", raw=True, platform="{AdapterName}")
   async def handler(data):
       logger.info(f"收到{AdapterName}原生事件: {data}")
   ```

2. OneBot12标准事件监听：
   ```python
   from ErisPulse.Core import adapter, logger

   # 监听OneBot12标准事件
   @adapter.on("event_type")
   async def handler(data):
       logger.info(f"收到标准事件: {data}")

   # 监听特定平台的标准事件
   @adapter.on("event_type", platform="{AdapterName}")
   async def handler(data):
       logger.info(f"收到{AdapterName}标准事件: {data}")
   ```

3. Event模块监听：
    `Event`的事件基于 `adapter.on()` 函数，因此`Event`提供的事件格式是一个OneBot12标准事件

    ```python
    from ErisPulse.Core.Event import message, notice, request, command

    message.on_message()(message_handler)
    notice.on_notice()(notice_handler)
    request.on_request()(request_handler)
    command("hello", help="发送问候消息", usage="hello")(command_handler)

    async def message_handler(event):
        logger.info(f"收到消息: {event}")
    async def notice_handler(event):
        logger.info(f"收到通知: {event}")
    async def request_handler(event):
        logger.info(f"收到请求: {event}")
    async def command_handler(event):
        logger.info(f"收到命令: {event}")
    ```

其中，最推荐的是使用 `Event` 模块进行事件处理，因为 `Event` 模块提供了丰富的事件类型，以及丰富的事件处理方法。

---

## 标准格式
为方便参考，这里给出了简单的事件格式，如果需要详细信息，请参考上方的链接。

> **注意：** 以下格式为基础 OneBot12 标准格式，各适配器可能在此基础上有扩展字段。具体请参考各适配器的特定功能说明。

### 标准事件格式
所有适配器必须实现的事件转换格式：
```json
{
  "id": "event_123",
  "time": 1752241220,
  "type": "message",
  "detail_type": "group",
  "platform": "example_platform",
  "self": {"platform": "example_platform", "user_id": "bot_123"},
  "message_id": "msg_abc",
  "message": [
    {"type": "text", "data": {"text": "你好"}}
  ],
  "alt_message": "你好",
  "user_id": "user_456",
  "user_nickname": "ExampleUser",
  "group_id": "group_789"
}
```

### 标准响应格式
#### 消息发送成功
```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "message_id": "1234",
    "time": 1632847927.599013
  },
  "message_id": "1234",
  "message": "",
  "echo": "1234",
  "{platform}_raw": {...}
}
```

#### 消息发送失败
```json
{
  "status": "failed",
  "retcode": 10003,
  "data": null,
  "message_id": "",
  "message": "缺少必要参数",
  "echo": "1234",
  "{platform}_raw": {...}
}
```

---

## 参考链接
ErisPulse 项目：
- [主库](https://github.com/ErisPulse/ErisPulse/)
- [Yunhu 适配器库](https://github.com/ErisPulse/ErisPulse-YunhuAdapter)
- [Telegram 适配器库](https://github.com/ErisPulse/ErisPulse-TelegramAdapter)
- [OneBot 适配器库](https://github.com/ErisPulse/ErisPulse-OneBotAdapter)

相关官方文档：
- [OneBot V11 协议文档](https://github.com/botuniverse/onebot-11)
- [Telegram Bot API 官方文档](https://core.telegram.org/bots/api)
- [云湖官方文档](https://www.yhchat.com/document/1-3)

## 参与贡献

我们欢迎更多开发者参与编写和维护适配器文档！请按照以下步骤提交贡献：
1. Fork [ErisPuls](https://github.com/ErisPulse/ErisPulse) 仓库。
2. 在 `docs/platform-features/` 目录下创建一个 Markdown 文件，并命名格式为 `<平台名称>.md`。
3. 在本 `README.md` 文件中添加对您贡献的适配器的链接以及相关官方文档。
4. 提交 Pull Request。

感谢您的支持！

