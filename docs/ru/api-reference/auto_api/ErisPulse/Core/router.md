# `ErisPulse.Core.router` 模块

---

## 模块概述


ErisPulse 路由系统

提供统一的HTTP和WebSocket路由管理，支持多适配器路由注册和生命周期管理。
增强功能: 装饰器路由、路由中间件、自动文档、路由限流、分组/版本管理、CORS/安全头

> **提示**
> 1. 使用 @http / @get / @post / @ws 装饰器快速注册路由
> 2. module_name 为必填第一个参数，决定路径前缀
> 3. 支持 route group 进行版本管理和路由分组
> 4. 支持 CORS 和安全响应头配置化

---

## 函数列表


### `_to_http_response(result: Any) -> Any`

**内部方法**
HTTP handler 返回值统一后处理

元组约定 ``(body, status_code[, headers])`` 先按 body 类型塌缩为自有响应
（str→TextResponse、bytes/bytearray→HttpResponse、dict/list→JsonResponse，
其余按 JsonResponse 处理），再与处理器直接返回的自有响应一样由
:meth:`RouterManager._to_fastapi_response` 转换为当前 web 栈响应。
原生框架 Response 与其余返回值原样透传。

- **result**: Any handler 原始返回值

**返回值** (`Any`): 转换后的后端响应对象或原样透传的返回值

---


### `_load_web_stack() -> None`

懒加载 FastAPI / Uvicorn / Starlette

**内部方法**
将 web 栈依赖推迟到路由实际服务时才导入。幂等：重复调用仅做一次实际导入。

**返回值**: None 无返回值

---


### `_web_stack_required(fn: Callable[..., Any]) -> Callable[..., Any]`

装饰器：在被装饰方法执行前确保 web 栈已加载

**内部方法**
自动适配同步与异步方法。

- **fn** (`Callable`): 被装饰的方法

**返回值** (`Callable`): 包装后的方法

---


## 类列表


### `class FuncMiddleware`

函数式路由中间件包装

**内部方法**


#### 方法列表


##### `__init__(before: Callable | None = None, after: Callable | None = None) -> None`

初始化函数式中间件包装

- **before** (`Callable | None`): 前置处理函数，签名 (request) -> request | Response (默认: None)
- **after** (`Callable | None`): 后置处理函数，签名 (request, response) -> response | None (默认: None)

**返回值**: None 无返回值

---


### `class RouteGroup`

路由分组

> **提示**
> 通过 sdk.router.group() 创建，支持版本前缀和嵌套分组

**示例**:

```python
api = sdk.router.group("MyModule", "/api", version="1", tags=["API"])
@api.get("/users")
async def users(request):
    return {"users": []}
```


#### 方法列表


##### `__init__(module_name: str, prefix: str, version: str | None = None, tags: list[str] | None = None, middlewares: list | None = None, router: RouterManager | None = None) -> None`

初始化路由分组

- **module_name** (`str`): 模块名称 (路径前缀)
- **prefix** (`str`): 路由前缀
- **version** (`str | None`): 版本号 (可选, 如 "1")
- **tags**: list[str] | None API 文档标签 (可选)
- **middlewares** (`list | None`): 分组级中间件 (可选)；元素为前置/后置

                    中间件函数或 FuncMiddleware 实例，组内 HTTP 路由注册时
                    按传入顺序登记到各路由完整路径；路由显式传入
                    middlewares 时以路由级为准（替换而非合并）
- **router** (`RouterManager | None`): 路由管理器实例

**返回值**: None 无返回值

---


##### `_resolve_path(path: str) -> str`

解析完整路径（版本前缀 + 分组前缀 + 子路径，经模块名标准化）

- **path** (`str`): 组内子路径

**返回值** (`str`): 标准化后的完整路径

**内部方法**

---


##### `http(path: str, methods: list[str] | None = None, **kwargs: Any) -> Callable`

HTTP 路由装饰器

- **path** (`str`): 路由路径
- **methods**: list[str] | None HTTP 方法列表 (默认: ["POST"])
- **kwargs**: 可选路由参数，透传 :meth:`RouterManager.http`

               (summary / description / tags / response_model /
               deprecated / rate_limit / middlewares)；tags 与 middlewares
               未显式传入时自动补充分组值，显式传入时以路由级为准
**返回值** (`Callable`): 装饰器

---


##### `get(path: str, **kwargs: Any) -> Callable`

GET 路由装饰器

- **path** (`str`): 路由路径
- **kwargs**: 透传 :meth:`http` 的可选路由参数

**返回值** (`Callable`): 装饰器

---


##### `post(path: str, **kwargs: Any) -> Callable`

POST 路由装饰器

- **path** (`str`): 路由路径
- **kwargs**: 透传 :meth:`http` 的可选路由参数

**返回值** (`Callable`): 装饰器

---


##### `put(path: str, **kwargs: Any) -> Callable`

PUT 路由装饰器

- **path** (`str`): 路由路径
- **kwargs**: 透传 :meth:`http` 的可选路由参数

**返回值** (`Callable`): 装饰器

---


##### `delete(path: str, **kwargs: Any) -> Callable`

DELETE 路由装饰器

- **path** (`str`): 路由路径
- **kwargs**: 透传 :meth:`http` 的可选路由参数

**返回值** (`Callable`): 装饰器

---


##### `ws(path: str, **kwargs: Any) -> Callable`

WebSocket 路由装饰器

- **path** (`str`): 路由路径
- **kwargs** (`WebSocket`): 注册参数：auth_handler (Callable 认证函数, 可选)、

               auto_accept (bool 是否自动 accept, 默认: True)、
               track (bool 连接登记, 默认: True；False 时连接不登记进连接池)
**返回值** (`Callable`): 装饰器

---


##### `sse(path: str, **kwargs: Any) -> Callable`

SSE (Server-Sent Events) 路由装饰器

- **path** (`str`): 路由路径
- **kwargs** (`SSE`): 注册参数：track (bool 连接登记, 默认: True)、

               summary / description / tags / response_model / deprecated
**返回值** (`Callable`): 装饰器

---


##### `group(prefix: str, **kwargs: Any) -> RouteGroup`

创建嵌套分组

- **prefix** (`str`): 子路由前缀
- **kwargs**: 嵌套分组可选参数：version (str)、tags (list[str])、

               middlewares (list)，缺省继承当前分组值
