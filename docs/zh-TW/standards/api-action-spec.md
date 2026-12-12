# ErisPulse API 動作標準

> [!TIP]
> **何時需要閱讀本文**：當你在適配器中實現 Api DSL 標準動作（get_user_info / delete_message 等），或在模組中跨平台呼叫這些標準動作、需要確認參數與 data 字段時對照本文。不需要則跳過。

本文檔定義 ErisPulse 適配器中 **OneBot12 標準 API 動作**的統一介面規範，使模組開發者可以面向標準介面編程，由適配器負責映射到平台原生 API。

> **涵蓋範圍**：OneBot12 標準動作中，`ApiDSL` 提供使用者 / 群組 / 頻道（Guild）/
> 消息管理 / 元（Meta）常規介面的強類型方法（`send_message` 由
> `SendDSL.Raw_ob12` 承擔）。檔案資源動作（upload_file / get_file）框架預設可用，見 §3.5。
> 平台擴展動作經 `Api.call("prefix.action", ...)` 呼叫。
> 規範中的 31 個動作均有 SDK 呼叫入口：使用者 3、群組 6、頻道 12、消息 2、檔案 4、元動作 4；
> 兩個分片動作按階段拆成 Python 方法。入口存在不代表具體適配器支援，必須核對實際實現與 `get_supported_actions`。

## 1. 設計背景

ErisPulse 以 OneBot12 為訊息、事件和動作的協定基線，並提供框架便利介面與擴展；各適配器的實際覆蓋需要分別驗證，不能由 SDK 存在方法推斷為全面相容。

`ApiDSL` 透過提供強類型的標準動作方法，解決這一問題：

```
模組程式碼（跨平台統一）             適配器實現（平台特定）
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  適配器 call_api / 覆蓋
adapter.Api.get_group_list()      →  適配器 call_api / 覆蓋
adapter.Api.delete_message("id")  →  適配器 call_api / 覆蓋
```

## 2. 三層 DSL 並行結構

ErisPulse 適配器有三個並行的 DSL 內部類，各司其職：

```
BaseAdapter
├── Send(SendDSL)       ← 消息發送（Text/Image/Raw_ob12）
├── Request(RequestDSL)  ← 請求操作（accept/reject）
└── Api(ApiDSL)          ← 標準 API 動作（使用者/群組/頻道/消息管理/檔案/元）★
```

| DSL | 職責 | 方法風格 | 回傳值 |
|-----|------|---------|--------|
| `Send` | 發送訊息 | 串鏈 + `asyncio.Task` | 標準回應 |
| `Request` | 處理請求事件 | `asyncio.Task` | 標準回應 |
| `Api` | 查詢/管理操作 | `async` 方法 | 標準回應 |

## 3. 標準動作列表

### 3.1 使用者相關

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | 無 | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | 無 | `list[get_user_info 回應]` |

### 3.2 群組相關

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `get_group_info(group_id)` | `get_group_info` | `group_id: str` | `group_id`, `group_name` |
| `get_group_list()` | `get_group_list` | 無 | `list[get_group_info 回應]` |
| `get_group_member_info(group_id, user_id)` | `get_group_member_info` | `group_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_group_member_list(group_id)` | `get_group_member_list` | `group_id: str` | `list[get_group_member_info 回應]` |
| `set_group_name(group_id, group_name)` | `set_group_name` | `group_id: str`, `group_name: str` | 無 |
| `leave_group(group_id)` | `leave_group` | `group_id: str` | 無 |

### 3.3 消息管理

| 方法 | OB12 動作 | 參數 | 說明 |
|------|----------|------|------|
| `delete_message(message_id)` | `delete_message` | `message_id: str` | 撤回/刪除訊息 |

> **發送訊息**（`send_message`）由 `SendDSL` 的 `Raw_ob12` 處理，不在 `ApiDSL` 中重複。

### 3.4 頻道（Guild）相關

