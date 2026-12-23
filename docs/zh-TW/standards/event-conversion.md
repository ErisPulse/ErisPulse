# 適配器標準化轉換規範

> [!TIP]
> **什麼時候需要讀這篇**：當你在適配器中把平台原生事件轉換為 OneBot12 標準事件時——確認必須欄位、訊息段結構、擴展欄位命名（`{platform}_` 前綴）、對話類型推斷時對照本文。不需要則跳過。

## 1. 核心原則
1. 標準與擴展分層：OneBot12 基線欄位遵循原規範；ErisPulse 共享擴展和平台擴展不得標為 OneBot12 標準。
2. 明確擴展：既有平台擴展沿用已發布名稱；新增擴展推薦 OneBot12 的 `<prefix>.` 命名，聲明要求見[標準化指南](standardization-guide.md#3-標準化工作流新能力如何進入標準)。
3. 數據完整：原始事件數據以深拷貝保存在 `{platform}_raw`，原始事件類型保存在 `{platform}_raw_type`；這兩個欄位屬於 ErisPulse 約定。
4. 時間統一：事件時間為秒級 Unix 時間戳，保留小數精度；平台毫秒時間由轉換器換算，不按固定十位整數截斷。
5. 平台統一：ErisPulse 頂層 `platform` 與適配器註冊的平台標識一致；OB12 的機器人平台標識位於 `self.platform`。

## 2. 標準欄位要求

### 2.1 基本欄位
| 欄位 | 類型 | 說明 |
|------|------|------|
| id | string | 所有事件必有的唯一標識符，不等同於訊息 ID |
| time | float64 | 所有事件必有的 Unix 時間戳，單位為秒，允許小數 |
| type | string | 所有事件必有；僅為 `meta`、`message`、`notice`、`request` 之一 |
| detail_type | string | 所有事件必有的詳細類型；僅訊息事件按對話類型解釋 |
| sub_type | string | 所有事件必有的子類型；無細分時為空字串 |
| self | object | OB12 非元事件必有的機器人自身標識；元事件按其具體定義提供 |
| self.platform | string | self 對象中的機器人平台名稱 |
| self.user_id | string | self 對象中的機器人使用者 ID |
| platform | string | ErisPulse 路由使用的頂層擴展欄位，不是 OB12 基本欄位 |

`BaseConverter.build_base_event()` 生成公共骨架和空 `sub_type`，子類仍須填入 `type`、`detail_type` 及具體事件欄位；它不是完整事件的校驗器。2.13 起預設時間保留小數精度，原始事件按深拷貝保存。

> **帳戶擴展邊界**：`self.account_id` 是 ErisPulse 的帳戶路由擴展，不替代 OB12 非元事件的 `self.user_id` 欄位；平台尚未提供使用者標識時保留空字串，並按 §6.6 提供帳戶路由資訊。

**detail_type 規範**：
- OB12 標準訊息類型為 `private`、`group`、`channel`。
- `user`、`guild`、`thread` 是 ErisPulse 接受的擴展類型，不是 OB12 標準訊息類型。
- notice / request 使用各自的事件語義類型，不能一律填對話類型；詳見 §9 和[對話類型標準](session-types.md)。

### 2.2 訊息事件欄位
| 欄位 | 類型 | 說明 |
|------|------|------|
| message_id | string | 訊息ID（OneBot12 基線標準必選欄位，適配器必須產出事件頂層） |
| message | array | 訊息段陣列 |
| alt_message | string | 訊息段備用文字 |
| user_id | string | 使用者ID |
| user_nickname | string | 使用者暱稱（可選） |

### 2.3 通知事件欄位
| 欄位 | 類型 | 說明 |
|------|------|------|
| user_id | string | 使用者ID |
| user_nickname | string | 使用者暱稱（可選） |
| operator_id | string | 操作者ID（可選） |

### 2.4 請求事件欄位

以下為 ErisPulse Request DSL 使用的擴展契約；OB12 定義了 `request` 基本類型，不據此規定通用的好友/群請求動作。

| 欄位 | 類型 | 說明 |
|------|------|------|
| user_id | string | 使用者ID |
| user_nickname | string | 使用者暱稱（可選） |
| comment | string | 請求附言（可選） |
| request_id | string | 請求標識符（**強烈推薦**，用於同意/拒絕請求操作） |

**`request_id` 欄位說明**：
- `request_id` 是請求事件的唯一操作標識符，用於通過 `Request` DSL 執行同意/拒絕操作
- 適配器在轉換請求事件時，應將平台原生的請求標識映射到此欄位
- 如果平台本身沒有請求ID，適配器應生成一個唯一標識（如基於時間戳+使用者ID的雜湊）
- 當 `request_id` 缺失時，`event.approve()` / `event.reject()` 將拋出 `ValueError`

## 3. 事件格式範例

### 3.1 訊息事件 (message)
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
        "text": "抽獎 超級大獎"
      }
    }
  ],
  "alt_message": "抽獎 超級大獎",
  "user_id": "user_456",
  "user_nickname": "YingXinche",
  "group_id": "group_789",
  "yunhu_raw": {},
  "yunhu_raw_type": "message.receive.normal",
  "yunhu_command": {
    "name": "抽獎",
    "args": "超級大獎"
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

### 3.3 請求事件 (request)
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
  "comment": "請加好友",
  "request_id": "req_abc123",
  "onebot11_raw": {},
  "onebot11_raw_type": "request"
}
```

## 4. 消息段標準

### 4.1 標準消息段

標準消息段**不需要**平台前綴。

| 類型 | 說明 | data 字段 |
|------|------|----------|
| `text` | 純文本 | `text: str` |
| `image` | 圖片 | `file_id: str` |
| `voice` | 語音（當場錄製的聲音，區別於 `audio`） | `file_id: str` |
| `audio` | 音頻（可直接播放的音樂文件，區別於 `voice`） | `file_id: str` |
| `video` | 視頻 | `file_id: str` |
| `file` | 文件 | `file_id: str` |
| `mention` | @用戶 | `user_id: str` |
| `mention_all` | @全體成員 | `data: {}`，不省略 data 對象 |
| `reply` | 回覆 | `message_id: str`, `user_id: str`（回覆的原發送者，發送時可省略 user_id） |
| `location` | 位置 | `latitude: float`, `longitude: float`, `title: str`, `content: str` |

`face`（`id: str`）和 `keyboard`（`rows: list[list[button]]`，見 §4.1.1）是 ErisPulse 共享擴展段，不是 OneBot12 基線消息段；既有段名保持不變。

> **便利接口不等於協定字段**：`file`（URL / 本地路徑 / bytes）、`url`、`filename`、`mention.data.user_name` 屬於 ErisPulse 或平台擴展。`BaseConverter.image(file)` 當前生成 `data.file` 直傳形態，不自動註冊 OB12 文件資源；需要輸出 OB12 媒體段時使用 `file_id`，其可解析性由適配器的文件動作實現保證。框架已內置統一預設文件資源後端（`sdk.file`，`ep:` 前綴 file_id），詳見 [API 動作標準 §3.5](api-action-spec.md#35-文件資源操作)。

**媒體段 `file` 字段格式**（發送方向，`image` / `audio` / `video` / `file` 通用）：

| 形態 | 示例 | 適配器要求 |
|------|------|-----------|
| HTTP(S) URL | `https://example.com/a.png` | **必須**接受 |
| 本地文件路徑 | `/tmp/a.png`、`C:\tmp\a.png` | **必須**接受 |
| 二進制數據 | `bytes` | **必須**接受 |
| `file://` URI / Base64 / Data URI | `file:///tmp/a.png`、`data:image/png;base64,...` | **應當**接受 |