**返回值** (`RouteGroup`): 嵌套分组实例

**示例**:

```python
api = sdk.router.group("MyModule", "/api", version="1")
users = api.group("/users")
@users.get("/")
async def list_users(request):
    ...
```

---


### `class RouterManager`

路由管理器

> **提示**
> 核心功能:
> - HTTP/WebSocket 路由注册
> - 路由中间件 (前/后置处理)
> - 自动 OpenAPI 文档 (/docs, /redoc)
> - 路由限流 (rate_limit 参数)
> - 路由分组/版本管理
> - CORS / 安全头配置化


#### 方法列表


##### `_erispulse_version() -> str`（staticmethod）

惰性获取 SDK 版本号（首次访问经包元数据读取，缓存于类属性 ERISPULSE_VERSION）

**内部方法**
包元数据缺失时返回 "UnknownVersion"。

**返回值**: str SDK 版本号

---


##### `__init__() -> None`

初始化路由管理器

> **提示**
> 首次访问 ``app`` 属性时才创建 FastAPI 实例并注册核心路由。

**返回值**: None 无返回值

---


##### `app -> FastAPI`（property）

FastAPI 应用实例（惰性创建，首次访问时加载 web 栈并注册核心路由）

**返回值** (`FastAPI`): 应用实例

---


##### `_normalize_path(prefix: str, path: str) -> str`

标准化路径，确保格式正确

- **prefix** (`str`): 路径前缀（如模块名）
- **path** (`str`): 路径部分

**返回值** (`str`): 标准化后的完整路径

**内部方法**

---


##### `_track_owner_namespace(namespace: str) -> None`

**内部方法**
若当前处于加载上下文（current_owner 已设置），记录 owner -> namespace
归属映射，供 :meth:`unregister_all_by_owner` 按归属清理。

- **namespace** (`str`): 注册路由的命名空间

**返回值**: None 无返回值

---


##### `_owner_for_namespace(namespace: str) -> str`

**内部方法**
取命名空间对应的注册 owner

注册期处于归属上下文时取该 owner（模块名 / 适配器平台名，可能与
命名空间不同）；不在上下文时（如路由恢复）回查归属映射；均缺失时
以命名空间自身为 owner。

- **namespace** (`str`): 路由命名空间

**返回值** (`str`): 注册 owner

---


##### `_bind_endpoint_owner(endpoint: Callable, owner: str) -> Callable`（staticmethod）

**内部方法**
让路由端点在注册 owner 的归属上下文内执行

请求期没有加载上下文，端点内的 ``current_owner`` 为空：处理器派生的
后台任务、登记资源与出站调用都会失去归属。绑定后端点在 ``owner_scope``
内执行；异步端点保持异步，同步端点保持同步（仍由 web 栈调度到线程池）。

- **endpoint** (`Callable`): 已包装的路由端点
- **owner** (`str`): 注册 owner

**返回值** (`Callable`): 带归属上下文的端点

---


##### `_middleware_response(result: Any) -> Any | None`（staticmethod）

将中间件返回的响应对象归一为当前 web 栈响应

- **result** (`Any`): 中间件返回值：原生框架 Response 原样返回，

               自有 HttpResponse 转换后返回，其余类型返回 None
**返回值** (`Any | None`): 当前 web 栈响应；None 表示返回值不是响应对象

---


##### `_to_fastapi_response(response: _http.HttpResponse) -> Any`（staticmethod）

将 ErisPulse 自有响应对象转换为当前 web 栈（FastAPI）响应

保留状态码、响应头与媒体类型；文件/流式响应透传对应载荷。

- **response** (`_http.HttpResponse`): 自有响应对象

**返回值**: Any FastAPI 响应实例

**内部方法**

---


##### `_make_http_endpoint(handler: Callable) -> Callable`

根据处理器签名创建 FastAPI 兼容的 HTTP 端点

自动检测第一个参数的类型注解：
- fastapi.Request → 直接透传
- HttpRequest / 无注解且名称类似 request → 注入 HttpRequest 包装
- 其他类型 / 非请求参数名 → 不注入

返回值支持 ErisPulse 自有响应对象（JsonResponse / TextResponse /
HtmlResponse / RedirectResponse / FileResponse / StreamResponse /
HttpResponse），由路由边界统一翻译为当前 web 栈响应。元组约定
``(body, status_code)`` / ``(body, status_code, headers)`` 按 body
类型智能落型（str→文本、bytes/bytearray→原始字节、dict/list→JSON）。
dict/str 裸返回与原生框架 Response 原样透传（原生透传为逃生舱）。

- **handler** (`Callable`): 用户 HTTP 处理函数

**返回值**: Callable FastAPI 兼容的端点函数

**内部方法**

---


##### `_make_ws_handler(handler: Callable) -> Callable`

根据处理器签名创建 WebSocket 处理器包装

- 原生 WebSocket 注解（逃生舱）→ 提取 .raw 透传
- WebSocketConnection / 无注解 → 直接传递 WebSocketConnection

- **handler** (`Callable`): 用户 WebSocket 处理函数

**返回值** (`Callable`): 接收 WebSocketConnection 的协程包装

**内部方法**

---


##### `_make_ws_auth_handler(auth_handler: Callable) -> Callable`

根据签名创建 WebSocket 认证处理器包装

- **auth_handler** (`Callable`): 用户认证函数（返回 bool 或 awaitable bool）

**返回值** (`Callable`): 接收 WebSocketConnection 的协程包装

**内部方法**

---


##### `_make_sse_endpoint(handler: Callable, module_name: str = '', track: bool = True, owner: str | None = None) -> Callable`

根据处理器签名创建 SSE 端点包装器

自动检测处理器是否需要 HttpRequest 参数。
为处理器创建 SseEmitter 实例，通过回调桥接 SSE 协议到当前 web 栈流式响应。
track=True 时连接自动登记进连接池（kind="sse"），断开时自动注销。
处理器任务在注册 owner 的归属上下文内创建，连接归属同一 owner；
响应流结束（客户端断开）时未结束的处理器任务被取消。

- **handler** (`Callable`): 用户 SSE 处理函数
- **module_name** (`str`): 注册路由的命名空间（连接归属，默认: ""）
- **track** (`bool`): 是否将连接登记进连接池（默认: True）
- **owner** (`str | None`): 注册 owner（缺省取命名空间）

