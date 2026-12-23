# 適配器標準化指南（總綱）

> [!TIP]
> **什麼時候需要閱讀本文**：當你開發新適配器，或要為某個平台新增功能、需要決定「進標準還是走 `{platform}_` 擴展」、命名怎麼起、平台差異怎麼處理時，請先閱讀本文。如果只是查某一領域的具體規範，可直接跳到 §2 標準地圖對應的文件。

本文檔是 ErisPulse 適配器標準化的**總綱**：確立跨平台標準化的原則、標準地圖、
差異處理模式、新功能進入標準的流程，並給出**互動元件標準**（按鈕/鍵盤、下拉選擇等）
與**互動回調事件**的完整定義。任何適配器開發者在實現新功能時應**優先採用標準定義**，
使模組開發者用同一份程式碼在任意平台獲得一致的體驗——命名一致、參數一致、回傳一致。

---

## 1. 標準化原則

1. **命名一致**：同一概念在所有平台使用同一命名（如撤回統一 `delete_message`，
   按鈕段統一 `keyboard`），不因平台而異
2. **參數一致**：標準動作/段/方法的參數結構在所有平台保持一致；平台特有參數
   以**可選擴展參數**或**擴展字段**提供，不污染標準簽名
3. **回傳一致**：所有 API/發送調用回傳標準回應結構（`status/retcode/data/message_id/message`），
   `data` 內的標準字段（如 `user_id/user_name`）語義一致；平台原始數據放 `{platform}_raw`
4. **擴展有據**：區分 OB12 基線、框架共享擴展與平台擴展；已發布名稱保持穩定，新增擴展推薦點號前綴，隨版本發布字段定義與能力邊界
5. **差異在適配器層吸收**：模組程式碼面向標準編程，平台差異由適配器轉換
   （參數映射、字段標準化、能力降級），不要求模組寫平台分支
6. **失敗語義明確**：OB12 動作不支援回傳 `10002`，參數不支援回傳 `10004`，消息段不支援回傳 `10005`，段參數不支援回傳 `10007`；入站的 `alt_message` 可提供閱讀替代，不代表出站發送成功

### 1.1 契約分層

| 層級 | 定義方 | 示例 |
|------|--------|------|
| OneBot12 基線 | OneBot12 原規範 | `message.private`、`message.channel`、`image.data.file_id`、`get_file` |
| ErisPulse 共享擴展 | 框架與生態共同維護 | `keyboard`、`face`、`self.account_id`、Request DSL |
| 平台擴展 | 對應適配器 | 平台貼紙、表單、互動回調的特有字段 |
| SDK 便利接口 | ErisPulse Python 接口 | `Send.To("user", ...)`、直傳 `File(file)`，不直接等同於 OB12 線協定 |

本文的「共享標準」指 ErisPulse 擴展契約，不改變 OneBot12 基線。擴展不得覆蓋標準字段含義；線協定中的私聊類型仍為 `private`，媒體資源仍使用 `file_id`。

## 2. 標準地圖

| 領域 | 標準文件 | 覆蓋內容 |
|------|---------|---------|
| 事件轉換 | [事件轉換標準](event-conversion.md) | 事件結構、標準消息段（text/image/mention/reply/keyboard 等）、平台擴展段規範 |
| 互動元件 | **本文檔 §5** | 按鈕/鍵盤、下拉選擇、卡片、互動回調事件標準字段、修飾器約定、各平台映射 |
| API 動作 | [API 動作標準](api-action-spec.md) | OneBot12 標準動作（用戶/群/頻道/消息管理/元動作）的統一接口與 `ApiDSL` |
| 請求操作 | [請求操作規範](request-action-spec.md) | 請求事件字段（request_id）、Request DSL（approve/reject）與請求類型上下文留存 |
| 發送方法 | [發送方法規範](send-method-spec.md) | Send 類方法命名、參數、修飾器、反向轉換（OB12→平台） |
| 會話類型 | [會話類型標準](session-types.md) | user/group/channel/guild/dms 等會話類型定義與映射 |
| API 回應 | [API 回應標準](api-response.md) | 標準回應結構與 retcode 約定 |

