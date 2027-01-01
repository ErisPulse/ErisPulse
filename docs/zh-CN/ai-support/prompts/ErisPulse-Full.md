以下是 ErisPulse SDK 开发文档（模块与适配器开发全量知识库）。请基于文档内容回答；
文档未覆盖的 API 以 SDK 源码 docstring 为准，不要编造不存在的接口或行为。


---


# ErisPulse 完整开发物料
> **注意**：本文档内容较多，建议仅用于具有强大上下文能力的 AI 模型


---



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
快速开始
====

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



====
入门指南
====


### 入门指南总览

# 入门指南

> [!TIP]
> **什么时候需要读这篇**：机器人已经用 [5 分钟快速开始](../quick-start.md) 跑起来了，想系统理解框架的核心概念、把常用能力学全。还没跑起来先去完成快速开始；只想按需查某个问题则直接跳到对应单篇。

机器人跑起来之后，这里带你系统理解框架的核心概念和常用能力。

## 学习路径

以下即文档首页定义的 **L1 核心五篇**——按顺序读完（约 1–2 小时）即可独立开发 90% 的功能：

| 步骤 | 主题 | 说明 |
|------|------|------|
| 1 | [模块开发入门](../developer-guide/modules/getting-started.md) | 创建独立模块包，理解模块结构与注册机制 |
| 2 | [基础概念](basic-concepts.md) | 理解 ErisPulse 的核心架构和模块设计 |
| 3 | [Event 包装类](../developer-guide/modules/event-wrapper.md) | 掌握事件对象的回复、请求与字段访问 |
| 4 | [配置文件说明](../user-guide/configuration.md) | 会填配置、懂热更新与环境变量覆盖 |
| 5 | [异常捕获](../advanced/errors.md) | 认识框架异常层级，写出不崩的处理链 |

本目录内还有几篇**按需查阅**的配套文档：

| 文档 | 什么时候读 |
|------|-----------|
| [创建第一个机器人](first-bot.md) | 想先动手写一个嵌入式处理器，再学模块化开发 |
| [事件处理入门](event-handling.md) | 需要按事件类型（消息 / 命令 / 通知 / 请求）速查处理方式 |
| [常见任务示例](common-tasks.md) | 要复制存储、定时任务、权限控制的现成完整代码 |
| [IDE 补全指南](ide-completion.md) | 想要平台专有方法的 IDE 自动补全 |

## 开发方式选择

ErisPulse 支持两种开发方式：

| 方式 | 适用场景 | 说明 |
|------|---------|------|
| **嵌入式开发** | 快速原型、项目内部功能 | 直接在 `main.py` 中编写处理器，无需创建独立模块 |
| **模块开发**（推荐） | 生产环境、功能分发 | 创建独立的 Python 包，通过 `epsdk install` 安装使用 |

> 两种方式的详细对比和示例请参考 [创建第一个机器人](first-bot.md) 和 [模块开发入门](../developer-guide/modules/getting-started.md)。

## 架构概览

ErisPulse 采用事件驱动架构，核心由以下系统组成：

- **适配器系统** — 与各平台通信，将平台事件转换为统一的 OneBot12 标准格式
- **事件系统** — 处理消息、命令、通知、请求、元事件五大类事件
- **模块系统** — 通过独立模块扩展功能，支持依赖管理和懒加载
- **核心模块** — 提供 Storage（存储）、Config（配置）、Logger（日志）、Router（路由）等基础能力

> 详细的架构图和初始化流程请参考 [架构概览](../architecture.md)。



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



### 常见任务示例

# 常见任务示例

> [!TIP]
> **什么时候需要读这篇**：想给机器人加某个具体功能时按节查阅——持久化、定时任务、消息过滤、权限控制、批量发送，每一节都是可直接复制的完整示例。想系统学事件处理写法先看 [事件处理入门](event-handling.md)；不需要则跳过。

## 内容列表

1. 数据持久化
2. 定时任务
3. 消息过滤
4. 多平台适配
5. 消息发送进阶（重试/超时/批量）
6. 权限控制
7. 消息统计
8. 搜索功能
9. 图片处理

## 数据持久化

### 简单计数器

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("count", help="查看命令调用次数")
async def count_handler(event):
    # 获取计数
    count = await sdk.storage.aget("command_count", 0)
    
    # 增加计数
    count += 1
    await sdk.storage.aset("command_count", count)
    
    await event.reply(f"这是第 {count} 次调用此命令")
```

### 用户数据存储

```python
@command("profile", help="查看个人资料")
async def profile_handler(event):
    user_id = event.get_user_id()
    
    # 获取用户数据
    user_data = await sdk.storage.aget(f"user:{user_id}", {
        "nickname": "",
        "join_date": None,
        "message_count": 0
    })
    
    profile_text = f"""
昵称: {user_data['nickname']}
加入时间: {user_data['join_date']}
消息数: {user_data['message_count']}
    """
    
    await event.reply(profile_text.strip())

@command("setnick", help="设置昵称")
async def setnick_handler(event):
    user_id = event.get_user_id()
    args = event.get_command_args()
    
    if not args:
        await event.reply("请输入昵称")
        return
    
    # 更新用户数据
    user_data = await sdk.storage.aget(f"user:{user_id}", {})
    user_data["nickname"] = " ".join(args)
    await sdk.storage.aset(f"user:{user_id}", user_data)
    
    await event.reply(f"昵称已设置为: {' '.join(args)}")
```

## 定时任务

### 简单定时器

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command
import asyncio

class TimerModule:
    def __init__(self):
        self.sdk = sdk
        self._tasks = []
    
    async def on_load(self, event):
        """模块加载时启动定时任务"""
        self._start_timers()
        
        @command("timer", help="定时器管理")
        async def timer_handler(event):
            await event.reply("定时器正在运行中...")
    
    def _start_timers(self):
        """启动定时任务"""
        # 每 60 秒执行一次
        task = asyncio.create_task(self._every_minute())
        self._tasks.append(task)
        
        # 每天凌晨执行
        task = asyncio.create_task(self._daily_task())
        self._tasks.append(task)
    
    async def _every_minute(self):
        """每分钟执行的任务"""
        self.sdk.logger.info("每分钟任务执行")
        # 你的逻辑...
    
    async def _daily_task(self):
        """每天凌晨执行的任务（注：基于 UTC 时间计算，如需本地时间请自行调整）"""
        import time
        
        while True:
            # 计算到凌晨的时间
            now = time.time()
            midnight = now + (86400 - now % 86400)
            
            await asyncio.sleep(midnight - now)
            
            # 执行任务
            self.sdk.logger.info("每日任务执行")
            # 你的逻辑...
```

### 使用生命周期事件

```python
@sdk.lifecycle.on("core.init.complete")
async def init_complete_handler(event_data):
    """SDK 初始化完成后启动定时任务"""
    import asyncio
    
    async def daily_reminder():
        """每日提醒"""
        await asyncio.sleep(86400)  # 24小时
        sdk.logger.info("执行每日任务")
    
    # 启动后台任务
    asyncio.create_task(daily_reminder())
```

## 消息过滤

### 关键词过滤

```python
from ErisPulse.Core.Event import message

blocked_words = ["垃圾", "广告", "钓鱼"]

@message.on_message()
async def filter_handler(event):
    text = event.get_text()
    
    # 检查是否包含敏感词
    for word in blocked_words:
        if word in text:
            sdk.logger.warning(f"拦截敏感消息: {word}")
            return  # 不处理此消息
    
    # 正常处理消息
    await event.reply(f"收到: {text}")
```

### 黑名单过滤

```python
# 从配置或存储加载黑名单
blacklist = await sdk.storage.aget("user_blacklist", [])

@message.on_message()
async def blacklist_handler(event):
    user_id = event.get_user_id()
    
    if user_id in blacklist:
        sdk.logger.info(f"黑名单用户: {user_id}")
        return  # 不处理
    
    # 正常处理
    await event.reply(f"你好，{user_id}")
```

## 多平台适配

### 平台特定响应

```python
@command("help", help="显示帮助")
async def help_handler(event):
    platform = event.get_platform()
    
    if platform == "yunhu":
        await event.reply("云湖平台帮助...")
    elif platform == "telegram":
        await event.reply("Telegram platform help...")
    elif platform == "onebot11":
        await event.reply("OneBot11 help...")
    else:
        await event.reply("通用帮助信息")
```

### 平台特性检测

```python
@command("rich", help="发送富文本消息")
async def rich_handler(event):
    platform = event.get_platform()
    
    if platform == "yunhu":
        # 云湖支持 HTML
        yunhu = sdk.adapter.get("yunhu")
        await yunhu.Send.To("user", event.get_user_id()).Html(
            "<b>加粗文本</b><i>斜体文本</i>"
        )
    elif platform == "telegram":
        # Telegram 支持 Markdown
        telegram = sdk.adapter.get("telegram")
        await telegram.Send.To("user", event.get_user_id()).Markdown(
            "**加粗文本** *斜体文本*"
        )
    else:
        # 其他平台使用纯文本
        await event.reply("加粗文本 斜体文本")
```

## 消息发送进阶（重试/超时/批量）

除了简单的 `event.reply()`，你还可以通过适配器的 Send DSL 实现更复杂的发送场景：失败自动重试、超时取消、成功后执行逻辑、批量发送多条消息。

> 下面的示例用 `event.get_detail_type()` 和 `event.get_target_id()` 从事件中获取目标类型和 ID（群聊自动取 group_id，私聊自动取 user_id），避免硬编码。

### 发送成功后执行逻辑

```python
@command("pay", help="模拟支付")
async def pay_handler(event):
    yunhu = sdk.adapter.get(event.get_platform())
    user_id = event.get_user_id()
    # 发送成功后才扣积分
    send_result = await (yunhu.Send.To(event.get_detail_type(), event.get_target_id())
                         .Text("支付成功，已扣除 10 积分"))
    if send_result:
        await sdk.storage.aset(f"points:{user_id}", -10)
```

### 失败重试 + 超时取消

```python
@command("notice", help="发送重要通知")
async def notice_handler(event):
    adapter_inst = sdk.adapter.get(event.get_platform())
    # 最多重试 3 次，每次超时 10 秒
    task = (adapter_inst.Send.To(event.get_detail_type(), event.get_target_id())
            .Retry(3)
            .Timeout(10)
            .OnError(lambda ctx: sdk.logger.error(f"通知发送失败: {ctx.error}"))
            .Text("这是一条重要通知"))
    # 不等待，后台发送
```

### 批量发送多条消息

一条链路发多条消息，统一执行：

```python
@command("announce", help="发送公告")
async def announce_handler(event):
    adapter_inst = sdk.adapter.get(event.get_platform())
    # 构建多条消息，统一发送（默认并行）
    results = await (adapter_inst.Send.To(event.get_detail_type(), event.get_target_id())
                    .Build()
                    .Text("📋 今日公告")
                    .Image("https://example.com/banner.jpg")
                    .Text("详细内容见上方图片")
                    .Retry(2)            # 失败的条目各自重试
                    .send_all())
    sdk.logger.info(f"批量发送完成，共 {len(results)} 条")
```

> 更完整的规则与批量说明请参考 [平台特性指南](../platform-guide/README.md#发送规则装饰器)。

## 权限控制

### 管理员检查

```python
# 配置主人列表
MASTERS = ["user123", "user456"]

def is_master(user_id):
    """检查是否为框架主人"""
    return user_id in MASTERS

@command("master", help="框架主人命令")
async def master_handler(event):
    user_id = event.get_user_id()
    
    if not is_master(user_id):
        await event.reply("权限不足，此命令仅框架主人可用")
        return
    
    await event.reply("框架主人命令执行成功")

@command("addmaster", help="添加框架主人")
async def addmaster_handler(event):
    if not is_master(event.get_user_id()):
        return
    
    args = event.get("text", "").split()
    if len(args) < 2:
        await event.reply("用法: /addmaster <用户ID>")
        return
    
    new_master = args[0]
    MASTERS.append(new_master)
    await event.reply(f"已添加框架主人: {new_master}")
```

### 群组权限

```python
@command("groupinfo", help="查看群组信息")
async def groupinfo_handler(event):
    if not event.is_group_message():
        await event.reply("此命令仅限群聊使用")
        return
    
    group_id = event.get_group_id()
    user_id = event.get_user_id()
    
    await event.reply(f"群组 ID: {group_id}, 你的 ID: {user_id}")
```

## 消息统计

### 消息计数

> **注意**：以下示例使用 `sdk.storage.get/set` 进行简单计数。在高并发场景下，建议使用 `sdk.storage.transaction()` 保证原子性。

```python
@message.on_message()
async def count_handler(event):
    # 获取统计
    stats = await sdk.storage.aget("message_stats", {
        "total": 0,
        "by_user": {},
        "by_day": {}
    })
    
    # 更新统计
    stats["total"] += 1
    
    user_id = event.get_user_id()
    stats["by_user"][user_id] = stats["by_user"].get(user_id, 0) + 1
    
    # 保存
    await sdk.storage.aset("message_stats", stats)

@command("stats", help="查看消息统计")
async def stats_handler(event):
    stats = await sdk.storage.aget("message_stats", {
        "total": 0,
        "by_user": {},
        "by_day": {}
    })
    
    top_users = sorted(
        stats["by_user"].items(),
        key=lambda x: x[1],
        reverse=True
    )[:5]
    
    top_text = "\n".join(
        f"{uid}: {count} 条消息" for uid, count in top_users
    )
    
    await event.reply(f"总消息数: {stats['total']}\n\n活跃用户:\n{top_text}")
```

## 搜索功能

### 简单搜索

> **注意**：以下示例使用内存列表存储消息历史，**程序重启后数据会丢失**。生产环境建议使用 `sdk.storage` 或 SQLite 表进行持久化存储。

```python
from ErisPulse.Core.Event import command, message

# 存储消息历史
message_history = []

@message.on_message()
async def store_handler(event):
    """存储消息用于搜索"""
    user_id = event.get_user_id()
    text = event.get_text()
    
    message_history.append({
        "user_id": user_id,
        "text": text,
        "time": event.get_time()
    })
    
    # 限制历史记录数量
    if len(message_history) > 1000:
        message_history.pop(0)

@command("search", help="搜索消息")
async def search_handler(event):
    args = event.get_command_args()
    
    if not args:
        await event.reply("请输入搜索关键词")
        return
    
    keyword = " ".join(args)
    results = []
    
    # 搜索历史记录
    for msg in message_history:
        if keyword in msg["text"]:
            results.append(msg)
    
    if not results:
        await event.reply("未找到匹配的消息")
        return
    
    # 显示结果
    result_text = f"找到 {len(results)} 条匹配消息:\n\n"
    for i, msg in enumerate(results[:10], 1):  # 最多显示 10 条
        result_text += f"{i}. {msg['text']}\n"
    
    await event.reply(result_text)
```

## 图片处理

### 图片下载和存储

```python
from ErisPulse.Core import client

@message.on_message()
async def image_handler(event):
    """处理图片消息"""
    message_segments = event.get_message()
    
    for segment in message_segments:
        if segment.get("type") == "image":
            file_url = segment.get("data", {}).get("file")
            
            if file_url:
                # 推荐使用 SDK 内置客户端下载图片
                resp = await client.get(file_url)
                if resp.status == 200:
                    image_data = await resp.read()
                    
                    # 存储到文件
                    filename = f"images/{event.get_time()}.jpg"
                    with open(filename, "wb") as f:
                        f.write(image_data)
                    
                    sdk.logger.info(f"图片已保存: {filename}")
                    await event.reply("图片已保存")
```

### 图片识别示例

> **注意**：以下示例使用占位 API 地址，实际使用时请替换为你自己的图片识别服务。

```python
from ErisPulse.Core import client

@command("identify", help="识别图片")
async def identify_handler(event):
    """识别消息中的图片"""
    message_segments = event.get_message()
    
    for segment in message_segments:
        if segment.get("type") == "image":
            file_url = segment.get("data", {}).get("file")
            
            # 调用图片识别 API
            result = await _identify_image(file_url)
            
            await event.reply(f"识别结果: {result}")
            return
    
    await event.reply("未找到图片")

async def _identify_image(url):
    """调用图片识别 API（示例）- 使用 SDK 内置客户端"""
    resp = await client.post(
        "https://api.example.com/identify",
        json={"url": url}
    )
    data = await resp.json()
    return data.get("description", "识别失败")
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
用户指南
====


### 安装和配置

# 安装参考

> [!TIP]
> **什么时候需要读这篇**：需要挑一种安装方式（pip / uv / Docker / ErisPulse-App 客户端），或安装失败要排查时读。只想最快跑起来，[5 分钟快速开始](../quick-start.md) 已覆盖最简流程，不需要则跳过。

## 系统要求

- Python 3.11 – 3.15（3.15t 自由线程 / 无 GIL 构建为实验性支持，框架以实验性 CI 冒烟持续监测，不作正式承诺）
- pip 或 uv（推荐）
- 足够的磁盘空间（至少 100MB）

## 安装方式

### 方式一：使用 pip 安装

```bash
# 安装 ErisPulse
pip install ErisPulse

# 升级到最新版本
pip install ErisPulse --upgrade
```

### 方式二：使用 uv 安装（推荐）

uv 是一个更快的 Python 工具链，推荐用于开发环境。

#### 安装 uv

```bash
# 使用 pip 安装 uv
pip install uv

# 验证安装
uv --version
```

#### 创建虚拟环境

```bash
# 创建项目目录
mkdir my_bot && cd my_bot

# 安装 Python 3.12
uv python install 3.12

# 创建虚拟环境
uv venv
```

#### 激活虚拟环境

```bash
# Windows
.venv\Scripts\activate

# Linux/Mac
source .venv/bin/activate
```

#### 安装 ErisPulse

```bash
# 安装 ErisPulse
uv pip install ErisPulse --upgrade
```

### 方式三：使用 uv tool 安装（全局 CLI，推荐）

只想把 `epsdk` 当全局命令行工具使用时，`uv tool install` 是最干净的方式——
epsdk 运行在独立的工具环境中，不污染任何项目环境：

```bash
# 安装（epsdk 立即可用，无需激活任何虚拟环境）
uv tool install ErisPulse

# 升级（或直接使用 epsdk self-update，会自动走此通道）
uv tool upgrade ErisPulse
```

> [!NOTE]
> 工具环境里的 epsdk 在项目目录内运行时会自动感知项目 `.venv`：
> `epsdk install` 将组件安装进项目环境、`epsdk run` 使用项目环境运行机器人，
> 框架本体仍由工具环境提供，两边互不干扰。
>
> 一键安装脚本（`get.erisdev.com/install`，bash 与 PowerShell 共用同一地址）的菜单中
> 同样提供「全局 CLI 安装（uv tool）」方式，会自动安装 uv 并引导完成。

## 项目初始化与模块安装

安装完成后，项目初始化、模块安装、运行的完整流程见 [5 分钟快速开始](../quick-start.md)。

### 方式四：使用 ErisPulse-App 客户端（免终端）

不想装 Python 环境？[ErisPulse-App](../ecosystem/app.md) 是官方全平台客户端
（Android / Windows / Linux / macOS），**手机直接运行**，桌面版支持最小化到
系统托盘后台常驻；内置 Python 运行时与 ErisPulse SDK，无需终端与手动配置：

- 从 [GitHub Releases](https://github.com/ErisPulse/ErisPulse-App/releases) 按平台选择下载
  （Android `online`/`offline` APK、Windows `setup.exe`/`zip`、Linux `tar.gz`、macOS `zip`）
- 在 App 内创建并启动实例，通过原生界面管理适配器与模块、浏览模块商店

> 完整说明见 [ErisPulse-App 安装与使用](../ecosystem/app.md)。

## 验证安装

### 检查安装

```bash
# 检查 ErisPulse 版本
epsdk --version
```

### 运行测试

```bash
# 运行项目
epsdk run main.py
```

如果看到类似的输出说明安装成功：

```
[INFO] 正在初始化 ErisPulse...
[INFO] 适配器已加载: Yunhu
[INFO] 模块已加载: MyModule
[INFO] ErisPulse 初始化完成
```

## 常见问题

### 安装失败

1. 检查 Python 版本是否在支持范围内（支持 3.11 – 3.15；3.15t 自由线程 / 无 GIL 构建为实验性支持，不作正式承诺）
2. 尝试使用 `uv pip install ErisPulse` 替代 `pip install`
3. 如果提示权限错误，尝试 `pip install --user ErisPulse` 或使用虚拟环境
4. 如果在企业代理环境下遇到 SSL 证书错误，尝试 `pip install --trusted-host pypi.org --trusted-host files.pythonhosted.org ErisPulse`
5. 确保网络连接正常，pip 源可访问

### 配置错误

1. 检查 `config.toml` 语法是否正确（TOML 格式对缩进和引号敏感）
2. 确认所有必需的配置项都已填写
3. 查看终端日志获取详细错误信息
4. 使用 `epsdk init` 重新生成配置文件

### 模块安装失败

1. 确认模块名称拼写正确（大小写敏感）
2. 检查网络连接
3. 使用 `epsdk list-remote` 查看可用模块列表
4. 确认模块与你当前 SDK 版本兼容

### Windows PowerShell 执行策略

如果 PowerShell 提示"无法加载文件...因为在此系统上禁止运行脚本"：

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### Debian/Ubuntu 虚拟环境创建失败

如果安装脚本提示「虚拟环境创建失败」，且错误信息包含 `ensurepip is not available`，是因为 Debian/Ubuntu 默认未安装 `python3-venv`（系统 Python 的 `ensurepip` 被禁用）：

```bash
sudo apt install python3.13-venv   # 按实际 Python 版本安装对应包
# 或安装通用元包：
sudo apt install python3-venv
```

安装后重新运行安装脚本即可。新版安装脚本在检测到该问题时会主动询问并尝试自动安装对应系统包；也可以改用 uv（`uv venv` 不依赖 `ensurepip`）。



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



### 配置文件说明

# 配置文件说明

> [!NOTE]
> **L1 核心必读**——首页"阅读路径"中的五篇核心文档之一，模块开发必备。

> 这篇讲框架自身的配置文件 `config/config.toml`：每个配置节管什么、哪些支持热更新、如何用环境变量覆盖。第三方模块的配置项请参考模块自己的文档。

ErisPulse 使用 TOML 格式的配置文件 `config/config.toml` 来管理项目配置。

## 配置文件位置

配置文件位于项目根目录的 `config/` 文件夹中：

```
project/
├── config/
│   └── config.toml
├── main.py
```

### 多实例提示与锁文件

框架启动时会在项目根的运行状态目录 **`.erispulse/`** 下创建 `config.lock` 锁文件并持有到进程退出（用于检测多实例共享配置目录；2.10 及以前位于 `config/` 目录的 `.erispulse_config.lock` 会在升级后首次启动时自动清除）。如果日志出现「检测到配置文件可能正被另一个 ErisPulse 实例同时使用」的告警，说明有**两个以上的 ErisPulse 进程在写同一份配置**（典型场景：多个容器挂载了同一个宿主机 `config/` 目录）——并发写入会互相覆盖，请为每个实例使用独立的配置目录。

### 敏感配置不入库

配置文件含令牌（token / API key）等敏感信息：框架初始化与 `epsdk init` 会自动在 `config/` 目录生成 `.gitignore`（内容仅一行 `*`——**目录内全部文件不入版本库，忽略文件自身也在排除范围内**）；已存在的 `.gitignore` 不会被覆盖。`.erispulse/` 运行状态目录（实例锁、CLI 运行状态文件）同属机器本地状态，项目模板的 `.gitignore` 已默认忽略。

## 配置加载错误处理

框架在加载 `config.toml` 时会区分三种错误状态，并给出**可操作的诊断信息**，而不是静默回退到默认配置：

| 错误状态 | 触发条件 | 框架行为 |
|---------|---------|---------|
| 文件缺失 | `config.toml` 不存在 | 正常首次启动，静默使用空配置（不报警告） |
| TOML 语法错误 | 文件存在但格式非法（如少了引号、括号未闭合） | 输出**出错行号/列号与原因**，并**保留上次有效配置继续运行**（本次文件修改不生效） |
| 权限/其他错误 | 无读权限、IO 错误等 | 输出**明确原因**，并**保留上次有效配置继续运行** |

> **注意"上次有效配置"≠ 默认配置**：文件损坏时框架沿用**本次启动前最后一份解析成功的配置**（运行中热更新改坏文件则沿用旧值），而不是把所有配置项重置为出厂默认。故障处置时不要假设"配置已被重置"。

例如，当你不慎把配置写成了 `port = 8000`（少了引号的字符串）时，日志会输出类似：

```
[ERROR] [Config] 配置文件 config/config.toml 语法错误（第 3 行 第 1 列）: ...
[WARNING] [Config] 配置文件读取失败。继续使用上次有效配置运行，本次文件修改未生效——请修复后重新加载或重启
```

这样你可以在**默认 INFO 级别**下立刻定位问题，而不会困惑"为什么我改的配置没生效"。

> **运行中改坏配置文件？** 如果你在机器人运行期间手动编辑 `config.toml` 引入了语法错误，框架在下次写入（合并配置）时会输出「配置文件已损坏（语法错误，第 X 行），无法合并写入——请先修复配置文件后重启」，而不是令人困惑的「写入失败」。待写入的配置项会被保留，不会丢失。

## 注释保留与最小化落盘

config.toml 中的**注释与键顺序在框架写入后完整保留**：无论是代码 `setConfig()`、
CLI 配置向导保存还是适配器/模块首次生成配置模板，框架都只改动涉及的键，
你写的注释、整理的顺序不会被抹掉或重排（基于 tomlclass 无损 TOML 引擎，
未触碰的内容逐字节保真，文件原有的 CRLF/LF 行尾风格也不会被改变）。

框架对落盘内容保持克制：

- **框架默认配置不自动落盘**：`gc`、`scope`、`transcript` 等内置默认值仅驻内存，
  config.toml 只包含你显式设置的键，保持最小化。完整可配置项参考项目内的
  `config/config.full.example`，按需复制到 config.toml 修改即可（未配置项一律走内置默认值，行为不变）
- **`config.full.example` 自动维护**：无论是否执行过 `epsdk init`，只要启动框架
  （`epsdk run` / `main.py`），都会在 `config/config.full.example` 缺失时自动生成
  完整配置参考；文件首行为框架自维护标记，生成器内容更新（如新增配置项、新装
  组件）时启动会刷新一次，删除/改动首行即转为手动接管、框架不再覆盖
- **适配器/模块配置模板**：首次初始化时以带注释的模板落盘（字段描述即注释）；
  声明为 `example` 标志的字段不落盘，仅记录在 config.full.example 供参考
- **声明式注释回读**：配置文件里的注释本身就是文档——`ep doctor` 与配置校验
  失败提示会引用该字段在文件中的注释原文（即使你手动改过注释，提示跟随文件
  现状），报错时无需再翻文档查找字段含义

## 环境变量覆盖

框架支持用环境变量**覆盖** `ErisPulse.*` 配置项（适合 Docker / 容器化 / CI 部署，无需修改 `config.toml`）。

命名规则：把点分路径 `ErisPulse.<section>.<key>` 改为全大写、`.` 替换为 `_`，并加上 `ERISPULSE_` 前缀：

| 配置项 | 环境变量 | 示例值 |
|--------|---------|--------|
| `ErisPulse.server.port` | `ERISPULSE_SERVER_PORT` | `9000` |
| `ErisPulse.server.host` | `ERISPULSE_SERVER_HOST` | `0.0.0.0` |
| `ErisPulse.logger.level` | `ERISPULSE_LOGGER_LEVEL` | `DEBUG` |
| `ErisPulse.framework.strict_mode` | `ERISPULSE_FRAMEWORK_STRICT_MODE` | `2` |

行为说明：
- **优先级最高**：环境变量覆盖「配置文件」与「默认值」，按原值类型自动转换（`bool` / `int` / `float` / 逗号分隔的 `list` / 字符串）
- **不持久化**：覆盖只在运行期生效，不会写回 `config.toml`
- **支持热更新**：运行中修改环境变量后，配合配置监听的重载即可生效

```bash
# Docker 部署示例：不修改 config.toml，直接覆盖端口
ERISPULSE_SERVER_PORT=9000 docker compose up -d
```

> 注：`ErisPulse.server.port` 这类框架配置走 `get_server_config()` 等 API 读取，均受环境变量覆盖影响。

### 模块配置的环境变量绑定（2.9.0+）

模块自己的声明式配置（`ConfigClass`）支持字段级环境变量绑定——在 `field(metadata=...)` 中声明 `env`：

```python
@dataclass
class MyConfig(BaseConfig):
    api_key: str = field(default="", metadata={
        "description": "API 密钥",
        "env": "MYMODULE_API_KEY",   # 环境变量绑定
    })
    retries: int = field(default=3, metadata={"env": "MYMODULE_RETRIES"})
```

行为说明：

- **优先级**：环境变量 > `config.toml` > 声明默认值（配置文件热更新后同样保持此优先级）
- **类型转换**：环境变量值按字段注解自动转换——`str` 原样、`int` / `float` / `bool`（`true` / `1` / `yes` / `on`）自动转换、`list` / `dict` 走 JSON 解析；转换失败时忽略该覆盖（回退配置文件 / 默认值）并输出告警
- **声明一处、处处生效**：配置读取、热更新、校验使用同一管道；配置面板 Schema 会标注 `env` 名，`config.toml` 模板注释也会提示可用的环境变量（模板不写入环境变量的实际值，避免泄露）
- **完全兼容**：未声明 `env` 的字段行为不变；直接实例化 ConfigClass（不经框架配置管道）不受环境变量影响

```bash
# Docker 部署示例：不修改 config.toml，直接注入模块密钥
MYMODULE_API_KEY=sk-xxx docker compose up -d
```

> **配置类 vs 模型字段怎么选？** 配置类管"模块怎么运转"（行为参数、热更新），
> ORM 的 `Field()` 管"用户产生了什么数据"（数据库表、查询）。两者共享同一套
> 约束词表与校验器引擎；对照表见
> [数据模型层 · 两种声明何时用哪个](../developer-guide/orm.md#两种声明何时用哪个)。

## 配置热更新

从 2.7.0 起，框架对配置热更新做了**系统化支持**。外部修改 `config.toml` 后（后台 watcher 每 5 秒检测一次），或代码调用 `setConfig()` 后，各组件自动响应：

| 组件 | 支持热更新的配置 | 行为 |
|------|----------------|------|
| **日志 Logger** | `logger.level` / `log_files` / `log_dir`（含分段参数）/ `memory_limit` / `total_memory_limit` / `format` / `exclude_levels` | 自动重新应用（带变更检测） |
| **命令系统 CommandHandler** | `event.command.prefix` / `case_sensitive` / `allow_space_prefix` / `must_at_bot` / `ignore_other_mentions` | 下一条消息即生效 |
| **适配器并发** | `framework.handler_max_concurrency` | 失效缓存信号量，按新值重建 |
| **主动 GC** | `framework.proactive_gc_*` | 配置变更即时重启 GC 任务，支持运行时调整/禁用/重新启用 |
| **事件去重/跨账户** | `framework.event_dedupe` / `cross_account_policy` | 惰性缓存失效，下一次事件按新值重读 |
| **会话账户绑定** | `framework.session_accounts` | 每事件实时读取，变更即时生效 |
| **内存追踪** | `framework.memory_tracing` | 下一次主动 GC 轮生效（tracemalloc 无法安全热重置帧数） |
| **慢日志 / 存储调优 / 会话串行** | `framework.handler_slow_threshold` / `txn_begin_timeout` / `txn_commit_timeout` / `txn_slow_warn` / `sync_warn_cooldown` / `sync_in_async_bridge_wait` / `cross_receipt_window` / `serial_sessions` / `serial_scope` / `serial_max_hold` | 每次使用时实时读取，变更即时生效 |
| **主人系统 Master** | `master.users` | 每次 `is_master()` 检查实时读取，无需重启 |
| **模块/适配器配置** | 各自的配置项 | 触发 `on_config_update(old, new)` 回调 |

**需重启的配置**（无法安全热切换，变更时会输出告警"需重启进程后生效"）：

| 配置 | 原因 |
|------|------|
| `router.cors.*` / `router.security.*` | 中间件在服务启动时写入 FastAPI，运行时无法安全热切换 |
| `storage.use_global_db` | SQLite 文件句柄已在运行时打开，切换路径不安全 |
| `storage.sqlite.journal_mode` / `synchronous_mode` / `busy_timeout` | 经 PRAGMA 应用于连接建立时：之后新建的连接按新值，已打开的连接不随配置刷新 |

> **中途编辑保存出错？** 若编辑 `config.toml` 时出现瞬时语法错误，框架会**保留上次有效配置**并输出诊断日志，不会把空配置广播给各组件（避免 `on_config_update` 收到空值误回退默认）。

### 热更新链路内部拆解

「改了配置，各组件怎么知道的？」——背后是一条检测 → 重载 → 广播的链路：

```mermaid
flowchart TD
    A["外部编辑 config.toml"] --> B{"谁先发现？"}
    B -->|"后台 watcher 线程<br/>每 5 秒轮询 mtime"| C["_check_file_change 判定变更"]
    B -->|"代码读取配置时<br/>缓存超 60 秒"| C
    C --> D["_load_config 重新解析 TOML"]
    D --> E{"解析成功？"}
    E -->|"否（语法错误）"| F["保留上次有效配置<br/>不广播，打诊断日志"]
    E -->|"是"| G["lifecycle.emit config.updated<br/>携带 old_config / new_config"]
    G --> H["各组件监听者响应<br/>（logger / scope / 命令 / GC ...）"]
```

**两条检测路径**（取其一即可，均能兜底）：

| 路径 | 机制 | 触发时机 |
|------|------|---------|
| 后台 watcher | daemon 线程 `config-watcher` 每 **5 秒** `wait` 轮询文件 `mtime` | 外部改文件后最多 5 秒内 |
| 惰性检测 | 任何 `getConfig()` 读取时，若缓存超过 **60 秒**则先查文件 | 下次读配置时 |

> **框架不会误伤自己**：`setConfig()` 写盘时会记录「自身写入的 mtime」，watcher 对比时把它排除，只把**外部编辑**视为变更。

**两类配置变更事件：**

| 事件 | 触发者 | 数据 | 典型场景 |
|------|--------|------|---------|
| `config.set` | 代码 / Dashboard 调 `setConfig()` | `{key, old_value, new_value}` | 单键写入（模板生成、状态记录、运行时改配置） |
| `config.updated` | 外部编辑后 watcher/惰性检测捕获 | `{old_config, new_config, config_file}` | 手改 `config.toml` |

> `setConfig()` 默认**延迟 5 秒落盘**（合并多次写入），`immediate=True` 立即写。watcher 检测到外部修改后只更新内存缓存，**不会**把外部改动回写文件。

**自动响应方清单**（两类事件通常会都订阅，响应内容一致）：

| 组件 | 监听 | 响应 |
|------|------|------|
| Logger | `config.set` + `config.updated` | 级别/文件/目录分段/内存上限/格式/屏蔽等级重新应用（带变更检测，无变化不动） |
| Scope | `config.updated` | 作用域绑定缓存重建 |
| 命令系统 | `config.updated` | 前缀/大小写/空格前缀/点名归属（`must_at_bot`、`ignore_other_mentions`）解析参数刷新，下一条消息生效 |
| 适配器并发 | `config.set` + `config.updated` | `handler_max_concurrency` 失效重建信号量 |
| 主动 GC | `config.set` + `config.updated` | `proactive_gc_*` 即时重启 GC 后台任务 |
| 适配器 | 路由到 `on_config_update` | 各适配器 `on_config_update(old, new)` 回调 |
| 模块 | 路由到 `on_config_update` | 各模块 `on_config_update(old, new)` 回调 |
| 存储 | `config.updated` | `use_global_db` 变更**仅告警**（需重启） |
| 路由 | `config.updated` | `cors.*` / `security.*` 变更**仅告警**（需重启） |


## 配置读取与删除 API

### getAllConfig：全量配置快照

替代直接读取私有 `_cache`（外部读私有属性不受版本兼容保护）：

```python
config = sdk.config.getAllConfig()     # 深拷贝快照，原地修改不影响框架状态
config["ErisPulse"]["server"]["port"]
```

视图口径与 `getConfig` 一致：未落盘的 `setConfig` / `delete` 均已反映，
与延迟刷盘后的文件内容严格一致。

### delConfig：删除配置键

`setConfig(key, None)` 只是置空、键仍保留在文件中；`delConfig` 会把键从文件中**移除**：

```python
sdk.config.delConfig("ErisPulse.modules.status.OldModule")            # 延迟写入
sdk.config.delConfig("OneBot.deprecated_key", immediate=True)         # 立即落盘
```

- 支持点分路径；键不存在时返回 `False`
- 落盘走注释保留路径，文件其余内容与顺序不受影响
- 复用 `config.set` 事件广播（`new_value=None`）：适配器 / 模块的
  `on_config_update` 等现有监听方零改动即可感知删除

## 完整配置示例

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = ""
ssl_keyfile = ""

[ErisPulse.master]
# users 支持两种写法（二选一）：
#   全局主人（所有平台生效）：users = ["123456", "789012"]
#   按平台指定主人：users = { yunhu = ["123456"], telegram = ["789012"] }
users = {}

[ErisPulse.logger]
level = "INFO"
format = "rich"
log_files = []
log_dir = "logs"
log_rotation = "size"
log_max_size_mb = 10
log_backup_count = 5
log_rotation_when = "midnight"
memory_limit = 1000
exclude_levels = []

[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []

[ErisPulse.storage]
backend = "sqlite"
use_global_db = false

[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true

[ErisPulse.event.message]
ignore_self = true

[ErisPulse.i18n]
language = "auto"
```

## 服务器配置

```toml
[ErisPulse.server]
host = "0.0.0.0"
port = 8000
auto_start = true
ssl_certfile = "/path/to/cert.pem"
ssl_keyfile = "/path/to/key.pem"
# 容器 / 无文件挂载场景可内联 PEM 内容（优先级高于 certfile/keyfile 路径）
# ssl_cert = """-----BEGIN CERTIFICATE-----
# ...
# -----END CERTIFICATE-----"""
# ssl_key = """-----BEGIN PRIVATE KEY-----
# ...
# -----END PRIVATE KEY-----"""
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| host | string | 0.0.0.0 | 监听地址，0.0.0.0 表示所有接口 |
| port | integer | 8000 | 监听端口号 |
| auto_start | boolean | true | 是否在 `sdk.init()` 时自动启动路由服务器。设为 `false` 可跳过路由服务器启动（纯事件/无 WebUI 场景） |
| ssl_certfile | string | 空 | SSL 证书文件路径 |
| ssl_keyfile | string | 空 | SSL 私钥文件路径 |
| ssl_cert | string | 空 | **内联 PEM 证书内容**（非路径）。与 `ssl_key` 成对使用时优先于 `ssl_certfile`/`ssl_keyfile`；框架临时落盘构建 SSL 上下文后立即删除临时文件 |
| ssl_key | string | 空 | **内联 PEM 私钥内容**（非路径），语义同上 |

> **端口占用不是致命错误**：启动时若检测到 `port` 已被占用，框架会跳过路由服务器启动并告警，**适配器与模块照常运行**（仅 HTTP/WS/SSE 路由与 WebUI 不可用）。排查"机器人能跑但 WebUI 打不开"时先确认端口。

## 主人系统配置

主人系统用于识别「框架主人」账号（如 Bot 管理员）。`master.users` 支持三种写法：

```toml
[ErisPulse.master]
# 写法一：全局主人（所有平台生效，含之后新增的平台）
users = ["123456", "789012"]

# 写法二：仅按平台指定主人（dict）
# users = { yunhu = ["123456"], telegram = ["789012"] }

# 写法三：全局 + 平台专属共存——dict 中的 global 键为全局主人桶
# users = { global = ["123456"], yunhu = ["789012"] }
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| users | array / object | 空 | 主人账号列表。`list` 形式为全局主人（所有平台生效）；`dict` 形式按平台指定（键为平台名，`global` 键为全局主人桶），值为该平台的主人账号列表 |

> **关于新平台**：`list` 形式与 `dict` 中的 `global` 桶都是"定义一次、全平台生效"，
> 之后接入新平台无需再改配置；平台专属条目则只对同名（含前缀/通配宽容匹配）平台生效。
> `master.add(None, uid)` 持久化时写入 `global` 桶，已有平台条目不受影响。

代码中通过 `master.is_master(event)` 或 `master.is_master(platform, user_id)` 检查，每次调用实时读取配置（支持热更新，无需重启）：

```python
from ErisPulse.Core import master

if master.is_master(event):
    await event.reply("主人你好")
```

### 判定链与运行时增删

主人判定链为 **配置主人 → 运行时记录 → provider 链**：

```python
from ErisPulse.Core import master

master.is_master(event)                      # 从事件判定
master.is_master("yunhu", "123")             # 显式判定
master.add("yunhu", "123")                   # 运行时添加（默认持久化；persist=False 仅内存）
master.remove("yunhu", "123")                # 移除（默认持久化）
master.list()                                # 汇总：{"global": [...], "<platform>": [...]}
```

### 自定义身份源（provider）

除配置外，还可注册自定义身份源：`fn(platform, user_id) -> bool`，
内置身份源（配置 + 运行时记录）未命中时依次尝试，任一 provider 放行即认定为主人。
适合对接适配器管理员接口、数据库角色等外部身份体系。

注册入口 `master.provider` 支持装饰器 / 函数式两种写法，
注销统一走被注册函数上的 `fn.unregister()`：

```python
from ErisPulse.Core import master

# 写法一：装饰器（常驻身份源，推荐）
@master.provider
def admin_provider(platform, user_id):
    return user_id in {"999"}     # 自定义判定逻辑

master.is_master("yunhu", "999")   # True
admin_provider.unregister()        # 不再需要时注销

# 写法二：函数式（模块加载期注册 / 卸载期注销）
fn = master.provider(admin_provider)
fn.unregister()
```

> provider 异常会被捕获并跳过，不阻断身份判定链。
> 绑定实例方法无法挂载 `unregister`，需要注册/注销配对的场景请用**模块级函数**。

### 用户优先：主人生效范围由用户最终决定

命令的 `master=True` 只是**开发者默认**：用户可在
`ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false`
覆写收紧或放开（见[统一事件覆写配置](#统一事件覆写配置eventoverrides)，用户显式配置即生效）。

## 日志配置

```toml
[ErisPulse.logger]
level = "INFO"
log_files = []                # 显式日志文件列表（与 log_dir 互斥，优先级更高）
log_dir = "logs"                  # 日志目录（设置后自动分段轮转）
log_rotation = "size"         # 分段方式: "size" / "date" / "none"
log_max_size_mb = 10          # size 模式单文件上限（MB）
log_backup_count = 5          # 保留的历史日志文件数
log_rotation_when = "midnight"  # date 模式轮转周期: S/M/H/D/midnight
memory_limit = 1000             # 单模块内存日志条数上限（0 = 关闭内存日志副本）
total_memory_limit = 5000       # 全部模块内存日志总条数上限（0 = 不限）
exclude_levels = ["EVENT"]
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| level | string | INFO | 日志级别：TRACE, DEBUG, INFO, WARNING, ERROR, CRITICAL（TRACE 为最低级别，输出框架内部详细调试信息） |
| format | string | rich | 日志输出格式：`rich`（彩色，默认）、`plain`（纯文本无颜色，适合日志采集/管道重定向）、`json`（JSON 结构化，适合 ELK 等） |
| log_files | array | 空 | 日志输出文件列表（显式路径，不分段） |
| log_dir | string | "logs" | 日志输出目录（自动创建）。设置后写入目录内 `erispulse.log` 并按 `log_rotation` 自动分段；与 `log_files` 互斥，`log_files` 优先 |
| log_rotation | string | size | 分段方式：`size`（按大小）/ `date`（按时间）/ `none`（不分段） |
| log_max_size_mb | float | 10 | size 模式单文件大小上限（MB），超过后轮转为 `.1`/`.2` 备份 |
| log_backup_count | integer | 5 | 保留的历史日志文件数，超出的最旧备份自动删除 |
| log_rotation_when | string | midnight | date 模式轮转周期：`S`/`M`/`H`/`D`/`midnight`（默认每天零点） |
| memory_limit | integer | 1000 | 单模块内存中保存的日志条数；`0` 表示关闭内存日志副本（不再写入内存，已有记录保留） |
| total_memory_limit | integer | 5000 | 全部模块内存日志总条数上限；`0` 表示不限。超限时按轮转策略淘汰最旧记录（优先削减条数最多的模块队列），与单模块 `memory_limit` 独立生效 |
| exclude_levels | array | 空 | 屏蔽指定日志等级。被屏蔽等级的日志**完全丢弃**（不写内存、不推送给 Dashboard 等订阅器、不打印、不写文件）。支持热更新 |

也可在代码中动态切换：

```python
from ErisPulse.Core import logger

# 按大小分段：单文件 10MB，保留 5 份
logger.set_output_dir("logs", rotation="size", max_size_mb=10, backup_count=5)

# 按时间分段：每天零点轮转，保留 7 份
logger.set_output_dir("logs", rotation="date", backup_count=7)
```

> [!NOTE]
> `log_dir` 及分段相关配置需要 ErisPulse **2.8.0+**。

> **隐私保护**：消息收发内容以 **EVENT 等级**（数值 21）记录。设置 `exclude_levels = ["EVENT"]` 即可让后台（如 Dashboard 日志面板）无法看到各群/私聊的消息内容，同时不影响其它等级日志。

除配置文件（支持热更新）外，也可在运行时以代码切换同等能力——做
`/privacy on|off` 类管理命令时不必写配置：

```python
from ErisPulse import logger

logger.exclude_level("EVENT")        # 运行时屏蔽某等级（同 exclude_levels 配置语义）
logger.allow_level("EVENT")          # 恢复该等级
logger.list_excluded_levels()        # 查看当前被屏蔽的等级
logger.set_format("json")            # 输出切 JSON 行协议（与 format 配置键同效）
```

> [!NOTE]
> `exclude_levels` 本特性需要 ErisPulse **2.8.0+**。

## 框架配置

```toml
[ErisPulse.framework]
enable_lazy_loading = true
uninit_timeout = 30
strict_mode = 0

[ErisPulse.framework.strict_mode_exceptions]
modules = []
adapters = []
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enable_lazy_loading | boolean | true | 是否启用模块懒加载 |
| uninit_timeout | integer | 30 | 优雅关闭的总超时时间（秒），超过后强制终止。0 表示不设超时 |
| strict_mode | integer | 0 | 严格模式级别，见下方「严格模式」说明 |
| handler_max_concurrency | integer | 64 | 事件处理器最大并发 Task 数，设大提高吞吐但增加内存占用 |
| handler_queue_max_pending | integer | 4096 | 事件洪峰入队背压：单平台待处理 handler Task 数上限，超限时新事件的处理器 Task 直接丢弃并记 WARNING（丢弃计数可在 troubleshoot 排查中查看）；`0` 表示不限 |
| serial_sessions | boolean | false | 会话级串行队列开关：开启后同一会话键的消息事件按到达顺序执行（前一事件处理器全部结束或全部停在交互等待上，下一事件才开始）；交互等待自动让出执行权，不会死锁；热更新生效（下一事件读取） |
| serial_scope | string | "user" | 串行队列会话键口径：`user` = `platform:bot:send_type:target:user`（同用户会话内保序）；`session` = `platform:bot:send_type:target`（同群 / 同频道全部用户共用一个队列）；`send_type` 为标准发送目标类型（私聊 `user`、群 `group` 等），非法值按 `user` 处理；热更新生效 |
| serial_max_hold | number | 300 | 串行回合连续占用会话执行权的上限（秒）：处理器既未结束也未停在交互等待上超过该时长时强制放行同会话后续事件并告警（此后该事件不再保序）；`0` 表示不限；非数值 / 非有限值回落默认值并告警；热更新生效 |
| offline_bot_expiry | integer | 3600 | 离线 Bot 记录自动过期时间（秒），0 表示不过期 |
| plugins_dir | string / list | "plugins" | 本地插件文件夹（相对项目根目录）；新增/删除/修改插件文件会被热重载 watcher 自动发现 |
| watch_ignore_dirs | list | 内置清单 | 热重载文件监控忽略的目录名（`.venv`/`.git`/`__pycache__` 等）；非空列表**整体替换**内置清单，`[]` 表示不忽略任何目录 |
| watch_include_plugin_dirs | boolean | true | `epsdk run --reload` 是否把插件目录交给插件热重载 watcher 精确处理（单模块重载），并从全量监控中排除 |
| event_dedupe | boolean | true | 事件幂等去重：相同事件 id 的重复投递（连接层重推 / 网关重发）只分发一次 |
| cross_account_policy | string | "off" | 跨账户重复受理策略：同一物理消息经多个账户先后到达时的处理——`off` 不关联（事件照常逐一分发，默认）；`mark` 副本注入顶层 `multi_receipt` 字段（指向首个受理事件）后照常分发，模块读取该字段自行裁决；`drop` 副本在分发入口直接丢弃（框架层去重，模块无感）。mention 目标命中接收账户自身（`user_id` / `account_id`）的副本不参与关联（at 点名优待）；策略支持热更新，变更即时生效 |
| session_accounts | table | {} | 会话账户绑定：`{"平台名": {"会话ID": "账户bot_id"}}`，把会话精确绑定到唯一归属账户——绑定会话仅归属账户分发，其他账户副本丢弃（独立于 `cross_account_policy` 生效，配置即开启；at 点名优待保留）。会话 ID 推荐 `"group:123"` 前缀格式（隔离同数值的私聊会话），裸键 `"123"` 兼容写法匹配全部会话类型；实时读配置，热更新生效 |
| memory_tracing | boolean | false | 内存追踪（tracemalloc）：开启后 `/metrics` 与内存快照可输出 traced 内存与 top 分配点，增长门限不再误用 RSS；约 2 倍分配路径 CPU 开销——排障时开启，常态关闭；热更新，下一次主动 GC 轮生效 |
| handler_slow_threshold | number | 10 | 慢日志阈值（秒）：单个事件处理器 / 生命周期钩子执行超过该时长记 WARNING（`wait_reply` 等待时间不计入），不中断执行；热更新生效 |
| cross_receipt_window | number | 3 | 跨账户重复受理判定窗口（秒）：同平台 + 同会话 + 同发送者 + 同内容在窗口内再次到达（无论经哪个 `self_id`）视为同一物理消息的重复受理，供 `cross_account_policy` 关联 / 丢弃；热更新生效 |
| txn_begin_timeout | number | 30 | 存储事务开启兜底超时（秒）：超过该时长仍拿不到事务连接或写锁则释放已获取的连接并抛 `StorageOperationError`（内层为 SQLite `busy_timeout`）；热更新生效 |
| txn_commit_timeout | number | 30 | 存储事务提交 / 回滚兜底超时（秒）：连接半死（TCP 未断无读超时）时 commit 挂起的上限，超时转 `StorageOperationError` 并释放连接；热更新生效 |
| txn_slow_warn | number | 3 | 长事务持锁告警阈值（秒）：事务持锁超过该时长输出告警并附开启位置，仅观测不阻断；热更新生效 |
| sync_warn_cooldown | number | 60 | 「存储同步 API 在异步上下文调用」告警的汇总窗口（秒）：按调用点累计次数，每个窗口输出一条汇总（总次数与 Top 调用点）；`framework.strict.sync_in_async = true` 时不汇总，直接抛 `StrictModeError`；热更新生效 |
| sync_in_async_bridge_wait | number | 10 | 异步上下文调用同步存储 API 时的桥接等待上限（秒）：超过即取消桥接任务并返回 `None` / `False`（纯同步线程不受限）；`0` 表示不设限；热更新生效 |

会话账户绑定示例（推荐前缀键格式）：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"
```

### 已安装发行版热重载配置（auto_reload）

监控已加载模块 / 适配器的来源发行版文件，pip 升级或修改包文件后自动重载对应组件。初始化完成后也可随时调用 `await sdk.enable_hot_reload()`（显式传参覆盖配置；已在运行返回 `False`，先 `await sdk.disable_hot_reload()` 再启用可更换参数）。

```toml
[ErisPulse.framework.auto_reload]
enabled = false
interval = 2.0
allow = []
deny = []
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enabled | boolean | false | 初始化时自动启用热重载监控：`true` 时 `init` 按 `interval` / `allow` / `deny` 启用 |
| interval | number | 2.0 | 轮询间隔（秒），对本地插件面与发行版面同时生效：mtime / size 快扫，仅在命中时计算 sha256 确认 |
| allow | list | [] | 监控白名单：组件名或发行版名，支持 glob；为空表示除 `deny` 外的全部已加载组件 |
| deny | list | [] | 监控黑名单：优先于 `allow`，命中名单的组件 / 发行版不监控 |

- 仅监控经 entry-points 安装的组件（带发行版信息）；运行时注册的组件不在监控面，本地插件目录的变化由 `plugins_dir` 文件监控负责
- 重载失败不回滚签名快照——文件再次变化时自然重试，失败以 WARNING 留痕
- 轮询为本地文件扫描，不产生网络请求；本节在初始化时读取，修改后需重启生效

### 主动 GC 配置

SDK 初始化完成后启动主动 GC 后台任务，周期性执行 Python GC 与内部资源回收（离线 Bot 清理等）。全部参数均支持热更新，变更时即时重启任务。

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| proactive_gc_interval | number | 300 | 回收间隔（秒），支持小数。0 表示禁用主动 GC |
| proactive_gc_generation | integer | 0 | 常规轮次回收分代（0/1/2，钳制到 0..2）。注意 `gc.collect(2)` 等价于全量回收，默认 0 保持轻量；深度回收由 `proactive_gc_full_every` 周期性触发 |
| proactive_gc_full_every | integer | 20 | 每 N 轮做一次全量回收，0 表示禁用周期性全量。全量回收受 `proactive_gc_memory_growth_mb` 门限约束 |
| proactive_gc_memory_growth_mb | integer | 32 | 全量回收的内存增长门限（MB）：对比上次全量后的内存基线（优先 tracemalloc，其次 RSS），仅当增长达到此值才执行全量回收。0 表示不设门限 |
| proactive_gc_idle_only | boolean | false | 开启后，事件洪峰（存在未完成的 pending handler）时本轮跳过 Python GC，避免停顿与消息处理竞争；内部资源回收不受影响 |
| proactive_gc_gen0_min | integer | 500 | 常规轮次触发回收的 gen0 垃圾量下限：`gc.get_count()[0]` 低于此值直接跳过（空转轮次近乎零开销）。0 表示始终回收 |

> **2.7.1 变更**：默认 `proactive_gc_generation` 由 `2` 调整为 `0`，默认 `proactive_gc_full_every` 由 `0` 调整为 `20`。此前 `generation=2` 意味着每轮都做最重的全量回收；新默认在保持回收覆盖的同时显著降低空转开销。显式配置的旧值仍按字面语义生效。

### 严格模式

严格模式控制模块/适配器在加载阶段不合规或失败时的处理策略。现代模块/适配器都应继承对应的基类（`BaseModule`/`BaseAdapter`），未继承基类的组件会影响框架的上下文系统与兜底清理，可能导致资源泄露。

> **2.5.2 变更**：默认级别从 `1`（跳过）调整为 `0`（宽松），以减少新用户初次使用时遇到的加载问题。未继承基类的组件将以 WARNING 提示并尝试加载，而非直接拒绝。如需恢复旧行为，请显式设置 `strict_mode = 1`。

| 级别 | 名称 | 行为 |
|------|------|------|
| 0 | 宽松（默认） | 违规仅警告，未继承基类的组件仍会尝试加载（兼容旧组件） |
| 1 | 严格-跳过 | 拒绝未继承基类的组件并跳过，其余正常启动 |
| 2 | 严格-致命 | 收集所有违规后统一报告并中止整个启动 |

各级别下，「加载/注册/初始化阶段报错」这类组件自身崩溃始终会被跳过；区别在于：

- **0 → 1**：唯一行为变化是「未继承基类」从「仍加载」变为「跳过」。
- **1 → 2**：所有违规（未继承基类、加载失败、注册失败、初始化失败等）升级为致命，会在启动检查点收集后一次性输出违规清单并中止。

#### 豁免清单

如果某些组件确实暂时无法迁移（例如依赖的旧模块），可以将其加入豁免清单，被列名的组件即使不合规也会按宽松模式对待，继续加载：

```toml
[ErisPulse.framework.strict_mode_exceptions]
modules = ["SeTu", "SomeLegacyModule"]
adapters = ["OldAdapter"]
```

> 当某个组件被严格模式拒绝时，日志会明确提示如何恢复加载（加入豁免清单或调低级别）。

#### 与 CLI 的联动

`epsdk run` 的启动前自检（配置文件可解析性、组件必填配置完整性）默认跟随本配置：非 0 时检查失败即拒绝启动，0 时仅警告继续。也可以不改配置临时切换：`epsdk run --strict` 本次将自检与严格级别同时开启（级别只升不降，经 `ERISPULSE_FRAMEWORK_STRICT_MODE` 环境变量传导到运行进程），`--no-strict` 本次临时压到宽松并仅警告。

## 存储配置

存储引擎支持三种异步后端，**API 完全一致、配置一键切换**。SQLite 内置；MySQL / PostgreSQL 自 2.13 起由独立官方后端包提供，`ErisPulse[mysql]` / `ErisPulse[postgres]` extras 保留为兼容入口：

| 后端 | 驱动 | 安装 | 特点 |
|------|------|------|------|
| SQLite（默认） | aiosqlite | 开箱即用（内置） | 零配置、单文件、WAL 并发 |
| MySQL / MariaDB | aiomysql | `pip install ErisPulse-Storage-MySQL`（或 `pip install ErisPulse[mysql]`） | 已有 MySQL 基础设施、多实例共享 |
| PostgreSQL | asyncpg | `pip install ErisPulse-Storage-Postgres`（或 `pip install ErisPulse[postgres]`） | 事务能力强、高并发 |

```toml
[ErisPulse.storage]
backend = "sqlite"        # "sqlite"（默认）/ "mysql" / "postgres" / 已安装的外部存储后端
use_global_db = false     # 仅 SQLite：使用包内全局数据库 data/config.db

[ErisPulse.storage.sqlite]     # 仅 backend = "sqlite" 时生效
journal_mode = "WAL"           # 日志模式：WAL / DELETE / TRUNCATE / PERSIST / MEMORY / OFF
synchronous_mode = "NORMAL"    # 同步级别：NORMAL / FULL / EXTRA / OFF
busy_timeout = 5000            # 写锁等待上限（毫秒，PRAGMA busy_timeout）

[ErisPulse.storage.mysql]      # backend = "mysql" 时生效（需安装 ErisPulse-Storage-MySQL）
host = "127.0.0.1"
port = 3306
user = "erispulse"
password = ""
database = "erispulse"
charset = "utf8mb4"
pool_min = 1
pool_max = 10

[ErisPulse.storage.postgres]   # backend = "postgres" 时生效（需安装 ErisPulse-Storage-Postgres）
host = "127.0.0.1"
port = 5432
user = "erispulse"
password = ""
database = "erispulse"
pool_min = 1
pool_max = 10
```

各后端的配置项由后端自身声明，没写的项取默认值；连接参数的逐项说明见[存储后端](../advanced/storage-backends.md#连接参数)。

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| backend | string | sqlite | 存储后端注册名：内置 `sqlite`；`mysql` / `postgres` 安装对应独立包后可用；或已安装的外部存储后端。切换零代码改动；指向未安装后端时明确报错，不静默回落 sqlite |
| use_global_db | boolean | false | 仅 SQLite：是否使用包内全局数据库而非项目独立数据库 |
| storage.sqlite.journal_mode | string | WAL | 仅 SQLite：日志模式（不区分大小写），`WAL` 支持并发读写；其余取值与风险见[存储后端](../advanced/storage-backends.md#连接参数) |
| storage.sqlite.synchronous_mode | string | NORMAL | 仅 SQLite：同步级别（不区分大小写），`NORMAL` 兼顾速度与安全 |
| storage.sqlite.busy_timeout | int | 5000 | 仅 SQLite：写锁等待上限（毫秒，PRAGMA busy_timeout）；调大延长写锁排队耐心，改动需重启生效 |
| storage.mysql.* | table | 见上 | MySQL 连接参数（host / port / user / password / database / charset / pool_min / pool_max）；需安装 ErisPulse-Storage-MySQL |
| storage.postgres.* | table | 见上 | PostgreSQL 连接参数（host / port / user / password / database / pool_min / pool_max）；需安装 ErisPulse-Storage-Postgres |

也支持环境变量覆盖（Docker / 12-factor）：`ErisPulse.storage.postgres.host` → `ERISPULSE_STORAGE_POSTGRES_HOST`。

> [!TIP]
> - 连接参数变更后需重启框架生效；连接池创建瞬时失败会自动指数退避重试
> - 已用 mysql / postgres 的用户升级到 2.13 后需补装对应独立包（或经 extras 安装），配置取值不变
> - 切换后端前可用验证脚本自检：`python tests/devs/test_storage_backend_verify.py --backend mysql`
> - 事务 / 方言差异 / 自定义后端等完整说明见[存储后端](../advanced/storage-backends.md)

## 文件资源配置（file）

OneBot12 文件模型（`upload_file` / `get_file`）的框架默认后端（`sdk.file`，内置 local 后端）：

```toml
[ErisPulse.file]
enabled = true
dir = "config/files"
quota_mb = 512
max_file_mb = 64.0
ttl_hours = 168
cleanup_interval = 3600
inbound_pin = false
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enabled | boolean | true | 框架默认文件后端总开关（false 时文件动作回到适配器透传） |
| dir | string | config/files | 本地后端存储目录（内容寻址 sha256 去重；相对项目根目录） |
| quota_mb | int | 512 | 目录容量上限（MB，0 = 不限；超限按最久未访问淘汰） |
| max_file_mb | float | 64.0 | 单文件大小上限（MB，0 = 不限；超限拒绝存储，防大附件 / 大媒体瞬间打满配额） |
| ttl_hours | int | 168 | 文件过期时间（小时，自最后访问起算；0 = 永不过期，惰性清理） |
| cleanup_interval | float | 3600.0 | 后台周期清理间隔（秒，0 = 关闭周期清理；惰性清理仍按文件操作触发） |
| inbound_pin | boolean | false | 入站媒体到达预取（事件构造时后台解析全部媒体段并存入框架文件后端、签发 `ep:` file_id；默认关闭，关闭时在 `event.get_files()` / `event.get_file()` 消费时按需解析） |

> - 框架签发的 `file_id` 形如 `ep:<sha256>`（同内容同 id）；`ep:` 前缀的 id 由框架解析，平台原生 id 由产生它的适配器解析
> - 文件动作先透传适配器；适配器返回 `10002` 时框架兜底，原生实现返回成功则照旧透传（无需能力声明标记）
> - 各项取值在每次文件操作时读取，热更新即时生效；`dir` 变更后已有文件不随配置迁移
> - 动作契约与返回码见 [API 动作标准 §3.5](../standards/api-action-spec.md)

## Web 服务与路由配置

Web 服务器与路由（`[ErisPulse.server]` / `[ErisPulse.router]`）的完整配置项——host / port / auto_start / ssl、CORS 与安全头（`router.cors.*` / `router.security.*`，变更需重启）、接口限流（`router.rate_limit.*`，`rate_limit_trust_proxy` 决定限流以代理头还是对端地址为限流键，反代部署时务必核对）——见[路由系统](../advanced/router.md)与[部署指南](deployment.md)。

## 交互会话配置

交互等待 / 会话互斥租约的参数（`[ErisPulse.interaction]`，含 `checkpoint_ttl` 对话检查点过期时长）见 [Conversation 多轮对话](../advanced/conversation.md)与[交互会话系统](../advanced/interaction.md)。

## 事件配置

### 命令配置

```toml
[ErisPulse.event.command]
prefix = "/"
case_sensitive = true
allow_space_prefix = false
must_at_bot = false
ignore_other_mentions = true
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| prefix | string | / | 命令前缀 |
| case_sensitive | boolean | true | 是否区分大小写（`/Help` 与 `/help` 是否为不同命令） |
| allow_space_prefix | boolean | false | 是否允许空格作为前缀 |
| must_at_bot | boolean | false | 是否必须@机器人才能触发命令（私聊不受限制） |
| ignore_other_mentions | boolean | true | 消息以 @ 其它账户开头时不匹配命令，只看消息开头的 @（首个文本段之前的 mention 段）：`@实例B /help` 不触发本实例，而 `/ban @某人` 这类把 @ 当命令参数的消息不受影响。判定本账户取 `self.user_id` 与 `self.account_id` 两个身份；点名集合只含带 `user_id` 的 mention 段（`@全体成员` 等广播式 @ 不计入），未点名、点名本账户的消息照常匹配；事件未携带 `self` 字段（适配器未产出）时不做此判定，保持放行；私聊不受限制 |

### 消息配置

```toml
[ErisPulse.event.message]
ignore_self = true
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| ignore_self | boolean | true | 是否忽略机器人自己的消息 |

> 事件去重共三层，各管一类重复：`event_dedupe`（framework，相同事件 id 的重复投递）→ `ignore_self`（本节，机器人自身消息）→ `cross_account_policy`（framework，多账户同群的内容级副本）。分层职责详见[适配器核心概念](../developer-guide/adapters/core-concepts.md)。

## 会话收件箱配置（transcript）

```toml
[ErisPulse.transcript]
enabled = true
max_per_session = 50
ttl_hours = 168.0
self_echo = "bot"
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enabled | boolean | true | 是否自动记录入站/出站消息（关闭后停止写入，历史仍可查询） |
| max_per_session | int | 50 | 单会话保留条数（0 = 关闭该会话裁剪） |
| ttl_hours | float | 168.0 | 全局保留时长（小时，0 = 永不清理） |
| self_echo | string | bot | 入站 bot 回声（`self.user_id == user_id`，如 OneBot `report-self-message`）处理：`bot` = 记为 bot 并标记 `meta.self_echo`；`skip` = 不记录；`user` = 记为 user（旧行为） |

> 保留策略的风险与审计见 [会话收件箱](../advanced/transcript.md)；归因字段（`sender` / `meta`）与出站归属（`meta.module`）同见该文档。

## 事件台账配置（records）

```toml
[ErisPulse.records]
enabled = true
api = true
connection = true
events = true
meta_events = false
max_rows = 5000
ttl_hours = 72.0
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| enabled | boolean | true | 事件台账总开关（关闭后 API / 连接 / 入站事件均不落库） |
| api | boolean | true | 适配器 API 调用记录（动作 / 状态 / 耗时 / 脱敏参数摘要） |
| connection | boolean | true | 连接状态记录（适配器与 Bot 上下线、WebSocket 连接断开） |
| events | boolean | true | 入站非消息事件记录（notice / request 等；消息正文在收件箱） |
| meta_events | boolean | false | meta 心跳类事件归档（量级大，默认关） |
| max_rows | int | 5000 | 全表保留行数上限（保留最新；0 = 不按条数裁剪） |
| ttl_hours | float | 72.0 | 全局过期时长（小时，0 = 永不过期） |

> 表结构、脱敏契约与面板时间线对接见 [事件台账](../advanced/records.md)。

## 国际化配置

```toml
[ErisPulse.i18n]
language = "auto"
```

| 配置项 | 类型 | 默认值 | 说明 |
|---------|------|---------|------|
| language | string | auto | 框架内置文本的显示语言。设为 `auto` 自动检测系统语言，也可设为具体代码：`zh-CN`、`zh-TW`、`en`、`ja`、`ru` |

## 模块配置

每个模块可以在配置文件中定义自己的配置：

```toml
[MyModule]
api_url = "https://api.example.com"
timeout = 30
enabled = true
```

在模块中读取和写入配置：

```python
from ErisPulse import sdk

# 读取配置
config = sdk.config.getConfig("MyModule", {})
api_url = config.get("api_url", "https://default.api.com")

# 运行时写入配置（延迟保存）
sdk.config.setConfig("MyModule.timeout", 60)

# 立即保存到文件
sdk.config.setConfig("MyModule.timeout", 60, immediate=True)
```

> `setConfig` 默认采用延迟写入（约每 5 秒批量保存到文件），设置 `immediate=True` 可立即持久化。配置变更会触发 `config.set` 生命周期事件。

## 作用域配置（scope）

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

作用域声明"**什么范围内生效**"——某平台 / Bot / 会话里哪些模块可用（① 模块维度）、
某用户 / 群 / Bot / 适配器的事件收不收（② 身份维度）、
模块能发起哪些出站调用（③ 出站维度）：

```toml
[ErisPulse.scope]
default_allow = true        # 全局兜底（false = 隐式拒绝严格模式；不影响出站维度）
cache_size = 1024           # LRU 缓存大小

# ① 模块维度（优先级：会话 > Bot > 平台；条目支持精确 / glob / re: 正则）
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]
blocked = ["re:^Danger"]

# 子级绑定写 merge = true 时与低优先级逐条目并集（默认整体覆盖）
[ErisPulse.scope.bots.onebot11."123456"]
modules = ["Music"]
merge = true

# ② 身份维度（优先级：用户 > 会话 > Bot > 适配器；每级只写 allow 或 deny 之一）
[ErisPulse.scope.identity.adapters.onebot11]
deny = true                 # 该平台所有事件在入口丢弃
[ErisPulse.scope.identity.users.onebot11]
allow = ["u_admin"]         # 用户键支持 glob / re: 正则
deny = ["u_bad", "spam_*"]

# ③ 出站维度（默认全允许；规则为内联表，条目支持精确 / glob / re: 正则）
[ErisPulse.scope.actions.MyModule]
send = { deny = true }                    # 全禁发送
api = { allow = ["get_*"] }               # 仅允许查询类标准 API
request = { deny = true }                 # 禁止处理请求
```

| 配置项 | 类型 | 说明 |
|---------|------|------|
| `scope.default_allow` | boolean | 全局兜底：模块/身份未命中规则的放行/拒绝（`true`） |
| `scope.cache_size` | integer | LRU 缓存大小（默认 1024） |
| `scope.platforms / bots / sessions` | table | ① 模块三级绑定：`{modules=[...], blocked=[...], merge=bool?}` |
| `scope.identity.adapters / bots / sessions / users` | table | ② 身份四级绑定：`{allow=true}` / `{deny=true}` |
| `scope.actions.<module>.<动作>` | table | ③ 出站规则：`{allow=[...], deny=true|[...]}`（动作取 send / api / request） |

> 详解与运行时 API（维度化 `sdk.scope.set_module()` / `set_identity()` /
> `set_action()`，判定 `is_allowed()` / `is_identity_allowed()` / `is_action_allowed()`，
> 以及字典式兜底 `get()` / `set()` / `delete()`）详见[作用域（scope）](../advanced/scope.md)。

## 统一事件覆写配置（event.overrides）

统一覆写系统：按**事件类型**覆写任意模块处理器的行为，不改模块代码。
OneBot12 标准类型（meta / message / notice / request）与扩展类型（command）
各自拥有专属的可覆写参数：

```toml
[ErisPulse.event.overrides]

# message：文本触发条件（与代码内条件 AND）
[ErisPulse.event.overrides.message.ChatModule]
pattern = "闲聊*"

# notice / request / meta：detail_type 白名单（条目支持精确 / glob / re: 正则）
[ErisPulse.event.overrides.notice.MyModule]
detail_types = ["group_increase"]

# command（扩展类型）：实现参数覆写（用户优先；禁用统一走 acl deny）
[ErisPulse.event.overrides.command.MyModule.restart]
master = true               # 覆写为仅框架主人（false 则放开开发者的主人限制）
hidden = true               # 帮助列表中隐藏
aliases = ["rs"]            # 生效别名

# acl（command 专属）：命令用户黑白名单（命令名与用户标识条目均支持精确 / glob / re: 正则）
[ErisPulse.event.overrides.acl."roll*"]
allow = ["onebot11:u_vip*"]  # 用户标识 "platform:user_id"，glob 如 onebot11:u_vip*
deny = ["onebot11:u_bad"]

# ACL 兜底：未配置 ACL 的命令放行（true）/ 严格拒绝（false）
acl_default_allow = true
```

| 配置项 | 类型 | 说明 |
|---------|------|------|
| `event.overrides.message.<module>` | table | 文本条件：`{pattern="...", regex="..."}` |
| `event.overrides.notice / request.<module>` | table | `{detail_types=[...], pattern, regex}` |
| `event.overrides.meta.<module>` | table | `{detail_types=[...]}` |
| `event.overrides.command.<module>` | table | 模块级参数覆写（`hidden = true` 等标量） |
| `event.overrides.command.<module>.<command>` | table | 命令级覆写（命令级优先） |
| `event.overrides.acl.<命令名>` | table | 用户黑白名单：`{allow=[...], deny=[...]}`（用户标识条目支持精确 / glob / `re:` 正则） |
| `event.overrides.acl_default_allow` | boolean | ACL 兜底：未配置 ACL 的命令放行（`true`）/ 严格拒绝（`false`） |

> 运行时 API（`from ErisPulse.Core.Event import overrides` 后按类型子命名空间调用
> `overrides.message.set()` / `overrides.command.set()` / `overrides.acl.set()` 等，
> 或经 `sdk.Event.overrides` 访问）
> 见 [事件处理入门 · 事件覆写](../getting-started/event-handling.md#事件覆写不改模块代码覆写任意事件类型的行为)。



### 部署指南

# 部署指南

> [!TIP]
> **什么时候需要读这篇**：机器人要长期挂着跑时——Docker 部署、systemd / Supervisor 进程守护、反向代理与 SSL、备份与升级都在这里。本地开发调试阶段不需要则跳过。

机器人开发完只是开始。这篇覆盖把它稳定挂在服务器上所需的三种部署方式（Docker / systemd / Supervisor），以及反向代理、安全加固与备份。

## Docker 部署（推荐）

ErisPulse 提供官方 Docker 镜像，内置 ErisPulse 框架和 Dashboard 管理面板，支持 `linux/amd64` 和 `linux/arm64` 架构。

### 快速启动

```bash
# 拉取镜像
docker pull erispulse/erispulse:latest

# 下载 docker-compose.yml
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# 设置 Dashboard 登录令牌并启动
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

启动后访问 `http://localhost:8000/Dashboard`，使用设置的令牌作为密码登录。

### 国内镜像加速

如果 Docker Hub 无法访问，可以使用 GitHub Container Registry 拉取镜像：

```bash
docker pull ghcr.io/erispulse/erispulse:latest
```

使用 ghcr.io 镜像时，需要修改 `docker-compose.yml` 中的 image：

```yaml
services:
  erispulse:
    image: ghcr.io/erispulse/erispulse:latest
```

### docker-compose.yml

```yaml
services:
  erispulse:
    image: erispulse/erispulse:${ERISPULSE_TAG:-latest}
    container_name: ${CONTAINER_NAME:-erispulse}
    ports:
      - "${ERISPULSE_PORT:-8000}:8000"
    volumes:
      - ./config:/app/config
      # 持久化 Python 包目录
      - ./config/.packages:/usr/local/lib/python3.13/site-packages
    environment:
      - TZ=${TZ:-Asia/Shanghai}
      - LANG=${LANG:-en_US.UTF-8}
      - ERISPULSE_LANG=${ERISPULSE_LANG:-}
      - ERISPULSE_DASHBOARD_TOKEN=${ERISPULSE_DASHBOARD_TOKEN:-}
    init: true
    # 优雅停机由框架内信号处理完成（SIGTERM），此处仅控制宽限时长
    stop_grace_period: 30s
    restart: on-failure:5
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/ping')"]
      interval: 30s
      timeout: 5s
      start_period: 20s
      retries: 3
```

> 以上与仓库根 [docker-compose.yml](https://github.com/ErisPulse/ErisPulse/blob/main/docker-compose.yml) 保持一致（仓库版本头部另有镜像加速与环境变量说明注释），推荐直接下载使用。

### 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `ERISPULSE_PORT` | `8000` | Dashboard 端口映射 |
| `ERISPULSE_TAG` | `latest` | 镜像 tag（如需锁定版本可设为具体版本号） |
| `CONTAINER_NAME` | `erispulse` | 容器名（多实例部署时区分实例） |
| `ERISPULSE_DASHBOARD_TOKEN` | 自动生成 | Dashboard 登录令牌（强烈建议设置） |
| `TZ` | `Asia/Shanghai` | 时区 |
| `LANG` | `en_US.UTF-8` | 系统语言，自动检测启动界面语言 |
| `ERISPULSE_LANG` | 空 | 强制启动界面语言：`zh` / `zh_TW` / `en` / `ja` / `ru`（覆盖 `LANG`） |

### 数据持久化

`./config` 目录挂载了配置文件和数据库，包含：

- `config/config.toml` — 配置文件
- `config/config.db` — SQLite 存储数据库
- `config/.packages` — Python site-packages 持久化卷，保存框架、适配器和已安装模块（首次启动时由入口点从镜像内置备份自动初始化，之后的模块安装与框架热更新均写入此目录）

> **框架升级（含 pre/rc）与镜像自愈**：入口点会在每次容器启动时做核心包完整性自检，
> 损坏时按"用户已安装版本优先"原则修复——持久卷内显式安装/升级的版本
> （如 Dashboard 安装的 pre 版本）会从 PyPI **重装同版本**，绝不静默回退到
> 镜像内置版本。因此 Dashboard 升级框架后，任意次容器重启都应保持目标版本。

## Dashboard 管理面板

ErisPulse Docker 镜像内置 Dashboard 模块，提供 Web 可视化管理界面。

### 功能概览

| 功能 | 说明 |
|------|------|
| 仪表盘 | 系统概览、CPU/内存监控、运行时长、事件统计 |
| 机器人管理 | 查看各平台机器人在线状态和信息 |
| 事件查看 | 实时事件流，支持按类型和平台过滤 |
| 日志查看 | 按模块和级别过滤的日志查看器 |
| 模块管理 | 查看、加载、卸载已安装的模块和适配器 |
| 模块商店 | 浏览远程可用包并一键安装 |
| 配置编辑 | 在线编辑 `config.toml` |
| 存储管理 | 浏览和编辑 Key-Value 存储数据 |
| 备份 | 导出/导入配置和存储数据 |
| 审计日志 | 记录所有管理操作 |

### 通过 Dashboard 安装模块

Dashboard 集成了模块商店功能，你可以：

1. **从商店安装**：浏览远程模块列表，选择需要的模块一键安装
2. **上传本地包**：直接上传 `.whl` 或 `.zip` 文件进行安装，方便测试个人开发的模块

> **模块开发者的快速测试流程**：使用 Docker 部署后，在 Dashboard 中通过「上传本地包」功能直接上传你构建的 `.whl` 文件进行测试，无需手动操作容器。

## 进程监督与硬重启

ErisPulse 的硬重启（`sdk.hard_restart()`）依赖**外部监督者**在进程退出码为 42 时重新拉起进程——SDK 自己不拉起新进程。生产环境务必配置监督者，否则硬重启后进程不会自动恢复：

- Docker：官方 compose 使用 `restart: on-failure:5`——非零退出码即重启（覆盖硬重启的退出码 42），连续 5 次上限防死循环；需要不限次数可自行改为 `unless-stopped`
- systemd：`Restart=on-failure` + `RestartForceExitStatus=42`
- PM2 / supervisord：将 42 加入可重启退出码
- 纯 Python 自定义监督者：循环 `Popen` + 检测 `returncode == 42`

各监督者的完整配置示例与退出码 42 契约说明见 [启动流程 → 监督者指南](../advanced/startup.md#监督者指南)。

### 容器内重启（PID 1 实例）

> 本节特性需要 ErisPulse **2.12+**。

框架作为容器主进程（PID 1）运行时，`epsdk restart` **不会**终止进程重拉——终止 PID 1 即容器退出。此时改为向框架进程发送 `SIGUSR1`，框架在进程内完成组件级软重启（`sdk.restart()`）：`ep i <包>` 新装的适配器与升级的模块代码即刻热重载生效。

- 需要整进程重启（框架自身更新、结构性配置变更）时，重启容器：`docker restart <容器>`
- `epsdk stop` 对 PID 1 实例仍是终止语义——容器随之停止（配合 `restart` 策略决定是否自动拉起）

## 健康检查

SDK 内置健康检查端点：

```bash
# 健康检查
curl http://localhost:8000/health
```

官方 docker-compose.yml 已内置以下健康检查；自写 compose 文件时可参考：

```yaml
services:
  erispulse:
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/ping')"]
      interval: 30s
      timeout: 5s
      start_period: 20s
      retries: 3
```

## 反向代理

如果需要通过 Nginx 等反向代理暴露 Dashboard：

```nginx
server {
    listen 80;
    server_name bot.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }

    # WebSocket 支持（Dashboard 实时事件流需要）
    location /Dashboard/ws {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

SSL 可使用 Let's Encrypt：

```bash
sudo certbot --nginx -d bot.example.com
```

## 手动部署（pip）

如果不使用 Docker，也可以手动部署。

### 生产环境配置

```toml
# config/config.toml

[ErisPulse.server]
host = "0.0.0.0"
port = 8000

[ErisPulse.logger]
level = "INFO"
log_files = ["app.log"]
memory_limit = 5000

[ErisPulse.framework]
enable_lazy_loading = true
```

### systemd (Linux)

创建 `/etc/systemd/system/erispulse-bot.service`：

```ini
[Unit]
Description=ErisPulse Bot
After=network.target

[Service]
Type=simple
User=bot
WorkingDirectory=/opt/erispulse-bot
ExecStart=/opt/erispulse-bot/venv/bin/epsdk run main.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

管理：

```bash
sudo systemctl daemon-reload
sudo systemctl start erispulse-bot
sudo systemctl enable erispulse-bot
sudo journalctl -u erispulse-bot -f
```

### Supervisor

创建 `/etc/supervisor/conf.d/erispulse-bot.conf`：

```ini
[program:erispulse-bot]
command=/opt/erispulse-bot/venv/bin/python -m ErisPulse run main.py
directory=/opt/erispulse-bot
user=bot
autostart=true
autorestart=true
stderr_logfile=/var/log/erispulse-bot/err.log
stdout_logfile=/var/log/erispulse-bot/out.log
```

### uv tool 分离部署（CLI 与项目环境隔离）

`uv tool install` 将 `epsdk` 安装为**独立的工具环境**，CLI 自身与项目依赖彻底隔离：升级 CLI 不会触碰项目 `.venv`，项目依赖变动也不会影响 CLI。

```bash
# 1. 全局安装 CLI（自动暴露 epsdk / ep 命令）
uv tool install ErisPulse

# 2. 项目内只放机器人依赖（.venv 由 uv 管理）
cd /opt/erispulse-bot
uv add erispulse ErisPulse-Adapter-Yunhu   # 按需追加适配器

# 3. 用 CLI 运行（自动探测并使用项目 .venv 中的解释器）
epsdk run main.py
```

行为要点：

- `epsdk run` 的目标解释器解析顺序：`ERISPULSE_PYTHON` 环境变量 → 项目 `.venv` → 当前解释器；工具环境本身只承载 CLI，组件（适配器/模块）应装进项目 `.venv`
- `epsdk install` / `uninstall` / `upgrade` / `list` 同样作用于项目 `.venv`，不会污染工具环境
- 升级 CLI：`uv tool upgrade ErisPulse`（或直接 `epsdk self-update`，uv tool 环境下自动改走 `uv tool upgrade`）；升级项目依赖：在项目目录执行 `uv sync` / `uv add`，两者互不影响
- 服务器场景下工具环境由 uv 统一管理（`uv tool list` 查看、`uv tool upgrade --all` 批量升级），无需手工维护全局 pip 包
- 若在无项目的目录用 `uv run epsdk ...` 执行，会落入**一次性隔离环境**（安装的组件不持久化）；服务器上请始终用 `epsdk` 直接调用，或先 `cd` 进项目目录

## 安全建议

1. **设置 Dashboard 令牌**：使用强随机令牌，不要使用默认值
2. **不要暴露端口到公网**：除非使用反向代理 + SSL，否则将 Dashboard 端口限制在内网
3. **保护数据目录**：`config/` 目录包含配置和数据库，设置适当的文件权限
4. **定期更新**：使用 `epsdk self-update` 或拉取最新 Docker 镜像
5. **不要以 root 运行**：手动部署时创建专用用户
6. **使用 Docker 重启策略**：官方 compose 的 `restart: on-failure:5` 已确保异常退出（含硬重启退出码 42）后自动重启
7. **关闭 API 文档端点**：`/docs`、`/redoc`、`/openapi.json` 默认开启且无鉴权，公网部署时调用 `router.disable_docs()` 关闭
8. **Webhook 验签**：脚手架生成的 `verify_request` 默认放行，接入公网回调前必须实现签名/令牌校验
9. **安全模型边界**：主人/作用域体系约束的是平台侧用户；已加载模块视为可信代码（scope 未配置默认允许、模块可注册 provider），不要加载来路不明的模块

## 多实例部署

运行多个机器人实例时：

1. 每个实例使用独立的项目目录和 `docker-compose.yml`
2. 使用不同的端口号：`ERISPULSE_PORT=8001`
3. 使用不同的容器名：`container_name: erispulse-bot2`

> **存储后端注意**：实例间互不共享状态（会话收件箱 / 对话检查点 / 命令冷却均为实例内存态）。
> 默认 SQLite 为单文件后端，**不可**被多实例同时打开；实例各自的 `config/` 目录必须独立，
> 切换 mysql / postgres 也只是各自独立库——当前版本不支持多实例协作（共享会话/负载分担），
> 同群多实例会各自独立响应，需在平台侧或业务侧自行去重。

## 更新与维护

### Docker 方式

```bash
# 拉取最新镜像
docker compose pull

# 重启使用新镜像
docker compose up -d
```

### pip 方式

```bash
epsdk self-update
epsdk upgrade
```

### uv tool 方式

```bash
# 升级 CLI 工具环境
uv tool upgrade ErisPulse

# 升级项目依赖（项目目录内执行）
uv sync
```

### 运行时热重载服务器配置

修改监听地址 / 端口 / SSL 证书后无需重启进程，在任意协程中调用 `router.reload()`：

```python
await sdk.router.reload(port=9000)                                # 换端口
await sdk.router.reload(ssl_cert=new_pem, ssl_key=new_key)        # 热更换证书（证书续期场景）
await sdk.router.reload(host="0.0.0.0", port=9000)                # 缺省参数沿用当前配置
```

- 复用同一 FastAPI 应用，模块注册的 HTTP / WebSocket / SSE 路由全部保留
- 先验证新配置（证书可构建、端口可用）再切换；失败时以旧配置恢复服务并返回 `False`，
  保证返回 `False` = 旧服务保持可用
- 服务器未运行时返回 `False`（首次启动请使用 `sdk.router.start()`）

### 备份

定期备份 `config/` 目录：

```bash
# Docker 部署
tar czf erispulse-backup-$(date +%Y%m%d).tar.gz config/

# 或在 Dashboard 中使用「备份」功能导出
```



=====
开发者指南
=====


### 开发者指南总览

# 开发者指南

> [!TIP]
> **什么时候需要读这篇**：准备为 ErisPulse 开发扩展——给机器人加功能（模块）、接入新平台（适配器）、接新存储后端（驱动）或给 `epsdk` 加子命令（CLI 扩展）——时。只想使用机器人则跳过，直接看[快速开始](../quick-start.md)。

从这里找到你的开发路径：**模块开发**让你用命令、消息处理器扩展机器人功能；**适配器开发**让机器人连上新的消息平台；**驱动开发**让 `sdk.storage` 说你的数据库；**CLI 扩展开发**让 `epsdk` 长出你的子命令。四条路径都覆盖从创建项目到测试、发布的完整流程。

## 内容列表

### 模块开发

1. [模块开发入门](modules/getting-started.md) - 创建第一个模块
2. [模块核心概念](modules/core-concepts.md) - 模块的核心概念和架构
3. [Event 包装类详解](modules/event-wrapper.md) - Event 对象的完整说明
4. [模块最佳实践](modules/best-practices.md) - 开发高质量模块的建议
5. [数据模型层（ORM）](orm.md) - 模块开发进阶：声明式模型、自动建表与增删改查

### 适配器开发

1. [适配器开发入门](adapters/getting-started.md) - 创建第一个适配器
2. [适配器核心概念](adapters/core-concepts.md) - 适配器的核心概念（含 start() 两种写法与 PollingAdapter / WebhookAdapter 连接模式基类）
3. [SendDSL 详解](adapters/send-dsl.md) - Send 消息发送 DSL 的完整说明
4. [事件转换器](adapters/converter.md) - 实现事件转换器
5. [适配器最佳实践](adapters/best-practices.md) - 开发高质量适配器的建议

### 存储驱动开发

1. [存储驱动开发入门](drivers/getting-started.md) - 从模板到装包即注册、改配置即启用
2. [驱动核心概念](drivers/core-concepts.md) - 注册与发现、四件套声明契约、方言与执行漏斗
3. [驱动最佳实践](drivers/best-practices.md) - 离线测试、真机验证、依赖区间与发布

### CLI 扩展开发

1. [CLI 扩展开发入门](cli/getting-started.md) - 从模板到 `epsdk <你的命令>`
2. [CLI 扩展核心概念](cli/core-concepts.md) - Command 契约、category 分组、入口点发现、软依赖与 i18n
3. [CLI 扩展最佳实践](cli/best-practices.md) - 命令兼容、离线测试与发布

### 测试与排查

1. [模块测试（ErisPulse-Testing）](testing.md) - TestBot、事件工厂与断言面

### 通用规范

1. [配置与 UI 元数据](configuration.md) - 声明式配置：widget / 条件显隐 / 值形态 / 兼容性契约（适配器与模块通用）

### 发布指南

- [发布与模块商店指南](publishing.md) - 将你的作品发布到 PyPI 和 ErisPulse 模块商店

## 开发准备

在开始开发之前，请确保你：

1. 阅读了[基础概念](../getting-started/basic-concepts.md)
2. 熟悉了[事件处理](../getting-started/event-handling.md)
3. 安装了开发环境（Python >= 3.11）
4. 安装了 ErisPulse SDK

## 开发类型选择

根据你的需求选择合适的开发类型：

| 开发类型 | 适用场景 | 入门指南 |
|---------|---------|---------|
| **模块开发** | 扩展机器人功能、实现业务逻辑、提供命令和消息处理 | [模块开发入门](modules/getting-started.md) |
| **适配器开发** | 连接新的消息平台、实现跨平台通信、提供平台特定功能 | [适配器开发入门](adapters/getting-started.md) |
| **存储驱动开发** | 接新的存储后端，让 `sdk.storage` 说你的数据库、业务代码零改动 | [存储驱动开发入门](drivers/getting-started.md) |
| **CLI 扩展开发** | 给 `epsdk` 加子命令：项目运维、脚手架、诊断、发布工具 | [CLI 扩展开发入门](cli/getting-started.md) |

> 扩展机器人功能（命令、消息处理）选**模块开发**；接新消息平台选**适配器开发**；换数据存哪选**存储驱动开发**；给命令行加能力选**CLI 扩展开发**。驱动是 I/O 实现后端，业务能力是模块，两者不互相替代。

## 开发工具

### 项目模板

ErisPulse 提供了脚手架模板仓（含骨架、离线测试与 CI 门禁，可直接用作 GitHub template）：

- [ErisPulse-ModuleTemplate](https://github.com/ErisPulse/ErisPulse-ModuleTemplate) - 模块脚手架
- [ErisPulse-AdapterTemplate](https://github.com/ErisPulse/ErisPulse-AdapterTemplate) - 适配器脚手架
- [ErisPulse-StorageDriverTemplate](https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate) - 存储驱动脚手架
- [ErisPulse-CliTemplate](https://github.com/ErisPulse/ErisPulse-CliTemplate) - CLI 扩展脚手架

另有示例项目作为参考：

- [模块示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module) - 模块的完整项目结构（命令 / 配置 / ORM / 依赖注入）
- [Web 能力示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-web) - 路由装饰器 / 中间件 / WebSocket 钩子 / router.app 逃生舱
- [交互进阶示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-interactive) - 消息事务与回执 / ORM 联合唯一与事务 / 请求审批 / 发送链
- [运维治理示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-module-ops) - 线程任务归属 / 延迟任务 / 内存体检 / 隐私开关
- [适配器示例](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter) - 适配器的完整项目结构（另有 [轮询](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-polling) / [Webhook](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-webhook) / [按账户连接](https://github.com/ErisPulse/ErisPulse/tree/main/examples/example-adapter-account) 变体）

### 开发模式

使用热重载模式进行开发，代码修改后自动重载：

```bash
epsdk run main.py --reload
```

### 调试技巧

在 `config/config.toml` 中启用 DEBUG 或 TRACE 级别日志：

```toml
[ErisPulse.logger]
# DEBUG: 输出模块加载、路由注册等开发调试信息
# TRACE: 最低级别，输出事件分发、存储写入、懒加载等框架内部详细流程
level = "DEBUG"
```

## 发布你的模块

完整的发布流程请参考 [发布与模块商店指南](publishing.md)，包括 PyPI 发布步骤、ErisPulse 模块商店提交流程等。



====
模块开发
====


模块开发
----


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
适配器开发
=====


适配器开发
-----


### 适配器开发入门

# 适配器开发入门

> [!TIP]
> **什么时候需要读这篇**：适配器开发路径的入口篇（必读）。从零写一个适配器、了解适配器的职责边界与项目结构都在这里；读完后再按需进入 [事件转换器](converter.md) 与 [SendDSL 详解](send-dsl.md)。

跟着这篇走完，你会得到一个能收事件、发消息的最小可用适配器（主类 + 转换器 + Send），并清楚每个部件的职责边界——接入一个新平台的所有工作都从这里展开。

## 适配器简介

### 什么是适配器

适配器是 ErisPulse 与各个消息平台之间的桥梁，负责：

1. **正向转换**：接收平台事件并转换为 OneBot12 标准格式（Converter）
2. **反向转换**：将 OneBot12 消息段转换为平台 API 调用（`Raw_ob12`）
3. 管理与平台的连接（WebSocket/WebHook）
4. 提供统一的 SendDSL 消息发送接口

### 适配器架构

```mermaid
flowchart LR
    subgraph receive["正向转换（接收）"]
        direction TB
        P1["平台事件"] --> C1["Converter.convert()"] --> O1["OneBot12 标准事件"] --> S1["事件系统"] --> M1["模块处理"]
    end
    subgraph send["反向转换（发送）"]
        direction TB
        M2["模块构建消息"] --> R1["Send.Raw_ob12()"] --> N1["平台原生 API 调用"] --> R2["标准响应格式"]
    end
```

## 目录结构

标准的适配器包结构：

```
MyAdapter/
├── pyproject.toml          # 项目配置
├── README.md               # 项目说明
├── LICENSE                 # 许可证
└── MyAdapter/
    ├── __init__.py          # 包入口
    ├── Core.py               # 适配器主类
    └── Converter.py          # 事件转换器
```

## 快速开始

### 1. 创建项目

推荐直接用脚手架生成完整骨架（含 pyproject、主类、转换器）：

```bash
# 标准项目（打包发布用）
epsdk create adapter -n MyAdapter

# 本地适配器插件（免打包，放入 plugins/ 目录即可被自动加载，见下方"本地开发"）
epsdk create adapter -n MyAdapter --local
```

脚手架默认生成 WebSocket 服务端骨架；平台连接方式不同时可经 `--template`
选择通信模式模板（生成即用对应的半成品基类，`start`/`shutdown` 都不需要自己写）：

```bash
epsdk create adapter -n MyAdapter --template polling   # HTTP 轮询型（getUpdates 拉取）
epsdk create adapter -n MyAdapter --template webhook   # HTTP 回调型（平台推送）
epsdk create adapter -n MyAdapter --template account   # 按账户连接型（每账户一条连接）
```

> 四种连接模式的差异与半成品基类的最小实现面见
> [适配器核心概念 - 连接模式半成品基类](core-concepts.md#连接模式半成品基类)。
> 完整可运行示例参考仓库 `examples/example-adapter-polling/`、
> `examples/example-adapter-webhook/` 与 `examples/example-adapter-account/`。

也可以手动创建：

```bash
mkdir MyAdapter && cd MyAdapter
```

### 2. 创建 pyproject.toml

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "MyAdapter平台适配器"
readme = "README.md"
requires-python = ">=3.11"
license = { file = "LICENSE" }
authors = [ { name = "yourname", email = "your@mail.com" } ]

dependencies = [
    "ErisPulse>=2.4.0"  # ErisPulse 已内置 aiohttp，通常无需单独依赖
]

[project.urls]
"homepage" = "https://github.com/yourname/MyAdapter"

[project.entry-points."erispulse.adapter"]
"MyAdapter" = "MyAdapter:MyAdapter"
```

### 3. 创建适配器主类

框架提供了 `ConfigClass` / `AccountConfigClass` 声明式配置管理，适配器只需声明配置类即可自动加载、校验和生成配置模板。

```python
# MyAdapter/Core.py
from dataclasses import dataclass, field
# 推荐根导入（2.10+）：常用符号直接从根包导入，深路径仍兼容
from ErisPulse import BaseAdapter, BaseConfig

@dataclass
class MyAdapterConfig(BaseConfig):
    """MyAdapter 配置"""
    api_endpoint: str = field(
        default="https://api.example.com",
        metadata={
            "description": {"i18n": "my_adapter.api_endpoint", "default": "API 地址"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "平台 Token"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 2},
        },
    )

class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig  # 声明配置类，框架自动管理
    
    # 不需要覆写 __init__！框架自动处理：
    # - self.sdk / self.logger 自动设置
    # - self.cfg 实时读取配置
    # - self.Send / self.Request 自动初始化
    
    def _setup_converter(self):
        from .Converter import MyPlatformConverter
        return MyPlatformConverter()
```

> ⚠️ **关于 `__init__`**：新版本中 `BaseAdapter.__init__(self, sdk=None)` 会自动处理 SDK 引用、日志初始化和配置加载。大多数适配器**不再需要覆写 `__init__`**。详见 [__init__ 注意事项](#init-注意事项)。

> ⚠️ **关于 `super().__init__()`**：`BaseAdapter.__init__()` 负责创建 `Send` 和 `Request` 工厂实例。如果忘记调用，所有消息发送和请求操作都会报 `AttributeError`。详见 [__init__ 注意事项](#init-注意事项)。

### 4. 实现必需方法

```python
class MyAdapter(BaseAdapter):
    # ... __init__ 代码 ...
    
    async def start(self):
        """启动适配器（必须实现）"""
        # 注册 WebSocket 或 WebHook 路由
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler
        )
        self.logger.info("适配器已启动")
    
    async def shutdown(self):
        """关闭适配器（必须实现）"""
        router.unregister_websocket(
            module_name="myplatform",
            path="/ws"
        )
        # 清理连接和资源
        self.logger.info("适配器已关闭")
    
    async def call_api(self, endpoint: str, **params):
        """调用平台 API（必须实现）"""
        raise NotImplementedError("需要实现 call_api")
```

#### 主动发送 Meta 事件

适配器应主动发送 meta 事件，让框架追踪 Bot 的在线状态。使用 `emit_meta()` 一行即可完成：

```python
class MyAdapter(BaseAdapter):
    async def _ws_handler(self, websocket):
        bot_id = self.platform  # 注册的平台名即机器人自身标识

        # Bot 上线
        await self.emit_meta("connect", bot_id, user_name="MyBot")

        try:
            while True:
                data = await websocket.receive_text()
                event = self.convert(data)
                if event:
                    await self.emit_event(event)
        except WebSocketDisconnect:
            pass
        finally:
            # Bot 下线
            await self.emit_meta("disconnect", bot_id)
```

> 详细的 Bot 状态管理和 Meta 事件说明请参阅 [适配器最佳实践 - Bot 状态管理](best-practices.md#bot-状态管理与-meta-事件)。

### 5. 实现 Send 类

`At`/`AtAll`/`Reply` 修饰器已由框架 SendDSL 基类内置实现，适配器只需实现 `Raw_ob12` 和具体的发送方法即可。

框架提供两个关键辅助方法：
- `self._apply_modifiers(message)` — 自动合并 At/AtAll/Reply 修饰器到消息段
- `self.send_context` — 获取发送上下文字典（`target_type`、`target_id`、`account_id`）

```python
import asyncio

class MyAdapter(BaseAdapter):
    # ... 其他代码 ...

    class Send(BaseAdapter.Send):

        def Raw_ob12(self, message, **kwargs):
            """
            发送 OneBot12 格式消息（必须实现）

            使用 _apply_modifiers 自动合并修饰器状态，
            使用 send_context 获取发送上下文。
            """
            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs
                )
            return asyncio.create_task(_do_send())

        # Text/Image/Voice/Video/File/Location 已从 SendDSL 基类继承，
        # 默认委托给 Raw_ob12，无需重复实现。
        # 如需平台特定逻辑，可覆盖单个方法：
        # def Text(self, text: str):
        #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

**媒体类发送方法（Image/Video/File）实现要点：**

- 基类的默认实现会将 `file` 参数封装为 OneBot12 消息段传给 `Raw_ob12`，适配器需在 `Raw_ob12` 中处理下载/上传
- `file` 参数应同时支持 `bytes` 二进制数据和 `str` URL 两种类型
- 当传入 URL 时，需先下载文件再上传到平台
- 平台通常需要先调用上传接口获取文件标识，再调用发送接口

**文件动作（upload_file / get_file）与 ep: 资源：**

- `Api` 内部类继承基类的 `upload_file` / `get_file`：默认先透传 `call_api`，适配器返回 `10002`（不支持的动作）时由框架默认文件后端（`sdk.file`）兜底——`upload_file` 存储并签发 `ep:<sha256>` file_id，`get_file` 解析 `ep:` 前缀 id（平台原生 id 不兜底，仍透传产生它的适配器）
- 平台有原生文件接口时覆盖 `Api.upload_file` / `Api.get_file` 映射到平台 API；无原生接口则无需实现，走 `10002` 透传兜底
- 媒体发送方法（Image/Voice/Video/File）的 `file` 参数支持 `ep:` 框架 file_id：基类经框架文件映射归一为本地资源后交适配器上传，适配器只处理平台上传语义
- 事件附件直取（`event.get_files()` / `event.get_file()`）将媒体段解析为 `ep:` 资源，用法见 [模块开发入门](../modules/getting-started.md)

**`__getattr__` 魔术方法：**

- 实现方法名大小写不敏感（`Text`、`text`、`TEXT` 都能调用）
- 未定义的方法应返回提示信息而非报错

**`Raw_ob12` 方法：**

- 将 OneBot12 标准消息格式转换为平台格式发送
- 使用 `self._apply_modifiers(message)` 自动处理 At/AtAll/Reply 修饰器
- 使用 `**self.send_context` 传递发送目标信息和账号信息

### 6. 实现转换器

```python
# MyAdapter/Converter.py
import time
import uuid

class MyPlatformConverter:
    def convert(self, raw_event):
        """将平台原生事件转换为 OneBot12 标准格式"""
        if not isinstance(raw_event, dict):
            return None
        
        onebot_event = {
            "id": str(raw_event.get("event_id", uuid.uuid4())),
            "time": int(time.time()),
            "type": self._convert_event_type(raw_event.get("type")),
            "detail_type": self._convert_detail_type(raw_event),
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": raw_event.get("type", "")
        }
        
        return onebot_event
    
    def _convert_event_type(self, event_type):
        """转换事件类型"""
        type_map = {
            "message": "message",
            "notice": "notice"
        }
        return type_map.get(event_type, "unknown")
    
    def _convert_detail_type(self, raw_event):
        """转换详细类型"""
        return "private"  # 简化示例
```

### 7. 实现 Request 类（请求操作）

如果你的平台支持好友请求、群邀请等需要 Bot 做出决策的请求，可以实现 `Request` 内部类：

```python
from ErisPulse import BaseAdapter, RequestDSL

class MyAdapter(BaseAdapter):
    # ... Send 和其他代码 ...

    class Request(RequestDSL):
        """请求操作实现（好友请求、群邀请等）"""

        # 公开入口 accept()/reject() 由基类提供（scope 授权闸口 + 任务包装），
        # 适配器只重写 _do_accept / _do_reject，直接返回标准响应 dict
        async def _do_accept(self, **kwargs) -> dict:
            """同意请求"""
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=True,
                **kwargs,
            )
            return {
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }

        async def _do_reject(self, **kwargs) -> dict:
            """拒绝请求（与 _do_accept 同构：approve=False）"""
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=False,
                **kwargs,
            )
            return {
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }
```

模块开发者使用方式：

```python
from ErisPulse import request

@request.on_friend_request()
async def handle_friend_request(event):
    # 通过 Event 便捷方法
    await event.approve()
    # 或通过适配器直接操作
    await adapter.myplatform.Request("req_id").accept()
```

> 如果平台不支持请求操作，可以不实现 `Request` 内部类。基类默认返回 `retcode=10002`（不支持的操作）。详见 [请求操作规范](../../standards/request-action-spec.md)。

### 8. 创建包入口

```python
# MyAdapter/__init__.py
from .Core import MyAdapter
```

## 本地开发（免打包）

与模块一致，适配器也可以放入项目的本地插件目录（默认 `plugins/`，可通过 `ErisPulse.framework.plugins_dir` 配置）直接开发，**无需 `pip install -e .`**：

```bash
# 生成本地适配器插件
epsdk create adapter -n MyAdapter --local
# 生成结构：
# plugins/
# └── MyAdapter/
#     ├── __init__.py
#     ├── Core.py
#     └── Converter.py
```

框架启动时自动扫描插件目录并加载其中的模块与适配器（与 entry-point 安装包同等待遇：启用状态、配置声明、热更新、卸载清理全部一致）：

- **识别规则**：包目录（含 `__init__.py`）或单 `.py` 文件均可；优先识别 `Main` 命名类，否则取插件内首个 `BaseAdapter` / `BaseModule` 子类
- **同名覆盖**：本地插件与 PyPI 安装的适配器同名时，本地插件优先（便于覆盖调试）
- **热重载**：`sdk.enable_plugin_hot_reload()` 开启的插件目录监控同样覆盖适配器；适配器代码级热重载自 2.11 提供——`await sdk.adapter.reload("平台名")` 或 `await sdk.reload_adapter("平台名")`（语法预检 → 卸载清理 → 清缓存重导 → 重新注册拉起，失败自动回滚；详见[架构概览](../../architecture.md)）

### 从本地插件到发布

本地验证完成后，用 `pack` 子命令把插件一键转换为可发布的标准项目（交互式选择插件、补全元信息，生成含 entry-point 的 pyproject）：

```bash
epsdk create pack
# 选择插件目录中的插件 → 输入项目名/描述/作者 → 生成 MyAdapter/ 项目目录
cd MyAdapter
pip install -e .   # 转为标准安装；随后按发布流程上传 PyPI
```

> **提示**：转换完成后建议移除 `plugins/` 中的原件，避免本地插件与安装包重复加载（两者同名时本地优先，会让你误以为安装包生效）。

## 依赖声明（可选，2.8.0+）


适配器可以声明对其它适配器或模块的依赖，实现适配器间联动与可选功能：

```python
from typing import ClassVar

class MyAdapter(BaseAdapter):
    # 硬依赖：缺失时跳过启动（警告 + status=skipped-dependency 事件）
    depends: ClassVar[dict] = {
        "adapters": ["onebot11"],   # 依赖的适配器（按平台名）
        "modules": ["TranslateEngine"],  # 依赖的模块（按注册名）
    }
    # 软依赖：缺失不影响启动；模块加载/卸载时收到回调（可选功能模式）
    optional_modules: ClassVar[list] = ["TranslateEngine"]
```

- **启动顺序**：声明了模块硬依赖的适配器会**推迟到模块初始化完成后**再启动
- **软依赖通知**：`optional_modules`（或模块硬依赖）中的模块被加载时调用 `on_dependency_ready(module_name)`；被卸载时调用 `on_dependency_lost(module_name)`（默认空实现，可覆写）——覆盖晚加载与热重载场景：

```python
async def on_dependency_ready(self, module_name):
    """软依赖模块就绪：启用对应可选功能"""
    if module_name == "TranslateEngine":
        self._translate = self.sdk.TranslateEngine

async def on_dependency_lost(self, module_name):
    """软依赖模块丢失：降级功能"""
    if module_name == "TranslateEngine":
        self._translate = None
```

> [!NOTE]
> 本特性需要 ErisPulse **2.8.0+**。

## `__init__` 注意事项

适配器开发中有三个层面可能涉及 `__init__` 重写。以下是每个层面的正确做法。

### 1. BaseAdapter 层（大多数情况不需要重写）

`BaseAdapter.__init__(self, sdk=None)` 负责创建 `Send` / `Request` 工厂实例，并自动完成以下工作：

- 接受 `sdk` 参数并设置 `self.sdk`、`self.logger`
- 如果声明了 `ConfigClass`，可通过 `self.cfg` 实时读取全局配置
- 如果声明了 `AccountConfigClass`，可通过 `self.accounts` 实时读取多账户配置

**大多数情况下不需要覆写 `__init__`**，只需声明 `ConfigClass` 即可：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig  # 声明后框架自动管理配置
    
    async def start(self):
        cfg = self.cfg  # 类型安全，实时读取
        ...
```

如果确实需要自定义初始化，调用 `super().__init__(sdk)` 即可：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # 传入 sdk
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

### 2. Send 内部类（大多数情况不需要重写）

`SendDSL.__init__` 负责链式调用的状态传递（目标类型、目标ID、账号等）。**大多数情况下，你只需要重写方法**（`Raw_ob12`、`Text` 等），不需要重写 `__init__`。

如果确实需要（比如初始化平台特有的状态），**必须透传所有参数**：

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        # 参数：adapter, target_type, target_id, account_id
        def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
            super().__init__(adapter, target_type, target_id, account_id)  # ← 必须透传
            self._my_state = None  # 平台特有初始化
```

**为什么必须透传？** 链式调用的每一步都通过 `self.__class__(...)` 创建新实例：

```python
adapter.Send.To("user", "123")               # → Send(adapter, "user", "123", None)
adapter.Send.To("user", "123").Using("bot1")  # → Send(adapter, "user", "123", "bot1")
```

如果 `__init__` 签名不匹配或没调 `super()`，链式调用就会中断。

### 3. Request 内部类（大多数情况不需要重写）

与 Send 同理。参数为 `adapter`, `request_id`, `account_id`：

```python
class MyAdapter(BaseAdapter):
    class Request(RequestDSL):
        # 参数：adapter, request_id, account_id
        def __init__(self, adapter, request_id=None, account_id=None):
            super().__init__(adapter, request_id, account_id)  # ← 必须透传
            self._my_state = None  # 平台特有初始化
```

### 总结

| 层面 | 什么时候重写 | 必须做的事 |
|------|------------|-----------|
| **BaseAdapter** | 需要自定义初始化逻辑时 | `super().__init__(sdk)` （传入 sdk 参数） |
| **Send 内部类** | 需要初始化发送相关状态时 | `super().__init__(adapter, target_type, target_id, account_id)` |
| **Request 内部类** | 需要初始化请求相关状态时 | `super().__init__(adapter, request_id, account_id)` |
| 三个层面 | 大多数情况 | **声明 ConfigClass 即可，不碰 `__init__`** |

### 9. 连接信息与路由发现

适配器注册路由后，框架会记录所有路由信息。用户可以通过以下 API 查看适配器的连接地址：

```python
from ErisPulse import sdk

# 获取适配器完整连接信息
info = sdk.adapter.get_connection_info("myplatform")
# {
#   "platform": "myplatform",
#   "status": "started",
#   "connection": {
#     "base_url": "http://localhost:8080",
#     "http_routes": [
#       {"path": "/myplatform/webhook", "method": "POST",
#        "url": "http://localhost:8080/myplatform/webhook"}
#     ],
#     "websocket_routes": [
#       {"path": "/myplatform/ws",
#        "url": "ws://localhost:8080/myplatform/ws"}
#     ]
#   }
# }

# 列出所有命名空间（适配器/模块）的路由
namespaces = sdk.router.list_namespaces()
# {"myplatform": {"http": ["/myplatform/webhook"], "websocket": ["/myplatform/ws"]}}

# 获取命名空间的完整连接 URL
urls = sdk.router.get_module_urls("myplatform")
# {"base_url": "http://localhost:8080", "http": [...], "websocket": [...]}

# 获取命名空间的详细路由信息
routes = sdk.router.get_module_routes("myplatform")
# {"http": [{"path": "/myplatform/webhook", "methods": ["POST"]}],
#  "websocket": [{"path": "/myplatform/ws", "auth": false}]}
```

> **提示**：`get_connection_info()` 返回的信息适合展示给用户（如 WebUI），帮助用户配置平台侧的回调地址或 WebSocket 连接地址。路由注册时的 `module_name` 必须与适配器在 ErisPulse 中注册的 `platform` 名称完全一致，否则路由发现将无法正确关联。

### 10. SSE (Server-Sent Events) 支持

ErisPulse 内置了服务器无关的 SSE 支持，模块和适配器可以通过 `@sdk.router.sse()` 注册 SSE 端点。

#### 基本使用

```python
import asyncio
from ErisPulse import sdk

@sdk.router.sse("MyModule", "/events")
async def event_stream(sse):
    """推送 SSE 事件"""
    count = 0
    while not sse.closed:
        await sse.send({"count": count}, event="update")
        count += 1
        await asyncio.sleep(1)
```

#### 使用请求参数

处理器可以声明 `request` 参数来访问客户端请求信息：

```python
@sdk.router.sse("MyModule", "/events")
async def event_stream(request, sse):
    token = request.query_params.get("token")
    if not validate_token(token):
        await sse.close()
        return

    while not sse.closed:
        data = await fetch_data(token)
        await sse.send(data)
        await asyncio.sleep(5)
```

#### SseEmitter API

| 方法 | 说明 |
|------|------|
| `sse.send(data, event=None, id=None, retry=None)` | 发送 SSE 事件。非 str 的 data 自动 JSON 序列化 |
| `sse.close()` | 优雅关闭 SSE 连接（安全调用，可多次） |
| `sse.closed` | 连接是否已关闭 |
| `sse.request` | 客户端请求抽象 `HttpRequest`（可用于读取 query params、headers；未提供时为 `None`） |

#### 在 RouteGroup 中使用

```python
api = sdk.router.group("MyModule", "/api", version="1")

@api.sse("/events")
async def events(sse):
    await sse.send({"msg": "hello"})
```

#### 路由发现

SSE 路由会自动出现在路由发现 API 中：

```python
# list_namespaces 会包含 "sse" 键
sdk.router.list_namespaces()
# {"MyModule": {"http": [...], "websocket": [...], "sse": ["/MyModule/events"]}}

# get_module_routes 会标记 streaming: true
sdk.router.get_module_routes("MyModule")
# {"http": [...], "websocket": [...], "sse": [{"path": "/MyModule/events", "streaming": true}]}

# get_module_urls 会生成完整 URL
sdk.router.get_module_urls("MyModule")
# {"sse": [{"path": "/MyModule/events", "url": "http://localhost:8080/MyModule/events"}]}
```

> **服务器无关设计**：`SseEmitter` 通过回调与底层 HTTP 框架解耦。框架提供了 `register_sse()` 和 `@sse` 装饰器作为统一的注册入口，适配器无需直接依赖任何底层 HTTP 框架即可实现 SSE 端点。



### 适配器核心概念

# 适配器核心概念

> [!TIP]
> **什么时候需要读这篇**：适配器开发路径内必读（BaseAdapter / SendDSL / 生命周期等核心机制的完整说明）。只想起步可先读 [适配器开发入门](getting-started.md)，遇到"为什么"层面的疑问再回到本篇查阅。

这篇解释适配器的运行机制：AdapterManager 如何注册与分发事件、`BaseAdapter` 在初始化时替你做了什么、配置与多账户怎么声明——写适配器时遇到"为什么要这样写"的疑问，来这里查。

## 适配器架构

### 组件关系

```
正向转换（接收方向）                           反向转换（发送方向）
─────────────────                           ─────────────────
                                             
┌──────────────────┐                        ┌──────────────────┐
│ 平台原生事件     │                        │ 模块构建消息     │
└────────┬─────────┘                        └────────┬─────────┘
         │                                           │
         ↓                                           ↓
┌──────────────────┐   ┌──────────────────┐   ┌──────────────────┐
│                  │   │ 适配器 (MyAdapter) │   │                  │
│  Converter       │   │ ┌──────────────┐ │   │ Send.Raw_ob12()  │
│  (事件转换器)    │──→│ │              │ │   │ (反向转换入口)   │
│                  │   │ │              │ │   │                  │
└──────────────────┘   │ └──────────────┘ │   └────────┬─────────┘
                       └──────────────────┘            │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ 平台 API 调用    │
                       │ OneBot12 标准事件 │    └────────┬─────────┘
                       └────────┬─────────┘             │
                                │                      ↓
                                ↓              ┌──────────────────┐
                       ┌──────────────────┐    │ 标准响应格式     │
                       │ 事件系统         │    └──────────────────┘
                       └────────┬─────────┘
                                │
                                ↓
                       ┌──────────────────┐
                       │ 模块 (处理事件)  │
                       └──────────────────┘
```

**核心对称性**：
- **正向转换**（Converter）：平台原生事件 → OneBot12 标准事件，原始数据保留在 `{platform}_raw`
- **反向转换**（Raw_ob12）：OneBot12 消息段 → 平台 API 调用，返回标准响应格式

## AdapterManager 适配器管理器

`AdapterManager` 是 ErisPulse 适配器系统的核心组件，负责管理所有平台适配器的注册、启动、关闭和事件分发。

### 核心功能

- **适配器注册**：注册和管理多个平台适配器
- **生命周期管理**：控制适配器的启动和关闭
- **事件分发**：分发 OneBot12 标准事件和平台原生事件
- **配置管理**：管理适配器的启用/禁用状态
- **中间件支持**：支持 OneBot12 事件中间件

### 基本使用

```python
from ErisPulse import sdk

# 注册适配器（通常由 Loader 自动完成）
sdk.adapter.register("myplatform", MyPlatformAdapter)

# 启动所有适配器
await sdk.adapter.startup()

# 启动指定适配器
await sdk.adapter.startup(["myplatform"])
# 启动全部适配器
await sdk.adapter.startup()

# 获取适配器实例
my_adapter = sdk.adapter.get("myplatform")
# 或通过属性访问
my_adapter = sdk.adapter.myplatform

# 关闭所有适配器
await sdk.adapter.shutdown()
```

### 启动和关闭

#### 启动适配器

```python
# 启动所有已注册的适配器
await sdk.adapter.startup()

# 启动指定平台
await sdk.adapter.startup(["platform1", "platform2"])
```

**启动流程：**

1. 提交 `adapter.start` 生命周期事件
2. 提交 `adapter.status.change` 事件（starting）
3. 并行启动各个适配器
4. 如果启动失败，自动重试（指数退避策略）
5. 启动成功后提交 `adapter.status.change` 事件（started）

**重试机制：**

- 前 4 次重试：60秒、10分钟、30分钟、60分钟
- 第 5 次及以后：3 小时固定间隔

#### 关闭适配器

```python
# 关闭所有适配器
await sdk.adapter.shutdown()
```

**关闭流程：**

1. 提交 `adapter.stop` 生命周期事件
2. 调用所有适配器的 `shutdown()` 方法
3. 关闭路由服务器
4. 清空事件处理器
5. 提交 `adapter.stopped` 生命周期事件

### 配置管理

#### 检查平台状态

```python
# 检查平台是否已注册
exists = sdk.adapter.exists("myplatform")

# 检查平台是否启用
enabled = sdk.adapter.is_enabled("myplatform")

# 使用 in 操作符
if "myplatform" in sdk.adapter:
    print("平台存在且已启用")
```

#### 列出平台

```python
# 列出所有已注册的平台
platforms = sdk.adapter.list_registered()

# 列出所有平台及其状态
status_dict = sdk.adapter.list_items()
# 返回: {"platform1": true, "platform2": false, ...}

# 获取已启用的平台列表
enabled_platforms = [p for p, enabled in status_dict.items() if enabled]
```

### 事件监听

#### OneBot12 标准事件

```python
from ErisPulse import sdk

# 监听所有平台的标准消息事件
@sdk.adapter.on("message")
async def handle_message(data):
    print(f"收到OneBot12消息: {data}")

# 监听特定平台的标准消息事件
@sdk.adapter.on("message", platform="myplatform")
async def handle_platform_message(data):
    print(f"收到 myplatform 消息: {data}")

# 监听所有事件
@sdk.adapter.on("*")
async def handle_any_event(data):
    print(f"收到事件: {data.get('type')}")
```

#### 平台原生事件

```python
# 监听特定平台的原生事件
@sdk.adapter.on("raw_event_type", raw=True, platform="myplatform")
async def handle_raw_event(data):
    print(f"收到原生事件: {data}")

# 监听所有平台的原生事件（通配符）
@sdk.adapter.on("*", raw=True)
async def handle_all_raw_events(data):
    print(f"收到原生事件: {data}")
```

#### 事件分发机制

当调用 `adapter.emit(event_data)` 时：

1. **中间件处理**：先执行所有 OneBot12 中间件
2. **标准事件分发**：分发到匹配的 OneBot12 事件处理器
3. **原生事件分发**：如果存在原始数据，分发到原生事件处理器

**匹配规则：**

- 精确匹配：`@sdk.adapter.on("message")` 只匹配 `message` 事件
- 通配符：`@sdk.adapter.on("*")` 匹配所有事件
- 平台过滤：`platform="myplatform"` 只分发指定平台的事件

### 中间件

#### 添加中间件

```python
@sdk.adapter.middleware
async def logging_middleware(data):
    """日志记录中间件"""
    print(f"处理事件: {data.get('type')}")
    return data  # 必须返回数据

@sdk.adapter.middleware
async def filter_middleware(data):
    """事件过滤中间件"""
    # 过滤不需要的事件
    if data.get("type") == "notice":
        return None  # 返回 None 时中间件链会忽略该返回值，保留原数据继续传递
    return data  # 必须返回数据以继续传递
```

#### 中间件返回契约

| 返回值 | 行为 |
|--------|------|
| `dict` | 改写事件载荷（后续处理器收到改写后的事件） |
| `None` | 放行，载荷不变（输出 WARNING 提示——建议显式 `return data`） |
| `False` | **否决**：事件被丢弃，不进入任何处理器、无任何出站副作用 |

否决适用于防火墙、限流、黑名单等"在事件层面直接丢弃"的场景（此前只能用高优先级事件处理器绕行实现）。否决时框架输出 TRACE 日志并触发 `adapter.event.blocked` 生命周期钩子（携带 `middleware` 中间件名、完整 `event`、`platform` / `event_type` / `detail_type`），便于排查"事件为什么没响应"：

```python
@sdk.adapter.middleware
async def rate_limit_middleware(data):
    """限流中间件"""
    if _is_rate_limited(data):
        return False  # 否决：事件被丢弃
    data["rate_marked"] = True
    return data

@sdk.lifecycle.on("adapter.event.blocked")
async def on_event_blocked(data):
    print(f"事件被 {data['middleware']} 否决: {data['event_type']}")
```

#### 中间件执行顺序

中间件按照注册顺序执行，后注册的中间件先执行。

> **注意**：如果中间件返回 `None`（例如忘记 `return data`），框架会忽略该返回值并保留原数据继续传递，同时输出 warning 级别日志。这确保了单个中间件的失误不会导致整个事件链中断。

```python
# 注册顺序
sdk.adapter.middleware(middleware1)  # 最后执行
sdk.adapter.middleware(middleware2)  # 中间执行
sdk.adapter.middleware(middleware3)  # 最先执行

# 执行顺序：middleware3 -> middleware2 -> middleware1
```

### 获取适配器实例

#### get() 方法

```python
adapter = sdk.adapter.get("myplatform")
if adapter:
    await adapter.Send.To("user", "123").Text("Hello")
```

#### 属性访问

```python
# 通过属性名访问（不区分大小写）
adapter = sdk.adapter.myplatform
await adapter.Send.To("user", "123").Text("Hello")
```

## BaseAdapter 基类

### 基本结构

```python
from dataclasses import dataclass, field
from ErisPulse.Core import BaseAdapter
from ErisPulse.Core.Bases import BaseConfig, BotAccountConfig

@dataclass
class MyConfig(BaseConfig):
    """适配器配置（声明后框架自动管理）"""
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 1},
        },
    )

class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig  # 声明配置类
    
    # 无需覆写 __init__，框架自动处理：
    # - self.sdk, self.logger
    # - self.cfg（类型安全的配置实例，实时读取）
    # - self.Send, self.Request
    
    async def start(self):
        """启动适配器（必须实现）"""
        cfg = self.cfg  # 自动加载的类型安全配置
        pass
    
    async def shutdown(self):
        """关闭适配器（必须实现）"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """调用平台 API（必须实现）"""
        pass
```

### 配置管理

框架提供了声明式配置管理，通过 dataclass 定义配置结构，框架自动处理加载、校验和模板生成。

#### 单账户配置

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class TelegramConfig(BaseConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "telegram.token", "default": "Bot Token"},
        "required": True,
        "secret": True,
        "ui": {"widget": "password", "group": "basic", "order": 1},
    })
    proxy: str = field(default="", metadata={
        "description": {"i18n": "telegram.proxy", "default": "代理地址"},
        "ui": {"widget": "text", "group": "advanced", "order": 10},
    })

class TelegramAdapter(BaseAdapter):
    ConfigClass = TelegramConfig
    
    async def start(self):
        cfg = self.cfg  # 类型安全，实时读取
        if not cfg.token:
            raise ValueError("未配置 Token")
        await self._connect(cfg.token, proxy=cfg.proxy)
```

#### 多账户配置

`BotAccountConfig` 基类提供 `enabled` 和 `name` 字段。绝大多数适配器能从平台协议或登录响应中自动获取 bot_id，在事件转换时注入到账户配置中。：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

# 大多数适配器：bot_id 运行时自动获取，无需配置
@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Token"},
        "required": True,
    })

# 如果登录时无法获取 bot_id，可以让用户在配置中填写
@dataclass
class YunhuBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={
        "description": {"i18n": "yunhu.bot_id", "default": "机器人ID"},
        "required": True,
    })
    token: str = field(default="", metadata={
        "description": {"i18n": "yunhu.token", "default": "Token"},
        "required": True,
    })

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            user_id = await self._login(name, account)
            await self.emit_meta("connect", user_id)
```

#### metadata 约定

字段 metadata 同时服务于 TOML 注释生成和 WebUI 表单渲染：

```python
metadata = {
    "description": str | dict,  # 字段描述（支持 i18n）
    "required": bool,         # 是否必填（校验 + WebUI 必填标记）
    "secret": bool,           # 是否敏感（WebUI 显示为 ***，日志中脱敏）
    "example": bool,          # 不落盘标志：不写入 config.toml（默认值/模板均排除），
                              # 仅渲染进 config.full.example；schema 带 "example": true 标记，
                              # CLI 配置向导默认跳过；用户手动设置后正常持久化
    "min": number, "max": number,  # 数值范围校验
    "ui": {                   # WebUI 控件配置（旧名 "webui" 仍兼容）
        "widget": str,        # 控件类型: "text" | "switch" | "select" | "number" | "password"
        "group": str,         # 分组: "basic" | "advanced" | "connection" 等
        "order": int,         # 排序权重（越小越靠前）
        "options": list,      # select 控件的可选项 [{label, value}]，label 支持 i18n
        "placeholder": str | dict,  # 输入框占位符（支持 i18n）
    },
    "extra": dict,            # 额外扩展字段（透传到 schema）
}
```

所有用户可见的文本字段均支持 i18n，统一采用 `{"i18n": "key", "default": "文本"}` 格式，
纯字符串则原样透传（向后兼容）。支持的 i18n 字段：

| 字段 | 位置 | 说明 |
|------|------|------|
| `description` | field metadata | 字段描述 |
| `options[].label` | `ui.options` | select 控件选项标签 |
| `placeholder` | `ui.placeholder` | 输入框占位符 |
| `group_labels` | `_schema_meta` | 分组显示名（Dashboard 分区标题） |

使用 i18n 时，需提前将翻译键注册到 i18n 系统（详见 [i18n 文档](../../advanced/i18n.md#配置字段多语言)）。

**description / placeholder / options label** 示例：

```python
token: str = field(
    default="",
    metadata={
        "description": {"i18n": "my_adapter.token", "default": "Bot Token"},
        "ui": {
            "widget": "text",
            "placeholder": {"i18n": "my_adapter.token.ph", "default": "请输入 Token"},
        },
    },
)
mode: str = field(
    default="a",
    metadata={
        "description": {"i18n": "my_adapter.mode", "default": "模式"},
        "ui": {
            "widget": "select",
            "options": [
                {"label": {"i18n": "my_adapter.mode.a", "default": "选项A"}, "value": "a"},
                {"label": "纯字符串标签", "value": "b"},  # 纯字符串原样透传
            ],
        },
    },
)
```

**group_labels** 示例（在配置类定义后声明）：

```python
MyConfig._schema_meta = {
    "group_labels": {
        "basic": {"i18n": "my_adapter.group.basic", "default": "基本设置"},
        "advanced": {"i18n": "my_adapter.group.advanced", "default": "高级设置"},
    }
}
```

框架的 `resolve_config_schema()` 会根据当前语言自动解析上述所有字段的 i18n 键；
`get_config_schema()` 则原样透传 i18n 字典，由前端自行解析。

#### docstring 自动生成字段描述（v2.8.0+）

未在 metadata 中声明 `description` 的字段，框架会自动从配置类 docstring 中
提取字段说明作为兜底，支持两种常见风格（可混用）：

```python
@dataclass
class MyConfig(BaseConfig):
    """
    MyAdapter 配置

    :ivar endpoint: 平台 API 地址        # reST 风格
    :ivar timeout: 请求超时秒数
    """

    endpoint: str = "https://api.example.com"   # 无 metadata description → 注释/描述取 docstring
    timeout: int = 30

    # Google 风格同样支持（Attributes: 段）：
    # Attributes:
    #     endpoint: 平台 API 地址
```

优先级：**metadata description > docstring 字段说明 > 空**。
i18n 字典形式的 description 不受影响（始终优先）。

#### 嵌套配置（v2.8.0+）

字段类型为嵌套 dataclass 时，框架递归处理：schema 以 `"type": "table"` +
`"fields"` 子树承载（WebUI 渲染为可折叠嵌套分组），TOML 模板渲染为 `[子表]` 节，
默认值 / 填充 / 校验 / i18n 解析均递归生效。

```python
@dataclass
class RetryConfig(BaseConfig):
    """重试策略

    :ivar max_retries: 最大重试次数
    """
    max_retries: int = 3
    backoff: float = 0.5

@dataclass
class MyConfig(BaseConfig):
    """MyAdapter 配置"""
    endpoint: str = "https://api.example.com"
    retry: RetryConfig = field(default_factory=RetryConfig)   # 嵌套配置段
```

生成的 TOML 模板：

```toml
endpoint = "https://api.example.com"

[retry]
# 最大重试次数
max_retries = 3
backoff = 0.5
```

> 嵌套类型建议使用直接类型注解；字符串注解（如延迟求值场景）需保证
> 类型可从配置类所在模块全局、`__qualname__` 外层类命名空间或类属性中按名解析。

#### 不落盘的 example 字段（v2.8.0+）

```python
gc_interval: int = field(default=300, metadata={"example": True})
```

带 `example: True` 的字段：

- 不写入 config.toml（适配器/模块配置模板与默认值均排除，运行时走代码默认值）
- 仅渲染进项目内 `config.full.example`（供用户参考，按需手动复制到 config.toml）
- schema 中带 `"example": true` 标记（面板可自行决定展示策略），CLI 配置向导默认跳过
- 用户手动设置该键后正常持久化、正常热更新（用户显式意图优先）

适合"冗杂又很少触碰"的高级配置项，保持用户的 config.toml 最小化。

> ⚠️ `_schema_meta` 是类级元数据（非配置字段）。若在 dataclass 类体内部声明，
> 必须加 `ClassVar` 注解（`_schema_meta: ClassVar[dict] = {...}`），否则会被
> dataclass 视为普通字段。框架对下划线前缀字段已做防御性排除（不进入任何
> schema / 模板 / 默认值 / 校验输出），但仍建议规范声明。

### 声明式翻译键（v2.7.0+）

适配器可以像声明 `ConfigClass` 一样，通过嵌套类 `I18nClass` 集中声明翻译键。
框架会在 `__init__` 阶段（配置模板生成之前）自动注册所有声明的翻译键，
确保配置描述中引用的 i18n 键在生成模板时已可用。

```python
from ErisPulse.Core.Bases import BaseAdapter, BaseI18n, I18nKey

class MyAdapter(BaseAdapter):
    class I18nClass(BaseI18n):
        endpoint: I18nKey = I18nKey(
            default="API Endpoint",
            zh_CN="API 地址",
            zh_TW="API 位址",
            en="API Endpoint",
            ja="APIアドレス",
            ru="API адрес",
        )
        token: I18nKey = I18nKey(
            default="Platform Token",
            zh_CN="平台 Token",
            zh_TW="平台權杖",
            en="Platform Token",
            ja="プラットフォームトークン",
            ru="Токен платформы",
        )
```

> ``I18nKey.default`` 是**语言无关的兜底文本**，不会注册到任何语言。
> 要让翻译生效，必须显式传入至少一个语言参数。

详细用法（键路径规则、显式 key 参数等）见 [i18n 文档](../../advanced/i18n.md#推荐写法通过-i18nclass-声明翻译键-v270)。

### 声明式事件扩展方法（v2.7.0+）

适配器可以通过 `EventMixin` 集中声明平台特有的事件扩展方法，框架自动注册到当前平台。

```python
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    class EventMixin:
        def get_chat_name(self):
            """获取聊天名称"""
            return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

        def is_official_message(self):
            """判断是否为官方消息"""
            raw = self.get("myplatform_raw", {})
            return raw.get("sender", {}).get("is_official", False)
```

注册后，事件对象直接调用这些方法：

```python
@message.on_group_message()
async def handler(event):
    if event.is_official_message():
        chat_name = event.get_chat_name()
        await event.reply(f"[{chat_name}] 官方消息已收到")
```

> 适配器的事件扩展方法注册到自身平台（``self._platform``）。
> 模块如需跨平台事件扩展，请使用原有的 ``register_event_mixin()`` API。

#### 账户解析

适配器实现 `call_api` 时，需要把账户标识解析为具体账户配置。框架把账户绑定（`Using()` 或事件链自动绑定的结果）以标准字段 `account_id` 传入 `call_api`，并按适配器的实际消费方式自动适配——三种消费形态任选其一，框架按签名参数名与函数体常量探测，与参数位置无关：

```python
# 形态一（推荐）：签名声明标准名
async def call_api(self, endpoint: str, account_id: str | None = None, **params):
    name, account = self._resolve_account(account_id)
    # name: 账户名, account: 配置实例

# 形态二（存量兼容）：旧名 _account_id，框架自动把 account_id 改写为旧名下发
async def call_api(self, endpoint: str, _account_id: str | None = None, **params):
    name, account = self._resolve_account(_account_id)

# 形态三：函数体内从 params 取（被常量探测识别）
async def call_api(self, endpoint: str, **params):
    account_id = params.pop("account_id", None)
    name, account = self._resolve_account(account_id)
```

> 适配器未消费账户字段时，框架剔除该字段（避免泄漏进平台参数）并提示一次 WARNING；单账户适配器可不消费（解析回退第一个启用账户）。

解析策略：账户名匹配 → `bot_id` 字段匹配 → 其他 str 字段匹配 → 第一个启用账户。

**运行期识别与持久化**（2.12+）：适配器在连接建立 / 事件到达时调用 `self.update_bot_id(account_name, bot_id)`——框架维护 bot_id → 账户注册表（解析链第一优先级），并在值变化时把 `accounts.<账户名>.bot_id` 写入配置存储：重启后账户实例重建即自带 bot_id，第二账户等场景的解析不再依赖账户活动回填（消除重启窗口期）。

#### 配置热更新

子类可覆写 `on_config_update()` 响应配置变更：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def on_config_update(self, old_config, new_config):
        if old_config.token != new_config.token:
            self.logger.info("Token 已更新，将重新连接")
```

### 初始化过程

框架在 `BaseAdapter.__init__(self, sdk=None)` 中自动完成以下工作：

1. **SDK 引用**：设置 `self.sdk`、`self.logger`
2. **Send/Request 工厂**：创建 `self.Send` 和 `self.Request`
3. **配置模板**：如果声明了 `ConfigClass`，自动生成默认配置模板（首次）
4. **账户模板**：如果声明了 `AccountConfigClass`，自动生成默认账户模板（首次）
5. **EventMixin 注册**：如果声明了 `EventMixin`，在 `AdapterManager` 注入平台名后自动注册

配置通过 `self.cfg` / `self.accounts` 实时读取（每次访问都从配置存储读取最新值）。`self.config` 作为 `self.cfg` 的兼容别名仍可使用。

大多数适配器无需覆写 `__init__`。如需自定义初始化：

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # 传入 sdk
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

## Send 消息发送 DSL

### 继承关系

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        """Send 嵌套类，继承自 BaseAdapter.Send"""
        pass
```

### 可用属性

`Send` 类在调用时会自动设置以下属性：

| 属性 | 说明 | 设置方式 |
|-----|------|---------|
| `_target_id` | 目标ID | `To(id)` 或 `To(type, id)` |
| `_target_type` | 目标类型 | `To(type, id)` |
| `_target_to` | 简化目标ID | `To(id)` |
| `_account_id` | 发送账号ID | `Using(account_id)` |
| `_adapter` | 适配器实例 | 自动设置 |
| `_at_user_ids` | @用户列表 | `At(user_id)` |
| `_reply_message_id` | 回复的消息ID | `Reply(message_id)` |
| `_at_all` | 是否@全体 | `AtAll()` |

> **推荐**：使用 `self.send_context` 属性一次性获取 `target_type`、`target_id`、`account_id`，比直接访问实例变量更清晰。

### 框架辅助方法

| 方法/属性 | 说明 |
|-----------|------|
| `self._apply_modifiers(message)` | 将 At/AtAll/Reply 修饰器状态合并到消息段列表 |
| `self.send_context` | 返回 `{target_type, target_id, account_id}` 字典；`account_id` 未显式指定时兜底当前事件分发链路的触发账户 |

### 基本方法

适配器只需实现 `Raw_ob12`，标准方法（Text/Image/Voice/Video/File）已从 `SendDSL` 基类继承并默认委托给它：

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """必须实现：OneBot12 消息段 → 平台 API"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    # Text/Image/Voice/Video/File 已从基类继承，自动委托 Raw_ob12，无需重复实现
    # 如需平台特定逻辑，可覆盖单个方法：
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 链式修饰方法

```python
class Send(BaseAdapter.Send):

    def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
        super().__init__(adapter, target_type, target_id, account_id)
        self.buttons = []

    def Button(self, content: list) -> 'Send':
        self.buttons.append(content)
        return self
```

## 事件转换器

### 转换流程

```
平台原始事件
    ↓
Converter.convert()
    ↓
OneBot12 标准事件
```

### 必需字段

所有转换后的事件必须包含：

```python
{
    "id": "事件唯一标识",          # 同一账户重推同一事件必须相同（框架据此去重）
    "time": 1234567890,           # 10位 Unix 时间戳
    "type": "message/notice/request/meta",
    "detail_type": "事件详细类型",
    "platform": "平台名称",
    "message_id": "消息ID",        # 消息类事件必须
    "self": {
        "platform": "平台名称",
        "user_id": "机器人ID"     # 必须与 bot_id 一致
    },
    "{platform}_raw": {...},       # 原始数据（必须）
    "{platform}_raw_type": "..."    # 原始类型（必须）
}
```

> 事件 `id` 需带账户维度：同一账户重推同一事件保持相同 `id`，不同账户收到同一条群消息时 `id` 必须不同（例如 `f"{self.user_id}:{post_type}:{message_id}"`）。

### 跨账户重复受理（框架注入字段）

多账户适配器的多个账户在同一群/会话时，同一物理消息会经各账户先后到达。框架在 `ErisPulse.framework.cross_account_policy != "off"` 时自动做内容级关联（同平台 + 同会话 + 同发送者 + 同 `alt_message` 在短窗口内），适配器无需参与：

- `mark`：后续副本注入顶层字段 `"multi_receipt": {"event_id": 首受理事件id, "self_id": 首受理账户}` 后照常分发，模块读取该字段自行裁决
- `drop`：后续副本在分发入口直接丢弃
- **at 点名优待**：`message` 段的 mention 目标命中接收账户自身身份（`self.user_id` / `self.account_id`）的副本不参与关联（`mark` / `drop` 均豁免）——被点名的账户必定收到自己的事件，`drop` 不会误伤 @ 驱动的多账户模块；@ 消息可能在多个账户各分发一次，@ 驱动模块用 `on_at_message` 条件天然只响应一次

#### 会话账户绑定（精确归属声明）

内容级关联靠启发式判定"谁先到谁赢"；需要**精确声明会话归属**时，用 `ErisPulse.framework.session_accounts` 配置把会话绑定到唯一账户：

```toml
[ErisPulse.framework.session_accounts.snowluma]
"group:643319481" = "1325859446"   # 推荐前缀键：会话类型:会话ID → 归属账户 bot_id
"643319481" = "1325859446"         # 裸键兼容写法：匹配该会话 ID 的全部会话类型
```

> 前缀键隔离同数值的异类型会话（群 `group:123` 与私聊 `user:123` 互不影响）；裸键是兼容写法，绑定后该会话 ID 的群聊与私聊一并归属。

- 绑定**独立于 `cross_account_policy` 生效**（配置绑定即等于为该会话开启去重）：归属账户的事件照常分发，其他账户副本在分发入口丢弃
- **at 点名优待同样生效**：被 @ 的非归属账户副本仍放行
- 绑定实时读配置，热更新生效；未配置绑定的会话完全不受影响
- 适用于「单会话多账户只想让一个账户响应」的部署：比内容级关联更精确，无 3 秒窗口与内容比对的启发式误差

`multi_receipt` 为框架注入的可选字段，适配器 Converter 不产出也不消费；策略默认 `off` 时事件结构与既有契约完全一致。

#### 三层去重机制分工

| 机制 | 配置 | 拦截什么 | 判定依据 |
|------|------|----------|----------|
| 事件幂等去重 | `ErisPulse.framework.event_dedupe`（默认开） | 同一事件 id 的重连重推（同连接） | 事件 `id` |
| 本号回声过滤 | `ErisPulse.event.message.ignore_self`（默认开） | 接收账户自己的消息（发送者 == 接收账户） | `self.user_id` vs `user_id` |
| 跨账户重复受理 | `ErisPulse.framework.cross_account_policy`（默认 `off`，`drop` 启用） | **同一物理消息经其它账户的副本**——多账户同群时 bot A 发言、bot B 也收到一份（mention 命中本账户的副本豁免） | 内容级关联（同平台 + 同会话 + 同发送者 + 同内容，短窗口），键不含 self_id |

**典型场景——多账户同群复读**：bot A 发言，同群的其他账户（bot B）也会收到一份，复读类模块看到同一内容出现两次。启用 `cross_account_policy = "drop"` 后，后续账户的副本在分发入口丢弃，任何模块至多看到一次。**例外：at 点名消息**——被 @ 的账户副本始终放行（@ 驱动模块依赖它响应），其余账户副本照常去重。

与 `ignore_self` 的语义正交，两者组合决定可见次数：

| 组合 | 复读模块看到 bot A 的消息 |
|------|--------------------------|
| `drop` + `ignore_self = true`（默认） | 0 或 1 次（先到副本若经 A 自身连接则被 ignore_self 拦截）——**永不 2 次** |
| `drop` + `ignore_self = false` | 恒定恰好 1 次 |

> 不建议把 `ignore_self` 的语义扩展为「排除本机全部账户」：该判定依赖接收事件的 `self.user_id`（绑定未建立的窗口期会失效，见上文「运行期识别与持久化」），而跨账户关联是内容级判定，不依赖 self 信息；且「逐账户接收」是跨账户日志 / 同步类模块的既有依赖，收窄语义属于隐式破坏。跨账户去重交给 `cross_account_policy`。

### 转换器示例

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """将平台原生事件转换为 OneBot12 标准格式"""
        if not isinstance(raw_event, dict):
            return None
        
        # 生成事件 ID
        event_id = raw_event.get("event_id") or str(uuid.uuid4())
        
        # 转换时间戳
        timestamp = raw_event.get("timestamp")
        if timestamp and timestamp > 10**12:
            timestamp = int(timestamp / 1000)
        else:
            timestamp = int(timestamp) if timestamp else int(time.time())
        
        # 转换事件类型
        event_type = self._convert_type(raw_event.get("type"))
        detail_type = self._convert_detail_type(raw_event)
        
        # 构建标准事件
        onebot_event = {
            "id": str(event_id),
            "time": timestamp,
            "type": event_type,
            "detail_type": detail_type,
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": raw_event.get("type", "")
        }
        
        return onebot_event
```

## 连接管理

### start() 的两种正确写法

客户端模式的适配器（WebSocket 客户端、HTTP 轮询等）需要在 `start()` 里拉起一个
常驻连接循环。框架支持两种写法，**都正确，但只能二选一**：

**写法一：spawn-返回式（推荐）**——经 `spawn_client_loop()` 把循环调度为归属本平台
的后台任务，`start()` 立即返回：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # 循环任务归属 self._platform：shutdown 时框架自动取消
        self.spawn_client_loop(self._connect_loop())
        # start 到这里就结束——"启动即成功"，连接失败由循环内重试

    async def _connect_loop(self):
        while True:
            try:
                await self._connect_and_receive()   # 断开抛异常 → 下方退避
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)              # 循环内自行退避重连
```

**写法二：常驻式**——`start()` 直接 `await` 连接循环，永不返回：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        await self._connect_loop()   # 常驻不返回；循环抛异常 = start 失败
```

两种写法的差异与共同点：

| | spawn-返回式 | 常驻式 |
|---|---|---|
| `start()` 返回时机 | 拉起循环后立即返回 | 连接循环退出/失败时（框架按退避策略重试） |
| 连接失败处理 | 循环内自行捕获退避 | 异常上抛，交给框架的重试链 |
| 适用场景 | 需要快速返回启动确认（多连接、注册路由后还要拉起其它任务） | "连接即启动"语义的简单实现 |

`spawn_client_loop(coro, *, name="client_loop")` 是写法一的调度入口：任务按
`self._platform` 归属登记，适配器 `shutdown()` 时框架按归属自动取消，无需自己
管理任务句柄；循环内未捕获的异常会自动留痕（预期的断连重连请在循环内自行捕获）。

> **唯一错误写法是混用**：spawn 之后又 `await` 同一个循环——这会让 `start()`
> 失去立即返回语义，任务取消路径也会变得不可预测。

### 连接模式半成品基类

上一节的两种写法之外，最常见的三类连接模式框架直接提供了「半成品」基类
（`ErisPulse.Core.Bases.adapter_patterns`，根包可直接导入）：`start` / `shutdown`
的生命周期编排全部由基类完成，子类只实现业务钩子。

#### PollingAdapter（HTTP 轮询型）

适用于「客户端定时拉取事件」的平台（Telegram getUpdates 型）。基类以
spawn-返回式拉起常驻轮询循环，拉取失败自动留痕并指数退避（基数 1 秒、上限
60 秒，成功后归零；常量 `POLLING_ADAPTER_BACKOFF_BASE_SECS` /
`POLLING_ADAPTER_BACKOFF_MAX_SECS` 可在 `Core/constants.py` 调整）：

```python
from ErisPulse import PollingAdapter

class MyAdapter(PollingAdapter):
    # 轮询间隔默认 5 秒；ConfigClass 声明 poll_interval 字段后以配置值为准（热更新生效）
    poll_interval = 5.0

    async def fetch_events(self):
        """拉一批平台原生事件（异常由基类统一退避，无需 try/except）"""
        resp = await self.sdk.client.get(f"{self.cfg.endpoint}/getUpdates")
        data = await resp.json()
        return data.get("result", [])

    def convert_one(self, raw):
        """单条原生事件转 OneBot12；返回 None 跳过"""
        return self.converter.convert(raw)

    async def call_api(self, endpoint: str, **params):
        ...  # 与普通适配器相同
```

最小实现面：`fetch_events` / `convert_one` / `call_api`。`start()` 拉起循环后立即
返回；`shutdown()` 无需子类处理（轮询循环按 owner 归属自动取消）。

#### WebhookAdapter（HTTP 回调型）

适用于「平台主动推送回调」的平台。基类的 `start()` 在框架 router 上注册接收路由
（最终路径 `/{平台名}/webhook`，POST 方法），注册包在 `owner_scope` 中——适配器
卸载时按 owner 自动清理，无需手动注销：

```python
from ErisPulse import WebhookAdapter

class MyAdapter(WebhookAdapter):
    def verify_request(self, request) -> bool:
        """可选钩子：回调校验（默认放行；返回 False 时基类以 403 回绝）"""
        cfg = self.cfg
        if not cfg.token:
            return True
        auth = request.headers.get("authorization", "")
        return auth == f"Bearer {cfg.token}"

    def convert(self, payload):
        """回调载荷转 OneBot12；返回 None 跳过"""
        return self.converter.convert(payload)

    async def call_api(self, endpoint: str, **params):
        ...  # 与普通适配器相同
```

最小实现面：`convert` / `call_api`（`verify_request` 可选）。回调地址经
`sdk.adapter.get_connection_info(platform)` 查询后填到平台后台；校验失败的请求
返回 403、载荷解析失败返回 400、正常返回 `{"status": "ok"}`。

#### AccountAdapter（按账户组织的连接型）

适用于「每个机器人账户各自建立连接」的平台（Telegram / Discord / Kook 型，
无论底层是长连接还是长轮询）。每个启用的账户对应一条连接与一个接收任务：

```python
from ErisPulse import AccountAdapter

class MyAdapter(AccountAdapter):
    def account_ready(self, account) -> bool:
        """可选钩子：账户是否具备启动条件；返回 False 时留痕并跳过"""
        return bool(account.config.token)

    async def open_account(self, account):
        """为账户建连：登录、探测 bot_id、上报上线。抛出异常表示本次建连失败"""
        me = await self.call_api("/me", _account=account)
        account.set_bot_id(str(me["id"]))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        """在连接上接收事件；连接断开时返回或抛出异常即可，不写重试"""
        while True:
            for raw in await self.call_api("/events", _account=account):
                event = self.converter.convert(raw)
                if event is not None:
                    await account.emit(event)

    async def close_account(self, account):
        """可选钩子：账户收尾（关闭账户级连接）"""
        ...

    async def call_api(self, endpoint: str, **params):
        ...  # 与普通适配器相同；_account_id 取发送侧 DSL 传入的账户
```

最小实现面：`open_account` / `run_account` / `call_api`（`account_ready` /
`close_account` 可选）。`start()` / `shutdown()` 无需子类实现。

基类负责的部分：

- **重连**：`run_account` 返回或抛出异常后，按指数退避重新调用 `open_account`
  与 `run_account`（基数 1 秒、上限 60 秒；连接保持超过 30 秒后断开视为正常
  断线，退避归零；常量 `ACCOUNT_ADAPTER_RECONNECT_*` / `ACCOUNT_ADAPTER_STABLE_SECS`）
- **下线上报**：账户任务结束时上报 `disconnect`；`open_account` 未成功的重试不上报
- **事件所属账户**：`account.emit(event)` 补全事件的 `platform`（取适配器注册的
  平台名，覆盖转换器填写的值）与 `self`（`self.user_id` 取经 `account.set_bot_id()`
  登记的 bot_id，`self.account_id` 取账户名；事件自带的 `self` 值保留）。转换器
  不需要填写 `self`
- **账户状态**：`adapter.account_states()` 返回 `{账户名: 状态}`，状态为
  `connecting` / `online` / `reconnecting` / `offline` / `failed`（对应根包导出的
  `ACCOUNT_CONNECTING` 等常量）

平台自身的事件（含机器人自己发出的消息）由转换器原样转换后提交，是否响应由
框架入口按 `ErisPulse.event.message.ignore_self` 统一判定，适配器不做过滤。
平台不推送机器人自身消息的，模块不会收到这类事件——需要监听机器人自身消息
的模块须自行确认所用平台是否支持。

#### 四种模式怎么选

| 平台协议 | 继承 | 脚手架 |
|---|---|---|
| 平台连过来（WebSocket 服务端） | `BaseAdapter` | `epsdk create adapter`（默认 ws-server） |
| 我们去拉（HTTP 轮询） | `PollingAdapter` | `epsdk create adapter --template polling` |
| 平台推过来（HTTP 回调） | `WebhookAdapter` | `epsdk create adapter --template webhook` |
| 每个账户各自连接（长连接 / 长轮询） | `AccountAdapter` | `epsdk create adapter --template account` |

完整可运行示例见仓库 `examples/example-adapter/`（ws-server）、
`examples/example-adapter-polling/`、`examples/example-adapter-webhook/`、
`examples/example-adapter-account/`。

### WebSocket 连接

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """注册 WebSocket 路由"""
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler,
            auth_handler=self._auth_handler
        )
    
    async def _ws_handler(self, websocket):
        """WebSocket 连接处理器"""
        self.connection = websocket
        
        try:
            while True:
                data = await websocket.receive_text()
                onebot_event = self.convert(data)
                if onebot_event:
                    await self.emit_event(onebot_event)
        except WebSocketDisconnect:
            self.logger.info("连接已断开")
        finally:
            self.connection = None
    
    async def _auth_handler(self, websocket) -> bool:
        """WebSocket 认证"""
        token = websocket.query_params.get("token")
        return token == "valid_token"
```

### WebHook 连接

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        """注册 WebHook 路由"""
        router.register_http_route(
            module_name="myplatform",
            path="/webhook",
            handler=self._webhook_handler,
            methods=["POST"]
        )
    
    async def _webhook_handler(self, request):
        """WebHook 请求处理器"""
        data = await request.json()
        onebot_event = self.convert(data)
        if onebot_event:
            await self.emit_event(onebot_event)
        return {"status": "ok"}
```

> 纯回调型平台不必手写上面这套注册/校验/清理编排——直接继承
> [`WebhookAdapter` 半成品基类](#连接模式半成品基类)，只实现 `convert`
> （可选覆写 `verify_request`）即可。

> **路由信息查询**：适配器注册的路由（HTTP、WebSocket、SSE）可以通过 `sdk.adapter.get_connection_info(platform)` 和 `sdk.router.get_module_urls(module_name)` 查询完整连接地址（包含 `base_url` + 路径）。详见 [适配器开发入门 - 连接信息与路由发现](getting-started.md#9-连接信息与路由发现) 和 [SSE 支持](getting-started.md#10-sse-server-sent-events-支持)。

## API 响应标准

框架提供 `make_response()` 和 `make_error()` 方法构造标准化响应，无需手动构建响应字典。

### 成功响应

```python
async def call_api(self, endpoint: str, **params):
    try:
        raw_response = await self._platform_api_call(endpoint, **params)
        
        return self.make_response(
            data=raw_response.get("data"),
            message_id=raw_response.get("data", {}).get("message_id", ""),
            raw=raw_response,
        )
    except Exception as e:
        return self.make_error(message=str(e), raw=None)
```

### 手动构造响应（旧版方式仍然兼容）

```python
async def call_api(self, endpoint: str, **params):
    return {
        "status": "ok",
        "retcode": 0,
        "data": {...},
        "message_id": "msg_id",
        "message": "",
        "myplatform_raw": raw_response
    }
```

## 多账户支持

### 声明式配置（推荐）

使用 `AccountConfigClass` 声明配置类后，框架自动管理多账户加载、校验和模板生成：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

@dataclass
class MyBotConfig(BotAccountConfig):
    bot_id: str = field(default="", metadata={"description": "Bot ID", "required": True})
    token: str = field(default="", metadata={"description": "Token", "required": True, "secret": True})

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            self.logger.info(f"启动账户 {name}: {account.bot_id}")
            await self._connect(name, account)
    
    async def call_api(self, endpoint: str, account_id: str | None = None, **params):
        name, account = self._resolve_account(account_id)
        # 使用 account.token, account.bot_id 等字段
```

### 账户配置文件

```toml
[MyAdapter.accounts.account1]
bot_id = "bot_001"
token = "token1"
enabled = true

[MyAdapter.accounts.account2]
bot_id = "bot_002"
token = "token2"
enabled = true
```

### 指定账户发送

```python
# 使用 Using 方法指定账户
my_adapter = adapter.get("myplatform")

# 通过事件中的 self.user_id（推荐，最通用）
await my_adapter.Send.Using(event["self"]["user_id"]).To("user", "123").Text("Hello")

# 通过账户名
await my_adapter.Send.Using("account1").To("user", "123").Text("Hello")
```

### 事件的账户标识与 Using 的关系

框架的事件回复机制会自动从事件的 `self` 字段提取账户标识（优先 `account_id` 代位，否则 `user_id`），注入 `Using` 后发送。适配器开发者需确保 Converter 产出的账户标识能与账户配置匹配（账户名或 `bot_id` 等字段）。

**框架注入行为**：

```python
# 框架提取账户标识的逻辑（account_id 代位优先，user_id 兜底）
account = self.get("self", {}).get("account_id", "") or self.get("self", {}).get("user_id", "")

# 仅在标识非空时注入 Using
if account:
    send_chain = send_chain.Using(account)
```

> **关键点**：即使适配器只使用一个 Bot 配置，只要 Converter 正确设置了账户标识，框架就会将其注入 `Using`。适配器需确保该标识与 `AccountConfigClass` 中的账户名或 `bot_id` 等字段一致，从而解析到正确账户。标识为空时框架不注入 `Using`，此时发送按未指定账户处理——回落第一个启用的账户。

显式传入的 `account_id` 无法解析时，框架记录 WARNING 并回退到第一个启用账户；WARNING 中的 `platform` / `account_id` / `account` 可用于定位未归属到账户的事件来源。

**事件分发链内的自动绑定**：处理事件的链路内调用发送方法时**无需显式 `Using()`**——框架在事件分发入口把触发事件的账户标识注入调用上下文，`Send` / `Api` / `Request` 链路未显式指定账户时据此兜底绑定（显式 `Using()` 永远优先；定时器 / 启动任务等无事件上下文场景维持默认账户语义）。事件链自动绑定需要 ErisPulse **2.12+**。

> 事件 `self.user_id` / `self.account_id` 代位的产出契约见[事件转换标准](../../standards/event-conversion.md)；该字段恒定存在是账户解析回退语义的前提——缺失时回落第一个启用账户，多账户下即「从默认账户发出」。

## 错误处理

### 连接重试

```python
import asyncio

class MyAdapter(BaseAdapter):
    async def start(self):
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                await self._connect_to_platform()
                break
            except Exception as e:
                retry_count += 1
                if retry_count < max_retries:
                    wait_time = min(60 * (2 ** retry_count), 600)
                    self.logger.warning(f"连接失败，{wait_time}秒后重试")
                    await asyncio.sleep(wait_time)
                else:
                    raise
```

### API 错误处理

```python
async def call_api(self, endpoint: str, **params):
    try:
        # 推荐使用 SDK 内置客户端
        from ErisPulse.Core import client
        from ErisPulse.Core.Bases.errors import ClientError, ClientTimeoutError
        resp = await client.post(
            f"https://api.platform.com/{endpoint}",
            json=params,
            max_retries=2,
        )
        response = await resp.json()
        return self._standardize_response(response)
    except ClientTimeoutError:
        self.logger.error(f"请求超时: {endpoint}")
        return self._error_response("请求超时", 32000)
    except ClientError as e:
        self.logger.error(f"网络错误: {e}")
        return self._error_response("网络请求失败", 33000)
    except Exception as e:
        self.logger.error(f"未知错误: {e}")
        return self._error_response(str(e), 34000)
```

> **向后兼容**：直接使用 `aiohttp.ClientSession` 的旧适配器代码不受影响，仍然可以捕获 `aiohttp.ClientError`。两种方式可以共存。推荐新代码使用 `sdk.client` + ErisPulse 异常体系。

## Bot 状态管理

AdapterManager 内置了 Bot 状态追踪系统，自动维护所有已注册 Bot 的在线状态、活跃时间和元信息。

### 自动发现机制

当适配器通过 `adapter.emit()` 发送事件时，框架会自动检查事件中的 `self` 字段：

- **meta 事件**：根据 `detail_type` 执行对应操作（connect 注册/断开标记离线/heartbeat 更新活跃时间）
- **普通事件**（message/notice/request）：自动发现 Bot 并更新活跃时间

```python
# 所有包含 self 字段的事件都会触发自动发现
await self.emit_event({
    "type": "message",
    "platform": "myplatform",
    "self": {"platform": "myplatform", "user_id": "bot123"},
    # ...
})
# Bot "bot123" 已自动注册（如果首次出现）并更新活跃时间
```

### Meta 事件类型

| `detail_type` | 说明 | 框架行为 |
|---|---|---|
| `connect` | Bot 连接 | 注册 Bot 并触发 `adapter.bot.online` 生命周期事件 |
| `disconnect` | Bot 断开 | 标记 Bot 离线并触发 `adapter.bot.offline` 生命周期事件 |
| `heartbeat` | Bot 心跳 | 更新 Bot 活跃时间和元信息 |

### 适配器发送 Meta 事件

发送方式（`emit_meta()` 一行发送、心跳事件与手动构造格式）见 [适配器最佳实践 - Bot 状态管理与 Meta 事件](best-practices.md#bot-状态管理与-meta-事件)。

### `self` 字段扩展信息

`self` 字段除必需的 `platform` 和 `user_id` 外，还支持以下可选字段：

| 字段 | 说明 |
|---|---|
| `user_name` | Bot 用户名 |
| `nickname` | Bot 昵称 |
| `avatar` | Bot 头像 URL |
| `account_id` | 多账户标识 |

### Bot 状态查询

查询 API（`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`）见 [适配器系统 API - Bot 状态管理](../../api-reference/adapter-system.md#bot-状态管理)。

### 监听 Bot 生命周期

`adapter.bot.online` / `adapter.bot.offline` 生命周期事件表与监听示例见 [适配器系统 API - Bot 状态管理](../../api-reference/adapter-system.md#bot-状态管理)。



### SendDSL 详解

# SendDSL 详解

> [!TIP]
> **什么时候需要读这篇**：适配器开发路径内必读（发送 DSL）。不需要则跳过，不影响其它功能的使用。


SendDSL 让消息发送串成一条链完成：指定目标、@ / 回复、重试 / 超时 / 延迟、批量发送，一行链式调用搞定。本篇覆盖发送方法、修饰方法、发送规则与发送链路的内部机制。

## 基本调用方式

### 1. 指定类型和ID

```python
await adapter.Send.To("group", "123").Text("Hello")
```

### 2. 仅指定ID

```python
await adapter.Send.To("123").Text("Hello")
```

### 3. 指定发送账号

```python
await adapter.Send.Using("bot1").Text("Hello")
```

### 4. 组合使用

```python
await adapter.Send.Using("bot1").To("group", "123").Text("Hello")
```

## 方法链

```mermaid
flowchart LR
    A["Using / Account<br/>（选发送账号，可选）"] --> B["To<br/>（选目标类型与 ID）"]
    B --> C["修饰方法<br/>At / Reply / Expire / ForMember 等"]
    C --> D["发送方法<br/>Text / Image / Voice / Video / File / Location / Raw_ob12"]
    D --> E["返回 asyncio.Task"]
```

## 发送方法

所有发送方法返回 `asyncio.Task` 对象。

### 基本方法（基类内置）

以下标准方法已由 `SendDSL` 基类内置实现，适配器子类无需重复实现即可直接使用，且 IDE 能补全。文本 / 位置直接委托 `Raw_ob12`；媒体四方法经媒体中间层（见下节）。

| 方法名 | 说明 | 返回值 |
|--------|------|---------|
| `Text(text: str)` | 发送文本消息 | `asyncio.Task` |
| `Image(file: bytes \| str)` | 发送图片 | `asyncio.Task` |
| `Voice(file: bytes \| str)` | 发送语音（OneBot12 `audio` 段） | `asyncio.Task` |
| `Video(file: bytes \| str)` | 发送视频 | `asyncio.Task` |
| `File(file: bytes \| str, filename: str = None)` | 发送文件 | `asyncio.Task` |
| `Location(latitude: float, longitude: float, title: str = "", content: str = "")` | 发送位置消息（OneBot12 `location` 段） | `asyncio.Task` |

### 媒体源与文件映射边界

`Image` / `Voice` / `Video` / `File` 的 `file` 接受四种源：URL、本地路径、二进制、`ep:` 框架 file_id（`sdk.file` 或 `upload_file` 兜底签发）。

文件子系统只持有 **id 到具体资源的映射**（store / resolve），不参与发送编排：

1. 基类默认发 `data.file` 直传扩展段；`ep:` 源经 `sdk.file.resolve` 归一为本地资源后入段
2. `ep:` 解析失败返回 `10001` 失败响应、不发起发送；URL / 路径 / 二进制原样透传
3. 上传与平台媒体语义归适配器：要发 OB12 基线 `file_id` 资源段的适配器自行实现 `upload_file` 与转换器消费，或覆盖标准发送方法

业务代码不接触平台 file_id：平台 id 只在签发它的适配器域内有效，`ep:` id 只在框架域内有效。

适配器可覆盖单个标准方法以提供平台特定逻辑：

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs):
        # 必须实现
        ...

    # 可选：覆盖 Text 以提供平台特定逻辑
    # def Text(self, text: str):
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 协议方法

| 方法名 | 说明 | 返回值 | 是否必须 |
|--------|------|---------|---------|
| `Raw_ob12(message)` | 发送 OneBot12 格式消息 | `asyncio.Task` | **必须实现** |

> **重要**：`Raw_ob12` 是适配器的核心方法，**必须实现**。它是反向转换（OneBot12 → 平台）的统一入口。未实现时基类会记录 error 日志并返回标准错误响应（`status: "failed"`, `retcode: 10002`）。标准方法（`Text`、`Image` 等）默认委托给 `Raw_ob12`。

### 平台特有方法

适配器可在 `Send` 子类中添加平台特有的发送方法（会被 `event.supports()` / `event.available_methods()` 识别）：

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs): ...

    # 平台特有方法
    def Sticker(self, sticker_id: str):
        return self.Raw_ob12([{"type": "sticker", "data": {"id": sticker_id}}])
```

## 修饰方法

修饰方法返回 `self` 以支持链式调用。

### At 方法

```python
# @单个用户
await adapter.Send.To("group", "123").At("456").Text("你好")

# @多个用户
await adapter.Send.To("group", "123").At("456").At("789").Text("你们好")
```

### AtAll 方法

```python
# @全体成员
await adapter.Send.To("group", "123").AtAll().Text("大家好")
```

### Reply 方法

```python
# 回复消息
await adapter.Send.To("group", "123").Reply("msg_id").Text("回复内容")
```

### 组合修饰

```python
await adapter.Send.To("group", "123").At("456").Reply("msg_id").Text("回复@的消息")
```

### 平台专有修饰方法

除了内置的 `At`/`AtAll`/`Reply`，适配器可以定义**平台专有的修饰方法**。这类方法**只需返回 `self`**，无需任何装饰器——框架会自动识别：

- 返回 `self`（SendDSL 实例）→ 修饰方法，不触发发送包装/生命周期事件，链式继续
- 返回 `Task`/`Awaitable` → 发送方法

```python
class Send(SendDSL):
    def Raw_ob12(self, message, **kwargs): ...

    # 修饰方法：返回 self，不发送
    def Expire(self, seconds: int):
        self._expire = seconds
        return self

    def ForMember(self, user_id: str):
        self._member = user_id
        return self

    # 发送方法：返回 Task，依赖修饰方法设置的状态
    def Board(self, content: str, **kwargs):
        return self.Raw_ob12([{"type": "board", "data": {"text": content}}])
```

使用：

```python
# 修饰方法可连续链式叠加
await adapter.Send.To("group", "big").Expire(3600).ForMember("114").Board("看板内容")
```

## 在 Event 包装类中使用修饰方法

> [!NOTE]
> `reply(via=)` 与 `event.send_chain()` 本特性需要 ErisPulse **2.7.0+**。

`event.reply()` 默认只暴露 `at_sender`/`at_users`/`at_all`/`quote` 等内置修饰参数。要使用平台专有修饰方法，有两种方式：

### 方式一：reply() 的 via 参数

适合少量、已知的修饰方法：

```python
await event.reply("看板内容", method="Board",
                  via=[("Expire", 3600), ("ForMember", "114514")])
```

`via` 是一个列表，每个元素可为：

| 形式 | 等价链式调用 |
|------|-------------|
| `"Name"` | `.Name()` |
| `("Name", arg1, arg2)` | `.Name(arg1, arg2)` |
| `("Name", (arg1,), {kw: val})` | `.Name(arg1, kw=val)` |

### 方式二：event.send_chain()

适合**连续多个修饰方法**或**无内容参数的动作型方法**（如撤回、删除）。`send_chain()` 返回已配置好 `To`/`Using` 的发送链，可自由追加任意修饰方法和发送方法：

```python
# 平台专有修饰方法 + 看板发送
await event.send_chain().Expire(3600).Board("一小时后过期")

# 连续多个修饰方法
await (event.send_chain()
       .Expire(3600)
       .ForMember("114514")
       .Board("看板内容", content_type="markdown"))

# 内置修饰方法同样可用
await event.send_chain().At("123").Reply("msg_id").Text("hi")

# 无内容参数的动作型方法
await event.send_chain().DismissBoard()
```

> `send_chain()` 返回的是完整的 SendDSL 实例，因此**所有链式特性都可用**——不仅是修饰方法，还包括发送规则和批量构建：

```python
# 发送规则：重试 + 超时 + 成功回调
await (event.send_chain()
       .Retry(3).Timeout(10)
       .Hook(lambda r: print("发送成功"))
       .Text("可靠发送"))

# 延迟发送 + 平台修饰 + 看板
await event.send_chain().Defer(5).Expire(3600).Board("延迟看板")

# 批量构建模式
results = await (event.send_chain()
                 .Build()
                 .Text("第一句").Image("pic.jpg").Text("第二句")
                 .send_all())
```

## 账户管理

### Using 方法

`Using()` 用于指定发送消息的账户。传入的标识符按以下优先级匹配到具体账户（解析由框架自动完成）：

1. **账户名** — 配置中的键名（如 `"default"`、`"bot1"`）
2. **`bot_id` 字段** — 账户配置中的 `bot_id` 字段（运行期由适配器回填，通常即机器人的 `self.user_id`）
3. **任意 str 字段** — 配置中其他字符串字段
4. **兜底** — 第一个启用的账户

```python
# 使用账户名
await adapter.Send.Using("account1").To("user", "123").Text("Hello")

# 使用 bot_id（通常即事件中的 self.user_id）
await adapter.Send.Using("bot_123").To("user", "123").Text("Hello")
```

> 处理事件的链路内未显式 `Using()` 时，框架自动绑定触发事件的账户（见[无感语法糖](#无感语法糖)）；定时器 / 启动任务等无事件上下文场景走默认账户。

### Account 方法

`Account` 方法与 `Using` 等价：

```python
await adapter.Send.Account("account1").To("user", "123").Text("Hello")
```

## 异步处理

### 不等待结果

```python
# 消息在后台发送
task = adapter.Send.To("user", "123").Text("Hello")

# 继续执行其他操作
# ...
```

### 等待结果

```python
# 直接 await 获取结果
result = await adapter.Send.To("user", "123").Text("Hello")
print(f"发送结果: {result}")

# 先保存 Task，稍后等待
task = adapter.Send.To("user", "123").Text("Hello")
# ... 其他操作 ...
result = await task
```

## 发送规则系统

SendDSL 内置了一套发送规则装饰器，通过链式方法附加规则，在最终发送时统一应用。规则覆盖常见的生产场景：超时控制、失败重试、成功回调、延迟发送、优先级丢弃、进度监控。

规则方法**返回 self**（与 At/AtAll/Reply 一样），必须放在发送方法（Text/Image 等）之前调用。规则会随 `To`/`Using`/`Account` 创建的新实例传播。

### 规则方法一览

| 方法 | 说明 |
|--------|------|
| `.Hook(callback)` | 发送成功后执行的回调（可多次调用，按顺序执行） |
| `.Retry(times=1)` | 失败自动重试 N 次（含首次共 N+1 次） |
| `.Timeout(seconds)` | 单次发送超时，超时取消当前尝试（可与 Retry 叠加） |
| `.Defer(seconds=1.0)` | 延迟发送（进程内定时，不持久化） |
| `.Priority(level, drop_if_busy=False)` | 设置优先级；积压时可丢弃 |
| `.OnProgress(callback)` | 各阶段进度回调（传入 `SendContext`） |
| `.OnError(callback)` | 最终失败时的错误回调（仅触发一次） |

### 发送成功后执行逻辑（Hook）

```python
# 同步回调
await (adapter.Send.To("user", "123")
       .Hook(lambda r: print(f"发送成功，消息ID: {r['message_id']}"))
       .Text("你好"))

# 异步回调
async def deduct_points(result):
    await db.update(user_id="123", points=-1)

await adapter.Send.To("user", "123").Hook(deduct_points).Text("扣积分")
```

Hook 仅在发送最终成功（含重试成功）时执行；失败、超时、取消不触发。

### 失败自动重试（Retry）

```python
# 首次失败后重试 2 次，共 3 次尝试
result = await adapter.Send.To("user", "123").Retry(2).Text("带重试")
```

重试触发条件：发送抛出异常、发送超时、发送返回 `status == "failed"` 的响应。

### 超时自动取消（Timeout）

```python
# 单次发送超过 10 秒则取消
await adapter.Send.To("user", "123").Timeout(10).Text("带超时")

# 超时 + 重试：每次尝试 10 秒，最多 3 次
await adapter.Send.To("user", "123").Timeout(10).Retry(2).Text("超时重试")
```

### 进度监控（OnProgress / OnError）

```python
def on_progress(ctx):
    print(f"阶段: {ctx.stage}, 尝试: {ctx.attempt + 1}/{ctx.max_attempts}, 耗时: {ctx.elapsed:.2f}s")
    if ctx.stage == "failed":
        print(f"  错误: {ctx.error!r}")

async def on_error(ctx):
    await notify_admin(f"发送给 {ctx.target_id} 失败: {ctx.error!r}")

await (adapter.Send.To("user", "123")
       .Retry(3).Timeout(10)
       .OnProgress(on_progress)
       .OnError(on_error)
       .Text("监控"))
```

`SendContext` 包含的字段：`task_id`、`platform`、`method`、`target_type`、`target_id`、`bot_id`、`stage`、`attempt`、`max_attempts`、`started_at`、`finished_at`、`elapsed`、`error`、`result`、`extra`。

`stage` 可能的值：`pending`、`sending`、`retrying`、`success`、`failed`、`timeout`、`cancelled`、`dropped`。

### 延迟发送（Defer）

```python
# 5 秒后发送
await adapter.Send.To("user", "123").Defer(5).Text("迟到消息")
```

> 注意：延迟为进程内定时，进程重启会丢失，不提供持久化。

### 优先级与积压丢弃（Priority）

```python
# 低优先级消息，队列积压时自动丢弃
result = await (adapter.Send.To("user", "123")
               .Priority(-1, drop_if_busy=True)
               .Text("可放弃的通知"))
# 若被丢弃，result["status"] == "failed"
```

`drop_if_busy` 启用后，当在途发送任务数超过阈值（默认 64）时直接放弃本次发送。可通过 `.PriorityThreshold(n)` 调整全局阈值。

### 规则组合与后台执行

```python
# 不阻塞主流程，规则照样生效
task = (adapter.Send.To("user", "123")
        .Hook(lambda r: print("发送成功！"))
        .Retry(3)
        .Timeout(10)
        .OnProgress(on_progress)
        .Text("你好"))

# 继续执行其他操作
await handle_next_action()
```

### 规则传播

规则随 `To`/`Using`/`Account` 创建的新实例传播，避免链式调用中规则丢失：

```python
# 规则在 To 之前设置，也会传播到 To 创建的实例
builder = adapter.Send.Retry(3).Timeout(10)
send = builder.To("user", "123")  # send 仍携带 Retry(3) 和 Timeout(10)
await send.Text("hi")
```

多个实例的规则相互独立（hooks 列表深拷贝）。

## 批量构建模式（Build）

除单发模式外，SendDSL 还支持批量构建模式：一条链路中写多个发送方法，最后统一执行。适用于“一口气发多条消息”的场景。批量中的每条消息都经与单发相同的标准出站链路（作用域出站判定、影子拦截、`message.sending` / `message.sent`、消息事务回执）。

### 进入构建模式

在发送方法之前调用 `.Build()`，返回 `SendBuilder`。此后发送方法（Text/Image 等）不再立即执行，而是累积为发送意图：

```python
results = await (adapter.Send.To("user", "123")
                 .Build()                    # 进入构建模式
                 .Text("第一句")
                 .Image("pic.jpg")
                 .Text("第二句")
                 .send_all())                 # 统一执行
# results = [Text结果, Image结果, Text结果]
```

`.send_all()` 返回 `asyncio.Task`，await 后得到结果列表（按意图顺序）。

### 并行与串行

默认**并行**执行（并发发送，总耗时约等于最慢的一条）。需要保证消息到达顺序时调用 `.Sequential()`：

```python
# 串行：按顺序依次发送
await (adapter.Send.To("group", "456")
       .Build()
       .Sequential()
       .Text("先发这个").Text("再发这个")
       .send_all())

# 并行（默认，可显式调用）
await (adapter.Send.To("group", "456")
       .Build()
       .Parallel()
       .Text("并发1").Text("并发2")
       .send_all())
```

`.Concurrency(n)` 限制并行时的在途条数（`<= 0` 不限），`.Interval(seconds)` 让任意两次发送的启动时间相差不少于该间隔——群发时按平台限流控制节奏：

```python
await (adapter.Send.ToMany()
       .To("group", "1").To("group", "2").To("group", "3")
       .Concurrency(2)             # 最多 2 条在途
       .Interval(0.5)              # 相邻两次发送至少间隔 0.5 秒
       .Text("公告")
       .send_all())
```

### 失败继续与重试

批量执行采用**失败继续**策略：某条失败不会中断其他条的发送。配合 `.Retry()` 时，失败的条目会自动重试（重试作用于单条，不是重试整批）：

```python
await (adapter.Send.To("user", "123")
       .Build()
       .Retry(2)                       # 每条各自重试 2 次
       .Text("可能失败的").Image("也可能失败的")
       .send_all())
```

`.FailFast()` 切换为**失败即停**：出现失败后不再发送剩余条目（在途的发送等待完成），跳过条数记于 `BatchContext.extra["skipped"]`。

### 整批规则与回调

规则统一作用于整批：

| 方法 | 说明 |
|--------|------|
| `.Timeout(seconds)` | 每条发送的单次超时 |
| `.Retry(times)` | 每条发送各自重试（失败继续） |
| `.Defer(seconds)` | 延迟整批发送 |
| `.Concurrency(n)` | 并行时同时在途的发送上限（`<= 0` 不限，仅并行模式生效） |
| `.Interval(seconds)` | 相邻两次发送的启动间隔（`<= 0` 不限，并行模式同样生效） |
| `.FailFast()` | 出现失败后不再发送剩余条目 |
| `.Hook(callback)` | 整批全部成功后触发，接收 `results` 列表 |
| `.OnError(callback)` | 批次存在失败时触发，接收 `BatchContext` |
| `.OnProgress(callback)` | 每条完成时触发，接收 `BatchContext` |

```python
def on_progress(ctx):
    print(f"进度: {ctx.completed}/{ctx.total}, 成功 {ctx.succeeded}, 失败 {ctx.failed}")

async def on_error(ctx):
    print(f"批次有 {ctx.failed} 条失败")

results = await (adapter.Send.To("user", "123")
               .Build()
               .Retry(2).Timeout(10)
               .OnProgress(on_progress)
               .OnError(on_error)
               .Hook(lambda rs: print("整批完成"))
               .Text("a").Text("b").Text("c")
               .send_all())
```

`BatchContext` 包含：`task_id`、`total`、`completed`、`succeeded`、`failed`、`stage`、`results`、`errors`、`elapsed`、`extra`、`plan`（每个发送目标的链式调用组合，见[一对多扇出](#一对多扇出tomany)）。

`stage` 可能的值：`pending`、`sending`、`success`（全部成功）、`partial`（部分成功）、`failed`（全部失败）。

### 修饰器与规则的继承

`.Build()` 之前的 At/AtAll/Reply 修饰器和规则会继承到整批，作用于每条消息：

```python
await (adapter.Send.To("group", "456")
       .At("789")                        # 继承：每条消息都 @789
       .Build()
       .Retry(2)                         # 继承 + 追加：每条各自重试
       .Text("@你的通知")
       .Image("公告图")
       .send_all())
```

进入 Build 后仍可追加修饰器（作用于整批）：

```python
await (adapter.Send.To("group", "456")
       .Build()
       .At("111").At("222")             # 追加 @，作用于整批
       .Text("@多人")
       .send_all())
```

### 一对多扇出（ToMany）

`Build` 是多条消息发往一个目标（多对一）；`ToMany` 是同一组消息发往多个发送目标（一对多）。`To` / `Using` 在 `ToMany()` 之外始终是单目标语义，一对多只经 `ToMany()` 表达，适配器接口不变。

进入 `ToMany()` 后，链式方法的含义变为**按维度收集取值**：带 `@fanout` 标记的链式方法（内置 `To` / `Using` / `Account`，以及适配器自定义维度）每调用一次就是该维度的一个取值，相同取值去重；`send_all()` 按所有维度的笛卡尔积逐条发送。

```python
await (adapter.Send.ToMany()
       .To("group", "123").To("group", "456")     # To 链：2 个目标
       .Using("bot1").Using("bot2")               # Using 链：2 个账号
       .AtAll()                                    # 共享修饰：作用于每一条
       .Concurrency(2).Interval(0.5)               # 节奏控制
       .Text("服务器将于 02:00 维护")
       .send_all())
# 2 目标 × 2 账号 × 1 消息 = 4 条
# results 按发送目标分组：第 t 个发送目标的第 i 条意图位于 results[t * 意图数 + i]
```

| 项 | 说明 |
|------|------|
| 维度 | 带 `@fanout` 标记的 SendDSL 链式方法；`Account` 与 `Using` 同链。其它链式方法（`At` / `AtAll` / `Reply` / 规则）不扇出，作用于每一条 |
| 链条规则 | 同方法 = 同一条链；按首次调用顺序存值，相同取值去重（`To("123")` 与 `To("user", "123")` 视为同一目标） |
| 计划顺序 | 维度按首次调用顺序相乘，先声明的变得最慢；消息意图在最内层 |
| 账号 | `Using` 链的取值 > 进入 `ToMany()` 前的 `Using` > 当前事件账户 |
| 分段 | `.Also()` 结束当前链段、开始新链段：段内相乘、段间取并集（相同发送目标去重），用于指定配对（见下） |
| 列表来源 | 每个维度 `X` 自动有 `XEach(iterable)` 按序列延长该维度（见下） |
| 未调用的维度 | 沿用进入 `ToMany()` 前的链上下文；一个维度都不调用时退化为单目标发送 |
| 结果与上下文 | `BatchContext.plan` 列出每个发送目标的组合（`{维度名: (位置参数, 关键字参数)}`） |
| 失败 | 默认失败继续；`.FailFast()` 出现失败后不再发送剩余目标 |
| 范围 | 一次构建只属于当前适配器；跨平台发送分别在各适配器上构建 |

**指定配对**：相乘表达的是「全部组合」；「g1 走 bot1、g2 走 bot2」这种指定配对用 `Also()` 分段——每一段内相乘，段与段之间取并集：

```python
await (adapter.Send.Using("bot9")                 # 共用链：进入 ToMany 前的部分对每个发送目标生效
       .ToMany()
       .To("g1").To("g2")                         # 链段 1：bot9 × 2 目标 = 2 条
       .Also()
       .To("g3").Using("b1").Using("b2")          # 链段 2：1 目标 × 2 账号 = 2 条
       .Also()
       .To("g4").Using("b3")                      # 链段 3：指定配对 = 1 条
       .Text("公告").send_all())                  # 共 5 条
```

**列表来源**（配置里读出的群号、待通知的事件等）用 `XEach`，不用循环拼链：

```python
await (adapter.Send.ToMany()
       .ToEach([("group", "123"), "456", {"target_type": "group", "target_id": "789"}])
       .UsingEach(cfg.broadcast_accounts)
       .Text("公告").send_all())

# 事件直接作目标：取各自的发送目标与出站账户（事件 / 带账号的条目作为整体，
# 不再与 To / Using 链的普通取值相乘）
await (event.send_chain().ToMany().ToEach(pending_events).Text("轮到你了").send_all())
```

`ToEach` 接受 `(类型, ID)` / `(类型, ID, 账号)` 元组、含 `target_type` / `target_id` / `account_id` 键的字典、单个 ID、事件；其它维度的 `XEach` 接受位置参数元组或单个值。目标或账号取值非法时在链式调用处抛出 `ValueError`。

**自定义维度**：适配器在自己的 Send 类上给链式方法加 `@fanout()` 即成为新维度，框架不理解其含义，只在每个发送目标上回放这次调用：

```python
from typing import Self
from ErisPulse.Core.Bases import SendDSL, fanout

class MySend(SendDSL):
    @fanout()                        # 适配器自定义维度：Region
    def Region(self, region: str) -> Self:
        self._region = region        # 状态挂在实例上，Raw_ob12 照常读取
        return self

    def Raw_ob12(self, message, **kwargs):
        ...                          # 按 self._region 选择区域端点

# 群发到 2 个目标 × 2 个区域
await adapter.Send.ToMany().ToEach([("group", "1"), ("group", "2")]).Region("cn").Region("us").Text("公告").send_all()
```

维度方法须返回 SendDSL 实例（`Self`）；带 `@fanout` 标记的方法不会被当作发送方法包装，也不出现在 `list_sends()` 中。别名方法传入同一维度名即归入同一条链（`@fanout("Using")`）。

### 后台执行

与单发一样，`.send_all()` 返回 Task，可不 await 让其在后台执行：

```python
task = (adapter.Send.To("user", "123")
        .Build()
        .Hook(lambda rs: print("批量发送完成"))
        .Text("a").Text("b")
        .send_all())

# 不阻塞主流程
await do_something_else()
```

## 命名规范

### PascalCase 命名

所有发送方法使用大驼峰命名法：

```python
# ✅ 正确
def Text(self, text: str):
    pass

def Image(self, file: bytes):
    pass

# ❌ 错误
def text(self, text: str):
    pass

def send_image(self, file: bytes):
    pass
```

### 平台特有方法

不推荐添加平台前缀方法：

```python
# ✅ 推荐
def Sticker(self, sticker_id: str):
    pass

# ❌ 不推荐
def TelegramSticker(self, sticker_id: str):
    pass
```

使用 `Raw` 方法替代：

```python
# ✅ 推荐
await adapter.Send.Raw_ob12([{"type": "sticker", ...}])

# ❌ 不推荐
def TelegramSticker(self, ...):
    pass
```

## 发送链路内部拆解

一次 `await adapter.Send.To("group", "123").Text("x")` 的背后，框架帮你完成了下面这一串事：

```mermaid
flowchart TD
    A["adapter.Send.To(...).Text(...)"] --> B["To/Using 链式方法<br/>每次返回不可变新实例（顺序无关）"]
    B --> C["__getattribute__ 拦截发送方法<br/>包一层规则包装器"]
    C --> D["调用原始方法（如 Text）<br/>内部委托 Raw_ob12"]
    D --> E["Raw_ob12 返回 asyncio.create_task(...)"]
    E --> F["写 [Send] 日志"]
    F --> G["emit message.sending（fire-and-forget）"]
    G --> H{"声明了发送规则？"}
    H -->|"否"| I["Task done_callback → emit message.sent"]
    H -->|"是"| J["apply_send_rules 包成外层 Task<br/>重试/超时/延迟/优先级"]
    J --> I
    I --> K["await 得到标准响应 dict"]
```

**每一步框架做了什么：**

| 阶段 | 框架做了什么 |
|------|-------------|
| 链式合并 | `To`/`Using`/`Account` 每次调用都**新建不可变实例**并继承已设字段，因此 `To(...).Using(...)` 与 `Using(...).To(...)` **等价**、顺序无关 |
| 方法包装 | 发送方法（`Text` 等）被 `__getattribute__` 拦截包一层；修饰方法（`To`/`Using`/`At`/`Retry` 等）**不包装**。嵌套的 `Raw_ob12` 调用靠 `_in_rule_wrap` 标记防重复包装 |
| Task 创建 | `Raw_ob12` 内部 `asyncio.create_task()` 才是 Task 真正的创建点；`Text()` 只是同步返回这个 Task，**不阻塞** |
| 发送日志 | 写 `[Send] platform/method -> target` 事件日志（`exclude_levels=["EVENT"]` 可屏蔽） |
| `message.sending` | 发送方法被调用时**立即**以 fire-and-forget 触发（仅当存在监听者，先 `has_handlers` 短路） |
| `message.sent` | 绑定在 Task 的 `done_callback` 上——**有规则时覆盖整个重试流程的最终结果**，无规则时即原始 Task 完成 |

### 账户解析回退链

`Using()` 显式指定（含 `reply()` 自动注入）或事件链自动绑定的账户标识，按以下顺序解析到具体账户：

1. 单账户适配器（无 `AccountConfigClass`）→ 直接返回
2. 账户名精确匹配 `account_id`
3. 各账户 `bot_id` 字段匹配
4. 各账户任意 `str` 字段值匹配（排除 `enabled`/`name`）
5. 兜底第一个启用的账户：未传 `account_id` 时直接采用（默认账户语义）；显式传入的 `account_id` 无法解析时记录 WARNING 后采用（WARNING 中的 `platform` / `account_id` / `account` 用于定位未归属到账户的事件来源）
6. 没有任何启用账户（含全部账户已禁用）→ 抛 `ValueError`：无账户可发送

> 你传的 `account_id` 来自：`Using()` 显式指定（含 `event.reply()` 自动注入的 `self.user_id` / `self.account_id` 代位）> **事件分发链兜底**（处理事件时未显式指定的发送，自动绑定触发事件的账户）> 不指定（默认账户语义，定时器 / 启动任务等无事件上下文场景）。

### 无感语法糖

> 「事件链内免 `Using()`」「代位账户名路由」需要 ErisPulse **2.12+**。

| 语法糖 | 触发条件 | 效果 |
|--------|----------|------|
| 事件链内免 `Using()` | 处理事件的链路内调用 `Send` / `Api` / `Request` | 自动绑定触发事件的账户（分发入口注入调用上下文；`send_context` / `api_context` / `request_context` 同口径） |
| `reply()` 自动引用 | `quote=True` | 自动取事件 `message_id` 构造 `Reply` 段 |
| `reply()` 自动账户绑定 | reply 链路 | 自动 `Using(self.account_id or self.user_id)`——代位账户名直接可路由 |
| 代位账户名路由 | 动态账户未获取 user_id | 事件 `self.account_id` = 账户名 → 账户名匹配解析回正确账户 |
| 默认账户兜底 | 无事件上下文（定时器 / 启动任务） | 第一个启用账户（既有语义不变） |

### 发送规则引擎（重试/超时/延迟）

规则在 `Raw_ob12` 返回 Task **之后**包装成新的外层 Task，不影响主流程。关键事实：

| 规则 | 说明 |
|------|------|
| `Retry(n)` | 总尝试 `n+1` 次；**失败后立即重发，无指数退避** |
| `Timeout(s)` | 单次发送超时取消（`asyncio.wait_for`），未耗尽则重试 |
| `Defer(s)` | 发送前延迟 sleep |
| `Priority(level, drop_if_busy)` | 积压超阈值时直接返回 `{status:"failed", retcode:10002, message:"dropped_low_priority"}` |
| `Hook(fn)` | 仅最终成功时按序执行 |
| `on_progress` / `on_error` | 各阶段 / 最终失败回调 |

> **注意**：重试是「立即重发」，没有退避间隔；若平台限流需要退避，请在 `on_error` 回调里自行 sleep 后再手动重发。规则的成功判定以返回 dict 的 `status == "ok"` 为准（`retcode == 0`）。

> 标准响应格式与 `retcode` 完整语义见 [API 响应规范](../../standards/api-response.md)。

## 返回值

### Task 对象

所有发送方法返回 `asyncio.Task`。适配器只需实现 `Raw_ob12`，标准方法（Text/Image 等）默认委托给它：

```python
import asyncio

def Raw_ob12(self, message, **kwargs):
    async def _do_send():
        segments = self._apply_modifiers(message)
        return await self._adapter.call_api(
            endpoint="/send_message",
            message=segments,
            **self.send_context,
            **kwargs,
        )
    return asyncio.create_task(_do_send())

# Text/Image/Voice/Video/File/Location 已从基类继承，自动委托给 Raw_ob12
# 如需覆盖标准方法，返回 asyncio.Task 即可：
# def Text(self, text: str):
#     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 标准化响应

`call_api` 应返回标准化响应。推荐使用 `make_response()` / `make_error()` 方法：

```python
async def call_api(self, endpoint: str, **params):
    try:
        # _do_api_call 为适配器自行实现的平台请求（示例占位）
        result = await self._do_api_call(endpoint, **params)
        return self.make_response(
            data=result.get("data"),
            message_id=result.get("message_id", ""),
            raw=result,
        )
    except Exception as e:
        return self.make_error(message=str(e))
```

也支持手动构造（旧版方式仍然兼容）：

```python
async def call_api(self, endpoint: str, **params):
    return {
        "status": "ok" or "failed",
        "retcode": 0 or error_code,
        "data": {...},
        "message_id": "msg_id" or "",
        "message": "",
        "{platform}_raw": raw_response
    }
```

## 完整示例

### 基本使用

```python
from ErisPulse.Core import adapter

my_adapter = adapter.get("myplatform")

# 发送文本
await my_adapter.Send.To("user", "123").Text("Hello World!")

# 发送图片
await my_adapter.Send.To("group", "456").Image("https://example.com/image.jpg")

# 发送文件
with open("document.pdf", "rb") as f:
    await my_adapter.Send.To("user", "123").File(f.read())
```

### 链式调用

```python
# @用户 + 回复
await my_adapter.Send.To("group", "456").At("789").Reply("msg123").Text("回复@的消息")

# @全体 + 多个修饰
await my_adapter.Send.Using("bot1").To("group", "456").AtAll().Text("公告消息")
```

### 原始消息与消息构建

`Raw_ob12` 是反向转换的核心入口（接收 OB12 消息段 → 平台 API 调用），`MessageBuilder` 是配合其使用的链式消息段构建工具。

> 完整的 `Raw_ob12` 实现规范、`MessageBuilder` 用法及代码示例请参阅：
> - [发送方法规范 §6 反向转换规范](../../standards/send-method-spec.md#6-反向转换规范onebot12--平台)
> - [发送方法规范 §11 消息构建器](../../standards/send-method-spec.md#11-消息构建器-messagebuilder)



### 适配器开发最佳实践

# 适配器开发最佳实践

> [!TIP]
> **什么时候需要读这篇**：适配器骨架跑通后建议阅读（工程化最佳实践）。不需要则跳过，不影响其它功能的使用。


这里汇总适配器开发的工程约定：Bot 状态上报、连接重试与心跳、多账户解析、标准化错误响应——照着做能避开掉线无感知、多账户发错目标、报错难定位这类接入平台时的常见问题。

## Bot 状态管理与 Meta 事件

适配器应主动通过 `adapter.emit()` 发送 meta 事件，让框架自动追踪 Bot 的连接状态、上下线和心跳信息。

### 1. 何时发送 Meta 事件

| 事件 | `detail_type` | 触发时机 | 框架行为 |
|------|--------------|---------|---------|
| 连接 | `"connect"` | Bot 与平台建立连接时 | 注册 Bot，触发 `adapter.bot.online` 生命周期事件 |
| 断开 | `"disconnect"` | Bot 与平台断开连接时 | 标记 Bot 离线，触发 `adapter.bot.offline` 生命周期事件 |
| 心跳 | `"heartbeat"` | 定期发送（建议 30-60 秒） | 更新 Bot 活跃时间和元信息 |

### 2. 发送 Meta 事件

框架提供 `emit_meta()` 方法，一行即可发送 meta 事件：

```python
class MyAdapter(BaseAdapter):
    async def _ws_handler(self, websocket):
        bot_id = self.platform  # 注册的平台名即机器人自身标识

        # Bot 上线：一行发送 connect 事件
        await self.emit_meta("connect", bot_id, user_name="MyBot", nickname="我的机器人")

        try:
            while True:
                data = await websocket.receive_text()
                event = self.convert(data)
                if event:
                    await self.emit_event(event)
        except WebSocketDisconnect:
            pass
        finally:
            # Bot 下线
            await self.emit_meta("disconnect", bot_id)
```

也可手动构造标准 meta 事件（旧版方式仍然兼容）：

```python
await self.emit_event({
    "id": str(uuid4()),
    "time": int(time.time()),
    "type": "meta",
    "detail_type": "connect",
    "platform": "myplatform",
    "self": {
        "platform": "myplatform",
        "user_id": bot_id,
        "user_name": "MyBot",
        "avatar": "https://example.com/avatar.jpg",
    },
    "myplatform_raw": raw_data,
    "myplatform_raw_type": "connected",
})
```

### 3. 心跳事件

适配器应在连接存活期间定期发送心跳事件，更新 Bot 的活跃时间：

```python
class MyAdapter(BaseAdapter):
    async def _heartbeat_loop(self, bot_id: str):
        while self._connected:
            # 向框架发送 meta heartbeat（一行完成）
            await self.emit_meta("heartbeat", bot_id)
            await asyncio.sleep(30)
```

### 4. `self` 字段自动发现

框架的 `adapter.emit()` 会自动处理所有事件（不仅是 meta 事件）中的 `self` 字段：

- **普通事件**（message/notice/request）中的 `self` 字段会自动发现并注册 Bot
- **`self` 字段扩展信息**：支持 `user_name`、`nickname`、`avatar`、`account_id` 可选字段

```python
# 转换器中包含 self 字段即可自动注册 Bot
onebot_event = {
    "type": "message",
    "detail_type": "private",
    "platform": "myplatform",
    "self": {
        "platform": "myplatform",
        "user_id": "bot123",
        "user_name": "MyBot",
        "nickname": "我的机器人",
    },
    # ... 其他字段
}
await self.emit_event(onebot_event)
# Bot "bot123" 已自动注册并更新活跃时间
```

### 5. Bot 状态查询

查询 API（`get_bot_info()` / `list_bots()` / `is_bot_online()` / `get_status_summary()`）与 Bot 生命周期事件表见 [适配器系统 API - Bot 状态管理](../../api-reference/adapter-system.md#bot-状态管理)。

## 连接管理

### 1. 实现连接重试

```python
import asyncio

class MyAdapter(BaseAdapter):
    async def start(self):
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries:
            try:
                await self._connect_to_platform()
                self.logger.info("连接成功")
                break
            except Exception as e:
                retry_count += 1
                if retry_count < max_retries:
                    # 指数退避策略
                    wait_time = min(60 * (2 ** retry_count), 600)
                    self.logger.warning(
                        f"连接失败，{wait_time}秒后重试 ({retry_count}/{max_retries}): {e}"
                    )
                    await asyncio.sleep(wait_time)
                else:
                    self.logger.error("连接失败，已达到最大重试次数")
                    raise
```

### 2. 连接状态管理

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        self.connection = None
        self._connected = False
    
    async def _ws_handler(self, websocket: WebSocket):
        self.connection = websocket
        self._connected = True
        self.logger.info("连接已建立")
        
        try:
            while True:
                data = await websocket.receive_text()
                await self._process_event(data)
        except WebSocketDisconnect:
            self.logger.info("连接已断开")
        finally:
            self.connection = None
            self._connected = False
```

### 3. 心跳保活与 Meta 心跳

适配器的心跳应同时完成两个任务：向平台发送心跳保活，并向框架发送 meta heartbeat 事件。

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        self.connection = await self._connect_to_platform()
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def _heartbeat_loop(self):
        while self.connection:
            try:
                # 1. 向平台发送心跳保活
                await self.connection.send_json({"type": "ping"})

                # 2. 向框架发送 meta heartbeat（使用 emit_meta 一行完成）
                await self.emit_meta("heartbeat", self._bot_id)

                await asyncio.sleep(30)
            except Exception as e:
                self.logger.error(f"心跳失败: {e}")
                break
```

### 4. 连接信息暴露

适配器注册的路由应对用户可见，便于用户配置平台侧的回调地址。推荐在 `start()` 中主动输出连接信息：

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        router.register_websocket(
            module_name=self.platform,
            path="/ws",
            handler=self._ws_handler
        )

        if self.sdk:
            info = self.sdk.adapter.get_connection_info(self.platform)
            if info:
                self.logger.info(f"WebSocket 地址: "
                    f"{info.get('connection', {}).get('base_url', '')}"
                    f"{info.get('connection', {}).get('websocket_routes', [])}")
```

用户可以通过以下 API 查看适配器的所有路由和连接地址：

```python
from ErisPulse import sdk

# 适配器级别的连接信息（推荐）
info = sdk.adapter.get_connection_info("myplatform")

# 路由管理器级别的查询
sdk.router.list_namespaces()              # 列出所有命名空间
sdk.router.get_module_routes("myplatform")  # 详细路由信息
sdk.router.get_module_urls("myplatform")    # 完整连接 URL
```

> **注意**：路由注册时的 `module_name` 必须与适配器在 ErisPulse 中注册的 `platform` 名称完全一致，否则 `get_connection_info()` 将无法关联路由。多账户适配器应为每个账户注册子路径（如 `/account1/webhook`、`/account2/webhook`），而非使用不同的 `module_name`。

### 5. HTTP 路由生命周期

适配器/模块通过 `router` 注册的 HTTP/WebSocket 路由，其生命周期由框架按**归属原则**自动管理：

- 注册时的 `module_name`（命名空间）即归属标识；**reload / stop / unload 时框架会自动清理该归属下的全部路由与连接资源**，无需手动注销
- 因此 **`start()`（模块为 `on_load`）中必须无条件重新注册路由**。不要用实例级布尔标志做"只注册一次"的优化：配置热重载（如账户字段变更即时保存）会触发 stop/start 且**复用同一实例**，标志残留会导致路由被清理后**永久丢失**，表现为接口 404 且重启进程才恢复

```python
class MyAdapter(BaseAdapter):
    async def start(self):
        # 每次启动无条件重注册（reload 后路由已随上次 stop 自动清理）
        router.register_http_route(self.platform, "/qr/start", self._qr_start, methods=["POST"])
        router.register_http_route(self.platform, "/qr/poll", self._qr_poll, methods=["POST"])
```

模块侧同理（`on_load` 中注册）：

```python
class MyModule(BaseModule):
    async def on_load(self):
        router.register_http_route("MyModule", "/api/panel", self._panel, methods=["GET"])
```

需要**提前手动卸载**路由（如动态下线某个入口）时，可主动注销：

```python
from ErisPulse.Core import router

router.unregister_http_route(self.platform, "/qr/start")
```

- 前端/调用方在热重载窗口可能收到路由 404，属瞬时现象；面向浏览器的交互页建议对 404 做有限次自动重试

## 事件转换

### 1. 严格遵循 OneBot12 标准

```python
class MyPlatformConverter:
    def convert(self, raw_event):
        """转换事件"""
        onebot_event = {
            "id": str(raw_event.get("event_id", uuid.uuid4())),
            "time": int(time.time()),
            "type": self._convert_type(raw_event.get("type")),
            "detail_type": self._convert_detail_type(raw_event),
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,  # 保留原始数据（必须）
            "myplatform_raw_type": raw_event.get("type", "")  # 原始类型（必须）
        }
        return onebot_event
```

### 2. 时间戳标准化

```python
def _convert_timestamp(self, timestamp):
    """转换为 10 位秒级时间戳"""
    if not timestamp:
        return int(time.time())
    
    # 如果是毫秒级时间戳
    if timestamp > 10**12:
        return int(timestamp / 1000)
    
    # 如果是秒级时间戳
    return int(timestamp)
```

### 3. 事件 ID 生成

```python
import uuid

def _generate_event_id(self, raw_event):
    """生成事件 ID"""
    event_id = raw_event.get("event_id")
    if event_id:
        return str(event_id)
    # 如果平台没有提供 ID，生成 UUID
    return str(uuid.uuid4())
```

## SendDSL 实现

`At`/`AtAll`/`Reply` 修饰器已由框架 SendDSL 基类内置，适配器只需实现 `Raw_ob12` 和具体发送方法。使用 `self._apply_modifiers(message)` 和 `self.send_context` 简化开发。

### 1. 必须返回 Task 对象

```python
class Send(BaseAdapter.Send):
    def Raw_ob12(self, message, **kwargs):
        """推荐实现：使用框架辅助方法"""
        async def _do_send():
            segments = self._apply_modifiers(message)
            return await self._adapter.call_api(
                endpoint="/send_message",
                message=segments,
                **self.send_context,
                **kwargs
            )
        return asyncio.create_task(_do_send())

    def Text(self, text: str):
        return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

### 2. 链式修饰方法返回 self

```python
class Send(BaseAdapter.Send):

    def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
        super().__init__(adapter, target_type, target_id, account_id)
        self.buttons = []

    def Button(self, content: list) -> 'Send':
        self.buttons.append(content)
        return self # 返回 self
```

### 3. 支持平台特有方法

```python
class Send(BaseAdapter.Send):
    def Sticker(self, sticker_id: str):
        """发送表情包"""
        return asyncio.create_task(
            self._adapter.call_api(
                endpoint="/send_sticker",
                message=[{"type": "sticker", "data": {"id": sticker_id}}],
                **self.send_context
            )
        )
    
    def Card(self, card_data: dict):
        """发送卡片消息"""
        return asyncio.create_task(
            self._adapter.call_api(
                endpoint="/send_card",
                message=[{"type": "card", "data": card_data}],
                **self.send_context
            )
        )
```

## API 响应

### 1. 标准化响应格式

框架提供 `make_response()` 和 `make_error()` 方法构造标准化响应：

```python
async def call_api(self, endpoint: str, **params):
    try:
        raw_response = await self._platform_api_call(endpoint, **params)
        
        if raw_response.get("success"):
            return self.make_response(
                data=raw_response.get("data"),
                message_id=raw_response.get("data", {}).get("message_id", ""),
                raw=raw_response,
            )
        else:
            return self.make_error(
                retcode=raw_response.get("code", 10001),
                message=raw_response.get("message", ""),
                raw=raw_response,
            )
    except Exception as e:
        return self.make_error(message=str(e))
```

`make_response()` 会自动生成包含 `{platform}_raw` 键的响应字典。`make_error()` 默认使用 `retcode=34000`（Platform Error）。

### 2. 错误码规范

遵循 OneBot12 标准错误码：

```python
# 1xxxx - 动作请求错误
10001: Bad Request
10002: Unsupported Action
10003: Bad Param

# 2xxxx - 动作处理器错误
20001: Bad Handler
20002: Internal Handler Error

# 3xxxx - 动作执行错误
31000: Database Error
32000: Filesystem Error
33000: Network Error
34000: Platform Error
35000: Logic Error
```

## 多账户支持

### 1. 声明式配置（推荐）

使用 `AccountConfigClass` 声明配置类后，框架自动管理多账户加载、校验和模板生成。`BotAccountConfig` 基类提供 `enabled` 和 `name` 字段，适配器无需声明：

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BotAccountConfig

@dataclass
class MyBotConfig(BotAccountConfig):
    token: str = field(default="", metadata={
        "description": {"i18n": "my_adapter.bot_token", "default": "Bot Token"},
        "required": True,
        "secret": True,
    })

class MyAdapter(BaseAdapter):
    AccountConfigClass = MyBotConfig
    
    async def start(self):
        for name, account in self.enabled_accounts.items():
            self.logger.info(f"启动账户 {name}")
            await self._connect(name, account.token)
            # bot_id 由框架自动从平台协议/登录响应中获取并回填
    
    async def call_api(self, endpoint: str, **params):
        account_id = params.pop("account_id", None)
        name, account = self._resolve_account(account_id)
        # name: 账户名, account: MyBotConfig 实例
```

配置文件自动生成为：

```toml
[MyAdapter.accounts.default]
token = ""
enabled = true
name = ""
```

### 2. 账户选择机制

发送时指定的账户标识（`Using()` / 事件链绑定）由框架自动解析，匹配优先级：

1. **账户名** — 配置键名精确匹配
2. **`bot_id` 字段** — 账户配置中的 `bot_id`（运行期自动回填，通常即 `event["self"]["user_id"]`）
3. **任意 str 字段** — 配置中其他字符串字段
4. **兜底** — 第一个启用的账户

适配器实现 `call_api` 时用框架内置的账户解析完成「标识 → 账户配置」映射：

```python
# 按账户名匹配
name, account = self._resolve_account("account1")

# 按 bot_id 匹配（最常用的方式，来自事件）
name, account = self._resolve_account("bot_123")

# 获取第一个启用的账户（传入 None）
name, account = self._resolve_account(None)
```

## 错误处理

### 1. 分类异常处理

使用 `make_error()` 构造标准化错误响应。通过 `sdk.client` 请求时捕获 ErisPulse 异常：

```python
from ErisPulse.Core.Bases.errors import ClientError, ClientTimeoutError

async def call_api(self, endpoint: str, **params):
    try:
        from ErisPulse.Core import client
        resp = await client.post(
            f"https://api.platform.com/{endpoint}",
            json=params,
            max_retries=2,
        )
        response = await resp.json()
        return self.make_response(data=response, raw=response)
    except ClientTimeoutError:
        self.logger.error(f"请求超时: {endpoint}")
        return self.make_error(retcode=32000, message="请求超时")
    except ClientError as e:
        self.logger.error(f"网络错误: {e}")
        return self.make_error(retcode=33000, message="网络请求失败")
    except json.JSONDecodeError:
        self.logger.error("JSON 解析失败")
        return self.make_error(retcode=10006, message="响应格式错误")
    except Exception as e:
        self.logger.error(f"未知错误: {e}", exc_info=True)
        return self.make_error(message=str(e))
```

> **向后兼容**：直接使用 `aiohttp` 的旧适配器代码不受影响，仍可捕获 `aiohttp.ClientError`。异常转换仅在通过 `sdk.client` 发起请求时生效。

### 2. 日志记录

框架自动为适配器创建子 logger（`sdk.logger.get_child("MyAdapter")`），无需手动初始化：

```python
class MyAdapter(BaseAdapter):
    # ConfigClass = ...  # 声明配置类后 self.logger 自动可用
    
    async def start(self):
        self.logger.info("适配器启动中...")
        # ...
        self.logger.info("适配器启动完成")
    
    async def shutdown(self):
        self.logger.info("适配器关闭中...")
        # ...
        self.logger.info("适配器关闭完成")
```

## 测试

### 1. 单元测试

```python
import pytest
from ErisPulse.Core.Bases import BaseAdapter

class TestMyAdapter:
    def test_converter(self):
        """测试转换器"""
        converter = MyPlatformConverter()
        raw_event = {"type": "message", "content": "Hello"}
        result = converter.convert(raw_event)
        assert result is not None
        assert result["platform"] == "myplatform"
        assert "myplatform_raw" in result
    
    def test_api_response(self):
        """测试 API 响应格式"""
        adapter = MyAdapter()
        response = adapter.call_api("/test", param="value")
        assert "status" in response
        assert "retcode" in response
```

### 2. 集成测试

```python
@pytest.mark.asyncio
async def test_adapter_start():
    """测试适配器启动"""
    adapter = MyAdapter()
    await adapter.start()
    assert adapter._connected is True

@pytest.mark.asyncio
async def test_send_message():
    """测试发送消息"""
    adapter = MyAdapter()
    await adapter.start()
    
    result = await adapter.Send.To("user", "123").Text("Hello")
    assert result is not None
```

## 反向转换与消息构建

`Raw_ob12` 是适配器**必须实现**的方法，是反向转换（OneBot12 → 平台）的统一入口。标准方法（`Text`、`Image` 等）应委托给 `Raw_ob12`，修饰器状态（`At`/`Reply`/`AtAll`）需在 `Raw_ob12` 内合并为消息段。

`MessageBuilder` 是配合 `Raw_ob12` 使用的消息段构建工具，支持链式调用和快速构建。

> 完整的实现规范、代码示例和使用方法请参阅：
> - [发送方法规范 §6 反向转换规范](../../standards/send-method-spec.md#6-反向转换规范onebot12--平台)
> - [发送方法规范 §11 消息构建器](../../standards/send-method-spec.md#11-消息构建器-messagebuilder)

## 平台事件方法扩展

适配器可以为 Event 包装类注册平台专有方法，让模块开发者能更方便地访问平台特有数据。

### 1. 使用 Mixin 类批量注册（推荐）

当平台有多个专有方法时，推荐使用 Mixin 类：

```python
# 在适配器的 start() 或模块级别注册
from ErisPulse.Core.Event import register_event_mixin

class MyPlatformEventMixin:
    def get_chat_name(self):
        """获取聊天名称"""
        return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")

    def is_official_message(self):
        """判断是否为官方消息"""
        raw = self.get("myplatform_raw", {})
        return raw.get("sender", {}).get("is_official", False)

    def get_message_type(self):
        """获取平台消息类型"""
        return self.get("myplatform_raw", {}).get("msg_type", "text")

# 批量注册
register_event_mixin("myplatform", MyPlatformEventMixin)
```

### 2. 使用装饰器注册单个方法

```python
from ErisPulse.Core.Event import register_event_method

@register_event_method("myplatform")
def get_chat_name(self):
    return self.get("myplatform_raw", {}).get("chat", {}).get("name", "")
```

### 3. 适配器关闭时清理

```python
from ErisPulse.Core.Event import unregister_platform_event_methods

class MyAdapter(BaseAdapter):
    async def shutdown(self):
        # 清理平台事件方法注册
        unregister_platform_event_methods("myplatform")
        # ... 其他清理
```

> 更详细的注册和注销说明请参阅 [事件系统 API - 注册平台扩展方法](../../api-reference/event-system.md#适配器注册平台扩展方法)。

## 文档维护

### 1. 维护平台特性文档

在 `docs/zh-CN/platform-guide/` 下创建 `{platform}.md` 文档(其它语言版本会自动生成)：

```markdown
# 平台名称适配器文档

## 基本信息
- 对应模块版本: 1.0.0
- 维护者: Your Name

## 支持的消息发送类型
...

## 特有事件类型
...

## 配置选项
...
```

### 2. 更新版本信息

发布新版本时，更新文档中的版本信息：

```toml
[project]
version = "2.0.0"  # 更新版本号
```



### 事件转换器

# 事件转换器实现指南

> [!TIP]
> **什么时候需要读这篇**：适配器开发路径内必读（事件转换器）。不需要则跳过，不影响其它功能的使用。


适配器收到平台原生事件后，由事件转换器 (Converter) 把它转换为 ErisPulse 统一的 OneBot12 标准格式——平台事件怎么进框架，就由这一个类决定。

## Converter 职责

```
平台原生事件 ──→ Converter.convert() ──→ OneBot12 标准事件
```

Converter 只负责**正向转换**（接收方向），即将平台的原生事件数据转换为 OneBot12 标准格式。反向转换（发送方向）由 `Send.Raw_ob12()` 方法处理。

### 核心原则

1. **无损转换**：原始数据必须完整保留在 `{platform}_raw` 字段中
2. **标准兼容**：转换后的事件必须符合 OneBot12 标准格式
3. **平台扩展**：平台特有数据使用 `{platform}_` 前缀字段存储

## BaseConverter 基类（推荐）

从 2.7.0 起，框架提供 `BaseConverter` 基类（`ErisPulse.Core.Bases`），封装 OneBot12 事件的**公共字段构建**与**常用消息段辅助**，让转换器只需聚焦类型映射：

```python
from ErisPulse.Core.Bases import BaseConverter


class MyConverter(BaseConverter):
    def __init__(self):
        super().__init__(platform="myplatform")

    def convert(self, raw_event: dict) -> dict | None:
        if not isinstance(raw_event, dict):
            return None
        event_type = raw_event.get("type", "")
        base = self.build_base_event(raw_event, event_type)  # id/time/platform/self/raw
        if event_type == "message":
            base["type"] = "message"
            base["detail_type"] = "group" if raw_event.get("group_id") else "private"
            base["user_id"] = str(raw_event.get("sender_id", ""))
            base["message"] = [self.text(raw_event.get("content", ""))]
            base["alt_message"] = raw_event.get("content", "")
            return base
        return None
```

`build_base_event()` 已填充的公共字段：

| 字段 | 来源 |
|------|------|
| `id` | `raw_event["event_id"]`，缺省自动生成 UUID |
| `time` | `raw_event["timestamp"]`，缺省当前时间 |
| `platform` | 构造时传入的 `platform` |
| `self` | `{"platform": ..., "user_id": raw_event["bot_id"]}` |
| `{platform}_raw` | 原始事件（满足"无损转换"原则） |
| `{platform}_raw_type` | 原始事件类型 |

常用消息段辅助方法（均为静态方法，直接复用）：

```python
converter.text("hi")          # {"type": "text", "data": {"text": "hi"}}
converter.at("123456")        # {"type": "mention", "data": {"user_id": "123456"}}
converter.image("file.png")   # {"type": "image", "data": {"file": "file.png"}}
```

> 手动实现时 `build_base_event` 的公共字段构造是必须重复写的样板代码，使用 `BaseConverter` 可省去这部分，且天然满足"无损转换"（原始事件始终进 `{platform}_raw`）。

## convert() 方法

### 方法签名

```python
def convert(self, raw_event: dict) -> dict:
    """
    将平台原生事件转换为 OneBot12 标准格式

    :param raw_event: 平台原生事件数据
    :return: OneBot12 标准格式事件字典
    """
    pass
```

### 返回值结构

转换后的事件字典应包含以下标准字段：

```python
{
    "id": "事件唯一ID",
    "time": 1234567890,           # Unix 时间戳（秒）
    "type": "message",             # 事件类型
    "detail_type": "private",      # 详细类型
    "platform": "myplatform",      # 平台名称
    "self": {
        "platform": "myplatform",
        "user_id": "bot_user_id"
    },

    # 消息事件字段
    "user_id": "sender_id",
    "message": [...],              # OneBot12 消息段列表
    "alt_message": "纯文本内容",

    # 必须保留原始数据
    "myplatform_raw": { ... },     # 平台原生事件完整数据
    "myplatform_raw_type": "原生事件类型名",
}
```

## 必填字段映射

### 通用字段（所有事件类型）

| OB12 字段 | 类型 | 说明 |
|-----------|------|------|
| `id` | str | 事件唯一标识符 |
| `time` | int | Unix 时间戳（秒） |
| `type` | str | 事件类型：`message` / `notice` / `request` / `meta` |
| `detail_type` | str | 详细类型：`private` / `group` / `friend` 等 |
| `platform` | str | 平台名称，与适配器注册名一致 |
| `self` | dict | 机器人信息：`{"platform": "...", "user_id": "..."}` |

### 消息事件额外字段

| OB12 字段 | 类型 | 说明 |
|-----------|------|------|
| `user_id` | str | 发送者 ID |
| `message` | list[dict] | OneBot12 消息段列表 |
| `alt_message` | str | 纯文本备用内容 |

### 通知事件额外字段

| OB12 字段 | 类型 | 说明 |
|-----------|------|------|
| `user_id` | str | 相关用户 ID |
| `operator_id` | str | 操作者 ID（如群成员变动） |

## 点名归属判定的事件契约

框架的命令点名归属（`must_at_bot` / `ignore_other_mentions`）、@ 点名优待（被 @ 的账户豁免跨账户去重）与回声过滤都依赖两个转换产物：

1. **mention 段**：平台 @ 事件转为 `{"type": "mention", "data": {"user_id": "..."}}`，`user_id` 缺失时框架看不到这次点名（`@全体成员` 等广播形态不产 `user_id`，本就不计入点名）
2. **`self` 字段**：`{"platform": ..., "user_id": "机器人ID"}`，多账户适配器还应带 `account_id`（账户名）——框架据此判定「被 @ 的是不是本账户」

转换产物缺失时框架的行为（也是「命令没触发 / 点名拦截不生效」类问题的排查方向）：

| 缺失产物 | 表现 |
|---|---|
| 不产 mention 段 | 框架看不到任何点名：`must_at_bot` 永不满足（全部群命令被拒）；`ignore_other_mentions` 不拦任何消息（点名其它账户的命令照常触发） |
| 不产 `self` 字段 | 本账户身份未知：`must_at_bot` 一律视为未点名（群命令被拒）；`ignore_other_mentions` 不生效（保持放行，不做点名他人拒绝）；回声过滤退化为 `user_id` 比对 |

继承 `AccountAdapter` 基类时 `self` 字段由基类按账户自动补全（见[适配器核心概念](core-concepts.md)），转换器只需产出 mention 段。

## 消息段转换

OneBot12 标准定义了以下消息段类型：

```python
# 文本
{"type": "text", "data": {"text": "Hello"}}

# 图片
{"type": "image", "data": {"file": "https://example.com/img.jpg"}}

# 音频
{"type": "audio", "data": {"file": "https://example.com/audio.mp3"}}

# 视频
{"type": "video", "data": {"file": "https://example.com/video.mp4"}}

# 文件
{"type": "file", "data": {"file": "https://example.com/doc.pdf"}}

# @提及
{"type": "mention", "data": {"user_id": "123"}}

# @全体
{"type": "mention_all", "data": {}}

# 回复
{"type": "reply", "data": {"message_id": "msg_123"}}
```

如果平台有不支持的消息段类型，可以省略该段或转换为最接近的标准类型。

## alt_message 渲染约定

`alt_message` 是消息事件的纯文本备用内容，供日志归档、`extract_text` 文本匹配与命令分发兜底使用。各适配器生成 `alt_message` 时应遵循以下约定（尤其注意 mention 段）：

- **mention 段**优先渲染为 `@昵称`；平台未提供昵称时回退为 `@{user_id}`；`user_id` 为 `all`（@全体成员）时渲染为 `@全体成员`
- 昵称与 `user_id` **两者皆缺时省略该段**，不得输出空的 `"@"`——如 `"@ 帮助"` 会污染文本匹配与命令解析口径
- 注意 `data.get("user_name", fallback)` 陷阱：若构造消息段时 `user_name` 默认存了空字符串，键存在会导致 fallback 永不生效；应使用 `data.get("user_name") or data.get("user_id")` 的写法
- 其余消息段的渲染风格（如 `[图片]`、`[语音]`）与各段之间的拼接方式（`""` 或 `" "`）保持适配器自身既有口径，不做强制统一

```python
# mention 段渲染示例
data = seg.get("data") or {}
user_id = str(data.get("user_id") or "").strip()
user_name = str(data.get("user_name") or "").strip()
if user_id == "all":
    parts.append("@全体成员")
elif user_name:
    parts.append(f"@{user_name}")
elif user_id:
    parts.append(f"@{user_id}")
```

## 平台扩展字段

平台特有的数据应使用 `{platform}_` 前缀存储，避免与标准字段冲突：

```python
{
    # 标准字段
    "type": "message",
    "detail_type": "group",
    # ...

    # 平台扩展字段
    "myplatform_raw": { ... },          # 原始事件数据（必须）
    "myplatform_raw_type": "chat",      # 原始事件类型（必须）

    # 其他平台特有字段
    "myplatform_group_name": "群名称",
    "myplatform_sender_role": "admin",
}
```

> **重要**：`{platform}_raw` 字段是必须的，ErisPulse 的事件系统和模块可能依赖它来访问平台原始数据。

## 完整示例

以下是一个完整的 Converter 实现：

```python
class MyConverter:
    def __init__(self, platform: str):
        self.platform = platform

    def convert(self, raw_event: dict) -> dict:
        event_type = raw_event.get("type", "")

        base_event = {
            "id": raw_event.get("id", ""),
            "time": raw_event.get("timestamp", 0),
            "platform": self.platform,
            "self": {
                "platform": self.platform,
                "user_id": raw_event.get("self_id", ""),
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": event_type,
        }

        if event_type == "chat":
            return self._convert_message(raw_event, base_event)
        elif event_type == "notification":
            return self._convert_notice(raw_event, base_event)
        elif event_type == "request":
            return self._convert_request(raw_event, base_event)

        return base_event

    def _convert_message(self, raw: dict, base: dict) -> dict:
        base["type"] = "message"
        base["detail_type"] = "group" if raw.get("group_id") else "private"
        base["user_id"] = raw.get("sender_id", "")
        base["message"] = self._convert_message_segments(raw.get("content", ""))
        base["alt_message"] = raw.get("content", "")

        if raw.get("group_id"):
            base["group_id"] = raw["group_id"]

        return base

    def _convert_message_segments(self, content: str) -> list:
        segments = []
        if content:
            segments.append({"type": "text", "data": {"text": content}})
        return segments

    def _convert_notice(self, raw: dict, base: dict) -> dict:
        base["type"] = "notice"
        notification_type = raw.get("notification_type", "")

        if notification_type == "member_join":
            base["detail_type"] = "group_member_increase"
            base["user_id"] = raw.get("user_id", "")
            base["group_id"] = raw.get("group_id", "")
            base["operator_id"] = raw.get("operator_id", "")
        elif notification_type == "friend_add":
            base["detail_type"] = "friend_increase"
            base["user_id"] = raw.get("user_id", "")

        return base

    def _convert_request(self, raw: dict, base: dict) -> dict:
        base["type"] = "request"
        request_type = raw.get("request_type", "")

        if request_type == "friend":
            base["detail_type"] = "friend"
            base["user_id"] = raw.get("user_id", "")
            base["comment"] = raw.get("message", "")
        elif request_type == "group_invite":
            base["detail_type"] = "group"
            base["group_id"] = raw.get("group_id", "")
            base["user_id"] = raw.get("inviter_id", "")

        return base
```

## 富媒体消息转换示例

实际平台的消息通常包含图片、@提及、回复等富媒体内容。以下是 `_convert_message_segments` 处理多种消息类型的示例：

```python
def _convert_message_segments(self, raw_content: list) -> list:
    """将平台原生消息段列表转换为 OneBot12 标准消息段"""
    segments = []

    for item in raw_content:
        item_type = item.get("type", "")

        if item_type == "text":
            segments.append({
                "type": "text",
                "data": {"text": item.get("content", "")}
            })

        elif item_type == "image":
            file_url = item.get("url") or item.get("file_id", "")
            segments.append({
                "type": "image",
                "data": {"file": file_url}
            })

        elif item_type == "at":
            segments.append({
                "type": "mention",
                "data": {"user_id": item.get("target_id", "")}
            })

        elif item_type == "reply":
            segments.append({
                "type": "reply",
                "data": {"message_id": item.get("reply_to_id", "")}
            })

        elif item_type == "at_all":
            segments.append({"type": "mention_all", "data": {}})

        else:
            segments.append({
                "type": "text",
                "data": {"text": f"[不支持的消息类型: {item_type}]"}
            })

    return segments
```

## 常见陷阱

### 1. 缺少 `{platform}_raw` 字段

这是最常见的错误。缺少原始数据字段会导致模块无法访问平台特有的信息。

```python
base_event["myplatform_raw"] = raw_event        # 必须！
base_event["myplatform_raw_type"] = event_type   # 必须！
```

### 2. 时间戳格式错误

OneBot12 标准要求 `time` 字段为 Unix 秒级时间戳（整数）。如果你的平台返回毫秒时间戳或 ISO 格式字符串，需要转换：

```python
import time

# 毫秒 → 秒
"time": raw_event.get("timestamp", 0) // 1000

# ISO 字符串 → 秒
"time": int(time.mktime(time.strptime(raw_event["created_at"], "%Y-%m-%dT%H:%M:%S")))
```

### 3. 缺少 `self` 字段

`self` 字段包含机器人自身信息，`user_id` 为机器人的账号 ID。多 Bot 场景下此字段至关重要：

```python
"self": {
    "platform": self.platform,
    "user_id": raw_event.get("bot_id", ""),   # 机器人自身的 ID
}
```

### 4. detail_type 使用了非标准值

`detail_type` 必须使用 OneBot12 标准定义的值，如 `private`、`group`、`friend_increase`、`group_member_increase` 等。不要使用平台特有的命名。

### 5. 往返一致性

确保 Converter 生成的消息段类型与 Send 端支持的方法对应。例如，如果 Converter 将平台的图片消息转换为 `{"type": "image", ...}`，那么 Send 端的 `Image()` 方法必须能处理图片发送。

## 最佳实践

1. **总是保留原始数据**：`{platform}_raw` 字段不能省略
2. **使用标准消息段**：尽量将平台消息转换为 OneBot12 标准消息段
3. **合理设置 detail_type**：使用标准类型（`private`/`group`/`channel` 等），不要自定义
4. **处理边界情况**：原始事件可能缺少某些字段，使用 `.get()` 并提供合理默认值
5. **性能考虑**：`convert()` 在每个事件上调用，避免在其中执行耗时操作



======
存储驱动开发
======


存储驱动开发
------


### 存储驱动开发入门

# 存储驱动开发入门

> [!TIP]
> **什么时候需要读这篇**：当你要给 ErisPulse 接一个新的存储后端（自研数据库、Redis、云存储），让 `sdk.storage` 直接说你的后端、业务代码零改动。只用 sqlite / mysql / postgres 则跳过，看[存储后端](../../advanced/storage-backends.md)。

跟着这篇走完，你会得到一个装包即注册、改配置即启用的存储驱动。

## 用 epsdk create 生成

SDK 脚手架直接生成与模板仓同口径的骨架（ConfigClass / I18nClass / Dialect / Storage 四件套 + register、入口点声明与离线测试）：

```bash
epsdk create driver -n MyStorage --driver-category storage
```

交互模式 `epsdk create` 选 `4. Driver` 后再选 `1. Storage` 等效。驱动类目 `client` / `server` 规划中，选择后提示暂未开放、不生成项目。生成目录 `MyStorage/`：驱动实现在 `src/erispulse_my_storage/driver.py`，按下文改名清单替换注册名与方言细节即可。

## 从模板开始

模板仓已备齐骨架、离线测试与 CI 门禁：

```bash
git clone https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate.git my-storage
cd my-storage
```

骨架结构：

```
my-storage/
├── pyproject.toml                          # entry-points 组 erispulse.driver.storage
├── src/erispulse_storage_template/
│   ├── __init__.py                         # 导入即调用 register()
│   └── driver.py                           # ConfigClass + I18nClass + Dialect + Storage
└── tests/                                  # 离线单元测试（不连数据库）
```

## 改名清单

四处名字必须一致，改一处漏一处就会注册不上或读不到配置：

| 位置 | 模板值 | 改成 |
|---|---|---|
| 包目录 / `pyproject.toml` 的 `name` | `erispulse_storage_template` / `ErisPulse-StorageDriverTemplate` | 你的包名 |
| `TemplateDialect.name` | `template` | 注册名（如 `mydb`） |
| `pyproject.toml` entry-point 键 | `template` | 同上注册名 |
| i18n 键路径 | `core.storage.cfg.template.*` | `core.storage.cfg.<注册名>.*` |

注册名同时是配置节名：`ErisPulse.storage.<注册名>`。

## 声明驱动依赖

数据库客户端依赖由你的包声明、随包安装，框架不在运行时安装任何依赖：

```toml
[project]
dependencies = [
    "ErisPulse>=x.y.z,<3",
    "your-db-client>=x.y.z",
]

[project.entry-points."erispulse.driver.storage"]
mydb = "erispulse_storage_mydb"
```

方言里用 `driver_module` 声明客户端的导入名，缺失时框架报错并附安装指引：

```python
class MyDialect(SQLDialect):
    name = "mydb"
    driver_module = "your_db_client"
```

## 安装并启用

```bash
pip install -e .
```

`config/config.toml`：

```toml
[ErisPulse.storage]
backend = "mydb"

[ErisPulse.storage.mydb]
host = "127.0.0.1"
port = 5432
database = "erispulse"
```

配置项由你的 `ConfigClass` 声明，没写的项取字段默认值。

## 验证注册

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # 含 'mydb' 即注册成功
```

业务代码一律走门面，不 import 后端类：

```python
from ErisPulse import sdk

await sdk.storage.aset("greeting", {"hello": "world"})
value = await sdk.storage.aget("greeting")
```



### 驱动核心概念

# 存储驱动核心概念

> [!TIP]
> **什么时候需要读这篇**：当你已跑通模板，要搞清注册名 / 方言名 / 配置节 / i18n 键之间的契约，或要实现连接池、事务连接与语句执行漏斗。还没跑通模板先看[驱动开发入门](getting-started.md)。

## 注册与发现

后端经注册表发现，不限于内置三种。内置 sqlite 导入时自注册；mysql / postgres 由独立官方包（`ErisPulse-Storage-MySQL` / `ErisPulse-Storage-Postgres`）经 entry-points 注册，外部后端与内置后端地位相同。

| Item / 项 | Description / 说明 |
|---|---|
| 注册 / Register | 包模块导入时调用 `register_storage_backend(name, cls)`；`ErisPulse.storage.backend` 填注册名即启用 |
| 发现 / Discovery | `pyproject.toml` 声明 entry-points 组 `erispulse.driver.storage`（第二字段 driver、第三字段类目；旧组 `erispulse.storage.backends` 兼容扫描），框架创建存储实例前扫描并加载 |
| 版本声明 / min_sdk_version | 包模块级属性 `min_sdk_version = "x.y.z"`（脚手架地板 `2.13.0.dev0`）；框架加载期校验，不满足时明确报错并跳过加载，未声明放行 |
| 名字一致 / Naming | 注册名 = `dialect.name` = 配置节名 `ErisPulse.storage.<注册名>`，三处一致 |
| 未注册的后端 | 报错并列出当前可用后端，不静默回落 sqlite |

注册表查询：

```python
from ErisPulse.Core.storage import (
    get_backend_config_class,
    get_backend_schema,
    get_registered_backends,
)

print(get_registered_backends())        # 已注册后端名
print(get_backend_schema("mydb"))       # 配置声明渲染出的表单 schema
print(get_backend_config_class("mydb")) # ConfigClass 本身
```

## 四件套契约

一个 SQL 驱动由四个声明组成，框架按声明生成配置模板、面板表单与翻译键：

| 声明 | 基类 | 作用 |
|---|---|---|
| `ConfigClass` | `BaseConfig`（dataclass） | 字段即配置项，默认值 / 描述 / 控件由此声明；配置节 `ErisPulse.storage.<注册名>` |
| `I18nClass` | `BaseI18n` | 翻译键声明，注册时自动登记；未显式指定 `key` 的键取 `core.storage.cfg.<注册名>.<属性名>`，i18n 域 `storage.<注册名>` |
| `dialect` | `SQLDialect` 实例 | 注册名、驱动导入名、占位符风格、列类型、UPSERT 与 DDL |
| `Storage` | `SQLStorageBase` | 连接管理与执行漏斗；类属性挂 `ConfigClass` / `I18nClass` / `dialect` |

配置字段的描述引用 i18n 键，控件与分组写在 `metadata`：

```python
from dataclasses import dataclass, field

from ErisPulse.Core.Bases.config_schema import BaseConfig
from ErisPulse.Core.Bases.i18n_schema import BaseI18n, I18nKey


class MyI18nKeys(BaseI18n):
    host = I18nKey(default="Host", zh_CN="主机", zh_TW="主機", en="Host", ja="ホスト", ru="Хост")


@dataclass
class MyConfig(BaseConfig):
    host: str = field(
        default="127.0.0.1",
        metadata={
            "description": {"i18n": "core.storage.cfg.mydb.host", "default": "Host"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
```

完整可运行骨架见模板仓 `src/erispulse_storage_template/driver.py`。

## 方言要覆写什么

| 成员 | 默认 | 何时覆写 |
|---|---|---|
| `name` | `""` | 必填，注册名 |
| `extra_name` | `""` | 兼容旧配置节名时填 |
| `driver_module` | `""`（零依赖内置驱动） | 需要第三方客户端时填其导入名 |
| `translate_sql(sql)` | 原样返回 | 通用 `?` 占位符转平台风格（`%s` / `$1..$n`） |
| `quote(name)` | `"name"` | 平台标识符引用风格不同（反引号 / 方括号） |
| `key_column_type` / `value_column_type` | `TEXT` / `TEXT` | KV 表主键需要长度限制或二进制类型 |
| `kv_table_ddl(...)` / `upsert_kv_sql(...)` | 通用建表与 UPSERT | 平台语法不同（`ON CONFLICT` / `ON DUPLICATE KEY`） |

## 连接与执行漏斗

`SQLStorageBase` 把平台相关部分收敛成七个钩子，其余（KV / 表查询 / 事务编排 / 失败语义）由基类提供：

| 钩子 | 职责 |
|---|---|
| `_create_loop_resource()` | 建当前事件循环的连接池 |
| `_destroy_loop_resource(resource)` | 关池 |
| `_acquire_resource_conn(resource)` | 从池取连接 |
| `_release_resource_conn(resource, conn)` | 还连接 |
| `_open_txn_conn()` | 开事务专用连接 |
| `_close_txn_conn(conn)` | 关事务连接 |
| `_exec_query_on(kind, sql, params, conn)` | 语句执行漏斗，按 kind 分派读 / 写 |

配置在 `__init__` 内经 `self._load_backend_config()` 读取，得到 `ConfigClass` 实例。

## 能力声明

| 类属性 | 默认 | 含义 |
|---|---|---|
| `_SUPPORTS_THREAD_BRIDGE` | `False` | 真并发后端：sync-in-async 调用走有界线程池桥接 |
| `_SUPPORTS_CONN_ROUTING` | `False` | 同步事务连接路由 |

## 故障软降级

连接失败不阻塞、不崩溃框架：建池重试耗尽后进入冷却期，期间存储操作快速失败，冷却结束自动重连试探，并派发 `storage.unreachable` / `storage.recovered` 事件。连接参数变更需重启生效。这套语义由基类提供，驱动只负责如实抛出连接异常。

## 非 SQL 后端

Redis 一类 KV 后端继承 `BaseStorage` 实现异步 KV 接口后，可直接用 `KVQueryBuilder` 获得链式表查询能力（内存过滤，适合中小数据量）。



### 驱动最佳实践

# 存储驱动最佳实践

> [!TIP]
> **什么时候需要读这篇**：当你的驱动要发布给别人用，或 CI 红灯、真机行为与预期对不上。只想把驱动跑通先看[驱动开发入门](getting-started.md)。

## 测试离线

单元测试禁真实数据库连接、禁真实网络请求、禁读用户 config。注册与声明是纯内存行为，可离线断言：

```python
import importlib

import erispulse_storage_mydb  # 导入即注册

storage_mod = importlib.import_module("ErisPulse.Core.storage")


def test_registered():
    assert "mydb" in storage_mod.get_registered_backends()


def test_config_defaults():
    from erispulse_storage_mydb import MyConfig

    cfg = MyConfig()
    assert cfg.host == "127.0.0.1"
```

`ErisPulse.Core.storage` 属性被单例遮蔽，取真实子模块须用 `importlib.import_module`。

异常路径与正常路径同等对待：连接失败、驱动缺失、未注册后端都要有断言。修 bug 先有红测试。

## 真机验证

真机脚本入 `tests/manual/`，由 conftest `collect_ignore` 排除，不进 CI：

```
tests/
├── conftest.py          # collect_ignore = ["manual"]
├── test_driver.py       # 离线
└── manual/
    └── verify_mydb.py   # 真机：建表 / 读写 / 事务 / 断连冷却
```

真机至少覆盖：KV 读写、表查询、事务提交与回滚、断连后快速失败与冷却恢复、并发写锁竞争。

## 依赖与兼容

- 声明 `ErisPulse>=x.y.z,<3` 兼容区间；脚手架地板 `2.13.0.dev0`（驱动入口点扫描与加载期 `min_sdk_version` 检查为 2.13 契约），pip 规格显式含 dev 号时接受预发布版本
- 包模块级声明 `min_sdk_version`：用户环境 SDK 过低时框架在加载期明确报错并跳过加载，未声明放行
- 数据库客户端依赖随包声明，框架不在运行时安装依赖
- 已发布的配置键不得改名或改语义；新增项给默认值，旧配置零改动可用
- 注册名一旦发布即固定，改名等于换后端

## 版本与发布

版本号三处一致：`pyproject.toml`、包内 `__version__`、`CHANGELOG.md`。CHANGELOG 记净差异，同主题更新既有条目为最终形态。

发布走 GitHub Release 触发 PyPI（trusted publisher），不本地上传：

```bash
git tag vx.y.z
git push origin vx.y.z
gh release create vx.y.z --title "vx.y.z" --notes-from-tag
```

新包首次发布前需在 PyPI 配置 pending publisher（owner / repo / workflow 名三者与仓库一致）。

## 仓库门禁

每个活跃仓库须有 lint + test + build 门禁，默认分支 CI 绿且阻断。模板仓已带 `.github/workflows/`，改名后沿用即可。



========
CLI 扩展开发
========


CLI 扩展开发
--------


### CLI 扩展开发入门

# CLI 扩展开发入门

> [!TIP]
> **什么时候需要读这篇**：当你要给 `epsdk` 加一个子命令（项目运维、脚手架、诊断、发布工具），装包即出现在帮助里。只想用现有命令则跳过，看[CLI 参考](../../user-guide/cli-reference.md)。

跟着这篇走完，你会得到一个 `epsdk <你的命令>` 可用的外部命令。

## 用 epsdk create 生成

SDK 脚手架直接生成与模板仓同口径的骨架（Command 子类、入口点声明、离线测试与手工预览脚本）：

```bash
epsdk create cli -n MyCommand
```

交互模式 `epsdk create` 选 `3. CLI` 等效。生成目录 `MyCommand/`：命令实现在 `src/erispulse_my_command/command.py`，`pyproject.toml` 已声明 `erispulse.cli.commands` 入口点；按下文改名清单替换命令名与类路径即可。

## 从模板开始

```bash
git clone https://github.com/ErisPulse/ErisPulse-CliTemplate.git my-cli
cd my-cli
```

骨架结构：

```
my-cli/
├── pyproject.toml                          # entry-points 组 erispulse.cli.commands
├── src/erispulse_cli_template/
│   ├── __init__.py                         # __version__
│   └── command.py                          # DemoCommand(Command)
└── tests/
    ├── test_command.py                     # 离线单元测试
    └── manual/preview.py                   # 本地预览，不依赖入口点扫描
```

## 改名清单

| 位置 | 模板值 | 改成 |
|---|---|---|
| 包目录 / `pyproject.toml` 的 `name` | `erispulse_cli_template` / `ErisPulse-CliTemplate` | 你的包名 |
| 命令类 `name` | `demo` | 你的子命令名 |
| `aliases` | `["dm"]` | 你的简写 |
| `pyproject.toml` entry-point 键与值 | `demo = "erispulse_cli_template.command:DemoCommand"` | 指向你的类 |

## 实现命令

`add_arguments` 只注册参数，`execute` 只执行，两者都是同步方法：

```python
from argparse import ArgumentParser, Namespace

from ErisPulse.CLI.base import Command


class HelloCommand(Command):
    name = "hello"
    description = "打印问候"
    aliases = ["hi"]
    category = "misc"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--name", default="ErisPulse", help="称呼")

    def execute(self, args: Namespace) -> None:
        print(f"你好，{args.name}")
```

## 声明入口点

```toml
[project.entry-points."erispulse.cli.commands"]
hello = "erispulse_cli_hello.command:HelloCommand"
```

入口点可指向 `Command` 子类，也可指向含多个 `Command` 子类的模块——后者会把模块内所有子类逐个注册。

## 安装并验证

```bash
pip install -e .
epsdk hello --name 世界
epsdk hi --name 世界
epsdk --help
```

帮助主表按 `category` 分组，你的命令出现在对应分组下。

## 本地预览

不装包也能看命令样式（模板自带，属手工脚本，不进 CI）：

```bash
PYTHONPATH=src python tests/manual/preview.py hello --name 世界
PYTHONPATH=src python tests/manual/preview.py hello --help
```



### CLI 扩展核心概念

# CLI 扩展核心概念

> [!TIP]
> **什么时候需要读这篇**：当你已跑通模板，要搞清命令归类、入口点发现顺序、框架软依赖探测与文案 i18n 回落。还没跑通模板先看[CLI 扩展开发入门](getting-started.md)。

## Command 契约

| 成员 | 必填 | 说明 |
|---|---|---|
| `name` | 是 | 子命令名，`epsdk <name>` |
| `description` | 是 | 帮助文本，同时是 `help` 属性的返回值 |
| `aliases` | 否 | 简写列表，如 `["i", "add"]` |
| `category` | 否 | 主帮助分组标识，空串归入 `misc` |
| `min_sdk_version` | 否 | 类属性，运行时最低 SDK 版本（脚手架地板 `2.13.0.dev0`）；`epsdk` 加载期校验，不满足时报错并跳过注册 |
| `add_arguments(parser)` | 是 | 只注册参数，不执行副作用 |
| `execute(args)` | 是 | 同步方法，接收解析后的 `Namespace` |

`category` 取值：

| 值 | 归类 |
|---|---|
| `project` | 项目级操作 |
| `components` | 适配器 / 模块 / 驱动等组件管理 |
| `config` | 配置读写 |
| `misc` | 其它（默认） |

## 发现机制

`epsdk` 启动时两条发现路径并存：

1. 内置命令：包内扫描 `ErisPulse/CLI/commands/`
2. 外部命令：扫描 entry-points 组 `erispulse.cli.commands`

外部入口点的值可以是 `Command` 子类，也可以是模块；指向模块时，模块内所有 `Command` 子类被逐个实例化注册。

加载失败不中断 CLI：入口点导入失败、实例化失败分别打印告警并跳过该命令，其余命令照常可用。

外部命令注册前校验 `min_sdk_version` 声明（与模块 / 适配器同口径）：不满足时明确报错并跳过该命令，未声明放行。

命令名在注册表内互斥，与内置命令同名会冲突——取名前先 `epsdk --help` 查一遍。

## 框架软依赖

CLI 扩展不硬绑定框架版本：`dependencies` 留空，运行时探测。这样框架未安装时包仍可导入，便于离线测试。

```python
def _framework_version() -> str:
    try:
        from ErisPulse import __version__ as fw_version
    except Exception:
        return "unknown"
    return str(fw_version)
```

用到新 API 时在文档注明最低版本，不在运行时做版本分支兜底。

## 文案 i18n

文案集中在键表，缺语言回落 `en`，不散落硬编码：

```python
_I18N = {
    "greeting": {"zh-CN": "你好，{name}", "en": "Hello, {name}"},
}


def _t(key: str, lang: str, **fmt: str) -> str:
    table = _I18N.get(key, {})
    text = table.get(lang) or table.get("en") or key
    return text.format(**fmt) if fmt else text
```

语言来源优先取用户显式参数，其次框架语言设置。

## 输出与退出

`execute` 内用 `print` 或框架 `console` 输出；结构化输出给 `--json` 开关，便于脚本消费。`execute` 不得抛出未捕获异常——失败路径打印可读错误并返回，不让 traceback 直接甩给用户。



### CLI 扩展最佳实践

# CLI 扩展最佳实践

> [!TIP]
> **什么时候需要读这篇**：当你的命令要发布给别人用，或要保住已发布命令的兼容性。只想把命令跑通先看[CLI 扩展开发入门](getting-started.md)。

## 兼容优先

已发布的命令名、别名、参数名与输出结构是对外契约：

- 命令名与别名不改、不删；要换名就加新命令，旧名保留一个过渡版本
- 参数只增不改语义；新增参数给默认值，旧调用零改动可用
- `--json` 输出结构只增字段，不改字段名与类型
- 行为变更走新开关，不静默改默认行为

## 测试离线

单元测试禁真实网络请求、禁读用户 config、禁硬编码真实凭据。命令的参数注册与执行是纯本地行为，可离线断言：

```python
from argparse import ArgumentParser, Namespace

from erispulse_cli_hello.command import HelloCommand


def test_metadata():
    cmd = HelloCommand()
    assert cmd.name == "hello"
    assert cmd.description


def test_add_arguments():
    parser = ArgumentParser()
    HelloCommand().add_arguments(parser)
    args = parser.parse_args(["--name", "世界"])
    assert args.name == "世界"


def test_execute(capsys):
    HelloCommand().execute(Namespace(name="世界"))
    assert "世界" in capsys.readouterr().out
```

异常路径与正常路径同等对待：缺参数、非法取值、框架未安装都要有断言。修 bug 先有红测试。

手工预览脚本入 `tests/manual/`，由 conftest `collect_ignore` 排除，不进 CI。

## 入口点契约

entry-point 键与命令 `name` 保持一致，值指向真实的类路径。改名后先验证入口点可解析：

```python
import importlib

module, _, attr = "erispulse_cli_hello.command:HelloCommand".partition(":")
cls = getattr(importlib.import_module(module), attr)
assert cls.name == "hello"
```

## 版本与发布

版本号三处一致：`pyproject.toml`、包内 `__version__`、`CHANGELOG.md`。CHANGELOG 记净差异，同主题更新既有条目为最终形态。

发布走 GitHub Release 触发 PyPI（trusted publisher），不本地上传。新包首次发布前需在 PyPI 配置 pending publisher（owner / repo / workflow 名三者与仓库一致）。

## 仓库门禁

每个活跃仓库须有 lint + test + build 门禁，默认分支 CI 绿且阻断。模板仓已带 `.github/workflows/`，改名后沿用即可。



### 发布与模块商店指南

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



### 适配器系统 API

# 适配器系统 API

> [!TIP]
> **什么时候需要读这篇**：当你需要管理适配器（获取实例、启停、查 Bot 在线状态）、用 Send DSL 发消息、注册中间件，或为适配器接入 Bot 状态上报（meta 事件）时查阅本文。不需要则跳过。

本文档详细介绍了 ErisPulse 适配器系统的 API。

## Adapter 管理器

### 获取适配器

```python
from ErisPulse import sdk

# 通过名称获取适配器
adapter = sdk.adapter.get("platform_name")

# 或者也可以直接通过属性访问
adapter = sdk.adapter.platform_name
```

### 使用适配器事件监听
> 一般情况下，更建议使用`Event`模块进行事件的监听/处理;
>
> 同时`Event`模块提供了强大的包装器，可以为您的模块开发带来更多便利

```python
# 监听 OneBot12 标准事件
@sdk.adapter.on("message")
async def handle_message(event):
    pass

# 监听特定平台的标准事件
@sdk.adapter.on("message", platform="yunhu")
async def handle_yunhu_message(event):
    pass

# 监听平台原生事件
@sdk.adapter.on("raw_event", raw=True, platform="yunhu")
async def handle_raw_event(data):
    pass
```

### 适配器管理

```python
# 获取所有平台
platforms = sdk.adapter.platforms

# 检查适配器是否存在
exists = sdk.adapter.exists("platform_name")

# 启用/禁用适配器
sdk.adapter.enable("platform_name")
sdk.adapter.disable("platform_name")

# 启动/关闭适配器
# 以下方法都只展示了传入参数的情况，无参数时代表启动/停止全部已注册适配器
await sdk.adapter.startup(["platform1", "platform2"])
await sdk.adapter.shutdown(["platform1", "platform2"])

# 检查适配器是否正在运行
is_running = sdk.adapter.is_running("platform_name")

# 列出所有正在运行的适配器
running = sdk.adapter.list_running()

# 读取适配器元信息（对齐 module.get_meta，供面板 / 商店等消费）
info = sdk.adapter.get_info("platform_name")   # 注册信息（meta + 类名，json-safe）
meta = sdk.adapter.get_meta("platform_name")   # 介绍元信息（description 支持 i18n 解析）
raw = sdk.adapter.get_meta("platform_name", resolve_i18n=False)  # 透传原始 i18n 字典
```

## 中间件

中间件在事件分发到处理器之前执行，可以对事件数据进行修改、过滤或记录。

### 注册中间件

```python
@sdk.adapter.middleware
async def my_middleware(event):
    sdk.logger.info(f"中间件处理: {event}")
    return event
```

### 中间件执行模型

- **执行顺序**：中间件按注册顺序执行（先注册先执行）
- **数据传递**：每个中间件接收上一个中间件返回的 `event` 数据；如果某个中间件返回 `None`，则忽略该返回值并保留原数据继续传递（同时输出 `warning` 级别日志）
- **修改数据**：中间件可以修改事件数据并返回修改后的字典
- **事件否决**：中间件显式返回 `False` 时否决事件——事件被丢弃，不进入任何处理器、无任何出站副作用；否决时输出 TRACE 日志并触发 `adapter.event.blocked` 生命周期钩子（携带中间件名与完整事件）

```python
@sdk.adapter.middleware
async def add_timestamp(event):
    event["processed_at"] = time.time()
    return event

@sdk.adapter.middleware
async def filter_spam(event):
    if event.get("detail_type") == "private":
        text = event.get("alt_message", "")
        if "垃圾广告" in text:
            return False  # 否决：事件被丢弃，不进入任何处理器
    return event
```

> **注意**：只有显式返回 `False` 才否决事件（返回空字典 / `0` / `""` 等 falsy 值不否决）；
> 返回 `None` 仍然是放行且载荷不变。否决后的事件可通过监听
> `adapter.event.blocked` 钩子进行审计与排查"事件为什么没响应"。

## Send 消息发送

### 基本发送

```python
# 获取适配器
adapter = sdk.adapter.get("platform")

# 发送文本消息
await adapter.Send.To("user", "123").Text("Hello")

# 发送图片消息
await adapter.Send.To("group", "456").Image("https://example.com/image.jpg")
```

### 指定发送账号

```python
# 使用账户名
await adapter.Send.Using("account1").To("user", "123").Text("Hello")

# 使用账户 ID
await adapter.Send.Using("bot_id").To("user", "123").Text("Hello")
```

### 查询支持的发送方法

```python
# 列出平台支持的所有发送方法
methods = sdk.adapter.list_sends("onebot11")
# 返回: ["Text", "Image", "Voice", "Markdown", ...]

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

### 链式修饰

```python
# @用户
await adapter.Send.To("group", "456").At("789").Text("你好")

# @全体成员
await adapter.Send.To("group", "456").AtAll().Text("大家好")

# 回复消息
await adapter.Send.To("group", "456").Reply("msg_id").Text("回复内容")

# 组合使用
await adapter.Send.To("group", "456").At("789").Reply("msg_id").Text("回复@的消息")
```

## API 调用

### call_api 方法

> **注意**：`call_api` 是直接调用平台原生 API 的底层方法，各平台的参数和返回值可能不同，请参考对应平台适配器文档。**推荐使用 Send DSL 发送消息**，仅在 Send DSL 不支持的场景（如获取平台特有的数据、调用平台管理接口等）中使用 `call_api`。

```python
# 调用平台 API
result = await adapter.call_api(
    endpoint="/send",
    content="Hello",
    recvId="123",
    recvType="user"
)

# 标准化响应
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "msg_id",
    "message": "",
    "{platform}_raw": raw_response
}
```

## 适配器基类

### BaseAdapter 方法

```python
from ErisPulse import sdk
from ErisPulse.Core import BaseAdapter

class MyAdapter(BaseAdapter):
    def __init__(self):
        super().__init__()
        self.sdk = sdk
        # 初始化适配器
        pass
    
    async def start(self):
        """启动适配器（必须实现）"""
        pass
    
    async def shutdown(self):
        """关闭适配器（必须实现）"""
        pass
    
    async def call_api(self, endpoint: str, **params):
        """调用平台 API（必须实现）"""
        pass
```

### Send 嵌套类

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        def Text(self, text: str):
            """发送文本消息"""
            import asyncio
            return asyncio.create_task(
                self._adapter.call_api(
                    endpoint="/send",
                    content=text,
                    recvId=self._target_id,
                    recvType=self._target_type
                )
            )
```

## Bot 状态管理

适配器通过发送 OneBot12 标准的 **`meta` 事件**来告知框架 Bot 的连接状态。系统自动从中提取 Bot 信息进行状态追踪。

### meta 事件上报

适配器通过 `meta` 事件上报 Bot 状态，三种 `detail_type`：`connect`（注册上线）、`heartbeat`（心跳保活）、`disconnect`（标记离线）。推荐用 `emit_meta()` 一行发送；即使不发 meta 事件，框架也会从普通事件（message/notice/request）的 `self` 字段自动发现 Bot。

- **meta 事件格式与发送方式**（何时发送、`emit_meta()` 用法、手动构造格式）见 [适配器最佳实践 - Bot 状态管理与 Meta 事件](../developer-guide/adapters/best-practices.md#bot-状态管理与-meta-事件)
- **自动发现机制与框架行为**见 [适配器核心概念 - Bot 状态管理](../developer-guide/adapters/core-concepts.md#bot-状态管理)

### 查询 Bot 状态

```python
# 获取所有适配器与 Bot 的完整状态（WebUI 友好）
summary = sdk.adapter.get_status_summary()
# {
#     "adapters": {
#         "telegram": {
#             "status": "started",
#             "bots": {
#                 "123456": {
#                     "status": "online",
#                     "last_active": 1712345678.0,
#                     "info": {"nickname": "MyBot"}
#                 }
#             }
#         }
#     }
# }

# 列出所有 Bot
all_bots = sdk.adapter.list_bots()

# 列出指定平台的 Bot
tg_bots = sdk.adapter.list_bots("telegram")

# 获取单个 Bot 详情
info = sdk.adapter.get_bot_info("telegram", "123456")

# 检查 Bot 是否在线
if sdk.adapter.is_bot_online("telegram", "123456"):
    print("Bot 在线")
```

### Bot 状态值

| 状态 | 说明 |
|------|------|
| `online` | 在线（持续收到事件或适配器主动标记） |
| `offline` | 离线（适配器主动标记或系统关闭时自动设置） |
| `unknown` | 未知（仅注册但未确认状态） |

### 生命周期事件

| 事件名 | 触发时机 | 数据 |
|--------|---------|------|
| `adapter.bot.online` | 首次自动发现新 Bot | `{platform, bot_id, status}` |
| `adapter.status.change` | 适配器状态变化 | `{platform, status}`，status 完整取值：`starting` / `started` / `start_failed` / `stopping` / `stopped` / `stop_failed` / `skipped-dependency`（所依赖的适配器未就绪而跳过启动）/ `disabled`（配置禁用） |

```python
# 监听 Bot 上线事件
@sdk.lifecycle.on("adapter.bot.online")
def on_bot_online(event):
    print(f"Bot 上线: {event['data']['platform']}/{event['data']['bot_id']}")

# 监听适配器状态变化
@sdk.lifecycle.on("adapter.status.change")
def on_status_change(event):
    print(f"适配器状态: {event['data']['platform']} -> {event['data']['status']}")
```

> 系统关闭时（`shutdown`），所有 Bot 会自动被标记为 `offline`。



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



### 事件转换标准

# 适配器标准化转换规范

> [!TIP]
> **什么时候需要读这篇**：当你在适配器中把平台原生事件转换为 OneBot12 标准事件——确认必须字段、消息段结构、扩展字段命名（`{platform}_` 前缀）、会话类型推断时对照本文。不需要则跳过。

## 1. 核心原则
1. 标准与扩展分层：OneBot12 基线字段遵循原规范；ErisPulse 共享扩展和平台扩展不得标为 OneBot12 标准。
2. 明确扩展：既有平台扩展沿用已发布名称；新增扩展推荐 OneBot12 的 `<prefix>.` 命名，声明要求见[标准化指南](standardization-guide.md#3-标准化工作流新能力如何进入标准)。
3. 数据完整：原始事件数据以深拷贝保存在 `{platform}_raw`，原始事件类型保存在 `{platform}_raw_type`；这两个字段属于 ErisPulse 约定。
4. 时间统一：事件时间为秒级 Unix 时间戳，保留小数精度；平台毫秒时间由转换器换算，不按固定十位整数截断。
5. 平台统一：ErisPulse 顶层 `platform` 与适配器注册的平台标识一致；OB12 的机器人平台标识位于 `self.platform`。

## 2. 标准字段要求

### 2.1 基本字段
| 字段 | 类型 | 说明 |
|------|------|------|
| id | string | 所有事件必有的唯一标识符，不等同于消息 ID |
| time | float64 | 所有事件必有的 Unix 时间戳，单位为秒，允许小数 |
| type | string | 所有事件必有；仅为 `meta`、`message`、`notice`、`request` 之一 |
| detail_type | string | 所有事件必有的详细类型；仅消息事件按会话类型解释 |
| sub_type | string | 所有事件必有的子类型；无细分时为空字符串 |
| self | object | OB12 非元事件必有的机器人自身标识；元事件按其具体定义提供 |
| self.platform | string | self 对象中的机器人平台名称 |
| self.user_id | string | self 对象中的机器人用户 ID |
| platform | string | ErisPulse 路由使用的顶层扩展字段，不是 OB12 基本字段 |

`BaseConverter.build_base_event()` 生成公共骨架和空 `sub_type`，子类仍须填入 `type`、`detail_type` 及具体事件字段；它不是完整事件的校验器。2.13 起默认时间保留小数精度，原始事件按深拷贝保存。

> **账户扩展边界**：`self.account_id` 是 ErisPulse 的账户路由扩展，不替代 OB12 非元事件的 `self.user_id` 字段；平台尚未提供用户标识时保留空字符串，并按 §6.6 提供账户路由信息。

**detail_type 规范**：
- OB12 标准消息类型为 `private`、`group`、`channel`。
- `user`、`guild`、`thread` 是 ErisPulse 接受的扩展类型，不是 OB12 标准消息类型。
- notice / request 使用各自的事件语义类型，不能一律填会话类型；详见 §9 和[会话类型标准](session-types.md)。

### 2.2 消息事件字段
| 字段 | 类型 | 说明 |
|------|------|------|
| message_id | string | 消息ID（OneBot12 基线标准必选字段，适配器必须产出事件顶层） |
| message | array | 消息段数组 |
| alt_message | string | 消息段备用文本 |
| user_id | string | 用户ID |
| user_nickname | string | 用户昵称（可选） |

### 2.3 通知事件字段
| 字段 | 类型 | 说明 |
|------|------|------|
| user_id | string | 用户ID |
| user_nickname | string | 用户昵称（可选） |
| operator_id | string | 操作者ID（可选） |

### 2.4 请求事件字段

以下为 ErisPulse Request DSL 使用的扩展契约；OB12 定义了 `request` 基本类型，不据此规定通用的好友/群请求动作。

| 字段 | 类型 | 说明 |
|------|------|------|
| user_id | string | 用户ID |
| user_nickname | string | 用户昵称（可选） |
| comment | string | 请求附言（可选） |
| request_id | string | 请求标识符（**强烈推荐**，用于同意/拒绝请求操作） |

**`request_id` 字段说明**：
- `request_id` 是请求事件的唯一操作标识符，用于通过 `Request` DSL 执行同意/拒绝操作
- 适配器在转换请求事件时，应将平台原生的请求标识映射到此字段
- 如果平台本身没有请求ID，适配器应生成一个唯一标识（如基于时间戳+用户ID的哈希）
- 当 `request_id` 缺失时，`event.approve()` / `event.reject()` 将抛出 `ValueError`

## 3. 事件格式示例

### 3.1 消息事件 (message)
```json
{
  "id": "1234567890",
  "time": 1752241223,
  "type": "message",
  "detail_type": "group",
  "sub_type": "",
  "message_id": "message_123",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "message": [
    {
      "type": "text",
      "data": {
        "text": "抽奖 超级大奖"
      }
    }
  ],
  "alt_message": "抽奖 超级大奖",
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "yunhu_raw": {},
  "yunhu_raw_type": "message.receive.normal",
  "yunhu_command": {
    "name": "抽奖",
    "args": "超级大奖"
  }
}
```

### 3.2 通知事件 (notice)
```json
{
  "id": "1234567891",
  "time": 1752241224,
  "type": "notice",
  "detail_type": "group_member_increase",
  "sub_type": "",
  "platform": "yunhu",
  "self": {
    "platform": "yunhu",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "operator_id": "",
  "yunhu_raw": {},
  "yunhu_raw_type": "bot.followed"
}
```

### 3.3 请求事件 (request)
```json
{
  "id": "1234567892",
  "time": 1752241225,
  "type": "request",
  "detail_type": "friend",
  "sub_type": "",
  "platform": "onebot11",
  "self": {
    "platform": "onebot11",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "comment": "请加好友",
  "request_id": "req_abc123",
  "onebot11_raw": {},
  "onebot11_raw_type": "request"
}
```

## 4. 消息段标准

### 4.1 标准消息段

标准消息段**不需要**平台前缀。

| 类型 | 说明 | data 字段 |
|------|------|----------|
| `text` | 纯文本 | `text: str` |
| `image` | 图片 | `file_id: str` |
| `voice` | 语音（当场录制的声音，区别于 `audio`） | `file_id: str` |
| `audio` | 音频（可直接播放的音乐文件，区别于 `voice`） | `file_id: str` |
| `video` | 视频 | `file_id: str` |
| `file` | 文件 | `file_id: str` |
| `mention` | @用户 | `user_id: str` |
| `mention_all` | @全体成员 | `data: {}`，不省略 data 对象 |
| `reply` | 回复 | `message_id: str`, `user_id: str`（回复的原发送者，发送时可省略 user_id） |
| `location` | 位置 | `latitude: float`, `longitude: float`, `title: str`, `content: str` |

`face`（`id: str`）和 `keyboard`（`rows: list[list[button]]`，见 §4.1.1）是 ErisPulse 共享扩展段，不是 OneBot12 基线消息段；既有段名保持不变。

> **便利接口不等于协议字段**：`file`（URL / 本地路径 / bytes）、`url`、`filename`、`mention.data.user_name` 属于 ErisPulse 或平台扩展。`BaseConverter.image(file)` 当前生成 `data.file` 直传形态，不自动注册 OB12 文件资源；需要输出 OB12 媒体段时使用 `file_id`，其可解析性由适配器的文件动作实现保证。框架已内置统一默认文件资源后端（`sdk.file`，`ep:` 前缀 file_id），详见 [API 动作标准 §3.5](api-action-spec.md#35-文件资源操作)。

**媒体段 `file` 字段格式**（发送方向，`image` / `audio` / `video` / `file` 通用）：

| 形态 | 示例 | 适配器要求 |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/a.png` | **必须**接受 |
| 本地文件路径 | `/tmp/a.png`、`C:\tmp\a.png` | **必须**接受 |
| 二进制数据 | `bytes` | **必须**接受 |
| `file://` URI / Base64 / Data URI | `file:///tmp/a.png`、`data:image/png;base64,...` | **应当**接受 |

> 完整的媒体发送协议（形态判定顺序、文件名推导、能力降级阶梯）见
> [发送方法规范 §2.1](send-method-spec.md#21-媒体消息发送协议image--voice--video--file)。

**字段方向语义**：

- `file`：**发送方向**的内容来源（上述形态）；**接收方向**由适配器填平台可取回的形态
  （通常为可下载 URL，或 `get_file` 类动作可用的资源标识）
- `url`：接收方向的平台回链（适配器转换平台事件时尽可能填入，供模块直接取用）；发送方向可不填
- `filename`：`file` 段的文件名（发送方向可选，缺省时适配器按
  [发送方法规范 §2.1.3](send-method-spec.md) 的推导顺序生成；接收方向**应当**填平台原始文件名）

```json
{
  "type": "text",
  "data": {
    "text": "Hello World"
  }
}
```

### 4.1.1 keyboard 按钮/内联键盘段（跨平台通用）

按钮/内联键盘在多个平台（Telegram / 云湖 / QQBot / Kook / Discord 等）均有对应能力，
属于**ErisPulse 跨平台共享扩展**，沿用既有 `keyboard` 段名，不归入 OB12 基线。适配器应将该段转换为
平台原生结构；平台原生扩展段（如 `telegram_inline_keyboard`）继续保留透传。

```json
{
  "type": "keyboard",
  "data": {
    "rows": [
      [
        {"label": "选项A", "type": "callback", "data": "vote:A"},
        {"label": "官网",   "type": "link",     "data": "https://example.com"}
      ]
    ]
  }
}
```

**字段说明：**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `rows` | 二维数组 | 是 | 每个子数组为一行按钮 |
| `rows[][].label` | str | 是 | 按钮显示文本 |
| `rows[][].type` | str | 是 | `callback`（点击回传数据）/ `link`（跳转URL） |
| `rows[][].data` | str | 是 | 回调数据（type=callback）或跳转地址（type=link） |
| `rows[][].*` | Any | 否 | 平台特有可选字段（如 `web_app`、`menus`），适配器按能力映射或忽略 |

**适配器转换参考**（完整映射与交互回调事件标准见 [跨平台交互组件标准](standardization-guide.md)）：

| 平台 | 标准段 → 平台原生 |
|------|------------------|
| Telegram | `inline_keyboard`：`[{text, callback_data \| url}]` |
| 云湖 | `buttons`：`[{label, action_type: 2=回调 \| 1=跳转, ...}]` |
| QQBot | `keyboard.content.rows`：`[{label, type: 2=回调 \| 0=跳转, data}]`（需 markdown 类型消息） |
| Kook | 卡片 action-group 模块 |
| Discord | components：`action_row` + `buttons`（custom_id/url） |

### 4.2 平台扩展消息段

平台特有的消息段需要添加平台前缀：

```json
// 云湖 - 表单
{"type": "yunhu_form", "data": {"form_id": "123456", "form_name": "报名表"}}

// Telegram - 贴纸
{"type": "telegram_sticker", "data": {"file_id": "CAACAgIAAxkBAA...", "emoji": "😂"}}
```

**扩展消息段要求**：
1. **data 内部字段不加前缀**：`{"type": "yunhu_form", "data": {"form_id": "..."}}` 而非 `{"type": "yunhu_form", "data": {"yunhu_form_id": "..."}}`
2. **提供降级方案**：模块可能不识别扩展消息段，适配器应在 `alt_message` 中提供文本替代
3. **文档完备**：每个扩展消息段必须在适配器文档中说明 `type`、`data` 结构和使用场景

## 5. 未知事件处理

无法识别且无法映射的原始事件，可以记录诊断并返回 `None`；不得新增 `type="unknown"`。如需上报扩展通知，使用 `type="notice"`，在 `detail_type` 中声明扩展语义，并保留必需字段：

```json
{
  "id": "1234567893",
  "time": 1752241223.125,
  "type": "notice",
  "detail_type": "yunhu.unrecognized_event",
  "sub_type": "",
  "platform": "yunhu",
  "self": {"platform": "yunhu", "user_id": "bot_123"},
  "yunhu_raw": {"type": "special_event"},
  "yunhu_raw_type": "special_event"
}
```

此处的扩展通知名称仅为示例，需要由适配器声明和实现，框架不会自动生成。

---

## 6. 扩展命名规范

OneBot12 推荐扩展名称使用 `<prefix>.` 前缀，前缀格式为 `[_a-z]+`，但不强制所有扩展带前缀。ErisPulse 已发布的 `{platform}_` 字段和消息段继续按既有名称消费，不机械改名；新增扩展推荐点号命名，名称、版本和兼容范围应随适配器公开。

命名中的点号属于完整键名，例如 `event.get("telegram.topic_id")`，不表示嵌套属性访问。给标准段添加额外参数与定义新扩展段是不同情况：前者推荐参数带前缀，后者的 `data` 字段可自行命名，但不得使用顶层参数名 `type`。

### 6.1 字段命名

**既有字段约定**：`{platform}_{field_name}`

```
平台前缀    字段名            完整字段名
────────    ───────          ──────────
yunhu       command           yunhu_command
telegram    sticker_file_id   telegram_sticker_file_id
onebot11    anonymous         onebot11_anonymous
email       subject           email_subject
```

**要求**：
- `platform` 必须与适配器注册时的平台名完全一致（大小写敏感）
- `field_name` 使用 `snake_case` 命名
- 禁止使用双下划线 `__` 开头（Python 保留）
- 禁止与标准字段同名（如 `type`、`time`、`message` 等）

### 6.2 消息段类型命名

**既有消息段约定**：`{platform}_{segment_type}`；新增扩展段推荐 `<prefix>.<segment_type>`。

标准消息段类型（`text`、`image`、`audio`、`video`、`mention`、`reply` 等）**不得**添加平台前缀。只有平台特有的消息段类型才需要添加前缀。

### 6.3 原始数据字段命名

以下字段名是**保留字段**，所有适配器必须遵循：

| 保留字段 | 类型 | 说明 |
|---------|------|------|
| `{platform}_raw` | `any` | 平台原始事件数据的完整副本 |
| `{platform}_raw_type` | `string` | 平台原始事件类型标识 |

**要求**：
- `{platform}_raw` 必须是原始数据的深拷贝，而非引用
- `{platform}_raw_type` 必须是字符串，即使平台使用数字类型也要转换为字符串
- 这两个字段在所有事件中**必须存在**（无法获取时为 `null` 和空字符串 `""`）

### 6.4 平台特有字段示例

```json
{
  "yunhu_command": {
    "name": "抽奖",
    "args": "超级大奖"
  },
  "yunhu_form": {
    "form_id": "123456"
  },
  "telegram_sticker": {
    "file_id": "CAACAgIAAxkBAA..."
  }
}
```

### 6.5 嵌套扩展字段

扩展字段可以是简单值，也可以是嵌套对象：

```json
{
  "telegram_chat": {
    "id": 123456,
    "type": "supergroup",
    "title": "My Group"
  },
  "telegram_forward_from": {
    "user_id": "789",
    "user_name": "ForwardUser"
  }
}
```

**嵌套字段要求**：
- 顶层键必须带平台前缀
- 嵌套内部字段**不添加**平台前缀
- 嵌套深度建议不超过 3 层

### 6.6 `self` 字段扩展

`self` 对象的标准必选字段（`platform`、`user_id`）见 §2.1，以下是 ErisPulse 扩展的可选字段：

| 字段 | 类型 | 说明 |
|------|------|------|
| `self.user_name` | `string` | 机器人昵称 |
| `self.avatar` | `string` | 机器人头像 URL |
| `self.account_id` | `string` | **限定扩展键（账户名代位）**：动态注入的账户在尚未获取机器人 `user_id` 时，以账户名 / 账户标识代位填充，保证事件可归属；`self.user_id` 可用后必须优先填入。框架按 `account_id or user_id` 口径兼容两者——账户名代位时 `reply()` 绑定经账户名匹配解析回正确账户；入站作用域 / 身份 Bot 级判定以 `self.user_id` 为键（缺失时回退 `self.account_id`），`account_id` 不用于入站 Bot 级绑定 |

> **运行期边界：事件必须始终携带 `self.user_id`（含绑定未建立的窗口）**。连接层在绑定表回填、connect meta 到达之前收到的事件，同样要注入已知标识：机器人 `user_id` 尚未获取时以账户名填充 `self.account_id` 代位（框架按 `account_id or user_id` 口径解析，账户名可经账户名匹配路由回正确账户），已获取则优先填 `self.user_id`——框架在事件的任何阶段都需要能判断「这条事件来自哪个账户」。缺失时的后果是确定的：`event.reply()` 不注入账户、未指定账户的发送回落第一个启用账户，多账户适配器即表现为「从默认账户发出」。

> **Bot 状态追踪**：适配器通过发送 `type: "meta"` 事件告知框架 Bot 的连接状态。支持的 `detail_type`：`connect`（上线）、`heartbeat`（心跳）、`disconnect`（离线）。系统自动从中提取 `self` 字段的 Bot 元信息进行状态追踪。此外，普通事件中的 `self` 字段也会自动发现 Bot。详见 [适配器系统 API - Bot 状态管理](../api-reference/adapter-system.md)。

---

## 7. 会话类型扩展

OneBot12 标准消息类型与 ErisPulse 扩展类型应分别识别：

| 类型 | 归属 | 说明 |
|------|------|------|
| `private` | OneBot12 | 一对一私聊，包含 `user_id` |
| `group` | OneBot12 | 群聊，包含 `group_id`、`user_id` |
| `channel` | OneBot12 | 频道消息，包含 `guild_id`、`channel_id`、`user_id` |
| `user` | ErisPulse 扩展 | SDK 私聊发送目标名，也接受为扩展接收类型 |
| `guild` | ErisPulse 扩展 | 服务器/社区会话；不同于 OB12 channel 消息中的 guild_id |
| `thread` | ErisPulse 扩展 | 话题/子频道会话 |

**适配器自定义类型扩展**：

```python
from ErisPulse.Core.Event.session_type import register_custom_type

# 在适配器启动时注册
register_custom_type(
    receive_type="email",      # 接收事件中的 detail_type
    send_type="email",         # 发送时的目标类型
    id_field="email_id",       # 对应的 ID 字段名
    platform="email"           # 平台标识
)
```

**自定义类型要求**：
- 必须在适配器 `start()` 时注册，在 `shutdown()` 时注销
- `receive_type` 不应与标准类型重名
- `id_field` 应遵循 `{目标}_id` 的命名模式

> 完整的会话类型定义和映射关系参见 [会话类型标准](session-types.md)。

---

## 8. 模块开发者指南

### 8.1 访问扩展字段

```python
from ErisPulse.Core.Event import message

@message()
async def handle_message(event):
    # 访问标准字段
    text = event.get_text()
    user_id = event.get_user_id()

    # 访问平台扩展字段 - 方式1：直接 get
    yunhu_command = event.get("yunhu_command")

    # 访问平台扩展字段 - 方式2：点式访问（Event 包装类）
    # event.yunhu_command

    # 访问原始数据
    raw_data = event.get("yunhu_raw")
    raw_type = event.get_raw_type()

    # 判断平台
    platform = event.get_platform()
    if platform == "yunhu":
        pass
    elif platform == "telegram":
        pass
```

### 8.2 处理扩展消息段

```python
@message()
async def handle_message(event):
    message_segments = event.get("message", [])

    for segment in message_segments:
        seg_type = segment.get("type")
        seg_data = segment.get("data", {})

        if seg_type == "text":
            text = seg_data["text"]
        elif seg_type.startswith("yunhu_"):
            if seg_type == "yunhu_form":
                form_id = seg_data["form_id"]
        elif seg_type.startswith("telegram_"):
            if seg_type == "telegram_sticker":
                file_id = seg_data["file_id"]
```

### 8.3 最佳实践

1. **优先使用标准字段**：不要假设扩展字段一定存在
2. **平台判断**：通过 `event.get_platform()` 判断平台，而非通过扩展字段是否存在来推断
3. **优雅降级**：无法处理扩展消息段时，使用 `alt_message` 作为兜底
4. **不要硬编码前缀**：使用 `platform` 变量动态拼接

```python
# ✅ 推荐
platform = event.get_platform()
raw_data = event.get(f"{platform}_raw")

# ❌ 不推荐
raw_data = event.get("yunhu_raw")
```

### 8.4 请求事件处理

模块开发者可以通过 `event.approve()` 和 `event.reject()` 对请求事件进行操作：

```python
from ErisPulse.Core.Event import request

# 好友请求：自动同意
@request.on_friend_request()
async def handle_friend_request(event):
    user_name = event.get_user_nickname() or event.get_user_id()
    comment = event.get_comment()
    
    # 同意请求
    result = await event.approve()
    if result.get("status") == "ok":
        print(f"已同意 {user_name} 的好友请求")
    else:
        print(f"同意好友请求失败: {result.get('message')}")

# 群邀请：根据条件决定
@request.on_group_request()
async def handle_group_request(event):
    comment = event.get_comment()
    
    # 拒绝请求
    result = await event.reject(comment="暂不加入新群")
```

**通过适配器直接操作**（适用于非事件处理器场景）：

```python
from ErisPulse import adapter

# 通过 request_id 直接操作
await adapter.myplatform.Request("req_abc123").accept()
await adapter.myplatform.Request("req_abc123").reject()

# 指定 Bot 账号操作
await adapter.myplatform.Request("req_abc123").Using("bot1").accept()

# 附带备注
await adapter.myplatform.Request("req_abc123").accept(comment="欢迎")
```

---

## 9. notice / request 事件的会话类型推断

### 9.1 问题背景

notice 事件和 request 事件的 `detail_type` 是**语义子类型**（如 `group_member_increase`、`friend_increase`），不是会话类型（如 `group`、`private`）。

```
type        detail_type                  含义            会话类型
────        ───────────                  ────            ────────
message     group                        群聊消息         group（detail_type 即会话类型）
message     private                      私聊消息         private（detail_type 即会话类型）
notice      group_member_increase        群成员增加       group（需从 group_id 推断）
notice      friend_increase              好友增加         private（需从 user_id 推断）
request     friend                       好友请求         private（需从 user_id 推断）
request     group                        群请求           group（detail_type 即会话类型）
```

### 9.2 推断规则

`infer_receive_type()` 的推断顺序：

1. 如果 `detail_type` 是已知会话类型（`private`/`group`/`channel`/`guild`/`thread`/`user`），直接使用
2. 如果 `detail_type` 是自定义会话类型，直接使用
3. 否则（notice/request 的语义子类型），根据 ID 字段推断：
   - 有 `group_id` → `"group"`
   - 有 `channel_id` → `"channel"`
   - 有 `guild_id` → `"guild"`
   - 有 `thread_id` → `"thread"`
   - 有 `user_id` → `"private"`

### 9.3 `event.reply()` 目标推断

notice/request 事件中 `event.reply()` 的发送目标由会话类型推断决定：

- 群通知事件（含 `group_id`）→ 回复到**群**
- 好友通知事件（仅含 `user_id`）→ 回复到**用户私聊**

```python
from ErisPulse.Core.Event import notice

@notice.on_group_increase()
async def handle_welcome(event):
    group_id = event.get("group_id")    # "group_789"
    user_id = event.get("user_id")      # "user_456"

    # event.reply() 发送到群（group/group_789）
    await event.reply("欢迎入群！")

    # 如需通知管理员（私聊），显式指定目标：
    await adapter.Send.To("user", "admin_id").Text(f"新成员 {user_id} 加入了 {group_id}")
```

### 9.4 适配器开发建议

确保 notice/request 事件中包含正确的 ID 字段：

| detail_type | 必须包含的 ID 字段 | 推断的会话类型 |
|-------------|-------------------|---------------|
| `group_member_increase` | `group_id` + `user_id` | `group` |
| `group_member_decrease` | `group_id` + `user_id` | `group` |
| `friend_increase` | `user_id` | `private` |
| `friend_decrease` | `user_id` | `private` |
| `friend`（请求） | `user_id` | `private` |
| `group`（请求） | `group_id` | `group` |

---

## 10. 相关文档

**实现转换器时配套对照**：
- [会话类型标准](session-types.md) - 会话类型定义和映射关系
- [API 响应标准](api-response.md) - 适配器 API 响应格式标准

**同一适配器的发送侧**：
- [发送方法规范](send-method-spec.md) - Send 类的方法命名、参数规范及反向转换要求
- [API 动作标准](api-action-spec.md) - OneBot12 标准 API 动作的统一接口

**查各平台已知的扩展事件与消息段**：
- [各平台特性文档](../platform-guide/README.md) - 你可以访问此文档来了解各个平台特性以及已知的扩展事件和消息段等。



### API 响应标准

# ErisPulse 适配器标准化返回规范

> [!TIP]
> **什么时候需要读这篇**：当你在适配器中实现 `call_api` / Send / Request 的返回值，需要确认响应结构与返回码是否符合 ErisPulse 标准，或排查某个 `retcode` 的含义时对照本文。不需要则跳过。

## 1. 说明
为什么会有这个规范？

为了确保各平台发送接口返回统一性与OneBot12兼容性，ErisPulse适配器在API响应格式上采用了OneBot12定义的消息发送返回结构标准。

但ErisPulse的协议有一些特殊性定义:
- 1. 基础字段中，message_id是必须的，但OneBot12标准中无此字段
- 2. 返回内容中需要添加 {platform_name}_raw 字段，用于存放原始响应数据

## 2. 基础返回结构
所有动作响应必须包含以下基础字段：

| 字段名 | 数据类型 | 必选 | 说明 |
|-------|---------|------|------|
| status | string | 是 | 执行状态，必须是"ok"或"failed" |
| retcode | int64 | 是 | 返回码，遵循OneBot12返回码规则 |
| data | any | 是 | 响应数据，成功时包含请求结果，失败时为null |
| message_id | string | 是 | 消息ID，用于标识消息, 没有则为空字符串 |
| message | string | 是 | 错误信息，成功时为空字符串 |
| {platform_name}_raw | any | 否 | 原始响应数据 |

可选字段：
| 字段名 | 数据类型 | 必选 | 说明 |
|-------|---------|------|------|
| echo | string | 否 | 当请求中包含echo字段时，原样返回 |

## 3. 完整字段规范

### 3.1 通用字段

#### 成功响应示例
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
    "telegram_raw": {...}
}
```

#### 失败响应示例
```json
{
    "status": "failed",
    "retcode": 10003,
    "data": null,
    "message_id": "",
    "message": "缺少必要参数: user_id",
    "echo": "1234",
    "telegram_raw": {...}
}
```

### 3.2 返回码规范

#### 0 成功（OK）
- 0: 成功（OK）

#### 1xxxx 动作请求错误（Request Error）
| 错误码 | 错误名 | 说明 |
|-------|-------|------|
| 10001 | Bad Request | 无效的动作请求 |
| 10002 | Unsupported Action | 不支持的动作请求 |
| 10003 | Bad Param | 无效的动作请求参数 |
| 10004 | Unsupported Param | 不支持的动作请求参数 |
| 10005 | Unsupported Segment | 不支持的消息段类型 |
| 10006 | Bad Segment Data | 无效的消息段参数 |
| 10007 | Unsupported Segment Data | 不支持的消息段参数 |
| 10101 | Who Am I | 未指定机器人账号 |
| 10102 | Unknown Self | 未知的机器人账号 |

#### 2xxxx 动作处理器错误（Handler Error）
| 错误码 | 错误名 | 说明 |
|-------|-------|------|
| 20001 | Bad Handler | 动作处理器实现错误 |
| 20002 | Internal Handler Error | 动作处理器运行时抛出异常 |

#### 3xxxx 动作执行错误（Execution Error）
| 错误码范围 | 错误类型 | 说明 |
|-----------|---------|------|
| 31xxx | Database Error | 数据库错误 |
| 32xxx | Filesystem Error | 文件系统错误 |
| 33xxx | Network Error | 网络错误 |
| 34xxx | Platform Error | 机器人平台错误 |
| 35xxx | Logic Error | 动作逻辑错误 |
| 36xxx | I Am Tired | 实现决定罢工 |

#### 保留错误段
- 4xxxx、5xxxx: 保留段，不应使用
- 6xxxx～9xxxx: 其他错误段，供实现自定义使用

## 4. 实现要求
1. 所有响应必须包含status、retcode、data和message字段
2. 当请求中包含非空echo字段时，响应必须包含相同值的echo字段
3. 返回码必须严格遵循OneBot12规范
4. 错误信息(message)应当是人类可读的描述

### 4.1 响应构造助手：`make_response` / `make_error`

适配器构造标准响应统一用 `BaseAdapter` 上的两个助手，不必手写 dict：

```python
# 成功（send / call_api / _do_accept 等所有返回标准响应的位置）
return self.make_response(
    data=result,                    # 响应数据
    message_id=result.get("message_id", ""),
    raw=result,                     # 平台原始响应 → 自动挂到 {platform}_raw 字段
)

# 失败（status 固定 "failed"）
return self.make_error(
    retcode=34100,                  # 默认 34600（SDK Failure）；平台错误应传自定的 34xxx
    message="平台风控拒绝",
    raw=response,
)
```

| 助手 | 签名 | 语义 |
|------|------|------|
| `make_response` | `(*, status="ok", retcode=0, data=None, message_id="", message="", raw=None)` | 按标准结构组装；`raw` 非 `None` 时自动挂 `{platform}_raw` 键（平台名取 `self._platform`） |
| `make_error` | `(retcode=34600, message="", raw=None)` | `make_response(status="failed", ...)` 的快捷方式 |

> 手写等价 dict 亦合法（结构一致即可）；助手的价值是 `{platform}_raw` 的平台名拼接与字段完整性不遗漏。

## 5. 扩展规范

ErisPulse 在 OneBot12 标准返回结构之上做了以下扩展：

### 5.1 `message_id` 必选字段

OneBot12 标准中 `message_id` 位于 `data` 对象内部且非强制。ErisPulse 将其提升为顶层**必选**字段：

- 无法获取 `message_id` 时应设为空字符串 `""`
- 确保 `message_id` 始终存在，模块无需做 null 检查

> **注意区分两侧**：本节的顶层提升仅针对**动作响应**（出站）。入站 message **事件**的 `message_id` 是 OneBot12 基线顶层必选字段，见[事件转换标准](event-conversion.md)。

### 5.2 `{platform}_raw` 原始响应字段

返回值中应包含 `{platform}_raw` 字段，存放平台原始响应数据的完整副本：

```json
{
    "status": "ok",
    "retcode": 0,
    "data": {"message_id": "1234", "time": 1632847927},
    "message_id": "1234",
    "message": "",
    "telegram_raw": {
        "ok": true,
        "result": {"message_id": 1234, "date": 1632847927, ...}
    }
}
```

**要求**：
- `{platform}_raw` 必须是原始响应的深拷贝，而非引用
- `platform` 必须与适配器注册时的平台名完全一致（大小写敏感）
- 原始响应中的错误信息也应保留，便于调试

### 5.3 框架扩展返回码（34xxx 平台错误段的低三位自定义）

OneBot12 规范允许实现自定义 `3xxxx` 的低三位。`34xxx` 语义为 **Platform Error**
（机器人平台错误，如平台限制导致失败）。`34xxx` 内部按职责分层使用：

| 低三位段 | 归属 | 用途 |
|---------|------|------|
| `340xx` | 适配器实现 | 请求操作族（Request Not Found / Already Handled / Not Supported / Permission Denied，见 request-action-spec §7） |
| `341xx`～`345xx` | 适配器实现 | 平台侧权限 / 风控 / 账号限制等错误（实现自定低三位，原始错误放 `{platform}_raw`） |
| `346xx` | **ErisPulse 框架（保留）** | 框架自身拦截与通用失败，适配器/模块请勿占用 |
| `347xx`～`349xx` | 适配器实现 | 其它平台执行错误 |

ErisPulse 框架当前使用的 `346xx` 码：

| 错误码 | 错误名 | 说明 |
|-------|-------|------|
| 34600 | SDK Failure | 框架通用失败（`make_error()` 默认返回码） |
| 34601 | Action Denied | 出站动作被作用域禁用（`scope.actions`），调用未发起，直接返回该响应 |

> 职责区分：`34601` 是**框架在调用前拦截**（模块根本没资格发起动作）；
> `34004` / `34xxx` 平台码是**动作已发出但平台拒绝**（如 Bot 无权限、被风控）。
> 模块判断权限问题时同时检查这两种：先看 `34601`（自己模块被 scope 禁），
> 再看 `34xxx`（平台侧限制）。

返回结构为 §2 标准失败响应：

```json
{
    "status": "failed",
    "retcode": 34601,
    "data": null,
    "message_id": "",
    "message": "action 'send' denied by scope.actions"
}
```

### 5.4 适配器实现检查清单

- [ ] 包含 `status`, `retcode`, `data`, `message_id`, `message` 字段
- [ ] 返回码遵循 OneBot12 规范（详见 §3.2）
- [ ] `message_id` 始终存在（无法获取时为空字符串）
- [ ] `{platform}_raw` 包含平台原始响应数据

## 6. 注意事项
- 对于3xxxx错误码，低三位可由实现自行定义
- 避免使用保留错误段(4xxxx、5xxxx)
- **`34600` / `34601` 为 ErisPulse 框架保留码**（见 §5.3），适配器/模块避免使用
- 错误信息应当简洁明了，便于调试

---



### 发送方法规范

# ErisPulse 发送方法规范

> [!TIP]
> **什么时候需要读这篇**：当你在适配器中实现 Send 类——方法命名、媒体参数（URL/路径/bytes）的形态支持、`Raw_ob12` 反向转换、合并转发能力时对照本文。不需要则跳过。

本文档定义了 ErisPulse 适配器中 Send 类发送方法的命名规范、参数规范和反向转换要求。

## 0. 关键词约定

本文档中的 **必须（MUST）**、**应当（SHOULD）**、**可以（MAY）** 按以下语义解释（参照 RFC 2119）：

| 关键词 | 语义 | 违反后果 |
|--------|------|---------|
| **必须** | 强制要求，框架行为/跨平台一致性依赖它 | 适配器视为不符合标准，模块代码可能无法工作 |
| **应当** | 强烈推荐；除非有充分理由，否则遵循 | 偏离时须在适配器文档中说明原因与替代行为 |
| **可以** | 可选项，按平台能力自行决定 | 无 |

## 1. 标准方法命名

所有发送方法使用 **大驼峰命名法（PascalCase）**，首字母大写。

### 1.1 标准发送方法

| 方法名 | 说明 | 参数类型 | 实现要求 |
|-------|------|---------|---------|
| `Text` | 发送文本消息 | `str` | 必须 |
| `Image` | 发送图片 | `str` \| `bytes` | 必须（基类已内置，见 §6.4） |
| `Voice` | 发送语音 | `str` \| `bytes` | 必须（基类已内置；平台不支持语音时按 §2.1.5 降级） |
| `Video` | 发送视频 | `str` \| `bytes` | 必须（基类已内置；平台不支持视频时按 §2.1.5 降级） |
| `File` | 发送文件 | `str` \| `bytes`，`filename: str \| None = None` | 必须（基类已内置） |
| `Location` | 发送位置消息 | `float` (latitude/longitude)，`title: str = ""`，`content: str = ""` | 必须（基类已内置） |
| `At` | @用户/群组 | `str` (user_id) | 修饰方法，按需 |
| `Face` | 发送表情 | `str` (emoji) | 可以 |
| `Reply` | 回复消息 | `str` (message_id) | 修饰方法，按需 |
| `Forward` | 转发消息 | `str` (message_id) | 可以 |
| `Markdown` | 发送 Markdown 消息 | `str` | 可以 |
| `HTML` | 发送 HTML 消息 | `str` | 可以 |
| `Card` | 发送卡片消息 | `dict` | 可以 |

> 标准方法（`Text`/`Image`/`Voice`/`Video`/`File`/`Location`）由基类 `SendDSL` 内置并默认委托 `Raw_ob12`，适配器**无需重复实现**即可获得类型签名；仅当平台需要特殊逻辑时才覆盖单个方法（见 §6.4）。

### 1.2 链式修饰方法

| 方法名 | 说明 | 参数类型 |
|-------|------|---------|
| `At` | @用户（可多次调用） | `str` (user_id) |
| `AtAll` | @全体成员 | 无 |
| `Reply` | 回复消息 | `str` (message_id) |

### 1.3 协议方法

| 方法名 | 说明 | 是否必须 |
|-------|------|---------|
| `Raw_ob12` | 发送 OneBot12 格式消息段 | 必须 |

**`Raw_ob12` 是必须实现的方法**。这是适配器的核心职责之一：接收 OneBot12 标准消息段并将其转换为平台原生 API 调用。`Raw_ob12` 是反向转换（OneBot12 → 平台）的统一入口，确保模块可以不依赖平台特有方法，直接使用标准消息段发送消息。

**未重写 `Raw_ob12` 时的行为**：基类默认实现会记录 **error 级别**日志并返回标准错误响应格式（`status: "failed"`, `retcode: 10002`），提示适配器开发者必须实现此方法。

### 1.4 推荐的扩展命名约定

适配器如需支持发送非 OneBot12 格式的原始数据（如平台特定 JSON、XML 等），推荐使用以下命名约定：

| 推荐方法名 | 说明 |
|-----------|------|
| `Raw_json` | 发送任意 JSON 数据 |
| `Raw_xml` | 发送任意 XML 数据 |

**注意**：这些方法**不是**基类提供的默认方法，也不强制要求实现。它们仅作为命名约定，适配器可根据需要自行定义。如果适配器不支持这些格式，则无需定义。

**消息构建器（MessageBuilder）**：ErisPulse 提供了 `MessageBuilder` 工具类，用于方便地构建 OneBot12 消息段列表，配合 `Raw_ob12` 使用。详见 [MessageBuilder 详解](../advanced/message-builder.md)。

## 2. 参数规范详解

### 2.1 媒体消息发送协议（`Image` / `Voice` / `Video` / `File`）

本节是媒体发送的**统一协议标准**：模块以同一份代码调用四个媒体方法，适配器负责把
`file` 参数的各种形态转换为平台原生上传/发送行为。

#### 2.1.1 `file` 参数的合法形态

| 形态 | 示例 | 适配器要求 |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/image.jpg` | **必须**接受 |
| 本地文件路径 | `/path/to/file.jpg`、`C:\path\to\file.jpg` | **必须**接受 |
| 二进制数据 | `b"\x89PNG..."` | **必须**接受 |
| `file://` URI | `file:///path/to/file.jpg` | **应当**接受（可转发为本地路径处理） |
| Base64 字符串 / Data URI | `iVBORw0KGgo=...`、`data:image/png;base64,...` | **应当**接受（与 OneBot12 生态惯例兼容） |

> 适配器**必须**在三种必须形态上行为一致——模块无论传 URL、路径还是 bytes，
> 收到的都是同一条消息。平台无法直接使用某形态时（如平台 API 不支持引用外部 URL），
> 由适配器自行下载/读取后上传，**不得**要求模块换形态重试。

#### 2.1.2 形态判定顺序

适配器实现媒体参数处理时，**应当**按以下顺序判定形态：

1. `bytes` 类型 → 直接上传
2. 字符串以 `http://` / `https://` 开头 → 按 URL 处理（直接引用或下载后上传，按平台能力）
3. 字符串以 `file://` 开头 → 剥离前缀按本地路径处理
4. 其余字符串 → 按本地路径处理（存在则读取上传；不存在则返回标准错误响应）

```python
def _resolve_media(self, file: "str | bytes") -> bytes:
    """形态判定与归一化（示例）"""
    if isinstance(file, (bytes, bytearray)):
        return bytes(file)
    if file.startswith(("http://", "https://")):
        return self._download(file)          # 平台不能引用 URL 时下载
    if file.startswith("file://"):
        file = file[len("file://"):]
    with open(file, "rb") as f:              # 本地路径
        return f.read()
```

#### 2.1.3 `File` 的文件名语义

`File` 方法签名：`File(file, filename=None)`（`filename` 为可选参数，基类已内置）。

文件名**推导顺序**（适配器在未显式提供 `filename` 时按此生成）：

1. 显式 `filename` 参数（最高优先）
2. URL 的 basename（如 `https://host/a/b/report.pdf` → `report.pdf`，须剥离 query string）
3. 本地路径的 basename（如 `/tmp/data/backup.zip` → `backup.zip`）
4. 平台默认生成（如 `file_{timestamp}`；**应当**保留真实扩展名——扩展名影响平台侧的
   类型识别与预览行为）

> `Image` / `Voice` / `Video` 同样**可以**接受 `filename`（经消息段 `data.filename` 传递），
> 但仅 `File` 的文件名有跨平台语义保证。

#### 2.1.4 平台限制的声明义务

各平台对媒体的大小上限、格式（MIME）、时长（音视频）等约束不同。适配器**应当**：

- 在适配器文档中声明支持的媒体类型与限制范围
- 超限或不支持的输入返回**标准错误响应**（`status: "failed"`；`retcode` 使用
  `10002` 或平台语义化错误码，`message` 说明原因），**不得**抛出异常中断模块逻辑

#### 2.1.5 能力降级阶梯

平台不支持某个媒体**类型**时，按以下阶梯降级（遵循总纲"能力降级不报错"原则）：

| 场景 | 降级行为 |
|------|---------|
| `Voice` 不支持语音消息 | **应当**按 `File`（或平台近缘形态）发送；无法表达时返回 `retcode=10002` |
| `Video` 不支持视频消息 | 同上 |
| 媒体类型完全不支持（无文件能力） | 返回 `retcode=10002`，`message` 注明不支持的数据类型 |
| 形态不支持（如无法处理 base64） | 返回 `retcode=10002`，**可以**在 `message` 中提示模块改用 URL/bytes |

**禁止**的行为：静默丢弃（无返回）、抛出异常、要求模块编写平台分支处理。

### 2.2 @用户参数规范

**方法：** `At`（修饰方法）

**参数：** `user_id` (`str`)

**要求：**
- `user_id` 应为字符串类型的用户标识符
- 不同平台的 `user_id` 格式可能不同（数字、UUID、字符串等）
- 适配器负责将 `user_id` 转换为平台特定的格式
- 注意需要把真正的发送方法调用放在最后的位置

**示例：**
```python
# 单个 @ 用户
Send.To("group", "g123").At("123456").Text("你好")

# 多个 @ 用户（链式调用）
send.To("group", "g123").At("123456").At("789012").Text("大家好")
```

### 2.3 回复消息参数规范

**方法：** `Reply`（修饰方法）

**参数：** `message_id` (`str`)

**要求：**
- `message_id` 应为字符串类型的消息标识符
- 应为之前收到的消息的 ID
- 某些平台可能不支持回复功能，适配器应优雅降级

**示例：**
```python
send.To("group", "g123").Reply("msg_123456").Text("收到")
```

### 2.4 合并转发能力（`MergeForward`，可选）

`MergeForward(nodes)` 是**可选的能力方法**：把多段内容打包为「合并转发 / 富文本折叠」形式发送，
由适配器按平台能力决定最佳呈现。与 §1.1 的 `Forward(from_chat_id, message_id)`（转发**已有**消息）
语义不同，二者并存。

> **标准背景**：OneBot12 核心标准没有 node 消息段，也没有合并转发 API——"消息结点"是 OneBot v11
> 生态（go-cqhttp 扩展）的实现层概念，v12 把这类平台特有能力下放给扩展机制。ErisPulse 的落地方式
> 即扩展机制等价物：**不新增标准消息段，而是可选能力方法 + `list_sends` 运行时探测**——实现了
> `MergeForward` 的适配器自动获得能力，未实现的调用方自动回退普通文本，模块零改动。

**方法签名：**

```python
def MergeForward(self, nodes: List[Dict]) -> asyncio.Task:
    """
    发送合并转发 / 富文本折叠消息

    :param nodes: 合并转发节点数组（go-cqhttp 扩展的 OneBot v11 节点格式）：
        [
            {
                "type": "node",
                "data": {
                    "user_id": "10000",     # 展示用发送者 id
                    "nickname": "MyBot",     # 展示用发送者昵称
                    "content": [            # 消息段数组，当前为 text 段
                        {"type": "text", "data": {"text": "【1/3】标题\n正文…"}}
                    ],
                },
            },
        ]
    :return: asyncio.Task，await 后返回标准响应格式
    """
```

**实现要求：**

1. **平台有原生合并转发**（OneBot11 系）：**必须**调用协议端专用端点
   （`send_group_forward_msg` / `send_private_forward_msg`）——NapCat 等实现会拒绝
   `send_msg` 携带的 node 段（retcode 1400）；专用端点失败时**可以**回退 `send_msg` 直发 node 段
2. **平台无原生转发但有富文本**（云湖 / Telegram / Kook / Discord / Matrix 等）：
   **应当**将节点渲染为平台的富文本折叠形态（HTML 折叠卡 / Card / Embed / blockquote 列表），
   参考样式与逐适配器任务清单见 `SDK/Adapter/ADAPTER_FORWARD_GUIDE.md`
3. **两者皆无**：**不得**实现本方法（更不得返回成功却把 node 字典当纯文本发出）——
   不实现时 `list_sends` 不含 `MergeForward`，调用方自动回退普通文本
4. **失败语义**：返回标准错误响应（`status: "failed"`）或抛出异常均可，调用方会回退纯文本发送，内容不丢失
5. **不得**在 `MergeForward` 内部再调用 `Raw_ob12` 发送同样的 nodes（OneBot11 的 `Raw_ob12`
   已内置纯 node 段自动路由，会成环）
6. **出站 node 段解析**（全适配器约定）：各适配器的 `Raw_ob12` 段分发应注册 `node` 段——
   纯 node 列表自动路由到本适配器的合并转发呈现（有 `MergeForward` 的平台等价于直接调用；
   无该方法的平台提取各节点文本以「昵称: 正文」逐行**原文输出**）；混合列表中 node 段的文本并入正文。
   任何适配器收到 node 段都不得静默丢弃。

**平台实现形态（详见 `SDK/Adapter/ADAPTER_FORWARD_GUIDE.md`）：**

- 原生端点：OneBot11、SnowLuma（三级回退：`send_group/private_forward_msg` 专用端点 → `upload_forward_msg`
  取 resid 发 forward 段 → 直发 node 段；SnowLuma API 全面向 NapCat 对齐，适配器可直接连接 NapCat 后端）
- 折叠 HTML `<details>` 卡：云湖（bot/用户协议）、Email、Sandbox、Allons(Ideaura)
- 白名单 HTML / 引用块：Telegram（`<b>`+`<blockquote>`）、Matrix（blockquote 变体，白名单剥离 details/内联样式）
- 平台卡片：Kook（Card header+section）、Discord（Embed fields）
- 官方 Markdown 引用列表：QQBot（官方 md 无折叠语法，服务端校验拒绝无效标签 40034011）
- 不实现（node 段原文输出降级）：OneBot12（标准无 node 段）、WeCom、Terminal、Webhook、WechatMp

**调用方探测示例：**

```python
sends = adapter.list_sends(platform)
if "MergeForward" in sends:
    await adapter.Send.To("group", "123").MergeForward(nodes)
else:
    await adapter.Send.To("group", "123").Text(plain_text)
```

> 参考实现：`ErisPulse-OneBot11Adapter`（专用端点 → `send_msg` 回退）；渲染模板与各适配器任务清单见
> `SDK/Adapter/ADAPTER_FORWARD_GUIDE.md`。

## 3. 平台特有方法命名

**不推荐**在 Send 类中直接添加平台前缀方法。建议使用通用方法名或 `Raw_{协议}` 方法。

**不推荐：**
```python
def YunhuForm(self, form_id: str):  # ❌ 不推荐
    pass

def TelegramSticker(self, sticker_id: str):  # ❌ 不推荐
    pass
```

**推荐：**
```python
def Form(self, form_id: str):  # ✅ 通用方法名
    pass

def Sticker(self, sticker_id: str):  # ✅ 通用方法名
    pass

def Raw_ob12(self, message):  # ✅ 发送 OneBot12 格式
    pass
```

**扩展方法要求**：
- 方法名使用 PascalCase，不加平台前缀
- 必须返回 `asyncio.Task` 对象
- 必须提供完整的类型注解和文档字符串
- 参数设计应尽量与标准方法风格一致

## 4. 参数命名规范

| 参数名 | 说明 | 类型 |
|-------|------|------|
| `text` | 文本内容 | `str` |
| `file` | 媒体内容（URL / 路径 / 二进制，见 §2.1.1） | `str` / `bytes` |
| `filename` | 文件名（`File` 可选，见 §2.1.3） | `str` / `None` |
| `user_id` | 用户 ID | `str` / `int` |
| `group_id` | 群组 ID | `str` / `int` |
| `message_id` | 消息 ID | `str` |
| `data` | 数据对象（如卡片数据） | `dict` |

## 5. 返回值规范

- **发送方法**（如 `Text`, `Image`）：必须返回 `asyncio.Task` 对象
- **修饰方法**（如 `At`, `Reply`, `AtAll`）：必须返回 `self` 以支持链式调用

---

## 6. 反向转换规范（OneBot12 → 平台）

适配器不仅需要将平台原生事件转换为 OneBot12 格式（正向转换），还**必须**提供将 OneBot12 消息段转换回平台原生 API 调用的能力（反向转换）。反向转换的统一入口是 `Raw_ob12` 方法。

### 6.1 转换模型

```
正向转换（接收方向）                反向转换（发送方向）
─────────────────                ─────────────────
平台原生事件                       OneBot12 消息段列表
    │                                  │
    ▼                                  ▼
Converter.convert()               Send.Raw_ob12()
    │                                  │
    ▼                                  ▼
OneBot12 标准事件                  平台原生 API 调用
（含 {platform}_raw）             （返回标准响应格式）
```

**核心对称性**：正向转换保留原始数据在 `{platform}_raw` 中，反向转换接受 OneBot12 标准格式并还原为平台调用。

### 6.2 `Raw_ob12` 实现规范

`Raw_ob12` 接收 OneBot12 标准消息段列表，必须将其转换为平台原生 API 调用。

**方法签名**：

```python
def Raw_ob12(self, message_segments: List[Dict]) -> asyncio.Task:
    """
    发送 OneBot12 标准消息段

    :param message_segments: OneBot12 消息段列表
        [
            {"type": "text", "data": {"text": "Hello"}},
            {"type": "image", "data": {"file": "https://..."}},
            {"type": "mention", "data": {"user_id": "123"}},
        ]
    :return: asyncio.Task，await 后返回标准响应格式
    """
```

**实现要求**：

1. **必须处理所有标准消息段类型**：至少支持 `text`、`image`、`audio`、`video`、`file`、`mention`、`reply`
2. **必须处理平台扩展消息段**：对于 `{platform}_xxx` 类型的消息段，转换为平台对应的原生调用
3. **必须返回标准响应格式**：遵循 [API 响应标准](api-response.md)
4. **不支持的消息段应跳过并记录警告**，不应抛出异常导致整条消息发送失败

### 6.3 消息段转换规则

#### 6.3.1 标准消息段转换

适配器必须实现以下标准消息段的转换：

| OneBot12 消息段 | 转换要求 |
|----------------|---------|
| `text` | 直接使用 `data.text` |
| `image` | `data.file` 按 §2.1 媒体协议处理（三必须形态 + 判定顺序） |
| `audio` | 同 image 处理逻辑 |
| `video` | 同 image 处理逻辑 |
| `file` | 同 image 处理逻辑；文件名按 §2.1.3 推导顺序处理 `data.filename` |
| `mention` | 转换为平台的 @用户 机制（如 Telegram 的 `entities`，云湖的 `at_uid`） |
| `reply` | 转换为平台的回复引用机制 |
| `face` | 转换为平台的表情发送机制，不支持则跳过 |
| `location` | 转换为平台的位置发送机制，不支持则跳过 |

#### 6.3.2 平台扩展消息段转换

对于带平台前缀的消息段，适配器应识别并转换：

```python
def _convert_ob12_segments(self, segments: List[Dict]) -> Any:
    """将 OneBot12 消息段转换为平台原生格式"""
    platform_prefix = f"{self._platform_name}_"
    
    for segment in segments:
        seg_type = segment["type"]
        seg_data = segment["data"]
        
        if seg_type.startswith(platform_prefix):
            # 平台扩展消息段 → 平台原生调用
            self._handle_platform_segment(seg_type, seg_data)
        elif seg_type in self._standard_segment_handlers:
            # 标准消息段 → 平台等价操作
            self._standard_segment_handlers[seg_type](seg_data)
        else:
            # 未知消息段 → 记录警告并跳过
            logger.warning(f"不支持的消息段类型: {seg_type}")
```

#### 6.3.3 复合消息段处理

一条消息可能包含多个消息段，适配器需要正确处理复合消息：

```python
# 模块发送包含文本+图片+@用户 的消息
await send.Raw_ob12([
    {"type": "mention", "data": {"user_id": "123"}},
    {"type": "text", "data": {"text": "你好"}},
    {"type": "image", "data": {"file": "https://example.com/img.jpg"}}
])
```

**处理策略**：
- **优先合并**：如果平台支持在一条消息中同时包含文本、图片、@等，应合并发送
- **退而拆分**：如果平台不支持合并，按顺序拆分为多条消息发送
- **保持顺序**：消息段的发送顺序应与列表顺序一致

### 6.4 `Raw_ob12` 与标准方法的关系

适配器的标准发送方法（`Text`、`Image` 等）**已由 `SendDSL` 基类内置实现并默认委托给 `Raw_ob12`**，适配器子类无需重复实现：

```python
class Send(SendDSL):
    def Raw_ob12(self, message_segments: List[Dict]) -> asyncio.Task:
        """核心实现：OneBot12 消息段 → 平台 API（必须实现）"""
        return asyncio.create_task(self._send_ob12(message_segments))

    # Text/Image/Voice/Video/File/Location 已从基类继承，自动委托 Raw_ob12
    # 如需平台特定逻辑，可覆盖单个方法：
    # def Text(self, text: str) -> asyncio.Task:
    #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

**好处**：
- 转换逻辑集中在 `Raw_ob12` 一处，减少重复代码
- 标准方法和 `Raw_ob12` 行为完全一致
- 模块无论使用 `Text()` 还是 `Raw_ob12()` 都能得到相同结果
- 基类提供类型签名，IDE 能补全标准方法

### 6.5 实现示例

```python
class YunhuSend(SendDSL):
    """云湖平台 Send 实现"""
    
    def Raw_ob12(self, message_segments: list) -> asyncio.Task:
        """OneBot12 消息段 → 云湖 API 调用"""
        return asyncio.create_task(self._do_send(message_segments))
    
    async def _do_send(self, segments: list) -> dict:
        """实际发送逻辑"""
        # 1. 解析修饰器状态
        at_users = self._at_users or []
        reply_to = self._reply_to
        at_all = self._at_all
        
        # 2. 转换消息段
        yunhu_elements = []
        for seg in segments:
            seg_type = seg["type"]
            seg_data = seg["data"]
            
            if seg_type == "text":
                yunhu_elements.append({"type": "text", "content": seg_data["text"]})
            elif seg_type == "image":
                yunhu_elements.append({"type": "image", "url": seg_data["file"]})
            elif seg_type == "mention":
                at_users.append(seg_data["user_id"])
            elif seg_type == "reply":
                reply_to = seg_data["message_id"]
            elif seg_type == "yunhu_form":
                # 平台扩展消息段
                yunhu_elements.append({"type": "form", "form_id": seg_data["form_id"]})
            else:
                logger.warning(f"云湖不支持的消息段: {seg_type}")
        
        # 3. 调用云湖 API
        response = await self._call_yunhu_api(yunhu_elements, at_users, reply_to, at_all)
        
        # 4. 返回标准响应格式
        return {
            "status": "ok" if response["code"] == 0 else "failed",
            "retcode": response["code"],
            "data": {"message_id": response.get("msg_id", ""), "time": int(time.time())},
            "message_id": response.get("msg_id", ""),
            "message": "",
            "yunhu_raw": response
        }
```

---

## 7. 方法发现

模块开发者可以通过 API 查询适配器支持的发送方法（**不要**在模块中硬编码某平台的方法
清单——各适配器的扩展方法随版本演进，以运行时发现为准）：

```python
from ErisPulse import adapter

# 列出所有发送方法
methods = adapter.list_sends("myplatform")
# ["Batch", "Form", "Image", "Recall", "Sticker", "Text", ...]

# 查看方法详情
info = adapter.send_info("myplatform", "Form")
# {
#     "name": "Form",
#     "parameters": [{"name": "form_id", "type": "str", ...}],
#     "return_type": "Awaitable[Any]",
#     "docstring": "发送云湖表单"
# }
```

---

## 9. 适配器开发注意事项

关于如何正确重写 `BaseAdapter`、`Send`、`Request` 的 `__init__`，详见 [适配器开发入门 - `__init__` 注意事项](../developer-guide/adapters/getting-started.md#init-注意事项)。

---

---

## 10. 适配器实现检查清单

### 发送方法
- [ ] 标准方法（`Text`, `Image` 等）已实现
- [ ] 返回值均为 `asyncio.Task`
- [ ] 修饰方法（`At`, `Reply`, `AtAll`）返回 `self`
- [ ] 平台扩展方法使用 PascalCase，无平台前缀
- [ ] 所有方法有完整的类型注解和文档字符串

### 媒体发送协议
- [ ] `file` 参数**必须形态**全部支持：HTTP(S) URL / 本地路径 / `bytes`（见 §2.1.1）
- [ ] 形态判定顺序符合 §2.1.2（bytes → URL → `file://` → 路径）
- [ ] `File` 的文件名推导顺序符合 §2.1.3（显式 `filename` > URL basename > 路径 basename > 平台默认）
- [ ] 平台的媒体限制（大小 / MIME / 时长）已在适配器文档声明（§2.1.4）
- [ ] 不支持的媒体类型按 §2.1.5 降级阶梯处理：近缘类型降级或返回 `retcode=10002`，不抛异常、不静默丢弃

### 合并转发（可选，见 §2.4）
- [ ] 平台有原生合并转发时，`MergeForward` 走协议专用端点，失败回退 `send_msg`（OneBot11 系）
- [ ] 平台无原生转发但有富文本时，`MergeForward` 渲染为平台折叠形态（HTML 卡 / Card / Embed / blockquote）
- [ ] 两者皆无时**不实现** `MergeForward`，不返回成功却发出 node 字典纯文本
- [ ] `MergeForward` 内部不再调 `Raw_ob12` 转发同样 nodes

### 反向转换
- [ ] `Raw_ob12` **已实现**（必须，不可跳过）
- [ ] `Raw_ob12` 能处理所有标准消息段（`text`, `image`, `audio`, `video`, `file`, `mention`, `reply`）
- [ ] `Raw_ob12` 能处理平台扩展消息段（`{platform}_xxx` 类型）
- [ ] 标准发送方法（`Text`, `Image` 等）内部委托给 `Raw_ob12`，而非独立实现转换逻辑
- [ ] 不支持的消息段跳过并记录警告，不抛出异常
- [ ] 复合消息段正确处理（合并或按序拆分）

---

## 11. 消息构建器（MessageBuilder）——适配器侧须知

`MessageBuilder` 是 ErisPulse 提供的 OneBot12 消息段构建工具，供**模块侧**构建消息：
链式调用（或静态快速构建）最终产出标准消息段列表 `[{"type": ..., "data": ...}]`，
由调用方直接传给 `Raw_ob12`。

**适配器侧只需知道这一点**：`Raw_ob12` 接收到的就是这份产物——与手写的消息段列表
完全同构，按 §6.2 的段分发逻辑处理即可，无需感知它来自 MessageBuilder 还是字面量。

> 完整用法（双模式机制、全部消息段方法、`copy()` / `clear()` 工具方法与示例）见
> [MessageBuilder 详解](../advanced/message-builder.md)，本篇不再重复。

---

## 12. 相关文档

**实现发送返回值时配套对照**：
- [API 响应标准](api-response.md) - 适配器 API 响应格式标准

**同一适配器的其它侧**：
- [事件转换标准](event-conversion.md) - 完整的事件转换规范、扩展命名和消息段标准
- [会话类型标准](session-types.md) - 会话类型定义和映射关系
- [请求操作规范](request-action-spec.md) - 请求事件字段要求、Request DSL（approve/reject）及适配器实现要求



### 请求操作规范

# ErisPulse 请求操作规范

> [!TIP]
> **什么时候需要读这篇**：当你的适配器需要处理好友请求/群邀请（转换请求事件、实现 `accept`/`reject`，含异构端点的请求类型上下文留存），或模块中要用 `event.approve()` / `event.reject()` 审批请求时对照本文。不需要则跳过。

本文档定义了 ErisPulse 适配器中请求事件操作的标准化规范，包括请求事件的字段要求、Request DSL 的使用方式和适配器实现要求。

## 1. 概述

请求事件（`type: "request"`）是 OneBot12 标准中定义的特殊事件类型，代表需要 Bot 做出决策的请求（如好友请求、群邀请等）。

与消息事件不同，请求事件需要**双向交互**：
1. **接收**：适配器将平台原生请求转换为标准请求事件
2. **响应**：模块通过 `Request` DSL 或 `Event.approve()`/`Event.reject()` 执行操作

```
平台原生请求事件
    │
    ▼
Converter.convert()        ← 适配器实现（正向转换）
    │
    ▼
标准请求事件 (含 request_id)
    │
    ├─→ 模块处理器 @request.on_friend_request()
    │       │
    │       ├─→ event.approve()     ← 同意请求
    │       └─→ event.reject()      ← 拒绝请求
    │               │
    │               ▼
    │       adapter.Request(request_id).accept()
    │               │
    │               ▼
    │       BaseAdapter.Request.accept()  ← 适配器重写
    │               │
    │               ▼
    │       平台 API 调用
    │
    └─→ 或直接通过适配器操作
            await adapter.Request("req_id").accept()
```

## 2. 请求事件字段要求

### 2.1 标准字段

请求事件除必须包含 OneBot12 标准字段外，还需包含以下字段：

| 字段 | 类型 | 必选 | 说明 |
|------|------|------|------|
| `request_id` | string | **强烈推荐** | 请求标识符，用于同意/拒绝操作 |
| `user_id` | string | 是 | 请求发起者ID |
| `user_nickname` | string | 否 | 请求发起者昵称 |
| `comment` | string | 否 | 请求附言 |

### 2.2 `request_id` 字段

`request_id` 是请求操作的核心标识符：

- **用途**：标识一个可操作的请求，供 `Request` DSL 使用
- **生成规则**：
  - 优先使用平台原生的请求标识（如 OneBot11 的 `flag` 字段、Telegram 的 `chat_invite_link` 等）
  - 如果平台没有原生请求ID，适配器应生成一个唯一标识（建议格式：`{platform}_{timestamp}_{user_id}`）
- **唯一性**：在同一平台范围内应保持唯一
- **缺失行为**：当 `request_id` 缺失时，`event.approve()` / `event.reject()` 将抛出 `ValueError`

### 2.3 请求事件示例

```json
{
  "id": "evt_123456",
  "time": 1752241225,
  "type": "request",
  "detail_type": "friend",
  "platform": "onebot11",
  "self": {
    "platform": "onebot11",
    "user_id": "bot_123"
  },
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "comment": "请加好友",
  "request_id": "flag_abc123",
  "onebot11_raw": {...},
  "onebot11_raw_type": "request"
}
```

## 3. Request DSL

### 3.1 链式调用

`Request` 提供与 `Send` 风格一致的链式调用接口：

```python
# 基本用法
await adapter.Request("req_id").accept()
await adapter.Request("req_id").reject()

# 指定 Bot 账号
await adapter.Request("req_id").Using("bot1").accept()

# 附带备注（通过 kwargs）
await adapter.Request("req_id").accept(comment="欢迎")
await adapter.Request("req_id").reject(comment="暂不添加")

# 组合使用
await adapter.Request("req_id").Using("bot1").accept(comment="欢迎")
```

### 3.2 方法列表

| 方法 | 说明 | 返回值 |
|------|------|--------|
| `Using(account_id)` | 指定执行操作的 Bot 账号 | `RequestDSL`（支持链式调用） |
| `accept(**kwargs)` | 同意请求 | `asyncio.Task`（await 后返回标准响应） |
| `reject(**kwargs)` | 拒绝请求 | `asyncio.Task`（await 后返回标准响应） |

### 3.3 返回值格式

操作返回标准 API 响应格式：

**成功**：
```json
{
    "status": "ok",
    "retcode": 0,
    "data": null,
    "message_id": "",
    "message": ""
}
```

**失败**：
```json
{
    "status": "failed",
    "retcode": 34001,
    "data": null,
    "message_id": "",
    "message": "请求已过期或不存在"
}
```

**未实现**（适配器未重写 `_do_accept`/`_do_reject`）：
```json
{
    "status": "failed",
    "retcode": 10002,
    "data": null,
    "message_id": "",
    "message": "平台 MyAdapter 未实现请求操作 (accept)"
}
```

## 4. Event 便捷方法

`Event` 包装类提供了便捷方法，适合在请求事件处理器中使用：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    # 检查请求ID
    request_id = event.get_request_id()
    if not request_id:
        print("警告：请求事件缺少 request_id")
        return
    
    # 同意请求
    result = await event.approve()
    
    # 或拒绝请求
    # result = await event.reject(comment="暂不添加好友")
    
    # 检查结果
    if result.get("status") == "ok":
        print("操作成功")
    else:
        print(f"操作失败: {result.get('message')}")
```

### 4.1 Event 方法列表

| 方法 | 说明 | 返回值 |
|------|------|--------|
| `get_request_id()` | 获取请求ID | `str` |
| `approve(comment=None)` | 同意当前请求事件 | 标准响应格式 |
| `reject(comment=None)` | 拒绝当前请求事件 | 标准响应格式 |

## 5. 适配器实现要求

### 5.1 转换器要求

适配器的转换器在转换请求事件时，**必须**正确设置 `request_id` 字段：

```python
def convert_request_event(self, raw_event: dict) -> dict:
    """转换平台原生请求事件"""
    return {
        "id": self._generate_event_id(raw_event),
        "time": int(time.time()),
        "type": "request",
        "detail_type": self._map_request_type(raw_event),  # "friend" 或 "group"
        "platform": self._platform_name,
        "self": {
            "platform": self._platform_name,
            "user_id": str(self._bot_id),
        },
        "user_id": str(raw_event.get("user_id", "")),
        "user_nickname": raw_event.get("nickname", ""),
        "comment": raw_event.get("message", ""),
        "request_id": self._extract_request_id(raw_event),  # ← 关键字段
        f"{self._platform_name}_raw": raw_event,
        f"{self._platform_name}_raw_type": raw_event.get("type", ""),
    }

def _extract_request_id(self, raw_event: dict) -> str:
    """
    从平台原生事件提取请求ID
    
    优先使用平台原生的请求标识，若无则生成唯一ID
    """
    # 优先使用平台原生ID
    if flag := raw_event.get("flag"):
        return str(flag)
    if request_key := raw_event.get("request_key"):
        return str(request_key)
    
    # 兜底：生成唯一ID
    import hashlib
    raw = f"{self._platform_name}_{raw_event.get('user_id')}_{raw_event.get('timestamp')}"
    return hashlib.md5(raw.encode()).hexdigest()
```

### 5.2 Request 内部类实现

基类的 `accept()` / `reject()` 是公开入口：内置 scope 授权闸口（`scope.actions.<owner>.request`，禁用时直接返回 34601 拒绝响应）与任务包装，**适配器不要重写公开入口**——重写会绕过授权闸口。适配器重写 `_do_accept` / `_do_reject`（异步方法，直接返回标准响应 dict）。

> **多账户提醒**：`_do_accept` / `_do_reject` 内是适配器自己调 `call_api`，账户不会自动注入——账户经 `self.request_context.get("account_id")` 获取（`Using()` 显式指定 > 事件链自动绑定，与 Send 的 `send_context` 同口径），并作为 `account_id` 参数传给 `call_api`，否则多账户部署下会落到默认账户。

```python
from ErisPulse.Core import BaseAdapter, RequestDSL

class MyAdapter(BaseAdapter):
    
    class Request(RequestDSL):
        """MyPlatform 请求操作实现"""
        
        async def _do_accept(self, **kwargs) -> dict:
            """
            同意请求
            
            :param kwargs: 扩展参数，如 comment="备注"
            :return: 标准响应格式 dict
            """
            try:
                result = await self._adapter.call_api(
                    endpoint="/set_request",
                    request_id=self._request_id,
                    account_id=self.request_context.get("account_id"),
                    approve=True,
                    **kwargs,
                )
                return {
                    "status": "ok" if result.get("code") == 0 else "failed",
                    "retcode": result.get("code", 0),
                    "data": None,
                    "message_id": "",
                    "message": result.get("message", ""),
                }
            except Exception as e:
                return {
                    "status": "failed",
                    "retcode": 34001,
                    "data": None,
                    "message_id": "",
                    "message": f"请求操作失败: {e}",
                }
        
        async def _do_reject(self, **kwargs) -> dict:
            """拒绝请求（与 _do_accept 同构：approve=False）"""
```

### 5.3 请求类型上下文留存（异构端点适配器必须）

#### 5.3.1 契约缺口

`Request` DSL 是无状态句柄：调用方只持 `request_id`（[§3](#3-request-dsl)），请求类型不在调用参数里。而不少平台的同意/拒绝端点是**异构**的——以 OneBot11 系为例：

| 请求类型 | 端点 |
|---|---|
| 好友添加 | `set_friend_add_request(flag, approve)` |
| 群申请 / 群邀请 | `set_group_add_request(flag, sub_type, approve)`，`sub_type ∈ {"add", "invite"}` |

调用方只知道 `request_id`，端点选择却需要类型。这段上下文只可能由适配器补齐：请求事件本就是适配器接收并转换的（类型信息在转换时就在手上），且一个 `request_id` 对应的请求类型不会变。适配器若不自行留存，只能猜测端点或依赖调用方传非标准参数——典型故障形态是**群邀请被送进好友端点**，flag 被协议端按 user_id 解析而报错。

#### 5.3.2 规范要求

平台端点异构（同意/拒绝需要按请求类型路由）的适配器，`accept` / `reject` 实现必须满足：

1. **事件侧留存**：适配器收到请求事件的入口处，把 `request_id → {请求类型, sub_type, group_id, 账户}` 写入实例内缓存（统一字段见 §5.3.3），并顺手清理过期条目
2. **操作侧路由**：`_do_accept` / `_do_reject` 内的端点选择顺序为 **kwargs 显式传参 > 缓存 > 回退默认端点并记 WARNING**——类型未知必须打日志（可观测），不得静默选端点
3. **kwargs 保留名**：显式覆盖参数统一命名 `request_type` / `sub_type` / `group_id`（无下划线前缀、跨适配器同名同义）；不使用 `_request_type` 一类私有约定名（标准调用方不会传）
4. **账户读取与归属校验**：操作账户统一经基类属性 `self.request_context.get("account_id")` 获取（`Using()` 显式指定 > 事件链自动绑定，与 Send 的 `send_context` 同口径）；留存条目的事件到达账户作为事件链缺失时的兜底（如轮询合成事件、跨重启重建）。**账户无法解析到具体账户实例时必须快速失败**（返回 34005），不得静默回退默认账户——回退会把操作打到错误连接（flag 在默认账户会话不存在，平台报 invalid，多账户下表现为「只有第一个账户能操作」）
5. **默认持久化**：留存介质默认为框架统一存储（`self.sdk.storage`）**单键整快照**——请求为低频批复类事件，事件到达时即写透（库内足迹恒为 1 个键）；启动时一次加载回内存，运行时读路径零开销；存储不可用时降级仅内存（WARNING），不阻断事件流
6. **处理后清理**：操作提交成功后删除该 `request_id` 条目并同步写透快照

单一请求端点的平台（如统一 `/set_request`）无需留存，透传即可。本节是适配器实现口径，`Request` DSL 契约不受影响。

#### 5.3.3 统一条目字段（介质无关）

上下文条目按以下统一字段形状留存。**字段形状是互操作契约**：内存 dict、KV value、ORM 行均按同一形状落存，后续跨适配器聚合或迁移时形状一致；存储介质自选，不因介质改变字段语义。

| 字段 | 类型 | 必含 | 语义与来源 |
|---|---|---|---|
| `request_type` | `str` | 是 | 请求类型，取自事件 `detail_type`（`"friend"` / `"group"`） |
| `sub_type` | `str \| None` | 群请求必含 | 群请求子类型 `"add"` / `"invite"`，取自平台原生事件（OB11 系 `sub_type`） |
| `group_id` | `str \| None` | 群请求必含 | 目标群 ID，取自平台原生事件 |
| `account` | `str \| None` | 多账户必含 | 事件到达账户，取自事件 `self.user_id` |
| `ts` | `float` | 是 | 事件到达 Unix 时间戳（秒），TTL 判定基准 |

条目一致性规则：

- **一一对应**：一个 `request_id` 至多对应一个条目；同 `request_id` 的重复事件覆盖写入（幂等）
- **处理后删除**：操作提交成功即删除条目
- **TTL**：以 `ts` 为基准，建议 1 小时级（覆盖平台侧请求有效期）；过期视同未留存，走回退默认端点 + WARNING
- **键名（KV 持久化时）**：`{适配器配置键}:request_ctx:{request_id}`，避免跨适配器冲突

#### 5.3.4 参考实现（统一存储单键快照，默认）

留存介质**默认为框架统一存储**（`self.sdk.storage`）：请求事件是批复类低频事件（好友/群请求，非消息流），**事件到达时即写透**不会造成写入压力。存储形式为**单键整快照**——整个上下文字典作为一个键一次写入（库内足迹恒为 1 个键，随处理自动收敛），不做逐 flag 分键。重启后启动时一次加载回内存，运行时读路径零开销。

```python
import time

from ErisPulse.Core import BaseAdapter, RequestDSL


class MyAdapter(BaseAdapter):
    """请求端点异构平台（好友与群请求分端点）"""

    _REQ_CTX_TTL = 86400   # 留存秒数（覆盖平台侧 flag 有效期，重启不丢）
    _REQ_CTX_MAX = 512     # 条目容量上限

    def __init__(self, sdk=None):
        super().__init__(sdk)
        self._request_ctx: dict[str, dict] = {}   # request_id → 请求上下文（内存态）
        self._ctx_key = f"{self._get_config_key()}:request_ctx"   # 单键整快照

    async def start(self):
        # 启动加载（重启后仍可审批）；存储不可用按冷启动处理
        try:
            loaded = self.sdk.storage.get(self._ctx_key, {}) or {}
            now = time.time()
            self._request_ctx = {k: v for k, v in loaded.items()
                                 if now - v.get("ts", 0) <= self._REQ_CTX_TTL}
        except Exception as e:
            self.logger.warning(f"请求上下文加载失败（按冷启动处理）: {e}")
            self._request_ctx = {}

    def _persist_ctx(self) -> None:
        """单键整快照写透（存储不可用时降级仅内存，不阻断事件流）"""
        try:
            self.sdk.storage.set(self._ctx_key, self._request_ctx)
        except Exception as e:
            self.logger.warning(f"请求上下文写透失败（降级仅内存）: {e}")

    def remember_request(self, request_id: str, *, request_type: str,
                         sub_type: str | None = None, group_id: str | None = None,
                         account: str | None = None) -> None:
        """事件侧留存请求上下文（适配器收到请求事件的入口处调用）"""
        now = time.time()
        expired = [k for k, c in self._request_ctx.items() if now - c["ts"] > self._REQ_CTX_TTL]
        for k in expired:
            self._request_ctx.pop(k)
        while len(self._request_ctx) >= self._REQ_CTX_MAX:
            self._request_ctx.pop(min(self._request_ctx, key=lambda k: self._request_ctx[k]["ts"]))
        self._request_ctx[request_id] = {
            "request_type": request_type,   # "friend" / "group"
            "sub_type": sub_type,           # 群请求子类型："add" / "invite"
            "group_id": group_id,
            "account": account,             # 事件到达账户（事件的 self.user_id / 代位账户名）
            "ts": now,
        }
        self._persist_ctx()

    class Request(RequestDSL):
        """端点路由：kwargs 显式传参 > 缓存 > 回退默认端点 + WARNING"""

        def _route(self, **kwargs) -> dict:
            ctx = {k: kwargs[k] for k in ("request_type", "sub_type", "group_id") if kwargs.get(k)}
            cached = self._adapter._request_ctx.get(self._request_id, {})
            if not ctx.get("request_type"):
                ctx.update({k: v for k, v in cached.items()
                            if k in ("request_type", "sub_type", "group_id") and v})
                ctx.setdefault("account", cached.get("account"))
            if not ctx.get("request_type"):
                self._adapter.logger.warning(f"请求 {self._request_id} 类型未知，按好友端点回退")
                ctx["request_type"] = "friend"
            return ctx

        def _resolve_or_fail(self, account):
            """
            审批账户归属校验：解析失败快速失败（34005），不回退默认账户。

            回退默认账户会把操作打到错误连接上（flag 在该账户会话不存在，
            平台报 invalid，表现为「只有第一个账户能操作」的玄学故障）。
            """
            if not account:
                return None, None            # 无任何账户信息时维持默认账户语义
            name, inst = self._adapter._resolve_account(account)
            hit = str(account) == str(name) or str(account) == str(getattr(inst, "bot_id", "") or "")
            if not hit:
                self._adapter.logger.warning(
                    f"请求 {self._request_id} 的账户 {account} 无法解析，拒绝回退默认账户")
                return None, "34005"
            return (name, inst), None

        async def _do_accept(self, **kwargs) -> dict:
            """同意请求；kwargs 类型路由可用 request_type / sub_type / group_id 显式覆盖"""
            return await self._do_action(approve=True, **kwargs)

        async def _do_reject(self, **kwargs) -> dict:
            """拒绝请求（与 _do_accept 同构：approve=False）"""
            return await self._do_action(approve=False, **kwargs)

        async def _do_action(self, approve: bool, **kwargs) -> dict:
            ctx = self._route(**kwargs)
            account = self.request_context.get("account_id") or ctx.get("account")
            resolved, fail = self._resolve_or_fail(account)
            if fail:
                return {
                    "status": "failed", "retcode": 34005, "data": None,
                    "message_id": "", "message": f"请求账户 {account} 无法解析到账户实例",
                }
            try:
                if ctx["request_type"] == "group":
                    result = await self._adapter.call_api(
                        endpoint="/set_group_add_request",
                        flag=self._request_id,
                        sub_type=ctx.get("sub_type") or "add",
                        approve=approve,
                        account_id=account,
                    )
                else:
                    result = await self._adapter.call_api(
                        endpoint="/set_friend_add_request",
                        flag=self._request_id,
                        approve=approve,
                        account_id=account,
                    )
                response = {
                    "status": "ok" if result.get("code") == 0 else "failed",
                    "retcode": result.get("code", 0),
                    "data": None,
                    "message_id": "",
                    "message": result.get("message", ""),
                }
            except Exception as e:
                response = {
                    "status": "failed", "retcode": 34001, "data": None,
                    "message_id": "", "message": f"请求操作失败: {e}",
                }
            if response["status"] == "ok":
                self._adapter._request_ctx.pop(self._request_id, None)   # 处理后清理
                self._adapter._persist_ctx()
            return response
```

#### 5.3.5 边界与降级

**降级语义**：统一存储不可用（连接失败冷却期 fast-fail）时写透降级为仅内存（WARNING 可观测），事件照常分发；重启后条目丢失走「类型未知回退 + WARNING」路径。

**等价介质**：内置 ORM（`request_id` 主键建表，见 [数据模型层](../developer-guide/orm.md)）语义等价，适配器可按需选用；不引入额外文件或新依赖。

**多实例边界**：本规范不覆盖多进程实例协同——ErisPulse 为单进程多 bot 模型（多账户同进程，请求与其所属账户天然同侧），统一存储即满足重启语义；跨实例共享（多进程分摊账户）需要时再行立项。

### 5.4 平台不支持请求操作

如果平台本身不支持好友请求/群邀请操作（如某些平台自动处理请求），适配器可以：

1. **不重写 `Request` 内部类**：使用基类默认实现，调用 `accept()`/`reject()` 时返回 `retcode=10002`
2. **在转换时跳过 `request_id`**：不生成 `request_id`，让 `event.approve()` 抛出 `ValueError`
3. **记录日志**：在 `_do_accept` / `_do_reject` 中记录警告并返回适当错误码

### 5.5 总结：Send 与 Request 并行

适配器有两个并行的 DSL 内部类，各司其职：

```
BaseAdapter
├── Send(SendDSL)     ← 消息发送
│   ├── Raw_ob12()    ← 必须实现
│   ├── Text()        ← 推荐实现
│   └── Image()       ← 按需实现
│
└── Request(RequestDSL) ← 请求操作
    ├── accept()        ← 公开入口（scope 闸口 + 任务包装，勿重写）
    ├── reject()        ← 公开入口（同上）
    ├── _do_accept()    ← 按需重写
    └── _do_reject()    ← 按需重写
```

### 5.6 适配器 `__init__` 注意事项

重写 `Request` 内部类的 `__init__` 时，必须透传参数并调用 `super().__init__()`，详见 [适配器开发入门 - `__init__` 注意事项](../developer-guide/adapters/getting-started.md#init-注意事项)（`Request` 同理，参数为 `adapter, request_id, account_id`）。

## 6. 适配器实现检查清单

### 基础要求
- [ ] 若重写了 `__init__`，已调用 `super().__init__()`（确保 Send / Request 工厂初始化）

### 请求事件转换
- [ ] 请求事件包含 `request_id` 字段（强烈推荐）
- [ ] `detail_type` 正确映射为 `"friend"` 或 `"group"`
- [ ] 保留平台原始数据在 `{platform}_raw` 字段中
- [ ] `request_id` 生成规则有文档说明

### 请求操作
- [ ] `Request` 内部类已实现（如平台支持请求操作）
- [ ] `_do_accept()` / `_do_reject()` 已重写（公开入口 `accept()` / `reject()` 勿重写——绕过 scope 授权闸口）
- [ ] 操作返回标准 API 响应格式
- [ ] 不支持的操作返回 `retcode=10002`
- [ ] 网络错误返回 `retcode=33xxx`（遵循 API 响应标准）

### 请求类型上下文留存（异构端点平台，见 §5.3）
- [ ] 请求事件入口已留存 `request_id → {请求类型, sub_type, group_id, 账户}` 上下文
- [ ] 条目字段与 §5.3.3 统一字段表一致（含 `ts` 时间戳；`request_id` 一一对应、处理后删除）
- [ ] `accept` / `reject` 端点路由顺序为 kwargs 显式传参 > 缓存 > 回退默认端点 + WARNING
- [ ] 类型覆盖参数使用保留名 `request_type` / `sub_type` / `group_id`（无 `_request_type` 一类私有约定名）
- [ ] 缓存有 TTL 与容量上限，操作提交成功后清理对应条目
- [ ] 多账户：操作账户经 `self.request_context.get("account_id")` 读取（`Using()` > 事件链兜底），留存账户作事件链缺失时兜底
- [ ] 审批账户解析失败快速失败（34005），不回退默认账户
- [ ] 默认统一存储单键快照：启动加载、事件到达/处理后写透、存储不可用降级仅内存

## 7. 错误码扩展

请求操作相关的**适配器实现层**推荐错误码（遵循 [API 响应标准](api-response.md) §3.2，
落在 `34xxx` 平台错误段的低三位自定义）：

| 错误码 | 错误名 | 说明 |
|-------|-------|------|
| 34001 | Request Not Found | 请求不存在或已过期 |
| 34002 | Request Already Handled | 请求已被处理 |
| 34003 | Request Not Supported | 平台不支持该类型的请求操作 |
| 34004 | Permission Denied | Bot 无权处理此请求（平台返回） |
| 34005 | Request Account Unresolved | 请求所属账户无法解析到账户实例（快速失败，不回退默认账户） |

> **与框架码的边界**：以上 `340xx` 是**平台/适配器**返回的请求处理失败；
> ErisPulse 框架在 `scope.actions` 禁用某模块的 request 动作时，**在调用适配器之前**
> 直接返回 `34601`（Action Denied，见 [API 响应标准 §5.3](api-response.md#53-框架扩展返回码34xxx-平台错误段的低三位自定义)），
> 两者互不替代：先过 `34601` 框架闸口，再落到平台层 `340xx` 错误。

## 8. 相关文档

**实现请求操作时配套对照**：
- [事件转换标准](event-conversion.md) - 完整的事件转换规范（含 `request_id` 字段要求）
- [API 响应标准](api-response.md) - 适配器 API 响应格式标准（操作返回值与错误码）
- [存储后端](../advanced/storage-backends.md) - 需要跨重启留存请求上下文时的统一 KV 存储

**同一适配器的其它 DSL**：
- [发送方法规范](send-method-spec.md) - Send 类的方法命名和参数规范
- [会话类型标准](session-types.md) - 会话类型定义和映射关系



### API 动作标准

# ErisPulse API 动作标准

> [!TIP]
> **什么时候需要读这篇**：当你在适配器中实现 Api DSL 标准动作（get_user_info / delete_message 等），或在模块中跨平台调用这些标准动作、需要确认参数与 data 字段时对照本文。不需要则跳过。

本文档定义 ErisPulse 适配器中 **OneBot12 标准 API 动作**的统一接口规范，使模块开发者可以面向标准接口编程，由适配器负责映射到平台原生 API。

> **覆盖范围**：OneBot12 标准动作中，`ApiDSL` 提供用户 / 群组 / 频道（Guild）/
> 消息管理 / 元（Meta）常规接口的强类型方法（`send_message` 由
> `SendDSL.Raw_ob12` 承担）。文件资源动作（upload_file / get_file）框架默认可用，见 §3.5。
> 平台扩展动作经 `Api.call("prefix.action", ...)` 调用。
> 规范中的 31 个动作均有 SDK 调用入口：用户 3、群组 6、频道 12、消息 2、文件 4、元动作 4；
> 两个分片动作按阶段拆成 Python 方法。入口存在不代表具体适配器支持，必须核对实际实现与 `get_supported_actions`。

## 1. 设计背景

ErisPulse 以 OneBot12 为消息、事件和动作的协议基线，并提供框架便利接口与扩展；各适配器的实际覆盖需要分别验证，不能由 SDK 存在方法推断为全面兼容。

`ApiDSL` 通过提供强类型的标准动作方法，解决这一问题：

```
模块代码（跨平台统一）             适配器实现（平台特定）
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  适配器 call_api / 覆盖
adapter.Api.get_group_list()      →  适配器 call_api / 覆盖
adapter.Api.delete_message("id")  →  适配器 call_api / 覆盖
```

## 2. 三层 DSL 并行结构

ErisPulse 适配器有三个并行的 DSL 内部类，各司其职：

```
BaseAdapter
├── Send(SendDSL)       ← 消息发送（Text/Image/Raw_ob12）
├── Request(RequestDSL)  ← 请求操作（accept/reject）
└── Api(ApiDSL)          ← 标准 API 动作（用户/群组/频道/消息管理/文件/元）★
```

| DSL | 职责 | 方法风格 | 返回值 |
|-----|------|---------|--------|
| `Send` | 发送消息 | 链式 + `asyncio.Task` | 标准响应 |
| `Request` | 处理请求事件 | `asyncio.Task` | 标准响应 |
| `Api` | 查询/管理操作 | `async` 方法 | 标准响应 |

## 3. 标准动作列表

### 3.1 用户相关

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | 无 | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | 无 | `list[get_user_info 响应]` |

### 3.2 群组相关

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `get_group_info(group_id)` | `get_group_info` | `group_id: str` | `group_id`, `group_name` |
| `get_group_list()` | `get_group_list` | 无 | `list[get_group_info 响应]` |
| `get_group_member_info(group_id, user_id)` | `get_group_member_info` | `group_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_group_member_list(group_id)` | `get_group_member_list` | `group_id: str` | `list[get_group_member_info 响应]` |
| `set_group_name(group_id, group_name)` | `set_group_name` | `group_id: str`, `group_name: str` | 无 |
| `leave_group(group_id)` | `leave_group` | `group_id: str` | 无 |

### 3.3 消息管理

| 方法 | OB12 动作 | 参数 | 说明 |
|------|----------|------|------|
| `delete_message(message_id)` | `delete_message` | `message_id: str` | 撤回/删除消息 |

> **发送消息**（`send_message`）由 `SendDSL` 的 `Raw_ob12` 处理，不在 `ApiDSL` 中重复。

### 3.4 频道（Guild）相关

OneBot12 频道体系分两级：**频道（guild）** 与 **子频道（channel）**。

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `get_guild_info(guild_id)` | `get_guild_info` | `guild_id: str` | `guild_id`, `guild_name` |
| `get_guild_list()` | `get_guild_list` | 无 | `list[get_guild_info 响应]` |
| `set_guild_name(guild_id, guild_name)` | `set_guild_name` | `guild_id: str`, `guild_name: str` | 无 |
| `get_guild_member_info(guild_id, user_id)` | `get_guild_member_info` | `guild_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_guild_member_list(guild_id)` | `get_guild_member_list` | `guild_id: str` | `list[get_guild_member_info 响应]` |
| `leave_guild(guild_id)` | `leave_guild` | `guild_id: str` | 无 |
| `get_channel_info(guild_id, channel_id)` | `get_channel_info` | `guild_id: str`, `channel_id: str` | `channel_id`, `channel_name` |
| `get_channel_list(guild_id, *, joined_only)` | `get_channel_list` | `guild_id: str`, `joined_only: bool=false` | `list[get_channel_info 响应]` |
| `set_channel_name(guild_id, channel_id, channel_name)` | `set_channel_name` | `guild_id`, `channel_id`, `channel_name` | 无 |
| `get_channel_member_info(guild_id, channel_id, user_id)` | `get_channel_member_info` | `guild_id`, `channel_id`, `user_id` | `user_id`, `user_name`, `user_displayname` |
| `get_channel_member_list(guild_id, channel_id)` | `get_channel_member_list` | `guild_id`, `channel_id` | `list[get_channel_member_info 响应]` |
| `leave_channel(guild_id, channel_id)` | `leave_channel` | `guild_id`, `channel_id` | 无 |

> 频道体系与群组（group）彼此独立：Discord / QQ 频道 / Kook 等平台实现频道接口，
> 传统 QQ / 微信实现群组接口，两者可同时存在或仅其一。

### 3.5 文件资源操作

> [!TIP]
> **框架默认可用**：`upload_file` / `get_file` 先透传适配器；适配器返回 `10002 Unsupported Action` 时由框架默认文件后端（`sdk.file`，内置 local 后端）兜底，零配置收 / 取闭环，无需能力声明标记。
> 适配器原生实现返回成功时照旧透传，行为不变。
> 框架签发的 `file_id` 形如 `ep:<sha256>`（内容寻址，同内容同 id）；`ep:` 前缀的 id 无论当前适配器是谁都由框架解析。平台原生 id 不带前缀，必须交给产生该引用的适配器解析，不能仅凭消息段里存在这个字段，就认定当前适配器可以下载或跨账户复用该资源。
> 适配器对非 `ep:` id 不支持时返回 `10002 Unsupported Action`（框架不兜底平台 id）；动作已实现但不支持所请求的获取方式时，按规范返回 `10004 Unsupported Param`，不要返回不可访问的 URL 或路径（框架 local 后端支持 `path` / `data`，不产出 URL）。
> 配置节 `[ErisPulse.file]`：`enabled`（默认 true，false 时回到适配器透传）/ `dir` / `quota_mb` / `max_file_mb`（默认 64.0，单文件大小上限 MB，0 = 不限，超限拒绝存储）/ `ttl_hours` / `cleanup_interval`（默认 3600 秒，0 = 关闭周期清理）/ `inbound_pin`（默认 false，true 时事件构造即后台预取入站媒体段并存入框架文件后端、签发 `ep:` file_id）。
>
> `SendDSL.File(file, filename)` 仍是 URL / 路径 / 字节的直传便利入口（见[发送方法规范](send-method-spec.md)），不等同于 `upload_file` 已完成资源登记。

整包传输（小文件）：

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256`（框架默认后端）, `url`/`path`/`data` |

`get_file` 的 `type` 缺省时按来源对齐：框架 `ep:` id 默认 `data`，平台原生 id 默认 `url`；显式 `type="url"` 解析 `ep:` 仍返回 `10004`。

`upload_file` 的 `type` 参数：
- `"url"`：通过 URL 上传（需提供 `url`）
- `"path"`：通过本地路径上传（需提供 `path`）
- `"data"`：通过二进制数据上传（需提供 `data`）

#### 3.5.1 分片传输（大文件）

OneBot12 的 `upload_file_fragmented` / `get_file_fragmented` 按 `stage` 区分阶段。
`ApiDSL` 将同一动作的三/两阶段拆分为独立方法（`offset` 为字节偏移，`data` 在 JSON 中为 Base64）；
适配器需要实际实现或委托支持这些动作的后端，不能因 SDK 有阶段方法就声明已经支持：

**分片上传三步**：`prepare` → `transfer`（循环逐片）→ `finish`

| 方法 | 对应 stage | 参数 | data 返回 |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id`（传输期用） |
| `upload_file_fragmented_transfer(file_id, offset, data)` | `transfer` | `file_id`, `offset: int`, `data: bytes` | 无 |
| `upload_file_fragmented_finish(file_id, sha256)` | `finish` | `file_id`, `sha256: str`（整文件校验） | `file_id` |

```python
total = os.path.getsize(path)
r = await adapter.Api.upload_file_fragmented_prepare(os.path.basename(path), total)
fid = r["data"]["file_id"]
offset = 0
with open(path, "rb") as f:
    while chunk := f.read(65536):
        await adapter.Api.upload_file_fragmented_transfer(fid, offset, chunk)
        offset += len(chunk)
sha256 = hashlib.sha256(open(path, "rb").read()).hexdigest()
await adapter.Api.upload_file_fragmented_finish(fid, sha256)
```

**分片下载两步**：`prepare` → `transfer`（循环取片）

| 方法 | 对应 stage | 参数 | data 返回 |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data`（本次分片字节） |

#### 3.5.2 平台资源动作与消息附件的边界

两个层不混用：

- **平台资源动作**（`upload_file` / `get_file` / 分片）只在平台有资源登记表时成立：QQBot `file_info`、Kook 资源 url、微信公众号 / 企业微信 `media_id`、Matrix `mxc://`、Yunhu `fileKey`。无登记表平台（Discord、Email、Minecraft、Terminal、Sandbox、Webhook）返回 `10002` 属语义正确，不是能力缺失。
- **消息附件**（媒体段）每个平台都有，形态各异：URL、multipart、`media_id`、`mxc://`、`file_path`、MIME base64、`base64://`。这一层由框架内部 file 模型统一：
  - 入站：`event.get_files()` / `event.get_file()` 把任一形态解析为 bytes 并经 `sdk.file.store` 铸 `ep:`（内容寻址去重，配额 / TTL / `max_file_mb` 治理）；`source_file_id` 保留平台原值。段内 URL 仅作 source 元数据——URL 会过期、需鉴权头或不可外链，不作主存储。
  - 平台 id 解析失败但段内带 http(s) URL 时，回退下载该 URL（Discord 等 CDN 直链场景）。
  - 出站：业务给 `ep:` / url / path / bytes，适配器转换器映射平台形态；无登记表平台直接内嵌 bytes（如 Email MIME 附件）。
- 无文件模型平台的附件不经过 upload / get-id 流程，仍完整收发；`10002` 不代表附件能力缺失。

### 3.6 元（Meta）动作

元动作不针对具体账号，无需 `Using()` 指定 Bot。

| 方法 | OB12 动作 | 参数 | data 返回 |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | 事件对象数组（不含元事件） |
| `get_supported_actions()` | `get_supported_actions` | 无 | `list[str]` 支持的动作名 |
| `get_status()` | `get_status` | 无 | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | 无 | `impl`, `version`, `onebot_version` |

### 3.7 通用扩展动作

| 方法 | 说明 |
|------|------|
| `call(action, **params)` | 平台扩展动作的逃生舱，遵循 OB12 扩展命名规则 `{prefix}.{action}` |

## 4. 使用方式

### 4.1 基本调用

```python
from ErisPulse import adapter

# 获取用户信息（跨平台统一）
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"用户名: {user_name}")

# 获取群列表
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# 撤回消息
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 指定 Bot 账号（多账户模式）

```python
# 使用指定 Bot 账号执行操作
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 平台扩展动作

```python
# 调用平台特有的扩展动作（建议使用 {prefix}.{action} 命名）
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 在事件处理器中使用

```python
from ErisPulse.Core.Event import message

@message()
async def handle(event):
    # 获取发送者详细信息
    user_id = event.get_user_id()
    platform = event.get_platform()

    result = await getattr(adapter, platform).Api.get_user_info(user_id)
    if result["status"] == "ok":
        user_name = result["data"]["user_name"]
        await event.reply(f"你好，{user_name}！")
```

### 4.5 批量扇出（ToMany）

多账号 / 多参数批量调用用 `ToMany()`：`Using` 每调用一次是一个执行账号；动作调用中**取值为列表 / 元组的关键字参数**展开为多个取值，与账号维度做笛卡尔积逐条调用（参数组合在外、账号在最内层）。每次调用都经标准 `_api_call` 链路（作用域判定、影子拦截、指标、`api.call`）。

```python
results = await (adapter.myplatform.Api.ToMany()
                 .Using("bot1").Using("bot2")                  # 账号维度
                 .Concurrency(4)                               # 并发上限（Interval / FailFast / Sequential 同 SendDSL 构建器）
                 .get_user_info(user_id=["1", "2", "3"])      # 2 账号 × 3 用户 = 6 次
                 .get_group_list())                            # 2 账号 = 2 次
# results：按动作调用顺序排列的标准响应列表，异常的调用为 None
```

| 项 | 说明 |
|------|------|
| 列表值参数 | 关键字参数取值为 `list` / `tuple` 时展开；位置参数与字符串不展开 |
| 按字面传递 | 列表值本身是参数时用 `literal([...])` 标记：`.call("set_names", names=literal(["a", "b"]))` |
| 扩展动作 | `.call("prefix.action", **params)` 同样被捕获，列表值参数同样展开 |
| 账号缺省 | 未调用 `Using` 时沿用进入 `ToMany()` 前的 `Using`，再缺省为当前事件账户 |
| 规则 | `Retry` / `Timeout` 作用于每次调用；`Hook` / `OnError` / `OnProgress` 按整批触发一次 |
| 上下文 | `BatchContext.plan` 列出每次调用的动作参数与账号：`{动作名: (args, kwargs), "Using": ((账号,), {})}` |

`ToMany()` 返回 `ApiManyBuilder`，用 `.run()` 执行（返回 `asyncio.Task`）。`RequestDSL` 不提供扇出：请求 ID 与账号绑定，批量审批按普通循环调用即可。

## 5. 适配器实现

### 5.1 默认行为（零配置）

`ApiDSL` 的默认实现将标准动作名作为 `endpoint` 直接传递给 `adapter.call_api()`：

```python
# ApiDSL 默认实现等价于：
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **账户字段**：框架按适配器 `call_api` 的实际消费方式自动适配账户绑定（标准名 `account_id`；旧名 `_account_id` 自动改写；函数体 `params.pop` 同样识别），未消费时剔除该字段避免泄漏进平台参数并提示一次——消费形态详见 [适配器开发 - 账户解析](../developer-guide/adapters/core-concepts.md#账户解析)。

**适用场景**：当适配器的底层后端自身即遵循 OneBot12 标准动作协议时，
`call_api` 天然支持标准动作名（如直接对接遵循该协议的服务端）。

### 5.2 覆盖标准方法（映射到平台原生 API）

适配器可覆盖单个标准方法，将其映射到平台原生 API：

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """MyPlatform 标准 API 动作实现"""

        async def get_user_info(self, user_id: str) -> dict:
            # 映射到平台原生 API
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # 平台侧错误：用 341xx～345xx 段自定义低三位（346xx 为框架保留，勿占用）
                return self._adapter.make_error(retcode=34400, message="用户不存在")

            user = raw["data"]
            return self._adapter.make_response(
                data={
                    "user_id": str(user["id"]),
                    "user_name": user.get("nick", ""),
                    "user_displayname": user.get("display_name", ""),
                    "user_remark": user.get("remark", ""),
                },
                raw=raw,
            )

        async def get_friend_list(self) -> dict:
            raw = await self._adapter._request("GET", "/friends")
            friends = [
                {
                    "user_id": str(u["id"]),
                    "user_name": u.get("nick", ""),
                    "user_displayname": u.get("display_name", ""),
                    "user_remark": u.get("remark", ""),
                }
                for u in raw.get("data", [])
            ]
            return self._adapter.make_response(data=friends, raw=raw)
```

### 5.3 未支持的动作

适配器未覆盖的标准方法走默认实现（委托给 `call_api`）。如果 `call_api` 也不支持该动作，应返回标准错误响应：

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"不支持的动作: {endpoint}")
    # ... 平台 API 调用
```

模块开发者可通过返回值的 `retcode` 判断是否支持：

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("该平台不支持获取好友列表")
```

## 6. 响应格式

所有 `ApiDSL` 方法返回标准 API 响应格式（详见 [API 响应标准](api-response.md)）：

```json
{
    "status": "ok",
    "retcode": 0,
    "data": { ... },
    "message_id": "",
    "message": "",
    "myplatform_raw": { ... }
}
```

> **注意**：信息查询类动作的 `message_id` 为空字符串（仅消息发送类动作才有 `message_id`）。

## 7. 与 SendDSL / RequestDSL 的关系

| 场景 | 使用 DSL | 示例 |
|------|---------|------|
| 发送消息 | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| 同意/拒绝请求 | `Request` | `adapter.Request("req_id").accept()` |
| 获取用户/群信息 | `Api` | `adapter.Api.get_user_info("123")` |
| 撤回消息 | `Api` | `adapter.Api.delete_message("msg_id")` |
| 退出群 | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. 适配器实现检查清单

### 标准动作
- [ ] `call_api` 能处理标准动作名（或覆盖对应 `ApiDSL` 方法）
- [ ] 不支持的动作返回 `retcode=10002`
- [ ] 返回值遵循标准 API 响应格式
- [ ] `data` 字段包含 OB12 标准定义的字段
- [ ] 频道平台需实现 `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel`
- [ ] 按 OneBot12 实现要求提供标准元动作；`get_latest_events` 仅 HTTP 通信方式必须支持
- [ ] `get_supported_actions` 的 data 是动作名数组；列出所有已实现动作（可不包含 `get_latest_events`），不是 SDK 方法列表
- [ ] 文件动作的支持情况、获取方式和 file_id 有效范围已说明；直传 `SendDSL.File` 不作为文件资源动作已实现的证据

### 扩展动作
- [ ] 平台扩展动作使用 `{prefix}.{action}` 命名
- [ ] 扩展动作的参数和响应仍遵循 OB12 动作请求/响应结构

## 9. 相关文档

**实现 Api DSL 返回值时配套对照**：
- [API 响应标准](api-response.md) - 适配器 API 响应格式标准

**同一适配器的其它 DSL**：
- [发送方法规范](send-method-spec.md) - Send 类的方法命名和参数规范
- [请求操作规范](request-action-spec.md) - Request DSL 的使用方式

**事件侧配套**：
- [事件转换标准](event-conversion.md) - 事件格式和消息段标准



### 标准动作覆盖对照

# OneBot12 标准动作适配器覆盖对照

> [!TIP]
> **什么时候需要读这篇**：当你的模块跨平台调用标准动作（`get_group_member_list` / `upload_file` 等），需要确认目标适配器是否支持该动作、不支持时返回什么；或评审适配器标准动作覆盖、核对某家 unsupported 清单时对照本文。不需要则跳过。

本文是 [API 动作标准](api-action-spec.md) 31 个标准动作对各官方适配器的静态审计：逐家读取 `Core.py` 的 `call_api` 路由、`Api` 内嵌类覆盖与 10002 集合后判定。**审计时点：2026-12-11**，基于各适配器仓库当时源码（版本见[缩写对照](#适配器缩写对照)）。适配器持续迭代，运行时支持性以 `get_supported_actions` 与实际返回的 `retcode` 为准。

## 图例

| 标记 | 含义 |
|------|------|
| **N** | 原生实现：`Api` 覆盖或 `call_api` 路由映射到平台 API（`send_message` 经 `Send.Raw_ob12`），平台能力有公开文档可依据，或为适配器本地行为 |
| **P** | 透传：动作名原样转发给协议服务端，按协议可期望支持（OB12 服务端可期望全部 31 动作；OB11 服务端仅同名动作） |
| **U** | 不支持：适配器显式返回 `10002`，或无实现且无协议期望（部分家的未实现动作落入原始端点透传，实际表现为平台错误码，见[通用注记](#通用注记)） |
| **?** | 无法核验：适配器有实现代码或透传路径，但平台 / 服务端无公开文档，实际可用性无法核验（见[无公开文档平台](#无公开文档平台)） |

`†` 表示签名偏离标准（需额外上下文参数），见[签名偏离注记](#签名偏离注记)。

## 覆盖矩阵

行 = 31 标准动作（按类别分组），列 = 适配器缩写。`send_message` 行按标准入口 `Send.Raw_ob12` 判定。

| 动作 | OB11 | OB12 | SL | DC | Kook | QQ | Oopz | TG | MX | YH | YHU | BILI | Allons | WeCom | MP | Email | MC | Term | SB | WH |
|------|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
| **用户（3）** | | | | | | | | | | | | | | | | | | | | |
| `get_self_info` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | U | N | N | N | N | N | N | N |
| `get_user_info` | N | P | ? | N | N | U | ? | N | N | N | U | ? | U | N | U | U | U | N | U | U |
| `get_friend_list` | P | P | ? | U | U | U | ? | U | U | U | U | U | U | U | U | U | U | N | U | U |
| **群组（6）** | | | | | | | | | | | | | | | | | | | | |
| `get_group_info` | P | P | ? | U | U | N | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U |
| `get_group_list` | P | P | ? | U | U | U | ? | U | N | U | U | U | U | U | U | U | U | N | U | U |
| `get_group_member_info` | P | P | ? | U | U | N | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| `get_group_member_list` | P | P | ? | U | U | N | U | U | N | U | ? | U | U | U | U | U | U | U | U | U |
| `set_group_name` | P | P | ? | U | U | U | U | U | N | U | U | U | U | U | U | U | U | U | U | U |
| `leave_group` | N | P | ? | U | U | U | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| **消息（2）** | | | | | | | | | | | | | | | | | | | | |
| `send_message` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | ? | N | N | N | N | N | N | N |
| `delete_message` | N | P | ? | N | N | N | ? | N | N | N† | ?† | U | ? | U | U | U | U | U | U | U |
| **频道（12）** | | | | | | | | | | | | | | | | | | | | |
| `get_guild_info` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_guild_name` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_info` | U | P | ? | N | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_list` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_guild` | U | P | ? | N | U | U | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_info` | U | P | ? | N | N | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_channel_name` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_info` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_list` | U | P | ? | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_channel` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **文件（4）** | | | | | | | | | | | | | | | | | | | | |
| `upload_file` | N† | P | ?† | U | N | N† | U | U | N | N | U | U | U | N | N | U | U | U | U | U |
| `get_file` | U | P | ? | U | N | U | ? | N | N | N | U | U | U | N | N | U | U | U | U | U |
| `upload_file_fragmented` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_file_fragmented` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **元（4）** | | | | | | | | | | | | | | | | | | | | |
| `get_latest_events` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_supported_actions` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_status` | P | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_version` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |

## 适配器缩写对照

| 缩写 | 适配器仓库 | 审计版本 |
|------|-----------|---------|
| OB11 | ErisPulse-OneBotAdapter | 4.6.6 |
| OB12 | ErisPulse-OneBot12Adapter | 4.6.4 |
| SL | ErisPulse-SnowLumaAdapter | 0.3.7 |
| DC | ErisPulse-DiscordAdapter | 4.4.7 |
| Kook | ErisPulse-KookAdapter | 4.3.11 |
| QQ | ErisPulse-QQBotAdapter | 5.3.8 |
| Oopz | ErisPulse-OopzAdapter | 0.1.4 |
| TG | ErisPulse-TelegramAdapter | 4.3.7 |
| MX | ErisPulse-MatrixAdapter | 4.6.6 |
| YH | ErisPulse-YunhuAdapter | 4.6.7 |
| YHU | ErisPulse-YunhuUserAdapter | 4.6.3 |
| BILI | ErisPulse-BilibiliAdapter | 0.3.4 |
| Allons | ErisPulse-AllonsAdapter | 4.3.6 |
| WeCom | ErisPulse-WeComAdapter | 0.1.5 |
| MP | ErisPulse-WechatMpAdapter | 4.3.5 |
| Email | ErisPulse-EmailAdapter | 4.3.5 |
| MC | ErisPulse-MinecraftAdapter | 0.1.4 |
| Term | ErisPulse-TerminalAdapter | 1.2.3 |
| SB | ErisPulse-SandboxAdapter | 4.2.6 |
| WH | ErisPulse-WebhookAdapter | 4.3.3 |

## 通用注记

- **文件动作的 U 不等于调用必失败**：`upload_file` / `get_file` / 两个分片动作返回 `10002` 时，框架默认文件后端（`sdk.file`）兜底，签发 `ep:` 前缀 file_id；矩阵记录的是适配器层行为。平台原生 id 不带 `ep:` 前缀，框架不兜底。详见 [API 动作标准 §3.5](api-action-spec.md#35-文件资源操作)。
- **U 的两种表现**：Kook / QQ / Oopz / Allons / BILI / YHU / Email / MC / Term / SB / WH 对未实现动作显式返回 `10002`；DC / TG / MX / WeCom / MP / YH 的部分未实现动作（下表逐家列出）落入原始端点透传，实际返回平台错误码（如 `34100`）而非 `10002`。模块判断支持性以 `retcode == 10002` 为准，透传失败同样不可用。
- **分片动作按基础动作名路由**：`ApiDSL` 的阶段方法（prepare / transfer / finish）以 `upload_file_fragmented` / `get_file_fragmented` 动作名加 `stage` 参数调用 `call_api`，矩阵按基础动作名判定。
- **OB11 的 P 仅限 OB11 同名动作**（`get_friend_list` / 群组 5 个 / `get_status`）：data 为 OB11 协议字段，未归一为 OB12 标准字段；OB12 特有动作名（频道 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`）在 OB11 协议无对应，标准 OB11 服务端返回不支持错误，记 U。

## 各家 unsupported 摘要与注记

### OB11（OneBot11）

- N 映射：`get_self_info`→`get_login_info`、`get_user_info`→`get_stranger_info`、`delete_message`→`delete_msg`、`leave_group`→`set_group_leave`、`send_message`→`send_msg`；`upload_file` 需 `group_id` / `user_id`（†）。
- U（18）：频道 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`——动作名透传 OB11 服务端，协议无对应。

### OB12（OneBot12）

- 31 动作全 P：动作名原样转发 OB12 服务端，实际覆盖取决于所连接服务端的实现。

### SL（SnowLuma）

- 31 动作全 ?：机制为 OB11 协议透传 + 5 个标准映射（同 OB11）+ `upload_file` 需 `group_id` / `user_id`（†）；SnowLuma 服务端实现无公开文档，可用性无法核验。

### DC（Discord）

- 显式 10002：`set_guild_name`、`get_guild_member_list`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、文件 4。
- 透传失败（34100）：`get_friend_list`、群组 6、`set_channel_name`、`get_latest_events`。
- `get_guild_info` / `get_guild_list` 的 data 同时保留旧 `group_*` 字段；`get_channel_info` 兼容旧单参签名。

### Kook

- U（17，均显式 10002）：`get_friend_list`、群组 6、`get_guild_member_info`、`get_guild_member_list`、`set_guild_name`、`leave_guild`、`get_channel_member_info`、`set_channel_name`、`leave_channel`、分片 2、`get_latest_events`。
- `upload_file` 经 `asset/create`，file_id 为资源 URL；`get_file` 仅解析 http(s) file_id（返回 URL 或下载字节），其余 id 返回 10002。
- `get_channel_list` 的 `joined_only=True` 返回 10004。

### QQ（QQBot）

- U（12）：`get_user_info`、`get_friend_list`、`get_group_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_channel_member_info`、`get_channel_member_list`、`get_file`、`get_file_fragmented`、`get_latest_events`（不缓存事件历史）。
- `upload_file` / 分片上传需 `target_type` + `target_id`（†，兼容 `group_id` / `user_id`）；file_id 为平台 `file_info`（带 TTL），仅用于同一目标的富媒体发送；QQ 开放平台无文件下载接口，`get_file` 显式 10002。
- `leave_channel` 映射为 `DELETE /channels/{channel_id}`。

### Oopz

- ?（12）：原生路由 `get_self_info`、`get_user_info`、`get_friend_list`、`get_group_info`、`get_group_list`、`get_guild_info`、`get_guild_list`、`get_channel_list`、`delete_message`、`get_file`、`leave_guild`，及 `send_message`（Send DSL）。
- U（16）：`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_guild_member_info`、`get_guild_member_list`、`get_channel_info`、`set_channel_name`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、`upload_file`、分片 2、`get_latest_events`。
- `call_api("send_message")` 显式 10002，发送经 Send DSL；元动作 3 为本地状态（N）。

### TG（Telegram）

- 显式 10002：`get_friend_list`、`get_group_list`、`upload_file`、分片 2。
- 透传失败（34100）：`get_group_member_list`、`set_group_name`、频道 12、`get_latest_events`。
- `get_file` 经 `getFile` + 文件下载；`get_user_info` / `get_group_info` 经 `getChat`。

### MX（Matrix）

- 显式 10002：`get_friend_list`（协议无好友概念）、分片 2。
- 透传失败（34100）：频道 12、`get_latest_events`。
- `upload_file` 上传内容仓库返回 `mxc://` file_id；`get_file` 下载字节，`type=url` 返回 10004。

### YH（云湖 Bot）

- 显式 10002：`get_friend_list`、`get_group_list`、`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、分片 2。
- 透传失败（34100）：频道 12、元动作 4（`get_latest_events` / `get_supported_actions` / `get_status` / `get_version` 均未实现）。
- 信息查询（`get_self_info` / `get_user_info` / `get_group_info`）走非官方公开 Web API；`delete_message` 需 `chat_id` / `chat_type`（†）；`get_file` 经 CDN 下载（Referer 防盗链），`call_api` 路径返回 base64。

### YHU（云湖用户端）

- ?（5）：`get_self_info`、`get_group_info`、`get_group_member_list`、`delete_message`（†）、`send_message`（Send DSL）。
- U（23）：`call_api` 仅路由 `/send`、`/edit`、`/recall` 等平台端点，其余标准动作名显式 10002；`get_user_info` 未实现（平台扩展为 `get_user`）。
- 元动作 3 为本地状态（N）；`get_group_member_list` 带可选扩展参数 `keywords`。

### BILI（Bilibili）

- ?（3）：`get_self_info`、`get_user_info`、`send_message`。
- U（25）：其余动作 `call_api` 兜底 10002。
- 元动作 3 本地实现（N）；`get_status` 的 data 为 `{"status": "ok"}`，不含 `good` / `bots`。

### Allons

- ?（2）：`send_message`（Send DSL）、`delete_message`。
- U（29）：其余标准动作名（含元动作 3）显式 10002，不作为 HTTP 路径透传。

### WeCom（企业微信）

- U（23）：`get_friend_list`、群组 6、`delete_message`、频道 12、`get_latest_events` 落入端点透传（34100）；分片 2 显式 10002。
- `upload_file` / `get_file` 经 `media/upload` / `media/get`（临时素材 `media_id`）。

### MP（微信公众号）

- U（24）：`get_user_info`、`get_friend_list`、群组 6、`delete_message`、频道 12、`get_latest_events` 落入端点透传（34100）；分片 2 显式 10002。
- `upload_file` / `get_file` 经临时素材 `media_id`；未认证号主动推送受限（被动回复上下文外返回 10003）。

### Email / MC（Minecraft）/ SB（Sandbox）/ WH（Webhook）

- 四家同构：N = `get_self_info`、`send_message`、元动作 3；其余 26 动作 U（`call_api` 兜底 10002）。
- MC 的 `send_message` 经 RCON，仅 text 段（空消息 / 非法 target_id 返回 10002）；平台扩展 `get_player_list` / `exec`。
- WH 的 `send_message` 需配置 `outgoing_url`，未配置返回 10002。

### Term（Terminal）

- N（8）：`get_self_info`、`get_user_info`、`get_friend_list`、`get_group_list`（恒空列表）、`send_message`、元动作 3。
- U（23）：`get_group_info`、`get_group_member_info`、`get_group_member_list`、`delete_message` 显式 10002；`set_group_name`、`leave_group`、频道 12、文件 4、`get_latest_events` 兜底 10002。

## 无公开文档平台

以下平台 / 服务端无公开 API 文档，矩阵中依赖其平台行为的单元格记 ?（适配器侧实现代码可在对应 `Core.py` 审计，但能力可用性无法据公开文档核验）：

| 平台 | ? 范围 | 说明 |
|------|--------|------|
| SnowLuma | 全部 31 | OB11 协议透传 + 标准映射，服务端实现无公开文档 |
| Oopz | 12 个原生路由动作 + send_message | 私有 Web API |
| Allons | send_message、delete_message | 私有 HTTP API |
| Bilibili IM | get_self_info、get_user_info、send_message | IM 收发无公开文档 |
| YunhuUser | get_self_info、get_group_info、get_group_member_list、delete_message、send_message | 用户端协议无公开文档 |

这些家的 U 单元格是适配器显式行为（10002），不受文档缺失影响；本地元动作（N）同样不依赖平台能力。

## 签名偏离注记

| 适配器 | 动作 | 偏离 |
|--------|------|------|
| YH | `delete_message` | 需关键字参数 `chat_id`、`chat_type`（`group` / `user`），缺失返回 10003 |
| YHU | `delete_message` | 需位置参数 `chat_id`、`chat_type`（int），标准单参调用不成立 |
| OB11 / SL | `upload_file` | 需 `group_id` 或 `user_id`（映射 `upload_group_file` / `upload_private_file`），缺失返回 10003 |
| QQ | `upload_file` | 需 `target_type`（user / group）+ `target_id`（兼容 `group_id` / `user_id`），缺失返回 10003 |
| YHU | `get_group_member_list` | 额外可选参数 `keywords`（搜索过滤） |



====
高级主题
====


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



======
平台特性指南
======


### 平台特性总览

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



### OneBot11 适配

# OneBot11平台特性文档

OneBot11Adapter 是基于 OneBot V11 协议构建的适配器。

---

## 文档信息

- 对应模块版本: 4.6.2
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：OneBot 是一个聊天机器人应用接口标准
- 适配器名称：OneBotAdapter
- 支持的协议/API版本：OneBot V11
- 多账户支持：默认多账户架构，支持同时配置和运行多个 OneBot 账户
- 配置键名：`OneBotAdapter`

## v5 范式更新（4.3.0 起）

本适配器已完成 v5 范式对齐（增量升级，API 兼容）：

- **BaseConverter 继承**：转换器公共字段（id/time/platform/self/raw）由框架 build_base_event 构建，按 OB11 字段名（echo/time/self_id）覆盖
- **spawn_background 任务归属**：Client 模式连接任务改用 Runtime.spawn_background（owner 归属，shutdown 自动回收）
- **框架软依赖**：安装适配器不再声明 ErisPulse 硬依赖，避免 pip 解析时调整框架版本；运行时检测 ErisPulse>=2.7.1 并在版本过低时打日志提示
- **启动版本日志**：初始化时输出 OneBotAdapter vX.Y.Z 已加载

已有能力（4.2.0 起支持）：多账户、Api DSL 标准动作映射（get_self_info→get_login_info 等）、Request DSL（好友/群请求审批：event.approve() / event.reject()）、EventMixin、i18n。

4.3.1 起请求事件处理按规范实现，详见下文[标准化对齐](#标准化对齐)章节。

---
## 标准Api动作（Api DSL）

适配器将 OneBot12 标准动作名自动映射到 OB11 动作名，模块可跨平台统一调用：

| OB12 标准动作 | OB11 动作 | 说明 |
|--------------|-----------|------|
| get_self_info | get_login_info | 字段标准化 user_id/user_name/user_displayname |
| get_user_info | get_stranger_info | 字段标准化 |
| delete_message | delete_msg | 撤回消息 |
| leave_group | set_group_leave | 退出群 |
| get_friend_list | get_friend_list | 动作名一致，默认透传 |
| get_group_info | get_group_info | 动作名一致，默认透传 |
| upload_file | upload_group_file / upload_private_file | 扩展 group_id/user_id 可选参数，filetype 自动检测类型路由 |

### 基本用法

```python
from ErisPulse import sdk
onebot = sdk.adapter.get("onebot11")

# 获取机器人信息
result = await onebot.Api.get_self_info()
print(result["data"]["user_id"], result["data"]["user_name"])

# 撤回消息
await onebot.Api.delete_message(message_id=123456)

# 上传群文件（filetype 自动检测类型路由到 upload_group_file）
result = await onebot.Api.upload_file(group_id=123456, file="/path/to/file.zip")

# 指定账户（多账户）
result = await onebot.Api.Using("main").get_self_info()

# 未映射的 OB11 动作通过 call() 逃生舱调用（NapCat/Lagrange 等扩展通用）
result = await onebot.Api.call("send_poke", group_id=123, user_id=456)
```

### OB11 协议扩展（NapCat/go-cqhttp/SnowLuma 通用）

高频扩展动作已封装为类型化方法（`OB11ExtensionApi` mixin），支持 IDE 补全：

```python
await onebot.Api.send_poke(user_id=789, group_id=123456)
await onebot.Api.set_msg_emoji_like(message_id=123, emoji_id="76")
await onebot.Api.mark_msg_as_read(group_id=123456)
result = await onebot.Api.get_group_msg_history(group_id=123456, count=20)
await onebot.Api.set_essence_msg(message_id=123)
result = await onebot.Api.ocr_image(image="https://example.com/img.png")
```

> 扩展动作直接用 OB11 动作名，不加平台前缀。少数未封装的动作用 `Api.call("action_name", ...)` 调用。

### Send 查询方法（已废弃）

以下 Send 方法仍可用但已标注废弃，推荐使用 Api DSL 替代：

| Send 方法（废弃） | Api DSL 替代 |
|------------------|-------------|
| `Send.GetLoginInfo()` | `Api.get_self_info()` |
| `Send.GetFriendList()` | `Api.get_friend_list()` |
| `Send.GetGroupInfo()` | `Api.get_group_info(group_id)` |
| `Send.GetGroupList()` | `Api.get_group_list()` |
| `Send.GetGroupMemberInfo(uid)` | `Api.get_group_member_info(gid, uid)` |
| `Send.GetGroupMemberList()` | `Api.get_group_member_list(gid)` |
| `Send.GetMsg(mid)` | `Api.call("get_msg", message_id=mid)` |
| `Send.GetForwardMsg(id)` | `Api.call("get_forward_msg", id=id)` |

## 标准化对齐

本节说明适配器与 ErisPulse 标准化规范对齐的行为。规范详情参见 SDK 文档《请求操作规范》（`docs/zh-CN/standards/request-action-spec.md`）与《API 响应规范》（`docs/zh-CN/standards/api-response.md`）。

### 请求事件处理（4.3.1 起）

适配器按请求操作规范实现请求事件的接收与响应：

- **上下文留存**：事件入口将 `request_id` 映射到 `{request_type, sub_type, group_id, account, ts}` 并缓存（TTL 3600 秒、上限 512 条，请求处理成功后清理），供后续 `accept()`/`reject()` 路由使用
- **端点路由优先级**：`accept()`/`reject()` 的 kwargs 显式传参（`request_type`/`sub_type`/`group_id` 为保留名）> 事件留存上下文 > 回退好友端点（`set_friend_add_request`）并输出 WARNING
- **群邀请/加群请求**：`request_type == "group"` 时正确路由到 `set_group_add_request`（加群 `sub_type="add"`、邀请 `sub_type="invite"`）
- **废弃说明**：4.3.1 之前通过私有参数 `_request_type` 指定请求类型的方式已废弃，传入会被忽略

### call_api 错误处理

- 账户未连接或连接已关闭时，`call_api` 不再抛出 `ConnectionError`，而是返回标准失败响应（`status="failed"`、`retcode=33001`）
- API 调用超时同样返回标准失败响应（`retcode=33001`）

### 账户字段双兼容

- `call_api` 同时接受标准字段 `account_id` 与旧字段名 `_account_id`（标准名优先）；框架 ApiDSL 自动适配，模块代码推荐使用 `account_id`
- Send DSL 全方法读取 `send_context`：事件链内自动使用当前事件来源账户，显式 `Using()` 指定的账户优先

### 错误码规范

| retcode | 含义 | 触发场景 |
|---------|------|----------|
| 0 | 成功 | 动作执行成功 |
| 33001 | 网络错误 | 账户未连接、连接已关闭、API 调用超时 |
| 10002 | 不支持的动作 | 调用未实现的动作 |
| 10003 | 参数错误 | 缺少必要参数 |

> 平台原始响应数据保留在 `onebot11_raw` 字段。

---
## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
```python
from ErisPulse.Core import adapter
onebot = adapter.get("onebot11")

# 使用默认账户发送
await onebot.Send.To("group", group_id).Text("Hello World!")

# 指定特定账户发送
await onebot.Send.Using("main").To("group", group_id).Text("来自主账户的消息")

# 链式修饰：@用户 + 回复
await onebot.Send.To("group", group_id).At(123456).Reply(msg_id).Text("回复消息")

# @全体成员
await onebot.Send.To("group", group_id).AtAll().Text("公告消息")
```

### 基础发送方法

- `.Text(text: str)`：发送纯文本消息。
- `.Image(file: Union[str, bytes], filename: str = "image.png")`：发送图片（支持 URL、Base64 或 bytes）。
- `.Voice(file: Union[str, bytes], filename: str = "voice.amr")`：发送语音消息。
- `.Video(file: Union[str, bytes], filename: str = "video.mp4")`：发送视频消息。
- `.Face(id: Union[str, int])`：发送 QQ 表情。
- `.File(file: Union[str, bytes], filename: str = "file.dat")`：发送文件（自动判断类型）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息（自动转换为 OB11）。
- `.Recall(message_id: Union[str, int])`：撤回消息。

### 群操作方法

以下方法需通过 `To("group", group_id)` 指定目标群，使用群上下文执行操作：

- `.Kick(user_id, reject_add_request=False)`：踢出群成员。
- `.Ban(user_id, duration=1800)`：禁言群成员（秒），0 表示解禁。
- `.WholeBan(enable=True)`：开启/关闭全员禁言。
- `.SetAdmin(user_id, enable=True)`：设置/取消群管理员。
- `.SetCard(user_id, card="")`：设置群名片。
- `.SetGroupName(name)`：修改群名称。
- `.Leave(is_dismiss=False)`：退群（群主可解散）。
- `.SetTitle(user_id, title="")`：设置群头衔。
- `.SetPortrait(file)`：设置群头像。

### 查询方法

- `.GetMsg(message_id)`：获取消息内容。
- `.GetForwardMsg(id)`：获取合并转发消息。
- `.GetLoginInfo()`：获取当前登录号信息。
- `.GetFriendList()`：获取好友列表。
- `.GetGroupInfo()`：获取群信息（需 `To("group", group_id)`）。
- `.GetGroupList()`：获取群列表。
- `.GetGroupMemberInfo(user_id)`：获取群成员信息（需 `To("group", group_id)`）。
- `.GetGroupMemberList()`：获取群成员列表（需 `To("group", group_id)`）。

### 好友操作方法

- `.Like(user_id, times=1)`：发送好友赞（最大 10 次）。

### 链式修饰方法（可组合使用）

链式修饰方法返回 `self`，支持链式调用，必须在最终发送方法前调用：

- `.At(user_id: Union[str, int], name: str = None)`：@指定用户（可多次调用）。
- `.AtAll()`：@全体成员。
- `.Reply(message_id: Union[str, int])`：回复指定消息。

### 链式调用示例

```python
# 基础发送
await onebot.Send.To("group", 123456).Text("Hello")

# @单个用户
await onebot.Send.To("group", 123456).At(789012).Text("你好")

# @多个用户
await onebot.Send.To("group", 123456).At(111).At(222).At(333).Text("大家好")

# 发送 OneBot12 格式消息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await onebot.Send.To("group", 123456).Raw_ob12(ob12_msg)

# 点赞
await onebot.Send.Like(123456, times=10)

# 禁言群成员
await onebot.Send.To("group", 123456).Ban(789012, duration=3600)

# 解禁
await onebot.Send.To("group", 123456).Ban(789012, duration=0)

# 踢人
await onebot.Send.To("group", 123456).Kick(789012)

# 设置群管理员
await onebot.Send.To("group", 123456).SetAdmin(789012)

# 修改群名
await onebot.Send.To("group", 123456).SetGroupName("新群名")

# 获取群信息
result = await onebot.Send.To("group", 123456).GetGroupInfo()

# 指定账户操作
await onebot.Send.Using("main").To("group", 123456).Ban(789012)
```

### 不支持的类型处理

如果调用未定义的发送方法，适配器会返回文本提示：
```python
# 调用不存在的方法
await onebot.Send.To("group", 123456).SomeUnsupportedMethod(arg1, arg2)
# 实际发送: "[不支持的发送类型] 方法名: SomeUnsupportedMethod, 参数: [...]"
```

## 请求操作（Request DSL）

适配器提供请求操作 DSL，用于处理好友请求和群请求（加群/邀请）的同意/拒绝操作。

### Event 快捷方法

请求事件支持 `event.approve()` 和 `event.reject()` 快捷方法，内部自动调用 Request DSL：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    comment = event.get("comment", "")

    if comment == "passphrase":
        await event.approve()
    else:
        await event.reject()

@request.on_group_request()
async def handle_group_request(event):
    group_id = event.get("group_id")
    await event.approve()
```

### 手动调用 Request DSL

```python
# 同意请求
await onebot.Request("flag_string").accept()

# 拒绝请求
await onebot.Request("flag_string").reject()

# 指定账户操作
await onebot.Request("flag_string").Using("main").accept()
```

### 完整示例

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    comment = event.get("comment", "")

    # 方式一：使用 Event 快捷方法
    if comment == "passphrase":
        await event.approve()
    else:
        await event.reject()

    # 方式二：使用 Request DSL
    flag = event.get("flag")
    if comment == "passphrase":
        await onebot.Request(flag).accept()
    else:
        await onebot.Request(flag).reject()
```

### 请求操作返回值

```python
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "",
    "message": ""
}
```

## 事件类型映射

### 标准 OB12 映射

| OB11 原始类型 | 转换后 detail_type | 说明 |
|--------------|-------------------|------|
| message_type: private | `private` | 私聊消息 |
| message_type: group | `group` | 群聊消息 |
| request_type: friend | `friend` | 好友请求 |
| request_type: group | `group` | 群请求 |
| meta_event_type: heartbeat | `heartbeat` | 心跳 |
| notice_type: group_upload | `group_file_upload` | 群文件上传 |
| notice_type: group_admin | `group_admin_change` | 群管理员变动 |
| notice_type: group_increase | `group_member_increase` | 群成员增加 |
| notice_type: group_decrease | `group_member_decrease` | 群成员减少 |
| notice_type: group_ban | `group_ban` | 群禁言 |
| notice_type: friend_add | `friend_increase` | 好友添加 |
| notice_type: friend_delete | `friend_decrease` | 好友删除 |
| notice_type: group_recall / friend_recall | `message_recall` | 消息撤回 |

### 平台特有事件（onebot11_ 前缀）

| OB11 原始类型 | 转换后 detail_type | 说明 |
|--------------|-------------------|------|
| meta_event_type: lifecycle | `onebot11_lifecycle` | OneBot 实现生命周期 |
| notify + sub_type: honor | `onebot11_honor` | 群荣誉变更 |
| notify + sub_type: poke | `onebot11_poke` | 戳一戳 |
| notify + sub_type: lucky_king | `onebot11_lucky_king` | 群红包运气王 |
| CQ 码未知类型 | 消息段 `onebot11_{type}` | 未识别的 CQ 码 |

### 事件示例

```json
// 好友请求
{
  "type": "request",
  "detail_type": "friend",
  "user_id": "789012",
  "comment": "请加好友",
  "request_id": "flag_abc123",
  "flag": "flag_abc123"
}

// 心跳
{
  "type": "meta_event",
  "detail_type": "heartbeat",
  "interval": 5000,
  "status": {...}
}

// 生命周期（平台特有）
{
  "type": "meta_event",
  "detail_type": "onebot11_lifecycle",
  "sub_type": "enable"
}

// 戳一戳（平台特有）
{
  "type": "notice",
  "detail_type": "onebot11_poke",
  "group_id": "123456",
  "user_id": "789012",
  "target_id": "345678"
}

// 群红包运气王（平台特有）
{
  "type": "notice",
  "detail_type": "onebot11_lucky_king",
  "group_id": "123456",
  "user_id": "789012",
  "target_id": "345678"
}

// 荣誉变更（平台特有）
{
  "type": "notice",
  "detail_type": "onebot11_honor",
  "group_id": "123456",
  "user_id": "789012",
  "honor_type": "talkative"
}

// CQ 码扩展消息段
{
  "type": "message",
  "message": [
    {"type": "onebot11_shake", "data": {}}
  ]
}
```

### 扩展字段说明

- 所有特有字段均以 `onebot11_` 前缀标识
- 保留原始事件数据在 `onebot11_raw` 字段
- 保留原始事件类型在 `onebot11_raw_type` 字段
- 消息内容中的 CQ 码会转换为相应的消息段（标准类型无前缀，未知类型加 `onebot11_` 前缀）
- 回复消息会添加 `reply` 类型的消息段
- @消息会添加 `mention` 类型的消息段

## 事件扩展方法

OneBot11 适配器为事件对象注册了以下平台专有方法，可在事件处理器中直接调用：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    raw_event = event.get_raw_event()
    raw_self_id = event.get_raw_self_id()
    sender_info = event.get_sender_info()
    sender_role = event.get_sender_role()
```

### 方法列表

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `get_raw_event()` | `dict` | 获取 OneBot11 完整原始事件数据 |
| `get_raw_self_id()` | `str` | 获取原始 self_id（Bot 的 QQ 号） |
| `get_sender_info()` | `dict` | 获取完整的发送者信息（包含 nickname、role、level 等） |
| `get_sender_role()` | `str` | 获取发送者在群内的角色（owner/admin/member） |
| `get_sender_level()` | `int` | 获取发送者等级 |
| `get_sender_title()` | `str` | 获取发送者群头衔 |
| `is_system_message()` | `bool` | 判断是否为系统消息（sub_type == "system"） |

### 使用示例

```python
from ErisPulse.Core.Event import message, command

@message.on_group_message()
async def handle_group(event):
    role = event.get_sender_role()
    if role == "admin" or role == "owner":
        await event.reply("管理员好！")

    title = event.get_sender_title()
    if title:
        await event.reply(f"你的头衔是: {title}")

@command("whoami")
async def whoami(event):
    info = event.get_sender_info()
    nickname = info.get("nickname", "未知")
    level = event.get_sender_level()
    await event.reply(f"昵称: {nickname}, 等级: {level}")
```

## 配置选项

OneBot11 适配器采用多账户架构，每个账户独立配置。配置键名为 `OneBotAdapter`。

### 账户配置字段

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|------|------|------|--------|------|
| `bot_id` | `str` | 是 | `""` | 机器人 QQ 号，用于标识账户 |
| `mode` | `str` | 否 | `"server"` | 运行模式：`"server"`（被动监听）或 `"client"`（主动连接） |
| `url` | `str` | 否 | `"ws://127.0.0.1:3001"` | Client 模式的 WebSocket 地址 |
| `token` | `str` | 否 | `""` | 认证 Token（Client 模式连接 Token / Server 模式验证 Token） |
| `server_path` | `str` | 否 | `"/"` | Server 模式的 WebSocket 路径 |
| `enabled` | `bool` | 否 | `true` | 是否启用该账户 |
| `name` | `str` | 否 | `""` | 账户备注名称 |

### 内置默认值

- 重连间隔：30秒
- API调用超时：30秒

### 配置示例

```toml
[OneBotAdapter.accounts.main]
bot_id = "123456789"
mode = "server"
server_path = "/onebot-main"
token = "main_token"
enabled = true

[OneBotAdapter.accounts.backup]
bot_id = "987654321"
mode = "client"
url = "ws://127.0.0.1:3002"
token = "backup_token"
enabled = true

[OneBotAdapter.accounts.test]
bot_id = "111222333"
mode = "client"
url = "ws://127.0.0.1:3003"
enabled = false
```

### 默认配置

如果未配置任何账户，适配器会自动创建：
```toml
[OneBotAdapter.accounts.default]
bot_id = ""
mode = "server"
server_path = "/"
enabled = true
```

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "123456",
    "message": "",
    "onebot11_raw": {...}
}
```

### 多账户发送语法

```python
# 账户选择方法
await onebot.Send.Using("main").To("group", 123456).Text("主账户消息")
await onebot.Send.Using("backup").To("group", 123456).Image("http://example.com/image.jpg")

# 通过 bot_id 选择账户
await onebot.Send.Using("123456789").To("group", 123456).Text("通过QQ号选择")

# API调用方式
await onebot.call_api("send_msg", account_id="main", group_id=123456, message="Hello")
```

### 账户解析优先级

`call_api` 和 `Using()` 中 `account_id` 参数的解析优先级：
1. 精确匹配账户名称
2. 匹配 `bot_id` 字段
3. 匹配账户的任意 `str` 类型字段
4. 回退到第一个已启用的账户

## 异步处理机制

OneBot11 适配器采用异步非阻塞设计，确保：
1. 消息发送不会阻塞事件处理循环
2. 多个并发发送操作可以同时进行
3. API 响应能够及时处理
4. WebSocket 连接保持活跃状态
5. 多账户并发处理，每个账户独立运行

## 错误处理

适配器提供完善的错误处理机制：
1. 网络连接异常自动重连（支持每个账户独立重连，间隔30秒）
2. API 调用超时处理（固定30秒超时，超时返回 `retcode=33001` 标准失败响应）
3. 账户未连接/连接已关闭时 `call_api` 返回 `retcode=33001` 标准失败响应，不再抛出 `ConnectionError`
4. 连接失败时自动按间隔重试

## 事件处理增强

多账户模式下，所有事件都会自动添加账户信息：
```python
{
    "type": "message",
    "detail_type": "private",
    "self": {"user_id": "123456789", "platform": "onebot11"},
    "platform": "onebot11",
    // ... 其他事件字段
}
```

适配器自动维护 `self_id → account_name` 映射，`event.reply()` 无需手动指定账户即可正确路由到来源账户。

## 管理接口

```python
# 获取所有账户信息
accounts = onebot.accounts

# 检查账户连接状态
connection_status = {
    account_id: connection is not None and not connection.closed
    for account_id, connection in onebot.connections.items()
}

# 动态启用/禁用账户（需要重启适配器）
onebot.accounts["test"].enabled = False
```

## self_id 自动映射

适配器会自动建立 OneBot `self_id`（QQ号）到 `account_name` 的映射关系，用于事件回路由：

```python
# 适配器内部自动完成
# 当收到事件时，self.user_id 字段填充为 bot_id
# 适配器自动记录: self_id("123456789") → account_name("main")

# 因此 event.reply() 可以自动找到正确的账户发送消息
@message.on_message()
async def handler(event):
    await event.reply("自动路由到正确的账户")
```



### OneBot12 适配

# OneBot12平台特性文档

OneBot12Adapter 是基于 OneBot V12 协议构建的适配器，作为 ErisPulse 框架的基线协议适配器。

---

## 文档信息

- 对应模块版本: 4.6.2
- 维护者: ErisPulse
- 协议版本: OneBot V12
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：OneBot V12 是一个通用的聊天机器人应用接口标准，是ErisPulse框架的基线协议
- 适配器名称：OneBot12Adapter
- 支持的协议/API版本：OneBot V12
- 多账户支持：完全多账户架构，支持同时配置和运行多个OneBot12账户

## v5 范式更新（4.3.0）

本适配器已完成 v5 范式对齐（增量升级，API 兼容）：

- **BaseConverter 继承**：转换器公共字段（id/time/platform/self/raw）由框架 build_base_event 构建，按 OB11 字段名（echo/time/self_id）覆盖
- **spawn_background 任务归属**：Client 模式连接任务改用 Runtime.spawn_background（owner 归属，shutdown 自动回收）
- **框架软依赖**：安装适配器不再声明 ErisPulse 硬依赖，避免 pip 解析时调整框架版本；运行时检测 ErisPulse>=2.7.1 并在版本过低时打日志提示
- **启动版本日志**：初始化时输出 OneBot12Adapter vX.Y.Z 已加载

已有能力（4.2.0 起支持）：多账户、Api DSL 标准动作映射（get_self_info→get_login_info 等）、Request DSL（好友/群请求审批：event.approve() / event.reject()）、EventMixin、i18n。

## 标准化对齐

本节说明适配器与 ErisPulse 标准化规范对齐的行为。规范详情参见 SDK 文档《请求操作规范》（`docs/zh-CN/standards/request-action-spec.md`）与《API 响应规范》（`docs/zh-CN/standards/api-response.md`）。

### 请求事件与 Request DSL

- **request_id 保障**：请求事件透传时保障顶层 `request_id` 字段（优先原生 `request_id`，OB11 风格实现回退映射 `flag` 字段；两者皆无时不合成），供 Request DSL 使用
- **缺省账户回退**：`Request` DSL（基于 `handle_quick_request` 动作）未显式 `Using()` 指定账户时，回退使用请求事件的来源账户（`request_context`），确保事件链内 `event.approve()`/`event.reject()` 正确路由

### call_api 错误处理

- 账户未连接或连接已关闭时，`call_api` 不再抛出 `ConnectionError`，而是返回标准失败响应（`status="failed"`、`retcode=33001`）
- API 调用超时同样返回标准失败响应（`retcode=33001`）

### 账户字段双兼容与 send_context

- `call_api` 同时接受标准字段 `account_id` 与旧字段名 `_account_id`（标准名优先）；框架 ApiDSL 自动适配，模块代码推荐使用 `account_id`
- `Send`/`Recall`/`Edit`/`Batch` 全方法读取 `send_context`：事件链内自动使用当前事件来源账户，显式 `Using()` 指定的账户优先

### 事件字段注入

- 所有事件注入 `self.account_id`（来源账户名），多账户模式下事件可正确回路由到来源账户
- 所有事件必含 `onebot12_raw_type` 字段（原始事件类型，符合事件转换规范）
- 表情包/贴纸消息段名为 `onebot12_sticker`（`.Sticker()` 方法内部发送该段）

### 错误码规范

| retcode | 含义 | 触发场景 |
|---------|------|----------|
| 0 | 成功 | 动作执行成功 |
| 33001 | 网络错误 | 账户未连接、连接已关闭、API 调用超时 |
| 10002 | 不支持的动作 | 后端不支持的动作请求 |
| 10003 | 参数错误 | 缺少必要参数 |

> 后端返回的原始响应数据保留在 `onebot12_raw` 字段。

---
## 标准Api动作（Api DSL）

OneBot12 后端原生支持所有 OB12 标准动作名，Api DSL 默认直接委托 call_api 透传（无需映射）：

```python
from ErisPulse import sdk
ob12 = sdk.adapter.get("onebot12")

result = await ob12.Api.get_self_info()
result = await ob12.Api.get_friend_list()
await ob12.Api.delete_message(message_id="MSG_ID")

# 指定账户（多账户）
result = await ob12.Api.Using("main").get_self_info()

# 平台扩展动作
result = await ob12.Api.call("extend_action", param=1)
```

> 支持的动作以后端实现为准（NapCat/Lagrange/LLOneBot 等）；不支持的动作由后端返回错误并透传。

---

## 请求操作（Request DSL）

基于 OneBot12 标准的 handle_quick_request 动作，处理好友请求与加群邀请的同意/拒绝：

### Event 便捷方法

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    if event.get("platform") != "onebot12":
        return
    comment = event.get("comment", "")
    if comment == "passphrase":
        await event.approve()      # 同意
    else:
        await event.reject()       # 拒绝
```

### 手动调用 Request DSL

```python
await ob12.Request("request_flag").accept()
await ob12.Request("request_flag").reject()
await ob12.Request("request_flag").Using("main").accept()
```

---
## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：

```python
from ErisPulse.Core import adapter
onebot12 = adapter.get("onebot12")

# 使用默认账户发送
await onebot12.Send.To("group", group_id).Text("Hello World!")

# 指定特定账户发送
await onebot12.Send.To("group", group_id).Account("main").Text("来自主账户的消息")
```

### 大小写不敏感调用

所有发送方法和链式修饰方法均支持大小写不敏感调用，适配器会自动映射到正确的标准方法名：

```python
# 以下所有调用方式等价
await onebot12.Send.To("user", 123).Text("hello")
await onebot12.Send.To("user", 123).text("hello")
await onebot12.Send.To("user", 123).TEXT("hello")

# 链式修饰方法同样支持
await onebot12.Send.To("group", 123).At(456).Text("hello")
await onebot12.Send.To("group", 123).at(456).TEXT("hello")
await onebot12.Send.To("group", 123).AT(456).text("hello")
```

### 不支持的方法调用

当调用不存在的方法时，适配器会返回友好的文本提示，而不是抛出异常：

```python
# 调用不支持的方法
result = await onebot12.Send.To("user", 123).UnsupportedMethod("test")

# 返回的结果是发送的文本消息
# 消息内容: [不支持的发送类型] 方法名: UnsupportedMethod, 参数: [args[0]: 'test']
```

### 基础消息类型

- `.Text(text: str)`：发送纯文本消息
- `.Image(file: Union[str, bytes], filename: str = "image.png")`：发送图片消息（支持URL、Base64或bytes）
- `.Audio(file: Union[str, bytes], filename: str = "audio.ogg")`：发送音频消息
- `.Voice(file: Union[str, bytes], filename: str = "voice.ogg")`：发送语音消息（Audio的别名，兼容OneBot11）
- `.Video(file: Union[str, bytes], filename: str = "video.mp4")`：发送视频消息

### 链式修饰方法（返回self支持链式调用）

- `.At(user_id: Union[str, int])`：@用户（可多次调用）
- `.AtAll()`：@全体成员
- `.Reply(message_id: Union[str, int])`：回复消息

### 原始消息发送

- `.Raw_ob12(message: Union[Dict, List[Dict]], **kwargs)`：发送OneBot12原始格式消息（符合命名规范）

### 其他消息类型

- `.Sticker(file_id: str)`：发送表情包/贴纸（`onebot12_sticker` 消息段）
- `.Location(latitude: float, longitude: float, title: str = "", content: str = "")`：发送位置

### 管理功能

- `.Recall(message_id: Union[str, int])`：撤回消息
- `.Edit(message_id: Union[str, int], content: Union[str, List[Dict]])`：编辑消息
- `.Raw(message_segments: List[Dict])`：发送原生OneBot12消息段
- `.Batch(target_ids: List[str], message: Union[str, List[Dict]], target_type: str = "user")`：批量发送消息

## OneBot12标准事件

OneBot12适配器完全遵循OneBot12标准，事件格式无需转换，直接提交到框架。

### 新增特性：原始事件类型字段

符合 `standards/event-conversion.md` 规范，所有事件都会保留原始事件类型字段 `onebot12_raw_type`：

```python
{
    "id": "event-id",
    "type": "message",              # 事件类型
    "onebot12_raw_type": "message", # 原始事件类型（与type相同）
    "detail_type": "private",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "message": [{"type": "text", "data": {"text": "Hello"}}],
    "alt_message": "Hello",
    "time": 1234567890
}
```

### 消息事件 (Message Events)

```python
# 私聊消息
{
    "id": "event-id",
    "type": "message",
    "onebot12_raw_type": "message",
    "detail_type": "private",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "message": [{"type": "text", "data": {"text": "Hello"}}],
    "alt_message": "Hello",
    "time": 1234567890
}

# 群聊消息
{
    "id": "event-id",
    "type": "message",
    "onebot12_raw_type": "message",
    "detail_type": "group",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "group_id": "group-id",
    "message": [{"type": "text", "data": {"text": "Hello group"}}],
    "alt_message": "Hello group",
    "time": 1234567890
}
```

### 通知事件 (Notice Events)

```python
# 群成员增加
{
    "id": "event-id",
    "type": "notice",
    "onebot12_raw_type": "notice",
    "detail_type": "group_member_increase",
    "self": {"user_id": "bot-id"},
    "group_id": "group-id",
    "user_id": "user-id",
    "operator_id": "operator-id",
    "sub_type": "approve",
    "time": 1234567890
}

# 群成员减少
{
    "id": "event-id",
    "type": "notice",
    "onebot12_raw_type": "notice",
    "detail_type": "group_member_decrease",
    "self": {"user_id": "bot-id"},
    "group_id": "group-id",
    "user_id": "user-id",
    "operator_id": "operator-id",
    "sub_type": "leave",
    "time": 1234567890
}
```

### 请求事件 (Request Events)

```python
# 好友请求
{
    "id": "event-id",
    "type": "request",
    "onebot12_raw_type": "request",
    "detail_type": "friend",
    "self": {"user_id": "bot-id"},
    "user_id": "user-id",
    "comment": "申请消息",
    "request_id": "request-flag",
    "flag": "request-flag",
    "time": 1234567890
}

# 群邀请请求
{
    "id": "event-id",
    "type": "request",
    "onebot12_raw_type": "request",
    "detail_type": "group",
    "self": {"user_id": "bot-id"},
    "group_id": "group-id",
    "user_id": "user-id",
    "comment": "申请消息",
    "request_id": "request-flag",
    "flag": "request-flag",
    "sub_type": "invite",
    "time": 1234567890
}
```

### 元事件 (Meta Events)

```python
# 生命周期事件
{
    "id": "event-id",
    "type": "meta_event",
    "onebot12_raw_type": "meta_event",
    "detail_type": "lifecycle",
    "self": {"user_id": "bot-id"},
    "sub_type": "enable",
    "time": 1234567890
}

# 心跳事件
{
    "id": "event-id",
    "type": "meta_event",
    "onebot12_raw_type": "meta_event",
    "detail_type": "heartbeat",
    "self": {"user_id": "bot-id"},
    "interval": 5000,
    "status": {"online": true},
    "time": 1234567890
}
```

## 配置选项

### 账户配置

每个账户独立配置以下选项：

- `mode`: 该账户的运行模式 ("server" 或 "client")
- `server_path`: Server模式下的WebSocket路径
- `server_token`: Server模式下的认证Token（可选）
- `client_url`: Client模式下要连接的WebSocket地址
- `client_token`: Client模式下的认证Token（可选）
- `enabled`: 是否启用该账户
- `platform`: 平台标识，默认为 "onebot12"
- `implementation`: 实现标识，如 "go-cqhttp"（可选）

### 配置示例

```toml
[OneBotv12_Adapter.accounts.main]
mode = "server"
server_path = "/onebot12-main"
server_token = "main_token"
enabled = true
platform = "onebot12"
implementation = "go-cqhttp"

[OneBotv12_Adapter.accounts.backup]
mode = "client"
client_url = "ws://127.0.0.1:3002"
client_token = "backup_token"
enabled = true
platform = "onebot12"
implementation = "shinonome"

[OneBotv12_Adapter.accounts.test]
mode = "client"
client_url = "ws://127.0.0.1:3003"
enabled = false
```

### 默认配置

如果未配置任何账户，适配器会自动创建：

```toml
[OneBotv12_Adapter.accounts.default]
mode = "server"
server_path = "/onebot12"
enabled = true
platform = "onebot12"
```

## 发送方法返回值

### 消息发送方法
所有消息发送方法（如 `.Text()`, `.Image()`, `.Raw_ob12()` 等）均返回一个 `asyncio.Task` 对象，可以直接 await 获取发送结果：

```python
task = await onebot12.Send.To("group", 123456).Text("Hello")
```

### 链式修饰方法
所有链式修饰方法（如 `.At()`, `.AtAll()`, `.Reply()`）均返回 `self`，支持链式调用：

```python
# 组合使用多个修饰方法
await onebot12.Send.To("group", 123456).Reply("msg123").At(789).At(790).Text("文本")
```

## API响应标准

适配器遵循 ErisPulse 标准化返回规范（`standards/api-response.md`）：

```python
# 成功响应
{
    "status": "ok",              // 必须：执行状态
    "retcode": 0,                // 必须：返回码（0表示成功）
    "data": {                     // 必须：响应数据
        "message_id": "123456",
        "time": 1632847927.599013
    },
    "message_id": "123456",       // 必须：消息ID（无则为空字符串）
    "message": "",                // 必须：错误信息（成功时为空）
    "echo": "1234",               // 可选：原样返回请求中的echo
    "onebot12_raw": {...}        // 可选：原始响应数据
}

# 失败响应
{
    "status": "failed",           // 必须：执行状态
    "retcode": 10003,            // 必须：返回码（非0表示失败）
    "data": None,                // 必须：失败时为null
    "message_id": "",            // 必须：失败时为空字符串
    "message": "缺少必要参数",    // 必须：错误描述
    "echo": "1234",              // 可选：原样返回请求中的echo
    "onebot12_raw": {...}        // 可选：原始响应数据
}
```

### 错误码规范

遵循 OneBot12 标准错误码：

- **0**: 成功
- **1xxxx**: 动作请求错误
- **2xxxx**: 动作处理器错误
- **3xxxx**: 动作执行错误（33001为网络超时）

### 多账户发送语法

```python
# 账户选择方法
await onebot12.Send.Using("main").To("group", 123456).Text("主账户消息")
await onebot12.Send.Using("backup").To("group", 123456).Image("http://example.com/image.jpg")

# API调用方式
await onebot12.call_api("send_message", account_id="main", 
    detail_type="group", group_id=123456, 
    content=[{"type": "text", "data": {"text": "Hello"}}])
```

## 异步处理机制

OneBot12适配器采用异步非阻塞设计：

1. 消息发送不会阻塞事件处理循环
2. 多个并发发送操作可以同时进行
3. API响应能够及时处理
4. WebSocket连接保持活跃状态
5. 多账户并发处理，每个账户独立运行

## 错误处理

适配器提供完善的错误处理机制：

1. 网络连接异常自动重连（支持每个账户独立重连，间隔30秒）
2. API调用超时处理（固定30秒超时，超时返回 `retcode=33001` 标准失败响应）
3. 账户未连接/连接已关闭时 `call_api` 返回 `retcode=33001` 标准失败响应，不再抛出 `ConnectionError`
4. 不支持的方法调用会返回友好的文本提示

## 事件处理增强

多账户模式下，所有事件都会自动添加账户信息：

```python
{
    "type": "message",
    "onebot12_raw_type": "message",  // 原始事件类型
    "detail_type": "private",
    "self": {"user_id": "123456"},  // 发送事件的账户ID（标准字段）
    "platform": "onebot12",
    // ... 其他事件字段
}
```

## 管理接口

```python
# 获取所有账户信息
accounts = onebot12.accounts

# 检查账户连接状态
connection_status = {
    account_id: connection is not None and not connection.closed
    for account_id, connection in onebot12.connections.items()
}

# 动态启用/禁用账户（需要重启适配器）
onebot12.accounts["test"].enabled = False
```

## OneBot12标准特性

### 消息段标准

OneBot12使用标准化的消息段格式：

```python
# 文本消息段
{"type": "text", "data": {"text": "Hello"}}

# 图片消息段
{"type": "image", "data": {"file_id": "image-id"}}

# 提及消息段
{"type": "mention", "data": {"user_id": "user-id", "user_name": "Username"}}

# 回复消息段
{"type": "reply", "data": {"message_id": "msg-id"}}
```

### API标准

遵循OneBot12标准API规范：

- `send_message`: 发送消息
- `delete_message`: 撤回消息
- `edit_message`: 编辑消息
- `get_message`: 获取消息
- `get_self_info`: 获取自身信息
- `get_user_info`: 获取用户信息
- `get_group_info`: 获取群组信息

## 最佳实践

1. **配置管理**: 建议使用多账户配置，将不同用途的机器人分开管理
2. **错误处理**: 始终检查API调用的返回状态
3. **消息发送**: 使用合适的消息类型，避免发送不支持的消息
4. **连接监控**: 定期检查连接状态，确保服务可用性
5. **性能优化**: 批量发送时使用Batch方法，减少网络开销
6. **方法调用**: 推荐使用标准的大驼峰命名（如 `.Text()`），但也支持小写形式以兼容不同编程风格(这种方式可能会不兼容旧版本)



### SnowLuma 适配

# SnowLuma平台特性文档

SnowLumaAdapter 是基于 SnowLuma 后端（NTQQ hook）构建的适配器，使用 OneBot v11 协议通信。作为 `ErisPulse-OneBot11Adapter[snowluma]` 可选扩展安装（`pip install "ErisPulse-OneBot11Adapter[snowluma]"`）。

---

## 文档信息

- 对应模块版本: 0.3.4
- 维护者: ErisPulse
- 协议版本: OneBot v11（NapCat/go-cqhttp 兼容扩展）
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：SnowLuma 是基于 NTQQ hook 的 QQ 协议实现，API 全面向 NapCat 对齐，通过 OneBot v11 协议对外提供服务（默认端口：HTTP 3000、WS 3001）
- 适配器名称：SnowLumaAdapter
- 支持的协议/API版本：OneBot V11（官方动作目录共 200 个动作，适配器全量覆盖；全面兼容 NapCat，可直接连接 NapCat 后端）
- 多账户支持：默认多账户架构，支持同时配置和运行多个账户
- 配置键名：`SnowLuma_Adapter`
- i18n：支持 5 语言（zh-CN / zh-TW / en / ja / ru）

### 与 OneBot11 适配器的关系

SnowLuma 使用 OB11 协议，标准动作与事件转换与 OneBot11 适配器同构（OB12 标准动作名自动映射）。
主要差异：

1. **默认 client 模式**：主动连接 SnowLuma WS（`ws://127.0.0.1:3001`），无需公网监听；另支持 server（反向 WS）/ http（API+轮询）/ webhook（API+上报）共四种模式
2. **bot_id 自动识别**：无需在账户配置中填写 QQ 号，适配器启动后自动探测并维护 `self_id → account_name` 映射
3. **200 个动作全量封装**：类型化方法 169 个（127 个通用扩展 + 42 个 SnowLuma 特有），其余为 Core 直调 / ApiDSL 透传 / 服务端别名，完整对照见适配器仓库 [docs/api-coverage.md](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter/blob/main/docs/api-coverage.md)
4. **合并转发扩展链路**：专用端点 + `upload_forward_msg`（上传节点取 resid）+ `get_forward_msg`（解析转发内容）三级回退

---

## 标准Api动作（Api DSL）

适配器将 OneBot12 标准动作名自动映射到 OB11 动作名，模块可跨平台统一调用：

| OB12 标准动作 | OB11 动作 | 说明 |
|--------------|-----------|------|
| get_self_info | get_login_info | 字段标准化 user_id/user_name/user_displayname |
| get_user_info | get_stranger_info | 字段标准化 |
| delete_message | delete_msg | 撤回消息 |
| leave_group | set_group_leave | 退出群 |
| upload_file | upload_group_file / upload_private_file | 扩展 group_id/user_id 可选参数 |

### 基本用法

```python
from ErisPulse import sdk
snowluma = sdk.adapter.get("snowluma")

# 获取机器人信息
result = await snowluma.Api.get_self_info()
print(result["data"]["user_id"], result["data"]["user_name"])

# 撤回消息
await snowluma.Api.delete_message(message_id=123456)

# upload_file 扩展参数（OB11 文件上传绑定目标，group_id/user_id 可选）
await snowluma.Api.upload_file(type="path", name="doc.pdf", path="./doc.pdf", group_id="123456")
await snowluma.Api.upload_file(type="url", name="img.jpg", url="https://...", user_id="789")

# 指定账户（多账户）
result = await snowluma.Api.Using("main").get_self_info()

# 服务端别名等少数动作通过 call() 逃生舱调用（SnowLuma/NapCat 通用）
result = await snowluma.Api.call("upload_foward_msg", messages=[...])  # upload_forward_msg 别名
```

> **命名约定**：OB11 协议扩展直接用动作名（`send_poke`），不加 `snowluma.` 前缀。只有真正平台独有的功能才用 `{prefix}.xxx`。

## 标准化对齐

本节说明适配器与 ErisPulse 标准化规范对齐的行为。规范详情参见 SDK 文档《请求操作规范》（`docs/zh-CN/standards/request-action-spec.md`）与《API 响应规范》（`docs/zh-CN/standards/api-response.md`）。

### 请求事件处理（0.3.3 起）

适配器按请求操作规范实现请求事件的接收与响应（与 OneBot11 适配器同构）：

- **上下文留存**：事件入口将 `request_id` 映射到 `{request_type, sub_type, group_id, account, ts}` 并缓存（TTL 3600 秒、上限 512 条，请求处理成功后清理），供后续 `accept()`/`reject()` 路由使用
- **端点路由优先级**：`accept()`/`reject()` 的 kwargs 显式传参（`request_type`/`sub_type`/`group_id` 为保留名）> 事件留存上下文 > 回退好友端点（`set_friend_add_request`）并输出 WARNING
- **群邀请/加群请求**：`request_type == "group"` 时正确路由到 `set_group_add_request`（加群 `sub_type="add"`、邀请 `sub_type="invite"`）
- **废弃说明**：通过私有参数 `_request_type` 指定请求类型的方式已废弃，传入会被忽略

### call_api 错误码

- HTTP 调用失败（连接异常/超时）返回 `retcode=33001` 标准失败响应
- 响应格式异常（无法解析为标准结构）返回 `retcode=34100`，原始数据保留在 `snowluma_raw` 字段

| retcode | 含义 | 触发场景 |
|---------|------|----------|
| 0 | 成功 | 动作执行成功 |
| 33001 | 网络错误 | HTTP 调用失败、API 调用超时 |
| 34100 | 平台错误 | 响应格式异常（原始数据保留在 `snowluma_raw`） |

### 账户字段双兼容与 send_context

- `call_api` 同时接受标准字段 `account_id` 与旧字段名 `_account_id`（标准名优先）；框架 ApiDSL 自动适配，模块代码推荐使用 `account_id`
- Send DSL 全方法读取 `send_context`：事件链内自动使用当前事件来源账户，显式 `Using()` 指定的账户优先

### 事件字段规范化

- meta 事件顶层 `type` 统一为 `"meta"`（原 `meta_event` 不再使用）
- 所有特有字段均以 `snowluma_` 前缀标识，原始数据保留在 `snowluma_raw`

---

## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：

```python
from ErisPulse import sdk
snowluma = sdk.adapter.get("snowluma")

# 使用默认账户发送
await snowluma.Send.To("group", group_id).Text("Hello World!")

# 指定特定账户发送
await snowluma.Send.Using("main").To("group", group_id).Text("来自主账户的消息")

# 链式修饰：@用户 + 回复
await snowluma.Send.To("group", group_id).At(123456).Reply(msg_id).Text("回复消息")
```

### 基础发送方法

- `.Text(text: str)`：发送纯文本消息。
- `.Image(file: Union[str, bytes], filename: str = "image.png")`：发送图片（支持 URL、Base64 或 bytes）。
- `.Voice(file: Union[str, bytes], filename: str = "voice.amr")`：发送语音消息。
- `.Video(file: Union[str, bytes], filename: str = "video.mp4")`：发送视频消息。
- `.Face(id: Union[str, int])`：发送 QQ 表情。
- `.File(file: Union[str, bytes], filename: str = "file.dat")`：发送文件。
- `.MergeForward(nodes, title="合并聊天记录")`：发送合并转发消息（见下节）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息（自动转换为 OB11；纯 node 段列表自动路由合并转发）。
- `.Recall(message_id: Union[str, int])`：撤回消息。

### 合并转发

```python
nodes = [
    {
        "type": "node",
        "data": {
            "user_id": "10000",
            "nickname": "MyBot",
            "content": [{"type": "text", "data": {"text": "【1/3】标题\n正文…"}}],
        },
    },
]

# 发送合并转发（三级回退，SnowLuma / NapCat 后端均适用）：
# ① send_group/private_forward_msg 专用端点（NapCat 原生，SnowLuma 兼容）
# ② upload_forward_msg 取 resid → send_msg 发 forward 段（SnowLuma 扩展链路）
# ③ send_msg 直发 node 段
await snowluma.Send.To("group", group_id).MergeForward(nodes)

# 解析已收到的合并转发消息（入站 forward 段以 onebot11_forward 透传，data.id 为 resid）
result = await snowluma.Api.get_forward_msg(id="resid_xxx")
```

### 群操作方法

以下方法需通过 `To("group", group_id)` 指定目标群：

- `.Kick(user_id, reject_add_request=False)`：踢出群成员。
- `.Ban(user_id, duration=1800)`：禁言群成员（秒），0 表示解禁。
- `.WholeBan(enable=True)`：开启/关闭全员禁言。
- `.SetAdmin(user_id, enable=True)`：设置/取消群管理员。
- `.SetCard(user_id, card="")`：设置群名片。
- `.SetGroupName(name)`：修改群名称。
- `.Leave(is_dismiss=False)`：退群（群主可解散）。
- `.SetTitle(user_id, title="")`：设置群头衔。
- `.SetPortrait(file)`：设置群头像。

### 拍一戳 / 社交

- `.GroupPoke(user_id)`：群内戳一戳（需 `To("group", group_id)`）。
- `.FriendPoke(user_id)`：好友戳一戳。
- `.SendPoke(user_id)`：发送戳一戳（通用）。
- `.SetMsgEmojiLike(message_id, emoji_id)`：消息表情回应。

### QQ空间

- `.QzoneMsg(content)`：发表 QQ 空间说说。
- `.QzoneLike(tid)` / `.QzoneUnlike(tid)`：点赞/取消点赞。
- `.QzoneComment(tid, content)`：评论。
- `.QzoneDelete(tid)`：删除。

### 群文件 / 消息历史 / 已读状态

- `.UploadGroupFile(file, name)`：上传群文件（需 `To("group", group_id)`）。
- `.GetGroupFileUrl(file_id)`：获取群文件下载链接。
- `.GetGroupMsgHistory(message_id=0, count=20)`：获取群消息历史（message_id=0 从最新开始）。
- `.GetFriendMsgHistory(user_id, count=20)`：获取好友消息历史。
- `.MarkMsgAsRead(message_id)`：按消息 ID 标记已读。
- `.SetOnlineStatus(status)`：设置在线状态。

### 发送到会话（SnowLuma 扩展，群聊/私聊自动路由）

- `.AIRecord(character, text, chat_type=1)`：发送 AI 语音到群（需 `To("group", group_id)`；角色来自 `Api.get_ai_characters`）。
- `.CustomFace(emoji_id, reply_to=None)`：发送账号收藏表情（保留表情显示样式）。
- `.FlashMsg(fileset_id)`：发送闪传消息（对端收到后可下载）。
- `.ForwardSingle(message_id)`：转发单条消息到当前会话。
- `.TuwenArk(title, desc, jump_url, summary="[分享]", preview_url=...)`：发送图文 Ark 卡片。

### 更多 Send 便捷方法

| 方法 | 对应动作 | 说明 |
|------|---------|------|
| `.GroupReaction(msg_id, emoji_id)` | `set_group_reaction` | 群表情回应 |
| `.SetEssenceMsg(msg_id)` | `set_essence_msg` | 设置精华消息 |
| `.DeleteEssenceMsg(msg_id)` | `delete_essence_msg` | 移除精华消息 |
| `.SetFriendRemark(uid, remark)` | `set_friend_remark` | 设置好友备注 |
| `.OcrImage(image)` | `ocr_image` | OCR 图片识别 |
| `.GetImage(file)` | `get_image` | 获取图片信息 |
| `.GetRecord(file)` | `get_record` | 获取语音信息 |
| `.FetchPttText(message_id)` | `fetch_ptt_text` | 语音转文字 |

### 链式修饰方法（可组合使用）

- `.At(user_id: Union[str, int])`：@指定用户（可多次调用）。
- `.AtAll()`：@全体成员。
- `.Reply(message_id: Union[str, int])`：回复指定消息。

---

## OB11 扩展动作（Api DSL）

官方动作目录共 **200 个动作**，适配器类型化封装 169 个（`OB11ExtensionApi` 127 个通用 + `SnowLumaExtensionApi` 42 个 SnowLuma 特有），其余为 Core 直调 / ApiDSL 透传 / 服务端别名，逐条状态见适配器仓库 [覆盖对照表](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter/blob/main/docs/api-coverage.md)。
全部动作均可通过 `Api.call("action_name", ...)` 直接调用（SnowLuma/NapCat 通用部分跨后端可移植）。分组概览：

| 分组 | 代表动作 |
|------|----------|
| 拍一戳 / 社交 | send_poke / group_poke / friend_poke / send_like |
| 消息回应 / 精华 | set_msg_emoji_like / get_msg_emoji_likes / fetch_emoji_like / set_essence_msg / get_essence_msg_list |
| 已读 / 状态 | mark_msg_as_read / mark_all_as_read / set_online_status / set_diy_online_status / set_input_status / nc_get_user_status |
| 消息历史 | get_group_msg_history / get_friend_msg_history |
| 群管理扩展 | set_group_reaction / set_group_remark / set_group_sign / set_group_todo（含 cancel/complete/list）/ get_group_info_ex / get_group_shut_list / get_group_at_all_remain / set_group_kick_members / set_group_member_invite_policy / set_group_search / set_group_robot_add_option |
| 群标签 / 管理设置 | add_group_tag / delete_group_tag / get_group_tags / get_group_admin_settings / set_group_add_option / set_group_member_permissions / set_group_new_member_history_visibility |
| 好友 / 联系人 | set_friend_remark / delete_friend / set_friends_category / get_unidirectional_friend_list / get_friends_with_category / get_doubt_friends_add_request（含处理） |
| 群文件 | get_group_file_url / get_private_file_url / get_group_root_files / get_group_files_by_folder / create_group_file_folder / delete_group_file（含文件夹删除/重命名）/ move_group_file / trans_group_file / get_group_file_system_info |
| 群信息 | get_group_honor_info / get_group_share_link / get_group_system_msg / get_group_ignore_add_request / get_group_ignored_notifies |
| 群相册（列表） | get_group_album_list / get_group_album_media_list |
| QQ空间 | send_qzone_msg / get_qzone_msg_list / get_qzone_feeds / like_qzone / unlike_qzone / comment_qzone / delete_qzone_msg |
| 合并转发 / 单条转发 | get_forward_msg / upload_forward_msg / send_forward_msg / forward_group_single_msg / forward_friend_single_msg |
| Ark 卡片 / 小程序 | send_ark_share / send_group_ark_share / share_peer / share_group_ex / send_tuwen_ark / get_mini_app_ark / get_share_link |
| AI 语音 | get_ai_characters / get_ai_record / send_group_ai_record |
| 群公告 / 机型 / 装扮 | get_group_notice / send_group_notice / delete_group_notice / get_model_show / set_model_show / get_friend_dress |
| 媒体 / OCR | ocr_image / get_image / get_record / fetch_ptt_text |
| 凭证 / 能力 | get_cookies / get_csrf_token / get_credentials / get_clientkey / can_send_image / can_send_record / get_version_info |
| 工具 / 杂项 | check_url_safely / clean_cache / get_file / get_rkey / get_rkey_server / translate_en2zh / get_online_clients / get_profile_like / click_inline_keyboard_button |

### 使用示例

```python
snowluma = sdk.adapter.get("snowluma")

# 已读（按消息 ID 定位）
await snowluma.Api.mark_msg_as_read(message_id=123)

# 语音转文字（按消息 ID 定位）
result = await snowluma.Api.fetch_ptt_text(message_id=123)

# 表情回应详情
result = await snowluma.Api.get_msg_emoji_likes(message_id=123)

# 群公告
await snowluma.Api.send_group_notice(group_id=123456, content="公告", pinned=1)

# AI 语音
await snowluma.Api.send_group_ai_record(group_id=123456, character="1002", text="你好")
```

## SnowLuma 特有动作（SnowLumaExtensionApi）

以下动作为 SnowLuma 服务端特有（非 NapCat/Lagrange 通用），同样以类型化方法提供：

### QQ 空间扩展

```python
# 说说详情与一页评论（需有访问权限）
result = await snowluma.Api.get_qzone_msg_detail(tid="tid_xxx", num=20)
# 修改已发说说的查看权限：1=所有人，4=好友，16=部分好友，64=仅自己，128=部分好友不可见
await snowluma.Api.set_qzone_msg_right(tid="tid_xxx", ugc_right=64)
# 拉黑/解除拉黑某人（机器人自己的空间黑名单）
await snowluma.Api.set_qzone_ban(user_id=789, enable=True)
```

### 群相册

```python
result = await snowluma.Api.get_qun_album_list(group_id=123456)
await snowluma.Api.upload_image_to_qun_album(group_id=123456, album_id="a1", album_name="相册", file="https://a.jpg")
await snowluma.Api.upload_video_to_qun_album(group_id=123456, album_id="a1", album_name="相册", file="./v.mp4")
await snowluma.Api.do_group_album_comment(group_id=123456, album_id="a1", lloc="xxx", content="拍得不错")
await snowluma.Api.del_group_album_media(group_id=123456, album_id="a1", lloc="xxx")
```

### 系统表情

```python
result = await snowluma.Api.fetch_sys_faces()            # 完整目录（按分组）
result = await snowluma.Api.search_sys_faces(query="微笑")  # 按名称/别名/编号搜索
result = await snowluma.Api.fetch_face_entity(face_id=1)   # 按编号查询
result = await snowluma.Api.fetch_super_face_id(face_id=1) # 是否超级表情格式
```

### 流式接口

```python
# 分块上传文件到机器人本地（新流 → 逐块 → is_complete 合并，返回可发送的本地路径）
await snowluma.Api.upload_file_stream(stream_id="uuid", total_chunks=2, file_size=1024, filename="a.txt")
# 流式下载（file_info → file_chunk* → file_complete 分帧返回）
await snowluma.Api.download_file_stream(file_id="cached-id", chunk_size=65536)
await snowluma.Api.download_file_image_stream(file="https://a.jpg")
await snowluma.Api.download_file_record_stream(file_id="cached-record")
await snowluma.Api.clean_stream_temp_file()
```

### 闪传 / 收藏表情 / 底层通道

```python
# QQ 闪传：分享码 → fileset_id → 发送/列表/直链
fileset = await snowluma.Api.get_fileset_id(share_code="abcd1234")
await snowluma.Api.send_flash_msg(fileset_id="fs_xxx", group_id=123456)
result = await snowluma.Api.get_flash_file_list(fileset_id="fs_xxx")
result = await snowluma.Api.download_fileset(fileset_id="fs_xxx")

# 收藏表情
await snowluma.Api.add_custom_face(file="https://a.gif")
result = await snowluma.Api.fetch_custom_face(count=10, return_type="url")
await snowluma.Api.send_custom_face(emoji_id="emoji_id_or_md5", group_id=123456)

# 底层通道（高级用法）
await snowluma.Api.send_packet(cmd="Oidb.0xxxx", data="hex...")
await snowluma.Api.request_decrypt_key(db_path="./db")
await snowluma.Api.bot_exit()
```

---

## 事件类型映射

### 标准 OB12 映射

| OB11 原始类型 | 转换后 detail_type | 说明 |
|--------------|-------------------|------|
| message_type: private | `private` | 私聊消息 |
| message_type: group | `group` | 群聊消息 |
| request_type: friend | `friend` | 好友请求 |
| request_type: group | `group` | 群请求（加群/邀请） |
| notice_type: group_upload | `group_file_upload` | 群文件上传 |
| notice_type: group_admin | `group_admin_change` | 群管理员变动 |
| notice_type: group_increase | `group_member_increase` | 群成员增加 |
| notice_type: group_decrease | `group_member_decrease` | 群成员减少 |
| notice_type: group_ban | `group_ban` | 群禁言 |
| notice_type: friend_add | `friend_increase` | 好友添加 |
| notice_type: friend_delete | `friend_decrease` | 好友删除 |
| notice_type: group_recall / friend_recall | `message_recall` | 消息撤回 |

### 平台特有事件与扩展段

- 平台特有事件（poke/honor 等）使用 `snowluma_` 前缀的 detail_type
- 未识别的 CQ 码类型以 `onebot11_{type}` 前缀透传（协议级前缀）
- 入站合并转发消息段为 `onebot11_forward`（`data.id` 为 resid，可用 `Api.get_forward_msg(id=...)` 解析内容）

### 扩展字段说明

- 所有特有字段均以 `snowluma_` 前缀标识
- 保留原始事件数据在 `snowluma_raw` 字段
- 保留原始事件类型在 `snowluma_raw_type` 字段
- meta 事件顶层 `type` 统一为 `"meta"`

---

## 事件扩展方法

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    raw_self_id = event.get_raw_self_id()
    sender_info = event.get_sender_info()
    sender_role = event.get_sender_role()
```

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `get_raw_event()` | `dict` | 获取 SnowLuma 完整原始事件数据 |
| `get_raw_self_id()` | `str` | 获取原始 self_id（Bot 的 QQ 号） |
| `get_sender_info()` | `dict` | 获取完整的发送者信息（包含 nickname、role、level 等） |
| `get_sender_role()` | `str` | 获取发送者在群内的角色（owner/admin/member） |
| `get_sender_level()` | `int` | 获取发送者等级 |
| `get_sender_title()` | `str` | 获取发送者群头衔 |
| `is_system_message()` | `bool` | 判断是否为系统消息 |

---

## 配置选项

SnowLuma 适配器采用多账户架构，每个账户独立配置。配置键名为 `SnowLuma_Adapter`。

### 账户配置字段

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|------|------|------|--------|------|
| `mode` | `str` | 否 | `"client"` | `client`(主动连 WS) / `server`(反向 WS) / `http`(HTTP API+轮询) / `webhook`(HTTP API+上报) |
| `url` | `str` | 否 | `"ws://127.0.0.1:3001"` | Client 模式的 WebSocket 地址（SnowLuma 默认 WS 端口 3001） |
| `token` | `str` | 否 | `""` | 访问令牌（Bearer 认证） |
| `server_path` | `str` | 否 | `"/"` | Server 模式的 WebSocket 路径 |
| `http_url` | `str` | 否 | `"http://127.0.0.1:3000"` | http/webhook 模式的 API 地址 |
| `poll_interval` | `float` | 否 | `1.0` | http 模式事件轮询间隔（秒） |
| `webhook_path` | `str` | 否 | `"/snowluma_{account}"` | webhook 模式上报路由前缀 |
| `enabled` | `bool` | 否 | `true` | 是否启用该账户 |
| `name` | `str` | 否 | `""` | 账户备注名称 |

> bot_id（QQ 号）无需配置：适配器连接后自动识别，并维护 `self_id → account_name` 映射，
> `event.reply()` 自动路由到来源账户。

### 配置示例

```toml
[SnowLuma_Adapter.accounts.main]
mode = "client"
url = "ws://127.0.0.1:3001"
token = ""
enabled = true

[SnowLuma_Adapter.accounts.second]
mode = "client"
url = "ws://192.168.1.100:3001"
token = "second_token"
enabled = true
```

---

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",
    "retcode": 0,
    "data": {...},
    "message_id": "123456",
    "message": "",
    "snowluma_raw": {...}
}
```

### 多账户发送语法

```python
# 账户选择方法
await snowluma.Send.Using("main").To("group", 123456).Text("主账户消息")

# API调用方式
await snowluma.call_api("send_msg", account_id="main", group_id=123456, message="Hello")
```

## self_id 自动映射

适配器会自动建立 OneBot `self_id`（QQ号）到 `account_name` 的映射关系，用于事件回路由：

```python
@message.on_message()
async def handler(event):
    # 自动路由到正确的账户
    await event.reply("自动路由到来源账户")
```



### Telegram 适配

# Telegram平台特性文档

TelegramAdapter 是基于 Telegram Bot API 构建的适配器，支持多种消息类型和事件处理。

---

## 文档信息

- 对应模块版本: 4.3.3
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：Telegram 是一个跨平台的即时通讯软件
- 适配器名称：TelegramAdapter
- 支持的协议/API版本：Telegram Bot API
- 会话类型映射：`private` → 发送时用 `user`，`group`/`supergroup` → `group`，`channel` → `channel`

## 标准化对齐（4.3.3）

本章节说明 4.3.3 版本完成的标准化对齐内容：事件变更、多账户约定、错误码规范与 Send 规范。

### 事件变更

1. **群加入申请事件标准化**：
   - `detail_type` 由 `telegram_chat_join_request` 改为标准 `"group"`，`sub_type="join"`
   - `@request.on_group_request()` 现在能直接命中该事件
   - `request_id` 合成规则不变：`tjr_{chat_id}_{user_id}_{date}`
   - 事件可用 `event.approve()` / `event.reject()` 审批（对应 `approveChatJoinRequest` / `declineChatJoinRequest`）
2. **事件 `self.account_id` 注入**：所有事件携带产生它的账户名，多账户下 `event.reply()` 自动按该账户受理发送
3. **unknown 事件**：`self.user_id` 填 bot_id（与消息事件行为一致）

请求事件接口约定遵循 SDK 标准：[请求与审批动作规范](../standards/request-action-spec.md)。

### 账户与多账户

`call_api` 支持双兼容账户字段：标准字段 `account_id`（ApiDSL.Using 传此名）/ 旧别名 `_account_id`；框架 ApiDSL 自动适配新旧适配器。

```python
from ErisPulse import sdk
telegram = sdk.adapter.get("telegram")

await telegram.Api.Using("main").get_self_info()        # 标准方式指定账户
await telegram.Api.get_self_info(account_id="main")     # 显式传标准字段 account_id
```

### 错误码规范

| retcode | 说明 |
|---------|------|
| 0 | 成功 |
| 33001 | 网络错误（连接失败、超时等） |
| 34100 | 平台拒绝（原始响应保留在 `telegram_raw` 字段） |
| 10002 | 不支持的动作（如 `get_friend_list` / `get_group_list`，Telegram Bot API 无对应接口） |

### Send 规范

- HTML 方法名为 `HTML`，`Html` 为保留别名
- `Location` 签名补全 `title` / `content` 可选参数
- `AnswerCallback` / `Raw_json` 走 send_context 账户：在事件处理链内调用发送 DSL 时自动使用当前事件所属账户发送

## 标准Api动作（Api DSL）

适配器将 OB12 标准动作映射到 Telegram Bot API 并标准化 data 字段：

| OB12 标准动作 | Telegram API | data 字段 |
|--------------|--------------|----------|
| get_self_info | getMe | user_id / user_name / user_displayname |
| get_user_info(user_id) | getChat | user_id / user_name / user_displayname |
| get_group_info(group_id) | getChat | group_id / group_name |
| get_group_member_info(group_id, user_id) | getChatMember | user_id / user_name / telegram_role |
| delete_message(message_id) | deleteMessage | 自动按消息登记表补全 chat_id |
| leave_group(group_id) | leaveChat | - |

扩展动作：get_group_admin_list(group_id)（管理员列表）、get_chat_member_count(chat_id)（成员数）。

```python
from ErisPulse import sdk
telegram = sdk.adapter.get("telegram")

result = await telegram.Api.get_self_info()
result = await telegram.Api.get_group_info(group_id=-100123)
result = await telegram.Api.get_group_admin_list(-100123)
await telegram.Api.delete_message(message_id=55)   # 自动补全 chat_id
result = await telegram.Api.Using("main").get_self_info()
```

> Telegram Bot API 无获取好友列表/群列表接口，get_friend_list/get_group_list 显式返回
> retcode=10002（不支持的动作）。

---

## 请求操作（Request DSL）

处理加群申请，基于 approveChatJoinRequest / declineChatJoinRequest。4.3.3 起 `chat_join_request` 映射为标准 `group` 请求事件（`sub_type="join"`），`@request.on_group_request()` 现在能直接命中：

```python
from ErisPulse.Core.Event import request

@request.on_group_request()
async def handle_join_request(event):
    if event.get("platform") != "telegram":
        return
    # event["request_id"] 为合成标识（tjr_{chat_id}_{user_id}_{date}，规则不变）
    if event.get("sub_type") == "join":
        await event.approve()          # 同意（approveChatJoinRequest）
    # await event.reject()             # 拒绝（declineChatJoinRequest）

# 手动调用（需先收到过对应请求事件以登记上下文）
await telegram.Request(event["request_id"]).accept()
await telegram.Request(event["request_id"]).reject()
await telegram.Request(event["request_id"]).Using("main").accept()
```

---
## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
```python
from ErisPulse.Core import adapter
telegram = adapter.get("telegram")

await telegram.Send.To("user", user_id).Text("Hello World!")
```

### 基本发送方法

| 方法 | 说明 | 参数 |
|------|------|------|
| `.Text(text)` | 发送纯文本消息 | `text: str` |
| `.Face(emoji)` | 发送表情骰子 | `emoji: str`（如 🎲 🎯 🏀） |
| `.Markdown(text, content_type)` | 发送 Markdown 格式消息 | `content_type` 默认 `"MarkdownV2"` |
| `.HTML(text)` | 发送 HTML 格式消息（`Html` 为保留别名） | `text: str` |
| `.MergeForward(nodes, title)` | 发送合并转发消息（标题 + 每条 blockquote 引用块，4096 截断） | `nodes: List[Dict]`, `title: str` |
| `.Sticker(file)` | 发送贴纸 | `file: str (file_id/URL) \| bytes` |
| `.Location(lat, lng, title="", content="")` | 发送位置（可选标题与内容） | `latitude: float, longitude: float, title: str, content: str` |
| `.Venue(lat, lng, title, addr)` | 发送地点 | 含标题和地址 |
| `.Contact(phone, first, last)` | 发送联系人 | 含电话号码和姓名 |

### 媒体发送方法

所有媒体方法支持 `bytes`（上传）和 `str`（file_id / URL）两种输入：

| 方法 | 说明 |
|------|------|
| `.Image(file, caption, content_type)` | 发送图片 |
| `.Video(file, caption, content_type)` | 发送视频 |
| `.Voice(file, caption)` | 发送语音 |
| `.Audio(file, caption, content_type)` | 发送音频 |
| `.File(file, caption)` | 发送文件 |
| `.Document(file, caption, content_type)` | File 的别名 |

### 消息管理方法

| 方法 | 说明 |
|------|------|
| `.Edit(message_id, text, content_type)` | 编辑已有消息 |
| `.Recall(message_id)` | 删除指定消息 |
| `.Forward(from_chat_id, message_id)` | 转发消息（保留来源） |
| `.CopyMessage(from_chat_id, message_id)` | 复制消息（不带来源） |
| `.AnswerCallback(callback_query_id, text, show_alert)` | 应答回调查询（走 send_context 账户） |

### 原始消息发送

- `.Raw_ob12(message: List[Dict])`：发送 OneBot12 标准格式消息
- `.Raw_json(json_str: str)`：发送原始 JSON 格式消息（走 send_context 账户）

### 链式修饰方法

| 方法 | 说明 |
|------|------|
| `.At(user_id)` | @指定用户（通过 Telegram entities 实现，可多次调用） |
| `.AtAll()` | @全体成员（发送 `@All` 文本） |
| `.Reply(message_id)` | 回复指定消息 |
| `.Keyboard(inline_keyboard)` | 设置内联键盘（`list[list[dict]]`） |
| `.ProtectContent(protect)` | 保护内容（防止转发和保存） |
| `.Silent(silent)` | 静默发送（不通知用户） |

### 发送示例

```python
# 基本文本发送
await telegram.Send.To("user", user_id).Text("Hello World!")

# 带内联键盘的消息
from ErisPulse import sdk
telegram = sdk.adapter.get("telegram")
keyboard = [
    [{"text": "按钮1", "callback_data": "btn1"}, {"text": "按钮2", "callback_data": "btn2"}],
    [{"text": "访问官网", "url": "https://example.com"}],
]
await telegram.Send.To("group", group_id).Keyboard(keyboard).Text("请选择：")

# 媒体发送（URL 方式）
await telegram.Send.To("group", group_id).Image("https://example.com/image.jpg", caption="图片")

# @用户
await telegram.Send.To("group", group_id).At("6117725680").Text("你好！")

# 回复 + 保护内容
await telegram.Send.To("group", group_id).Reply("12345").ProtectContent().Text("机密消息")

# 静默发送
await telegram.Send.To("group", group_id).Silent().Text("静默通知")

# HTML 格式消息（Html 为旧名别名）
await telegram.Send.To("user", user_id).HTML("<b>加粗</b> <i>斜体</i>")

# 发送位置（带标题）
await telegram.Send.To("user", user_id).Location(39.9042, 116.4074, title="天安门", content="北京市中心")

# 应答回调查询
await telegram.Send.AnswerCallback(callback_query_id, text="已处理", show_alert=False)

# OneBot12 组合消息
ob12_message = [
    {"type": "text", "data": {"text": "复杂消息："}},
    {"type": "mention", "data": {"user_id": "6117725680", "user_name": "用户名"}},
    {"type": "reply", "data": {"message_id": "12345"}},
    {"type": "image", "data": {"file": "https://http.cat/200"}}
]
await telegram.Send.To("group", group_id).Raw_ob12(ob12_message)

# 发送贴纸
await telegram.Send.To("user", user_id).Sticker("CAACAgIAAxkBAA...")  # file_id
```

## 特有事件类型

Telegram 事件转换遵循 OneBot12 标准，同时通过 `telegram_` 前缀提供平台扩展。

### 消息事件 detail_type 映射

| Telegram chat.type | OneBot12 detail_type | 发送目标类型 |
|---|---|---|
| `private` | `private` | `user` |
| `group` | `group` | `group` |
| `supergroup` | `group` | `group` |
| `channel` | `channel` | `channel` |

### 特有事件类型

| detail_type | 说明 |
|---|---|
| `telegram_callback_query` | 回调查询（内联键盘按钮点击） |
| `telegram_inline_query` | 内联查询 |
| `telegram_chosen_inline_result` | 选择的内联结果 |
| `telegram_poll` | 投票事件 |
| `telegram_poll_answer` | 投票答案 |
| `telegram_my_chat_member` | Bot 自身成员状态变更 |
| `telegram_chat_member` | 聊天成员变更 |
| `telegram_shipping_query` | 运费查询 |
| `telegram_pre_checkout_query` | 预付款查询 |

> 加入聊天请求（chat_join_request）已标准化为 `group` 请求事件（`sub_type="join"`），
> 不再使用 `telegram_chat_join_request` 作为 detail_type；相关平台字段
> （`telegram_chat_join_request_id`、`telegram_chat` 等）仍保留。

### 标准消息段类型

转换后的消息段使用 OneBot12 标准格式：

| 消息段类型 | 说明 | data 字段 |
|---|---|---|
| `text` | 纯文本（不含 @用户名） | `text` |
| `mention` | @用户（标准 OB12） | `user_id`, `user_name` |
| `reply` | 回复引用 | `message_id`, `user_id` |
| `image` | 图片 | `file_id`, `url` |
| `video` | 视频 | `file_id`, `url`, `duration`, `width`, `height` |
| `voice` | 语音 | `file_id`, `url`, `duration` |
| `audio` | 音频 | `file_id`, `url`, `duration`, `title`, `performer` |
| `file` | 文件 | `file_id`, `url`, `file_name`, `file_size`, `mime_type` |
| `location` | 位置 | `latitude`, `longitude`, 可选 `title`, `address` |

### 平台扩展消息段

以 `telegram_` 前缀标识的扩展消息段：

| 消息段类型 | 说明 | data 字段 |
|---|---|---|
| `telegram_sticker` | 贴纸 | `file_id`, `emoji`, `sticker_type`, `url` |
| `telegram_animation` | GIF 动画 | `file_id`, `url`, `duration`, `caption` |
| `telegram_contact` | 联系人 | `phone_number`, `first_name`, `last_name`, `user_id` |
| `telegram_inline_keyboard` | 内联键盘 | `inline_keyboard` |

### 事件示例

#### 群聊消息（含 @提及）
```python
{
  "type": "message",
  "detail_type": "group",
  "platform": "telegram",
  "user_id": "6117725680",
  "user_nickname": "WSu2059",
  "group_id": "-1002850921906",
  "message_id": "172",
  "message": [
    {"type": "text", "data": {"text": "/it.echo "}},
    {"type": "mention", "data": {"user_id": "", "user_name": "@nm123_91178"}}
  ],
  "alt_message": "/it.echo @nm123_91178",
  "self": {
    "platform": "telegram",
    "user_id": "6117725680",
    "account_id": "default"
  },
  "telegram_chat": {
    "id": -1002850921906,
    "title": "ErisPulse",
    "username": "erispulse",
    "type": "supergroup"
  }
}
```

#### 群加入申请事件（标准化后）
```python
{
  "type": "request",
  "detail_type": "group",
  "sub_type": "join",
  "platform": "telegram",
  "user_id": "6117725680",
  "user_nickname": "申请者昵称",
  "request_id": "tjr_-1002850921906_6117725680_1731212345",
  "group_id": "-1002850921906",
  "comment": "邀请链接名称",
  "self": {
    "platform": "telegram",
    "user_id": "6117725680",
    "account_id": "default"
  },
  "telegram_chat_join_request_id": "",
  "telegram_chat": {
    "id": -1002850921906,
    "title": "ErisPulse",
    "type": "supergroup"
  }
}
```

#### 回调查询事件
```python
{
  "type": "notice",
  "detail_type": "telegram_callback_query",
  "user_id": "123456",
  "user_nickname": "YingXinche",
  "telegram_callback_id": "cb_123",
  "telegram_callback_data": "callback_data",
  "message_id": "msg_456"
}
```

#### 内联查询事件
```python
{
  "type": "request",
  "detail_type": "telegram_inline_query",
  "user_id": "789012",
  "user_nickname": "YingXinche",
  "telegram_query_id": "iq_789",
  "telegram_query_text": "search_text",
  "telegram_query_offset": "0"
}
```

#### 带内联键盘的消息
```python
{
  "type": "message",
  "detail_type": "group",
  "message": [
    {"type": "text", "data": {"text": "请选择："}},
    {
      "type": "telegram_inline_keyboard",
      "data": {
        "inline_keyboard": [
          [{"text": "按钮1", "callback_data": "btn1"}],
          [{"text": "访问", "url": "https://example.com"}]
        ]
      }
    }
  ]
}
```

## Event Mixin 扩展方法

适配器注册了以下平台专有方法，仅在 `platform == "telegram"` 时可用：

### 消息相关

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `is_bot_message()` | `bool` | 判断消息是否来自机器人 |
| `is_edited_message()` | `bool` | 判断是否为编辑过的消息 |
| `is_topic_message()` | `bool` | 判断是否为话题/Topic 消息 |
| `get_update_id()` | `int` | 获取 Telegram update ID |
| `get_chat_title()` | `str` | 获取聊天标题 |
| `get_chat_username()` | `str` | 获取聊天用户名 |
| `get_forward_from()` | `dict` | 获取转发来源信息 |
| `get_topic_id()` | `str` | 获取话题 ID |

### 回调查询相关

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `get_callback_data()` | `str` | 获取回调查询的 callback_data |
| `get_callback_id()` | `str` | 获取回调查询 ID（用于应答） |

### 消息段数据提取

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `get_inline_keyboard()` | `list` | 获取消息中的内联键盘 |
| `get_sticker_info()` | `dict` | 获取贴纸信息 |
| `get_contact_info()` | `dict` | 获取联系人信息 |
| `get_location()` | `dict` | 获取位置信息 |

### 使用示例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_message(event):
    if event.get("platform") != "telegram":
        return

    # 消息属性
    if event.is_bot_message():
        return  # 忽略机器人消息

    if event.is_edited_message():
        print("这是编辑过的消息")

    # 聊天信息
    title = event.get_chat_title()
    username = event.get_chat_username()

    # 转发来源
    forward = event.get_forward_from()

    # 消息段数据
    sticker = event.get_sticker_info()
    contact = event.get_contact_info()
    location = event.get_location()
    keyboard = event.get_inline_keyboard()

    # 话题
    if event.is_topic_message():
        topic_id = event.get_topic_id()

@notice.on_notice()
async def handle_notice(event):
    if event.get("platform") != "telegram":
        return

    if event.get("detail_type") == "telegram_callback_query":
        callback_data = event.get_callback_data()
        callback_id = event.get_callback_id()

        # 应答回调查询
        telegram = sdk.adapter.get("telegram")
        await telegram.Send.AnswerCallback(callback_id, text="已点击")

        # 回复消息（多账户下自动按事件所属账户受理）
        await event.reply(f"你点击了：{callback_data}")
```

## 扩展字段说明

- 所有特有字段均以 `telegram_` 前缀标识
- 保留原始数据在 `telegram_raw` 字段
- 保留原始事件类型在 `telegram_raw_type` 字段
- 事件 `self.account_id` 为产生事件的账户名（多账户下 `event.reply()` 自动按该账户受理）
- 频道消息使用 `detail_type="channel"`
- 私聊消息使用 `detail_type="private"`（发送时需转换为 `user`）
- 话题消息包含 `thread_id` 字段
- `@` 提及使用标准 `mention` 消息段类型（`type: "mention"`），文本中不含 @用户名

## 配置选项

Telegram 适配器支持多账号配置：

### 配置示例
```toml
[Telegram_Adapter.accounts.default]
token = "YOUR_BOT_TOKEN"
enabled = true

[Telegram_Adapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
enabled = true
```

### 运行模式

Telegram 适配器仅支持 **Polling（轮询）** 模式，Webhook 模式已移除。

### 代理配置

如需通过代理连接 Telegram API，请使用系统级代理（环境变量 `ALL_PROXY` / `HTTPS_PROXY`）。

### 旧版配置迁移

旧版单 token 配置会自动兼容：
```toml
# 旧版格式（仍可使用，但建议迁移）
[Telegram_Adapter]
token = "YOUR_BOT_TOKEN"
```

建议迁移到新格式：
```toml
[Telegram_Adapter.accounts.default]
token = "YOUR_BOT_TOKEN"
enabled = true
```



### Discord 适配

# Discord 平台特性文档

DiscordAdapter 是基于 Discord Gateway (WebSocket) 和 REST API v10 协议构建的适配器，整合了 Discord Bot 的核心功能，提供统一的事件处理和消息操作接口。

---

## 文档信息

- 对应模块版本: 4.4.3
- 维护者: ErisPulse
- Discord API 版本: v10
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：Discord 是一款广受欢迎的社区通讯平台，支持服务器、频道、私信等多种会话形式，提供完善的 Bot 开发接口
- 适配器名称：DiscordAdapter
- 多账户支持：支持同时配置多个 Discord 机器人
- 连接方式：Gateway WebSocket（接收事件）+ REST API（发送消息/调用接口）
- 认证方式：Bot Token（HTTP 头 `Authorization: Bot {token}`，Gateway IDENTIFY payload 携带 token）
- 链式修饰支持：支持 `.Reply()`、`.At()`、`.AtAll()` 等链式修饰方法
- OneBot12 兼容：支持发送 OneBot12 格式消息

## 配置说明

DiscordAdapter 支持多账户配置，每个账户对应一个独立的 Discord Bot。

```toml
# config.toml

# 账户1
[DiscordAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"       # Discord Bot Token（必填）
intents = 33281                 # Gateway Intents（可选，默认 33281）
enabled = true                  # 是否启用（可选，默认 true）

# 账户2
[DiscordAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
intents = 33281
enabled = true
```

**配置项说明（每个账户）：**

- `token`：Discord Bot Token（必填），从 [Discord Developer Portal](https://discord.com/developers/applications) 获取
- `intents`：Gateway Intents 位掩码（可选，默认 `33281`），决定 Bot 订阅的事件类型
- `bot_id`：Bot 的用户 ID（可选，运行时从 READY 事件自动获取，无需手动填写）
- `enabled`：是否启用该账户（可选，默认 `true`）

### Gateway Intents

Intents 使用位掩码，计算方式为各 Intent 值按位或（`|`）：

| Intent | 位 | 值 | 说明 | Privileged |
|-------|------|------|------|------|
| GUILDS | `1 << 0` | 1 | 服务器创建/删除/更新、频道、角色变更 | 否 |
| GUILD_MEMBERS | `1 << 1` | 2 | 成员加入/离开/更新 | 是 |
| GUILD_MESSAGES | `1 << 9` | 512 | 服务器消息收发 | 否 |
| MESSAGE_CONTENT | `1 << 15` | 32768 | 消息内容（无此 Intent 时 content 为空） | 是 |

默认值 `33281` = `GUILDS(1) | GUILD_MESSAGES(512) | MESSAGE_CONTENT(32768)`。

> **注意**：Privileged Intents 需在 Discord Developer Portal → Bot → Privileged Gateway Intents 中开启。如果 Bot 在超过 100 个服务器中，还需通过 Discord 审核。

**API 环境：**
- Discord REST API 基础地址：`https://discord.com/api/v10`
- Gateway WebSocket 地址：通过 `GET /gateway/bot` 动态获取，通常为 `wss://gateway.discord.gg/?v=10&encoding=json`

## 标准化对齐（4.4.3）

### 事件变更

1. **事件 id 唯一性**：MESSAGE_UPDATE / MESSAGE_DELETE、REACTION_ADD / REMOVE（含 REMOVE_ALL / REMOVE_EMOJI）等衍生事件的 `id` 改为 `"事件名:原始id"`（如 `MESSAGE_UPDATE:123456`），不再与 CREATE 事件撞 id 而被框架去重
2. **事件 `self.account_id` 注入**：所有事件携带产生它的账户名，多账户下 `event.reply()` 自动按该账户受理发送
3. **INTERACTION_CREATE 事件修正**：原误标为 `type="request"`（detail_type `interaction`），现改为 `type="notice"`、`detail_type="discord_interaction"`；交互数据保留在 `discord_interaction` 字段

### Api 签名对齐

| 动作 | 签名 | 说明 |
|------|------|------|
| get_channel_info | `(guild_id, channel_id)` | 新签名 guild_id 首参；仅传一个位置参数时兼容旧签名（视为 channel_id） |
| get_channel_list | `(guild_id, joined_only=False)` | 新增 joined_only 关键字参数 |
| get_guild_info / get_guild_list | - | data 使用 `guild_id` / `guild_name`（旧 `group_id` / `group_name` 字段保留，避免破坏已有调用方） |

### 错误码规范

错误码已按 SDK 标准化（原 `34000` 不再使用）：

| retcode | 说明 |
|---------|------|
| 0 | 成功 |
| 33001 | 网络错误（连接失败、超时等） |
| 34100 | 平台拒绝（原始响应保留在 `discord_raw` 字段） |
| 10002 | 不支持的动作（`get_guild_member_list` / `set_guild_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel` 显式返回，Discord REST 无对应语义） |
| 10003 | 参数错误（如消息登记表中无对应上下文导致无法撤回） |

## v5 范式更新（4.2.0）

本适配器已完成 v5 范式对齐（增量升级，API 兼容）：

- **BaseConverter 继承**：转换器公共字段由框架 `build_base_event` 构建
- **Api DSL**：标准Api动作映射（见下）
- **标准 keyboard 段**：转换为 Discord components（action row + buttons）；.Keyboard(rows) 修饰器接受通用结构
- **交互回调标准字段**：INTERACTION_CREATE 事件包含 interaction_id / button_data
- **spawn_background 任务归属**：连接任务改用 runtime.spawn_background
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志

### 标准Api动作

```python
from ErisPulse import sdk
discord = sdk.adapter.get("discord")

result = await discord.Api.get_self_info()                # GET /users/@me
result = await discord.Api.get_user_info(user_id)         # GET /users/{id}
result = await discord.Api.get_guild_info(guild_id)       # GET /guilds/{id}（data 用 guild_id / guild_name）
result = await discord.Api.get_guild_list()               # GET /users/@me/guilds
result = await discord.Api.get_channel_info(guild_id, channel_id)  # GET /channels/{id}（新签名 guild_id 首参）
result = await discord.Api.get_channel_list(guild_id)     # GET /guilds/{id}/channels
result = await discord.Api.get_guild_member_info(gid, uid)
await discord.Api.delete_message(message_id)              # 登记表自动补全 channel_id
await discord.Api.leave_guild(guild_id)
result = await discord.Api.Using("main").get_self_info()
```

### 按钮（keyboard / components）

```python
rows = [[{"label": "点击", "type": "callback", "data": "btn:1"},
         {"label": "官网",  "type": "link",     "data": "https://example.com"}]]
await discord.Send.To("channel", channel_id).Keyboard(rows).Text("请选择")
# 自动转换为 components: callback → custom_id / link → url
```

---
## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
```python
from ErisPulse.Core import adapter
discord = adapter.get("discord")

await discord.Send.To("group", channel_id).Text("Hello World!")
```

支持的发送类型包括：
- `.Text(text: str)`：发送纯文本消息。
- `.Embed(embed: dict | list)`：发送 Embed 嵌入消息，支持单个或多个 Embed。
- `.MergeForward(nodes, title="合并聊天记录")`：发送合并转发消息（Embed：标题 + 每条消息一个 field，≤25 fields，value ≤1024）。
- `.Image(file: bytes | str, filename: str = "image.png")`：发送图片，支持二进制数据或 URL。
- `.File(file: bytes | str, filename: str = None)`：发送文件，支持二进制数据或 URL。
- `.Reply(content: str, message_id: str)`：回复指定消息（便捷终端方法）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息。
- `.Raw_json(json_str: str)`：发送任意 Discord API 请求 JSON。

### 链式修饰方法（可组合使用）

链式修饰方法返回 `self`，支持链式调用，必须在最终发送方法前调用：

- `.Reply(message_id: str)`：回复（引用）指定消息，设置 `message_reference`。
- `.At(user_id: str)`：@指定用户，转换为 `<@user_id>`，可多次调用。
- `.AtAll()`：@所有人，转换为 `@everyone`。

### 链式调用示例

```python
# 基础发送
await discord.Send.To("group", channel_id).Text("Hello")

# 回复消息
await discord.Send.To("group", channel_id).Reply(msg_id).Text("回复消息")

# 便捷回复（一步到位）
await discord.Send.To("group", channel_id).Reply("回复内容", msg_id)

# @用户
await discord.Send.To("group", channel_id).At("user_id").Text("你好")

# @多个用户
await discord.Send.To("group", channel_id).At("user1").At("user2").Text("多用户@")

# @全体
await discord.Send.To("group", channel_id).AtAll().Text("公告")

# 组合使用
await discord.Send.To("group", channel_id).Reply(msg_id).At("user_id").Text("复合消息")

# Embed 嵌入消息
embed = {
    "title": "通知",
    "description": "这是一条嵌入消息",
    "color": 5814783,
    "fields": [{"name": "字段", "value": "值", "inline": True}],
}
await discord.Send.To("group", channel_id).Embed(embed)

# 发送图片
await discord.Send.To("group", channel_id).Image("https://example.com/image.png")
```

### 私信发送

私信发送时，适配器会自动创建 DM 频道：

```python
# 发送私信
await discord.Send.To("user", user_id).Text("私信内容")
await discord.Send.To("user", user_id).Embed(embed)
```

### 消息操作

```python
# 撤回消息
await discord.Send.To("group", channel_id).Recall(msg_id)

# OneBot12 格式
ob12_msg = [
    {"type": "text", "data": {"text": "Hello "}},
    {"type": "mention", "data": {"user_id": "user_id"}},
]
await discord.Send.To("group", channel_id).Raw_ob12(ob12_msg)
```

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",           // 执行状态: "ok" 或 "failed"
    "retcode": 0,             // 返回码（0 为成功）
    "data": {...},            // Discord API 原始响应
    "message_id": "xxx",      // 消息ID（发送消息时）
    "message": "",            // 错误信息
    "discord_raw": {...}      // 原始响应数据
}
```

### 错误码说明

| retcode | 说明 |
|---------|------|
| 0 | 成功 |
| 33001 | 网络错误（连接失败、超时等） |
| 34100 | 平台拒绝（权限不足、参数错误等，原始响应保留在 `discord_raw` 字段） |
| 10002 | 不支持的动作（见「标准化对齐（4.4.3）」错误码规范） |
| 10003 | 参数错误（如撤回时无对应消息上下文） |

## 特有事件类型

需要 `platform == "discord"` 检测再使用本平台特性。

### 核心差异点

1. **服务器/频道系统**：Discord 使用服务器（Guild）和频道（Channel）两层结构，频道是消息的基本发送目标
2. **Gateway 事件**：所有事件通过 WebSocket Gateway 接收，使用 Opcode + Dispatch 机制
3. **Intents 订阅**：通过位掩码订阅事件类型，`MESSAGE_CONTENT` 需 Privileged 权限
4. **消息段类型**：支持文本、图片、文件、视频、音频、Embed、Sticker 等消息段
5. **Mention 格式**：Discord 使用 `<@user_id>` 格式表示用户提及

### 扩展字段

所有特有字段均以 `discord_` 前缀标识：
- `discord_raw`：原始 Discord 事件数据
- `discord_raw_type`：原始事件类型名（如 `MESSAGE_CREATE`）
- `discord_guild_id`：服务器 ID
- `discord_channel_id`：频道 ID
- `discord_interaction`：交互事件数据（INTERACTION_CREATE）

### detail_type 映射

| Discord 场景 | detail_type | 说明 |
|---|---|---|
| 频道消息 | `channel` | ErisPulse 扩展类型 |
| 私信（DM） | `private` | OneBot12 标准类型 |

### 事件类型映射

| Discord 事件 | OneBot12 type | detail_type | 说明 |
|---|---|---|---|
| MESSAGE_CREATE | message | channel/private | 消息创建 |
| MESSAGE_UPDATE | message | channel/private | 消息编辑（id 为 `MESSAGE_UPDATE:原始id`） |
| MESSAGE_DELETE | notice | group_message_delete / private_message_delete | 消息删除（id 为 `MESSAGE_DELETE:原始id`） |
| MESSAGE_REACTION_ADD | notice | group_message_reaction_add | 表情回应添加（id 为 `MESSAGE_REACTION_ADD:原始id`） |
| MESSAGE_REACTION_REMOVE | notice | group_message_reaction_remove | 表情回应移除（id 为 `MESSAGE_REACTION_REMOVE:原始id`） |
| GUILD_MEMBER_ADD | notice | group_member_increase | 成员加入 |
| GUILD_MEMBER_REMOVE | notice | group_member_decrease | 成员离开 |
| GUILD_MEMBER_UPDATE | notice | group_member_update | 成员信息更新 |
| GUILD_ROLE_CREATE | notice | group_role_create | 角色创建 |
| GUILD_ROLE_DELETE | notice | group_role_delete | 角色删除 |
| CHANNEL_CREATE | notice | channel_create | 频道创建 |
| CHANNEL_DELETE | notice | channel_delete | 频道删除 |
| INTERACTION_CREATE | notice | discord_interaction | 交互（按钮、命令等） |

> 4.4.3 起，MESSAGE_UPDATE / MESSAGE_DELETE、REACTION_ADD / REMOVE 等非创建类事件的
> `id` 均改为 `"事件名:原始id"`，避免与 MESSAGE_CREATE 事件 id 冲突而被框架去重。

### 特殊字段示例

```python
# 频道文本消息
{
  "type": "message",
  "detail_type": "channel",
  "user_id": "发送者ID",
  "user_nickname": "用户名",
  "group_id": "频道ID",
  "message_id": "消息ID",
  "self": {
    "platform": "discord",
    "user_id": "BotID",
    "account_id": "default"
  },
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_guild_id": "服务器ID",
  "discord_channel_id": "频道ID",
  "message": [
    {"type": "text", "data": {"text": "Hello"}}
  ],
  "alt_message": "Hello"
}

# 私信消息
{
  "type": "message",
  "detail_type": "private",
  "user_id": "发送者ID",
  "user_nickname": "用户名",
  "message_id": "消息ID",
  "discord_raw": {...},
  "discord_raw_type": "MESSAGE_CREATE",
  "discord_channel_id": "DM频道ID",
  "message": [
    {"type": "text", "data": {"text": "私信内容"}}
  ],
  "alt_message": "私信内容"
}

# 带 Embed 的消息
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "discord_embed", "data": {"embed": {...}}}
  ],
  "alt_message": "[嵌入消息]"
}

# 带附件的消息
{
  "type": "message",
  "detail_type": "channel",
  "message": [
    {"type": "text", "data": {"text": "看这张图"}},
    {"type": "image", "data": {"file": "图片URL", "url": "图片URL", "file_name": "image.png"}}
  ],
  "alt_message": "看这张图[图片]"
}
```

### 消息段类型

Discord 消息内容根据 `content`、`attachments`、`embeds` 字段自动转换为对应消息段：

| 来源 | 转换类型 | 说明 |
|---|---|---|
| content 文本 | `text` | 纯文本内容 |
| content `<@id>` | `mention` | 用户提及 |
| content `<@&id>` | `discord_role_mention` | 角色提及 |
| content `<#id>` | `discord_channel_mention` | 频道提及 |
| attachments (image/*) | `image` | 图片附件 |
| attachments (video/*) | `video` | 视频附件 |
| attachments (audio/*) | `audio` | 音频附件 |
| attachments (其他) | `file` | 文件附件 |
| embeds | `discord_embed` | 嵌入消息 |
| sticker_items | `discord_sticker` | 贴纸 |

### discord_embed 消息段

```json
{
  "type": "discord_embed",
  "data": {
    "embed": {
      "title": "标题",
      "description": "描述",
      "color": 12345,
      "fields": [...],
      "image": {"url": "..."},
      "thumbnail": {"url": "..."},
      "footer": {"text": "..."}
    }
  }
}
```

## Gateway 连接

### 连接流程

1. 调用 `GET /gateway/bot` 获取 WebSocket 网关 URL
2. 连接到 `wss://gateway.discord.gg/?v=10&encoding=json`
3. 收到 opcode 10 HELLO：包含 `heartbeat_interval`
4. 发送 opcode 2 IDENTIFY：携带 token、intents、properties
5. 开始心跳循环：按 `heartbeat_interval` 定时发送 opcode 1 Heartbeat
6. 收到 opcode 0 Dispatch：事件分发（`t`=事件名, `s`=序号, `d`=数据）
7. 收到 opcode 11 Heartbeat ACK：心跳确认

### Opcode 说明

| Opcode | 名称 | 方向 | 说明 |
|--------|------|------|------|
| 0 | Dispatch | 接收 | 事件分发（含 `t`、`s`、`d` 字段） |
| 1 | Heartbeat | 发送/接收 | 心跳（携带最后 seq） |
| 2 | Identify | 发送 | 身份认证 |
| 6 | Resume | 发送 | 恢复会话 |
| 7 | Reconnect | 接收 | 服务器要求重连 |
| 9 | Invalid Session | 接收 | 无效会话 |
| 10 | Hello | 接收 | 连接握手（含 heartbeat_interval） |
| 11 | Heartbeat ACK | 接收 | 心跳确认 |

### 断线重连与 RESUME

- 连接断开后，适配器自动重试连接
- 如果之前有 `session_id`，优先尝试 RESUME（opcode 6）恢复会话
- RESUME 携带 `token`、`session_id`、最后 `seq`，恢复后补发遗漏事件
- 收到 opcode 7（Reconnect）时，保持会话状态并重连
- 收到 opcode 9（Invalid Session）且 `d=false` 时，清除会话并重新 IDENTIFY

### 心跳机制

- 收到 HELLO 后，等待 `heartbeat_interval * random()` 毫秒发送首次心跳
- 此后每隔 `heartbeat_interval` 毫秒发送一次心跳
- 心跳携带最后的 `seq` 值（opcode 1，`d: seq`）
- 若发送心跳后 `heartbeat_interval` 内未收到 ACK（opcode 11），视为连接异常并重连

## 使用示例

### 处理频道消息

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

discord = sdk.adapter.get("discord")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "discord":
        return

    text = event.get_text()
    channel_id = event.get("group_id")

    if text == "hello":
        await discord.Send.To("group", channel_id).Text("Hello!")
```

### 处理私信

```python
@message.on_message()
async def handle_private_msg(event):
    if event.get("platform") != "discord":
        return
    if not event.is_dm():
        return

    text = event.get_text()
    user_id = event.get("user_id")

    await discord.Send.To("user", user_id).Text(f"你说了: {text}")
```

### 发送 Embed 消息

```python
embed = {
    "title": "服务器公告",
    "description": "欢迎使用 ErisPulse Discord 适配器",
    "color": 3447003,
    "fields": [
        {"name": "版本", "value": "4.4.3", "inline": True},
        {"name": "框架", "value": "ErisPulse", "inline": True},
    ],
    "footer": {"text": "Powered by ErisPulse"},
    "timestamp": "2025-01-01T00:00:00.000Z",
}
await discord.Send.To("group", channel_id).Embed(embed)
```

### 使用 Discord 特有方法

```python
@message.on_message()
async def handle(event):
    if event.get("platform") != "discord":
        return

    channel_id = event.get_channel_id()
    guild_id = event.get_guild_id()
    is_dm = event.is_dm()
    embeds = event.get_embeds()
    attachments = event.get_attachments()

    if embeds:
        await discord.Send.To("group", channel_id).Text(
            f"收到 {len(embeds)} 个 Embed"
        )
```

### 处理交互事件

4.4.3 起 INTERACTION_CREATE 按 `notice` / `discord_interaction` 分发：

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_interaction(event):
    if event.get("platform") != "discord":
        return
    if event.get("detail_type") != "discord_interaction":
        return

    interaction = event.get_interaction_data()  # 等价于 event["discord_interaction"]
    if interaction.get("type") == 3:  # MESSAGE_COMPONENT
        await event.reply("按钮已点击！")
```



### Kook 适配

# Kook平台特性文档

KookAdapter 是基于Kook（开黑啦）Bot WebSocket 协议构建的适配器，整合了Kook所有功能模块，提供统一的事件处理和消息操作接口。

---

## 文档信息

- 对应模块版本: 4.3.2
- 维护者: ShanFish
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：Kook（原开黑啦）是一款支持文字、语音、视频通信的社区平台，提供完整的 Bot 开发接口
- 适配器名称：KookAdapter
- 多账户支持：支持同时配置多个 Kook 机器人
- 连接方式：WebSocket 长连接（通过Kook网关）
- 认证方式：基于 Bot Token 进行身份认证
- 链式修饰支持：支持 `.Reply()`、`.At()`、`.AtAll()` 等链式修饰方法
- OneBot12兼容：支持发送 OneBot12 格式消息

## 配置说明

KookAdapter 支持多账户配置，每个账户对应一个独立的 Kook 机器人。

```toml
# config.toml
# 账户1
[KookAdapter.accounts.default]
token = "YOUR_BOT_TOKEN"     # Kook Bot Token（必填，格式: Bot xxx/xxx）
bot_id = ""                   # Bot 用户ID（可选，不填则从 token 中解析）
compress = true               # 是否启用 WebSocket 压缩（可选，默认为 true）
enabled = true                # 是否启用（可选，默认为true）

# 账户2
[KookAdapter.accounts.bot2]
token = "ANOTHER_BOT_TOKEN"
bot_id = ""
enabled = true
```

> 兼容旧配置：若检测到旧的单账户 `[KookAdapter]` 配置（含 token），会自动迁移为 `accounts.default`。

**配置项说明（每个账户）：**
- `token`：Kook Bot 的 Token（必填），从 [Kook开发者中心](https://developer.kookapp.cn) 获取，格式为 `Bot xxx/xxx`
- `bot_id`：Bot 的用户ID（可选），如果不填写，适配器会尝试从 token 中自动解析。建议手动填写以确保准确性
- `compress`：是否启用 WebSocket 数据压缩（可选，默认为 `true`），启用后使用 zlib 解压数据
- `enabled`：是否启用该账户（可选，默认为true）

**API环境：**
- Kook API 基础地址：`https://www.kookapp.cn/api/v3`
- WebSocket 网关通过 API 动态获取：`POST /gateway/index`

## 标准化对齐（4.3.2）

### 事件与账户

- **事件 `self.account_id` 注入**：所有事件携带产生它的账户名，多账户下 `event.reply()` 自动按该账户受理发送

### Api 签名对齐

| 动作 | 签名 | 说明 |
|------|------|------|
| get_channel_info | `(guild_id, channel_id)` | 新签名 guild_id 首参；仅传一个位置参数时兼容旧签名（视为 channel_id） |
| get_channel_member_list | `(guild_id, channel_id)` | 同上兼容规则 |
| get_guild_info / get_guild_list | - | data 使用 `guild_id` / `guild_name` 等字段（旧 `group_*` 字段保留，避免破坏已有调用方） |

### 错误码规范

错误码已按 SDK 标准化，Kook 平台原始错误码（401xx/4xxxx 等）不再直接作为 retcode：

| retcode | 说明 |
|---------|------|
| 0 | 成功（成功响应 `message` 为空串） |
| 33001 | 网络错误（请求异常、账户 API 实例未初始化等） |
| 34100 | 平台错误（Kook 返回非 0 code；原始响应保留在 `kook_raw`，原始 code 另存 `kook_code` 字段） |
| 10002 | 不支持的动作（`get_guild_member_info` / `get_guild_member_list` / `set_guild_name` / `leave_guild` / `leave_channel` 显式返回；未知 API endpoint 不再抛异常，统一返回 10002） |

## v5 范式更新（4.1.0）

本适配器已完成 v5 范式对齐（增量升级，API 兼容）：

- **BaseConverter 继承**：转换器公共字段由框架 `build_base_event` 构建
- **Api DSL**：标准Api动作映射（见下）
- **标准 keyboard 段**：`{"type": "keyboard", "data": {"rows": [[{"label", "type": "callback|link", "data"}]]}}` 文本+键盘自动组合为 Kook 卡片消息（section + action-group）；.Keyboard(rows) 修饰器接受通用结构
- **spawn_background 任务归属**：连接任务改用 runtime.spawn_background
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志

### 标准Api动作

```python
from ErisPulse import sdk
kook = sdk.adapter.get("kook")

result = await kook.Api.get_self_info()              # GET /users/@me
result = await kook.Api.get_user_info(user_id)       # POST /user/view
result = await kook.Api.get_guild_info(guild_id)     # POST /guild/view（data 用 guild_id / guild_name）
result = await kook.Api.get_guild_list()             # POST /guild/list
result = await kook.Api.get_channel_info(guild_id, channel_id)  # POST /channel/view（新签名 guild_id 首参）
result = await kook.Api.get_channel_list(guild_id)   # POST /channel/list
await kook.Api.delete_message(msg_id)                # POST /message/delete
result = await kook.Api.Using("main").get_self_info()
```

### 按钮（keyboard）

```python
rows = [[{"label": "选项A", "type": "callback", "data": "vote:A"},
         {"label": "官网",  "type": "link",     "data": "https://example.com"}]]
await kook.Send.To("channel", channel_id).Keyboard(rows).Text("请选择")
# 文本与按钮自动组合为 Kook 卡片消息（section + action-group）

# 按钮点击回调（标准字段）
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_button(event):
    if event.get("platform") == "kook" and event.get("button_data"):
        data = event["button_data"]
```

---
## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
```python
from ErisPulse.Core import adapter
kook = adapter.get("kook")

await kook.Send.To("group", channel_id).Text("Hello World!")
```

支持的发送类型包括：
- `.Text(text: str)`：发送纯文本消息。
- `.Image(file: bytes | str)`：发送图片消息，支持文件路径、URL、二进制数据。
- `.Video(file: bytes | str)`：发送视频消息，支持文件路径、URL、二进制数据。
- `.File(file: bytes | str, filename: str = None)`：发送文件消息，支持文件路径、URL、二进制数据。
- `.Voice(file: bytes | str)`：发送语音消息，支持文件路径、URL、二进制数据。
- `.Markdown(text: str)`：发送KMarkdown格式消息。
- `.Card(card_data: dict)`：发送卡片消息（CardMessage）。
- `.MergeForward(nodes, title="合并聊天记录")`：发送合并转发消息（渲染为卡片：标题 header + 每条消息一个 section，KMD 转义，≤40 节点）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息。

### 链式修饰方法（可组合使用）

链式修饰方法返回 `self`，支持链式调用，必须在最终发送方法前调用：

- `.Reply(message_id: str)`：回复（引用）指定消息。
- `.At(user_id: str)`：@指定用户，可多次调用以@多个用户。
- `.AtAll()`：@所有人。

### 链式调用示例

```python
# 基础发送
await kook.Send.To("group", channel_id).Text("Hello")

# 回复消息
await kook.Send.To("group", channel_id).Reply(msg_id).Text("回复消息")

# @用户
await kook.Send.To("group", channel_id).At("user_id").Text("你好")

# @多个用户
await kook.Send.To("group", channel_id).At("user1").At("user2").Text("多用户@")

# @全体
await kook.Send.To("group", channel_id).AtAll().Text("公告")

# 组合使用
await kook.Send.To("group", channel_id).Reply(msg_id).At("user_id").Text("复合消息")
```

### OneBot12消息支持

适配器支持发送 OneBot12 格式的消息，便于跨平台消息兼容：

```python
# 发送 OneBot12 格式消息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await kook.Send.To("group", channel_id).Raw_ob12(ob12_msg)

# 配合链式修饰
ob12_msg = [{"type": "text", "data": {"text": "回复消息"}}]
await kook.Send.To("group", channel_id).Reply(msg_id).Raw_ob12(ob12_msg)

# 在 Raw_ob12 中使用 mention 和 reply 消息段
ob12_msg = [
    {"type": "text", "data": {"text": "Hello "}},
    {"type": "mention", "data": {"user_id": "user_id"}},
    {"type": "reply", "data": {"message_id": "msg_id"}}
]
await kook.Send.To("group", channel_id).Raw_ob12(ob12_msg)
```

### 额外操作方法

除发送消息外，Kook适配器还支持以下操作：

```python
# 编辑消息（仅支持 KMarkdown type=9 和 CardMessage type=10）
await kook.Send.To("group", channel_id).Edit(msg_id, "**更新后的内容**")

# 撤回消息
await kook.Send.To("group", channel_id).Recall(msg_id)

# 上传文件（获取文件URL）
result = await kook.Send.Upload("C:/path/to/file.jpg")
file_url = result["data"]["url"]
```

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",           // 执行状态: "ok" 或 "failed"
    "retcode": 0,             // 返回码（0 为成功，平台错误统一 34100）
    "data": {...},            // 响应数据
    "message_id": "xxx",      // 消息ID
    "message": "",            // 错误信息（成功响应为空串）
    "kook_raw": {...},        // 原始响应数据
    "kook_code": 0            // Kook 原始 code（错误时保留）
}
```

### 错误码说明

| retcode | 说明 |
|---------|------|
| 0 | 成功 |
| 33001 | 网络错误（请求异常、账户 API 实例未初始化等） |
| 34100 | 平台错误（Kook 返回非 0 code，原始响应保留在 `kook_raw`，原始 code 另存 `kook_code`） |
| 10002 | 不支持的动作（见「标准化对齐（4.3.2）」错误码规范） |

## 特有事件类型

需要 `platform=="kook"` 检测再使用本平台特性

### 核心差异点

1. **频道系统**：Kook 使用服务器（Guild）和频道（Channel）两层结构，频道是消息的基本发送目标
2. **消息类型**：Kook 支持文本(1)、图片(2)、视频(3)、文件(4)、语音(8)、KMarkdown(9)、卡片消息(10)等多种消息类型
3. **私信系统**：Kook 区分频道消息和私信消息，使用不同的 API 端点
4. **消息序号**：Kook WebSocket 使用 `sn` 序号保证消息有序性，支持消息暂存和乱序重排
5. **消息编辑与撤回**：支持编辑已发送的消息（仅 KMarkdown 和 CardMessage）和撤回消息

### 扩展字段

- 所有特有字段均以 `kook_` 前缀标识
- 保留原始数据在 `kook_raw` 字段
- `kook_raw_type` 标识原始Kook消息类型编号（如 `1` 为文本、`255` 为通知事件）
- 事件 `self.account_id` 为产生事件的账户名（多账户下 `event.reply()` 自动按该账户受理）

### 特殊字段示例

```python
# 频道文本消息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "用户ID",
  "group_id": "频道ID",
  "channel_id": "频道ID",
  "message_id": "消息ID",
  "self": {
    "platform": "kook",
    "user_id": "BotID",
    "account_id": "default"
  },
  "kook_raw": {...},
  "kook_raw_type": "1",
  "message": [
    {"type": "text", "data": {"text": "Hello"}}
  ],
  "alt_message": "Hello"
}

# 带图片的消息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "用户ID",
  "group_id": "频道ID",
  "channel_id": "频道ID",
  "message_id": "消息ID",
  "kook_raw": {...},
  "kook_raw_type": "2",
  "message": [
    {"type": "image", "data": {"file": "图片URL", "url": "图片URL"}}
  ],
  "alt_message": "图片内容"
}

# KMarkdown消息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "用户ID",
  "group_id": "频道ID",
  "message_id": "消息ID",
  "kook_raw": {...},
  "kook_raw_type": "9",
  "message": [
    {"type": "text", "data": {"text": "解析后的纯文本"}}
  ]
}

# 卡片消息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "用户ID",
  "group_id": "频道ID",
  "message_id": "消息ID",
  "kook_raw": {...},
  "kook_raw_type": "10",
  "message": [
    {"type": "json", "data": {"data": "卡片JSON内容"}}
  ]
}

# 私聊消息
{
  "type": "message",
  "detail_type": "private",
  "user_id": "用户ID",
  "message_id": "消息ID",
  "kook_raw": {...},
  "kook_raw_type": "1",
  "message": [
    {"type": "text", "data": {"text": "私聊内容"}}
  ]
}
```

### 消息段类型

Kook 的消息类型根据 `type` 字段自动转换为对应消息段：

| Kook type | 转换类型 | 说明 |
|---|---|---|
| 1 | `text` | 文本消息 |
| 2 | `image` | 图片消息 |
| 3 | `video` | 视频消息 |
| 4 | `file` | 文件消息 |
| 8 | `record` | 语音消息 |
| 9 | `text` | KMarkdown消息（提取纯文本内容） |
| 10 | `json` | 卡片消息（原始JSON） |

消息段结构示例：
```json
{
  "type": "image",
  "data": {
    "file": "图片URL",
    "url": "图片URL"
  }
}
```

### Mention消息段

当消息中包含@信息时，会在消息段前插入 `mention` 消息段：

```json
{
  "type": "mention",
  "data": {
    "user_id": "被@用户ID"
  }
}
```

### mention_all消息段

当消息为@全体时，会插入 `mention_all` 消息段：

```json
{
  "type": "mention_all",
  "data": {}
}
```

## WebSocket连接

### 连接流程

1. 使用 Bot Token 调用 `POST /gateway/index` 获取 WebSocket 网关地址
2. 连接到 WebSocket 网关
3. 收到 HELLO（s=1）信令，验证连接状态
4. 开始心跳循环（PING，s=2，每30秒一次）
5. 接收消息事件（s=0），使用 sn 序号保证有序性
6. 收到心跳响应 PONG（s=3）

### 信令类型

| 信令 | s值 | 说明 |
|------|-----|------|
| HELLO | 1 | 服务器欢迎信令，连接成功后收到 |
| PING | 2 | 客户端心跳，每30秒发送一次，携带当前 sn |
| PONG | 3 | 心跳响应 |
| RESUME | 4 | 恢复连接信令，携带 sn 恢复会话 |
| RECONNECT | 5 | 服务器要求重连，需要重新获取网关 |
| RESUME_ACK | 6 | RESUME 成功响应 |

### 断线重连

- 连接异常断开后，适配器自动重试连接
- 如果之前有 `sn > 0`，会首先尝试 RESUME（s=4）恢复连接
- RESUME 失败后，重置 sn 和消息队列，重新进行全新连接（HELLO 流程）
- 收到 RECONNECT（s=5）信令时，清空状态并重新连接

### 消息序号机制

Kook WebSocket 使用 `sn`（递增序号）保证消息有序性：

- 每收到一条消息事件（s=0），sn 递增
- 如果收到的消息 sn 不连续，进入暂存模式
- 暂存区中的消息按 sn 排序，等待缺失消息到达后按序处理
- 暂存区清空后自动退出暂存模式

## 使用示例

### 处理频道消息

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

kook = sdk.adapter.get("kook")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "kook":
        return
    if event.get("detail_type") != "group":
        return

    text = event.get_text()
    channel_id = event.get("group_id")

    if text == "hello":
        await kook.Send.To("group", channel_id).Text("Hello!")
```

### 处理私聊消息

```python
@message.on_message()
async def handle_private_msg(event):
    if event.get("platform") != "kook":
        return
    if event.get("detail_type") != "private":
        return

    text = event.get_text()
    user_id = event.get("user_id")

    await kook.Send.To("user", user_id).Text(f"你说了: {text}")
```

### 处理通知事件（表情回应等）

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_notice(event):
    if event.get("platform") != "kook":
        return

    sub_type = event.get("sub_type")

    if sub_type == "added_reaction":
        emoji = event.get("emoji", {})
        user_id = event.get("user_id")
        msg_id = event.get("message_id")
        print(f"用户 {user_id} 对消息 {msg_id} 添加了表情回应")

    elif sub_type == "deleted_reaction":
        emoji = event.get("emoji", {})
        user_id = event.get("user_id")
        msg_id = event.get("message_id")
        print(f"用户 {user_id} 移除了消息 {msg_id} 的表情回应")
```

### 发送媒体消息

```python
# 发送图片（URL）
await kook.Send.To("group", channel_id).Image("https://example.com/image.png")

# 发送图片（二进制）
with open("image.png", "rb") as f:
    image_bytes = f.read()
await kook.Send.To("group", channel_id).Image(image_bytes)

# 发送视频
await kook.Send.To("group", channel_id).Video("https://example.com/video.mp4")

# 发送文件
await kook.Send.To("group", channel_id).File("https://example.com/file.pdf", filename="document.pdf")

# 发送语音
await kook.Send.To("group", channel_id).Voice("https://example.com/voice.mp3")
```

### 发送KMarkdown和卡片消息

```python
# KMarkdown
await kook.Send.To("group", channel_id).Markdown("**粗体** *斜体* [链接](https://example.com)")

# 卡片消息
card = {
    "type": "card",
    "theme": "primary",
    "size": "lg",
    "modules": [
        {"type": "header", "text": {"type": "plain-text", "content": "标题"}},
        {"type": "section", "text": {"type": "kmarkdown", "content": "内容"}}
    ]
}
await kook.Send.To("group", channel_id).Card(card)
```

### 消息编辑与撤回

```python
# 发送消息
result = await kook.Send.To("group", channel_id).Markdown("**原始内容**")
msg_id = result["data"]["msg_id"]

# 编辑消息（仅支持 KMarkdown 和 CardMessage）
await kook.Send.To("group", channel_id).Edit(msg_id, "**更新后的内容**")

# 撤回消息
await kook.Send.To("group", channel_id).Recall(msg_id)
```

### 处理私信消息的编辑和删除通知

```python
@notice.on_notice()
async def handle_private_notice(event):
    if event.get("platform") != "kook":
        return

    sub_type = event.get("sub_type")

    if sub_type == "updated_private_message":
        msg_id = event.get("message_id")
        content = event.get("content")
        print(f"私信消息已更新: {msg_id}, 新内容: {content}")

    elif sub_type == "deleted_private_message":
        msg_id = event.get("message_id")
        print(f"私信消息已删除: {msg_id}")
```



### Matrix 适配

# Matrix平台特性文档

MatrixAdapter 是基于 [Matrix协议](https://spec.matrix.org/) 构建的适配器，整合了Matrix协议的所有核心功能模块，提供统一的事件处理和消息操作接口。

---

## 文档信息

- 对应模块版本: 4.6.1
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：Matrix是一个开放的去中心化通信协议，支持私聊、群组等多种场景
- 适配器名称：MatrixAdapter
- 多账户支持：支持同时配置多个 Matrix 账户
- 连接方式：Long Polling（通过 Matrix Sync API `/sync`）
- 认证方式：基于 access_token 或 user_id + password 登录获取 token
- 链式修饰支持：支持 `.Reply()`、`.At()`、`.AtAll()` 等链式修饰方法
- OneBot12兼容：支持发送 OneBot12 格式消息

## 配置说明

MatrixAdapter 支持多账户配置，每个账户独立配置 homeserver 和认证信息。

```toml
# config.toml
# 账户1
[Matrix_Adapter.accounts.default]
homeserver = "https://matrix.org"          # Matrix服务器地址（必填）
access_token = "YOUR_ACCESS_TOKEN"          # 访问令牌（与 user_id+password 二选一）
user_id = ""                                # Matrix用户ID（如 @bot:matrix.org）
password = ""                               # Matrix用户密码
auto_accept_invites = true                  # 是否自动接受房间邀请（可选，默认为true）
enabled = true                              # 是否启用（可选，默认为true）

# 账户2
[Matrix_Adapter.accounts.bot2]
homeserver = "https://matrix.example.com"
access_token = "ANOTHER_TOKEN"
enabled = true
```

> 兼容旧配置：若检测到旧的单账户 `[Matrix_Adapter]` 配置（含 access_token），会自动迁移为 `accounts.default`。

**配置项说明（每个账户）：**
- `homeserver`：Matrix服务器地址（必填），默认为 `https://matrix.org`
- `access_token`：访问令牌，可从Matrix客户端获取。如果已有 token，直接填写即可
- `user_id`：Matrix用户ID（如 `@bot:matrix.org`），与 `password` 配合使用进行登录
- `password`：Matrix用户密码，用于自动登录获取 access_token
- `auto_accept_invites`：是否自动接受房间邀请，默认为 `true`
- `enabled`：是否启用该账户（可选，默认为true）
- `encryption_enabled`：是否启用端到端加密，默认为 `false`
- `trust_all_devices`：是否自动信任未验证设备（E2EE），默认为 `true`
- `device_id`：设备 ID（E2EE，通常自动获取，无需填写）
- `store_path`：加密会话存储目录（E2EE），默认为 `data/matrix/<账户名>`

**认证方式：**
- 方式一（推荐）：直接提供 `access_token`
- 方式二：提供 `user_id` 和 `password`，适配器会自动调用登录接口获取 token

## v5 范式更新（4.2.0）

- **BaseConverter 继承**：转换器公共字段由框架 build_base_event 构建
- **Api DSL**：get_self_info/get_user_info/get_group_info/get_group_list/get_group_member_list/leave_group/delete_message(redact) + 元动作
- **消息事件补充 message_id**（event_id）；消息登记表支撑 delete_message
- **spawn_background 任务归属**：同步/心跳任务改用 runtime.spawn_background
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志
- Matrix 无原生按钮能力，标准 keyboard 段优雅忽略（不报错）

## 端到端加密（4.3.0）

4.3.0 起适配器原生支持加密房间的端到端加密（基于 matrix-nio[e2e] / vodozemac）：

```toml
[Matrix_Adapter.accounts.default]
user_id = "@bot:matrix.org"
password = "YOUR_PASSWORD"
encryption_enabled = true       # 启用（默认 false，存量部署不受影响）
trust_all_devices = true        # 自动信任未验证设备（默认；false 为严格模式）
```

- 加密房间消息收发自动解密/加密，媒体端到端加密（`m.file.encrypted`）
- `device_id` 自动解析与持久化；会话存储于 `store_path`（默认 `data/matrix/<账户名>`，**请勿删除**，否则历史消息无法解密）
- 事件 Mixin 新增 `event.is_encrypted()`；媒体段携带 `matrix_encrypted_file`（JWK），可用 `MatrixAdapter.decrypt_media()` 解密
- 不支持交叉签名与服务器端密钥备份；需要 Python >= 3.10
- 未启用或未安装 matrix-nio 时自动降级为明文模式

详细说明见下文[端到端加密（E2EE）](#端到端加密e2ee)章节与[适配器 README](https://github.com/ErisPulse/ErisPulse-MatrixAdapter)。

## 标准化对齐

本节说明适配器与 ErisPulse 标准化规范对齐的行为。规范详情参见 SDK 文档《API 响应规范》（`docs/zh-CN/standards/api-response.md`）与《发送方法规范》（`docs/zh-CN/standards/send-method-spec.md`）。

### 多账户受理（4.6.1 起）

- 所有事件注入 `self.account_id`（来源账户名）；access_token 登录账户在 `user_id` 为空时也能正确完成多账户受理与事件回路由

### 错误码规范化（4.6.x）

- **媒体上传/下载失败与请求超时统一 33001**（网络错误）
- **平台 API 失败统一 34100**（平台错误），Matrix errcode 保留在 `message` 与 `matrix_raw` 字段
- **撤回上下文缺失 10003**：`delete_message` 未找到消息归属上下文时返回参数错误

| retcode | 说明 |
|---------|------|
| 0 | 成功 |
| 10002 | 不支持的动作（如 get_friend_list，Matrix 无好友概念） |
| 10003 | 发送目标无效（无法解析为 Matrix 房间）、撤回上下文缺失 |
| 33001 | 网络错误（媒体上传/下载失败、请求超时） |
| 34100 | 平台 API 失败（Matrix errcode 保留在 message 与 matrix_raw） |

### Send 规范

- Send 全方法读取 `send_context`：事件链内自动使用当前事件来源账户，显式 `Using()` 指定的账户优先
- HTML 方法：`.Html(html, fallback)` 发送富文本消息；`HTML` 为规范拼写别名（`Html` 保留兼容既有模块）
- `get_group_list` 返回每项补齐 `group_name` 字段（与 `get_group_info` 一致）

### 标准Api动作示例

```python
from ErisPulse import sdk
matrix = sdk.adapter.get("matrix")
result = await matrix.Api.get_self_info()            # /account/whoami
result = await matrix.Api.get_group_info(room_id)    # m.room.name
result = await matrix.Api.get_group_list()           # /joined_rooms（每项含 group_name）
await matrix.Api.delete_message(event_id)            # redact（登记表补全 room_id）
```

---

### 已对接平台能力

- **事件**：消息（m.room.message：文本/图片/文件/音视频/回复/编辑）、成员增减（m.room.member）、房间名称变更等状态事件
- **会话**：私聊（DM 房间自动发现）/ 群组（房间）；发送支持 Text/Image/File/Voice/Video/Markdown/Raw_ob12
- **API**：whoami/profile/joined_rooms/房间状态/成员列表/leave/redact（见上方 Api DSL）

---

## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
```python
from ErisPulse.Core import adapter
matrix = adapter.get("matrix")

await matrix.Send.To("group", room_id).Text("Hello World!")
```

支持的发送类型包括：
- `.Text(text: str)`：发送纯文本消息。
- `.Image(file: bytes | str)`：发送图片消息，支持文件路径、URL、MXC URI、二进制数据。
- `.Voice(file: bytes | str)`：发送语音消息，支持文件路径、URL、MXC URI、二进制数据。
- `.Video(file: bytes | str)`：发送视频消息，支持文件路径、URL、MXC URI、二进制数据。
- `.File(file: bytes | str, filename: str = "")`：发送文件消息，支持文件路径、URL、MXC URI、二进制数据。
- `.Notice(text: str)`：发送通知消息（Matrix的 m.notice 类型）。
- `.Html(html: str, fallback: str = "")`：发送HTML格式消息，支持富文本内容（`HTML` 为规范拼写别名）。
- `.MergeForward(nodes, title="合并聊天记录")`：发送合并转发消息（formatted_body blockquote 引用块形态；白名单会剥离 details/内联样式）。
- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息。

### 链式修饰方法（可组合使用）

链式修饰方法返回 `self`，支持链式调用，必须在最终发送方法前调用：

- `.Reply(message_id: str)`：回复指定消息（通过 Matrix `m.in_reply_to` 关系）。
- `.At(user_id: str)`：@指定用户（通过 Matrix `m.mentions` 字段实现）。
- `.AtAll()`：@房间内所有人（通过 Matrix `@room` 提及实现）。

### 链式调用示例

```python
# 基础发送（"user" 目标支持用户 ID（@user:server，自动反查 DM 房间）或房间 ID（!room:server））
await matrix.Send.To("user", "@alice:matrix.org").Text("Hello")

# 回复消息
await matrix.Send.To("group", room_id).Reply("$event_id").Text("回复消息")

# @用户
await matrix.Send.To("group", room_id).At("@user:matrix.org").Text("你好")

# @所有人
await matrix.Send.To("group", room_id).AtAll().Text("公告通知")

# 组合使用：回复 + @
await matrix.Send.To("group", room_id).Reply("$event_id").At("@user:matrix.org").Text("复合消息")

# 发送HTML消息
await matrix.Send.To("group", room_id).Html("<h1>标题</h1><p>内容</p>", fallback="标题\n内容")

# 发送通知消息
await matrix.Send.To("group", room_id).Notice("系统通知")
```

### OneBot12消息支持

适配器支持发送 OneBot12 格式的消息，便于跨平台消息兼容：

```python
# 发送 OneBot12 格式消息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await matrix.Send.To("user", dm_room_id).Raw_ob12(ob12_msg)

# 配合链式修饰
ob12_msg = [{"type": "text", "data": {"text": "回复消息"}}]
await matrix.Send.To("group", room_id).Reply("$event_id").Raw_ob12(ob12_msg)

# 复杂消息
ob12_msg = [
    {"type": "text", "data": {"text": "看这张图片："}},
    {"type": "image", "data": {"file": "https://example.com/image.png"}},
    {"type": "text", "data": {"text": "不错吧？"}}
]
await matrix.Send.To("group", room_id).Raw_ob12(ob12_msg)

# 位置消息（标准 location 段 → Matrix m.location；与文本共存时拆分为独立事件）
ob12_msg = [
    {"type": "text", "data": {"text": "我在这里"}},
    {"type": "location", "data": {"latitude": 39.9, "longitude": 116.4, "title": "北京市"}}
]
await matrix.Send.To("group", room_id).Raw_ob12(ob12_msg)
```

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",           // 执行状态: "ok" 或 "failed"
    "retcode": 0,             // 返回码
    "data": {...},            // 响应数据
    "message_id": "$event_id", // Matrix事件ID
    "message": "",            // 错误信息
    "matrix_raw": {...}       // 原始响应数据
}
```

错误码规范见上文[标准化对齐](#标准化对齐)章节。

## 特有事件类型

需要 `platform=="matrix"` 检测再使用本平台特性

### 核心差异点

1. **去中心化架构**：Matrix 是一个去中心化的通信协议，用户ID格式为 `@user:server.domain`，房间ID格式为 `!room_id:server.domain`
2. **房间概念**：Matrix 不区分群聊和私聊，所有会话都是"房间"。适配器通过 DM（Direct Message）账户数据自动识别私聊房间
3. **Long Polling 同步**：使用 `/sync` API 进行长轮询获取新事件，而非 WebSocket
4. **MXC URI**：媒体文件通过 `mxc://server.domain/media_id` 格式引用
5. **HTML 富文本**：支持通过 `formatted_body` 发送 HTML 格式消息
6. **表情回应**：支持消息级别的表情回应（Reaction），区别于传统的回复消息
7. **消息编辑**：支持通过 `m.replace` 关系编辑已发送的消息
8. **消息撤回**：支持通过 `m.room.redaction` 撤回/删除消息

### 扩展字段

- 所有特有字段均以 `matrix_` 前缀标识
- 保留原始数据在 `matrix_raw` 字段
- `matrix_raw_type` 标识原始Matrix事件类型（如 `m.room.message`、`m.room.member`）

### 特殊字段示例

```python
# 群组消息
{
  "type": "message",
  "detail_type": "group",
  "user_id": "@user:matrix.org",
  "group_id": "!room_id:matrix.org",
  "matrix_room_id": "!room_id:matrix.org"
}

# 私聊消息
{
  "type": "message",
  "detail_type": "private",
  "user_id": "@user:matrix.org",
  "matrix_room_id": "!dm_room_id:matrix.org"
}

# 表情回应
{
  "type": "notice",
  "detail_type": "matrix_reaction",
  "matrix_reaction_event_id": "$reacted_msg_id",
  "matrix_reaction_key": "👍"
}

# 消息撤回
{
  "type": "notice",
  "detail_type": "matrix_redaction",
  "matrix_redacted_event_id": "$deleted_msg_id"
}

# 消息编辑
{
  "type": "message",
  "detail_type": "group",
  "matrix_edit": true,
  "matrix_original_event_id": "$original_event_id"
}

# 线程消息
{
  "type": "message",
  "detail_type": "group",
  "thread_id": "$thread_root_id"
}
```

### 消息段类型

Matrix消息根据 `msgtype` 自动转换为对应的消息段：

| msgtype | 转换类型 | 说明 |
|---|---|---|
| m.text | `text` | 文本消息 |
| m.notice | `text` | 通知消息 |
| m.emote | `text` | 动作消息 |
| m.image | `image` | 图片消息 |
| m.audio | `audio` | 音频消息（标准消息段名为 `audio`；`voice` 是发送方法名，不是段名） |
| m.video | `video` | 视频消息 |
| m.file | `file` | 文件消息 |
| m.location | `location` | 位置消息（latitude/longitude 由 geo URI 解析） |

> 提及（mention）：消息 content 中的 `m.mentions`（Matrix v1.11+ 规范）会转换为标准 `mention` 段——
> `m.mentions.user_ids` → `mention(user_id=...)`，`m.mentions.room` → `mention(user_id="all")`。

消息段结构示例：

```json
// 文本消息（带HTML）
{
  "type": "text",
  "data": {
    "text": "纯文本内容",
    "html": "<b>HTML内容</b>"
  }
}

// 图片消息
{
  "type": "image",
  "data": {
    "url": "mxc://matrix.org/abc123",
    "filename": "photo.png",
    "matrix_mxc": "mxc://matrix.org/abc123",
    "info": {
      "mimetype": "image/png",
      "w": 800,
      "h": 600,
      "size": 123456
    }
  }
}

// 位置消息（latitude/longitude 从 geo URI 解析）
{
  "type": "location",
  "data": {
    "latitude": 39.9,
    "longitude": 116.4,
    "matrix_geo_uri": "geo:39.9,116.4",
    "text": "北京市"
  }
}
```

### Event Mixin 方法

MatrixAdapter 注册了以下事件混入方法，可在事件处理中直接调用：

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `get_room_id()` | `str` | 获取房间ID |
| `get_matrix_event_type()` | `str` | 获取原始Matrix事件类型 |
| `get_matrix_sender()` | `str` | 获取原始发送者ID |
| `get_reaction_key()` | `str` | 获取回应表情 |
| `is_edited()` | `bool` | 判断消息是否为编辑消息 |
| `is_notice()` | `bool` | 判断消息是否为 m.notice 类型 |

```python
@message.on_message()
async def handle_message(event):
    if event.get("platform") != "matrix":
        return

    room_id = event.get_room_id()
    event_type = event.get_matrix_event_type()
    sender = event.get_matrix_sender()
    is_edited = event.is_edited()
    is_notice = event.is_notice()
```

## Sync API 连接

### 同步流程

1. 使用 access_token 或 user_id + password 进行认证
2. 调用 `/_matrix/client/v3/account/whoami` 获取 bot_user_id
3. 发出 connect 元事件
4. 执行初始同步（`/_matrix/client/v3/sync?timeout=0`）获取 `next_batch` token
5. 发现 DM 房间（`/_matrix/client/v3/user/{user_id}/account_data/m.direct`）
6. 开始 Long Polling 同步循环（`/_matrix/client/v3/sync?since={next_batch}&timeout=30000`）
7. 处理每次同步返回的新事件并转换发出

### 心跳机制

- 适配器每 30 秒发出一次 `heartbeat` 元事件
- 连接成功时发出 `connect` 元事件
- 关闭时发出 `disconnect` 元事件

### 房间邀请

- 收到房间邀请（`invite` 状态的房间）时，如果 `auto_accept_invites` 配置为 `true`（默认），适配器会自动加入房间
- 加入房间调用 `/_matrix/client/v3/join/{room_id}` 接口

## 端到端加密（E2EE）

适配器自 4.3.0 起原生支持加密房间的端到端加密（基于 matrix-nio[e2e] / vodozemac），`encryption_enabled = true` 启用。

### 工作机制

- **同步**：启用后同步走 nio E2EE 会话，设备密钥上传、一次性密钥补充、to-device 消息（Olm/Megolm 会话密钥分发）全部自动处理；timeline 中的 `m.room.encrypted` 事件自动解密为明文事件再走统一转换
- **发送**：目标房间为加密房间时自动分享 Megolm 会话并加密载荷；解密失败的事件跳过并记录警告
- **媒体**：加密房间中的媒体上传为端到端加密（`m.file.encrypted`）；接收侧媒体段携带 `matrix_encrypted_file`（JWK，含 url/key/iv/hashes），下载密文后可通过 `MatrixAdapter.decrypt_media(ciphertext, key, iv, sha256)` 解密
- **设备**：`device_id` 自动解析（登录响应 → `/whoami` → 本地持久化），密码重登复用同一设备；`trust_all_devices = true`（默认）自动信任未验证设备（bot 场景惯例），`false` 为严格模式
- **降级**：E2EE 未启用或 matrix-nio 未安装时自动回退明文 REST 路径，行为与旧版完全一致

### 模块侧接口

- 事件 Mixin：`event.is_encrypted()` 判断消息是否来自加密房间
- 媒体段标记：`encrypted: true` 与 `matrix_encrypted_file`（JWK）
- 解密辅助：`MatrixAdapter.decrypt_media(file_bytes, key, iv, hash_value) -> bytes`

### 已知限制

- 不支持交叉签名（cross-signing）与服务器端密钥备份（room key backup）
- 本地会话存储目录（`store_path`，默认 `data/matrix/<账户名>`）删除后历史消息无法解密
- 交互式 SAS（emoji）验证暂未支持，计划后续版本提供

## 使用示例

### 处理群组消息

```python
from ErisPulse.Core.Event import message
from ErisPulse import sdk

matrix = sdk.adapter.get("matrix")

@message.on_message()
async def handle_group_msg(event):
    if event.get("platform") != "matrix":
        return
    if event.get("detail_type") != "group":
        return

    text = event.get_text()
    room_id = event.get("group_id")

    if text == "hello":
        await matrix.Send.To("group", room_id).Reply(
            event.get("message_id")
        ).Text("Hello!")
```

### 处理表情回应

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_reaction(event):
    if event.get("platform") != "matrix":
        return

    if event.get("detail_type") == "matrix_reaction":
        reaction_key = event.get("matrix_reaction_key")
        reacted_event_id = event.get("matrix_reaction_event_id")
        room_id = event.get_room_id()
        # 处理表情回应...
```

### 发送媒体消息

```python
# 发送图片（URL）
await matrix.Send.To("group", room_id).Image("https://example.com/image.png")

# 发送图片（MXC URI）
await matrix.Send.To("group", room_id).Image("mxc://matrix.org/abc123")

# 发送图片（二进制数据）
with open("image.png", "rb") as f:
    image_bytes = f.read()
await matrix.Send.To("group", room_id).Image(image_bytes)

# 发送图片（本地文件路径）
await matrix.Send.To("group", room_id).Image("/path/to/image.png")

# 发送文件（带文件名）
await matrix.Send.To("group", room_id).File("/path/to/document.pdf", filename="文档.pdf")
```

### 处理消息编辑

```python
@message.on_message()
async def handle_edited_message(event):
    if event.get("platform") != "matrix":
        return

    if event.is_edited():
        original_id = event.get("matrix_original_event_id")
        # 处理编辑消息...
```

### 监听成员变更

```python
@notice.on_notice()
async def handle_member_change(event):
    if event.get("platform") != "matrix":
        return

    detail_type = event.get("detail_type")

    if detail_type == "group_member_increase":
        user_id = event.get("user_id")
        nickname = event.get("user_nickname")
        print(f"用户 {nickname} ({user_id}) 加入了房间")

    elif detail_type == "group_member_decrease":
        user_id = event.get("user_id")
        operator_id = event.get("operator_id")
        print(f"用户 {user_id} 被移除，操作者: {operator_id}")
```



### QQBot 适配

# QQBot平台特性文档

QQBotAdapter 是基于QQ官方机器人（QQ OpenAPI）协议构建的适配器，整合群聊、私聊、频道等全场景功能，提供 OneBot12 标准事件、标准Api动作与请求操作接口。

---

## 文档信息

- 对应模块版本: 5.3.3
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：QQ官方机器人开发接口，支持群聊、私聊、频道等多种场景
- 适配器名称：QQBotAdapter
- 连接方式：**WebSocket 长连接**（默认）或 **Webhook HTTP 回调**（按账户配置，Ed25519 验签）
- 认证方式：appId + clientSecret 获取 access_token（7200s，提前45s自动刷新）
- API根地址：`https://api.bot.qq.com`（v5 起官方统一域名，sandbox 已废弃）
- OneBot12兼容：消息收发、事件、**标准Api动作**、**请求操作**全覆盖
- 多账户：支持，`accounts` 下任意账户并行（可混合 websocket/webhook 模式）

## 配置说明

```toml
# config.toml
[QQBot_Adapter]
intents = "[0, 9, 12, 25, 26, 27]"   # 全局：订阅的事件 intents（JSON数组，支持事件名）

[QQBot_Adapter.accounts.default]
appid = "YOUR_APPID"                 # QQ机器人应用ID（必填）
secret = "YOUR_CLIENT_SECRET"        # QQ机器人客户端密钥（必填）
mode = "websocket"                   # 事件接收方式：websocket / webhook
bot_id = ""                          # 机器人ID（留空自动获取；可手动填写用于 Using() 定位）
gateway_url = ""                     # WebSocket网关地址（留空通过 /gateway/bot 动态获取）
api_base_url = "https://api.bot.qq.com"  # API根地址（可自定义用于代理）
access_token_url = ""                # 自定义token接口（留空使用官方接口）
webhook_path = "/webhook"            # Webhook回调路径（mode=webhook 时生效）
enabled = true
```

**v5 破坏性变更：**
- `sandbox` 字段已废弃：官方统一使用 `api.bot.qq.com`，旧配置中的 sandbox 会自动迁移并忽略（打印警告）
- 旧版扁平配置（`[QQBot_Adapter]` 下直接写 appid/secret）会自动迁移到 `accounts.default`
- 框架为**软依赖**：安装适配器不会拉动框架版本；运行时检测 `ErisPulse>=2.7.1` 并提示

**intents 说明（支持位序号或事件名）：**

| 位 | 事件名 | 说明 |
|----|--------|------|
| 0 | GUILDS | 频道变更 |
| 1 | GUILD_MEMBERS | 频道成员变更 |
| 9 | GUILD_MESSAGES | 频道消息（私域需审核） |
| 10 | GUILD_MESSAGE_REACTIONS | 频道消息表态 |
| 12 | DIRECT_MESSAGE | 频道私信 |
| 24 | GROUP_MEMBER | 群成员变更（**v5新增**） |
| 25 | GROUP_AND_C2C_EVENT | 群@消息与私聊消息 |
| 26 | INTERACTION | 交互事件（按钮等） |
| 27 | MESSAGE_AUDIT | 消息审核事件 |
| 28 | FORUMS_EVENT | 论坛事件（仅私域） |
| 29 | AUDIO_ACTION | 音频操作 |
| 30 | PUBLIC_GUILD_MESSAGES | 频道消息（公域） |

```toml
# 两种写法等价
intents = "[0, 9, 12, 25, 26, 27]"
intents = '["GUILDS", "GUILD_MESSAGES", "DIRECT_MESSAGE", "GROUP_AND_C2C_EVENT", "INTERACTION", "MESSAGE_AUDIT"]'
```

## 标准化对齐

本节说明适配器与 ErisPulse 标准化规范对齐的行为。规范详情参见 SDK 文档《请求操作规范》（`docs/zh-CN/standards/request-action-spec.md`）与《API 响应规范》（`docs/zh-CN/standards/api-response.md`）。

### 错误码规范化（5.3.x）

- **平台错误统一 34100**：QQ官方 API 返回错误时返回 `retcode=34100`，原始响应（含官方 `code`/`message`）保留在 `qqbot_raw` 字段（媒体上传失败同样使用 34100）
- **超时 33001**：API 调用超时返回 `retcode=33001`（原 32000 不再使用）
- **撤回上下文缺失 10003**：`delete_message` 未找到消息归属上下文时返回 `retcode=10003`（参数错误）
- **请求族保留 34001/34003**：请求不存在或已过期返回 `34001`；请求上下文缺少路由参数返回 `34003`

| retcode | 说明 |
|---------|------|
| 0 | 成功 |
| 10001 | 参数缺失/端点为空 |
| 10002 | 不支持的动作 |
| 10003 | 无法确定发送目标/账户、撤回上下文缺失等参数错误 |
| 33000 | 网络/API调用异常 |
| 33001 | 请求超时 |
| 34001 | 请求不存在或已过期（Request DSL） |
| 34003 | 请求上下文缺少路由参数（Request DSL） |
| 34100 | 平台业务错误（原始响应与官方 code 保留在 `qqbot_raw`） |

### 通知事件命名（5.3.x）

好友增删通知事件统一为标准命名：

| 官方事件 | 转换后 detail_type | 说明 |
|----------|-------------------|------|
| FRIEND_ADD | `friend_increase` | 好友添加（原 `friend_add` 已废弃） |
| FRIEND_DEL | `friend_decrease` | 好友删除（原 `friend_del` 已废弃） |

### 请求上下文留存（5.3.2 起）

入群申请事件入口将 `request_id` 映射到申请上下文（群/申请人 openid）并缓存（TTL 3600 秒、上限 512 条，请求处理成功后清理），执行审批时路由到 `POST /v2/groups/{group_openid}/approval_join_request/{member_openid}`。

### 扩展动作路由（5.3.x）

频道成员权限查询通过带平台前缀的扩展动作提供：

```python
result = await qqbot.Api.call("qqbot.get_channel_member_permissions", channel_id="...", member_id="...")
```

### Stream 发送读 send_context

流式消息（`.Stream()`）读取 `send_context`：事件链内自动使用当前事件来源账户，显式 `Using()` 指定的账户优先。

## 消息发送

### 基础发送

```python
from ErisPulse import sdk
qqbot = sdk.adapter.get("qqbot")

# 发送文本
await qqbot.Send.To("user", user_openid).Text("Hello World!")

# 群聊@消息（自动使用 <qqbot-at-user id="x" /> 格式）
await qqbot.Send.To("group", group_openid).At("member_openid").Text("@你")
await qqbot.Send.To("group", group_openid).AtAll().Text("公告")

# 频道消息（@ 自动使用 <@user_id> 格式）
await qqbot.Send.To("channel", channel_id).Text("频道消息")

# 频道私信（先创建会话）
dms = await qqbot.create_dms(user_id, source_guild_id)
await qqbot.Send.To("dms", dms["data"]["guild_id"]).Text("私信")

# 回复消息（被动回复，自动携带 msg_id）
await qqbot.Send.To("group", group_openid).Reply(msg_id).Text("回复内容")

# 多账户（Using/Account 指定账户名或 bot_id）
await qqbot.Send.Using("account2").To("group", group_openid).Text("来自第二个机器人")
```

### 富媒体

```python
# URL / 本地路径 / 二进制三态支持；超过5MB自动分片上传
await qqbot.Send.To("group", gid).Image("https://example.com/img.png")
await qqbot.Send.To("user", uid).Image("/path/to/local.png")
await qqbot.Send.To("user", uid).Voice(open("audio.mp3", "rb").read())
await qqbot.Send.To("user", uid).Video("https://example.com/v.mp4")
await qqbot.Send.To("user", uid).File(b"...", filename="doc.pdf")

# 频道图片走 multipart 直传（file_image）
await qqbot.Send.To("channel", cid).Image(open("img.png", "rb").read())
```

`file_type` 映射：图片=1、视频=2、语音=3、文件=4（按消息段类型自动判定，`file` 段按扩展名推断）。

### Markdown / Ark / Embed / Keyboard

```python
# 原生 Markdown
await qqbot.Send.To("group", gid).Markdown("# 标题\n- 列表项")

# 模板 Markdown
await qqbot.Send.To("user", uid).Markdown(template_id=1, kv=[{"key": "title", "value": "通知"}])
await qqbot.Send.To("user", uid).Markdown(custom_template_id="23456", kv=[...])

# Ark 模板
await qqbot.Send.To("user", uid).Ark(23, [{"key": "a", "value": "b"}])

# Embed（仅频道/频道私信）
await qqbot.Send.To("channel", cid).Embed({"title": "标题", "content": "内容"})

# 键盘（自动置为 markdown 类型并附带 bot_appid）
keyboard = {"content": {"rows": [[{"label": "确认", "type": 2, "data": "ok"}]]}}
await qqbot.Send.To("group", gid).Keyboard(keyboard).Text("请选择")

# 合并转发（官方 md 无折叠语法，渲染为引用列表；需原生 Markdown 权限，失败自动回退纯文本）
await qqbot.Send.To("group", gid).MergeForward(nodes)
```

### 流式消息（v5 新增，单聊）

```python
# 一次性流式发送（input_state=10 直接完成）
await qqbot.Send.To("user", openid).Stream("回答内容")

# 多轮追加流式
r = await qqbot.stream_message(openid, "第一段", input_state=1, msg_id=被动msg_id)
stream_id = r["data"]["id"]
r = await qqbot.stream_message(openid, "第二段", stream_msg_id=stream_id, index=1, input_state=1)
r = await qqbot.stream_message(openid, "最后一段", stream_msg_id=stream_id, index=2, input_state=10)
```

### 撤回消息

```python
# 标准 Api 动作：自动按消息来源（群/私聊/频道/私信）路由到对应撤回端点
await qqbot.Api.delete_message(message_id)
```

适配器自动登记收发消息的归属目标，无需手工传入 group_id/channel_id；上下文缺失时返回 `retcode=10003`。

## OneBot12 标准Api动作（v5 新增）

```python
# 机器人信息
result = await qqbot.Api.get_self_info()

# 群管理
result = await qqbot.Api.get_group_info(group_openid)          # {group_id, group_name}
result = await qqbot.Api.get_group_member_list(group_openid)   # 自动分页聚合
result = await qqbot.Api.get_group_member_info(group_openid, member_openid)

# 频道
result = await qqbot.Api.get_guild_list()
result = await qqbot.Api.get_guild_info(guild_id)
result = await qqbot.Api.get_guild_member_list(guild_id)
result = await qqbot.Api.get_channel_list(guild_id)
result = await qqbot.Api.get_channel_info(guild_id, channel_id)
await qqbot.Api.set_channel_name(guild_id, channel_id, "新名称")
await qqbot.Api.leave_channel(guild_id, channel_id)            # 删除子频道

# 元动作
result = await qqbot.Api.get_status()   # {"good": bool, "bots": [...]}
result = await qqbot.Api.get_version()  # {"impl": "ErisPulse-QQBotAdapter", "onebot_version": "12"}

# 多账户
result = await qqbot.Api.Using("account2").get_self_info()
```

支持的标准动作：`get_self_info` / `get_group_info` / `get_group_member_info` / `get_group_member_list` / `get_guild_info` / `get_guild_list` / `get_guild_member_info` / `get_guild_member_list` / `get_channel_info` / `get_channel_list` / `set_channel_name` / `leave_channel` / `delete_message` / `get_status` / `get_version` / `get_supported_actions`。不支持的动作返回 `retcode=10002`（如 `get_friend_list`，QQ官方无对应接口）。

## 请求操作（Request DSL，v5 新增）

`GROUP_JOIN_REQUEST`（入群申请）事件转换为一对一交互的 `request` 事件，支持标准化审批：

```python
from ErisPulse.Core.Event import request as request_event

@request_event.on_request()
async def handle_join_request(event):
    if event.get("platform") != "qqbot":
        return
    # 自动审批通过
    result = await event.approve()
    # 或拒绝：await event.reject(comment="不符条件")
    # 或指定账户：await qqbot.Request(event["request_id"]).Using("account2").accept()
```

- `request_id` = 官方 `join_request_id`
- 适配器自动缓存申请上下文（群/申请人 openid），执行时路由到 `POST /v2/groups/{group_openid}/approval_join_request/{member_openid}`
- 拒绝可附 `reject_reason`；上下文过期返回 `retcode=34001`

也可以直接调用平台方法：

```python
await qqbot.approve_group_join(group_openid, member_openid, join_request_id, approve=True)
await qqbot.approve_group_join(group_openid, member_openid, approve=False, reject_reason="理由")
```

## 平台原生API方法族

适配器暴露完整QQ官方API（第一个参数多为目标ID，`account_id` 可选指定账户）：

### 机器人 / 交互
`get_me()`、`reply_interaction(interaction_id, code=0)`

### 频道（Guild）
`get_guilds()`、`get_guild(guild_id)`、`mute_guild_all(guild_id, mute_seconds)`、
`get_guild_roles` / `create_guild_role` / `update_guild_role` / `delete_guild_role`、
`get_guild_api_permission`、`demand_guild_api_permission(guild_id, channel_id, path, method, desc)`

### 子频道（Channel）
`get_channels`、`get_channel`、`create_channel(guild_id, name, type=0, ...)`、`update_channel(channel_id, name=..., ...)`、`delete_channel`、
`get_channel_pins`、`pin_message`、`unpin_message`

### 频道成员
`get_guild_members`、`get_guild_member`、`mute_guild_members`（批量/全频道）、`mute_guild_member`、
`add_guild_member_role` / `remove_guild_member_role`、`kick_guild_member`

### 权限 / 公告 / 表态
`get_channel_role_permissions`、`update_channel_role_permissions`、`get_channel_member_permissions`（扩展动作 `qqbot.get_channel_member_permissions`）、`update_channel_member_permissions`、`create_announce`、
`add_reaction`、`delete_reaction`、`get_reaction_users`

### 日程 / 帖子 / 音频
`get_schedules`、`get_schedule`、`create_schedule`、`update_schedule`、`delete_schedule`、
`get_threads`、`get_thread`、`publish_thread(channel_id, title, content, format=3)`、`delete_thread`、
`control_audio(channel_id, audio_url, text, status)`、`mic_online`、`mic_offline`

### 群管理（v2，**部分接口仅白名单机器人开放**）
```python
await qqbot.get_group_info_raw(group_openid)          # 群信息
await qqbot.get_group_bot_state(group_openid)         # 机器人在群状态
await qqbot.get_group_members(group_openid)           # 成员列表（含 next_cursor）
await qqbot.get_group_member(group_openid, member_openid)
await qqbot.batch_remove_group_members(group_openid, [member_openid], add_to_blacklist=False)
await qqbot.get_group_member_blacklist(group_openid)
await qqbot.update_group_member_blacklist(group_openid, "add", [member_openid])
await qqbot.get_group_join_requests(group_openid)     # 入群申请列表
await qqbot.approve_group_join(...)                   # 审批入群
await qqbot.get_group_restrict_setting(group_openid)  # 禁言设置
await qqbot.set_group_restrict(group_openid, [{"op": "add", "member_openid": "...", "mute_expire_at": 123}])
# 入群审批策略
await qqbot.get_join_approval_strategies()
await qqbot.create_join_approval_strategy(strategy_dict)
await qqbot.update_join_approval_strategy(strategy_id, **fields)
await qqbot.delete_join_approval_strategy(strategy_id)
await qqbot.execute_join_approval_strategy(strategy_id)
await qqbot.update_join_approval_strategy_whitelist(strategy_id, "add", [user_ids])
```

### 自定义菜单 / 指令面板（v5 新增）
```python
# 全局自定义菜单（仅 C2C 生效；子菜单最多5项不可嵌套）
menu_items = [
    {"type": "send_message", "content": {"label": "帮助", "content": "/help"}},
    {"type": "link", "content": {"label": "官网", "content": "https://example.com"}},
]
await qqbot.update_custom_menu(menu_items)
result = await qqbot.get_custom_menu()

# 指令面板（scope: c2c/group/channel/dm；每机器人最多20个）
await qqbot.create_command_panel("c2c", [
    {"type": "command", "content": {"label": "查询天气", "content": "/weather"}},
    {"type": "link", "content": {"label": "更多", "content": "https://example.com"}},
], remark="面板备注", target_type="all")
await qqbot.get_command_panels("c2c")
await qqbot.get_command_panel(panel_id)
await qqbot.update_command_panel(panel_id, items)
await qqbot.delete_command_panel(panel_id)
await qqbot.update_command_panel_targets(panel_id, "add", user_openids=[...])
```

## WebSocket 连接

### 连接流程

1. appId + clientSecret 获取 access_token（`POST https://bots.qq.com/app/getAppAccessToken`）
2. 通过 `GET /gateway/bot` 动态获取网关地址（配置 `gateway_url` 时直接使用）
3. 收到 OP_HELLO（op=10），获取心跳间隔
4. 发送 OP_IDENTIFY（op=2）鉴权（intents 支持位运算组合）
5. 收到 READY，获取 session_id 与 bot_id，发送 connect meta 事件
6. 心跳循环（op=1）与事件分发（op=0）

### 断线重连

- 最大重连 50 次，指数退避 `min(5 * 2^n, 300)` 秒
- 收到 OP_RECONNECT（op=7）保留会话（Resume）；OP_INVALID_SESSION（op=9）重新 Identify
- 收发正常时自动重置重连计数

### Token 管理

- access_token 有效期 7200 秒，**提前 45 秒自动刷新**（请求时惰性检查）
- 刷新失败自动重试 3 次（递增延迟）
- 请求头：`Authorization: QQBot {token}` + **`X-Union-Appid: {appid}`**（v5 新增）

## Webhook 接入（v5 新增）

将账户 `mode` 设为 `webhook` 即可改用 HTTP 回调接收事件：

```toml
[QQBot_Adapter.accounts.mybot]
appid = "..."
secret = "..."
mode = "webhook"
webhook_path = "/webhook"    # 多 webhook 账户自动追加账户名避免冲突
```

- 适配器通过 ErisPulse router 注册 HTTP 路由，启动日志会输出完整回调 URL
- **Ed25519 验签**：种子 = secret 循环填充至 32 字节；验证 `X-Signature-Ed25519` 对 `X-Signature-Timestamp + body` 的签名
- 自动处理 op=13 签名验证握手（回调地址配置校验）与 op=0 事件分发
- 依赖 `cryptography` 库（已随适配器安装）

## 事件订阅与 openid 体系

1. QQBot 使用 openid 体系而非QQ号，用户/群标识均为 openid 字符串
2. 群消息默认仅在用户@机器人时收到（`GROUP_AT_MESSAGE_CREATE`）
3. **接收全部群消息**：需在 [QQ开放平台](https://q.qq.com/) 机器人管理后台开启相应权限（无API可设置）；开通后非@群消息以 `GROUP_MESSAGE_CREATE` 推送，适配器已完整支持转换（标记 `qqbot_is_at_message=false`；若消息中含@机器人标记则自动识别为@消息）
4. **@检测**：QQ 的"被@"由事件名承载，且群消息 @ 标记为 `<@{群空间openid}>`（与 READY bot_id 不同 id 体系）。适配器自动解析两种标记风格并注入/归一化机器人 mention 段，保证 `on_at_message()`/`is_at_message()` 可用；同时自动学习机器人在各群的 openid，使"接收全部群消息"模式下的 `GROUP_MESSAGE_CREATE` 中@消息也能被识别（原始 openid 保留在 mention 段 `data.qqbot_openid`）
5. 被动回复：群/私聊消息需携带 `msg_id` 或 `event_id`，适配器自动缓存并附加
6. `event_id` 不能与富媒体混发（官方限制），适配器自动降级处理
7. 发送可能触发审核，结果通过 `qqbot_audit_pass` / `qqbot_audit_reject` 事件通知
8. 程序退出调用 `shutdown()` 释放资源

## 使用示例

### 处理群消息（@检测）

```python
from ErisPulse.Core.Event import message

@message.on_at_message()
async def handle_at(event):
    if event.get("platform") != "qqbot":
        return
    text = event.get_text()
    if text == "签到":
        await event.reply("已签到")
```

### 处理按钮交互

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_interaction(event):
    if event.get("detail_type") != "qqbot_interaction":
        return
    button_id = event.get("qqbot_button_id")
    await qqbot.reply_interaction(event.get("qqbot_interaction_id"), code=0)
    if button_id == "confirm":
        await qqbot.Send.To("group", event.get("group_id")).Text("已确认")
```

### 多账户启动

```toml
[QQBot_Adapter.accounts.bot_a]
appid = "A_APPID"
secret = "..."
enabled = true

[QQBot_Adapter.accounts.bot_b]
appid = "B_APPID"
secret = "..."
mode = "webhook"
enabled = true
```

两个账户并行启动：bot_a 走 WebSocket，bot_b 走 Webhook，互不影响。



### 云湖适配

# 云湖平台特性文档

YunhuAdapter 是基于云湖协议构建的适配器，整合了所有云湖功能模块，提供统一的事件处理和消息操作接口。

---

## 文档信息

- 对应模块版本: 4.7.0
- 维护者: ErisPulse
- 最后更新: 2026-12-13

## 基本信息

- 平台简介：云湖（Yunhu）是一个企业级即时通讯平台
- 适配器名称：YunhuAdapter
- 多账户支持：支持通过 bot_id 识别并配置多个云湖机器人账户
- 链式修饰支持：支持 `.Reply()` 等链式修饰方法
- OneBot12兼容：支持发送 OneBot12 格式消息

## v5 范式更新（4.4.0）

本适配器已完成 v5 范式对齐（增量升级，API 兼容）：

- **官方服务端API全集**（Api DSL 扩展方法）：编辑消息、批量发送、消息列表、用户/全局看板、群成员禁言、移除群成员、群消息类型控制、群标签 CRUD、用户打标签
- **标准 keyboard 段**（跨平台交互组件标准）：{"type": "keyboard", "data": {"rows": [[{"label", "type": "callback|link", "data"}]]}} 段自动转换为云湖 buttons；.Buttons(rows) / .Keyboard(rows) 修饰器接受通用结构（原生结构向后兼容）
- **交互回调标准字段**：按钮点击/A2UI 事件包含 interaction_id / button_data 标准字段
- **spawn_background 任务归属**：WS 连接任务改用 `runtime.spawn_background`
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志

### 平台扩展动作（call / Api 方法）

```python
from ErisPulse import sdk
yunhu = sdk.adapter.get("yunhu")

# Api 方法（官方服务端API）
await yunhu.Api.edit_message(msg_id, recv_id, "group", "text", {"text": "新内容"})
await yunhu.Api.batch_send(["userId1", "userId2"], "text", {"text": "公告"})
await yunhu.Api.get_message_list(group_id, "group", before=10)
await yunhu.Api.set_user_board(chat_id, "group", "看板内容", expire_time=3600)
await yunhu.Api.dismiss_global_board()
await yunhu.Api.gag_group_member(group_id, user_id, 600)      # 禁言600秒，0=解除
await yunhu.Api.remove_group_member(group_id, user_id)
await yunhu.Api.set_group_msg_type_limit(group_id, "text,image")
await yunhu.Api.create_group_tag(group_id, "VIP", color="#FF5733")
await yunhu.Api.add_user_tag(group_id, user_id, "VIP")

# 按钮点击回调（标准字段）
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_button(event):
    if event.get("platform") == "yunhu" and event.get("button_data"):
        data = event["button_data"]     # 跨平台统一取值
        interaction_id = event["interaction_id"]
```

> 完整标准说明见 [跨平台交互组件标准](../standards/standardization-guide.md)。

## v4.7.0 官方开放 API 升级

本版本对齐云湖官方文档 v2 的服务端 API 与事件字段：

- **官方群组查询**：`get_group_list`（GET /bot/groups）、`get_group_member_list` / `get_group_member_info`（GET /group/members，需群主/管理员开启成员列表授权）
- **机器人信息官方化**：`get_self_info` 使用 GET /bot/info（含停用/封禁状态）；启动 bot_id 获取改用官方接口，空群探测仅作兜底
- **群信息官方化**：`get_group_info` 使用 GET /group/info，返回权限（allowEditGroupInfo 等）、消息类型限制与封禁状态
- **@ 通知**：群消息发送写入 `content.at` 用户 ID 列表（被 @ 用户会收到通知）
- **按钮规范**：标准化按钮行输出 `text` / `actionType`（1 跳转、2 复制、3 点击汇报）；原生 `{text, actionType}` 结构原样透传
- **内容类型**：新增文章 `yunhu_post`、音视频通话 `yunhu_live` 与未知类型降级段 `yunhu_content`
- **错误码**：平台 1002 → 10003；1003/1004/1005/1007 → 34100（message 透传）
- **媒体限制**：上传图片上限 10MB、视频/文件上限 20MB；禁言时长仅接受 0/600/3600/21600/43200/-1
- **未识别事件**：改为 `notice` + `detail_type="yunhu.unrecognized_event"`（不再产出 `type="unknown"`）

## 标准化对齐（4.6.2）

本版本完成适配器标准化对齐，响应结构与错误码遵循 [API 响应规范](../standards/api-response.md)。

### 账户与多账户闭环

- **事件注入 `self.account_id`**（内部账户名）：接收到的事件 `self` 对象携带产生该事件的账户名，`event.reply()` 会自动路由到**受理该事件的账户**，多账户场景无需再手工 `Using(bot_id)`
- **`call_api` 双兼容字段**：`account_id`（标准名）/ `_account_id`（旧名）均可指定账户，框架 ApiDSL（`Api.Using(...)`）自动适配
- **`Send` 读取 `send_context`**（事件账户兜底）：在事件处理上下文中调用 `Send` 时默认回落到来源账户

### 错误码规范

| retcode | 含义 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 网络错误 | 连接云湖服务器失败等网络类异常 |
| 34100 | 平台失败 | 云湖返回失败；原始响应保留在 `yunhu_raw` |
| 10002 | 不支持 | 资源不存在（机器人/用户/群不存在）或平台无对应能力的标准动作 |
| 10003 | 参数错误 | 缺少或无效参数 |

> **4.6.2 变化**：适配器补齐 `_platform` 后，`make_response` 由框架自动携带 `yunhu_raw`，平台失败统一返回 `34100`；"机器人/用户/群不存在" 从 `34001` 调整为 `10002`（资源不存在）。

### 响应结构调整

原响应顶层的非标准 `self` 字段移入 `data.self_info`（含 bot_id），顶层仅保留标准字段与 `yunhu_raw`：

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "self_info": {"user_id": "bot_id"},
    "messageInfo": {"msgId": "..."}
  },
  "message_id": "123456",
  "message": "",
  "yunhu_raw": {}
}
```

### 未知事件不再静默丢弃

无法识别的云湖事件现产出 `type="unknown"` 事件（`detail_type` 为原始事件类型，原始数据保留在 `yunhu_raw`）并输出 warning 日志，模块可据此排查未接入的事件类型。

### 平台扩展方法约定

历史平台扩展方法（`edit_message` / `batch_send` / `set_user_board` / `gag_group_member` / `create_group_tag` 等）继续保留可用；**新增平台扩展统一走 `Api.call("yunhu.xxx", **params)`**（见下文「平台扩展动作」）。

---
## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("user", user_id).Text("Hello World!")
```

支持的发送类型包括：
- `.Text(text: str)`：发送纯文本消息。
- `.Html(html: str)`：发送HTML格式消息。`.HTML(html)` 为别名（与标准 Send 方法命名保持一致）。
- `.Markdown(markdown: str)`：发送Markdown格式消息。
- `.MergeForward(nodes, title="合并聊天记录")`：发送合并转发消息（渲染为 `<details>` 折叠 HTML 卡片，经 html 通道发出）。
- `.A2UI(text: str)`：发送A2UI格式消息。
- `.Image(file: bytes, stream: bool = False, filename: str = None)`：发送图片消息，支持流式上传和自定义文件名。
- `.Video(file: bytes, stream: bool = False, filename: str = None)`：发送视频消息，支持流式上传和自定义文件名。
- `.File(file: bytes, stream: bool = False, filename: str = None)`：发送文件消息，支持流式上传和自定义文件名。
- `.Batch(target_ids: List[str], message: str, content_type: str = "text", **kwargs)`：批量发送消息。
- `.Edit(msg_id: str, text: str, content_type: str = "text", buttons: List = None)`：编辑已有消息。
- `.Recall(msg_id: str)`：撤回消息。
- `.Board(content: str, content_type: str = "text")`：发布公告看板。作用域由 `To()` 推断（指定目标=本地看板，未指定=全局看板）。链式修饰：`.Expire(duration)` 相对过期（秒）、`.ExpireAt(timestamp)` 绝对过期（秒级时间戳）、`.ForMember(member_id)` 群成员看板；**内容为空时自动转为撤销看板**。仍兼容旧式 `Board("local", "公告")` 显式 scope 写法。
- `.DismissBoard()`：撤销公告看板。作用域同样由 `To()` 推断，支持 `.ForMember(member_id)`；仍兼容旧式 `DismissBoard("local")` 写法。
- `.Stream(content_type: str, content_generator: AsyncGenerator, **kwargs)`：发送流式消息。

### 群组管理方法

所有群组管理方法需要通过链式语法指定群组，例如：
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("group", group_id).Kick(user_id)
```

- `.Kick(user_id: str)`：移除群成员。机器人需要`允许移除群成员`权限。
- `.Ban(user_id: str, duration: int = 600)`：用户禁言。`duration`为禁言时长（秒），0为解禁，-1为永久禁言。机器人需要`允许禁言用户`权限。
- `.CreateTag(tag: str, color: str = None, desc: str = None, sort: int = None)`：创建群标签。`color`格式为#RRGGBB，`sort`越小越靠前。机器人需要`允许控制标签组`权限。
- `.EditTag(tag: str, new_tag: str = None, color: str = None, desc: str = None, sort: int = None)`：修改群标签。各参数可选，不传则不修改。机器人需要`允许控制标签组`权限。
- `.DeleteTag(tag: str)`：删除群标签。机器人需要`允许控制标签组`权限。
- `.GetTagList()`：获取群标签列表。返回包含`list`数组的响应数据。
- `.AddUserTag(user_id: str, tag: str)`：给用户添加标签。机器人需要`允许控制标签组`权限。
- `.RemoveUserTag(user_id: str, tag: str)`：给用户移除标签。机器人需要`允许控制标签组`权限。
- `.SetMsgTypeLimit(types: str)`：控制群内消息类型。`types`为消息类型名称，多个用逗号分隔（如`"text,image,video"`），空字符串表示不限制。机器人需要`允许修改群信息`权限。

### 消息查询方法

获取指定会话（用户/群）的历史消息列表，需要通过链式语法指定目标，例如：
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

result = await yunhu.Send.To("group", group_id).GetMessages(before=10)
```

- `.GetMessages(message_id: str = None, before: int = None, after: int = None)`：获取会话历史消息。返回包含`list`数组和`total`总数的响应数据。
  - `message_id`：消息ID（可选）。不填时配合`before`返回最近的N条消息。
  - `before`：返回指定消息ID前N条。
  - `after`：返回指定消息ID后N条。
  - > **注意：** `before` 和 `after` 至少需指定一个且大于0，否则服务器不会返回任何消息。

Board 作用域由 `To()` 自动推断：
- 指定 `To(target_type, target_id)` → 本地看板（指定用户/群组）
- 未指定 `To()` → 全局看板

```python
# 本地看板（60 秒后相对过期）
await yunhu.Send.To("group", group_id).Expire(60).Board("公告", content_type="markdown")

# 群成员看板（仅指定成员可见）
await yunhu.Send.To("group", group_id).ForMember(user_id).Board("仅你可见")

# 绝对时间戳过期
await yunhu.Send.To("group", group_id).ExpireAt(1785208268).Board("指定时间过期")

# 全局看板
await yunhu.Send.Board("全局公告")

# 清空本地看板（内容为空 → 自动撤销）
await yunhu.Send.To("group", group_id).Board("")
```

### 按钮参数说明

`buttons` 参数是一个嵌套列表，表示按钮的布局和功能。每个按钮对象包含以下字段：

| 字段         | 类型   | 是否必填 | 说明                                                                 |
|--------------|--------|----------|----------------------------------------------------------------------|
| `text`       | string | 是       | 按钮上的文字                                                         |
| `actionType` | int    | 是       | 动作类型：<br>`1`: 跳转 URL<br>`2`: 复制<br>`3`: 点击汇报            |
| `url`        | string | 否       | 当 `actionType=1` 时使用，表示跳转的目标 URL                         |
| `value`      | string | 否       | 当 `actionType=2` 时，该值会复制到剪贴板<br>当 `actionType=3` 时，该值会发送给订阅端 |

示例：
```python
buttons = [
    [
        {"text": "复制", "actionType": 2, "value": "xxxx"},
        {"text": "点击跳转", "actionType": 1, "url": "http://www.baidu.com"},
        {"text": "汇报事件", "actionType": 3, "value": "xxxxx"}
    ]
]
await yunhu.Send.To("user", user_id).Buttons(buttons).Text("带按钮的消息")
```
> **注意：**
> - 只有用户点击了**按钮汇报事件**的按钮才会收到推送，**复制**和**跳转URL**均无法收到推送。

### 链式修饰方法（可组合使用）

链式修饰方法返回 `self`，支持链式调用，必须在最终发送方法前调用：

- `.Reply(message_id: str)`：回复指定消息。
- `.At(user_id: str)`：@指定用户。
- `.AtAll()`：@所有人。
- `.Buttons(buttons: List)`：添加按钮。

### 链式调用示例

```python
# 基础发送
await yunhu.Send.To("user", user_id).Text("Hello")

# 回复消息
await yunhu.Send.To("group", group_id).Reply(msg_id).Text("回复消息")

# 回复 + 按钮
await yunhu.Send.To("group", group_id).Reply(msg_id).Buttons(buttons).Text("带回复和按钮的消息")
```

### 群组管理示例

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# 移除群成员
await yunhu.Send.To("group", group_id).Kick(user_id)

# 用户禁言（10分钟）
await yunhu.Send.To("group", group_id).Ban(user_id, duration=600)

# 解除禁言
await yunhu.Send.To("group", group_id).Ban(user_id, duration=0)

# 永久禁言
await yunhu.Send.To("group", group_id).Ban(user_id, duration=-1)

# 创建群标签
await yunhu.Send.To("group", group_id).CreateTag("VIP用户", color="#FF5733", desc="VIP会员")

# 修改群标签
await yunhu.Send.To("group", group_id).EditTag("VIP用户", new_tag="SVIP用户", color="#33C4FF")

# 删除群标签
await yunhu.Send.To("group", group_id).DeleteTag("VIP用户")

# 获取群标签列表
result = await yunhu.Send.To("group", group_id).GetTagList()

# 给用户添加标签
await yunhu.Send.To("group", group_id).AddUserTag(user_id, "VIP用户")

# 移除用户标签
await yunhu.Send.To("group", group_id).RemoveUserTag(user_id, "VIP用户")

# 设置消息类型限制
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("text,image,video")

# 取消消息类型限制
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("")
```

### 消息查询示例

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# 获取群最近10条消息（共返回10条）
result = await yunhu.Send.To("group", group_id).GetMessages(before=10)

# 获取群中指定消息ID前10条（共返回11条）
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10)

# 获取群中指定消息ID前后各10条（共返回21条）
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10, after=10)

# 获取用户会话历史消息
result = await yunhu.Send.To("user", user_id).GetMessages(message_id="msg_xxx", before=10)
```

### OneBot12消息支持

适配器支持发送 OneBot12 格式的消息，便于跨平台消息兼容：

- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息。

```python
# 发送 OneBot12 格式消息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await yunhu.Send.To("user", user_id).Raw_ob12(ob12_msg)

# 配合链式修饰
ob12_msg = [{"type": "text", "data": {"text": "回复消息"}}]
await yunhu.Send.To("group", group_id).Reply(msg_id).Raw_ob12(ob12_msg)
```

## 标准 API 动作（ApiDSL）

> [!NOTE]
> 本特性需要 ErisPulse **2.7.0+** 且 YunhuAdapter **4.3.0+**。

除了 `Send` 链式发送，适配器还提供 `Api` 内部类，暴露 OneBot12 标准 API 动作与云湖平台扩展动作。所有方法返回标准响应格式。

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# 信息查询（get_self_info/get_group_info/get_group_list 等走官方开放 API；get_user_info 走公开 Web API）
result = await yunhu.Api.get_self_info()              # 机器人自身信息（含封禁状态）
result = await yunhu.Api.get_user_info("7058262")     # 任意用户信息（公开 Web API）
result = await yunhu.Api.get_group_info("635409929")  # 群信息（含机器人权限）
result = await yunhu.Api.get_group_list()             # 机器人所在群列表
result = await yunhu.Api.get_group_member_list("635409929")  # 群成员（需授权）
result = await yunhu.Api.get_status()                 # 运行状态
result = await yunhu.Api.get_version()                # 版本信息

# 文件操作
result = await yunhu.Api.upload_file(type="path", name="a.png", path="./a.png")
result = await yunhu.Api.get_file("https://chat-file.jwznb.com/xxx")

# 撤回消息（需额外提供 chat_id + chat_type）
await yunhu.Api.delete_message("msg_id", chat_id="123", chat_type="group")

# 多账户：指定 Bot 账号
info = await yunhu.Api.Using("bot1").get_self_info()
```

### 支持的标准动作

| 方法 | 说明 | 数据来源 |
|------|------|---------|
| `get_self_info()` | 机器人自身信息 | 官方开放 API（GET /bot/info；失败回退公开 Web API） |
| `get_user_info(user_id)` | 用户信息（任意用户可查） | 公开 Web API（user/homepage） |
| `get_group_info(group_id)` | 群信息（资料/权限/封禁/消息类型限制） | 官方开放 API（GET /group/info） |
| `get_group_list(page=1, size=20)` | 机器人所在群列表 | 官方开放 API（GET /bot/groups） |
| `get_group_member_list(group_id, page=1, size=100)` | 群成员列表（需成员列表授权） | 官方开放 API（GET /group/members） |
| `get_group_member_info(group_id, user_id)` | 单个群成员信息（分页扫描匹配） | 官方开放 API（GET /group/members） |
| `upload_file(*, type, name, ...)` | 上传文件（image/video/file，图片 10MB、视频/文件 20MB 上限）；`call_api("upload_file", ...)` 同路由 | Bot 开放 API |
| `get_file(file_id)` | 获取文件（file_id 即 URL，自动携带 Referer 下载并返回 base64）；`call_api("get_file", ...)` 同路由 | 代理下载 |
| `delete_message(message_id, *, chat_id, chat_type)` | 撤回消息 | Bot 开放 API（/bot/recall） |
| `get_status()` | 运行状态（本地应答） | 适配器本地 |
| `get_version()` | 版本信息（本地应答） | 适配器本地 |
| `get_supported_actions()` | 支持的动作名列表（本地应答，不依赖账户与网络）；`call_api("get_supported_actions")` 同 | 适配器本地 |

#### 动作声明（get_supported_actions）

data 为排序动作名数组，仅列适配器侧有本地实现的标准动作：

`delete_message` / `get_file` / `get_group_info` / `get_group_list` / `get_group_member_info` / `get_group_member_list` / `get_self_info` / `get_status` / `get_supported_actions` / `get_user_info` / `get_version` / `upload_file`

- `delete_message` 需额外 `chat_id` + `chat_type`（缺省返回 10003）；`upload_file` 自动判定 image/video/file 类别
- 未实现的标准动作（见下节）在账户解析与网络之前本地返回 10002，不列入声明
- 平台端点（如 `/bot/send`）与 `yunhu.*` 扩展动作透传开放 API，不列入声明
- `send_message` 经 Send DSL 发送，不在 call_api 动作声明内；`call_api("send_message")` 直调返回 10002

#### 媒体消息与防盗链（4.6.3）

云湖媒体 CDN（`chat-img.jwznb.com` 等）启用 **Referer 防盗链**：裸 `GET` 一律 `403`，必须携带 `Referer: https://im.jwzhd.com/`。

- 收到媒体消息（image/video/file/audio）时，事件内媒体段的 `data.headers.Referer` 已附带该值；自行下载的模块请携带此头
- 或者直接用 `call_api("get_file", file_id=<url>)`，适配器代理下载并返回 base64（自动处理防盗链）

```python
seg = event["message"][0]          # {"type": "image", "data": {...}}
img = await bot.call_api("get_file", file_id=seg["data"]["url"])
raw_bytes = base64.b64decode(img["data"]["base64"])
```

> **注意**：`get_user_info` 通过**非官方公开 Web API**（chat-web-go.jwzhd.com）实现；`get_self_info` / `get_group_info` 已切换到官方开放 API；`get_self_info` 失败时回退公开 Web API。失败统一返回标准错误响应。

### 不支持的标准动作

以下标准动作云湖无对应 API，调用时返回 `retcode=10002`（不支持的操作）：
- `get_friend_list`（Bot 开放 API 的"机器人用户列表"尚在待上线状态）
- `set_group_name` / `leave_group`
- 频道（Guild）体系动作：`get_guild_info` / `get_guild_list` / `set_guild_name` / `get_guild_member_info` / `get_guild_member_list` / `leave_guild` / `get_channel_info` / `get_channel_list` / `set_channel_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel`
- 元动作 `get_latest_events`
- `send_message`（仅 `call_api` 直调；发送请走 Send DSL）
- `upload_file_fragmented` / `get_file_fragmented`（含 prepare/transfer/finish 阶段方法；云湖无分片传输接口）

### 平台扩展动作

通过 `Api.call("yunhu.xxx", **params)` 调用云湖特有动作（参数采用 OB12 风格命名，适配器自动翻译为云湖字段）：

| 扩展动作 | 说明 | 等价 Send 方法 |
|---------|------|---------------|
| `yunhu.recall` | 撤回消息（msg_id, chat_id, chat_type） | `Send.To(...).Recall(msg_id)` |
| `yunhu.kick` | 移除群成员（group_id, user_id） | `Send.To("group", g).Kick(uid)` |
| `yunhu.ban` | 禁言（group_id, user_id, duration） | `Send.To("group", g).Ban(uid, duration)` |
| `yunhu.unban` | 解除禁言（group_id, user_id） | `Send.To("group", g).Ban(uid, duration=0)` |
| `yunhu.tag.create/edit/delete/list` | 群标签 CRUD（group_id, ...） | `Send.To("group", g).CreateTag(...)` 等 |
| `yunhu.tag.relate` / `yunhu.tag.relate_cancel` | 给用户添加/移除标签 | `Send.To("group", g).AddUserTag(...)` 等 |
| `yunhu.set_member_title` / `yunhu.unset_member_title` | **成员头衔语义别名**（标签≈头衔，内部映射到 tag.relate） | — |
| `yunhu.msg_type_limit` | 群消息类型限制（group_id, type） | `Send.To("group", g).SetMsgTypeLimit(...)` |
| `yunhu.get_messages` | 获取历史消息（chat_id, chat_type, message_id?, before?, after?） | `Send.To(...).GetMessages(...)` |
| `yunhu.bot_info` | 公开 bot-info 查询（bot_id） | — |
| `yunhu.user_homepage` | 公开用户主页查询（user_id） | — |

```python
# 平台扩展示例
await yunhu.Api.call("yunhu.kick", group_id="123", user_id="456")
await yunhu.Api.call("yunhu.set_member_title", group_id="123", user_id="456", title="VIP")
result = await yunhu.Api.call("yunhu.get_messages", chat_id="123", chat_type="group", before=10)
```

> **标签与头衔**：云湖的"标签"语义等同 OneBot12 群成员 `title`。`yunhu.set_member_title` 是 `yunhu.tag.relate` 的原生语义别名，二者内部映射到同一端点。群消息事件中发送者角色由 `senderUserLevel` 映射到标准 `role` 字段（owner/admin/member）。

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",           // 执行状态
    "retcode": 0,             // 返回码
    "data": {...},            // 响应数据（self_info 含 bot_id，见「响应结构调整」）
    "message_id": "123456",   // 消息ID
    "message": "",            // 错误信息
    "yunhu_raw": {...}        // 原始响应数据
}
```

> **4.6.2 变化**：原响应顶层的非标准 `self` 字段已移入 `data.self_info`。获取 bot_id 请改用 `result["data"]["self_info"]["user_id"]`。

## 特有事件类型

需要 platform=="yunhu" 检测再使用本平台特性

### 核心差异点

1. 特有事件类型：
    - 表单（如表单指令）：yunhu_form
    - 表情包/贴纸消息段：yunhu_expression
    - 文章消息段：yunhu_post（post_id/post_title/post_content/post_content_type）
    - 音视频通话消息段：yunhu_live（live_video/live_audio）
    - 按钮点击：yunhu_button_click
    - A2UI按钮点击：yunhu_a2ui_button
    - 机器人设置：yunhu_bot_setting
    - 快捷菜单：yunhu_shortcut_menu
    - 未识别事件：notice + `detail_type="yunhu.unrecognized_event"`（原始类型在 yunhu_raw_type）
    - 未识别消息类型：yunhu_content 消息段（原始 content 保留）
2. 标准字段扩展（4.3.0+）：
    - 消息事件新增标准 `role` 字段（由云湖 `senderUserLevel` 映射为 `owner`/`admin`/`member`）
    - 新增 `user_avatar` 字段（发送者头像 URL）
3. 扩展字段：
    - 所有特有字段均以yunhu_前缀标识
    - 保留原始数据在yunhu_raw字段
    - 私聊中self.user_id表示机器人ID

### 特殊字段示例

```python
# 表单命令
{
  "type": "message",
  "detail_type": "private",
  "yunhu_command": {
    "name": "表单指令名",
    "id": "指令ID",
    "form": {
      "字段ID1": {
        "id": "字段ID1",
        "type": "input/textarea/select/radio/checkbox/switch",
        "label": "字段标签",
        "value": "字段值"
      }
    }
  }
}

# 按钮事件
{
  "type": "notice",
  "detail_type": "yunhu_button_click",
  "user_id": "点击按钮的用户ID",
  "user_nickname": "用户昵称",
  "message_id": "消息ID",
  "yunhu_button": {
    "id": "按钮ID（平台未提供时为空）",
    "value": "按钮值",
    "msg_id": "消息ID",
    "recv_id": "接收者ID",
    "recv_type": "接收者类型"
  }
}

# A2UI按钮事件
{
  "type": "notice",
  "detail_type": "yunhu_a2ui_button",
  "user_id": "操作用户ID",
  "user_nickname": "用户昵称",
  "message_id": "消息ID",
  "yunhu_a2ui": {
    "recv_id": "接收者ID",
    "recv_type": "接收者类型",
    "action_name": "操作名称",
    "source_component_id": "来源组件ID",
    "form_context": {},
    "interaction_json": "交互数据JSON字符串"
  }
}

### 按钮点击事件处理示例

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    """处理云湖通知事件

    使用通用的 on_notice() 装饰器来处理所有通知事件，
    然后通过 detail_type 区分不同类型的通知
    event.reply() 会自动通过云湖平台回复
    """
    # 检查是否是按钮点击事件
    if event.get("detail_type") == "yunhu_button_click":
        user_id = event.get_user_id()
        user_nickname = event.get_user_nickname()
        button_value = event.get("yunhu_button", {}).get("value", "")

        print(f"用户 {user_nickname}({user_id}) 点击了按钮: {button_value}")

        # 使用 event.reply() 自动回复（会根据平台自动选择正确的发送方式）
        if button_value == "confirm":
            await event.reply("你点击了确认按钮！")
        elif button_value == "cancel":
            await event.reply("操作已取消")
        else:
            await event.reply(f"收到你的选择: {button_value}")

    # 处理快捷菜单事件
    elif event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get("yunhu_menu", {}).get("id", "")
        await event.reply(f"触发了快捷菜单: {menu_id}")

    # 处理机器人设置变更
    elif event.get("detail_type") == "yunhu_bot_setting":
        settings = event.get("yunhu_setting", {})
        await event.reply(f"设置已更新: {settings}")

    # 处理A2UI按钮事件
    elif event.get("detail_type") == "yunhu_a2ui_button":
        a2ui = event.get("yunhu_a2ui", {})
        action_name = a2ui.get("action_name", "")
        form_context = a2ui.get("form_context", {})
        await event.reply(f"A2UI操作: {action_name}, 表单数据: {form_context}")
```

### 使用链式调用发送带按钮消息

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

buttons = [
    [
        {"text": "确认", "actionType": 3, "value": "confirm"},
        {"text": "取消", "actionType": 3, "value": "cancel"},
        {"text": "查看详情", "actionType": 1, "url": "http://example.com/detail"}
    ]
]

# 发送带按钮的消息到群组
await yunhu.Send.To("group", "123456").Buttons(buttons).Text("请确认以下操作")

# 发送带按钮的消息到用户私聊
await yunhu.Send.To("user", "789").Buttons(buttons).Text("请选择你的偏好设置")
```

### 发送A2UI消息

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

# 发送A2UI消息
await yunhu.Send.To("user", user_id).A2UI("A2UI交互卡片内容")
```

# 机器人设置
{
  "type": "notice",
  "detail_type": "yunhu_bot_setting",
  "group_id": "群组ID（可能为空）",
  "user_nickname": "用户昵称",
  "yunhu_setting": {
    "设置项ID": {
      "id": "设置项ID",
      "type": "input/radio/checkbox/select/switch",
      "value": "设置值"
    }
  }
}

# 快捷菜单
{
  "type": "notice",
  "detail_type": "yunhu_shortcut_menu",
  "user_id": "触发菜单的用户ID",
  "user_nickname": "用户昵称",
  "group_id": "群组ID（如果是群聊）",
  "yunhu_menu": {
    "id": "菜单ID",
    "type": "菜单类型(整数)",
    "action": "菜单动作(整数)"
  }
}
```

## Event Mixin 扩展方法

适配器注册了以下平台专有方法，仅在 `platform == "yunhu"` 时可用：

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `get_raw_event()` | `dict` | 获取云湖原始事件数据（`yunhu_raw`） |
| `get_sender_level()` | `str` | 发送者云湖原生级别（owner/administrator/member/unknown） |
| `get_sender_role()` | `str` | 发送者 OneBot12 标准 role（owner/admin/member） |
| `get_sender_title()` | `str` | 发送者头衔（标准 `title` 字段访问器，预留） |
| `get_sender_avatar()` | `str` | 发送者头像 URL |
| `get_command()` | `dict` | 指令数据（仅指令消息事件，`yunhu_command`） |
| `get_button_value()` | `str` | 按钮点击事件的 value（`yunhu_button.value`） |
| `get_a2ui_action()` | `str` | A2UI 按钮事件的 actionName |
| `get_a2ui_form_context()` | `dict` | A2UI 按钮事件的表单上下文 |
| `get_menu_id()` | `str` | 快捷菜单事件 ID（`yunhu_menu.id`） |
| `get_setting()` | `dict` | 机器人设置事件的设置数据（`yunhu_setting`） |
| `is_command_message()` | `bool` | 是否为指令消息 |
| `is_button_click()` | `bool` | 是否为按钮点击事件 |
| `is_a2ui_button()` | `bool` | 是否为 A2UI 按钮事件 |

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    if event.get("platform") != "yunhu":
        return

    if event.is_button_click():
        value = event.get_button_value()
        await event.reply(f"你点击了按钮: {value}")

    if event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get_menu_id()
```

## 扩展字段说明

- 所有特有字段均以 `yunhu_` 前缀标识，避免与标准字段冲突
- 保留原始数据在 `yunhu_raw` 字段，便于访问云湖平台的完整原始数据
- `self.user_id` 表示机器人ID（从配置中的bot_id获取）
- 表单指令通过 `yunhu_command` 字段提供结构化数据
- 按钮点击事件通过 `yunhu_button` 字段提供按钮相关信息
- A2UI按钮事件通过 `yunhu_a2ui` 字段提供A2UI交互相关信息
- 机器人设置变更通过 `yunhu_setting` 字段提供设置项数据
- 快捷菜单操作通过 `yunhu_menu` 字段提供菜单相关信息
- 表情包/贴纸消息通过 `yunhu_expression` 消息段提供贴纸数据（sticker_id、贴纸包ID、图片尺寸等）

### 表情包/贴纸消息段 (yunhu_expression)

当用户发送表情包或贴纸时，消息段类型为 `yunhu_expression`：

```json
{
  "type": "yunhu_expression",
  "data": {
    "sticker_id": "35154",
    "sticker_pack_id": "1670",
    "expression_id": "0",
    "image_name": "sticker/fabb9077f2ba302402ea871cab3686ad7a3fc52c.gif",
    "width": 500,
    "height": 500
  }
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `sticker_id` | string | 贴纸唯一标识 |
| `sticker_pack_id` | string | 贴纸包ID |
| `expression_id` | string | 表情ID |
| `image_name` | string | 表情图片文件路径 |
| `width` | int | 图片宽度（可选） |
| `height` | int | 图片高度（可选） |

使用示例：
```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event.get_platform() == "yunhu":
        for segment in event.get("message", []):
            if segment.get("type") == "yunhu_expression":
                data = segment["data"]
                print(f"收到表情包: sticker_id={data['sticker_id']}, 包ID={data['sticker_pack_id']}")
```

---

## 多Bot配置

### 配置说明

云湖适配器支持同时配置和运行多个云湖机器人账户。

```toml
# config.toml
[Yunhu_Adapter.accounts.bot1]
token = "your_bot1_token"  # 机器人token（必填）
mode = "ws"  # 接收模式（可选，默认为"ws"，可选值："ws"、"webhook"）
webhook_path = "/webhook/bot1"  # Webhook路径（可选，默认为"/webhook"）
enabled = true  # 是否启用（可选，默认为true）

[Yunhu_Adapter.accounts.bot2]
token = "your_bot2_token"  # 第二个机器人的token
webhook_path = "/webhook/bot2"  # 独立的webhook路径
enabled = true
```

**配置项说明：**
- `token`：云湖平台提供的API token（必填）
- `mode`：接收模式（可选，默认为 `"ws"`，可选值 `"ws"`、`"webhook"`）
- `webhook_path`：接收云湖事件的HTTP路径（可选，默认为"/webhook"，仅 webhook 模式使用）
- `enabled`：是否启用该账户（可选，默认为true）

**重要提示：**
1. 云湖平台的机器人ID在**运行时自动检测**，无需在配置中指定
2. webhook 模式下每个bot都应该有独立的`webhook_path`，以便接收各自的webhook事件
3. 在云湖平台配置webhook时，请为每个bot配置对应的URL，例如：
   - Bot1: `https://your-domain.com/webhook/bot1`
   - Bot2: `https://your-domain.com/webhook/bot2`

### 使用Send DSL指定Bot

可以通过`Using()`方法指定使用哪个bot发送消息。该方法支持两种参数：
- **账户名**：配置中的 bot 名称（如 `bot1`, `bot2`）
- **bot_id**：配置中的 `bot_id` 值

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# 使用账户名发送消息
await yunhu.Send.Using("bot1").To("user", "user123").Text("Hello from bot1!")

# 使用 bot_id 发送消息（自动匹配对应账户）
await yunhu.Send.Using("30535459").To("group", "group456").Text("Hello from bot!")

# 不指定时使用第一个启用的bot
await yunhu.Send.To("user", "user123").Text("Hello from default bot!")
```

> **提示：** 使用 `bot_id` 时，系统会自动查找配置中匹配的账户。这在处理事件回复时特别有用，可以直接使用 `event["self"]["user_id"]` 来回复同一账户。

### 事件中的Bot标识

接收到的事件会自动包含对应的`bot_id`信息（4.6.2 起同时注入内部账户名 `self.account_id`）：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "yunhu":
        # 获取触发事件的机器人ID
        bot_id = event["self"]["user_id"]
        account_id = event["self"].get("account_id", "")  # 内部账户名（如 bot1）
        print(f"消息来自Bot: {bot_id}（账户: {account_id}）")

        # 4.6.2 起 event.reply() 自动路由到受理账户，直接回复即可
        await event.reply("回复消息")

        # 仍可显式指定账户发送
        yunhu = adapter.get("yunhu")
        await yunhu.Send.Using(bot_id).To(
            event["detail_type"],
            event["user_id"] if event["detail_type"] == "private" else event["group_id"]
        ).Text("回复消息")
```

> **提示**：`call_api` 支持双兼容账户字段：`account_id`（标准名）与 `_account_id`（旧名），框架 ApiDSL 的 `Using()` 与事件账户兜底（`send_context`）均自动适配。

### 日志信息

适配器会在日志中自动包含 `bot_id` 信息，便于调试和追踪：

```
[INFO] [yunhu] [bot:30535459] 收到来自用户 user123 的私聊消息
[INFO] [yunhu] [bot:12345678] 消息发送成功，message_id: abc123
```

### 管理接口

```python
# 获取所有账户信息
bots = yunhu.bots

# 检查账户是否启用
bot_status = {
    bot_name: bot_config.enabled
    for bot_name, bot_config in yunhu.bots.items()
}

# 动态启用/禁用账户（需要重启适配器）
yunhu.bots["bot1"].enabled = False
```

### 旧配置兼容

旧版 `[Yunhu_Adapter.bots.*]` 配置（含 `bot_id` 字段）会自动迁移到 `accounts` 格式（`bot_id` 已改为运行时自动检测，配置中的值会被忽略）；建议尽快迁移到新格式。



### 云湖用户端适配

# 云湖用户平台特性文档

YunhuUserAdapter 是基于云湖用户账户协议构建的适配器，通过用户邮箱账户登录，使用 WebSocket 接收事件，提供统一的事件处理和消息操作接口。

---

## 文档信息

- 对应模块版本: 4.7.0
- 维护者: wsu2059
- 最后更新: 2026-12-13

## 基本信息

- 平台简介：云湖（Yunhu）是一个企业级即时通讯平台，本适配器通过**用户账户**（而非机器人账户）与之交互
- 适配器名称：YunhuUserAdapter
- 多账户支持：支持通过账户名识别并配置多个用户账户
- 链式修饰支持：支持 `.Reply()` 等链式修饰方法
- OneBot12兼容：支持发送 OneBot12 格式消息
- 通信方式：通过邮箱登录获取 token，使用 WebSocket 接收事件，HTTP + Protobuf 协议发送消息
- 会话类型：支持私聊（user）、群聊（group）、机器人会话（chat_type=3，4.6.1 起映射为 `private`）

## v4.7.0 协议与契约升级

- **请求体对齐 yhchatAPI 文档**：`friend/apply` → `{chatId, chatType, remark}`；`agree-apply`/`ignore-apply` → `{id, agree/ignore}`；`delete-friend` → `{chatId, chatType}`；`group/invite` 逐成员 `{chatId, chatType, groupId}`；`gag-member` → `gag`
- **好友申请 request_id**：合成事件的 `request_id` 改为平台申请 ID（兼容按申请方 user_id 解析），`Request.accept/reject` 端到端可用
- **WS 登录平台**：取值归一化（`mac`→`macos`、`web`→`Web`，新增 `fuchsia`）
- **WS 事件扩展**：`blocked_message`、`bot_board_message_dismiss`、`invite_apply`、`live_*`、`risk_warning`、`group_live_invite_add`、通用信令（new/bye/offer/answer/candidate/leave/keepalive）
- **消息字段**：入站 @（Content `at` 字段）、`post_image_url`、`video_duration`、`live_*`；发送响应补充 `sequence` / `live_join_token`
- **标准动作**：新增 `get_user_info`、`get_friend_list`、`get_group_list`、`get_group_member_info`、`set_group_name`、`upload_file`、`get_file`；`get_group_info` / `get_group_member_list` 返回归一化 data
- **端点扩展**：消息删除/转发/A2UI 提交/图片列表/下载记录、群标签全套、群消息类型限制/编辑群信息/移除机器人/同意进群/指令列表/语音房间、会话已读/排序/删除、好友免打扰/删除申请、在线设备/下线设备/退出登录/个人资料/好友备注/封禁申诉

## v5 范式更新（4.2.0）

- **BaseConverter 继承**；**spawn_background 任务归属**（WS 监听任务）
- **用户API全集**（基于 yhchatAPI full.proto / v1 端点，protobuf over HTTP）：
  - 用户：get_user / edit_nickname / edit_avatar
  - 好友：通讯录 / 申请列表 / 申请 / 同意 / 忽略 / 删除
  - 群组：群信息 / 成员列表 / 创建 / 解散 / 邀请 / 移出 / 禁言 / 机器人列表
  - 会话：会话列表；消息：列表 / 撤回 / 按钮上报
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志

## 已对接平台功能清单

### 事件接收（WebSocket，protobuf 编码）

| WS cmd | 事件 | 说明 |
|--------|------|------|
| `push_message` | `message` | 私聊/群聊/Bot 会话消息（文本/HTML/Markdown/图片/视频/语音/文件/表情/表单/文章/贴纸/按钮/A2UI） |
| `blocked_message` | `notice` (`yunhu_user_blocked_message`) | 被拦截/封禁消息推送 |
| `edit_message` | `notice` (`message_edit`) | 消息编辑通知 |
| `file_send_message` | `notice` (`yunhu_user_file_send`) | 超级文件分享（官方 FileSend 结构） |
| `bot_board_message` | `notice` (`yunhu_user_bot_board`) | 机器人公告看板（action=set） |
| `bot_board_message_dismiss` | `notice` (`yunhu_user_bot_board`) | 机器人看板撤销（action=dismiss） |
| `invite_apply` | `notice` (`yunhu_user_invite_apply`) | 有人邀请我（仅状态） |
| `live_*` | `notice` (`yunhu_user_live`) | 音视频通话事件 |
| `risk_warning` | `notice` (`yunhu_user_risk_warning`) | 风险警告 |
| `group_live_invite_add` | `notice` (`yunhu_user_live_invite`) | 群语音邀请 |
| `new`/`bye`/`offer`/`answer`/`candidate`/`leave`/`keepalive` | `notice` (`yunhu_user_signal`) | 通用信令 |

### Api DSL 方法对照（ YunhuHTTPClient → 用户API v1 端点 ）

| 分类 | Api 方法 | 端点 | 说明 |
|------|---------|------|------|
| 账户 | `get_self_info()` | `/user/info` | 登录用户信息（昵称/头像/user_id） |
| 用户 | `get_user(user_id)` | `/user/get-user` | 用户详细信息 |
| 用户 | `edit_nickname(nickname)` | `/user/edit-nickname` | 修改自己昵称 |
| 用户 | `edit_avatar(url)` | `/user/edit-avatar` | 修改自己头像 |
| 好友 | `get_friend_address_book(md5)` | `/friend/address-book-list` | 通讯录（游标翻页） |
| 好友 | `get_friend_requests()` | `/friend/request-list` | 好友/加群申请列表 |
| 好友 | `get_friend_list()` | `/friend/address-book-list` | 标准动作：好友列表（chat_type=1） |
| 好友 | `friend_apply(user_id, desc, chat_type=1)` | `/friend/apply` | 申请添加（chatId/chatType/remark） |
| 好友 | `friend_agree_apply(id)` / `friend_handle_apply(id, agree)` | `/friend/agree-apply` | 处理申请（按申请 ID；兼容 user_id 解析） |
| 好友 | `friend_ignore_apply(id)` / `friend_ignore_apply_by_id(id)` | `/friend/ignore-apply` | 忽略申请 |
| 好友 | `friend_delete(user_id, chat_type=1)` | `/friend/delete-friend` | 删除好友/群/机器人 |
| 好友 | `friend_no_notify(chat_id, no_notify)` | `/friend/no-notify` | 会话免打扰 |
| 好友 | `friend_delete_request(id)` | `/friend/delete-request` | 删除申请记录 |
| 群组 | `get_group_info(group_id)` | `/group/info` | 群组信息（归一化 data） |
| 群组 | `get_group_list()` | `/friend/address-book-list` | 标准动作：群列表（chat_type=2） |
| 群组 | `get_group_member_list(group_id, keywords)` | `/group/list-member` | 群成员列表（归一化 data） |
| 群组 | `get_group_member_info(group_id, user_id)` | `/group/list-member` | 标准动作：单个群成员 |
| 群组 | `create_group(name, ...)` | `/group/create-group` | 创建群组 |
| 群组 | `dismiss_group(group_id)` | `/group/dismiss-group` | 解散群组 |
| 群组 | `edit_group(group_id, **fields)` | `/group/edit-group` | 编辑群信息（覆盖式） |
| 群组 | `set_group_name(group_id, name)` | `/group/edit-group` | 标准动作：读资料后合并写入 |
| 群组 | `group_invite(group_id, user_ids, chat_type=1)` | `/group/invite` | 邀请进群（逐成员调用） |
| 群组 | `group_remove_member(group_id, user_id)` | `/group/remove-member` | 移出群成员 |
| 群组 | `group_gag_member(group_id, user_id, 秒)` | `/group/gag-member` | 禁言群成员（字段 `gag`） |
| 群组 | `group_remove_bot(group_id, bot_id)` | `/group/remove-bot` | 移除群内机器人 |
| 群组 | `group_agree_invite(id, agree)` | `/group/agree-invite` | 同意进群申请/机器人进群 |
| 群组 | `group_msg_type_limit(group_id, types)` | `/group/msg-type-limit` | 消息类型限制（数字 ID） |
| 群组 | `get_group_instruction_list(group_id)` | `/group/instruction-list` | 群指令列表 |
| 群组 | `get_group_live_room(group_id)` | `/group/live-room` | 群语音房间 |
| 群组 | `get_group_bot_list(group_id)` | `/group/bot-list` | 群内机器人列表 |
| 会话 | `get_conversation_list(md5)` | `/conversation/list` | 会话列表（游标翻页） |
| 会话 | `dismiss_conversation(chat_id)` / `sort_conversation(user_id)` / `remove_conversation(chat_id)` | `/conversation/*` | 已读/排序/删除 |
| 消息 | `get_message_list(chat_id, chat_type, ...)` | `/msg/list-message` | 消息列表（多种翻页变体见 HTTP 客户端） |
| 消息 | `delete_message(msg_id, chat_id, chat_type)` | `/msg/recall-msg` | 撤回消息（批量撤回见 HTTP 客户端） |
| 消息 | `msg_delete(chat_id, chat_type, msg_id)` | `/msg/delete` | 删除消息（长按删除） |
| 消息 | `msg_forward(msg_id, chat_type, targets)` | `/msg/msg-forward` | 转发消息 |
| 消息 | `a2ui_form_report(...)` | `/msg/a2ui-form-report` | A2UI 表单提交 |
| 消息 | `get_pic_list(...)` | `/msg/pic-list-message-by-mid-seq` | 消息列表内图片 |
| 消息 | `file_download_record(msg_id, path)` | `/msg/file-download-record` | 文件下载记录 |
| 消息 | `button_report(...)` | `/msg/button-report` | 按钮点击上报 |
| 群标签 | `group_tag_list/create/edit/delete/relate/relate_cancel/members` | `/group-tag/*` | 群标签全套 |
| 用户 | `get_online_devices()` / `device_offline(id)` / `logout(id)` | `/user/clients` 等 | 在线设备/下线/退出登录 |
| 用户 | `get_own_profile()` / `save_own_profile(**fields)` | `/user/get-user-data` 等 | 个人资料 |
| 用户 | `save_user_remarks(...)` / `ban_appeal(...)` | `/user/save-user-remarks` 等 | 好友备注/封禁申诉 |
| 文件 | `upload_file(*, type, name, ...)` / `get_file(file_id)` | `/misc/qiniu-*` 等 | 标准文件动作（上传到七牛；下载仅支持 URL） |
| 元动作 | `get_status` / `get_version` / `get_supported_actions` | - | 运行状态/版本/支持动作 |

### 标准动作（OneBot12）

已实现：`get_self_info` / `get_user_info` / `get_friend_list` / `get_group_info` / `get_group_list` / `get_group_member_info` / `get_group_member_list` / `set_group_name` / `delete_message`（需 chat_id + chat_type）/ `upload_file` / `get_file` / `get_status` / `get_version` / `get_supported_actions`；`send_message` 经 Send DSL。

### 尚未对接（按需扩展）

- 用户：验证码登录、勋章、金豆记录、绑定手机/邮箱、通知设置、注销账号、推荐/搜索/分享
- 群组：分类/推荐、编辑我的群昵称/群口令、入群自动审批、群文件限制、群事件 SSE（框架 HTTP 客户端为缓冲读取，暂不提供流式监听）
- 会话：置顶（sticky）接口、添加/删除群 WebDAV 挂载
- 消息：群语音/直播细节（live add/close/hang_up）、文章（community）全套
- 客户端内部：coin/vip/captcha/check/mount-setting/report 等

> 扩展方式：在 `YunhuHTTPClient` 中按既有模式追加方法（`_proto_request` / `_json_request` 通用封装），再在 `Api` 类暴露即可。端点与消息定义参考 `yhchatAPI/src/api/v1/*.md` 与 `yhchatAPI/src/full.proto`。

### 用户API示例

```python
from ErisPulse import sdk
yunhu_user = sdk.adapter.get("yunhu_user")

result = await yunhu_user.Api.get_self_info()
result = await yunhu_user.Api.get_friend_requests()          # 好友申请列表
await yunhu_user.Api.friend_agree_apply(user_id)             # 同意好友申请
result = await yunhu_user.Api.get_group_member_list(group_id)
result = await yunhu_user.Api.get_conversation_list()        # 会话列表
await yunhu_user.Api.delete_message(msg_id, chat_id, chat_type)  # 撤回
```

## 好友申请处理（4.6.0 新增）

云湖用户端 WebSocket **不推送好友申请事件**，适配器默认开启轮询拉取申请列表并合成标准请求事件（遵循 [请求操作规范](../standards/request-action-spec.md)）：

- **账户配置**：`poll_friend_requests = true`（默认开启）、`poll_interval = 60`（轮询间隔秒，最小 5 秒）；设为 `false` 可关闭轮询
- **轮询逻辑**：按间隔拉取 `/friend/request-list`，diff 出**新增申请**后合成标准 request 事件：
  - `type="request"`、`detail_type="friend"`
  - `request_id` = **平台申请 ID**（兼容按申请方 user_id 解析）
  - `user_id` = 申请方 user_id；`user_nickname` / `comment` 来自申请资料，原始条目保留在 `yunhu_user_raw`
- **事件去重**：已处理的申请不会重复产出事件

### 模块侧审批（事件方式）

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    if event.get("platform") != "yunhu_user":
        return

    applicant = event.get("user_id")
    nickname = event.get("user_nickname", "")
    comment = event.get("comment", "")
    print(f"好友申请: {nickname}({applicant}) 附言: {comment}")

    # 同意好友申请（accept = 同意好友）
    await event.approve()
    # 或忽略申请（reject = 忽略）
    # await event.reject()
```

### 直接调用适配器（Request DSL）

```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

# request_id 即申请方 user_id
await yunhu_user.Request("申请人user_id").accept()   # accept = 同意好友
await yunhu_user.Request("申请人user_id").reject()   # reject = 忽略申请

# 多账户：指定账户审批
await yunhu_user.Request("申请人user_id").Using("default").accept()
```

> `accept()` 内部调用 `/friend/agree-apply`，`reject()` 调用 `/friend/ignore-apply`；两者均返回标准响应（`status` / `retcode` / `message` / `yunhu_user_raw`）。

## 标准化对齐（4.6.1）

响应结构与错误码遵循 [API 响应规范](../standards/api-response.md)。

### 标准响应

Api DSL 20 个方法统一返回标准响应：`status` / `retcode` / `data` / `message_id` / `message`，平台原始数据同时位于 `data` 与顶层 `yunhu_user_raw`。`get_self_info` 的原始数据移至响应顶层 `yunhu_user_raw`。

### 错误码规范

| retcode | 含义 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 网络错误 | HTTP/WS 连接类异常 |
| 34100 | 平台失败 | 云湖用户端返回失败；原始响应保留在 `yunhu_user_raw` |
| 10002 | 不支持 | 平台无对应能力的标准动作 |
| 10003 | 参数错误 | 缺少 request_id、无可用账户等 |

### 事件字段修正

- **`chat_type=3`（机器人会话）映射为 `private`**（原 `"bot"` 非标准接收类型；原始 chat_type 保留在 `yunhu_user_raw`）
- **`edit_message` 事件 id 加 `edit:` 前缀**：不再与 create 事件产生相同 id 而被下游去重吞掉
- **`message_id` 始终存在**：缺失时空串兜底
- **事件 `time` 使用消息自身时间戳**（秒级），不再统一取适配器处理时刻

### 账户与多账户

- `call_api` 支持双兼容账户字段：`account_id`（标准名）/ `_account_id`（旧名），框架 ApiDSL（`Api.Using(...)`）自动适配
- `Send` 读取 `send_context`（事件账户兜底）：从事件上下文调用 `Send` 时默认回落到来源账户
- 事件回复建议直接使用 `event.reply()`，自动路由到受理账户

---

## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

await yunhu_user.Send.To("user", user_id).Text("Hello World!")
```

支持的发送类型包括：
- `.Text(text: str, buttons: Optional[List] = None)`：发送纯文本消息。
- `.Html(html: str, buttons: Optional[List] = None)`：发送HTML格式消息。
- `.Markdown(markdown: str, buttons: Optional[List] = None)`：发送Markdown格式消息。
- `.MergeForward(nodes, title="合并聊天记录")`：发送合并转发消息（渲染为 `<details>` 折叠 HTML 卡片，msg_type=8 HTML 通道发出）。
- `.Image(file: Union[str, bytes], buttons: Optional[List] = None)`：发送图片消息，支持URL、本地路径或二进制数据。
- `.Video(file: Union[str, bytes], buttons: Optional[List] = None)`：发送视频消息，支持URL、本地路径或二进制数据。
- `.Audio(file: Union[str, bytes], buttons: Optional[List] = None)`：发送语音消息，支持URL、本地路径或二进制数据，自动检测音频时长。
- `.Voice(file: Union[str, bytes], buttons: Optional[List] = None)`：`.Audio()` 的别名。
- `.File(file: Union[str, bytes], file_name: Optional[str] = None, buttons: Optional[List] = None)`：发送文件消息，支持URL、本地路径或二进制数据。
- `.Face(file: Union[str, bytes], buttons: Optional[List] = None)`：发送表情/贴纸消息，支持贴纸ID、贴纸URL或二进制图片数据。
- `.A2ui(a2ui_data: Union[str, Dict, List], buttons: Optional[List] = None)`：发送A2UI消息（消息类型14），A2UI JSON 数据会填入 text 字段发送。
- `.Edit(msg_id: str, text: str, content_type: str = "text")`：编辑已有消息。
- `.Recall(msg_id: str)`：撤回消息。
- `.Raw_ob12(message: Union[List, Dict])`：发送 OneBot12 格式消息。

### 媒体文件处理

所有媒体类型（图片、视频、音频、文件）支持以下输入方式：
- **URL**：`"https://example.com/image.jpg"` — 自动下载后上传
- **本地路径**：`"/path/to/file.jpg"` — 自动读取后上传
- **二进制数据**：`open("file.jpg", "rb").read()` — 直接上传

媒体文件会自动上传到七牛云存储，支持以下特性：
- 自动通过 `filetype` 库检测文件类型和 MIME
- 自动计算文件大小
- 音频文件自动检测时长（支持 MP3、MP4/M4A 格式）

### 按钮参数说明

`buttons` 参数是一个嵌套列表，表示按钮的布局和功能。每个按钮对象包含以下字段：

| 字段         | 类型   | 是否必填 | 说明                                                                 |
|--------------|--------|----------|----------------------------------------------------------------------|
| `text`       | string | 是       | 按钮上的文字                                                         |
| `actionType` | int    | 是       | 动作类型：<br>`1`: 跳转 URL<br>`2`: 复制<br>`3`: 点击汇报            |
| `url`        | string | 否       | 当 `actionType=1` 时使用，表示跳转的目标 URL                         |
| `value`      | string | 否       | 当 `actionType=2` 时，该值会复制到剪贴板<br>当 `actionType=3` 时，该值会发送给订阅端 |

示例：
```python
buttons = [
    [
        {"text": "复制", "actionType": 2, "value": "xxxx"},
        {"text": "点击跳转", "actionType": 1, "url": "http://www.baidu.com"},
        {"text": "汇报事件", "actionType": 3, "value": "xxxxx"}
    ]
]
await yunhu_user.Send.To("user", user_id).Buttons(buttons).Text("带按钮的消息")
```

### 链式修饰方法（可组合使用）

链式修饰方法返回 `self`，支持链式调用，必须在最终发送方法前调用：

- `.Reply(message_id: str)`：回复指定消息。
- `.At(user_id: str)`：@指定用户（文本形式 @user_id）。
- `.AtAll()`：@所有人（伪@全体，发送 @all 文本）。
- `.Buttons(buttons: List)`：添加按钮。

> **注意：** 因为用户账户较为特殊，即便不是管理员也可以 @全体，但这里的 `AtAll()` 只会发送一个艾特全体的文本，是一个伪@全体。

### 链式调用示例

```python
# 基础发送
await yunhu_user.Send.To("user", user_id).Text("Hello")

# 回复消息
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Text("回复消息")

# 回复 + 按钮
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Buttons(buttons).Text("带回复和按钮的消息")

# 指定账户 + 回复 + 按钮
await yunhu_user.Send.Using("default").To("group", group_id).Reply(msg_id).Buttons(buttons).Text("完整链式调用")
```

### OneBot12消息支持

适配器支持发送 OneBot12 格式的消息，便于跨平台消息兼容：

- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息。

```python
# 发送 OneBot12 格式消息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await yunhu_user.Send.To("user", user_id).Raw_ob12(ob12_msg)

# 配合链式修饰
ob12_msg = [{"type": "text", "data": {"text": "回复消息"}}]
await yunhu_user.Send.To("group", group_id).Reply(msg_id).Raw_ob12(ob12_msg)
```

Raw_ob12 支持自动将混合消息段分组处理：
- `text`、`mention` 类型可合并为一组发送
- `image`、`video`、`audio`、`file`、`face`、`markdown`、`html`、`a2ui` 等类型各自独立成组
- `reply` 类型可附加到任何组

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",           // 执行状态
    "retcode": 0,             // 返回码
    "data": {...},            // 响应数据
    "message_id": "123456",   // 消息ID
    "message": "",            // 错误信息
    "yunhu_user_raw": {...}   // 原始响应数据
}
```

## 特有事件类型

需要 `platform == "yunhu_user"` 检测再使用本平台特性

### 核心差异点

1. 特有事件类型：
    - 超级文件分享：`yunhu_user_file_send`
    - 机器人公告看板：`yunhu_user_bot_board`
    - 消息编辑通知：`message_edit`
    - 消息删除通知：`message_delete`（撤回）
2. 特有消息段类型：
    - 表单消息段：`yunhu_user_form`
    - 文章消息段：`yunhu_user_post`
    - 贴纸消息段：`yunhu_user_sticker`
    - 按钮消息段：`yunhu_user_button`
    - A2UI 消息段：`a2ui`
3. 扩展字段：
    - 所有特有字段均以 `yunhu_user_` 前缀标识
    - 保留原始数据在 `yunhu_user_raw` 字段
    - 原始事件类型记录在 `yunhu_user_raw_type` 字段
    - 私聊中 `self.user_id` 表示当前登录用户ID

### 支持的原始事件类型

| 原始事件类型 | OneBot12 类型 | 说明 |
|-------------|--------------|------|
| `push_message` | `message` | 推送消息（私聊、群聊、Bot 会话） |
| `edit_message` | `notice` (`message_edit`) | 消息编辑事件 |
| `file_send_message` | `notice` (`yunhu_user_file_send`) | 超级文件分享事件 |
| `bot_board_message` | `notice` (`yunhu_user_bot_board`) | 机器人公告看板事件 |

> 其他事件类型（如 `heartbeat_ack`、`draft_input`、`stream_message` 等）会被忽略。

### OneBot12 支持的 detail_type

| OneBot12 detail_type | 云湖 chat_type | 说明 |
|---------------------|---------------|------|
| `private` | 1 | 私聊消息 |
| `group` | 2 | 群聊消息 |
| `private` | 3 | 机器人会话（4.6.1 起映射为 `private`，原 `"bot"` 非标准；原始 chat_type 保留在 `yunhu_user_raw`） |

### 消息事件示例

```python
{
    "id": "event_id",
    "time": 1234567890,
    "type": "message",
    "detail_type": "group",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "message": [
        {"type": "text", "data": {"text": "消息内容"}}
    ],
    "alt_message": "消息内容",
    "user_id": "sender_user_id",
    "user_nickname": "发送者昵称",
    "group_id": "group_id",
    "message_id": "msg_id",
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "push_message"
}
```

### 消息编辑通知示例

```python
{
    "type": "notice",
    "detail_type": "message_edit",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "message_id": "msg_id",
    "user_id": "sender_user_id",
    "user_nickname": "发送者昵称",
    "edit_time": 1234567890,
    "group_id": "group_id",
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "edit_message"
}
```

### 超级文件分享事件示例

```python
{
    "type": "notice",
    "detail_type": "yunhu_user_file_send",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "user_id": "send_user_id",
    "user_nickname": "",
    "yunhu_user_file_send": {
        "send_user_id": "发送者ID",
        "user_id": "接收用户ID",
        "send_type": "发送类型",
        "data": "文件数据"
    },
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "file_send_message"
}
```

### 机器人公告看板事件示例

```python
{
    "type": "notice",
    "detail_type": "yunhu_user_bot_board",
    "platform": "yunhu_user",
    "self": {
        "platform": "yunhu_user",
        "user_id": "your_user_id"
    },
    "bot_id": "bot_id",
    "bot_name": "机器人名称",
    "yunhu_user_bot_board": {
        "bot_id": "bot_id",
        "chat_id": "chat_id",
        "chat_type": 1,
        "content": "公告内容",
        "content_type": 1,
        "last_update_time": 1234567890
    },
    "yunhu_user_raw": {...},
    "yunhu_user_raw_type": "bot_board_message"
}
```

### 事件处理示例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_yunhu_user_message(event):
    """处理云湖用户消息"""
    if event.get("platform") != "yunhu_user":
        return
    
    user_id = event.get("user_id", "")
    user_nickname = event.get("user_nickname", "")
    alt_message = event.get("alt_message", "")
    
    print(f"用户 {user_nickname}({user_id}): {alt_message}")
    
    # 检查消息段中的特有类型
    for segment in event.get("message", []):
        seg_type = segment.get("type", "")
        
        if seg_type == "yunhu_user_form":
            form_data = segment["data"]["form"]
            print(f"收到表单消息: {form_data}")
        
        elif seg_type == "yunhu_user_post":
            post_data = segment["data"]
            print(f"收到文章消息: {post_data.get('post_title', '')}")
        
        elif seg_type == "yunhu_user_sticker":
            sticker_url = segment["data"]["file_id"]
            print(f"收到贴纸消息: {sticker_url}")
        
        elif seg_type == "yunhu_user_button":
            buttons = segment["data"]["buttons"]
            print(f"消息包含按钮: {buttons}")
        
        elif seg_type == "a2ui":
            a2ui_data = segment["data"]["a2ui"]
            print(f"收到A2UI消息: {a2ui_data}")
    
    # 使用 event.reply() 自动回复
    await event.reply(f"Echo: {alt_message}")

@notice.on_notice()
async def handle_yunhu_user_notice(event):
    """处理云湖用户通知事件"""
    if event.get("platform") != "yunhu_user":
        return
    
    detail_type = event.get("detail_type", "")
    
    if detail_type == "message_edit":
        message_id = event.get("message_id", "")
        user_nickname = event.get("user_nickname", "")
        edit_time = event.get("edit_time", 0)
        print(f"用户 {user_nickname} 编辑了消息 {message_id}")
    
    elif detail_type == "yunhu_user_file_send":
        file_data = event.get("yunhu_user_file_send", {})
        print(f"收到超级文件分享: {file_data}")
    
    elif detail_type == "yunhu_user_bot_board":
        board_data = event.get("yunhu_user_bot_board", {})
        bot_name = event.get("bot_name", "")
        print(f"机器人 {bot_name} 发布了公告: {board_data.get('content', '')}")
```

## 扩展字段说明

- 所有特有字段均以 `yunhu_user_` 前缀标识，避免与标准字段冲突
- 保留原始数据在 `yunhu_user_raw` 字段，便于访问云湖平台的完整原始数据
- 原始事件类型记录在 `yunhu_user_raw_type` 字段（如 `push_message`、`edit_message` 等）
- `self.user_id` 表示当前登录用户ID（从登录响应中获取）
- 超级文件分享通过 `yunhu_user_file_send` 字段提供文件分享数据
- 机器人公告看板通过 `yunhu_user_bot_board` 字段提供公告数据

### 特有消息段类型

#### 表单消息段 (yunhu_user_form)

当 content_type 为 5 时，消息段类型为 `yunhu_user_form`：

```json
{
    "type": "yunhu_user_form",
    "data": {
        "form": "表单数据"
    }
}
```

#### 文章消息段 (yunhu_user_post)

当 content_type 为 6 时，消息段类型为 `yunhu_user_post`：

```json
{
    "type": "yunhu_user_post",
    "data": {
        "post_id": "文章ID",
        "post_title": "文章标题",
        "post_content": "文章内容"
    }
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `post_id` | string | 文章唯一标识 |
| `post_title` | string | 文章标题 |
| `post_content` | string | 文章内容 |

#### 贴纸消息段 (yunhu_user_sticker)

当 content_type 为 7 时，消息段类型为 `yunhu_user_sticker`：

```json
{
    "type": "yunhu_user_sticker",
    "data": {
        "file_id": "贴纸图片URL"
    }
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `file_id` | string | 贴纸图片URL |

#### 按钮消息段 (yunhu_user_button)

消息中包含按钮时，会附加 `yunhu_user_button` 消息段：

```json
{
    "type": "yunhu_user_button",
    "data": {
        "buttons": [[{"text": "按钮文字", "actionType": 3, "value": "值"}]]
    }
}
```

#### A2UI 消息段 (a2ui)

当 content_type 为 14 时，消息段类型为 `a2ui`：

```json
{
    "type": "a2ui",
    "data": {
        "a2ui": "A2UI JSON数据"
    }
}
```

---

## 多账户配置

### 配置说明

YunhuUserAdapter 支持同时配置和运行多个用户账户。

```toml
# config.toml
[YunhuUserAdapter]
ws_reconnect_interval = 30  # WebSocket重连间隔（秒）
ws_timeout = 70             # WebSocket超时时间（秒）

[YunhuUserAdapter.accounts.default]
email = "user1@example.com"  # 用户邮箱（必填）
password = "password1"       # 用户密码（必填）
platform = "windows"         # 登录平台（可选，默认windows）
device_id = ""               # 设备ID（可选，不填自动生成）
poll_friend_requests = true  # 轮询好友申请（可选，默认true）
poll_interval = 60           # 好友申请轮询间隔（秒，可选，默认60）
enabled = true               # 是否启用（可选，默认为true）

[YunhuUserAdapter.accounts.account2]
email = "user2@example.com"
password = "password2"
platform = "android"
device_id = "fixed_device_id_2"
enabled = true
```

**配置项说明：**
- `email`：用户邮箱（必填），用于登录云湖平台
- `password`：用户密码（必填）
- `platform`：登录平台标识（可选，默认为 `windows`），可选值：`windows`、`macos`、`linux`、`ios`、`android`
- `device_id`：设备ID（可选，不填自动生成），建议填写固定值以保持会话一致性
- `poll_friend_requests`：是否轮询好友申请（可选，默认 `true`；见「好友申请处理」）
- `poll_interval`：好友申请轮询间隔（秒，可选，默认 60，最小 5）
- `enabled`：是否启用该账户（可选，默认为 `true`）

**适配器级别配置：**
- `ws_reconnect_interval`：WebSocket 重连间隔（秒，默认 30）
- `ws_timeout`：WebSocket 超时时间（秒，默认 70）

**重要提示：**
1. 适配器使用邮箱登录方式获取 token，登录后通过 WebSocket 接收事件
2. WebSocket 连接断开后会自动重连，最多重试 3 次
3. 建议为每个账户设置固定的 `device_id`，以保持会话一致性
4. 未修改的模板账户（默认邮箱和密码）会被自动跳过

### 使用Send DSL指定账户

可以通过 `Using()` 方法指定使用哪个账户发送消息。该方法支持两种参数：
- **账户名**：配置中的账户名称（如 `default`、`account2`）
- **user_id**：登录后获取的用户 ID

```python
from ErisPulse.Core import adapter
yunhu_user = adapter.get("yunhu_user")

# 使用账户名发送消息
await yunhu_user.Send.Using("default").To("user", "user123").Text("Hello from account1!")

# 使用 user_id 发送消息（自动匹配对应账户）
await yunhu_user.Send.Using("user_id_here").To("group", "group456").Text("Hello from user!")

# 不指定时使用第一个启用的账户
await yunhu_user.Send.To("user", "user123").Text("Hello from default account!")
```

> **提示：** 使用 `user_id` 时，系统会自动查找配置中匹配的账户。这在处理事件回复时特别有用，可以直接使用 `event["self"]["user_id"]` 来回复同一账户。

### 事件中的账户标识

接收到的事件会自动包含对应的用户ID信息：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "yunhu_user":
        # 获取当前登录用户ID
        my_user_id = event["self"]["user_id"]
        print(f"消息来自账户: {my_user_id}")
        
        # 使用相同账户回复消息
        yunhu_user = adapter.get("yunhu_user")
        await yunhu_user.Send.Using(my_user_id).To(
            event["detail_type"],
            event["user_id"] if event["detail_type"] == "private" else event["group_id"]
        ).Text("回复消息")
```

### 日志信息

适配器会在日志中自动包含账户信息，便于调试和追踪：

```
[INFO] 账户 default (user1@example.com) 登录成功，用户ID: 12345678
[INFO] 账户 default WebSocket 监听任务已启动
[INFO] 账户 account2 (user2@example.com) 登录成功，用户ID: 87654321
```

### 管理接口

```python
# 获取所有账户信息
accounts = yunhu_user.accounts
# 返回格式: {"default": {"name": "default", "email": "...", "token": "...", "user_id": "...", ...}, ...}

# 检查账户是否启用
for account_name, account_config in yunhu_user._account_configs.items():
    print(f"{account_name}: enabled={account_config.enabled}")

# 通过账户名获取 HTTP 客户端
http_client = yunhu_user._get_http_client("default")

# 通过 user_id 查找账户
account_name = yunhu_user._get_account_by_user_id("12345678")
```

## API 调用

适配器提供 `call_api` 方法，支持直接调用平台 API：

```python
# 发送消息
result = await yunhu_user.call_api("/send", 
    target_type="group", 
    target_id="group_id",
    account_id="default",
    message={"text": "Hello", "msg_type": 1}
)

# 编辑消息
result = await yunhu_user.call_api("/edit",
    target_type="group",
    target_id="group_id",
    msg_id="msg_id",
    text="新内容",
    content_type="text"
)

# 撤回消息
result = await yunhu_user.call_api("/recall",
    target_type="group",
    target_id="group_id",
    msg_id="msg_id"
)

# 批量撤回消息
result = await yunhu_user.call_api("/recall_batch",
    target_type="group",
    target_id="group_id",
    msg_id_list=["msg_id_1", "msg_id_2"]
)

# 获取消息列表
result = await yunhu_user.call_api("/list",
    chat_id="group_id",
    chat_type=2,
    msg_count=10,
    msg_id=""
)

# 获取消息编辑记录
result = await yunhu_user.call_api("/list_edit_record",
    msg_id="msg_id",
    size=10,
    page=1
)

# 按钮事件报告
result = await yunhu_user.call_api("/button_report",
    chat_id="group_id",
    chat_type=2,
    msg_id="msg_id",
    user_id="user_id",
    button_value="button_value"
)
```

**支持的 API 端点：**

| 端点 | 说明 |
|------|------|
| `/send` | 发送消息 |
| `/edit` | 编辑消息 |
| `/recall` | 撤回消息 |
| `/recall_batch` | 批量撤回消息 |
| `/list` | 获取消息列表 |
| `/list_by_seq` | 通过序列获取消息 |
| `/list_by_mid_seq` | 通过消息ID和序列获取消息 |
| `/list_edit_record` | 获取消息编辑记录 |
| `/button_report` | 按钮事件报告 |



### Oopz 适配

# Oopz 平台特性文档

## 文档信息

| 项目 | 内容 |
|---|---|
| 模块版本 | 0.1.0 |
| 平台标识 | `oopz` |
| 维护者 | ErisPulse 团队 |
| 最后更新 | 2026-11-13 |

> [!IMPORTANT]
> 本项目与 Oopz 没有任何关系（未获官方授权、非官方合作、官方不提供支持）。Oopz 无官方机器人平台，本适配器基于社区逆向协议以**用户账号身份**接入，随时可能失效，请使用小号。详见 README 声明与风险提示。

## 基本信息

- 适配器类：`OopzAdapter`（entry-point `oopz`）
- 接入方式：WebSocket（`wss://ws.oopz.cn`）+ REST 网关（`https://gateway.oopz.cn`），RSA 签名请求头 + JWT
- 凭据：「账密二选一」——`password`（手机号+密码+客户端私钥，自动登录续期，**推荐**）或 `token`（uid/JWT/device_id/私钥四件套，仅密码登录被风控时的备用，JWT 过期需手动重新提取）
- 多账户：支持（`[Oopz_Adapter.accounts.<name>]`），事件 `self.account_id` 标记来源
- 框架软依赖：ErisPulse ≥ 2.7.1

## 会话模型

| ErisPulse 目标 | Oopz 概念 | 说明 |
|---|---|---|
| `Send.To("group", <频道ID>)` | 频道（channel） | 域由适配器经「channel→area 缓存 + 已加入域扫描」自动解析 |
| `Send.To("user", <对方UID>)` | 私信会话 | 自动 `PATCH /client/v1/chat/v1/to` 开会话并缓存 sessionId |
| `guild_id` 字段 / guild 语义 | 域（area） | 域级操作走 `get_guild_*` 与 `oopz.*` 管理扩展 |

## 标准化对齐（0.1.0）

### 错误码规范

| retcode | 含义 |
|---|---|
| 0 | 成功 |
| 10002 | 不支持的动作/消息段降级（语音视频文件发送、upload_file、keyboard 等） |
| 10003 | 参数缺失/不合法（如频道无法定位所属域） |
| 33001 | 网络异常/限流（429 尊重 Retry-After 重试一次） |
| 34100 | 平台返回失败（原始响应在 `oopz_raw`） |
| 34005 | 账户未解析（未配置或未建立会话） |

### 响应结构

所有响应含 `status / retcode / data / message_id / message / oopz_raw`；发送响应 `message_id` 取自平台返回的 `messageId`；`data.self_info.user_id` 在 `get_self_info` 中回填。

### 事件字段完备性

- 所有事件必备 `id / time / type / detail_type / sub_type / platform / self`，且 `oopz_raw` + `oopz_raw_type` 永远存在
- 消息事件顶层必带 `message_id`；时间戳微秒字符串统一归一为秒
- 事件 `id` 账户域去重（`<account>:<类型>:<平台ID>`）
- 未知事件转 `type="unknown"` + `warning`，不静默丢弃
- 协议内部帧（握手/认证/心跳/订阅）不产生平台事件

### 降级语义

- `voice/audio/video/file` 发送段 → `retcode=10002`（平台仅支持图片上传），不抛异常
- `guild` 发送目标 → `retcode=10003`（请指定频道）
- token 模式 JWT 失效 → `retcode=34100` 提示更新凭据；password 模式自动重登后重试一次

## 支持的消息发送类型

| 方法 | 平台实现 |
|---|---|
| `Text` | 文本（text/content 双写） |
| `Image` | COS 签名票上传（仅图片），文本占位符 `![IMAGEw{w}h{h}]({fileKey})` + attachments |
| `At / AtAll / Reply` | `mentionList` / `isMentionAll` / `referenceMessageId` |
| `Important()` 修饰符 | `styleTags=["IMPORTANT"]` 公告样式 |
| `Recall(messageId)` | `recallGim`（频道）/ `recallIm`（私信，仅撤回自己发的） |
| `Raw_ob12` | OneBot12 段 → 平台 payload（text/mention/mention_all/reply/image；其余段降级 10002） |
| Voice/Video/File/Keyboard | 不支持 → 10002 |

## 标准 API 动作（ApiDSL）

### 支持的标准动作

`get_self_info`、`get_user_info`、`get_friend_list`、`get_group_info`（频道+所属域合并信息）、`get_group_list`（已加入域的频道扁平表）、`get_guild_info`、`get_guild_list`、`get_channel_list`、`get_guild_members`、`delete_message`（需 `channel_id` 或 `user_id` 上下文）、`get_file`（附件 URL → base64）、`leave_guild`、`get_status`、`get_version`、`get_supported_actions`

### 不支持的标准动作（retcode=10002）

`send_message`（走 Send DSL）、`upload_file`、`get_latest_events`、`set_group_name`、`set_group_admin`、`set_group_leave`、`set_group_card`、`leave_group`、`leave_channel`

### 平台扩展动作（oopz.*）

| 动作 | 必填参数 | 说明 |
|---|---|---|
| `oopz.create_channel` | `area_id, name` | 可选 `channel_type/group_id/secret/max_member` |
| `oopz.delete_channel` | `area_id, channel_id` | |
| `oopz.mute_member` / `oopz.unmute_member` | `area_id, user_id` | 禁言，`duration` 分钟数自动吸附档位（5分钟/1小时/1天/3天/7天） |
| `oopz.mute_mic` / `oopz.unmute_mic` | `area_id, user_id` | 禁麦 |
| `oopz.kick_member` | `area_id, user_id` | 移出域 |
| `oopz.block_user` / `oopz.unblock_user` | `area_id, user_id` | 域黑名单 |
| `oopz.get_area_members` | `area_id` | 可选 `offset_start/offset_end` |
| `oopz.get_assignable_roles` | `area_id, target_id` | 可分配身份组 |
| `oopz.assign_role` / `oopz.revoke_role` | `area_id, target_id, role_id` | 内部读全量角色后整体提交 |
| `oopz.react_message` / `oopz.unreact_message` | `message_id, channel_id, emoji` | 可选 `user_id`（私信）/`area_id` |
| `oopz.get_reactions` | `message_id` | 可选 `message_ids`（≤50）/`user_id` |
| `oopz.get_reaction_persons` | `message_id, channel_id, emoji` | 回应者分页 |
| `oopz.top_message` | `message_id, area_id, channel_id` | 置顶/取消（`cancel=True`） |
| `oopz.get_history_messages` | `area_id, channel_id` | 可选 `size`（默认 50） |
| `oopz.get_friend_requests` | — | 好友申请列表 |
| `oopz.respond_friend_request` | `target, friend_request_id, agree` | 审批（一般用 Request DSL） |

## 好友申请处理

- 事件：`request/friend`，`request_id` 为**无状态复合键** `<target>:<friendRequestId>`
- `event.approve()` / `event.reject()` → POST `/client/v1/friendship/v1/response`
- 单端点同构，无需请求类型上下文留存表

## 发送方法返回值

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {"message_id": "14283..."},
  "message_id": "14283...",
  "message": "",
  "oopz_raw": {"messageId": "14283...", "timestamp": "..."}
}
```

## 特有事件类型

- 消息事件扩展字段：`oopz_area_id`、`guild_id`（频道消息）；`oopz_reference_message_id`（回复）
- 通知扩展：`oopz_edited_text`、`oopz_emoji`、`oopz_reaction_type`、`oopz_persons`、`oopz_from_channel`、`oopz_channel_name`、`oopz_channel_type`、`oopz_area_name`、`oopz_role_id`、`oopz_role_name`、`oopz_ban_until`、`oopz_login_state`
- `EventMixin` 便捷方法：`get_raw_event()`、`get_area_id()`、`get_edited_text()`、`get_emoji()`、`get_reaction_type()`、`get_voice_persons()`



### Bilibili 适配

# Bilibili 平台特性文档

BilibiliAdapter 是基于 bilibili-api-python 的 B 站私信适配器，支持 Cookie / 扫码双登录与事件驱动的私信收发。

---

## 文档信息

- 对应模块版本: 0.3.1
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：B 站私信机器人（无官方个人 Bot API，通过模拟登录使用 Web 私信接口）
- 适配器名称：BilibiliAdapter
- 多账户支持：支持（每账户一个 B 站账号，独立会话监听）
- 连接方式：事件驱动会话监听（bilibili-api `Session`）
- 认证方式：Cookie（SESSDATA / bili_jct / buvid3 / dedeuserid）或面板扫码登录
- 链式修饰支持：支持 `.Reply()` 等链式修饰方法
- OneBot12 兼容：支持标准消息段（text / image）

## 配置说明

```toml
[BilibiliAdapter.accounts.default]
login_mode = "cookie"          # cookie=手填凭据 / qrcode=面板扫码（推荐）
sessdata = "YOUR_SESSDATA"     # cookie 模式必填
bili_jct = "YOUR_BILI_JCT"     # cookie 模式必填
buvid3 = "YOUR_BUVID3"         # 可选，降低风控概率
dedeuserid = "YOUR_UID"        # 可选，即账号 UID
bot_id = ""                    # 留空登录后自动获取
enabled = true
```

**配置项说明（每个账户）：**

- `login_mode`：登录方式。`cookie` 手填凭据；`qrcode` 面板扫码（推荐）。两种模式的凭据最终都落在 sessdata/bili_jct 等字段
- `sessdata` / `bili_jct`：登录态 Cookie（cookie 模式必填；面板中密码形态显示）
- `buvid3`：设备指纹 Cookie（可选），携带后可显著降低风控概率
- `dedeuserid`：账号 UID（可选），同时作为 `bot_id` 的默认来源
- `bot_id`：账号 UID，留空则在登录后通过 `get_self_info` 自动获取

**扫码登录流程**：`login_mode = "qrcode"` 保存后，在 Dashboard → 组件配置 → 添加账户向导中选择「扫码登录 B 站」→ B 站 APP 扫码 → 手机确认 → 适配器轮询登录状态（scan → confirm → done），凭据自动写入该账户配置并生效。

> 适配器同时注册 `POST /bilibili/qr/start`（获取二维码，返回图片 URL + 会话令牌）与 `POST /bilibili/qr/poll`（轮询登录状态）端点，第三方前端也可直接对接。轮询请求需携带 start 返回的 `poll_token`，防止未授权轮询。

## 标准化对齐

本节说明适配器与 ErisPulse 标准化规范对齐的行为。规范详情参见 SDK 文档《API 响应规范》（`docs/zh-CN/standards/api-response.md`）。

### Api.Using() 账户路由修复（0.3.1）

`Api` DSL 各方法此前未正确消费 `Using()` 指定的账户，现已修复：显式 `Using()` 传入的 `_account_id` 与事件链路的 `api_context`（事件来源账户）均能正确路由到对应账户的 runtime，失效时回退首个账户。

### 消息事件补顶层 message_id

消息事件补充顶层 `message_id` 字段（取自 `msg_key`），与标准响应结构一致，可直接用于 `Reply()` 链式修饰。

### 错误码规范化（0.3.1）

bilibili_api 异常按类归类：网络类异常（`NetworkException` 等）返回 `33001`，平台接口错误返回 `34100`（原 34000/10004 不再使用），原始响应保留在 `bilibili_raw`。

| retcode | 说明 |
|---------|------|
| 0 | 成功 |
| 10002 | 不支持的动作/消息段 |
| 10003 | 参数/目标错误 |
| 33001 | 网络错误（连接异常、超时） |
| 34100 | B 站接口错误（原始响应保留在 `bilibili_raw`） |

### 元动作标准化

- `get_self_info` / `get_user_info` 的 `data` 含标准字段：`user_id` / `user_name` / `user_displayname` / `user_remark`（B 站无备注概念，`user_remark` 恒为空）及 `avatar`
- `get_version` 返回 `{"impl": "ErisPulse-BilibiliAdapter", "version": "...", "onebot_version": "12"}`
- `get_supported_actions` 返回支持的动作名列表

### 其他

- `call_api` 同时接受标准字段 `account_id` 与旧字段名 `_account_id`（标准名优先）；框架 ApiDSL 自动适配
- Converter 继承框架 `BaseConverter`，公共字段（id/time/platform/self/raw）由框架统一构建

## 消息发送

所有发送方法返回 Task，await 后得到标准响应（见「返回值格式」）。

### 基础发送

```python
from ErisPulse import sdk
bili = sdk.adapter.get("bilibili")

# 文本私信（target 为对方 UID）
await bili.Send.To("user", "123456789").Text("Hello Bilibili!")

# 图片私信（URL 或本地路径，转 B 站私信图片）
await bili.Send.To("user", "123456789").Image("https://example.com/pic.jpg")
await bili.Send.To("user", "123456789").Image("./local.png")
```

### 链式修饰方法

```python
# 回复指定消息（msg_key 来自收到消息的 message_id）
await bili.Send.To("user", "123456789").Reply("msg_key").Text("收到！")
```

### OneBot12 标准段发送

```python
message = [
    {"type": "text", "data": {"text": "第一行"}},
    {"type": "image", "data": {"file": "https://example.com/img.jpg"}},
]
await bili.Send.To("user", "123456789").Raw_ob12(message)
```

### 多账户发送

```python
await bili.Send.Using("account2").To("user", "123456789").Text("来自第二个账号")
```

### 支持与不支持的消息段

| 段 | 支持 | 说明 |
|----|------|------|
| `text` | 支持 | 拼接后通过 `send_msg`（TEXT）发送 |
| `image` | 支持 | `file` 为 URL / 本地路径，通过 `send_msg`（PICTURE）发送 |
| `reply` | 部分支持 | 修饰器接受，B 站私信无引用展示，仅作发送上下文 |
| `mention` / `face` / `voice` / `video` / `file` 等 | 不支持 | 返回 `retcode=10002` 并列出收到的段类型 |

## 标准 API 动作（Api）

```python
from ErisPulse import sdk
bili = sdk.adapter.get("bilibili")

# 自身信息（昵称/头像/UID）
result = await bili.Api.get_self_info()

# 用户公开信息（任意用户，昵称/头像）
result = await bili.Api.get_user_info("123456789")

# 拉取指定会话的历史消息（begin_seqno 用于翻页）
result = await bili.Api.get_session_msgs("123456789", begin_seqno=0)

# 状态与版本
result = await bili.Api.get_status()
result = await bili.Api.get_version()

# 多账户
result = await bili.Api.Using("account2").get_self_info()
```

### 支持的标准动作

| 方法 | 说明 | 数据来源 |
|------|------|---------|
| `get_self_info()` | 自身信息（mid/name/face） | Web API（空间信息） |
| `get_user_info(user_id)` | 用户公开信息（昵称/头像） | Web API（用户信息卡） |
| `get_session_msgs(talker_id, begin_seqno)` | 会话历史消息 | Web 私信接口（session_msgs） |
| `get_status()` | 适配器运行状态 | 本地 |
| `get_version()` | 适配器版本（impl/version/onebot_version） | 本地 |
| `get_supported_actions()` | 支持的动作名列表 | 本地 |

### 不支持的标准动作

以下标准动作 B 站私信无对应能力，调用返回 `retcode=10002`：

- `get_friend_list` / `get_group_list` / `get_group_member_info`
- `delete_message`（B 站私信仅对方可撤回自己的消息）
- `set_group_name` / `leave_group` 等群管理类

### 通用动作入口

```python
# send_message：文本与图片段组合发送（等价于 Send 链）
result = await bili.call_api(
    "send_message",
    account_id="default",
    target_id="123456789",
    message=[{"type": "text", "data": {"text": "hi"}}],
)
```

### 内容浏览扩展动作（供生态模块使用）

通过 `Api.call()` / `call_api()` 提供内容浏览扩展（供 `call_adapter_api` 等生态模块使用）：

```python
result = await bili.Api.call("get_user_dynamics", uid="123456789")   # 用户动态（简化条目）
result = await bili.Api.call("search_video", keyword="关键词", page=1)  # 视频搜索
result = await bili.Api.call("get_popular")                          # 热门内容
```

## 返回值格式

所有发送与 API 方法遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",              # ok / failed
    "retcode": 0,                # 0 成功；10002 不支持；10003 参数/目标错误；33001 网络错误；34100 B 站接口错误
    "data": {...},               # 响应数据（send_msg 原始返回）
    "self": {"platform": "bilibili", "user_id": "..."},
    "message_id": "123456",      # B 站 msg_key
    "message": "",               # 错误信息
    "bilibili_raw": {...}        # 原始响应
}
```

## 事件类型

需要 `platform == "bilibili"` 检测再使用本平台特性。

### 事件映射

| B 站私信事件 | Adapter 事件 | 说明 |
|--------------|--------------|------|
| TEXT（文本消息） | message（text 段） | 常规私聊文本 |
| PICTURE（图片消息） | message（image 段） | content.pictures → image 段（URL） |
| WITHDRAW（撤回） | 仅记录日志 | 对方撤回消息 |

### 事件字段示例

```python
{
  "id": "uuid",
  "time": 1793277000,
  "type": "message",
  "detail_type": "private",
  "platform": "bilibili",
  "self": {"platform": "bilibili", "user_id": "10000", "user_name": "Bot昵称", "account_id": "default"},
  "user_id": "123456789",                  # 对方 UID（sender_uid）
  "user_nickname": "小王",                  # content.sender_name（可能缺失）
  "message": [{"type": "text", "data": {"text": "你好"}}],
  "alt_message": "你好",
  "bilibili_raw": {...},                   # B 站原始私信数据
  "bilibili_raw_type": "text"              # text / picture
}
```

### 扩展字段说明

- 所有特有字段均以 `bilibili_` 前缀标识（`bilibili_raw` / `bilibili_raw_type`）
- 接收图片为 image 段，`data.file` 是 B 站图床 URL
- `user_nickname` 来自消息 content 的 `sender_name`，部分消息类型可能缺失

## 注意事项

1. **B 站无官方个人 Bot API**：本适配器通过模拟登录使用 Web 私信接口，属非官方用法，接口可能随 B 站更新变动
2. **风控**：高频/批量私信极易触发风控（账号私信功能被临时禁言）。请务必在模块侧做节流；`buvid3` 携带后可降低概率
3. **登录态失效**：Cookie 过期后适配器会记录错误日志，请重新扫码或更新 Cookie；凭据面板中密码形态显示
4. 单聊限制：仅支持一对一私信；粉丝群聊暂不支持
5. 合规：请勿用于骚扰、营销群发等违规用途，遵守 B 站社区规则



### Minecraft 适配

# Minecraft 平台特性文档

MinecraftAdapter 是基于 RCON 协议的 Minecraft Java 版服务器适配器，支持命令执行、消息发送与日志事件监听。

---

## 文档信息

- 对应模块版本: 0.1.2
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：Minecraft Java 版服务器机器人（通过 RCON 远程控制台）
- 适配器名称：MinecraftAdapter
- 多服务器支持：支持（每账户一台服务器，断线自动重连）
- 连接方式：RCON TCP 长连接（保活 + 指数退避重连）
- 认证方式：RCON 密码（server.properties 的 rcon.password）
- 事件监听：日志 tail（可选，聊天/加入/退出）
- 链式修饰支持：支持 `.At()` 等链式修饰方法
- OneBot12 兼容：仅 text 段（RCON 无法发送媒体）

## 服务器前置配置

`server.properties`：

```properties
enable-rcon=true
rcon.port=25575
rcon.password=your_rcon_password
```

## 配置说明

```toml
[MinecraftAdapter.accounts.default]
host = "127.0.0.1"             # RCON 服务器地址
port = 25575                   # RCON 端口
password = "your_rcon_password"
bot_id = ""                    # 留空默认为账户名
enable_log_tail = false        # 启用日志监听（聊天/加入/退出事件）
log_path = "logs/latest.log"   # 日志文件路径
poll_interval = 1.0            # 日志扫描间隔（秒）
enabled = true
```

**配置项说明（每个账户）：**

- `host` / `port` / `password`：RCON 端点（必填）
- `bot_id`：事件中的机器人标识（默认为账户名），同时作为全服广播的 `group_id`
- `enable_log_tail`：日志事件开关（默认关闭）。关闭时适配器为纯命令模式（只发送、不产生事件）
- `log_path`：日志文件路径。要求适配器与服务器**同机运行**或日志目录已挂载；支持日志滚动（latest.log 轮转后自动重置读取位置）
- `poll_interval`：日志扫描间隔（秒，最小 0.2）

## 标准化对齐

本节说明适配器与 ErisPulse 标准化规范对齐的行为。规范详情参见 SDK 文档《API 响应规范》（`docs/zh-CN/standards/api-response.md`）。

### Api.Using() 账户路由修复（0.1.2）

`Api` DSL 各方法此前未正确消费 `Using()` 指定的账户，现已修复：显式 `Using()` 传入的 `_account_id` 与事件链路的 `api_context`（事件来源账户）均能正确路由到对应服务器的 runtime，缺省时回退首个账户。

### 消息事件补顶层 message_id

消息事件补充顶层 `message_id` 字段（UUID；tellraw/say 无真实消息 ID，为生成的消息标识）。

### 加入/退出事件 detail_type 标准化（0.1.2）

玩家加入/退出事件的 `detail_type` 从 `server_joined` / `server_left` 标准化为 `group_member_increase` / `group_member_decrease`，原始类型保留在 `sub_type`：

| 原生类型 | 标准化 detail_type | sub_type |
|----------|-------------------|----------|
| server_joined | `group_member_increase` | `server_joined` |
| server_left | `group_member_decrease` | `server_left` |

### 扩展动作标准化（0.1.2）

扩展动作提供带平台前缀的调用形式，旧方法名保留兼容：

- `Api.call("minecraft.get_player_list")` / `call_api("minecraft.get_player_list")`（旧 `get_player_list` 保留）
- `Api.call("minecraft.exec", command="...")` / `call_api("minecraft.exec", ...)`（旧 `exec` 保留）

### 元动作标准化

- `get_self_info` 的 `data` 含标准字段：`user_id` / `user_name` / `user_displayname` 及 `host`
- `get_version` 返回 `{"impl": "ErisPulse-MinecraftAdapter", "version": "...", "onebot_version": "12"}`
- `get_supported_actions` 返回支持的动作名列表

### 其他

- `call_api` 同时接受标准字段 `account_id` 与旧字段名 `_account_id`（标准名优先）；框架 ApiDSL 自动适配

## 消息发送

所有发送方法返回 Task，await 后得到标准响应（见「返回值格式」）。

### 基础发送

```python
from ErisPulse import sdk
mc = sdk.adapter.get("minecraft")

# 单人消息（tellraw 纯文本）
await mc.Send.To("user", "Steve").Text("Hello Steve")

# 全服广播（say）
await mc.Send.To("server", "myserver").Text("服务器广播")
```

### 链式修饰方法

```python
# @玩家（tellraw 中内联渲染为玩家名）
await mc.Send.To("server", "myserver").At("Steve").Text(" 看看这个")
```

### 多服务器发送

```python
await mc.Send.Using("server2").To("server", "s2").Text("来自第二台服务器")
```

### 支持与不支持的消息段

| 段 | 支持 | 说明 |
|----|------|------|
| `text` | 支持 | 拼接后按目标类型转 tellraw / say |
| `mention` | 支持 | 渲染为玩家名内联 |
| `reply` | 部分支持 | 接受但 Minecraft 无引用展示 |
| `image` / `audio` / `video` / `file` | 不支持 | 返回 `retcode=10002` 并列出段类型 |

### 目标类型

| target_type | 行为 |
|-------------|------|
| `user` | `tellraw <玩家名> {"text":"..."}` 仅该玩家可见 |
| `server` / `group` | `say <内容>` 全服广播（group_id 为 bot_id） |

## 标准 API 动作（Api）

```python
from ErisPulse import sdk
mc = sdk.adapter.get("minecraft")

# 在线玩家列表（解析 list 命令输出）
result = await mc.Api.get_player_list()       # {"players": ["Steve", "Alex"], "raw": "..."}
# 也可用带前缀的扩展动作形式
result = await mc.Api.call("minecraft.get_player_list")

# 连接状态
result = await mc.Api.get_status()            # {"status": "ok", "connected": true}

# 服务器身份
result = await mc.Api.get_self_info()         # {user_id, user_name, host}

# 版本
result = await mc.Api.get_version()

# 多服务器
result = await mc.Api.Using("server2").get_player_list()
```

### 支持的标准动作

| 方法 | 说明 | 数据来源 |
|------|------|---------|
| `get_status()` | RCON 连接状态 | 本地 |
| `get_self_info()` | 服务器身份（bot_id/账户名/host:port） | 本地 |
| `get_player_list()` | 在线玩家列表（解析 `list` 命令输出；扩展名 `minecraft.get_player_list`） | RCON |
| `get_version()` | 适配器版本（impl/version/onebot_version） | 本地 |
| `get_supported_actions()` | 支持的动作名列表 | 本地 |

### 平台扩展动作

通过 `Api.exec(cmd)` 执行任意 RCON 命令（等价于 `call_api("minecraft.exec", command=...)`，旧名 `exec` 保留兼容）：

```python
# 白名单管理
await mc.Api.exec("whitelist add Alex")
await mc.Api.exec("whitelist remove Alex")

# 服务器管理
await mc.Api.exec("time set day")
await mc.Api.exec("weather clear")
await mc.Api.exec("op Alex")
await mc.Api.exec("kick Steve")

# 数据与计分板
await mc.Api.exec("scoreboard objectives add kills deathCount")
```

> **安全提醒**：`Api.exec` 拥有服务器控制台完整权限（包括 stop/deop 等），请勿将未鉴权的入口暴露给不可信调用方。

### 不支持的标准动作

以下标准动作 RCON 无对应能力，调用返回 `retcode=10002` 或 `33001`（未连接）：

- `delete_message`（Minecraft 无消息撤回）
- `get_friend_list` / `get_group_list`（用 `get_player_list` 替代）

### 通用动作入口

```python
# send_message：等价于 Send 链
result = await mc.call_api(
    "send_message",
    account_id="default",
    target_type="user", target_id="Steve",
    message=[{"type": "text", "data": {"text": "hi"}}],
)
```

## 发送方法返回值

```python
{
    "status": "ok",                  # ok / failed
    "retcode": 0,                    # 0 成功；33001 未连接/执行失败；10002 不支持
    "data": {"command_output": "..."},  # RCON 命令回显
    "self": {"platform": "minecraft", "user_id": "mc1"},
    "message_id": "uuid",            # 生成的消息标识（tellraw/say 无真实消息 ID）
    "message": "",
    "minecraft_raw": {"output": "..."}
}
```

## 事件类型（enable_log_tail = true）

需要 `platform == "minecraft"` 检测再使用本平台特性。**RCON 协议收不到聊天事件**（纯请求-响应协议），事件面依赖日志监听。

### 事件映射

| 服务器日志行 | Adapter 事件 | 说明 |
|--------------|--------------|------|
| `[12:34:56] [...]: <Steve> 你好` | message（`detail_type: server`） | 玩家聊天 |
| `[12:35:00] [...]: Alex joined the game` | notice（`detail_type: group_member_increase`，`sub_type: server_joined`） | 玩家加入 |
| `[12:36:00] [...]: Alex left the game` | notice（`detail_type: group_member_decrease`，`sub_type: server_left`） | 玩家退出 |

### 事件字段示例

```python
# 聊天
{
  "id": "uuid",
  "time": 1793277000,
  "type": "message",
  "detail_type": "server",
  "platform": "minecraft",
  "self": {"platform": "minecraft", "user_id": "mc1", "user_name": "mc1", "account_id": "default"},
  "user_id": "Steve",                      # 玩家名
  "message": [{"type": "text", "data": {"text": "你好世界"}}],
  "alt_message": "你好世界",
  "group_id": "mc1",                       # bot_id
  "minecraft_raw": {"line": "[12:34:56] [Server thread/INFO]: <Steve> 你好世界"},
  "minecraft_raw_type": "log_line"
}

# 加入（notice）
{
  "type": "notice",
  "detail_type": "group_member_increase",  # 退出为 group_member_decrease
  "sub_type": "server_joined",             # 原生类型保留在 sub_type（退出为 server_left）
  "user_id": "Alex",
  "operator_id": "Alex",
  "group_id": "mc1",
  "minecraft_raw": {"line": "..."},
  "minecraft_raw_type": "log_line"
}
```

### 回环去重

`say` / `tellraw` 命令的回显同样会写入日志。适配器在发送时记录内容指纹（30 秒窗口），日志中出现相同内容时跳过发射，避免 bot 发出的消息被当成收到的事件回环。

## 注意事项

1. **RCON 无法接收聊天事件**：协议本身限制（纯请求-响应），事件面必须启用日志监听
2. **日志路径可达性**：适配器与服务器同机运行，或日志目录已挂载（容器场景挂载 `logs/`）
3. **日志格式**：依赖 vanilla / 主流服务端（Paper、Fabric 等）默认格式；修改过日志格式的插件（如自定义 chat 插件）可能解析不到
4. **RCON 并发限制**：Minecraft RCON 为单连接串行处理；适配器内置锁与保活（30 秒空命令）
5. **回环去重窗口**：30 秒内相同内容只发射一次
6. **安全**：`Api.exec` 为控制台级权限，请勿暴露给不可信调用方



### 邮件适配

# 邮件平台特性文档

EmailAdapter 是基于 SMTP/IMAP 协议的邮件适配器，支持邮件发送、接收和处理。

---

## 文档信息

- 对应模块版本: 4.3.2
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：通过标准 SMTP/IMAP 协议收发邮件的通用适配器
- 适配器名称：EmailAdapter
- 多账户支持：支持同时配置多个邮箱账户
- 连接方式：IMAP 长轮询接收 + SMTP 发送
- 认证方式：邮箱地址 + 密码/授权码
- OneBot12 兼容：支持发送 OneBot12 格式消息

## 配置说明

### 全局配置（EmailAdapter）

| 配置项 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `imap_server` | str | `imap.example.com` | 默认 IMAP 服务器地址 |
| `imap_port` | int | `993` | 默认 IMAP 端口 |
| `smtp_server` | str | `smtp.example.com` | 默认 SMTP 服务器地址 |
| `smtp_port` | int | `465` | 默认 SMTP 端口 |
| `ssl` | bool | `true` | 是否默认启用 SSL |
| `timeout` | int | `30` | 默认连接超时（秒） |
| `poll_interval` | int | `60` | IMAP 轮询间隔（秒） |
| `max_retries` | int | `3` | 连接失败最大重试次数 |

### 账户配置（EmailAdapter.accounts）

每个账户对应一个独立邮箱。账户级配置优先于全局配置。

```toml
[EmailAdapter.accounts.default]
email = "user@example.com"
password = "your-password-or-auth-code"
imap_server = "imap.example.com"    # 可选，留空使用全局默认
imap_port = 993                      # 可选
smtp_server = "smtp.example.com"    # 可选
smtp_port = 465                      # 可选
ssl = true                           # 可选
timeout = 30                         # 可选
enabled = true

[EmailAdapter.accounts.backup]
email = "backup@example.com"
password = "another-password"
enabled = true
```

## v5 范式更新（4.2.0）

- **Api DSL 最小集**：get_self_info（邮箱地址）/get_status/get_version/get_supported_actions
- **spawn_background 任务归属**：IMAP 轮询任务改用 runtime.spawn_background
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志
- 导入路径更新至 Core.Bases；_load_accounts 保留（全局默认值合并为该适配器特有逻辑）

## 标准化对齐（4.3.2）

响应结构与错误码遵循 [API 响应规范](../standards/api-response.md)。

### 事件与响应字段

- **消息事件补齐顶层 `message_id`**：取邮件 `Message-ID` 头
- **无 `Message-ID` 的邮件事件 id 回退 uuid**：事件 `id` 与 `message_id` 不再为空，避免事件因 id 重复被下游去重吞掉
- **`get_self_info` 原始数据位于响应顶层 `email_raw`**，标准字段含 `user_id`（邮箱地址）

### HTML 发送方法

- `.Html(html: str)`：发送 HTML 格式邮件
- `.HTML(html: str)`：`.Html()` 的别名（与标准 Send 方法命名保持一致）

### 错误码规范

| retcode | 含义 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 网络错误 | SMTP/IMAP 连接类失败（超时、拒连等） |
| 34100 | 平台失败 | SMTP 拒绝（收件人/发件人/数据/认证被拒）；原始错误保留在 `email_raw` |
| 10003 | 参数错误 | 缺少或无效参数 |

### 账户与多账户

- `Send` 读取 `send_context`（事件账户兜底）：从事件上下文调用 `Send` 时默认回落到来源账户
- 多账户发送用 `Send.Using("账户名")` 显式指定

---


### 已对接平台能力

- **接收**：IMAP 轮询收信（正文/HTML/附件解析为消息段），未读增量检测
- **发送**：SMTP 发信（Subject/Text/Html/Cc/Bcc/ReplyTo/Attachment），支持多账户
- **API**：账户信息与运行状态（最小集）；邮件撤回/群组等概念不适用

---

## 支持的消息发送类型

所有发送方法均通过链式语法实现：

```python
from ErisPulse.Core import adapter
mail = adapter.get("email")

# 简单文本邮件
await mail.Send.To("private", "to@example.com").Subject("测试").Text("内容")

# 带附件的 HTML 邮件
await mail.Send.To("private", "to@example.com") \
    .Subject("HTML邮件") \
    .Cc(["cc1@example.com", "cc2@example.com"]) \
    .Attachment("report.pdf") \
    .Html("<h1>HTML内容</h1>")

# 使用 Raw_ob12 发送标准 OB12 消息
await mail.Send.To("private", "to@example.com").Raw_ob12([
    {"type": "text", "data": {"text": "邮件正文"}},
    {"type": "file", "data": {"file": "/path/to/attachment.pdf"}},
])

# 指定发送账户（多账户）
await mail.Send.Using("default").To("private", "to@example.com").Text("内容")
```

> 注意：使用链式语法时，参数方法（Subject / Cc / Attachment 等）必须在发送方法（Text / Html / Raw_ob12）之前调用。

### 基础发送方法

| 方法 | 说明 |
|------|------|
| `.Text(text: str)` | 发送纯文本邮件 |
| `.Html(html: str)` | 发送 HTML 格式邮件（`.HTML(html)` 为别名） |
| `.MergeForward(nodes, title)` | 发送合并转发邮件（正文为 `<details>` 折叠 HTML 卡片，主题默认取标题） |
| `.Raw_ob12(message, **kwargs)` | 发送 OneBot12 格式消息 |

### 链式修饰方法（返回 self，可组合使用）

| 方法 | 说明 |
|------|------|
| `.Subject(subject: str)` | 设置邮件主题 |
| `.Cc(emails: Union[str, List[str]])` | 设置抄送地址 |
| `.Bcc(emails: Union[str, List[str]])` | 设置密送地址 |
| `.ReplyTo(email: str)` | 设置回复地址 |
| `.Attachment(file, filename: str = None)` | 添加附件 |

### OB12 消息段反向转换（Raw_ob12）

| OB12 消息段 | 转换为邮件内容 |
|------------|--------------|
| `text` | 纯文本正文 |
| `image` | 图片附件 |
| `video` | 视频附件 |
| `file` | 文件附件 |
| `audio` | 音频附件 |
| `markdown` | 转为 HTML 正文 |

## 特有事件类型

### 核心差异点

1. 邮件事件均为 `message` 类型，`detail_type` 固定为 `private`
2. `user_id` 为发件人**纯邮箱地址**，`user_nickname` 为发件人显示名
3. `message` 消息段为标准 OB12 格式（text 段 + file 段）
4. 邮件主题通过 `email_subject` 扩展字段获取
5. 完整原始数据保留在 `email_raw` 字段中

### 新邮件事件（email_new）

```json
{
  "id": "<message-id@example.com>",
  "time": 1751990446,
  "type": "message",
  "detail_type": "private",
  "platform": "email",
  "self": {
    "platform": "email",
    "user_id": "bot@example.com"
  },
  "message_id": "<message-id@example.com>",
  "message": [
    {
      "type": "text",
      "data": {
        "text": "邮件正文内容"
      }
    }
  ],
  "alt_message": "邮件主题",
  "user_id": "sender@example.com",
  "user_nickname": "Saber"
}
```

### 带附件的邮件

```json
{
  "message": [
    {
      "type": "text",
      "data": {
        "text": "请查收附件"
      }
    },
    {
      "type": "file",
      "data": {
        "file_id": "document.pdf",
        "file_name": "document.pdf",
        "size": 102400
      }
    }
  ]
}
```

### 回复邮件事件（email_reply）

当邮件包含 `References` 或 `In-Reply-To` 头时，`email_raw_type` 为 `email_reply`：

```json
{
  "email_raw_type": "email_reply",
  "email_raw": {
    "references": "<original-msg-id@example.com>",
    "in_reply_to": "<original-msg-id@example.com>"
  }
}
```

## 扩展字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `email_raw` | dict | 完整原始邮件数据（subject/from/to/date/cc/bcc/text_content/html_content/attachments 等） |
| `email_raw_type` | str | 原始事件类型：`email_new`（新邮件）或 `email_reply`（回复邮件） |
| `email_subject` | str | 邮件主题（便捷访问） |
| `email_from` | str | 发件人纯邮箱地址（便捷访问） |
| `attachments` | list | 附件数据列表（含二进制 `data` 字段，向后兼容） |

## 标准事件示例

### 完整邮件事件

```json
{
  "id": "<abc123@example.com>",
  "time": 1751990446,
  "type": "message",
  "detail_type": "private",
  "platform": "email",
  "self": {
    "platform": "email",
    "user_id": "bot@example.com"
  },
  "message_id": "<abc123@example.com>",
  "message": [
    {
      "type": "text",
      "data": {
        "text": "请查收附件"
      }
    },
    {
      "type": "file",
      "data": {
        "file_id": "document.pdf",
        "file_name": "document.pdf",
        "size": 102400
      }
    }
  ],
  "alt_message": "会议通知",
  "user_id": "sender@example.com",
  "user_nickname": "Sender",
  "email_subject": "会议通知",
  "email_from": "sender@example.com",
  "email_raw": {
    "subject": "会议通知",
    "from": "\"Sender\" <sender@example.com>",
    "to": "<bot@example.com>",
    "date": "Wed, 9 Jul 2026 02:00:46 +0800",
    "message_id": "<abc123@example.com>",
    "references": "",
    "in_reply_to": "",
    "cc": "",
    "bcc": "",
    "text_content": "请查收附件",
    "html_content": "<p>请查收附件</p>",
    "attachments": ["document.pdf"]
  },
  "email_raw_type": "email_new",
  "attachments": [
    {
      "filename": "document.pdf",
      "content_type": "application/pdf",
      "size": 102400,
      "data": "..."
    }
  ]
}
```

## 发送方法返回值

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {
    "message_id": "<sent-msg-id@example.com>",
    "time": 1751990446
  },
  "message_id": "<sent-msg-id@example.com>",
  "message": "",
  "email_raw": {
    "success": true,
    "message": "Email sent successfully"
  }
}
```

## 事件处理示例

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_email(event):
    if event.get("platform") != "email":
        return
    # 发件人纯邮箱地址
    sender = event["user_id"]              # sender@example.com
    
    # 发件人显示名
    nickname = event.get("user_nickname")  # Sender
    
    # 邮件主题
    subject = event.get("email_subject")   # 会议通知
    
    # 纯文本正文（第一个 text 段）
    text = event.get_text()
    
    # 完整原始数据
    raw = event.get("email_raw", {})
    html = raw.get("html_content", "")
    
    # 处理附件
    for seg in event.get("message", []):
        if seg["type"] == "file":
            filename = seg["data"]["file_name"]
            size = seg["data"]["size"]
    
    # 回复邮件
    await event.reply(f"已收到：{subject}")
```



### Webhook 适配

# Webhook 通用桥接适配器平台特性文档

WebhookAdapter 是一个协议级双向桥接适配器，不绑定任何特定平台：入站将外部系统 POST 的 JSON 转为 OneBot12 事件，出站将模块 Send 转为 POST 到外部系统。

---

## 文档信息

- 对应模块版本: 4.3.2
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：任意能发起 HTTP 请求的系统均可通过本适配器接入 ErisPulse
- 适配器名称：WebhookAdapter
- 平台标识：`webhook`
- 多账户支持：每个账户是独立的桥接配置（bot_id / callback_path / outgoing_url / secret）
- 框架要求：软依赖 `ErisPulse>=2.7.1`（运行时检测提示，不强制）

## 已对接平台能力

- **入站**：外部系统 POST 到 callback_path → 转为 OneBot12 事件（json/text 段透传）
- **出站**：模块 Send → POST 到 outgoing_url（双桥接）
- **API**：桥接身份信息与运行状态（最小集）

## v5 范式更新（4.2.0）

- **Api DSL 最小集**：get_self_info/get_status/get_version/get_supported_actions
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志
- 导入路径更新至 Core.Bases

## 标准化对齐（4.3.2）

响应结构与错误码遵循 [API 响应规范](../standards/api-response.md)。

### 事件字段

- **消息事件补齐顶层 `message_id`**：优先透传入站 body 的 `message_id`，缺失时以 uuid 兜底（避免下游按 message_id 去重/回复时拿到空值）
- **事件注入 `self.account_id`**（账户名）：多账户场景下 `event.reply()` 自动路由到受理该事件的账户
- **`alt_message` 空串兜底**：入站未提供时补空串，保证标准字段完整
- **JSON 段名改为 `webhook_json`**：未加平台前缀的裸 `json` 段统一归一为 `webhook_json`（遵循平台扩展段命名规则）
- Converter 复用框架 `BaseConverter`（公共字段由 `build_base_event` 统一构建）
- `get_self_info` 补齐标准字段：`user_id`（账户 bot_id）/ `user_name` / `user_displayname`（`webhook:{账户名}`）

### 错误码规范

| retcode | 含义 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 33001 | 网络错误 | 出站 POST 目标失败（连接/超时等） |
| 10003 | 参数错误 | 出站 URL 未配置、参数缺失等 |

### 账户与多账户

- `call_api` 支持双兼容账户字段：`account_id`（标准名）/ `_account_id`（旧名），框架 ApiDSL（`Api.Using(...)`）自动适配
- `Send` 读取 `send_context`（事件账户兜底）：从事件上下文调用 `Send` 时默认回落到来源账户

## 总览

Webhook 适配器是一个**协议级桥接器**，不绑定任何特定平台。它通过 HTTP 收发消息，使任何能发起 HTTP 请求的系统都能接入 ErisPulse。

```
入站方向                                出站方向
────────                                ────────
外部系统                                ErisPulse 模块
   │                                       │
   │ POST JSON                             │ Send.Text(...)
   ▼                                       ▼
┌──────────────────────────────────────────────────┐
│              WebhookAdapter                       │
│  ┌──────────────────┐   ┌──────────────────┐    │
│  │ 入站路由          │   │ 出站转发          │    │
│  │ GET  (健康检查)   │   │ client.post()    │    │
│  │ POST (接收事件)   │   │ → outgoing_url   │    │
│  └────────┬─────────┘   └────────▲─────────┘    │
│           │                      │               │
│           ▼                      │               │
│  ┌──────────────────┐   ┌──────────────────┐    │
│  │ WebhookConverter │   │ Send 类          │    │
│  │ JSON → OneBot12  │   │ 消息段 → JSON    │    │
│  └────────┬─────────┘   └────────▲─────────┘    │
└───────────┼──────────────────────┼───────────────┘
            ▼                      │
     adapter.emit(event)    call_api("send_message")
            │                      │
            ▼                      │
       ErisPulse 事件系统 ◄────────┘
```

## 多账户模型

每个账户是一个独立的桥接配置，互不干扰：

| 账户 | bot_id | callback_path | outgoing_url | secret |
|------|--------|---------------|--------------|--------|
| `default` | `webhook_bot` | `/webhook/default` | `https://a.com/recv` | `key1` |
| `discord` | `discord_bot` | `/webhook/discord` | `https://b.com/send` | `key2` |

每个账户启动时独立注册路由、独立 emit connect。

### 账户配置字段

| 字段 | 必填 | 说明 |
|------|------|------|
| `bot_id` | 否 | Bot 身份 ID（由此桥接表示） |
| `callback_path` | 否 | 入站回调路径（支持 `{account}` 占位符） |
| `outgoing_url` | 否 | 出站目标 URL（模块发送消息时 POST 到此地址） |
| `secret` | 否 | 鉴权密钥（留空则禁用验证；配置面板中以密文存储） |

## 入站协议

### 1. 健康检查（GET）

- **路径**：`{callback_path}`
- **方法**：`GET`
- **鉴权**：无
- **响应**：

```json
{"status": "ok", "account": "default"}
```

### 2. 接收事件（POST）

- **路径**：`{callback_path}`
- **方法**：`POST`
- **Content-Type**：`application/json`
- **鉴权**（配置 secret 时）：Header `X-Webhook-Secret` 或 Query `?secret=`

#### 请求 Body

```json
{
  "user_id": "u123",
  "user_nickname": "用户名",
  "group_id": "群组ID（仅群组会话）",
  "detail_type": "private",
  "message_id": "可选，透传为事件 message_id（缺失时自动生成 uuid）",
  "alt_message": "可选，纯文本备援",
  "message": [
    {"type": "text", "data": {"text": "消息内容"}}
  ],
  "raw": {}
}
```

| 字段 | 必填 | 说明 |
|------|------|------|
| `user_id` | 是 | 发送者 ID |
| `user_nickname` | 否 | 发送者昵称 |
| `group_id` | 否 | 群组/频道 ID（群组会话时提供） |
| `detail_type` | 否 | 会话类型（`private`/`group`），缺省用账户默认 |
| `message_id` | 否 | 消息 ID，透传为事件顶层 `message_id`（缺失时 uuid 兜底） |
| `alt_message` | 否 | 纯文本备援，缺失时空串兜底 |
| `message` | 是 | OneBot12 消息段数组 |
| `raw` | 否 | 原始数据，原样存入 `webhook_raw` |

#### 响应

```json
{"status": "ok"}
```

错误响应带 HTTP 状态码：

| 状态码 | 含义 |
|--------|------|
| 400 | 无效 JSON / body 非对象 |
| 401 | 鉴权失败 |
| 404 | 未知账户 |
| 500 | 事件分发失败 |

### 3. 字段映射（入站 JSON → OneBot12 事件）

| 入站 JSON | OneBot12 事件字段 | 说明 |
|-----------|-------------------|------|
| — | `id` | 自动生成 |
| — | `time` | 当前 Unix 时间戳（秒） |
| — | `type` | 固定 `message` |
| `detail_type` | `detail_type` | 缺省用账户默认值 |
| — | `platform` | 固定 `webhook` |
| — | `self.platform` | 固定 `webhook` |
| — | `self.user_id` | 账户 `bot_id` |
| — | `self.account_id` | 账户名（4.3.2 注入，多账户路由） |
| `user_id` | `user_id` | 透传 |
| `user_nickname` | `user_nickname` | 透传（可选） |
| `group_id` | `group_id` | 透传（可选） |
| `message_id` | `message_id` | 透传，缺失时 uuid 兜底（4.3.2） |
| `alt_message` | `alt_message` | 透传，缺失时空串兜底（4.3.2） |
| `message` | `message` | 透传 |
| 完整 body | `webhook_raw` | 原始请求 |
| 账户名 | `webhook_account` | 产生事件的账户名 |
| `type` 或 `message` | `webhook_raw_type` | 原始事件类型 |

> 裸 `json` 段（`{"type": "json", ...}`）在入站/出站两侧均归一为 `webhook_json` 段。

## 出站协议

### 1. 发送消息

当模块调用 `Send.To(...).Text(...)` 等方法时，适配器向 `outgoing_url` 发起 POST：

- **方法**：`POST`
- **Content-Type**：`application/json`
- **鉴权 Header**（配置 secret 时）：`X-Webhook-Secret: {secret}`

#### 请求 Body

```json
{
  "target_type": "private",
  "target_id": "target_user_id",
  "account": "default",
  "message": [
    {"type": "text", "data": {"text": "消息内容"}}
  ],
  "timestamp": 1700000000
}
```

| 字段 | 说明 |
|------|------|
| `target_type` | 目标类型（来自 `Send.To(type, id)`），缺省用账户默认 |
| `target_id` | 目标 ID（来自 `Send.To`） |
| `account` | 发送账户名 |
| `message` | OneBot12 消息段数组 |
| `timestamp` | 发送时间戳（秒） |

### 2. 响应标准化

适配器把出站目标返回的响应标准化为 ErisPulse 标准响应格式：

```json
{
  "status": "ok",
  "retcode": 0,
  "data": {"message_id": "...", ...},
  "message_id": "...",
  "message": "",
  "webhook_raw": {}
}
```

从目标响应 JSON 的 `message_id` 字段提取消息 ID。若目标未返回 `message_id`，则为空字符串。

请求失败时返回错误响应（`status: "failed"`, `retcode: 33001`）。

## Send 方法

| 方法 | 说明 |
|------|------|
| `Text(text)` | 发送文本，封装为 `[{"type":"text","data":{"text":text}}]` |
| `Image(file)` | 发送图片，封装为 `[{"type":"image","data":{"file":file}}]` |
| `Raw_ob12(message)` | 发送 OneBot12 原始消息段 |
| `Json(data)` | 原始 JSON 透传，封装为 `[{"type":"webhook_json","data":{"raw":data}}]` |

`At` / `AtAll` / `Reply` 修饰器由框架基类提供，通过 `_apply_modifiers` 合并到消息段。

## 事件扩展方法（WebhookEventMixin）

| 方法 | 说明 |
|------|------|
| `get_raw_data()` | 获取原始请求 body（`webhook_raw`） |
| `get_detail_type()` | 获取会话类型 |
| `get_webhook_account()` | 获取产生该事件的账户名 |

## 特性矩阵

| 特性 | 支持情况 |
|------|----------|
| 多账户 | ✅ 每个账户独立桥接 |
| 入站鉴权 | ✅ Header / Query 双模式 |
| 健康检查 | ✅ GET 返回状态 |
| 出站鉴权 | ✅ Header 携带 secret |
| OneBot12 标准事件 | ✅ 完整标准字段 |
| Meta 事件 | ✅ connect / disconnect |
| 路由发现 | ✅ 注册到 `webhook` 命名空间 |
| WebSocket | ❌ 仅 HTTP |
| 媒体上传 | ❌ 通过 URL 透传，不代传二进制 |

## 注意事项

1. **单向出站**：若 `outgoing_url` 留空，该账户仅作入站接收，发送操作会返回错误（`retcode: 10003`）
2. **密钥安全**：`secret` 在配置中以密文存储（metadata secret），传输建议使用 HTTPS
3. **路径唯一**：多个账户的 `callback_path` 必须互不相同，避免路由冲突
4. **幂等性**：适配器不保证入站事件去重，外部系统应自行处理重试
5. **超时**：出站请求使用 ErisPulse 内置 `client`，继承全局超时配置



### 微信公众号适配

# 微信公众号（WechatMp）适配器 - 平台特性文档

## 基本信息
- 模块名称: `ErisPulse-WechatMpAdapter`
- 平台标识: `mp`（别名: `wechat_mp`）
- 模块版本: 4.3.2
- 维护者: ErisPulse
- 最后更新: 2026-11-10
- 依赖: `cryptography`

## v5 范式更新（4.2.0）

- **BaseConverter 继承**：转换器公共字段由框架 build_base_event 构建
- **Api DSL 最小集**：get_self_info（appid）/get_status/get_version/get_supported_actions
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志

## 标准化对齐（4.3.2）

响应结构与错误码遵循 [API 响应规范](../standards/api-response.md)。

### 消息事件补齐 message_id

消息事件顶层补齐标准 `message_id` 字段（取微信 MsgId，缺失时空串兜底），模块无需再从 `mp_msg_id` 读取。

### 标准响应

所有 `call_api` / Send 调用返回标准响应：`status` / `retcode` / `data` / `message_id` / `message` + 顶层 `mp_raw`。**被动回复成功时 `message` 为空串**（`data.passive_reply=true` 标识拦截为被动回复）。

### 错误码规范

| retcode | 含义 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 34100 | 平台失败 | 微信 API 返回 errcode != 0；**原始 errcode 保留在 `mp_raw`**。token 获取失败同属此码 |
| 10003 | 参数错误 / 未认证 | 未认证账户（`verified=false`）在非被动回复上下文调用客服消息 |

### 账户与多账户

- `call_api` 支持双兼容账户字段：`account_id`（标准名）/ `_account_id`（旧名），框架 ApiDSL（`Api.Using(...)`）自动适配
- `Send` 读取 `send_context`（事件账户兜底）
- `get_self_info` 补齐标准字段：`user_id`（公众号 AppID）/ `user_name` / `user_displayname`（`wechatmp:{账户名}`）

---


### 已对接平台能力

- **接收**：公众号回调消息与关注/取关等事件（明文/安全模式），签名校验
- **发送**：客服消息（Text/Image 等，经 Send DSL）
- **API**：账户信息（appid）与运行状态（最小集）

---

## 支持的消息发送类型

| 方法 | 说明 | 微信 API |
|------|------|---------|
| `Text(text)` | 发送文本 | 客服消息 `message/custom/send` |
| `Image(file)` | 发送图片（自动上传获取 media_id） | 客服消息 + `media/upload` |
| `Voice(file)` | 发送语音（自动上传获取 media_id） | 客服消息 + `media/upload` |
| `Video(file, title, description)` | 发送视频（自动上传获取 media_id） | 客服消息 + `media/upload` |
| `Music(url, title, description, ...)` | 发送音乐 | 客服消息 |
| `News(articles)` | 发送图文消息 | 客服消息 |
| `Template(template_id, data, url)` | 发送模板消息 | `message/template/send` |
| `Menu(head_content, list, tail_content)` | 发送菜单消息 | 客服消息 `msgmenu` |
| `Raw_ob12(message)` | 发送 OneBot12 标准消息段 | - |

### 媒体文件说明
- 支持三种参数类型：
  - `str` URL（`http://` / `https://` 开头）：自动下载后上传
  - `str` 本地文件路径：自动读取后上传
  - `bytes` 二进制数据：直接上传
  - `str` media_id：以 `media:` 前缀可直接复用已上传的 media_id
- 上传后获得临时素材 `media_id`，有效期 3 天

### 重要限制
- 客服消息只能在用户与公众号交互后 **48 小时内** 主动发送
- 超过 48 小时需使用模板消息（需用户授权场景）
- 未认证服务号（`verified=false`）无法主动发送，只能被动回复（见上方「认证服务号与被动回复」）

## 事件类型

### 消息事件 (message)
所有用户消息均为 `detail_type: private`（公众号 1v1 场景）。

| 微信 MsgType | 消息段类型 | 说明 |
|-------------|-----------|------|
| `text` | `text` | 文本消息 |
| `image` | `image` | 图片消息 |
| `voice` | `voice` | 语音消息（含语音识别结果） |
| `video` | `video` | 视频消息 |
| `shortvideo` | `video` | 小视频（标记 `mp_shortvideo`） |
| `location` | `location` | 地理位置消息 |
| `link` | `text` | 链接消息（转为文本） |

### 通知事件 (notice)
事件通过 `mp_event` 字段区分具体类型。

| 微信 Event | `mp_event` | 说明 |
|-----------|-----------|------|
| `subscribe` | `subscribe` | 关注公众号 |
| `unsubscribe` | `unsubscribe` | 取消关注 |
| `SCAN` | `scan` | 扫描带参数二维码 |
| `LOCATION` | `location_report` | 上报地理位置 |
| `CLICK` | `menu_click` | 自定义菜单点击 |
| `VIEW` | `menu_view` | 菜单跳转链接 |
| `TEMPLATESENDJOBFINISH` | `template_send_finish` | 模板消息发送结果 |
| `MASSSENDJOBFINISH` | `mass_send_finish` | 群发消息发送结果 |

## 平台扩展字段

事件对象中的微信特有字段（`mp_` 前缀）：

| 字段 | 类型 | 说明 |
|------|------|------|
| `mp_raw` | str | 原始 XML 数据 |
| `mp_raw_type` | str | 原始消息/事件类型 |
| `mp_msg_id` | str | 微信消息 ID |
| `mp_event` | str | 事件类型（仅事件通知） |
| `mp_event_key` | str | 事件 Key（菜单点击/扫码等） |
| `mp_to_user` | str | 接收方微信号（公众号原始ID） |
| `mp_from_user` | str | 发送方 OpenID |
| `mp_data` | dict | 解析后的 XML 字典数据 |

## 事件扩展方法

通过 `register_event_mixin("mp", ...)` 注册，在事件对象上可直接调用：

| 方法 | 返回值 | 说明 |
|------|--------|------|
| `get_openid()` | str | 发送者 OpenID |
| `get_msg_type()` | str | 微信原始消息类型 |
| `get_event()` | str | 事件类型（仅事件通知） |
| `get_content()` | str | 消息纯文本内容 |
| `get_raw_xml()` | str | 原始 XML 数据 |

## 配置选项

### 多账户配置

每个账户对应一个公众号：

```toml
[WechatMpAdapter.accounts.main]
appid = "wx1234567890abcdef"
appsecret = "your_app_secret_here"
token = "your_callback_token"
encoding_aes_key = ""                    # 安全模式/兼容模式才需要（43位）
callback_path = "/mp/main"               # 回调路径
verified = true                          # 是否为认证服务号（影响主动发送能力）
enable = true

[WechatMpAdapter.accounts.secondary]
appid = "wx0987654321fedcba"
appsecret = "another_app_secret"
token = "another_callback_token"
callback_path = "/mp/secondary"
enable = true
```

### 配置字段说明

| 字段 | 必填 | 说明 |
|------|------|------|
| `appid` | 是 | 公众号 AppID |
| `appsecret` | 是 | 公众号 AppSecret（secret） |
| `token` | 否 | 回调验证 Token（建议填写以启用签名验证） |
| `encoding_aes_key` | 否 | 消息加解密密钥（43位，安全模式必需） |
| `callback_path` | 否 | 回调路径模板，默认 `/mp/{account}`，`{account}` 会被账户名替换 |
| `verified` | 否 | 是否为**认证服务号**，默认 `true`（见下方说明） |
| `enable` | 否 | 是否启用，默认 true |

### 认证服务号与被动回复（verified）

- `verified = true`（默认，认证服务号）：可随时使用**客服消息**主动推送（48 小时窗口内）与模板消息
- `verified = false`（未认证订阅号）：
  - 客服消息 / 模板消息**只能在 webhook 被动回复上下文中发送**（收到用户消息后 15 秒内、一次回复）——适配器会自动将发送截获为被动回复
  - 主动推送（如定时任务）返回 `retcode=10003` 错误（未认证）

## 加密模式说明

微信公众号提供三种消息加解密模式：

| 模式 | 说明 | encoding_aes_key | 验证字段 |
|------|------|-----------------|---------|
| 明文模式 | XML 明文传输 | 不需要 | `signature` |
| 兼容模式 | 明文+密文同时存在 | 可选 | `signature` / `msg_signature` |
| 安全模式 | 全部加密 | 必需 | `msg_signature` |

本适配器自动处理：
- 明文模式：验证 `signature`，直接解析 XML
- 安全/兼容模式：检测 `Encrypt` 字段，验证 `msg_signature`，使用 AES-256-CBC 解密
- 解密依赖 `cryptography` 库（已声明在 dependencies 中）

## 回调路由

适配器为每个已启用账户注册两个路由（GET + POST）：

- **GET**：微信服务器接入验证，验证签名后返回 `echostr`
- **POST**：接收用户消息和事件，验证签名→解密（如需）→转换→emit

实际访问路径会自动添加模块前缀，例如注册路径 `/mp/main`，
实际访问路径为 `/mp_{account}_verify/mp/main` 和 `/mp_{account}_message/mp/main`。

## API 响应

所有 `call_api` 调用返回标准化响应：

- 成功：`status: "ok"`, `retcode: 0`
- 失败：`status: "failed"`, `retcode: 34100`（平台失败；**原始 errcode 保留在 `mp_raw`**）或 `10003`（参数错误 / 未认证）
- 始终包含 `mp_raw`（原始响应）与顶层 `message_id`（缺失时空串）



### 企业微信适配

# 企业微信（WeCom）平台特性文档

WeComAdapter 是基于企业微信自建应用 API 构建的适配器，通过回调接收消息、应用消息接口主动发送，并提供通讯录与消息卡片能力。

---

## 文档信息

- 对应模块版本: 0.1.2
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：企业微信自建应用机器人，适用于企业内部通知、智能问答、办公自动化等场景
- 适配器名称：WeComAdapter
- 平台注册名：`wecom`（别名 `wxwork`）
- 多账户支持：支持同时配置多个企业（每个账户对应一个 corpid + 应用）
- 连接方式：HTTP 回调接收（企业微信后台配置接收消息 URL）+ 主动 API 发送
- 认证方式：corpid + secret 换取 access_token（自动刷新）
- 回调加解密：Token + EncodingAESKey（企业微信官方加解密协议）
- 会话类型映射：应用消息 → `private`（成员私信），应用群聊 → `group`
- 链式修饰支持：支持 `.Reply()` 等链式修饰方法
- OneBot12 兼容：发送支持 OneBot12 标准消息段

## 标准化对齐（0.1.2）

本版本完成适配器标准化对齐，响应结构与错误码遵循 [API 响应规范](../standards/api-response.md)。

### 账户与多账户

- `call_api` 支持双兼容账户字段：`account_id`（标准名）/ `_account_id`（旧名），框架 ApiDSL（`Api.Using(...)`）自动适配
- **`get_user_info` 等 6 个通讯录 Api 方法（`get_user_info` / `get_department_list` / `get_department_users` / `get_user_by_mobile` / `userid_to_openid` / `openid_to_userid`）已修复 `Using()` 兜底**：账户缺省时回落到 `Api.Using(...)` 指定的账户，不再被忽略
- `Send` 读取 `send_context`（事件账户兜底）：从事件上下文调用 `Send` 时默认回落到来源账户

### 标准字段

- **消息事件补齐顶层 `message_id`**（取企业微信 MsgId，缺失时以 uuid 兜底）
- **`get_user_info` 等查询返回标准化字段**：`user_id` / `user_name` / `user_displayname`，原始数据保留在 `wecom_raw`
- **`get_self_info` 补齐 `user_displayname`**（`user_id` 为 corpid，`user_name` / `user_displayname` 为 `wecom:{账户名}`）
- Converter 复用框架 `BaseConverter`（公共字段 id/time/platform/self/wecom_raw 由 `build_base_event` 统一构建）

### 错误码规范

| retcode | 含义 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 34100 | 平台失败 | 企业微信返回失败（errcode != 0）；原始响应保留在 `wecom_raw` |
| 10003 | 参数错误 | 缺少或无效参数 |

## 配置说明

```toml
# config.toml
[WeComAdapter.accounts.default]
corpid = "YOUR_CORP_ID"        # 企业 ID（必填，企业微信后台-我的企业）
secret = "YOUR_APP_SECRET"     # 应用 Secret（必填，自建应用详情页）
agentid = 1000002              # 应用 AgentId（必填，自建应用详情页）
callback_enabled = true        # 启用回调接收（默认 true；关闭后仅能主动发送）
token = "YOUR_CALLBACK_TOKEN"  # 回调验证 Token（企业微信后台接收消息配置）
encoding_aes_key = "YOUR_AES_KEY_43CHARS"  # 回调加解密密钥（43 位）
callback_path = "/wecom/{account}"         # 回调路径，支持 {account} 占位符
enabled = true
```

**配置项说明（每个账户）：**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `corpid` | string | 是 | 企业 ID |
| `secret` | string | 是 | 应用 Secret |
| `agentid` | int | 建议 | 应用 AgentID |
| `callback_enabled` | bool | 否 | 回调接收开关（默认开启） |
| `token` | string | 否 | 回调验证 Token |
| `encoding_aes_key` | string | 否 | 回调加解密密钥（43 位） |
| `callback_path` | string | 否 | 回调路径，支持 `{account}` 占位符 |
| `enabled` | bool | 否 | 是否启用（默认 true） |

- `corpid` / `secret` / `agentid`：从[企业微信管理后台](https://work.weixin.qq.com)的自建应用页获取（前两项必填）
- `callback_enabled`：回调接收开关（默认开启）。**关闭后适配器跳过回调路由注册，仅保留主动发送能力**；面板中回调相关字段随之隐藏
- `token` / `encoding_aes_key`：回调消息验证与加解密，与企业微信后台「接收消息」配置一致
- `callback_path`：回调接收路径（默认 `/wecom/{账户名}`），企业微信后台需配置完整 URL：`http(s)://你的地址:端口/wecom/<账户名>`

**接收消息前置条件**：企业微信后台 → 自建应用 → 「接收消息」设置 API 接收，URL 填上述完整回调地址，Token 与 EncodingAESKey 与配置一致。**注意**：企业微信要求回调 URL 可公网访问（建议搭配反向代理）。

**API 环境**：
- API 基础地址：`https://qyapi.weixin.qq.com/cgi-bin`
- access_token 自动获取与缓存刷新，无需手动管理

## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：

```python
from ErisPulse import sdk
wecom = sdk.adapter.get("wecom")

# 基础消息（target_type: "user"=成员 "group"=应用群聊）
await wecom.Send.To("user", "zhangsan").Text("你好")
await wecom.Send.To("group", "group_chat_id").Markdown("**加粗**通知")

# 媒体（本地路径 / bytes / URL；自动上传临时素材后发送）
await wecom.Send.To("user", "zhangsan").Image("banner.png")
await wecom.Send.To("user", "zhangsan").Voice("voice.amr")
await wecom.Send.To("user", "zhangsan").Video("demo.mp4")
await wecom.Send.To("user", "zhangsan").File("report.pdf")

# 图文与卡片
await wecom.Send.To("user", "zhangsan").News([
    {"title": "标题", "description": "摘要", "url": "https://...", "picurl": "https://.../img.png"},
])  # 最多 8 条

await wecom.Send.To("user", "zhangsan").TextCard(
    title="审批提醒",
    description="您有一条待审批单据",
    url="https://oa.example.com/approval/1",
    btntxt="去处理",
)

await wecom.Send.To("user", "zhangsan").TemplateCard(
    card_type="text_notice",  # 企业微信卡片类型，其余参数按官方卡片 JSON 透传
    source={"icon_url": "...", "desc": "OA"},
    main_title={"title": "会议提醒"},
)

# 被动回复：收到消息的 event.reply() 直接回复来源用户

# 多账户指定账户发送
await wecom.Send.To("user", "UserID", account_id="app2").Text("通过 app2 发送")
```

### 基本发送方法

| 方法 | 说明 | 参数 |
|------|------|------|
| `.Text(text)` | 发送纯文本消息 | `text: str` |
| `.Markdown(content)` | 发送 Markdown 消息（应用消息支持） | `content: str` |

### 媒体发送方法

媒体方法支持 `bytes`（自动上传获取 media_id）和 `str`（已上传的 media_id 或路径/URL）两种输入：

| 方法 | 说明 |
|------|------|
| `.Image(file, filename)` | 发送图片 |
| `.Voice(file, filename)` | 发送语音（需 AMR 格式，企业微信限制） |
| `.Audio(file, filename)` | Voice 的别名 |
| `.Video(file, filename)` | 发送视频 |
| `.File(file, filename)` | 发送文件 |

### 富文本卡片方法

| 方法 | 说明 |
|------|------|
| `.News(articles)` | 发送图文消息（最多 8 条） |
| `.TextCard(title, description, url, btntxt)` | 发送文本卡片 |
| `.TextCardMiniProgram(**kwargs)` | 发送小程序通知卡片 |
| `.TemplateCard(card_type, **kwargs)` | 发送模板卡片 |

### 原始消息发送

- `.Raw_ob12(message: List[Dict])`：发送 OneBot12 标准格式消息

### 链式修饰方法

| 方法 | 说明 |
|------|------|
| `.At(user_id)` | @指定用户（由框架 SendDSL 基类实现） |
| `.AtAll()` | @全体成员（由框架 SendDSL 基类实现） |
| `.Reply(message_id)` | 回复指定消息（由框架 SendDSL 基类实现） |

### 发送目标映射

| OB12 target_type | 企业微信目标字段 | API 接口 |
|---|---|---|
| `user` / `private` | `touser` | `message/send` |
| `group` | `chatid` | `appchat/send` |

## 标准 API 动作

```python
info = await wecom.Api.get_self_info()          # 应用信息（corpid/agentid）
status = await wecom.Api.get_status()           # 运行状态
ver = await wecom.Api.get_version()             # 适配器版本

# 通讯录（自动注入 access_token；0.1.2 起 Using() 兜底生效）
user = await wecom.Api.get_user_info("zhangsan")            # 成员详情（姓名/部门/职务/头像）
depts = await wecom.Api.get_department_list(0)              # 部门列表（0=根部门）
members = await wecom.Api.get_department_users(2)           # 部门成员列表
uid = await wecom.Api.get_user_by_mobile("13800000000")     # 手机号查 userid
openid = await wecom.Api.userid_to_openid("zhangsan")       # userid → openid（红包/对外支付）
userid = await wecom.Api.openid_to_userid("oXXXX")          # openid → userid

# 多账户：指定企业账户
result = await wecom.Api.Using("corp2").get_user_info("lisi")

# 任意企业微信 API 直调（endpoint 相对 cgi-bin，自动带 access_token）
result = await wecom.Api.call("message/send", touser="zhangsan", msgtype="text", agentid=1000002, text={"content": "hi"})
```

## 特有事件类型

需要 `platform == "wecom"` 检测再使用本平台特性。企业微信事件转换遵循 OneBot12 标准，同时通过 `wecom_` 前缀提供平台扩展。

### 消息事件 detail_type 映射

企业微信应用接收的消息统一映射为 `private`（私信）：

| 企业微信消息 | OneBot12 type / detail_type |
|---|---|
| `text` | `message` / `private` |
| `image` | `message` / `private` |
| `voice` | `message` / `private` |
| `video` / `shortvideo` | `message` / `private` |
| `location` | `message` / `private` |
| `link` | `message` / `private` |

### 特有事件类型（notice）

| detail_type | 说明 |
|---|---|
| `wecom_subscribe` | 用户关注 / 进入应用（subscribe / enter_agent） |
| `wecom_unsubscribe` | 用户取消关注 |
| `wecom_location_report` | 上报地理位置 |
| `wecom_menu_click` | 点击菜单跳转事件（click） |
| `wecom_menu_view` | 点击菜单链接跳转（view） |
| `wecom_scancode` | 扫码推事件 |
| `wecom_menu_photo` | 拍照/相册事件 |

> 上报事件（订阅/菜单点击等）转换为 `request` / `notice` 类事件。

### 标准消息段类型

转换后的消息段使用 OneBot12 标准格式：

| 消息段类型 | 说明 | data 字段 |
|---|---|---|
| `text` | 纯文本 | `text` |
| `image` | 图片 | `file`（PicUrl 或 MediaId），`url` |
| `audio` | 语音 | `file`（MediaId） |
| `video` | 视频 | `file`（MediaId），`thumbnail` |
| `location` | 位置 | `latitude`, `longitude`, `title` |
| `file` | 文件/链接 | `file`, `filename`, `url` |

### 平台扩展消息段

以 `wecom_` 前缀标识的扩展消息段（发送方向）：

| 消息段类型 | 说明 | data 字段 |
|---|---|---|
| `wecom_markdown` | Markdown 消息 | `content` |
| `wecom_news` | 图文消息 | `articles`（list） |
| `wecom_textcard` | 文本卡片 | `title`, `description`, `url`, `btntxt` |
| `wecom_miniprogram_notice` | 小程序通知 | 原生字段透传 |
| `wecom_template_card` | 模板卡片 | `card_type` + 原生字段 |

### 事件示例

#### 文本消息

```python
{
  "id": "1234567890123456",
  "time": 1348831860,
  "type": "message",
  "detail_type": "private",
  "platform": "wecom",
  "self": {"platform": "wecom", "user_id": "Corpid"},
  "message_id": "1234567890123456",
  "user_id": "UserID",
  "user_nickname": "UserID",
  "message": [{"type": "text", "data": {"text": "消息内容"}}],
  "alt_message": "消息内容",
  "wecom_raw": {"MsgType": "text", "Content": "消息内容", "...": "..."},
  "wecom_raw_type": "text",
  "wecom_agentid": "1000002",
  "wecom_corpid": "Corpid",
  "wecom_msg_id": "1234567890123456"
}
```

> **0.1.2 变化**：消息事件补齐顶层 `message_id`（取企业微信 MsgId，缺失时 uuid 兜底）。

#### 菜单点击事件

```python
{
  "type": "notice",
  "detail_type": "wecom_menu_click",
  "platform": "wecom",
  "user_id": "UserID",
  "wecom_event_key": "menu_key_1",
  "wecom_raw_type": "event"
}
```

## Event Mixin 扩展方法

适配器注册了以下平台专有方法，仅在 `platform == "wecom"` 时可用：

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `get_user_id()` | `str` | 获取发送者 UserID |
| `get_msg_type()` | `str` | 获取企业微信消息类型（text/image/...） |
| `get_content()` | `str` | 获取消息纯文本内容 |
| `get_agentid()` | `str` | 获取应用 AgentID |
| `get_corpid()` | `str` | 获取企业 Corpid |
| `get_msg_id()` | `str` | 获取消息 MsgId |
| `get_raw_xml()` | `str` | 获取解密后的原始 XML |
| `get_raw()` | `dict` | 获取解析后的原始数据字典 |
| `get_event_key()` | `str` | 获取菜单事件的 EventKey |
| `get_media_id()` | `str` | 获取媒体消息的 MediaId |

### 使用示例

```python
from ErisPulse.Core.Event import message, notice

@message.on_message()
async def handle_message(event):
    if event.get("platform") != "wecom":
        return

    msg_type = event.get_msg_type()
    user_id = event.get_user_id()
    content = event.get_content()

    if msg_type == "text":
        await event.reply(f"收到: {content}")

@notice.on_notice()
async def handle_notice(event):
    if event.get("platform") != "wecom":
        return

    if event.get("detail_type") == "wecom_menu_click":
        key = event.get_event_key()
        await event.reply(f"你点击了菜单: {key}")
```

## 扩展字段说明

- 所有特有字段均以 `wecom_` 前缀标识
- 保留原始数据在 `wecom_raw` 字段（解析后的字典）
- 保留解密后原始 XML 在 `wecom_raw_xml` 字段
- 保留原始事件类型在 `wecom_raw_type` 字段
- `wecom_corpid`：企业ID
- `wecom_agentid`：应用 AgentID
- `wecom_msg_id`：企业微信消息 ID

## 认证与加解密

### access_token 管理

- 每个账户独立缓存 access_token
- 有效期 7200 秒，提前 5 分钟自动刷新
- token 失效（errcode 40014/42001）时自动清除缓存并重试

### 消息加解密

- 算法：AES-256-CBC（PKCS7 填充）
- 密钥：`base64decode(EncodingAESKey + "=")`（32字节）
- IV：密钥前 16 字节
- 签名：`sha1("".join(sorted([token, timestamp, nonce, encrypt])))`
- 依赖库：`cryptography`

## 注意事项

1. **回调 URL 必须公网可达**：本地开发可用内网穿透；生产建议 Nginx 反代到 ErisPulse router 端口
2. **主动发送频率**：受企业微信应用消息接口限制（每应用每日量与企业规模相关），群发场景请用 `TaskCard`/`TemplateCard` 结合标签
3. **access_token 有效性**：适配器自动刷新；多实例部署同一 corpid+secret 时注意官方 token 互踢限制（建议由一个实例收发为宜）
4. **媒体文件**：Voice 需 AMR 格式（企业微信限制）；大文件走临时素材接口（适配器自动处理）



### 微信 ClawBot 适配

# 微信 ClawBot（WechatClaw）适配器 - 平台特性文档

## 基本信息
- 模块名称: `ErisPulse-WechatClaw`
- 平台标识: `wechatclaw`
- 模块版本: 0.1.0
- 维护者: wsu2059q
- 最后更新: 2026-11-17
- 依赖: `qrcode`、`pycryptodome`

## 平台定位

基于**腾讯官方 iLink Bot API**（微信 ClawBot 机器人通道）的微信个人号接入适配器：扫码绑定、令牌自动写回、长轮询接收。官方合规渠道，非逆向协议；能力范围以微信官方开放为准。

## 接入与绑定

- `token` 配置留空时，适配器启动即打印登录二维码（终端 ASCII 图案 + 链接兜底），手机微信扫码确认后完成绑定
- **Dashboard 面板扫码**（推荐）：适配器向「添加账户向导」注册「扫码登录微信」扩展区，面板内直接扫码绑定（对齐 bilibili 适配器的面板扫码约定）
- 绑定成功后 `token` / `bot_user_id` / `base_url` 经框架无损 TOML 引擎自动写回 `config.toml`（保留用户注释），重启免重扫
- 令牌失效（长轮询返回 401/403）时日志明示"清空 token 重新扫码"

### 扫码登录端点（第三方前端可对接）

适配器随启动注册 `POST /wechatclaw/qr/start` 与 `POST /wechatclaw/qr/poll`：

- `qr/start`：获取二维码，返回 `{success, task_id, poll_token, qr_img}`（`qr_img` 为 SVG data URI）
- `qr/poll`：请求携带 `task_id` + `poll_token`（防未授权轮询，缺失返回 403），返回 `{success, status}`，status ∈ `pending` / `scan` / `done` / `timeout`
- `done` 时凭据已自动写入配置，响应附带 `account`

## 标准化对齐

事件与响应遵循 [事件转换标准](../standards/event-conversion.md) 与 [API 响应规范](../standards/api-response.md)。

- 消息事件顶层携带标准 `message_id`（取官方 message_id，缺失回退 client_id/seq）
- 事件 `id` 带账户维度（`{bot_id}:{message_id}`），幂等去重与跨账户隔离由框架处理
- 发送返回标准响应：`status` / `retcode` / `data` / `message_id` / `message` + 顶层 `wechatclaw_raw`

### 消息事件

- 事件类型：`message` / `private`（官方通道为个人号私信，无群聊能力）
- 入站消息段：`text`、`image`、`voice`、`file`、`video`
- 媒体段不落地文件：携带 `wechatclaw_cdn`（CDN 描述 + 密钥），经 `call_api("download_media")` 按需下载解密

### 上下文令牌与回复

协议要求回复携带 `context_token`（随收到的消息下发）。适配器按用户缓存最近上下文：

- 事件链内回复（`event.reply()` / `Send.To("user", ...)`）自动携带该用户上下文
- **主动私信**受协议限制：无会话上下文的用户可能被平台拒绝（响应 errcode 反馈）

## 支持的消息发送类型

| 方法 | 说明 | 官方 API |
|------|------|---------|
| `Text(text)` | 发送文本（Markdown 自动降级纯文本） | `sendmessage` |
| `Image(file)` | 发送图片（URL/路径/base64:///bytes，自动加密上传） | `getuploadurl` + CDN |
| `Video(file)` | 发送视频 | 同上 |
| `File(file)` | 发送文件 | 同上 |
| `Voice(file)` | 发送语音（仅 SILK 编码；其余音频按文件消息降级） | 同上 |
| `Reply(message_id)` | 引用回复（引用目标为该会话最近一条收到的消息） | `sendmessage` + ref_msg |

> `mention` / `at` 段在个人号私信无语义，发送时静默忽略。

## 扩展 API（call_api）

| 端点 | 参数 | 说明 |
|------|------|------|
| `download_media` | `media`（入站媒体段的 `wechatclaw_cdn`） | 下载解密并落盘，`data.path` 返回本地路径 |
| `send_typing` | `user_id`，可选 `status`（1=输入中 2=取消） | "正在输入"状态（需有效会话上下文） |

## 平台限制

- 仅私信（官方通道不开放群聊）
- 部分视频消息可能缺少解密密钥（官方通道已知问题），此类媒体无法下载
- 语音要求 SILK 编码（encode_type=6，24kHz）

## 配置参考

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `token` | "" | 留空即扫码登录，绑定后自动写回 |
| `bot_user_id` | "" | 官方账号 ID，绑定后自动写回 |
| `base_url` | 官方默认 | API 基址，绑定后可能自动更新 |
| `login_timeout` | 300 | 扫码等待时长（秒） |
| `poll_interval` | 1.0 | 长轮询批次间隔（秒，服务端单次挂起约 35 秒） |



### 花枫咖啡馆适配

# 花枫咖啡馆（RockyChat）平台特性文档

IdeauraAdapter 是基于花枫咖啡馆（RockyChat）平台 API 构建的适配器，整合了所有平台功能模块，提供统一的事件处理和消息操作接口。

---

## 文档信息

- 对应模块: ErisPulse-Ideaura
- 对应模块版本: 4.3.2
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：花枫咖啡馆（RockyChat）是一个即时通讯平台
- 适配器名称：IdeauraAdapter
- 多账户支持：支持通过 Bot Token 配置多个账户
- 链式修饰支持：支持 `.At()`、`.AtAll()`、`.Reply()`、`.Command()` 等链式修饰方法
- OneBot12兼容：支持发送 OneBot12 格式消息

## 标准化对齐（4.3.2）

### 事件与账户

1. **事件 `self.account_id` 注入**：所有事件携带产生它的账户名，多账户下 `event.reply()` 自动按该账户受理发送
2. **账户配置新增 `bot_id` 可选字段**：`IdeauraAccountConfig` 支持 `bot_id`，用于显式指定账户对应的 Bot 用户 ID
3. **好友申请事件补标准 `request_id`**：`friend_request` / `friend_event` 事件顶层新增 `request_id`（与 `ideaura_request_id` 同值），事件可用 `event.approve()` / `event.reject()` 审批

好友申请处理示例：

```python
from ErisPulse.Core.Event import request

@request.on_request()
async def handle_friend_request(event):
    if event.get("platform") != "ideaura":
        return
    # event["request_id"] 与 ideaura_request_id 同值
    if event.get("detail_type") == "friend":
        await event.approve()    # 同意好友申请
    # await event.reject()       # 拒绝好友申请
```

接口约定遵循 SDK 标准：[请求与审批动作规范](../standards/request-action-spec.md)。

### 动作与错误码规范

1. **标准动作名不再当 HTTP 路径转发**：`call_api` 传入未实现的标准动作名（如 `get_self_info`）时显式返回 10002，不再当作 HTTP 路径转发给平台；平台 HTTP 路径调用需使用 `/api/` 前缀
2. 错误码已标准化（原 HTTP 状态码、`-1`、`34000` 等旧值全部清理）：

| retcode | 说明 |
|---------|------|
| 0 | 成功 |
| 33001 | 网络错误（请求异常、超时等） |
| 34100 | 平台错误（原始响应保留在 `ideaura_raw` 字段） |
| 10002 | 不支持的动作 / 消息段（未实现的标准动作、Face 表情段等） |

### Send 规范

- HTML 方法名为 `HTML`（`Html` 为保留别名）
- `Face` 段返回 10002 错误结果（不再降级为纯文本发送），并输出 warning 日志
- Raw_ob12 中未知消息段跳过并输出 warning；全部消息段均无法处理时返回 10002

## v5 范式更新（4.1.0）

- **BaseConverter 继承**：转换器公共字段由框架 build_base_event 构建
- **spawn_background 任务归属**：账户连接任务改用 runtime.spawn_background
- **框架软依赖**：运行时检测 ErisPulse>=2.7.1 并提示；启动输出版本日志
- Request DSL 查询式接口（`Request(request_id)`）暂缓；好友申请审批已可通过事件 `event.approve()` / `event.reject()` 处理（见「标准化对齐（4.3.2）」）


### 已对接平台能力

- **事件**：消息编辑/撤回/转发/已读（ideaura_message_*）、好友申请（friend_request）、好友增删（friend_increase/decrease）、在线状态（friend_online/offline）
- **发送**：Text / Image / Markdown / Raw_ob12（链式 Reply/At/AtAll 修饰）
- **好友申请审批**：4.3.2 起通过事件 `event.approve()` / `event.reject()` 支持
- **未对接**：Api DSL（平台 REST 面待开放后补充）、Request DSL 查询式接口

---

## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
```python
from ErisPulse.Core import adapter
ideaura = adapter.get("ideaura")

await ideaura.Send.To("group", "chatroom").Text("Hello World!")
```

支持的发送类型包括：
- `.Text(text: str)`：发送纯文本消息。
- `.Image(file, filename: str = None)`：发送图片消息，支持 bytes/URL/本地路径。
- `.Video(file, filename: str = None)`：发送视频消息，支持 bytes/URL/本地路径。
- `.File(file, filename: str = None)`：发送文件消息，支持 bytes/URL/本地路径。
- `.Voice(file, filename: str = None)`：发送语音消息（作为文件发送）。
- `.Face(face_id: str)`：发送表情（4.3.2 起**不受平台支持**，返回 retcode=10002 并跳过，不再降级为文本）。
- `.Markdown(text: str)`：发送 Markdown 格式消息。
- `.HTML(html: str)`：发送 HTML 格式消息（`Html` 为保留别名）。
- `.MergeForward(nodes, title="合并聊天记录")`：发送合并转发消息（渲染为 `<details>` 折叠 HTML 卡片）。
- `.Edit(message_id: str, text: str, content_type: str = "text")`：编辑已有消息。
- `.Recall(message_id: str)`：撤回消息。

### 链式修饰方法（可组合使用）

链式修饰方法返回 `self`，支持链式调用，必须在最终发送方法前调用：

- `.At(user_id: str, name: str = None)`：@指定用户。
- `.AtAll()`：@所有人。
- `.Reply(message_id: str)`：回复指定消息。
- `.Command(command_id: str)`：触发 Bot 指令，配合发送方法使用（将消息作为指定指令发送）。

### 链式调用示例

```python
# 基础发送
await ideaura.Send.To("user", user_id).Text("Hello")

# 触发 Bot 指令
await ideaura.Send.To("group", "chatroom").Command("550e8400-e29b-41d4-a716-446655440000").Text("/weather 北京")

# @用户
await ideaura.Send.To("group", "chatroom").At("456").Text("@李四 你好")

# @多人
await ideaura.Send.To("group", "chatroom").At("456").At("789").Text("@多人")

# 回复消息
await ideaura.Send.To("group", "chatroom").Reply(msg_id).Text("回复消息")

# 回复 + @
await ideaura.Send.To("group", "chatroom").Reply(msg_id).At("456").Text("回复并@")

# HTML 格式消息
await ideaura.Send.To("group", "chatroom").HTML("<p>HTML 消息</p>")
```

### 发送到不同目标

```python
# 发送到聊天室
await ideaura.Send.To("group", "chatroom").Text("聊天室消息")

# 发送到话题
await ideaura.Send.To("group", "topic_id").Text("话题消息")

# 发送私聊消息
await ideaura.Send.To("user", "user_id").Text("私聊消息")
```

### OneBot12消息支持

适配器支持发送 OneBot12 格式的消息，便于跨平台消息兼容：

- `.Raw_ob12(message: List[Dict], **kwargs)`：发送 OneBot12 格式消息。

```python
# 发送 OneBot12 格式消息
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await ideaura.Send.To("user", user_id).Raw_ob12(ob12_msg)

# 配合链式修饰
ob12_msg = [{"type": "text", "data": {"text": "回复消息"}}]
await ideaura.Send.To("group", "chatroom").Reply(msg_id).Raw_ob12(ob12_msg)
```

> 未知消息段会被跳过并输出 warning 日志；若全部消息段均无法处理，返回 retcode=10002。

## 发送方法返回值

所有发送方法均返回一个 Task 对象，可以直接 await 获取发送结果。返回结果遵循 ErisPulse 适配器标准化返回规范：

```python
{
    "status": "ok",           // 执行状态
    "retcode": 0,             // 返回码（0 为成功，错误码见「标准化对齐（4.3.2）」）
    "data": {...},            // 响应数据
    "self": {...},            // 自身信息（包含 user_id）
    "message_id": "123456",   // 消息ID
    "message": "",            // 错误信息
    "ideaura_raw": {...}      // 原始响应数据
}
```

## 特有事件类型

需要 `platform=="ideaura"` 检测再使用本平台特性

### 核心差异点

1. 特有事件类型：
    - 消息编辑：ideaura_message_edit
    - 消息撤回：ideaura_message_recall
    - 消息转发：ideaura_message_forward
    - 消息已读：ideaura_message_read
    - 好友被拒：ideaura_friend_rejected
    - 好友上线：ideaura_friend_online
    - 好友下线：ideaura_friend_offline
    - 用户状态变更：ideaura_user_status_change
    - 转发消息段：ideaura_forwarded
    - 编辑标记段：ideaura_edited
    - Markdown消息段：ideaura_markdown
    - HTML消息段：ideaura_html
    - Bot指令消息段：ideaura_command
2. 扩展字段：
    - 所有特有字段均以 `ideaura_` 前缀标识
    - 保留原始数据在 `ideaura_raw` 字段
    - 事件 `self.user_id` 表示当前账户的用户ID，`self.account_id` 为账户名

### 消息编辑事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_edit",
  "platform": "ideaura",
  "message_id": "消息ID",
  "user_id": "编辑者ID",
  "ideaura_new_content": "编辑后的内容",
  "ideaura_updated_message": { ... },
  "ideaura_source_type": "chatroom/topic/private"
}
```

### 消息撤回事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_recall",
  "platform": "ideaura",
  "message_id": "被撤回的消息ID",
  "user_id": "撤回者ID",
  "group_id": "chatroom",
  "ideaura_source_type": "chatroom",
  "ideaura_recall_time": "撤回时间",
  "ideaura_is_self": false
}
```

### 消息转发事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_forward",
  "platform": "ideaura",
  "message_id": "原始消息ID",
  "user_id": "转发者ID",
  "ideaura_forward_to": "目标话题ID",
  "ideaura_original_message_id": "原始消息ID",
  "ideaura_forwarded_message_id": "转发后的新消息ID"
}
```

### 消息已读事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_message_read",
  "platform": "ideaura",
  "message_id": "消息ID",
  "ideaura_reader_id": "已读者ID",
  "ideaura_reader_name": "已读者昵称"
}
```

### 好友上线事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_friend_online",
  "platform": "ideaura",
  "user_id": "好友ID",
  "user_nickname": "好友昵称",
  "ideaura_friend_avatar": "头像URL",
  "ideaura_presence_status": "online"
}
```

### 好友下线事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_friend_offline",
  "platform": "ideaura",
  "user_id": "好友ID",
  "ideaura_presence_status": "offline"
}
```

### 用户状态变更事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_user_status_change",
  "platform": "ideaura",
  "user_id": "用户ID",
  "ideaura_status": "新状态",
  "ideaura_previous_status": "旧状态"
}
```

### 好友请求事件

4.3.2 起顶层新增标准 `request_id` 字段（与 `ideaura_request_id` 同值），可用 `event.approve()` / `event.reject()` 审批：

```python
{
  "type": "request",
  "detail_type": "friend",
  "platform": "ideaura",
  "user_id": "请求者ID",
  "user_nickname": "请求者昵称",
  "request_id": "请求ID",
  "ideaura_request_id": "请求ID",
  "ideaura_message": "验证消息"
}
```

### 好友被拒事件

```python
{
  "type": "notice",
  "detail_type": "ideaura_friend_rejected",
  "platform": "ideaura",
  "user_id": "拒绝者ID",
  "user_nickname": "拒绝者昵称",
  "ideaura_request_id": "请求ID",
  "ideaura_requester_id": "请求发起者ID",
  "ideaura_requester_name": "请求发起者昵称"
}
```

### 转发消息段 (ideaura_forwarded)

当收到转发消息时，消息段类型为 `ideaura_forwarded`：

```json
{
  "type": "ideaura_forwarded",
  "data": {
    "forward_source_id": "1001",
    "original_message_id": "1001"
  }
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `forward_source_id` | string | 转发源消息ID |
| `original_message_id` | string | 原始消息ID |

### Bot 指令消息段 (ideaura_command)

当用户触发 Bot 指令时，消息段类型为 `ideaura_command`：

```json
{
  "type": "ideaura_command",
  "data": {
    "command_id": "550e8400-e29b-41d4-a716-446655440000"
  }
}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `command_id` | string | 指令 UUID |

### 事件处理示例

```python
from ErisPulse.Core.Event import notice, message

@message.on_message()
async def handle_message(event):
    if event.get_platform() == "ideaura":
        # 处理消息事件
        for segment in event.get("message", []):
            if segment.get("type") == "ideaura_forwarded":
                data = segment["data"]
                print(f"转发消息，源ID: {data['forward_source_id']}")

@notice.on_notice()
async def handle_notice(event):
    if event.get_platform() != "ideaura":
        return

    detail_type = event.get("detail_type")

    if detail_type == "ideaura_message_edit":
        new_content = event.get("ideaura_new_content", "")
        print(f"消息被编辑: {new_content}")

    elif detail_type == "ideaura_message_recall":
        message_id = event.get("message_id")
        print(f"消息被撤回: {message_id}")

    elif detail_type == "ideaura_friend_online":
        friend_name = event.get_user_nickname()
        print(f"好友上线: {friend_name}")

    elif detail_type == "ideaura_user_status_change":
        status = event.get("ideaura_status")
        print(f"用户状态变更: {status}")
```

## Event Mixin 扩展方法

适配器注册了以下平台专有方法，仅在 `platform == "ideaura"` 时可用：

| 方法 | 返回类型 | 说明 |
|------|----------|------|
| `get_source_type()` | `str` | 消息来源类型（`chatroom`/`topic`/`private`） |
| `get_sender_name()` | `str` | 发送者昵称 |
| `get_sender_avatar()` | `str` | 发送者头像 URL |
| `is_sender_bot()` | `bool` | 发送者是否为机器人 |
| `is_receiver_bot()` | `bool` | 接收者是否为机器人 |
| `get_command_id()` | `str` | 触发的 Bot 指令 ID（若有，`ideaura_command_id`） |
| `get_command()` | `str` | `get_command_id()` 的别名 |
| `get_topic_name()` | `str` | 话题名称 |
| `get_message_type()` | `str` | 消息类型（normal/edited/forwarded/quoted） |
| `get_message_subtype()` | `str` | 消息子类型（text/image/video/file/markdown/html） |
| `is_self_message()` | `bool` | 是否为自己发送的消息 |

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event.get_platform() != "ideaura":
        return

    # 获取触发的 Bot 指令 ID（若有）
    cmd_id = event.get_command_id()
    if cmd_id:
        print(f"收到指令: {cmd_id}")
```

---

## 多账户配置

### 配置说明

IdeauraAdapter 支持同时配置和运行多个账户，使用 **Bot Token** 认证。

> [!WARNING]
> 4.0.1 起**移除邮箱密码登录**，仅支持 Bot Token。Bot Token 需前往 [MSCPO 开放平台](https://open.mscpo.com/rockychat/bots) 获取（以 `bot-token-` 开头）。

```toml
# config.toml
# 账户1
[IdeauraAdapter.accounts.default]
token = "bot-token-xxxxxx1"      # 机器人 API Token（必填）
bot_id = ""                      # Bot 用户ID（可选，显式指定账户对应 Bot）
enabled = true                   # 是否启用（可选，默认为true）

# 账户2
[IdeauraAdapter.accounts.bot2]
token = "bot-token-xxxxxx2"
bot_id = ""
enabled = true

# 可选：自定义服务器地址
[IdeauraAdapter]
base_url = "https://api.mscpo.com/api/rockychat"
ws_url = "wss://api-cofe.allons-y.uk:3009/mqtt"
heartbeat_interval = 30
```

**配置项说明：**
- `token`：机器人 API Token（必填，以 `bot-token-` 开头）
- `bot_id`：Bot 用户ID（可选，4.3.2 起支持，用于显式指定账户对应 Bot）
- `enabled`：是否启用该账户（可选，默认为true）

**全局配置项：**
- `base_url`：API 服务器地址（可选，默认为 `https://api.mscpo.com/api/rockychat`）
- `ws_url`：WebSocket 服务器地址（可选，默认为花枫咖啡馆官方地址）
- `heartbeat_interval`：心跳间隔秒数（可选，默认30秒）

### 使用 Send DSL 指定账户

可以通过 `Using()` 方法指定使用哪个账户发送消息：

```python
from ErisPulse.Core import adapter
ideaura = adapter.get("ideaura")

# 使用账户名发送消息
await ideaura.Send.Using("default").To("user", "user123").Text("Hello from account 1!")

# 使用 user_id 发送消息（自动匹配对应账户）
await ideaura.Send.Using("456").To("group", "chatroom").Text("Hello from account 2!")

# 不指定时使用第一个启用的账户
await ideaura.Send.To("user", "user123").Text("Hello from default account!")
```

### 事件中的账户标识

接收到的事件会自动包含对应的账户信息（4.3.2 起 `self.account_id` 为账户名）：

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "ideaura":
        account_id = event["self"]["account_id"]
        print(f"消息来自账户: {account_id}")
```

---

## 扩展字段说明

- 所有特有字段均以 `ideaura_` 前缀标识，避免与标准字段冲突
- 保留原始数据在 `ideaura_raw` 字段，便于访问平台的完整原始数据
- `self.user_id` 表示当前登录账户的用户ID，`self.account_id` 为账户名
- `ideaura_source_type`：消息来源类型（`chatroom`/`topic`/`private`）
- `ideaura_sender_name`：发送者昵称
- `ideaura_sender_avatar`：发送者头像URL
- `ideaura_sender_is_bot`：发送者是否为机器人
- `ideaura_is_self`：是否为自己发送的消息（自消息已被过滤）
- `ideaura_topic_name`：话题名称
- `ideaura_message_type`：消息类型（normal/edited/forwarded/quoted）
- `ideaura_message_subtype`：消息子类型（text/image/video/file/markdown/html）

### 文件处理特性

- 文件大小限制：10MB（下载和本地读取均有限制）
- 自动文件类型检测：通过文件头魔法字节检测实际类型
- 智能文件名解析：对 `.bin`/`.dat`/`.tmp` 等无意义扩展名自动修正
- 支持 bytes、URL、本地路径三种文件输入方式
- URL 文件自动下载并上传到服务器

### 支持的文件类型

通过魔法字节自动检测：

| 类型 | 扩展名 |
|------|--------|
| 图片 | png, jpg, gif, webp |
| 视频 | mp4, avi, flv |
| 音频 | mp3, wav, ogg |
| 文档 | pdf, docx |

---

## 注意事项

1. API 服务器默认地址为 `https://api.mscpo.com/api/rockychat`（可通过 `base_url` 自定义）；WebSocket 地址 `wss://api-cofe.allons-y.uk:3009/mqtt` 为平台固有地址，不随适配器名称变化
2. 适配器使用 WebSocket 长连接接收事件，支持自动重连（固定5秒延迟）
3. 自身发送的消息（`isSelf: true`）会被自动过滤，不会产生事件
4. @全体（`AtAll()`）需要管理员权限
5. 文件上传大小限制为 10MB
6. 音频文件作为 `file` 子类型发送（平台不区分独立音频类型）
7. 表情（`Face()`）不受平台支持，返回 retcode=10002 并跳过（不再降级为纯文本）
8. 程序退出时请调用 `shutdown()` 确保资源释放



### Sandbox 沙盒适配

# Sandbox 平台特性文档

SandboxAdapter 是 ErisPulse 内置的沙盒适配器，用于本地开发与模块调试——无需真实平台即可模拟消息收发。

---

## 文档信息

- 对应模块版本: 4.2.3
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：本地沙盒环境，提供虚拟用户/群组、Web 调试面板与消息持久化
- 适配器名称：SandboxAdapter
- 平台标识：`sandbox`
- 单账户设计（本地调试场景）
- 框架要求：软依赖 `ErisPulse>=2.7.1`（运行时检测提示，不强制）

## v5 范式更新（4.1.0）

- **Api DSL 最小集**：`get_self_info` / `get_status` / `get_version` / `get_supported_actions`
- **spawn_background 任务归属**：心跳任务改用 `runtime.spawn_background`
- **框架软依赖**：运行时检测 `ErisPulse>=2.7.1` 并提示
- 导入路径更新至 `Core.Bases`（BaseConfig）

## 标准化对齐（4.2.3）

响应结构与错误码遵循 [API 响应规范](../standards/api-response.md)。

### HTML 发送方法

- `.Html(html: str)`：发送 HTML 消息（经 html 通道渲染到 Web 面板）
- `.HTML(html: str)`：`.Html()` 的别名（与标准 Send 方法命名保持一致）

### 元动作（已标准）

标准元动作返回标准响应：

| 动作 | data 内容 |
|------|----------|
| `get_self_info` | `user_id`（配置的 `self_id`）/ `user_name`（`sandbox`） |
| `get_status` | `good`（运行状态）/ `bots`（账户列表） |
| `get_version` | `impl`（ErisPulse-SandboxAdapter）/ `version` / `onebot_version` |
| `get_supported_actions` | 支持的动作名列表 |

```python
from ErisPulse import sdk
sandbox = sdk.adapter.get("sandbox")

result = await sandbox.Api.get_self_info()   # 沙盒机器人身份
result = await sandbox.Api.get_status()
result = await sandbox.Api.get_version()
result = await sandbox.Api.get_supported_actions()
```

### 请求事件处理（Request stub）

沙盒会合成 `type="request"` 事件（好友/群申请，`request_id` 透传自模拟事件），模块可用标准方式审批（完整规范见 [请求操作规范](../standards/request-action-spec.md)）：

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend_request(event):
    await event.approve()   # 或 event.reject()
```

适配器侧 Request DSL 为**模拟桩**：`accept()` / `reject()` 校验 `request_id`（缺失时返回标准错误 `retcode=34001`，属于请求操作族错误码），校验通过后模拟审批成功返回标准成功响应，便于下游联调 `approve()` / `reject()` 流程。

### 错误码规范

| retcode | 含义 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 10002 | 不支持 | 平台无对应能力 |
| 10003 | 参数错误 | 缺少或无效参数 |
| 10006 | 无效消息段数据 | `MergeForward` 节点无有效文本内容 |
| 34001 | 请求不存在 | `Request.accept()/reject()` 缺少 `request_id`（请求操作族） |

## 配置说明

```toml
[Sandbox]
self_id = "sandbox_bot"  # 沙盒机器人ID
enable = true            # 是否启用
```

## 使用说明

- 沙盒提供虚拟用户与群组，模块可像真实平台一样收发消息
- Web 调试面板可手动发送消息触发模块处理逻辑
- 消息数据持久化存储（`sdk.storage`），重启后可恢复

## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：

```python
from ErisPulse import sdk
sandbox = sdk.adapter.get("sandbox")

await sandbox.Send.To("private", "user1").Text("Hello")
await sandbox.Send.To("group", "group1").Markdown("**加粗**")
```

支持的发送类型包括：

| 方法 | 说明 |
|------|------|
| `.Text(text)` | 发送文本消息 |
| `.Image(file, summary=None)` | 发送图片 |
| `.Face(face_id)` | 发送表情 |
| `.Record(file, magic=False)` | 发送语音 |
| `.Voice(file)` | 发送语音（audio 通道） |
| `.Video(file)` | 发送视频 |
| `.File(file, filename=None)` | 发送文件 |
| `.Html(html)` / `.HTML(html)` | 发送 HTML 消息（后者为别名） |
| `.Markdown(markdown)` | 发送 Markdown 消息 |
| `.Json(json_data)` | 发送 JSON 卡片消息 |
| `.Xml(xml_data)` | 发送 XML 卡片消息 |
| `.Music(platform, id, title=None)` | 发送音乐消息 |
| `.Share(url, title, content=None, image=None)` | 发送链接分享 |
| `.Location(lat, lon, title=None, content=None)` | 发送位置消息 |
| `.Dice()` | 发送骰子 |
| `.Rps()` | 发送猜拳 |
| `.Poke(user_id, type="poke")` | 戳一戳 |
| `.Recall(message_id)` | 模拟撤回消息 |
| `.MergeForward(nodes, title="合并聊天记录")` | 发送合并转发消息（渲染为 `<details>` 折叠 HTML 卡片，html 通道发出），用于验证模块的合并转发逻辑 |
| `.Raw_ob12(message)` | 发送 OneBot12 原始消息段（纯 node 列表自动路由合并转发，混合列表 node 段降级为纯文本） |

`At` / `AtAll` / `Reply` 修饰器由框架 SendDSL 基类提供。



### Terminal 终端适配

# Terminal 平台特性文档

TerminalAdapter 是命令行终端适配器——终端即聊天会话，用于本地快速调试模块逻辑。

---

## 文档信息

- 对应模块版本: 1.2.2
- 维护者: ErisPulse
- 最后更新: 2026-11-10

## 基本信息

- 平台简介：把本地命令行当聊天会话，stdin 输入即消息，模块回复直接打印到终端
- 适配器名称：TerminalAdapter
- 平台标识：`terminal`
- 单账户设计（本地调试场景）
- 框架要求：软依赖 `ErisPulse>=2.7.1`（运行时检测提示，不强制）

## 配置说明

```toml
[Terminal]
bot_id = "terminal_bot"    # Bot 的用户 ID
bot_name = "TerminalBot"   # Bot 昵称
user_id = "terminal_user"  # 模拟用户的 ID（与 Bot 对话的终端用户）
user_name = "User"         # 模拟用户昵称
prompt = "> "              # 输入提示符
reply_prefix = "[Bot] "    # Bot 回复的行前缀（留空则不加前缀）
echo_input = false         # 是否回显用户输入（管道输入场景下开启）
```

## v5 范式更新（1.1.0）

- **spawn_background 任务归属**：stdin 读取循环改用 `runtime.spawn_background`
- **框架软依赖**：运行时检测 `ErisPulse>=2.7.1` 并提示；启动输出版本日志

## 标准化对齐（1.2.2）

响应结构与错误码遵循 [API 响应规范](../standards/api-response.md)。

### 消息事件补齐 message_id

stdin 消息事件补齐顶层标准 `message_id` 字段（uuid 生成），模块可稳定引用终端消息进行回复/去重。

### Send 继承 BaseAdapter.Send

`Send` 继承框架 `BaseAdapter.Send`，**标准修饰器链（`At` / `AtAll` / `Reply` 等）生效**，修饰段与文本段一并渲染输出；`node`（合并转发）段降级为纯文本原文输出（内容不丢失）。

### 元动作补齐

标准元动作已补齐，返回标准响应：

| 动作 | data 内容 |
|------|----------|
| `get_status` | `enabled`（运行状态）/ `boot_time`（启动时间戳） |
| `get_version` | `impl`（TerminalAdapter）/ `version` / `onebot_version` |
| `get_supported_actions` | 支持的动作名列表 |

```python
from ErisPulse import sdk
terminal = sdk.adapter.get("terminal")

result = await terminal.Api.get_status()
result = await terminal.Api.get_version()
result = await terminal.Api.get_supported_actions()
result = await terminal.Api.get_self_info()    # user_id/user_name
result = await terminal.Api.get_user_info("terminal_user")
result = await terminal.Api.get_friend_list()
```

### delete_message 能力降级语义修正

终端无撤回能力：`delete_message` 从"返回成功"修正为**能力降级标准语义**——返回 `retcode=10002`（不支持的操作），模块可据此判定降级。

### 错误码规范

| retcode | 含义 | 说明 |
|---------|------|------|
| 0 | 成功 | — |
| 10002 | 不支持 | 群组操作、消息撤回、未实现的标准动作 |

## 使用说明

```python
# 模块照常监听消息即可
from ErisPulse.Core.Event import message

@message.on_message()
async def handle(event):
    if event.get("platform") == "terminal":
        await event.reply("收到：" + event.get_text())
```

- 终端输入的文本即用户消息，支持多行（以空行结束）
- 事件结构示例（stdin 消息）：

```json
{
  "id": "<uuid>",
  "time": 1700000000,
  "message_id": "<uuid>",
  "type": "message",
  "detail_type": "private",
  "platform": "terminal",
  "self": {"platform": "terminal", "user_id": "terminal_bot", "user_name": "TerminalBot"},
  "user_id": "terminal_user",
  "message": [{"type": "text", "data": {"text": "输入内容"}}],
  "alt_message": "输入内容",
  "terminal_raw": {"text": "输入内容"},
  "terminal_raw_type": "stdin_line"
}
```

- 发送示例（修饰器链可用）：

```python
terminal = sdk.adapter.get("terminal")

await terminal.Send.To("private", "terminal_user").Text("Hello")
await terminal.Send.To("private", "terminal_user").At("terminal_user").Text("带修饰器的消息")
await terminal.Send.To("private", "terminal_user").Raw_ob12([
    {"type": "text", "data": {"text": "OneBot12 段"}}
])
```

- 适用于开发期快速验证模块逻辑，无需接入真实平台



### 平台文档维护说明

# 文档维护说明

此文档由各适配器开发者维护，用于说明该适配器与 OneBot12 标准的差异和扩展功能。
请适配器开发者在发布新版本时同步更新此文档。

## 更新要求

1. 准确描述平台特有的发送方法和参数
2. 详细说明与 OneBot12 标准的差异点
3. 提供清晰的代码示例和参数说明
4. 保持文档格式统一，便于用户查阅
5. 及时更新版本信息和维护者联系方式

## 文档结构规范

### 1. 基本信息部分
每个平台特性文档应包含以下基本信息：
```markdown
# 平台名称适配器文档

适配器名称：[适配器类名]
平台简介：[平台简要介绍]
支持的协议/API版本：[具体协议或API版本]
维护者：[维护者姓名/团队]
对应模块版本: [版本号]
```

### 2. 支持的消息发送类型
详细列出所有支持的发送方法及其参数：
```markdown
## 支持的消息发送类型

所有发送方法均通过链式语法实现，例如：
[代码示例]

支持的发送类型包括：
- 方法1：说明
- 方法2：说明
- ...

### 参数说明
| 参数 | 类型 | 说明 |
|------|------|------|
| 参数名 | 类型 | 说明 |
```

### 3. 特有事件类型
详细描述平台特有的事件类型及格式：
```markdown
## 特有事件类型

[平台名称]事件转换到OneBot12协议，其中标准字段完全遵守OneBot12协议，但存在以下差异：

### 核心差异点
1. 特有事件类型：
   - 事件类型1：说明
   - 事件类型2：说明
2. 扩展字段：
   - 字段说明

### 特殊字段示例
[JSON示例]
```

### 4. 扩展字段说明
```markdown
## 扩展字段说明

- 所有特有字段均以 `[platform]_` 前缀标识
- 保留原始数据在 `[platform]_raw` 字段
- [其他特殊字段说明]
```

### 5. 配置选项（如适用）
```markdown
## 配置选项

[平台名称] 适配器支持以下配置选项：

### 基本配置
- 配置项1: 说明
- 配置项2: 说明

### 特殊配置
- 特殊配置项1: 说明
```

## 内容编写规范

### 代码示例规范
1. 所有代码示例必须是可运行的完整示例
2. 使用标准导入方式：
```python
from ErisPulse.Core import adapter
[适配器实例] = adapter.get("[适配器名称]")
```
3. 提供多种使用场景的示例

### 文档格式规范
1. 使用标准Markdown语法
2. 标题层级清晰，最多使用4级标题
3. 表格使用标准Markdown表格格式
4. 代码块使用适当的语言标识

### 版本更新说明
每次更新文档时，应在文档顶部更新版本信息：
```markdown
## 文档信息

- 对应模块版本: [新版本号]
- 维护者: [维护者信息]
- 最后更新: [日期]
```

## 质量检查清单

在提交文档更新前，请检查以下内容：

- [ ] 文档结构符合规范要求
- [ ] 所有代码示例可以正常运行
- [ ] 参数说明完整准确
- [ ] 事件格式示例符合实际输出
- [ ] 链接和引用正确无误
- [ ] 语法和拼写无错误
- [ ] 版本信息已更新
- [ ] 维护者信息准确

## 参考文档

编写时请参考以下文档以确保一致性：
- [OneBot12标准文档](https://12.onebot.dev/)
- [ErisPulse核心概念](../getting-started/basic-concepts.md)
- [事件转换标准](../standards/event-conversion.md)
- [API响应规范](../standards/api-response.md)
- [其他平台适配器文档](./)

## 贡献流程

1. Fork [ErisPulse](https://github.com/ErisPulse/ErisPulse) 仓库
2. 在 `docs/platform-features/` 目录下修改对应的平台文档
3. 确保文档符合上述规范要求
4. 提交 Pull Request 并详细说明修改内容

如有疑问，请联系相关适配器维护者或在项目 Issues 中提问。