**返回值** (`Callable`): 当前 web 栈兼容的 SSE 端点协程函数

**内部方法**

---


##### `_create_sse_route(full_path: str, module_name: str, handler: Callable, track: bool = True, **kwargs: Any) -> None`

**内部方法**
在当前 app 实例上创建 SSE 路由（纯路由创建，不做重复检查、不写记录）

由 ``_register_sse_endpoint``（新注册）与 ``_restore_routes_from_records``（恢复）共用。

- **full_path** (`str`): 完整路由路径
- **module_name** (`str`): 命名空间
- **handler** (`Callable`): 用户 SSE 处理函数
- **track** (`bool`): 是否将连接登记进连接池（默认: True）
- **kwargs** (`API`): 文档参数（summary / description / tags / response_model / deprecated，其余键忽略）

**返回值**: None 无返回值

**内部方法**

---


##### `_register_sse_endpoint(full_path: str, module_name: str, handler: Callable, track: bool = True, **kwargs: Any) -> None`

SSE 路由注册内部实现

**内部方法**
包含重复检查、owner 追踪、记录写入；路由创建委托 :meth:`_create_sse_route`。

- **full_path** (`str`): 完整路由路径
- **module_name** (`str`): 命名空间
- **handler** (`Callable`): 用户 SSE 处理函数
- **track** (`bool`): 是否将连接登记进连接池（默认: True）
- **kwargs** (`API`): 文档参数，透传 :meth:`_create_sse_route`

**返回值**: None 无返回值

**异常**: `ValueError` - 路径已注册时

---


##### `async _run_ws_hooks(ws_conn: WebSocketConnection, hook_type: str, **kwargs: Any) -> None`（staticmethod）

执行 WebSocket 生命周期钩子（单个钩子异常仅记日志，不中断其余钩子）

- **ws_conn** (`WebSocketConnection`): 连接实例
- **hook_type** (`str`): 钩子类型（"disconnect" / "error"）
- **kwargs**: 透传给钩子的关键字参数（如 reason / error）

**返回值**: None 无返回值

**内部方法**

---


##### `_setup_core_routes() -> None`

设置系统核心路由（/health、/metrics、/ping、/robots.txt、/）

**返回值**: None 无返回值

**内部方法**

---


##### `_setup_error_pages() -> None`

设置错误页面

**内部方法**
为 GET 请求添加 ErisPulse 主题化错误页面。
POST 等非 GET 请求仍然返回 JSON 格式的错误响应。
所有错误码共用同一套 HTML 模板（``render_error_page``），仅注入不同的标题/描述。

**返回值**: None 无返回值

---


##### `_restore_routes_from_records() -> None`

将内部记录中已有的路由重新注册到当前 FastAPI 实例

**返回值**: None 无返回值

**内部方法**

---


##### `_ensure_middleware_installed() -> None`

确保 FastAPI 级中间件已安装（幂等；app 已启动后安装失败仅记日志跳过）

**返回值**: None 无返回值

**内部方法**

---


##### `middleware(*paths: str) -> Callable`

路由中间件装饰器

- **paths** (`str`): 路径匹配模式 (支持通配符), 留空则为全局中间件

**返回值** (`Callable`): 装饰器

> **提示**
> 前置中间件签名: (request) -> request | Response，返回 Response 即短路，后续中间件与处理器不再执行
> 后置中间件签名: (request, response) -> response | None，返回 Response 替换响应，返回 None 保持原响应
> 根据函数参数数量自动判断是前置还是后置
> paths 参数为 glob 模式路径匹配，如 "/MyModule/*"，而非 (module_name, pattern)

**示例**:

```python
@sdk.router.middleware()
async def log_all(request):
    return request

@sdk.router.middleware("/MyModule/api/*")
async def auth_check(request):
    return request
```

---


##### `add_middleware(before: Callable | None = None, after: Callable | None = None, *paths: str) -> None`

添加中间件函数

- **before** (`Callable | None`): 前置中间件 (可选)
- **after** (`Callable | None`): 后置中间件 (可选)
- **paths** (`str`): 路径匹配模式, 留空为全局

**返回值**: None 无返回值

---


##### `register_home_entry(name: str | dict, url: str, icon_svg: str = '') -> None`

在根路由页面注册一个入口按钮

- **name** (`str | dict`): 按钮显示文本。纯文本直接传入字符串；

              也可传入 i18n 字典格式: {"i18n": "key", "default": "兜底"}
- **url** (`str`): 按钮链接地址
- **icon_svg** (`str`): 可选 SVG 图标标记 (默认: "")

**返回值**: None 无返回值

**示例**:

```python
# 纯文本
router.register_home_entry(name="Dashboard", url="/Dashboard")

# i18n 字典格式
router.register_home_entry(
    name={"i18n": "core.router.entry_dashboard", "default": "Dashboard"},
    url="/Dashboard",
)

# 带 SVG 图标
router.register_home_entry(
    name="控制台",
    url="/console",
    icon_svg='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path d="M4 17l6-6-6-6"/></svg>',
)
```

---


##### `unregister_home_entries_by_owner(owner: str) -> int`

移除指定归属者注册的全部首页入口按钮

- **owner** (`str`): 归属者（模块名或适配器平台名）

**返回值** (`int`): 移除的入口数量

---


##### `_match_path(pattern: str, path: str) -> bool`（staticmethod）

通配符路径匹配

- **pattern** (`str`): 匹配模式
- **path** (`str`): 实际路径

**返回值** (`bool`): 是否匹配

**内部方法**

---


##### `_shadow_registration() -> bool`

**内部方法**
当前注册上下文是否属于影子 owner（影子 owner 的路由只登记不挂载）

**返回值** (`bool`): 是否影子注册上下文

---


##### `_mount_route(route: Any) -> Any`

**内部方法**
把 route 挂载到 Starlette app（全路由唯一挂载点）

影子 owner 注册的路由只登记不挂载：route 由调用方经
``_save_route_object`` 留档，counts 审计可见、reclaim 可清，
但对真实流量不可达。

- **route**: Any APIRoute / WebSocketRoute 路由对象

**返回值** (`Any`): 传入的路由对象（供 WS 等调用方留存）

