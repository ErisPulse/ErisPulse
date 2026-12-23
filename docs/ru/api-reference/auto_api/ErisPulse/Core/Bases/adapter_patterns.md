# `ErisPulse.Core.Bases.adapter_patterns` 模块

---

## 模块概述


ErisPulse 适配器通信模式基类

提供三类「半成品」基类，子类只实现平台特有的钩子，生命周期编排（后台任务
归属、重连退避、路由注册与按 owner 清理）由基类完成：

- :class:`AccountAdapter`——按账户组织的连接型适配器：每个账户一条连接、
  一个接收任务。子类实现 ``open_account``（建连）与 ``run_account``（收事件）
  两个钩子；重连退避、任务归属、启停、下线上报由基类完成
- :class:`PollingAdapter`——HTTP 轮询型平台（Telegram getUpdates 型）：
  子类实现 ``fetch_events`` / ``convert_one`` 两个钩子即可获得带指数退避的
  常驻轮询循环
- :class:`WebhookAdapter`——HTTP 回调型平台：子类实现 ``convert`` 钩子
  （可选覆写 ``verify_payload`` / ``verify_request`` 做签名 / Token 校验、
  ``handle_challenge`` 应答平台连接验证、``convert_events`` 拆分批量事件、
  ``build_response`` 自定义应答）即可获得自动注册与自动清理的回调接收路由

> **提示**
> 1. 三个基类都不需要子类实现 start / shutdown（基类已管）
> 2. ``epsdk create adapter --template polling / webhook`` 可直接生成对应骨架
> 3. 多账户的连接型平台优先用 :class:`AccountAdapter`：账户遍历、每账户任务、
> 重连、下线上报不再由适配器各写一遍

---

## 类列表


### `class AccountHandle`

账户句柄：传给 :class:`AccountAdapter` 各钩子，标识「当前在为哪个账户工作」

- **name**: 账户名（配置键名）
- **config**: 账户配置对象（``AccountConfigClass`` 实例）


#### 方法列表


##### `platform -> str`（property）

本适配器的平台名

---


##### `async emit(event: dict[str, Any]) -> None`

提交一条该账户收到的 OneBot12 事件

事件的 ``platform`` 与 ``self.platform`` 取适配器注册时的平台名，
转换器填写的值被覆盖；``self.user_id`` 取经 :meth:`set_bot_id` 登记
的 bot_id，``self.account_id`` 取账户名，事件自带的值保留。

- **event**: 转换器产出的 OneBot12 事件字典

---


##### `set_bot_id(bot_id: str) -> None`

登记该账户的机器人用户 ID

登记后经 :meth:`emit` 提交的事件 ``self.user_id`` 取该值；
同时回写到适配器的 bot_id 注册表。

- **bot_id**: 平台侧的机器人用户 ID

---


### `class AccountAdapter(BaseAdapter)`

按账户组织的连接型适配器基类（抽象）

每个启用的账户对应一条连接与一个接收任务。子类实现两个钩子：

- :meth:`open_account`——为账户建连（登录、握手、探测 bot_id），完成后返回
- :meth:`run_account`——在该账户的连接上接收并提交事件，连接断开时返回
  或抛出异常

基类负责：遍历启用账户、每账户一个归属本平台的任务、连接断开后的指数退避
重连、关闭时取消任务并上报下线。``run_account`` 内不需要写任何重试逻辑。

账户的上线 / 心跳 / 下线沿用 :meth:`BaseAdapter.emit_meta`。

> **提示**
> 1. ``open_account`` 抛出异常表示该账户无法启动：留痕后跳过，不影响其它账户
> 2. 连接保持超过 ``ACCOUNT_ADAPTER_STABLE_SECS`` 秒后断开视为正常断线，
> 重连退避从基数重新计起
> 3. 账户配置缺少必填项时在 ``open_account`` 内抛出异常，或声明
> ``account_ready`` 返回 False 跳过

**示例**:

```python
class TelegramAdapter(AccountAdapter):
    async def open_account(self, account):
        me = await self.call_api("getMe", _account_id=account.name)
        account.set_bot_id(str(me["data"]["id"]))
        await self.emit_meta("connect", account.bot_id)

    async def run_account(self, account):
        offset = 0
        while True:
            resp = await self.call_api("getUpdates", _account_id=account.name,
                                         offset=offset)
            for update in resp["data"]:
                offset = update["update_id"] + 1
                event = self.converter.convert(update)
                if event:
                    await account.emit(event)
```


#### 方法列表


##### `account_ready(account: AccountHandle) -> bool`