OneBot12 頻道體系分兩級：**頻道（guild）** 與 **子頻道（channel）**。

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `get_guild_info(guild_id)` | `get_guild_info` | `guild_id: str` | `guild_id`, `guild_name` |
| `get_guild_list()` | `get_guild_list` | 無 | `list[get_guild_info 回應]` |
| `set_guild_name(guild_id, guild_name)` | `set_guild_name` | `guild_id: str`, `guild_name: str` | 無 |
| `get_guild_member_info(guild_id, user_id)` | `get_guild_member_info` | `guild_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_guild_member_list(guild_id)` | `get_guild_member_list` | `guild_id: str` | `list[get_guild_member_info 回應]` |
| `leave_guild(guild_id)` | `leave_guild` | `guild_id: str` | 無 |
| `get_channel_info(guild_id, channel_id)` | `get_channel_info` | `guild_id: str`, `channel_id: str` | `channel_id`, `channel_name` |
| `get_channel_list(guild_id, *, joined_only)` | `get_channel_list` | `guild_id: str`, `joined_only: bool=false` | `list[get_channel_info 回應]` |
| `set_channel_name(guild_id, channel_id, channel_name)` | `set_channel_name` | `guild_id`, `channel_id`, `channel_name` | 無 |
| `get_channel_member_info(guild_id, channel_id, user_id)` | `get_channel_member_info` | `guild_id`, `channel_id`, `user_id` | `user_id`, `user_name`, `user_displayname` |
| `get_channel_member_list(guild_id, channel_id)` | `get_channel_member_list` | `guild_id`, `channel_id` | `list[get_channel_member_info 回應]` |
| `leave_channel(guild_id, channel_id)` | `leave_channel` | `guild_id`, `channel_id` | 無 |

> 頻道體系與群組（group）彼此獨立：Discord / QQ 頻道 / Kook 等平台實現頻道介面，
> 傳統 QQ / 微信實現群組介面，兩者可同時存在或僅其一。

### 3.5 檔案資源操作

> [!TIP]
> **框架預設可用**：`upload_file` / `get_file` 先透傳適配器；適配器回傳 `10002 Unsupported Action` 時由框架預設檔案後端（`sdk.file`，內建 local 後端）兜底，零設定收 / 取閉環，無需能力宣告標記。
> 適配器原生實作回傳成功時照舊透傳，行為不變。
> 框架簽發的 `file_id` 形如 `ep:<sha256>`（內容尋址，同內容同 id）；`ep:` 前綴的 id 無論當前適配器是誰都由框架解析。平台原生 id 不帶前綴，必須交給產生該引用的適配器解析，不能僅憑訊息段裡存在這個字段，就認定當前適配器可以下載或跨帳戶複用該資源。
> 適配器對非 `ep:` id 不支援時回傳 `10002 Unsupported Action`（框架不兜底平台 id）；動作已實作但不支援所請求的獲取方式時，按規範回傳 `10004 Unsupported Param`，不要回傳不可存取的 URL 或路徑（框架 local 後端支援 `path` / `data`，不產出 URL）。
> 配置節 `[ErisPulse.file]`：`enabled`（預設 true，false 時回到適配器透傳）/ `dir` / `quota_mb` / `max_file_mb`（預設 64.0，單檔案大小上限 MB，0 = 不限，超限拒絕儲存）/ `ttl_hours` / `inbound_pin`（預設 false，true 時事件構造即後台預取入站媒體段並存入框架檔案後端、簽發 `ep:` file_id）。
>
> `SendDSL.File(file, filename)` 仍是 URL / 路徑 / 字節的直傳便利入口（見[發送方法規範](send-method-spec.md)），不等同於 `upload_file` 已完成資源登記。