---


##### `_save_route_object(namespace: str, full_path: str, kind: str, route: Any) -> None`

**内部方法**
记录 route 对象引用（kind ∈ {"http", "ws", "sse"}）

- **namespace** (`str`): 命名空间
- **full_path** (`str`): 完整路由路径
- **kind** (`str`): 路由类型
- **route** (`Any`): 路由对象

**返回值**: None 无返回值

---


##### `_take_saved_routes(namespace: str, full_path: str, kind: str) -> list[Any]`

**内部方法**
取出指定类型的已保存 route 对象（其它类型的索引条目保留）

- **namespace** (`str`): 命名空间
- **full_path** (`str`): 完整路由路径
- **kind** (`str`): 路由类型

**返回值** (`list[Any]`): 取出的路由对象列表（无记录时为空列表）

---


##### `_http_decorate(full_path: str, module_name: str, methods: list[str] | None = None, **kwargs: Any) -> Callable`

HTTP 路由装饰器内部实现

- **full_path** (`str`): 完整路由路径
- **module_name** (`str`): 命名空间
- **methods**: list[str] | None HTTP 方法列表（默认: ["POST"]）
- **kwargs**: 可选路由参数（summary / description / tags / response_model /

               deprecated / rate_limit / middlewares，其余键忽略）；
               middlewares 为前置/后置中间件函数或 FuncMiddleware 实例列表，
               按传入顺序登记到本路由完整路径（走既有路径中间件管线）
**返回值** (`Callable`): 装饰器（注册路由后原样返回被装饰函数）

**内部方法**

---


##### `_ws_decorate(full_path: str, module_name: str, **kwargs: Any) -> Callable`

WebSocket 路由装饰器内部实现

- **full_path** (`str`): 完整路由路径
- **module_name** (`str`): 命名空间
- **kwargs** (`WebSocket`): 注册参数（auth_handler / auto_accept / track，其余键忽略）

**返回值** (`Callable`): 装饰器（注册路由后原样返回被装饰函数）

**内部方法**

---


##### `_resolve_namespace(module_name_or_path: str, path: str | None) -> tuple[str, str]`

**内部方法**
解析装饰器路由的命名空间与路径

- 双参形态 ``@router.get("MyModule", "/path")``：显式命名空间，规则不变
- 单参形态 ``@router.get("/path")`` / ``@router.ws("api")``：命名空间
  自动归属当前 owner（模块/适配器加载上下文），与其余触发器
  （命令 / 事件处理器）的归属规则一致

- **module_name_or_path** (`str`): 双参时为模块名，单参时为路径
- **path** (`str | None`): 双参路径；单参形态为 None

**返回值**: tuple[str, str] (namespace, path)

**异常**: `ValueError` - 单参形态且无归属上下文时

---


##### `http(module_name_or_path: str, path: str | None = None, methods: list[str] | None = None, **kwargs: Any) -> Callable`

HTTP 路由装饰器

支持两种形态（推荐单参，与命令/事件触发器一致）：
- ``@router.http("/api/data")``：命名空间自动归属当前模块（加载上下文）
- ``@router.http("MyModule", "/api/data")``：显式命名空间

- **module_name_or_path** (`str`): 模块名称或路由路径（单参形态）
- **path** (`str | None`): 路由路径（双参形态时传入）
- **methods**: list[str] | None HTTP 方法列表 (默认: ["POST"])
- **kwargs**: 可选路由参数，支持键：rate_limit (str|dict 限流规则)、

               summary (str API 摘要)、description (str API 描述)、
               tags (list[str] API 标签)、response_model (type 响应模型)、
               deprecated (bool 是否废弃)、middlewares (list 路由级中间件，
               元素为前置/后置中间件函数或 FuncMiddleware 实例，
               按传入顺序登记到本路由完整路径)
**返回值** (`Callable`): 装饰器

**示例**:

```python
# 单参（推荐）：自动归属 模块名/api/data
@sdk.router.http("/api/data", methods=["GET", "POST"])
async def handle_data(request):
    return {"ok": True}
```

```python
# 双参：显式指定模块名
@sdk.router.http("MyModule", "/api/data", methods=["GET", "POST"])
async def handle_data(request):
    return {"ok": True}
```

---


##### `get(module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable`

GET 路由装饰器

单参形态 ``@router.get("/path")`` 命名空间自动归属当前模块；
双参形态 ``@router.get("MyModule", "/path")`` 显式指定。

- **module_name_or_path** (`str`): 模块名称或路由路径（单参形态）
- **path** (`str | None`): 路由路径（双参形态时传入）
- **kwargs**: 透传 :meth:`http` 的可选路由参数

**返回值** (`Callable`): 装饰器

---


##### `post(module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable`

POST 路由装饰器（单参/双参形态见 :meth:`get`）

- **module_name_or_path** (`str`): 模块名称或路由路径（单参形态）
- **path** (`str | None`): 路由路径（双参形态时传入）
- **kwargs**: 透传 :meth:`http` 的可选路由参数

**返回值** (`Callable`): 装饰器

---


##### `put(module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable`

PUT 路由装饰器（单参/双参形态见 :meth:`get`）

- **module_name_or_path** (`str`): 模块名称或路由路径（单参形态）
- **path** (`str | None`): 路由路径（双参形态时传入）
- **kwargs**: 透传 :meth:`http` 的可选路由参数

**返回值** (`Callable`): 装饰器

---


##### `delete(module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable`

DELETE 路由装饰器（单参/双参形态见 :meth:`get`）

- **module_name_or_path** (`str`): 模块名称或路由路径（单参形态）
- **path** (`str | None`): 路由路径（双参形态时传入）
- **kwargs**: 透传 :meth:`http` 的可选路由参数

**返回值** (`Callable`): 装饰器

---


##### `ws(module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable`

WebSocket 路由装饰器

单参形态 ``@router.ws("api")`` 命名空间自动归属当前模块（实际路径
``模块名/api``）；双参形态 ``@router.ws("MyModule", "/api")`` 显式指定。

- **module_name_or_path** (`str`): 模块名称或 WebSocket 路径（单参形态）
- **path**: str | None WebSocket 路径（双参形态时传入）
- **kwargs** (`WebSocket`): 注册参数：auth_handler (Callable 认证函数, 可选)、

               auto_accept (bool 是否自动 accept, 默认: True)、
               track (bool 连接登记, 默认: True；False 时连接不登记进连接池)