## 3. 標準化工作流（新功能如何進入標準）

```
查找 OneBot12 基線與已有擴展
        ↓
定義擴展名稱、字段、適用條件與版本
        ↓
隨適配器發布聲明、轉換測試與使用說明
        ↓
多個平台出現語義一致的功能時，評審共享契約
        ↓
發布 ErisPulse 共享擴展，保留平台差異與遷移說明
```

平台專屬擴展由適配器維護，不要求逐項中央審批；共享擴展需要評審語義、失敗行為及各平台映射。多個平台都具備某項功能，不代表它已成為 OneBot12 官方標準。

**示例**：`keyboard` 是 ErisPulse 已有的共享擴展段，沿用既有名稱；其通用結構與平台映射由本指南規定，但不歸入 OB12 基線。

### 3.1 命名規則

| 對象 | 規則 | 示例 |
|------|------|------|
| OB12 標準消息段 | 原規範定義的名稱 | `text`、`image`、`mention` |
| ErisPulse 共享擴展段 | 已發布名稱保持穩定；新增推薦框架命名空間 | `keyboard`、`select`、`face` |
| 平台擴展段 | 既有名稱保持；新增推薦 `<prefix>.` 前綴 | 既有 `telegram_sticker`、`yunhu_form` |
| 標準Api動作 | OB12 標準名（snake_case） | `get_group_info`、`delete_message` |
| 平台擴展動作 | `{platform}.` 前綴或協定通用名 | `yunhu.board`、`send_poke`（OB11 擴展） |
| 修飾器 | PascalCase，通用功能進框架基類 | `.Keyboard(rows)`、`.At(uid)` |
| ErisPulse 事件擴展字段 | 既有名稱按已發布契約維護 | `interaction_id`、`button_data`、`request_id` |
| 事件平台字段 | 既有名稱保持；新增推薦 `<prefix>.` 前綴 | 既有 `qqbot_event_id`、`telegram_chat_id` |

### 3.2 參數與回傳規則

- 標準參數在所有平台**同名同義**；單位/格式在標準文件中明確（如秒級時間戳、字串ID）
- 必填參數取各平台能力的**公共子集**；平台增強能力為可選參數
- 平台強約束（如 QQBot 富媒體不能與 event_id 混發）由適配器自動處理/降級，不暴露給模組
- 回傳 `data` 的標準字段全平台一致；平台額外資訊放 `data` 內平台命名字段或 `{platform}_raw`

### 3.3 擴展聲明與演進

擴展的值由適配器執行時填寫，字段契約應隨適配器版本發布，而不是由消費者讀取原始碼猜測。

| 聲明項 | 必須說明的內容 |
|--------|----------------|
| 身份 | 完整名稱、命名空間、維護方、擴展版本 |
| 位置 | 事件字段、事件 detail_type、消息段、動作參數或回傳字段 |
| 數據 | 類型、單位、枚舉、必填條件、空值語義與收發方向 |
| 能力 | 可用條件、適用帳戶或平台限制、未知或不支援時的行為 |
| 數據保護 | 敏感字段、是否允許記錄、原始數據與摘要的保留邊界 |
| 演進 | 引入版本、棄用說明、替代字段與相容範圍 |
| 驗證 | 正常、缺失、未知擴展和不支援場景的轉換樣例與測試 |

- 聲明與實現、適配器文件同步發布；同名字段不能在版本升級中無聲改變含義。
- 新擴展推薦 OneBot12 的點號前綴，前綴符合 `[_a-z]+`；官方規範並未強制所有擴展帶前綴。
- 入站未知擴展可保留並診斷，不因消費者不認識就刪除；出站不支援的動作或消息段應按對應 OB12 回傳碼報告，不能假裝發送成功。
- `get_supported_actions` 只發現動作名，不描述字段結構，也不等於當前帳戶擁有執行權限。
- 本節是擴展發布要求，不代表框架已經提供統一的擴展 schema 註冊、自動校驗或發現 API。