账户是否具备启动条件（可选覆写，默认放行）

用于检查必填配置（如 ``account.config.token``）。返回 False 时该账户
被跳过并留痕。

- **account**: 账户句柄

**返回值**: 是否启动该账户

---


##### `async open_account(account: AccountHandle) -> None`

为账户建立连接（抽象，子类必须实现）

完成登录、握手、bot_id 探测等一次性工作后返回。上线上报经
``await self.emit_meta("connect", account.bot_id)``。
抛出异常表示该账户无法启动。

- **account**: 账户句柄

---


##### `async run_account(account: AccountHandle) -> None`

在账户连接上接收并提交事件（抽象，子类必须实现）

连接断开时返回或抛出异常，基类按退避策略重新调用
:meth:`open_account` 与本方法。方法内不需要写重试。

- **account**: 账户句柄

---


##### `async close_account(account: AccountHandle) -> None`

账户收尾钩子（可选覆写，默认空实现）

账户任务结束后调用，用于关闭账户级连接。下线上报由基类完成。

- **account**: 账户句柄

---


##### `async _emit_account_event(account: AccountHandle, event: dict[str, Any]) -> None`

**内部方法**
补齐 ``platform`` / ``self`` 后提交事件

``platform`` 取适配器注册时的平台名（覆盖转换器填写的值）；
``self`` 事件自带时保留其内容，仅补缺失的键。

- **account**: 账户句柄
- **event** (`OneBot12`): 事件字典

---


##### `async start() -> None`

启动适配器：为每个具备启动条件的启用账户拉起连接任务后返回

单个账户启动失败只影响该账户（状态记为 failed 并留痕）。
未经适配器管理器注册（无平台名）时不启动任何账户：账户任务与钩子内
登记的资源都以平台名为 owner，没有平台名就没有归属，无法回收。
子类通常无需覆写；需要一次性初始化（如创建转换器）时可覆写并在
``await super().start()`` 前补充逻辑。

---


##### `async _supervise_account(account: AccountHandle) -> None`

**内部方法**
账户任务的监督循环：建连 → 接收 → 断开后退避重连

``open_account`` 每次重连前重新调用；连续失败按指数退避，连接保持超过
稳定阈值后退避归零。适配器停止时任务被取消，循环随之结束。

---


##### `_account_owner_scope()`

**内部方法** 账户钩子执行期间的 owner 上下文（平台名；未注册时为空上下文）

---


##### `async _finish_account(account: AccountHandle, *, connected: bool) -> None`

**内部方法**
账户任务退出后的统一收尾：关闭连接、上报下线

- **account**: 账户句柄
- **connected**: 本次是否完成过建连；未建连成功的不上报下线

---


##### `_set_account_state(name: str, state: str) -> None`

**内部方法** 更新账户连接状态

---


##### `async shutdown() -> None`

关闭适配器：停止全部账户任务并等待退出

逐个取消账户任务并等待；下线上报在各账户任务的收尾中完成，
子类无需逐账户处理。

---


##### `account_states() -> dict[str, str]`

各账户的连接状态

**返回值**: ``{账户名: 状态}``，状态为 connecting / online / reconnecting /

         offline / failed 之一；未启动的账户不在结果中

---


### `class PollingAdapter(BaseAdapter)`

HTTP 轮询型适配器基类（抽象）

适用于"客户端定时拉取事件"的平台（Telegram getUpdates 型）。基类以
spawn-返回式实现 ``start()``：经 :meth:`BaseAdapter.spawn_client_loop`
拉起轮询循环后立即返回；循环内拉取失败自动留痕并指数退避（基数
``POLLING_ADAPTER_BACKOFF_BASE_SECS`` 秒、上限
``POLLING_ADAPTER_BACKOFF_MAX_SECS`` 秒），成功后归零重计。

子类最小实现面：

- :meth:`fetch_events`——拉一批平台原生事件
- :meth:`convert_one`——单条原生事件转 OneBot12（返回 None 跳过）
- :meth:`call_api`——平台 API 调用（BaseAdapter 既有抽象）

> **提示**
> 1. 轮询间隔默认取类属性 ``poll_interval``（5 秒）；声明了含
> ``poll_interval`` 字段的 ConfigClass 时自动改用配置值
> 2. ``shutdown()`` 无需子类处理：轮询循环经 owner（平台名）归属，
> 适配器停止时框架自动取消
> 3. 拉取与转换异常由基类统一捕获退避，循环内无需写 try/except

**示例**:

```python
class TelegramAdapter(PollingAdapter):
    poll_interval = 3.0

    async def fetch_events(self):
        resp = await self.sdk.client.get(f"{self.cfg.endpoint}/getUpdates")
        data = await resp.json()
        return data.get("result", [])

    def convert_one(self, raw):
        return MyConverter().convert(raw)
```


#### 方法列表


##### `async start() -> None`

启动轮询适配器（spawn-返回式）

拉起归属本平台的轮询循环后立即返回：启动即成功，平台不可达等
拉取失败由循环内的指数退避处理，不阻塞框架启动链。

子类通常无需覆写；需要一次性初始化（如登录）时可覆写并在
``await super().start()`` 前后补充逻辑。

---


##### `async _poll_loop() -> None`

常驻轮询循环：拉取 → 逐条转换上报 → 休眠

**内部方法**
拉取/转换异常统一捕获：WARNING 留痕 + 指数退避后重试；
asyncio.CancelledError 原样上抛（owner 取消即停止）。

---


##### `_resolve_poll_interval() -> float`

解析生效的轮询间隔

优先取 ConfigClass 声明的 ``poll_interval`` 配置值（实时读取，
热更新生效）；未声明或值非法（非正数）时回退类属性默认值。

**返回值**: 生效的轮询间隔（秒）

---


##### `async fetch_events() -> list[Any]`

拉取一批平台原生事件（抽象，子类必须实现）

建议实现为一次平台 API 调用（如 getUpdates），返回本轮全部
原生事件；无新事件时返回空列表。抛出的异常由基类统一退避处理。

**返回值**: 平台原生事件列表

---


##### `convert_one(raw: Any) -> dict[str, Any] | None`

单条原生事件转 OneBot12 标准格式（抽象，子类必须实现）

- **raw** (`fetch_events`): 返回的单条原生事件

**返回值** (`OneBot12`): 事件字典；无法识别的事件返回 None（跳过不上报）

---


##### `async shutdown() -> None`

关闭轮询适配器（默认空实现）

轮询循环经 owner（平台名）归属：适配器停止时框架按归属自动取消，
子类无需管理任务句柄；有平台侧会话需要显式登出时可覆写本方法。

---


### `class WebhookAdapter(BaseAdapter)`

HTTP 回调型适配器基类（抽象）

适用于"平台主动推送回调"的平台。基类的 ``start()`` 在框架 router 上
注册接收路由（最终路径 ``/{平台名}/webhook``，与 ws-server 模板的
``/{平台名}/ws`` 同一命名空间约定），注册包在 ``owner_scope`` 中使
适配器卸载时按 owner 自动清理；回调处理器完成「挑战应答 → 校验 →
解析 → 转换 → 上报」的固定编排。请求体先于校验读取（原始字节可供
签名校验，``request.json()`` 仍可正常使用）。

子类最小实现面：

- :meth:`convert`——回调载荷转 OneBot12（返回 None 跳过）
- :meth:`call_api`——平台 API 调用（BaseAdapter 既有抽象）
- 可选覆写 :meth:`verify_request`——请求校验（默认放行；仅凭请求头 /
  查参数即可判定时使用）
- 可选覆写 :meth:`verify_payload`——带原始请求体的校验（HMAC / 时间戳
  签名等需要原始字节的平台使用；返回 None 时回落到 ``verify_request``）
- 可选覆写 :meth:`handle_challenge`——平台连接验证应答（飞书
  url_verification / 企微 echostr 等；返回非 None 即作为响应直接返回）
- 可选覆写 :meth:`convert_events`——单次回调携带多条事件的拆分
  （默认调用 ``convert`` 得到单条）
- 可选覆写 :meth:`build_response`——自定义应答体（默认 ``{"status": "ok"}``）

> **提示**
> 1. ``shutdown()`` 无需子类处理：路由经 owner 归属自动清理
> 2. 回调地址可经 ``sdk.adapter.get_connection_info(platform)`` 或
> ``sdk.router.get_module_urls(platform)`` 查询后填到平台后台
> 3. 校验失败的请求返回 403，载荷解析失败返回 400；GET / HEAD 请求用于
> 平台连通性探测与挑战应答（经 ``http_methods`` 声明，默认含三种方法）

**示例**:

```python
class DiscordAdapter(WebhookAdapter):
    def verify_request(self, request) -> bool:
        return request.headers.get("x-signature") == self._sign()

    def convert(self, payload):
        return MyConverter().convert(payload)
```


#### 方法列表


##### `async start() -> None`

启动回调适配器：注册接收路由后返回