**返回值** (`Callable`): 装饰器

> **提示**
> 推荐单参注册与 auth_handler 进行连接确认，而非关闭 auto_accept。
> 仅在需要完全控制连接流程时才设置 auto_accept=False。

**示例**:

```python
# 单参（推荐）：自动归属 模块名/chat
@sdk.router.ws("chat")
async def chat(websocket):
    websocket.join_group("chat")
    await websocket.send_text("Hello!")
```

```python
# 双参：显式指定模块名
@sdk.router.ws("MyModule", "/ws/chat")
async def chat(websocket):
    await websocket.send_text("Hello!")
```

---


##### `sse(module_name_or_path: str, path: str | None = None, **kwargs: Any) -> Callable`

SSE (Server-Sent Events) 路由装饰器

单参形态 ``@router.sse("/events")`` 命名空间自动归属当前模块；
双参形态 ``@router.sse("MyModule", "/events")`` 显式指定。

- **module_name_or_path** (`str`): 模块名称或 SSE 端点路径（单参形态）
- **path**: str | None SSE 端点路径（双参形态时传入）
- **kwargs** (`SSE`): 注册参数：track (bool 连接登记, 默认: True)、

               summary (str API 摘要)、description (str API 描述)、
               tags (list[str] API 标签)、response_model (type 响应模型)、
               deprecated (bool 是否废弃)
**返回值** (`Callable`): 装饰器

**示例**:

```python
# 单参（推荐）：自动归属 模块名/events
@sdk.router.sse("/events")
async def event_stream(sse):
    sse.join_group("dashboard")
    while True:
        await sse.send({"msg": "hello"})
        await asyncio.sleep(1)
```

```python
# 双参：显式指定模块名
@sdk.router.sse("MyModule", "/logs")
async def log_stream(request, sse):
    token = request.query_params.get("token")
    while True:
        line = await get_next_log(token)
        await sse.send(line, event="log")
```

---


##### `_sse_decorate(full_path: str, module_name: str, **kwargs: Any) -> Callable`

SSE 路由装饰器内部实现

- **full_path** (`str`): 完整路由路径
- **module_name** (`str`): 命名空间
- **kwargs** (`SSE`): 注册参数，透传 :meth:`_register_sse_endpoint`

**返回值** (`Callable`): 装饰器（注册路由后原样返回被装饰函数）

**内部方法**

---


##### `register_http_route(module_name: str, path: str, handler: Callable, methods: list[str] | None = None, rate_limit: str | dict | None = None, summary: str | None = None, description: str | None = None, tags: list[str] | None = None, response_model: type | None = None, deprecated: bool | None = None) -> None`

注册HTTP路由

- **module_name** (`str`): 模块名称
- **path** (`str`): 路由路径
- **handler** (`Callable`): 处理函数
- **methods**: list[str] | None HTTP方法列表(默认["POST"])
- **rate_limit** (`str | dict | None`): 限流规则 (可选, 如 "10/minute")
- **summary**: str | None API 摘要 (可选)
- **description**: str | None API 描述 (可选)
- **tags**: list[str] | None API 标签 (可选)
- **response_model** (`type | None`): 响应模型 (可选)
- **deprecated** (`bool | None`): 是否废弃 (可选)

**返回值**: None 无返回值

**异常**: `ValueError` - 当路径和方法都已注册时抛出

---


##### `register_webhook(*args: Any, **kwargs: Any) -> None`

注册 HTTP 路由（适配器旧接口别名，原样转发 :meth:`register_http_route`）

- **args**: 位置参数，同 :meth:`register_http_route`（module_name, path, handler, ...）
- **kwargs**: 关键字参数，同 :meth:`register_http_route`

**返回值**: None 无返回值

**异常**: `ValueError` - 当路径和方法都已注册时抛出

---


##### `unregister_http_route(module_name: str, path: str) -> bool`

取消注册HTTP路由

- **module_name** (`str`): 模块名称
- **path** (`str`): 路由路径

**返回值** (`bool`): 是否成功取消注册

---


##### `_make_ws_endpoint_fn(full_path: str, module_name: str, wrapped_handler: Callable, wrapped_auth: Callable | None, auto_accept: bool, track: bool = True) -> Callable[[_NativeWebSocket], Awaitable[None]]`

**内部方法**
构建 WebSocket 端点处理函数（注册与恢复路由共用同一实现）

- **full_path** (`str`): 完整路由路径
- **module_name** (`str`): 模块名
- **wrapped_handler** (`Callable`): 已包装的 WebSocket 处理器
- **wrapped_auth** (`Callable | None`): 已包装的鉴权处理器（可为 None）
- **auto_accept** (`bool`): 是否自动 accept 连接
- **track** (`bool`): 是否将连接自动登记进连接池（ErisPulse.connections）

**返回值**: Callable[[_NativeWebSocket], Awaitable[None]] WebSocket 端点协程函数

**内部方法**

---


##### `_register_ws_endpoint(full_path: str, module_name: str, handler: Callable[[WebSocketConnection], Awaitable[Any]], auth_handler: Callable[[WebSocketConnection], Awaitable[bool]] | None = None, auto_accept: bool = DEFAULT_WS_AUTO_ACCEPT, track: bool = True) -> None`

WebSocket 路由注册内部实现

- **full_path** (`str`): 完整路由路径
- **module_name** (`str`): 命名空间
- **handler** (`Callable`): 用户 WebSocket 处理函数
- **auth_handler** (`Callable | None`): 认证函数（返回 False 时关闭连接）
- **auto_accept** (`bool`): 是否自动 accept 连接
- **track** (`bool`): 是否将连接登记进连接池

**返回值**: None 无返回值

**异常**: `ValueError` - 路径已注册时

**内部方法**

---


##### `register_websocket(module_name: str, path: str, handler: Callable[[WebSocketConnection], Awaitable[Any]], auth_handler: Callable[[WebSocketConnection], Awaitable[bool]] | None = None, auto_accept: bool = DEFAULT_WS_AUTO_ACCEPT, track: bool = True) -> None`

注册WebSocket路由