## 4. 差異處理模式（適配器層）

| 模式 | 說明 | 示例 |
|------|------|------|
| **參數映射** | 標準參數 → 平台原生參數 | `delete_message(message_id)` → TG `deleteMessage(chat_id, message_id)`（登記表補全 chat_id） |
| **結構轉換** | 標準段 → 平台原生結構 | `keyboard` 段 → `inline_keyboard` / buttons / QQBot keyboard |
| **動作映射** | 標準動作名 → 平台動作名 | `get_self_info` → `get_login_info`（OB11） |
| **字段標準化** | 平台回應 → 標準字段 | `getMe()` → `{user_id, user_name, user_displayname}` |
| **合成標識** | 平台無原生標識時生成確定性ID | TG join request 無ID → `tjr_{chat}_{user}_{date}` |
| **能力降級** | 不支援時文本化/回傳10002 | Kook 無 keyboard → alt_message 文本化；`get_friend_list` → 10002 |
| **歸一化** | 平台髒數據 → 標準格式 | QQBot @標記 openid → bot_id（名稱歸一化） |
| **雙軌相容** | 標準結構與平台原生結構同時接受 | `.Keyboard()` 接受通用 rows 或原生結構 |

---

## 5. 互動元件標準

### 5.1 元件清單與狀態

| 元件 | 標準段 type | 狀態 | 已支援平台 |
|------|------------|------|-----------|
| 按鈕/鍵盤（keyboard） | `keyboard` | ✅ 已標準化 | Telegram / 雲湖 / QQBot |
| 下拉選擇（select） | `select` | 📋 預留（結構見 §5.4） | Discord / Telegram(bot) |
| 卡片（card） | `card` | 📋 預留（見 §5.5） | Kook / 雲湖(html) |
| 模態框（modal） | `modal` | 📋 預留 | Discord |

> 修飾器層級約定：通用互動元件的 Send 修飾器由**適配器 Send 類實現**（框架基類
> 不內置），命名遵循 §5.2 約定，參數遵循本文檔標準結構。

### 5.2 keyboard 按鈕/內聯鍵盤

#### 消息段結構（發送方向）

標準 `keyboard` 段 = `rows` 二維陣列，每個按鈕為
`{"label": "顯示文本", "type": "callback" | "link", "data": "回調數據或跳轉地址"}`，
另允許平台特有可選字段（適配器按能力映射或忽略）。