路由注册在 ``owner_scope(平台名)`` 下进行（框架在启动链上本已注入
owner，此处显式包住以保证脱离管理器直接调用 ``start()`` 时归属
同样正确），适配器停止/卸载时按 owner 自动清理，无需子类注销。

子类通常无需覆写；需要同时拉起辅助任务（如心跳）时可覆写并在
``await super().start()`` 前后补充逻辑。

---


##### `async _webhook_handler(request: HttpRequest) -> Any`

回调接收处理器：挑战应答 → 校验 → 解析 → 转换 → 上报

**内部方法**
固定编排不允许子类干预顺序；自定义逻辑经 handle_challenge /
verify_payload / verify_request / convert_events / build_response
各钩子注入。校验失败返回 (denied, 403)，载荷非法返回 (bad request, 400)，
默认返回 ``{"status": "ok"}``。

- **request**: 框架注入的 HTTP 请求包装

**返回值** (`HTTP`): 响应（dict 或 (body, status) 元组）

---


##### `handle_challenge(request: HttpRequest, body: bytes) -> Any`

平台连接验证 / 挑战应答钩子（可选覆写，默认不处理）

平台在配置回调地址时发送的验证请求（飞书 ``url_verification``、企业微信
URL 校验等）：返回非 None 值即作为本次请求的响应直接返回（dict 或
``(body, status)`` 元组），返回 None 继续后续校验与事件转换。可为同步
或异步方法。

- **request**: 框架注入的 HTTP 请求包装
- **body**: 原始请求体字节

**返回值**: 挑战应答；非挑战请求返回 None

**示例**:

```python
def handle_challenge(self, request, body):
    if request.method == "POST":
        payload = json.loads(body)
        if payload.get("type") == "url_verification":
            return {"challenge": payload.get("challenge")}
    return None
```

---


##### `verify_payload(request: HttpRequest, body: bytes) -> 'bool | Awaitable[bool | None] | None'`

带原始请求体的校验钩子（可选覆写）

需要原始字节计算签名（HMAC-SHA256、时间戳 + nonce 防重放等）的平台
使用本钩子；返回 None 时回落到 :meth:`verify_request`。可为同步或
异步方法。

- **request**: 框架注入的 HTTP 请求包装（headers / query_params 可用）
- **body**: 原始请求体字节

**返回值**: 是否放行；None 表示交由 verify_request 判定

---


##### `verify_request(request: HttpRequest) -> 'bool | Awaitable[bool]'`

回调请求校验钩子（可选覆写，默认放行）

用于签名 / Token 校验：返回 False 时基类直接以 403 回绝且不进入
事件转换。默认实现恒放行（平台无校验要求时无需覆写）。可为同步或
异步方法；需要原始请求体时改用 :meth:`verify_payload`。

- **request**: 框架注入的 HTTP 请求包装（headers / query_params 可用）

**返回值**: 是否放行

**示例**:

```python
def verify_request(self, request) -> bool:
    cfg = self.cfg
    if not cfg.token:
        return True  # 未配置 Token 时放行
    auth = request.headers.get("authorization", "")
    return auth == f"Bearer {cfg.token}"
```

---


##### `convert(payload: Any) -> dict[str, Any] | None`

回调载荷转 OneBot12 标准格式（抽象，子类必须实现）

- **payload**: 请求 JSON 载荷

**返回值** (`OneBot12`): 事件字典；无法识别的载荷返回 None（跳过上报）

---


##### `convert_events(payload: Any) -> 'list[dict[str, Any]] | Awaitable[list[dict[str, Any]] | None] | None'`

单次回调拆分为多条事件（可选覆写）

平台一次回调携带事件数组（飞书 v2 的 ``events`` 等）时覆写本钩子返回
事件字典列表；默认调用 :meth:`convert` 得到单条（None 时视为无事件）。
可为同步或异步方法。

- **payload**: 请求 JSON 载荷

**返回值** (`OneBot12`): 事件字典列表；无事件返回空列表或 None

---


##### `build_response(payload: Any, events: 'list[dict[str, Any]] | None') -> Any`

自定义应答体（可选覆写，默认 ``{"status": "ok"}``）

平台对回调响应体有要求（特定 JSON 结构 / 加密应答）时覆写；返回 dict
或 ``(body, status)`` / ``(body, status, headers)`` 元组。

- **payload**: 请求 JSON 载荷
- **events**: 本次上报的事件列表

**返回值** (`HTTP`): 响应

---


##### `async shutdown() -> None`

关闭回调适配器（默认空实现）

接收路由经 owner（平台名）归属：适配器停止/卸载时框架按 owner
自动清理，子类无需手动注销路由。

---