- **module_name** (`str`): 模块名称
- **path**: str WebSocket路径
- **handler**: Callable[[WebSocketConnection], Awaitable[Any]] 主处理函数
- **auth_handler**: Callable[[WebSocketConnection], Awaitable[bool]] | None 认证函数
- **auto_accept** (`bool`): 是否自动调用 websocket.accept()，默认 True
- **track** (`bool`): 是否将连接自动登记进连接池（默认 True；

              登记后可经 ``connections`` 广播 / 分组 / 跨模块查看）
**返回值**: None 无返回值

> **提示**
> 推荐使用 auth_handler 进行连接确认，而非关闭 auto_accept。
> auth_handler 在连接建立后执行，返回 False 会自动关闭连接。
> 仅在需要完全控制连接流程时才设置 auto_accept=False。

**异常**: `ValueError` - 当路径已注册时抛出

---


##### `unregister_websocket(module_name: str, path: str) -> bool`

取消注册WebSocket路由

有对象索引时按对象同一性精确删除并回收索引条目，
无索引条目时按 path 过滤兜底。

- **module_name** (`str`): 模块名称
- **path**: str WebSocket路径

**返回值** (`bool`): 是否成功取消注册

---


##### `register_sse(module_name: str, path: str, handler: Callable, **kwargs: Any) -> None`

注册 SSE (Server-Sent Events) 路由

SSE 路由为 HTTP GET 端点，返回 ``text/event-stream`` 流式响应。
处理器接收 ``SseEmitter`` 实例（以及可选的 ``HttpRequest``），
通过 ``sse.send()`` 推送事件，调用 ``sse.close()`` 断开连接。

- **module_name** (`str`): 模块名称
- **path**: str SSE 端点路径
- **handler** (`Callable`): 事件处理器, 签名: ``async def handler(sse)`` 或 ``async def handler(request, sse)``
- **kwargs** (`SSE`): 注册参数：track (bool 连接登记, 默认: True)、

               summary / description / tags / response_model / deprecated
**返回值**: None 无返回值

**异常**: `ValueError` - 当路径已注册时抛出

**示例**:

```python
async def event_stream(sse):
    for i in range(10):
        await sse.send({"count": i})
        await asyncio.sleep(1)
router.register_sse("MyModule", "/events", event_stream)
```

---


##### `unregister_sse(module_name: str, path: str) -> bool`

取消注册 SSE 路由

- **module_name** (`str`): 模块名称
- **path**: str SSE 路径

**返回值** (`bool`): 是否成功取消注册

---


##### `unregister_all_by_namespace(namespace: str) -> dict[str, int]`

清理指定命名空间下的所有路由

- **namespace** (`str`): 命名空间（适配器名或模块名）

**返回值** (`dict`): 清理统计 {"http_count": int, "websocket_count": int, "sse_count": int}

---


##### `unregister_all_by_owner(owner: str) -> dict[str, int]`

清理指定归属者注册的所有路由 / 中间件 / 首页入口

与 :meth:`unregister_all_by_namespace` 不同，本方法基于注册期间
通过 ``current_owner`` 自动追踪的归属关系进行清理，适用于"以平台名
为 owner、却用更细颗粒度命名空间（如 ``onebot11_default``）注册路由"
的适配器热重载场景，也用于模块卸载时的兜底清理（覆盖中间件与
首页入口等不携带命名空间的资源）。

- **owner** (`str`): 归属者（适配器平台名或模块名）

**返回值** (`dict`): 清理统计 {"http_count", "websocket_count", "sse_count", "middleware_count", "home_entry_count"}

---


##### `list_namespaces() -> dict[str, dict[str, list[str]]]`

列出所有已注册的命名空间及其路由

**返回值**: dict {namespace: {"http": [paths], "websocket": [paths], "sse": [paths]}}

**示例**:

```python
router.list_namespaces()
{
    "onebot11": {
        "http": ["/onebot11/webhook", "/onebot11/callback"],
        "websocket": ["/onebot11/ws"],
        "sse": ["/onebot11/events"]
    }
}
```

---


##### `get_module_routes(module_name: str) -> dict[str, list[dict]]`

获取指定命名空间的详细路由信息

与 list_namespaces() 不同，此方法返回每个路由的详细信息：
- HTTP 路由包含路径和 HTTP 方法列表
- WebSocket 路由包含路径和是否需要认证
- SSE 路由包含路径和流式标记

- **module_name** (`str`): 模块/平台名称

**返回值**: {"http": [...], "websocket": [...], "sse": [...]}

   http: [{"path": str, "methods": [str]}]
   websocket: [{"path": str, "auth": bool}]
   sse: [{"path": str, "streaming": true}]

**示例**:

```python
router.get_module_routes("onebot11")
{
    "http": [{"path": "/onebot11/webhook", "methods": ["POST"]}],
    "websocket": [{"path": "/onebot11/ws", "auth": true}],
    "sse": [{"path": "/onebot11/events", "streaming": true}]
}
```

---


##### `get_module_urls(module_name: str) -> dict[str, Any]`

获取指定命名空间的完整连接 URL

在 get_module_routes() 的基础上拼接 base_url，生成可直接使用的完整 URL。
HTTP 路由使用 base_url 前缀，WebSocket 路由自动将 http/https 转换为 ws/wss，
SSE 路由使用 base_url 前缀（HTTP）。

- **module_name** (`str`): 模块/平台名称

**返回值**: {

    "base_url": str,
    "http": [{"path": str, "method": str, "url": str}],
    "websocket": [{"path": str, "url": str}],
    "sse": [{"path": str, "url": str}]
}

**示例**:

```python
# 假设 base_url = "http://localhost:8080"
router.get_module_urls("onebot11")
{
    "base_url": "http://localhost:8080",
    "http": [
        {"path": "/onebot11/webhook", "method": "POST",
         "url": "http://localhost:8080/onebot11/webhook"}
    ],
    "websocket": [
        {"path": "/onebot11/ws",
         "url": "ws://localhost:8080/onebot11/ws"}
    ],
    "sse": [
        {"path": "/onebot11/events",
         "url": "http://localhost:8080/onebot11/events"}
    ]
}
```

---


##### `get_module_urls_matching(prefix: str) -> dict[str, Any]`

获取指定前缀的所有命名空间的聚合连接 URL