> 完整的媒體發送協定（形態判定順序、文件名推導、能力降級階梯）見
> [發送方法規範 §2.1](send-method-spec.md#21-媒體消息發送協定image--voice--video--file)。

**字段方向語義**：

- `file`：**發送方向**的內容來源（上述形態）；**接收方向**由適配器填平台可取回的形態
  （通常為可下載 URL，或 `get_file` 類動作可用的資源標識）
- `url`：接收方向的平台回鏈（適配器轉換平台事件時儘可能填入，供模組直接取用）；發送方向可不填
- `filename`：`file` 段的文件名（發送方向可選，缺省時適配器按
  [發送方法規範 §2.1.3](send-method-spec.md) 的推導順序生成；接收方向**應當**填平台原始文件名）

```json
{
  "type": "text",
  "data": {
    "text": "Hello World"
  }
}
```

### 4.1.1 keyboard 按鈕/內聯鍵盤段（跨平台通用）

按鈕/內聯鍵盤在多個平台（Telegram / 雲湖 / QQBot / Kook / Discord 等）均有對應能力，
屬於**ErisPulse 跨平台共享擴展**，沿用既有 `keyboard` 段名，不歸入 OB12 基線。適配器應將該段轉換為
平台原生結構；平台原生擴展段（如 `telegram_inline_keyboard`）繼續保留透傳。

```json
{
  "type": "keyboard",
  "data": {
    "rows": [
      [
        {"label": "選項A", "type": "callback", "data": "vote:A"},
        {"label": "官網",   "type": "link",     "data": "https://example.com"}
      ]
    ]
  }
}
```

**字段說明：**

| 字段 | 類型 | 必填 | 說明 |
|------|------|------|------|
| `rows` | 二維數組 | 是 | 每個子數組為一行按鈕 |
| `rows[][].label` | str | 是 | 按鈕顯示文本 |
| `rows[][].type` | str | 是 | `callback`（點擊回傳數據）/ `link`（跳轉URL） |
| `rows[][].data` | str | 是 | 回調數據（type=callback）或跳轉地址（type=link） |
| `rows[][].*` | Any | 否 | 平台特有可選字段（如 `web_app`、`menus`），適配器按能力映射或忽略 |

**適配器轉換參考**（完整映射與互動回調事件標準見 [跨平台互動組件標準](standardization-guide.md)）：

| 平台 | 標準段 → 平台原生 |
|------|------------------|
| Telegram | `inline_keyboard`：`[{text, callback_data \| url}]` |
| 雲湖 | `buttons`：`[{label, action_type: 2=回調 \| 1=跳轉, ...}]` |
| QQBot | `keyboard.content.rows`：`[{label, type: 2=回調 \| 0=跳轉, data}]`（需 markdown 類型消息） |
| Kook | 卡片 action-group 模塊 |
| Discord | components：`action_row` + `buttons`（custom_id/url） |

### 4.2 平台擴展消息段

平台特有的消息段需要添加平台前綴：

```json
// 雲湖 - 表單
{"type": "yunhu_form", "data": {"form_id": "123456", "form_name": "報名表"}}

// Telegram - 貼紙
{"type": "telegram_sticker", "data": {"file_id": "CAACAgIAAxkBAA...", "emoji": "😂"}}
```

**擴展消息段要求**：
1. **data 內部字段不加前綴**：`{"type": "yunhu_form", "data": {"form_id": "..."}}` 而非 `{"type": "yunhu_form", "data": {"yunhu_form_id": "..."}}`
2. **提供降級方案**：模組可能不識別擴展消息段，適配器應在 `alt_message` 中提供文本替代
3. **文件齊全**：每個擴展消息段必須在適配器文件中說明 `type`、`data` 結構和使用場景

## 5. 未知事件處理

無法識別且無法映射的原始事件，可以記錄診斷並返回 `None`；不得新增 `type="unknown"`。如需上報擴展通知，使用 `type="notice"`，在 `detail_type` 中聲明擴展語義，並保留必需欄位：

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

此處的擴展通知名稱僅為示例，需要由適配器聲明和實現，框架不會自动生成。

---

## 6. 擴展命名規範

OneBot12 推薦擴展名稱使用 `<prefix>.` 前綴，前綴格式為 `[_a-z]+`，但不強制所有擴展帶前綴。ErisPulse 已發布的 `{platform}_` 欄位和訊息段繼續按既有名稱消費，不機械改名；新增擴展推薦點號命名，名稱、版本和相容範圍應隨適配器公開。

命名中的點號屬於完整鍵名，例如 `event.get("telegram.topic_id")`，不表示嵌套屬性存取。給標準段添加額外參數與定義新擴展段是不同情況：前者推薦參數帶前綴，後者的 `data` 欄位可自行命名，但不得使用頂層參數名 `type`。

### 6.1 欄位命名

**既有欄位約定**：`{platform}_{field_name}`

```
平台前綴    欄位名            完整欄位名
────────    ───────          ──────────
yunhu       command           yunhu_command
telegram    sticker_file_id   telegram_sticker_file_id
onebot11    anonymous         onebot11_anonymous
email       subject           email_subject
```

**要求**：
- `platform` 必須與適配器註冊時的平台名完全一致（大小寫敏感）
- `field_name` 使用 `snake_case` 命名
- 禁止使用雙底線 `__` 開頭（Python 保留）
- 禁止與標準欄位同名（如 `type`、`time`、`message` 等）

### 6.2 訊息段類型命名

**既有訊息段約定**：`{platform}_{segment_type}`；新增擴展段推薦 `<prefix>.<segment_type>`。

標準訊息段類型（`text`、`image`、`audio`、`video`、`mention`、`reply` 等）**不得**添加平台前綴。只有平台特有的訊息段類型才需要添加前綴。

### 6.3 原始數據欄位命名

以下欄位名是**保留欄位**，所有適配器必須遵循：

| 保留欄位 | 類型 | 說明 |
|---------|------|------|
| `{platform}_raw` | `any` | 平台原始事件數據的完整副本 |
| `{platform}_raw_type` | `string` | 平台原始事件類型標識 |

**要求**：
- `{platform}_raw` 必須是原始數據的深拷貝，而非引用
- `{platform}_raw_type` 必須是字串，即使平台使用數字類型也要轉換為字串
- 這兩個欄位在所有事件中**必須存在**（無法取得時為 `null` 和空字串 `""`）

### 6.4 平台特有欄位示例

```json
{
  "yunhu_command": {
    "name": "抽獎",
    "args": "超級大獎"
  },
  "yunhu_form": {
    "form_id": "123456"
  },
  "telegram_sticker": {
    "file_id": "CAACAgIAAxkBAA..."
  }
}
```

### 6.5 嵌套擴展欄位

擴展欄位可以是簡單值，也可以是嵌套物件：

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

**嵌套欄位要求**：
- 頂層鍵必須帶平台前綴
- 嵌套內部欄位**不添加**平台前綴
- 嵌套深度建議不超過 3 層

### 6.6 `self` 欄位擴展

`self` 對象的標準必選欄位（`platform`、`user_id`）見 §2.1，以下是 ErisPulse 擴展的可選欄位：

| 欄位 | 類型 | 說明 |
|------|------|------|
| `self.user_name` | `string` | 機器人暱稱 |
| `self.avatar` | `string` | 機器人頭像 URL |
| `self.account_id` | `string` | **限定擴展鍵（帳戶名代位）**：動態注入的帳戶在尚未取得機器人 `user_id` 時，以帳戶名 / 帳戶標識代位填補，保證事件可歸屬；`self.user_id` 可用後必須優先填入。框架按 `account_id or user_id` 口徑兼容兩者——帳戶名代位時 `reply()` 綁定經帳戶名匹配解析回正確帳戶；入站作用域 / 身份 Bot 級判定以 `self.user_id` 為鍵（缺失時回退 `self.account_id`），`account_id` 不用於入站 Bot 級綁定 |

> **執行期邊界：事件必須始終攜帶 `self.user_id`（含綁定未建立的窗口）**。連接層在綁定表回填、connect meta 到達之前收到的事件，同樣要注入已知標識：機器人 `user_id` 尚未取得時以帳戶名填補 `self.account_id` 代位（框架按 `account_id or user_id` 口徑解析，帳戶名可經帳戶名匹配路由回正確帳戶），已取得則優先填 `self.user_id`——框架在事件的任何階段都需要能判斷「這條事件來自哪個帳戶」。缺失時的後果是確定的：`event.reply()` 不注入帳戶、未指定帳戶的發送回落第一個啟用帳戶，多帳戶適配器即表現為「從預設帳戶發出」。

> **Bot 狀態追蹤**：適配器通過發送 `type: "meta"` 事件告知框架 Bot 的連接狀態。支援的 `detail_type`：`connect`（上線）、`heartbeat`（心跳）、`disconnect`（離線）。系統自動從中提取 `self` 欄位的 Bot 元資訊進行狀態追蹤。此外，普通事件中的 `self` 欄位也會自動發現 Bot。詳見 [適配器系統 API - Bot 狀態管理](../api-reference/adapter-system.md)。

---

## 7. 對話類型擴展

OneBot12 標準訊息類型與 ErisPulse 擴展類型應分別識別：

| 類型 | 歸屬 | 說明 |
|------|------|------|
| `private` | OneBot12 | 一對一私聊，包含 `user_id` |
| `group` | OneBot12 | 群聊，包含 `group_id`、`user_id` |
| `channel` | OneBot12 | 頻道訊息，包含 `guild_id`、`channel_id`、`user_id` |
| `user` | ErisPulse 擴展 | SDK 私聊發送目標名，也接受為擴展接收類型 |
| `guild` | ErisPulse 擴展 | 伺服器/社群會話；不同於 OB12 channel 訊息中的 guild_id |
| `thread` | ErisPulse 擴展 | 話題/子頻道會話 |

**適配器自定義類型擴展**：

```python
from ErisPulse.Core.Event.session_type import register_custom_type

# 在適配器啟動時註冊
register_custom_type(
    receive_type="email",      # 接收事件中的 detail_type
    send_type="email",         # 發送時的目標類型
    id_field="email_id",       # 對應的 ID 欄位名
    platform="email"           # 平台標識
)
```

**自定義類型要求**：
- 必須在適配器 `start()` 時註冊，在 `shutdown()` 時註銷
- `receive_type` 不應與標準類型重名
- `id_field` 應遵循 `{目標}_id` 的命名模式

> 完整的對話類型定義和映射關係參見 [對話類型標準](session-types.md)。

---

## 8. 模組開發者指南

### 8.1 訪問擴展欄位

```python
from ErisPulse.Core.Event import message

@message()
async def handle_message(event):
    # 訪問標準欄位
    text = event.get_text()
    user_id = event.get_user_id()

    # 訪問平台擴展欄位 - 方式1：直接 get
    yunhu_command = event.get("yunhu_command")

    # 訪問平台擴展欄位 - 方式2：點式存取（Event 包裝類）
    # event.yunhu_command

    # 訪問原始數據
    raw_data = event.get("yunhu_raw")
    raw_type = event.get_raw_type()

    # 判斷平台
    platform = event.get_platform()
    if platform == "yunhu":
        pass
    elif platform == "telegram":
        pass
```

### 8.2 處理擴展訊息段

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

### 8.3 最佳實踐

1. **優先使用標準欄位**：不要假設擴展欄位一定存在
2. **平台判斷**：透過 `event.get_platform()` 判斷平台，而非透過擴展欄位是否存在來推斷
3. **優雅降級**：無法處理擴展訊息段時，使用 `alt_message` 作為兜底
4. **不要硬編碼前綴**：使用 `platform` 變數動態拼接

```python
# ✅ 推薦
platform = event.get_platform()
raw_data = event.get(f"{platform}_raw")

# ❌ 不推薦
raw_data = event.get("yunhu_raw")
```

### 8.4 請求事件處理

模組開發者可以透過 `event.approve()` 和 `event.reject()` 對請求事件進行操作：

```python
from ErisPulse.Core.Event import request

# 好友請求：自動同意
@request.on_friend_request()
async def handle_friend_request(event):
    user_name = event.get_user_nickname() or event.get_user_id()
    comment = event.get_comment()
    
    # 同意請求
    result = await event.approve()
    if result.get("status") == "ok":
        print(f"已同意 {user_name} 的好友請求")
    else:
        print(f"同意好友請求失敗: {result.get('message')}")

# 群邀請：根據條件決定
@request.on_group_request()
async def handle_group_request(event):
    comment = event.get_comment()
    
    # 拒絕請求
    result = await event.reject(comment="暫不加入新群")
```

**透過適配器直接操作**（適用於非事件處理器場景）：

```python
from ErisPulse import adapter

# 透過 request_id 直接操作
await adapter.myplatform.Request("req_abc123").accept()
await adapter.myplatform.Request("req_abc123").reject()

# 指定 Bot 帳號操作
await adapter.myplatform.Request("req_abc123").Using("bot1").accept()

# 附帶備註
await adapter.myplatform.Request("req_abc123").accept(comment="歡迎")
```

---

## 9. notice / request 事件的對話類型推斷

### 9.1 問題背景

notice 事件和 request 事件的 `detail_type` 是**語義子類型**（如 `group_member_increase`、`friend_increase`），不是對話類型（如 `group`、`private`）。

```
type        detail_type                  含義            對話類型
────        ───────────                  ────            ────────
message     group                        群聊訊息         group（detail_type 即對話類型）
message     private                      私聊訊息         private（detail_type 即對話類型）
notice      group_member_increase        群成員增加       group（需從 group_id 推斷）
notice      friend_increase              好友增加         private（需從 user_id 推斷）
request     friend                       好友請求         private（需從 user_id 推斷）
request     group                        群請求           group（detail_type 即對話類型）
```

### 9.2 推斷規則

`infer_receive_type()` 的推斷順序：

1. 如果 `detail_type` 是已知對話類型（`private`/`group`/`channel`/`guild`/`thread`/`user`），直接使用
2. 如果 `detail_type` 是自定義對話類型，直接使用
3. 否則（notice/request 的語義子類型），根據 ID 欄位推斷：
   - 有 `group_id` → `"group"`
   - 有 `channel_id` → `"channel"`
   - 有 `guild_id` → `"guild"`
   - 有 `thread_id` → `"thread"`
   - 有 `user_id` → `"private"`

### 9.3 `event.reply()` 目標推斷

notice/request 事件中 `event.reply()` 的發送目標由對話類型推斷決定：

- 群通知事件（含 `group_id`）→ 回覆到**群**
- 好友通知事件（僅含 `user_id`）→ 回覆到**使用者私聊**

```python
from ErisPulse.Core.Event import notice

@notice.on_group_increase()
async def handle_welcome(event):
    group_id = event.get("group_id")    # "group_789"
    user_id = event.get("user_id")      # "user_456"

    # event.reply() 發送到群（group/group_789）
    await event.reply("歡迎入群！")

    # 如需通知管理員（私聊），顯式指定目標：
    await adapter.Send.To("user", "admin_id").Text(f"新成員 {user_id} 加入了 {group_id}")
```

### 9.4 適配器開發建議

確保 notice/request 事件中包含正確的 ID 欄位：

| detail_type | 必須包含的 ID 欄位 | 推斷的對話類型 |
|-------------|-------------------|---------------|
| `group_member_increase` | `group_id` + `user_id` | `group` |
| `group_member_decrease` | `group_id` + `user_id` | `group` |
| `friend_increase` | `user_id` | `private` |
| `friend_decrease` | `user_id` | `private` |
| `friend`（請求） | `user_id` | `private` |
| `group`（請求） | `group_id` | `group` |

---

## 10. 相關文件

**實現轉換器時配套對照**：
- [對話類型標準](session-types.md) - 對話類型定義和映射關係
- [API 回應標準](api-response.md) - 適配器 API 回應格式標準

**同一適配器的發送側**：
- [發送方法規範](send-method-spec.md) - Send 類的方法命名、參數規範及反向轉換要求
- [API 動作標準](api-action-spec.md) - OneBot12 標準 API 動作的統一介面

**查各平台已知的擴展事件與訊息段**：
- [各平台特性文件](../platform-guide/README.md) - 你可以訪問此文件來了解各個平台特性以及已知的擴展事件和訊息段等。