整包傳輸（小檔案）：

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256`（框架預設後端）, `url`/`path`/`data` |

`upload_file` 的 `type` 參數：
- `"url"`：透過 URL 傳送（需提供 `url`）
- `"path"`：透過本機路徑傳送（需提供 `path`）
- `"data"`：透過二進位資料傳送（需提供 `data`）

#### 3.5.1 分片傳輸（大檔案）

OneBot12 的 `upload_file_fragmented` / `get_file_fragmented` 按 `stage` 區分階段。
`ApiDSL` 將同一動作的三/兩階段拆分為獨立方法（`offset` 為位元組偏移，`data` 在 JSON 中為 Base64）；
適配器需要實際實作或委託支援這些動作的後端，不能因 SDK 有階段方法就聲稱已經支援：

**分片上傳三步**：`prepare` → `transfer`（循環逐片）→ `finish`

| 方法 | 對應 stage | 參數 | data 回傳 |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id`（傳輸期用） |
| `upload_file_fragmented_transfer(file_id, offset, data)` | `transfer` | `file_id`, `offset: int`, `data: bytes` | 無 |
| `upload_file_fragmented_finish(file_id, sha256)` | `finish` | `file_id`, `sha256: str`（整檔案校驗） | `file_id` |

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

**分片下載兩步**：`prepare` → `transfer`（循環取片）

| 方法 | 對應 stage | 參數 | data 回傳 |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data`（本次分片位元組） |

#### 3.5.2 平台資源動作與訊息附件的界線

兩個層不混用：

- **平台資源動作**（`upload_file` / `get_file` / 分片）只在平台有資源登記表時成立：QQBot `file_info`、Kook 資源 url、微信公眾號 / 企業微信 `media_id`、Matrix `mxc://`、Yunhu `fileKey`。無登記表平台（Discord、Email、Minecraft、Terminal、Sandbox、Webhook）回傳 `10002` 屬語義正確，不是能力缺失。
- **訊息附件**（媒體段）每個平台都有，形態各異：URL、multipart、`media_id`、`mxc://`、`file_path`、MIME base64、`base64://`。這一層由框架內部 file 模型統一：
  - 入站：`event.get_files()` / `event.get_file()` 把任一形態解析為 bytes 並經 `sdk.file.store` 鑄 `ep:`（內容尋址去重，配額 / TTL / `max_file_mb` 治理）；`source_file_id` 保留平台原值。段內 URL 僅作 source 元資料——URL 會過期、需鑑權頭或不可外鏈，不作主儲存。
  - 平台 id 解析失敗但段內帶 http(s) URL 時，回退下載該 URL（Discord 等 CDN 直鏈場景）。
  - 出站：業務給 `ep:` / url / path / bytes，適配器轉換器映射平台形態；無登記表平台直接內嵌 bytes（如 Email MIME 附件）。
- 無檔案模型平台的附件不經過 upload / get-id 流程，仍完整收發；`10002` 不代表附件能力缺失。

### 3.6 元（Meta）動作

元動作不針對具體帳戶，無需 `Using()` 指定 Bot。

| 方法 | OB12 動作 | 參數 | data 回傳 |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | 事件物件陣列（不含元事件） |
| `get_supported_actions()` | `get_supported_actions` | 無 | `list[str]` 支援的動作名 |
| `get_status()` | `get_status` | 無 | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | 無 | `impl`, `version`, `onebot_version` |

### 3.7 通用擴展動作

| 方法 | 說明 |
|------|------|
| `call(action, **params)` | 平台擴展動作的逃生艙，遵循 OB12 擴展命名規則 `{prefix}.{action}` |

## 4. 使用方式

### 4.1 基本呼叫

```python
from ErisPulse import adapter

# 獲取使用者資訊（跨平台統一）
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"使用者名: {user_name}")

# 獲取群組列表
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# 撤回訊息
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 指定 Bot 帳戶（多帳戶模式）

```python
# 使用指定 Bot 帳戶執行操作
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 平台擴展動作

```python
# 呼叫平台特有的擴展動作（建議使用 {prefix}.{action} 命名）
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 在事件處理器中使用

```python
from ErisPulse.Core.Event import message

@message()
async def handle(event):
    # 獲取發送者詳細資訊
    user_id = event.get_user_id()
    platform = event.get_platform()

    result = await getattr(adapter, platform).Api.get_user_info(user_id)
    if result["status"] == "ok":
        user_name = result["data"]["user_name"]
        await event.reply(f"你好，{user_name}！")