适配器多账户场景下，路由可能注册为 ``yunhu_bot1``、``yunhu_bot2`` 等命名空间。
此方法按前缀匹配聚合所有相关命名空间的路由信息。

- **prefix** (`str`): 命名空间前缀（如 "yunhu"，匹配 prefix 本身及 prefix_* 命名空间）

**返回值**: {

    "base_url": str,
    "http": [{"path": str, "method": str, "url": str, "namespace": str}],
    "websocket": [{"path": str, "url": str, "namespace": str}],
    "sse": [{"path": str, "url": str, "namespace": str}]
}

**示例**:

```python
# 命名空间: yunhu_bot1, yunhu_bot2, onebot11
router.get_module_urls_matching("yunhu")
{
    "base_url": "http://localhost:8080",
    "http": [
        {"path": "/yunhu_bot1/webhook", "method": "POST",
         "url": "http://localhost:8080/yunhu_bot1/webhook",
         "namespace": "yunhu_bot1"},
        {"path": "/yunhu_bot2/webhook", "method": "POST",
         "url": "http://localhost:8080/yunhu_bot2/webhook",
         "namespace": "yunhu_bot2"}
    ],
    "websocket": [],
    "sse": []
}
```

---


##### `group(module_name: str, prefix: str, **kwargs: Any) -> RouteGroup`

创建路由分组

- **module_name** (`str`): 模块名称 (必填)
- **prefix** (`str`): 路由前缀
- **kwargs**: 分组可选参数：version (str 版本号)、tags (list[str] API 标签)、

               middlewares (list 分组中间件)，透传 :class:`RouteGroup`
**返回值** (`RouteGroup`): 路由分组实例

**示例**:

```python
api = sdk.router.group("MyModule", "/api", version="1")
@api.get("/users")
async def users(request):
    return {"users": []}
```

---


##### `_rate_limit_client_ip(request: Request) -> str`

限流键客户端地址

默认取直连地址（``request.client.host``）；配置
``ErisPulse.router.rate_limit_trust_proxy`` 为 true 后取
``X-Forwarded-For`` 首个地址（仅在可信反向代理后启用，避免伪造）。

- **request** (`Request`): 请求对象

**返回值** (`str`): 用于限流键的客户端地址

---


##### `_apply_rate_limit(full_path: str, limit: str | dict) -> None`

为路由应用限流（以路径级前置中间件实现，超限返回 429）

- **full_path** (`str`): 完整路由路径
- **limit** (`str | dict`): 限流规则（见 :meth:`_parse_rate_limit`）

**返回值**: None 无返回值

**内部方法**

---


##### `_parse_rate_limit(limit: str | dict) -> tuple[int, int]`（staticmethod）

解析限流规则

- **limit** (`str|dict`): 限流规则（"10/minute" 形式或 {"requests": int, "window": 秒}）

**返回值**: tuple[int, int] (max_requests, window_seconds)；未识别的时间单位按 60 秒处理

**内部方法**

---


##### `setup_cors(allow_origins: list[str] | None = None, allow_methods: list[str] | None = None, allow_headers: list[str] | None = None, allow_credentials: bool = False, max_age: int = DEFAULT_CORS_MAX_AGE_SECS, expose_headers: list[str] | None = None) -> None`

配置 CORS

- **allow_origins** (`list[str] | None`): 允许的来源 (默认: ["*"])
- **allow_methods** (`list[str] | None`): 允许的方法 (默认: ["*"])
- **allow_headers** (`list[str] | None`): 允许的头 (默认: ["*"])
- **allow_credentials** (`bool`): 允许凭据 (默认: False)
- **max_age** (`int`): 预检缓存时间秒数 (默认: 600)
- **expose_headers** (`list[str] | None`): 暴露的响应头 (可选)

**返回值**: None 无返回值

**示例**:

```python
sdk.router.setup_cors(
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST"],
)
```

---


##### `setup_security_headers(headers: dict[str, str] | None = None) -> None`

配置安全响应头

- **headers** (`dict[str, str] | None`): 自定义安全头 (可选, 会合并默认值)

**返回值**: None 无返回值

**示例**:

```python
sdk.router.setup_security_headers({
    "Strict-Transport-Security": "max-age=31536000",
})
```

---


##### `disable_docs() -> None`

关闭 API 文档端点（生产环境推荐）

**返回值**: None 无返回值

**示例**:

```python
sdk.router.disable_docs()
```

---


##### `set_docs_info(title: str | None = None, description: str | None = None) -> None`

更新 API 文档信息

- **title** (`str | None`): 文档标题 (可选)
- **description** (`str | None`): 文档描述 (可选)

**返回值**: None 无返回值

---


##### `_apply_config() -> None`

从配置文件自动应用 CORS 和安全头（失败记 warning，不中断启动）

**返回值**: None 无返回值

**内部方法**

---


##### `_on_router_config_changed(_data: dict) -> None`

router 中间件配置变更回调：CORS/安全头需重启进程才能生效，变化时告警

- **_data** (`dict`): 配置事件数据（未使用）

**返回值**: None 无返回值

---


##### `get_app() -> FastAPI`

获取FastAPI应用实例

**返回值** (`FastAPI`): 应用实例

---


##### `_get_local_ips() -> None`

获取本机局域网IP地址（写入 _local_ips；失败仅记日志）

**返回值**: None 无返回值

**内部方法**

---


##### `_build_ssl_context_from_pem(cert_pem: str, key_pem: str) -> ssl.SSLContext`（staticmethod）

**内部方法**
从 PEM 文本内容构建 SSLContext

证书/密钥写入临时文件（load_cert_chain 需要文件路径），加载完成后
立即删除临时文件——PEM 内容不落盘残留。

- **cert_pem** (`str`): 证书 PEM 文本
- **key_pem** (`str`): 密钥 PEM 文本

**返回值** (`ssl.SSLContext`): 已加载证书链的 TLS 服务端上下文

---


##### `_create_uvicorn_server(config: uvicorn.Config) -> tuple[uvicorn.Server, Callable[[], Any]]`

构建 uvicorn.Server 并解析内嵌启动入口（私有接口缺失时告警回退）