> **結構定義權威**：完整的消息段 JSON、字段表與字段語義見
> [事件轉換標準 §4.1.1 keyboard 按鈕/內聯鍵盤段](event-conversion.md#411-keyboard-按鈕內聯鍵盤段跨平台通用)，
> 本節不重複。

#### 各平台映射對照

| 平台 | 標準段 → 原生結構 | 原生結構參考 |
|------|------------------|-------------|
| Telegram | `reply_markup.inline_keyboard`：`[{text, callback_data \| url}]` | callback→`callback_data`（≤64字節），link→`url` |
| 雲湖 | `content.buttons`：`[{label, action_type}]` | callback→`action_type:2` + `action` + `value`，link→`action_type:1` + `url` |
| QQBot | `keyboard.content.rows`：`[{label, type, data}]` | callback→`type:2` + `data`，link→`type:0` + `data`（消息須為 markdown 類型） |
| Kook | 卡片 `action-group` 模塊：`[{type, text, value, click}]` | callback→`click:return` + `value`，link→`click:link` + `url` |
| Discord | `components[].components`：`[{label, style, custom_id \| url}]` | callback→`style:1` + `custom_id`，link→`style:5` + `url` |

#### Send 修飾器（各適配器 Send 類實現）

通用修飾器由**各適配器在自己的 Send 類中實現**（不修改框架基類）：

- `.Keyboard(rows)`：標準命名，接受 §5.2 通用 rows 結構，內部生成標準 `keyboard`
  消息段（或直接轉換為平台原生結構），由 `Raw_ob12` 統一處理
- `.Buttons(rows)`：可選語義別名，行為一致
- **向後相容**：偵測到平台原生結構時直接透傳（不報錯、不轉換）
- 平台原生擴展段（如 `telegram_inline_keyboard`）繼續透傳，不受影響

```python
# 同一份程式碼，任意平台（各適配器提供修飾器與轉換）
rows = [[{"label": "讚", "type": "callback", "data": "like:1"},
         {"label": "主頁", "type": "link", "data": "https://example.com"}]]
await adapter.Send.To("group", gid).Keyboard(rows).Text("請選擇")
```

> 適配器相容清單：QQBot / Telegram / 雲湖 已實現（修飾器 + 標準段轉換）；
> 新適配器按本文檔實現即可（見 §7 Checklist）。

### 5.3 互動回調事件（點擊按鈕之後）

使用者點擊按鈕後，平台推送的事件**必須**提供以下標準字段（detail_type 可保留平台命名）：

| 標準字段 | 類型 | 必填 | 說明 |
|---------|------|------|------|
| `interaction_id` | str | 是 | 本次互動的ID（可用於回應，如轉圈/提示） |
| `button_data` | str | 是 | 按鈕回傳數據（即 §5.2 的 `data`） |
| `button_label` | str | 否 | 按鈕顯示文本 |
| `user_id` | str | 是 | 點擊者 |
| `message_id` | str | 否 | 按鈕所在消息 |
| `group_id` / `channel_id` | str | 否 | 來源會話 |

**detail_type 約定**：保留各平台現有命名（`qqbot_interaction` / `telegram_callback_query` /
`yunhu_a2ui_button` 等），但**標準字段必須齊備**——模組用 `event.get("button_data")` 即可跨平台取值。

**Event 擴展方法建議**（適配器 EventMixin 提供）：

```python
def get_button_data(self) -> str: ...     # button_data
def get_interaction_id(self) -> str: ...  # interaction_id
```

**回應互動**（按平台能力）：`adapter.reply_interaction(interaction_id, code=0)`（QQBot）/
`answerCallbackQuery`（Telegram）等，命名跟隨平台方法族，不強制統一。

#### 各平台回調事件映射

| 平台 | 原生事件 | detail_type | interaction_id 來源 | button_data 來源 |
|------|---------|-------------|--------------------|-----------------|
| Telegram | `callback_query` | `telegram_callback_query`（notice） | `callback_query.id` | `callback_query.data` |
| 雲湖 | 按鈕點擊事件 | `yunhu_button_click` / `yunhu_a2ui_button` | `buttonId` / `sourceComponentId` | `value` / `actionName` |
| QQBot | `INTERACTION_CREATE` | `qqbot_interaction` | `interaction.id` | `data.resolved.button_data` |
| Kook | 按鈕 點擊事件 | `kook_button_click` | `msg_id`+`value` | `value` |
| Discord | `INTERACTION_CREATE` | `discord_interaction` | `interaction.id` | `data.custom_id` |

### 5.4 select 下拉選擇（預留）

```json
{
  "type": "select",
  "data": {
    "placeholder": "請選擇",
    "options": [
      {"label": "選項A", "data": "opt:A"},
      {"label": "選項B", "data": "opt:B"}
    ],
    "min_values": 1,
    "max_values": 1
  }
}
```

回調事件複用 §5.3 字段（`button_data` = 所選 `data`，多選時為 JSON 陣列）。
首批實現平台：Discord（select menu）、Telegram（keyboard 切換）。未實現平台收到該段
應在 `alt_message` 中降級為文字列表。

### 5.5 card 卡片（預留，暫緩標準化）

卡片結構差異極大（Kook 全功能卡片模組 vs 雲湖 html vs QQ markdown+keyboard），
暫不強制標準。建議：

- 富文字卡片用 `text` + `keyboard` 組合表達（多數場景足夠）
- 平台全功能卡片繼續用 `{platform}_card` 擴展段（如 `kook_card`）
- 待出現 ≥2 個平台的同構卡片能力再評審提升

---

## 6. 未來候選（Roadmap）

以下能力已在 ≥2 個平台出現或預期出現，按優先級推進標準化：

| 候選 | 涉及平台 | 優先級 | 備註 |
|------|---------|--------|------|
| select 下拉選擇 | Discord / Telegram | 高 | 結構草案見 §5.4 |
| 態度/表情回應（reactions） | QQBot / Telegram / Discord / Kook | 高 | 動作 + 事件兩側標準化 |
| 群管理動作（禁言/踢人/審批） | QQBot / 雲湖 / OB11 | 高 | 多數已實現為平台動作，待抽取標準簽名 |
| 公告/看板 | 雲湖 / Telegram / Discord | 中 | `set_announcement` 類動作 |
| 檔案資源模型（file_id 兩段式） | 各平台 | 高（OB12 基線） | upload_file / get_file 與分片動作框架預設可用（`sdk.file` 本地後端，`ep:` 前綴 id，配額 / TTL / 周期清理已接入），聲明原生檔案能力的適配器透傳；完整資源生命週期（多後端 / 租賃 / 引用計數）後續演進，直傳 File 不能替代資源登記，見 [API 動作標準 §3.5](api-action-spec.md) |
| 卡片 card | Kook / 雲湖 | 低 | 結構差異大，見 §5.5 |
| 表單 form | 雲湖 | 低 | 平台特有，保持 `{platform}_` 前綴 |
| 媒體轉碼/大小探測 | 各平台 | 低 | 適配器內部實現，不對外標準化 |

## 7. 新適配器開發者的標準 Checklist

開發新適配器時，按此清單對照實現（★ 為必須，其餘推薦）：

- [ ] ★ 事件轉換為 OneBot12 標準結構，繼承 `BaseConverter`
- [ ] ★ 標準消息段收發支援（text/image/mention/reply/keyboard…；媒體段按
      [發送方法規範 §2.1](send-method-spec.md) 的形態分級與降級階梯處理）
- [ ] ★ 實現 `Raw_ob12`（含標準段 → 平台結構轉換；標準 `keyboard` 段必做）
- [ ] ★ 回傳標準回應結構（`make_response`/`make_error`）
- [ ] ★ 多帳戶：`AccountConfigClass(BotAccountConfig)` + 帳戶解析（帳戶名 / `bot_id` 匹配）
- [ ] ★ Send 類繼承 `BaseAdapter.Send`，用 `_apply_modifiers`/`send_context`
- [ ] ☆ Api DSL：標準動作映射到平台API（見 API 動作標準）
- [ ] ☆ Request DSL：請求事件含 `request_id` + `accept/reject`（異構端點平台含請求類型上下文留存）
- [ ] ☆ 互動元件：`keyboard` 段轉換 + 互動回調標準字段 + `.Keyboard()`/`.Buttons()` 修飾器（適配器 Send 類實現）
- [ ] ☆ EventMixin：`get_raw_event()` / `get_button_data()` 等平台擴展方法
- [ ] ☆ 生命週期任務用 `runtime.spawn_background`
- [ ] ☆ 配置讀取用 `self.cfg`
- [ ] ☆ 框架軟依賴：不聲明 ErisPulse 硬依賴 + 運行時版本檢測
- [ ] ☆ i18n：配置字段與日誌多語言
- [ ] ☆ platform-guide 平台文件 + 適配器倉庫 platform-features.md

## 8. 相關文件

- 各領域標準見 §2 標準地圖
- 框架內建適配器可作參考實現：QQBot（v5 範式全量）、OneBot11（Api DSL 映射）、雲湖（BaseConverter + Web API 擴展）