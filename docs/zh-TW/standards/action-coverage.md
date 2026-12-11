# OneBot12 標準動作適配器覆蓋對照

> [!TIP]
> **何時需要閱讀本文**：當你的模組跨平台調用標準動作（`get_group_member_list` / `upload_file` 等），需要確認目標適配器是否支援該動作、不支援時回傳什麼；或審核適配器標準動作覆蓋、核對某家 unsupported 清單時對照本文。不需要則跳過。

本文是 [API 動作標準](api-action-spec.md) 31 個標準動作對各官方適配器的靜態審計：逐家讀取 `Core.py` 的 `call_api` 路由、`Api` 內嵌類覆蓋與 10002 集合後判定。**審計時點：2026-12-11**，基於各適配器倉庫當時源碼（版本見[縮寫對照](#適配器縮寫對照)）。適配器持續迭代，執行時支援性以 `get_supported_actions` 與實際回傳的 `retcode` 為準。

## 圖例

| 標記 | 含義 |
|------|------|
| **N** | 原生實現：`Api` 覆蓋或 `call_api` 路由映射到平台 API（`send_message` 經 `Send.Raw_ob12`），平台能力有公開文件可依據，或為適配器本地行為 |
| **P** | 透傳：動作名原樣轉發給協定服務端，按協定可期望支援（OB12 服務端可期望全部 31 動作；OB11 服務端僅同名動作） |
| **U** | 不支援：適配器顯式返回 `10002`，或無實現且無協定期望（部分家的未實現動作落入原始端點透傳，實際表現為平台錯誤碼，見[通用註記](#通用註記)） |
| **?** | 無法核驗：適配器有實現程式碼或透傳路徑，但平台 / 服務端無公開文件，實際可用性無法核驗（見[無公開文件平台](#無公開文件平台)） |

`†` 表示簽名偏離標準（需額外上下文參數），見[簽名偏離註記](#簽名偏離註記)。

## 覆蓋矩陣

行 = 31 標準動作（按類別分組），列 = 適配器縮寫。`send_message` 行按標準入口 `Send.Raw_ob12` 判定。

| 動作 | OB11 | OB12 | SL | DC | Kook | QQ | Oopz | TG | MX | YH | YHU | BILI | Allons | WeCom | MP | Email | MC | Term | SB | WH |
|------|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
| **用戶（3）** | | | | | | | | | | | | | | | | | | | | |
| `get_self_info` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | U | N | N | N | N | N | N | N |
| `get_user_info` | N | P | ? | N | N | U | ? | N | N | N | U | ? | U | N | U | U | U | N | U | U |
| `get_friend_list` | P | P | ? | U | U | U | ? | U | U | U | U | U | U | U | U | U | U | N | U | U |
| **群組（6）** | | | | | | | | | | | | | | | | | | | | |
| `get_group_info` | P | P | ? | U | U | N | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U |
| `get_group_list` | P | P | ? | U | U | U | ? | U | N | U | U | U | U | U | U | U | U | N | U | U |
| `get_group_member_info` | P | P | ? | U | U | N | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| `get_group_member_list` | P | P | ? | U | U | N | U | U | N | U | ? | U | U | U | U | U | U | U | U | U |
| `set_group_name` | P | P | ? | U | U | U | U | U | N | U | U | U | U | U | U | U | U | U | U | U |
| `leave_group` | N | P | ? | U | U | U | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| **消息（2）** | | | | | | | | | | | | | | | | | | | | |
| `send_message` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | ? | N | N | N | N | N | N | N |
| `delete_message` | N | P | ? | N | N | N | ? | N | N | N† | ?† | U | ? | U | U | U | U | U | U | U |
| **頻道（12）** | | | | | | | | | | | | | | | | | | | | |
| `get_guild_info` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_guild_name` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_info` | U | P | ? | N | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_guild_member_list` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `leave_guild` | U | P | ? | N | U | U | ? | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_info` | U | P | ? | N | N | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_list` | U | P | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `set_channel_name` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_channel_member_info` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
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

## 適配器縮寫對照

| 縮寫 | 適配器倉庫 | 審計版本 |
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

## 通用註記

- **文件動作的 U 不等於調用必失敗**：`upload_file` / `get_file` / 兩個分片動作返回 `10002` 時，框架預設文件後端（`sdk.file`）兜底，簽發 `ep:` 前綴 file_id；矩陣記錄的是適配器層行為。平台原生 id 不帶 `ep:` 前綴，框架不兜底。詳見 [API 動作標準 §3.5](api-action-spec.md#35-%E6%96%87%E4%BB%B6%E8%B3%87%E6%BA%90%E6%93%8D%E4%BD%9C)。
- **U 的兩種表現**：Kook / QQ / Oopz / Allons / BILI / YHU / Email / MC / Term / SB / WH 對未實現動作顯式返回 `10002`；DC / TG / MX / WeCom / MP / YH 的部分未實現動作（下表逐家列出）落入原始端點透傳，實際返回平台錯誤碼（如 `34100`）而非 `10002`。模組判斷支援性以 `retcode == 10002` 為準，透傳失敗同樣不可用。
- **分片動作按基礎動作名路由**：`ApiDSL` 的階段方法（prepare / transfer / finish）以 `upload_file_fragmented` / `get_file_fragmented` 動作名加 `stage` 參數調用 `call_api`，矩陣按基礎動作名判定。
- **OB11 的 P 僅限 OB11 同名動作**（`get_friend_list` / 群組 5 個 / `get_status`）：data 為 OB11 協定字段，未歸一為 OB12 標準字段；OB12 特有動作名（頻道 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`）在 OB11 協定無對應，標準 OB11 服務端返回不支援錯誤，記 U。

## 各家 unsupported 摘要與註記

### OB11（OneBot11）

- N 映射：`get_self_info`→`get_login_info`、`get_user_info`→`get_stranger_info`、`delete_message`→`delete_msg`、`leave_group`→`set_group_leave`、`send_message`→`send_msg`；`upload_file` 需 `group_id` / `user_id`（†）。
- U（18）：頻道 12、`get_file`、分片 2、`get_latest_events`、`get_supported_actions`、`get_version`——動作名透傳 OB11 服務端，協定無對應。

### OB12（OneBot12）

- 31 動作全 P：動作名原樣轉發 OB12 服務端，實際覆蓋取決於所連接服務端的實現。

### SL（SnowLuma）

- 31 動作全 ?：機制為 OB11 協定透傳 + 5 個標準映射（同 OB11）+ `upload_file` 需 `group_id` / `user_id`（†）；SnowLuma 服務端實現無公開文件，可用性無法核驗。

### DC（Discord）

- 明確 10002：`set_guild_name`、`get_guild_member_list`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、文件 4。
- 透傳失敗（34100）：`get_friend_list`、群組 6、`set_channel_name`、`get_latest_events`。
- `get_guild_info` / `get_guild_list` 的 data 同時保留舊 `group_*` 字段；`get_channel_info` 兼容舊單參數簽名。

### Kook

- U（17，均明確 10002）：`get_friend_list`、群組 6、`get_guild_member_info`、`get_guild_member_list`、`set_guild_name`、`leave_guild`、`get_channel_member_info`、`set_channel_name`、`leave_channel`、分片 2、`get_latest_events`。
- `upload_file` 經 `asset/create`，file_id 為資源 URL；`get_file` 僅解析 http(s) file_id（返回 URL 或下載位元組），其餘 id 返回 10002。
- `get_channel_list` 的 `joined_only=True` 返回 10004。

### QQ（QQBot）

- U（12）：`get_user_info`、`get_friend_list`、`get_group_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_channel_member_info`、`get_channel_member_list`、`get_file`、`get_file_fragmented`、`get_latest_events`（不緩存事件歷史）。
- `upload_file` / 分片上傳需 `target_type` + `target_id`（†，兼容 `group_id` / `user_id`）；file_id 為平台 `file_info`（帶 TTL），僅用於同一目標的富媒體發送；QQ 開放平台無文件下載接口，`get_file` 明確 10002。
- `leave_channel` 映射為 `DELETE /channels/{channel_id}`。

### Oopz

- ?（12）：原生路由 `get_self_info`、`get_user_info`、`get_friend_list`、`get_group_info`、`get_group_list`、`get_guild_info`、`get_guild_list`、`get_channel_list`、`delete_message`、`get_file`、`leave_guild`，及 `send_message`（Send DSL）。
- U（16）：`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、`set_guild_name`、`get_guild_member_info`、`get_guild_member_list`、`get_channel_info`、`set_channel_name`、`get_channel_member_info`、`get_channel_member_list`、`leave_channel`、`upload_file`、分片 2、`get_latest_events`。
- `call_api("send_message")` 明確 10002，發送經 Send DSL；元動作 3 為本地狀態（N）。

### TG（Telegram）

- 明確 10002：`get_friend_list`、`get_group_list`、`upload_file`、分片 2。
- 透傳失敗（34100）：`get_group_member_list`、`set_group_name`、頻道 12、`get_latest_events`。
- `get_file` 經 `getFile` + 文件下載；`get_user_info` / `get_group_info` 經 `getChat`。

### MX（Matrix）

- 明確 10002：`get_friend_list`（協定無好友概念）、分片 2。
- 透傳失敗（34100）：頻道 12、`get_latest_events`。
- `upload_file` 上傳內容倉庫返回 `mxc://` file_id；`get_file` 下載位元組，`type=url` 返回 10004。

### YH（雲湖 Bot）

- 明確 10002：`get_friend_list`、`get_group_list`、`get_group_member_info`、`get_group_member_list`、`set_group_name`、`leave_group`、分片 2。
- 透傳失敗（34100）：頻道 12、元動作 4（`get_latest_events` / `get_supported_actions` / `get_status` / `get_version` 均未實現）。
- 信息查詢（`get_self_info` / `get_user_info` / `get_group_info`）走非官方公開 Web API；`delete_message` 需 `chat_id` / `chat_type`（†）；`get_file` 經 CDN 下載（Referer 防盜鏈），`call_api` 路徑返回 base64。

### YHU（雲湖用戶端）

- ?（5）：`get_self_info`、`get_group_info`、`get_group_member_list`、`delete_message`（†）、`send_message`（Send DSL）。
- U（23）：`call_api` 僅路由 `/send`、`/edit`、`/recall` 等平台端點，其餘標準動作名明確 10002；`get_user_info` 未實現（平台擴展為 `get_user`）。
- 元動作 3 為本地狀態（N）；`get_group_member_list` 帶可選擴展參數 `keywords`。

### BILI（Bilibili）

- ?（3）：`get_self_info`、`get_user_info`、`send_message`。
- U（25）：其餘動作 `call_api` 兜底 10002。
- 元動作 3 本地實現（N）；`get_status` 的 data 為 `{"status": "ok"}`，不含 `good` / `bots`。

### Allons

- ?（2）：`send_message`（Send DSL）、`delete_message`。
- U（29）：其餘標準動作名（含元動作 3）明確 10002，不作為 HTTP 路徑透傳。

### WeCom（企業微信）

- U（23）：`get_friend_list`、群組 6、`delete_message`、頻道 12、`get_latest_events` 落入端點透傳（34100）；分片 2 明確 10002。
- `upload_file` / `get_file` 經 `media/upload` / `media/get`（臨時素材 `media_id`）。

### MP（微信公眾號）

- U（24）：`get_user_info`、`get_friend_list`、群組 6、`delete_message`、頻道 12、`get_latest_events` 落入端點透傳（34100）；分片 2 明確 10002。
- `upload_file` / `get_file` 經臨時素材 `media_id`；未認證號主動推送受限（被動回覆上下文外返回 10003）。

### Email / MC（Minecraft）/ SB（Sandbox）/ WH（Webhook）

- 四家同構：N = `get_self_info`、`send_message`、元動作 3；其餘 26 動作 U（`call_api` 兜底 10002）。
- MC 的 `send_message` 經 RCON，僅 text 段（空消息 / 非法 target_id 返回 10002）；平台擴展 `get_player_list` / `exec`。
- WH 的 `send_message` 需配置 `outgoing_url`，未配置返回 10002。

### Term（Terminal）

- N（8）：`get_self_info`、`get_user_info`、`get_friend_list`、`get_group_list`（恆空列表）、`send_message`、元動作 3。
- U（23）：`get_group_info`、`get_group_member_info`、`get_group_member_list`、`delete_message` 明確 10002；`set_group_name`、`leave_group`、頻道 12、文件 4、`get_latest_events` 兜底 10002。

## 無公開文件平台

以下平台 / 服務端無公開 API 文件，矩陣中依賴其平台行為的單元格記 ?（適配器側實現代碼可在對應 `Core.py` 審計，但能力可用性無法據公開文件核驗）：

| 平台 | ? 範圍 | 說明 |
|------|--------|------|
| SnowLuma | 全部 31 | OB11 協議透傳 + 標準映射，服務端實現無公開文件 |
| Oopz | 12 個原生路由動作 + send_message | 私有 Web API |
| Allons | send_message、delete_message | 私有 HTTP API |
| Bilibili IM | get_self_info、get_user_info、send_message | IM 收發無公開文件 |
| YunhuUser | get_self_info、get_group_info、get_group_member_list、delete_message、send_message | 用戶端協議無公開文件 |

這些家的 U 單元格是適配器顯式行為（10002），不受文件缺失影響；本地元動作（N）同樣不依賴平台能力。

## 簽名偏離註記

| 適配器 | 動作 | 偏離 |
|--------|------|------|
| YH | `delete_message` | 需關鍵字參數 `chat_id`、`chat_type`（`group` / `user`），缺失返回 10003 |
| YHU | `delete_message` | 需位置參數 `chat_id`、`chat_type`（int），標準單參數呼叫不成立 |
| OB11 / SL | `upload_file` | 需 `group_id` 或 `user_id`（映射 `upload_group_file` / `upload_private_file`），缺失返回 10003 |
| QQ | `upload_file` | 需 `target_type`（user / group）+ `target_id`（相容 `group_id` / `user_id`），缺失返回 10003 |
| YHU | `get_group_member_list` | 預設可選參數 `keywords`（搜尋過濾） |

## 相關文件

**想確認動作的參數與回傳欄位**：
- [API 動作標準](api-action-spec.md) - 31 個動作的統一介面規範與檔案動作框架兜底
- [API 回應標準](api-response.md) - retcode 分段與標準回應結構

**想實作 / 補齊適配器的標準動作**：
- [適配器標準化指南（總綱）](standardization-guide.md) - OB12 基線與擴展發布流程
- [發送方法規範](send-method-spec.md) - Send DSL 與 Raw_ob12 反向轉換

**想查看某平台的完整特性與擴展動作**：
- [平台特性指南](../platform-guide/README.md) - 各平台能力與擴展宣告