**内部方法**
内嵌启动优先调用私有方法 ``Server._serve()``（不执行 ``serve()`` 的
``capture_signals``，进程信号仍由 SDK 管理），该接口自 uvicorn
0.34.0 引入且属私有 API。兼容性按能力探测判定（仅检查接口是否存在、
不比较版本）；缺失时告警并回退公开 ``serve()``（服务期间进程信号由
uvicorn 暂时接管）。已验证范围见 :data:`UVICORN_COMPAT_RANGE`（与
pyproject.toml 锁定一致）。

- **config** (`uvicorn.Config`): 已构建的服务器配置

**返回值**: tuple[uvicorn.Server, Callable[[], Any]] ``(server, serve_entry)``

         二元组——Server 实例与启动协程工厂（调用即返回待调度协程，
         供 ``asyncio.create_task`` 使用）

---


##### `async start(host: str = DEFAULT_SERVER_HOST, port: int = DEFAULT_SERVER_PORT, ssl_certfile: str | None = None, ssl_keyfile: str | None = None, *, ssl_cert: str | None = None, ssl_key: str | None = None) -> None`

启动路由服务器

SSL 支持两种配置方式（内容优先于路径）：

- 路径方式：``ssl_certfile`` / ``ssl_keyfile`` 传入证书/密钥文件路径
- 内容方式：``ssl_cert`` / ``ssl_key`` 直接传入 PEM 文本内容
  （适合容器/无文件系统场景，框架落盘临时文件构建 SSLContext 后即删除）

- **host** (`str`): 监听地址(默认"0.0.0.0")
- **port** (`int`): 监听端口(默认8000)
- **ssl_certfile**: str | None SSL证书路径
- **ssl_keyfile**: str | None SSL密钥路径
- **ssl_cert**: str | None SSL证书 PEM 文本内容（优先于 ssl_certfile）
- **ssl_key**: str | None SSL密钥 PEM 文本内容（优先于 ssl_keyfile）

**返回值**: None 无返回值

**异常**: `RuntimeError` - 当服务器已在运行时抛出

.. note:
```
端口被占用时不视为致命错误：服务器不启动，但机器人继续运行。
```

---


##### `async _stop_uvicorn_listener() -> None`

仅停止 uvicorn 监听（不清理路由等应用状态，供 reload 复用）

与 :meth:`stop` 的区别：stop 面向完整关停（路由 / 限流任务 / 命名
空间一并清理），本方法只停服务器进程本体，模块注册的路由全部保留。

**返回值**: None 无返回值

**内部方法**

---


##### `async _launch_uvicorn(params: dict[str, Any]) -> bool`

以给定参数构建并启动 uvicorn 服务器（reload 复用）

内联 PEM 优先于证书路径（与 :meth:`start` 同口径）；启动后等待
uvicorn 完成监听绑定，启动失败（端口被抢占、绑定异常）返回 False。

- **params** (`dict[str, Any]`): 服务器参数（host / port / ssl_certfile / ssl_keyfile

               / ssl_cert / ssl_key）
**返回值** (`bool`): 服务器是否成功进入监听状态

**内部方法**

---


##### `async reload(host: str | None = None, port: int | None = None, ssl_certfile: str | None = None, ssl_keyfile: str | None = None, *, ssl_cert: str | None = None, ssl_key: str | None = None) -> bool`

运行时热重载路由服务器（host / port / SSL），无需进程重启

复用同一 FastAPI 应用实例，模块已注册的 http / ws / sse 路由全部
保留。参数缺省时沿用当前生效配置（``start()`` 记录的参数）。

切换顺序保证 **返回 False = 旧服务保持可用**：先验证新 SSL 配置
可构建，再停止旧监听并以新参数重建；新监听启动失败（端口被抢占、
绑定异常）时以旧配置重新拉起服务。

- **host** (`str | None`): 监听地址（缺省沿用当前值）
- **port** (`int | None`): 监听端口（缺省沿用当前值）
- **ssl_certfile**: str | None SSL证书路径（缺省沿用当前值）
- **ssl_keyfile**: str | None SSL密钥路径（缺省沿用当前值）
- **ssl_cert**: str | None SSL证书 PEM 文本内容（优先于 ssl_certfile）
- **ssl_key**: str | None SSL密钥 PEM 文本内容（优先于 ssl_keyfile）

**返回值** (`bool`): 重载是否成功；False 时旧配置服务保持可用

**示例**:

```python
await router.reload(port=9000)  # 修改监听端口
await router.reload(ssl_cert=new_pem, ssl_key=new_key)  # 热更换证书
```

---


##### `_check_port_available(host: str, port: int) -> None`

检测端口是否被占用（有进程正在监听）

以 ``connect`` 探测端口是否有活跃监听者；``TIME_WAIT`` 残留不视为占用。

- **host** (`str`): 监听地址
- **port** (`int`): 监听端口

**返回值**: None 无返回值

**异常**: `RuntimeError` - 当端口被占用时抛出，携带友好的错误提示

---


##### `_start_rate_limit_cleanup() -> None`

**内部方法**
启动限流存储的定期清理后台任务

定期扫描 _rate_limit_store，移除窗口已过期的 IP 记录。

**返回值**: None 无返回值

---


##### `_stop_rate_limit_cleanup() -> None`

**内部方法**
停止限流存储定期清理任务（幂等）

**返回值**: None 无返回值

---


##### `_cleanup_expired_rate_limits() -> int`

**内部方法**
清除过期的限流记录

扫描 _rate_limit_store，移除所有时间戳均已超出限流窗口的条目。

**返回值** (`int`): 被清除的条目数

---


##### `_clear_registration_state() -> None`

**内部方法**
清空服务端连接登记与路由 / 中间件 / 归属注册表

各步独立容错：单步失败记 warning 并继续后续步骤。
客户端出站连接不受影响（仅清 kind="server" / "sse"）。

**返回值**: None 无返回值

---


##### `async stop() -> None`

停止服务器并清理所有路由

**返回值**: None 无返回值

---


##### `_reset_route_state() -> None`

**内部方法**
回收路由注册表：限流清理任务、连接登记、路由 / 中间件 / 归属索引，并重建核心路由

未启动监听（仅注册路由 / 嵌入式宿主自行挂载 app）时由 ``sdk.uninit()``
直接调用；app 从未创建时无已挂载路由，跳过重建。

---


##### `_format_display_url(url: str) -> str`

格式化URL显示

- **url** (`str`): 原始URL

**返回值** (`str`): 格式化后的URL

---