```

## 5. 適配器實作

### 5.1 預設行為（零設定）

`ApiDSL` 的預設實作將標準動作名作為 `endpoint` 直接傳遞給 `adapter.call_api()`：

```python
# ApiDSL 預設實作等價於：
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **帳戶字段**：框架按適配器 `call_api` 的實際消費方式自動適配帳戶綁定（標準名 `account_id`；舊名 `_account_id` 自動改寫；函數體 `params.pop` 同樣識別），未消費時剔除該字段避免泄漏進平台參數並提示一次——消費形態詳見 [適配器開發 - 帳戶解析](../developer-guide/adapters/core-concepts.md#帳戶解析)。

**適用場景**：當適配器的底層後端自身即遵循 OneBot12 標準動作協定時，
`call_api` 天然支援標準動作名（如直接對接遵循該協定的服務端）。

### 5.2 覆蓋標準方法（映射到平台原生 API）

適配器可覆蓋單個標準方法，將其映射到平台原生 API：

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """MyPlatform 標準 API 動作實作"""

        async def get_user_info(self, user_id: str) -> dict:
            # 映射到平台原生 API
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # 平台側錯誤：用 341xx～345xx 段自訂低三位（346xx 為框架保留，勿佔用）
                return self._adapter.make_error(retcode=34400, message="使用者不存在")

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

### 5.3 未支援的動作

適配器未覆蓋的標準方法走預設實作（委託給 `call_api`）。如果 `call_api` 也不支援該動作，應回傳標準錯誤回應：

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"不支援的動作: {endpoint}")
    # ... 平台 API 呼叫
```

模組開發者可透過回傳值的 `retcode` 判斷是否支援：

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("該平台不支援獲取好友列表")
```

## 6. 回應格式

所有 `ApiDSL` 方法回傳標準 API 回應格式（詳見 [API 回應標準](api-response.md)）：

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

> **注意**：資訊查詢類動作的 `message_id` 為空字串（僅訊息發送類動作才有 `message_id`）。

## 7. 與 SendDSL / RequestDSL 的關係

| 場景 | 使用 DSL | 範例 |
|------|---------|------|
| 發送訊息 | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| 同意/拒絕請求 | `Request` | `adapter.Request("req_id").accept()` |
| 獲取使用者/群資訊 | `Api` | `adapter.Api.get_user_info("123")` |
| 撤回訊息 | `Api` | `adapter.Api.delete_message("msg_id")` |
| 退出群 | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. 適配器實作檢查清單

### 標準動作
- [ ] `call_api` 能處理標準動作名（或覆蓋對應 `ApiDSL` 方法）
- [ ] 不支援的動作回傳 `retcode=10002`
- [ ] 回傳值遵循標準 API 回應格式
- [ ] `data` 字段包含 OB12 標準定義的字段
- [ ] 頻道平台需實作 `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel`
- [ ] 按 OneBot12 實現要求提供標準元動作；`get_latest_events` 僅 HTTP 通訊方式必須支援
- [ ] `get_supported_actions` 的 data 是動作名陣列；列出所有已實作動作（可不包含 `get_latest_events`），不是 SDK 方法列表
- [ ] 檔案動作的支援情況、獲取方式和 file_id 有效範圍已說明；直傳 `SendDSL.File` 不作為檔案資源動作已實作的證據

### 擴展動作
- [ ] 平台擴展動作使用 `{prefix}.{action}` 命名
- [ ] 擴展動作的參數和回應仍遵循 OB12 動作請求/回應結構

## 9. 相關文件

**實作 Api DSL 回傳值時配套對照**：
- [API 回應標準](api-response.md) - 適配器 API 回應格式標準

**同一適配器的其它 DSL**：
- [發送方法規範](send-method-spec.md) - Send 類的方法命名和參數規範
- [請求操作規範](request-action-spec.md) - Request DSL 的使用方式

**事件側配套**：
- [事件轉換標準](event-conversion.md) - 事件格式和訊息段標準