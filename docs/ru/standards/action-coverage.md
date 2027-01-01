# Сравнение стандартных действий OneBot12 с перекрытиями адаптеров

> [!TIP]
> **Когда читать эту статью**: когда ваш модуль вызывает стандартные действия (например, `get_group_member_list` / `upload_file` и т.д.) на разных платформах и вам нужно убедиться, что целевой адаптер поддерживает это действие, а также узнать, что возвращается, если действие не поддерживается; или при проверке перекрытий стандартных действий адаптера и сверке списка unsupported. Если не нужно, пропустите.

В данной статье представлено статическое тестирование 31 стандартного действия из [спецификации API-действий](api-action-spec.md) для каждого официального адаптера: поочередное чтение маршрутов `call_api` из `Core.py`, внутренних классов `Api` и проверка на основе набора 10002. **Дата тестирования: 2026-12-11**, на основе исходного кода каждого адаптера на момент проверки (версии указаны в [таблице сокращений адаптеров](#сокращения-адаптеров)). Адаптеры постоянно обновляются, поэтому актуальная поддержка действий определяется с помощью `get_supported_actions` и фактически возвращаемого `retcode`.

## Легенда

| Значок | Значение |
|------|------|
| **N** | Нативная реализация: `Api` охватывает или `call_api` маршрутизируется на API платформы (`send_message` через `Send.Raw_ob12`), возможности платформы имеют открытую документацию, или это локальное поведение адаптера |
| **P** | Прозрачная передача: имя действия пересылается без изменений на сервер протокола, по протоколу ожидается поддержка (сервер OB12 может ожидать поддержку всех 31 действий; сервер OB11 только с тем же именем действия) |
| **U** | Не поддерживается: адаптер явно возвращает `10002`, или нет реализации и нет ожиданий по протоколу (некоторые не реализованные действия попадают в прозрачную передачу на исходный конечный узел, фактически проявляются как код ошибки платформы, см. [Общие примечания](#общие-примечания)) |
| **?** | Невозможно проверить: у адаптера есть реализация кода или путь прозрачной передачи, но у платформы / сервера нет открытой документации, фактическая доступность не может быть проверена (см. [Платформа без открытой документации](#платформа-без-открытой-документации)) |

`†` обозначает отклонение сигнатуры от стандарта (требуется дополнительный параметр контекста), см. [Примечание об отклонении сигнатуры](#примечание-об-отклонении-сигнатуры).

## Матрица покрытия

Строки = 31 стандартных действий (группированных по категориям), столбцы = сокращения адаптеров. Строки `send_message` определяются по стандартному входу `Send.Raw_ob12`.

| Действие | OB11 | OB12 | SL | DC | Kook | QQ | Oopz | TG | MX | YH | YHU | BILI | Allons | WeCom | MP | Email | MC | Term | SB | WH |
|------|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|----|
| **Пользователи (3)** | | | | | | | | | | | | | | | | | | | | |
| `get_self_info` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | U | N | N | N | N | N | N | N |
| `get_user_info` | N | P | ? | N | N | U | ? | N | N | N | U | ? | U | N | U | U | U | N | U | U |
| `get_friend_list` | P | P | ? | U | U | U | ? | U | U | U | U | U | U | U | U | U | U | N | U | U |
| **Группы (6)** | | | | | | | | | | | | | | | | | | | | |
| `get_group_info` | P | P | ? | U | U | N | ? | N | N | N | ? | U | U | U | U | U | U | U | U | U |
| `get_group_list` | P | P | ? | U | U | U | ? | U | N | U | U | U | U | U | U | U | U | N | U | U |
| `get_group_member_info` | P | P | ? | U | U | N | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| `get_group_member_list` | P | P | ? | U | U | N | U | U | N | U | ? | U | U | U | U | U | U | U | U | U |
| `set_group_name` | P | P | ? | U | U | U | U | U | N | U | U | U | U | U | U | U | U | U | U | U |
| `leave_group` | N | P | ? | U | U | U | U | N | N | U | U | U | U | U | U | U | U | U | U | U |
| **Сообщения (2)** | | | | | | | | | | | | | | | | | | | | |
| `send_message` | N | P | ? | N | N | N | ? | N | N | N | ? | ? | ? | N | N | N | N | N | N | N |
| `delete_message` | N | P | ? | N | N | N | ? | N | N | N† | ?† | U | ? | U | U | U | U | U | U | U |
| **Каналы (12)** | | | | | | | | | | | | | | | | | | | | |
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
| **Файлы (4)** | | | | | | | | | | | | | | | | | | | | |
| `upload_file` | N† | P | ?† | U | N | N† | U | U | N | N | U | U | U | N | N | U | U | U | U | U |
| `get_file` | U | P | ? | U | N | U | ? | N | N | N | U | U | U | N | N | U | U | U | U | U |
| `upload_file_fragmented` | U | P | ? | U | U | N | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_file_fragmented` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| **Метаданные (4)** | | | | | | | | | | | | | | | | | | | | |
| `get_latest_events` | U | P | ? | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U | U |
| `get_supported_actions` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_status` | P | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |
| `get_version` | U | P | ? | N | N | N | N | N | N | U | N | N | U | N | N | N | N | N | N | N |

## Сокращения адаптеров

| Сокращение | Репозиторий адаптера | Аудитная версия |
|-----------|----------------------|----------------|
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

## Общие примечания

- **Действия с файлами, обозначенные как U, не означают обязательное завершение с ошибкой**: при возврате `10002` для действий `upload_file` / `get_file` / двух фрагментированных действий, фреймворк по умолчанию использует файловый бэкенд (`sdk.file`) для выдачи file_id с префиксом `ep:`; матрица отслеживает поведение адаптерного уровня. ID, предоставленные платформой, не имеют префикса `ep:`, и фреймворк не обеспечивает их поддержку. Подробнее см. [Стандарт действий API §3.5](api-action-spec.md#35-%D0%A4%D0%B0%D0%B9%D0%BB%D0%BE%D0%B2%D1%8B%D0%B5-%D1%80%D0%B5%D1%81%D1%83%D1%80%D1%81%D1%8B-%D0%BE%D0%BF%D0%B5%D1%80%D0%B0%D1%86%D0%B8%D0%B8).
- **Два вида U**: Kook / QQ / Oopz / Allons / BILI / YHU / Email / MC / Term / SB / WH явно возвращают `10002` для не реализованных действий; DC / TG / MX / WeCom / MP / YH некоторые не реализованные действия (см. таблицу для каждого провайдера) прозрачно передаются на исходный конечный узел, фактически возвращая код ошибки платформы (например, `34100`) вместо `10002`. Модуль определяет поддержку по `retcode == 10002`; прозрачные ошибки также означают недоступность.
- **Фрагментированные действия маршрутизируются по основному имени действия**: методы фазы `ApiDSL` (prepare / transfer / finish) вызывают `call_api` с именем действия `upload_file_fragmented` / `get_file_fragmented` и параметром `stage`, матрица определяет по основному имени действия.
- **P в OB11 ограничено только именами действий OB11** (`get_friend_list` / 5 действий с группами / `get_status`): данные представляют поля протокола OB11, не унифицированы до стандартных полей OB12; уникальные имена действий OB12 (12 каналов, `get_file`, 2 фрагментированных, `get_latest_events`, `get_supported_actions`, `get_version`) не имеют соответствия в протоколе OB11, стандартный сервер OB11 возвращает ошибку о недоступности, обозначается как U.

## Сводка и примечания по поддержке различных платформ

### OB11 (OneBot11)

- N-отображения: `get_self_info` → `get_login_info`, `get_user_info` → `get_stranger_info`, `delete_message` → `delete_msg`, `leave_group` → `set_group_leave`, `send_message` → `send_msg`; `upload_file` требует `group_id` / `user_id` (†).
- U (18): каналы 12, `get_file`, фрагменты 2, `get_latest_events`, `get_supported_actions`, `get_version` — имена действий передаются напрямую в сервер OneBot11, протокол не поддерживает эти функции.

### OB12 (OneBot12)

- Все 31 действия P: имена действий прямой пересылки на сервер OneBot12, фактическая реализация зависит от реализации сервера.

### SL (SnowLuma)

- Все 31 действия ?: механизм — прямая пересылка OneBot11 + 5 стандартных отображений (аналогично OB11) + `upload_file` требует `group_id` / `user_id` (†); документация реализации SnowLuma не доступна, проверка работоспособности невозможна.

### DC (Discord)

- Явно 10002: `set_guild_name`, `get_guild_member_list`, `get_channel_member_info`, `get_channel_member_list`, `leave_channel`, файлы 4.
- Пересылка не удалась (34100): `get_friend_list`, группы 6, `set_channel_name`, `get_latest_events`.
- `get_guild_info` / `get_guild_list` возвращают одновременно старые поля `group_*`; `get_channel_info` совместим с устаревшим сигнатурой с одним параметром.

### Kook

- U (17, все явно 10002): `get_friend_list`, группы 6, `get_guild_member_info`, `get_guild_member_list`, `set_guild_name`, `leave_guild`, `get_channel_member_info`, `set_channel_name`, `leave_channel`, фрагменты 2, `get_latest_events`.
- `upload_file` через `asset/create`, file_id — URL ресурса; `get_file` анализирует только http(s) file_id (возвращает URL или байты), остальные id возвращают 10002.
- `get_channel_list` с `joined_only=True` возвращает 10004.

### QQ (QQBot)

- U (12): `get_user_info`, `get_friend_list`, `get_group_list`, `set_group_name`, `leave_group`, `set_guild_name`, `get_channel_member_info`, `get_channel_member_list`, `get_file`, `get_file_fragmented`, `get_latest_events` (не кэширует историю событий).
- `upload_file` / фрагментированная загрузка требует `target_type` + `target_id` (†, совместимо с `group_id` / `user_id`); file_id — платформенный `file_info` (с TTL), используется только для отправки мультимедиа в одну и ту же цель; QQ Open Platform не предоставляет интерфейс загрузки файлов, `get_file` явно возвращает 10002.
- `leave_channel` отображается в `DELETE /channels/{channel_id}`.

### Oopz

- ? (12): нативные маршруты `get_self_info`, `get_user_info`, `get_friend_list`, `get_group_info`, `get_group_list`, `get_guild_info`, `get_guild_list`, `get_channel_list`, `delete_message`, `get_file`, `leave_guild`, и `send_message` (Send DSL).
- U (16): `get_group_member_info`, `get_group_member_list`, `set_group_name`, `leave_group`, `set_guild_name`, `get_guild_member_info`, `get_guild_member_list`, `get_channel_info`, `set_channel_name`, `get_channel_member_info`, `get_channel_member_list`, `leave_channel`, `upload_file`, фрагменты 2, `get_latest_events`.
- `call_api("send_message")` явно возвращает 10002, отправка через Send DSL; 3 мета-действия — локальное состояние (N).

### TG (Telegram)

- Явно 10002: `get_friend_list`, `get_group_list`, `upload_file`, фрагменты 2.
- Пересылка не удалась (34100): `get_group_member_list`, `set_group_name`, каналы 12, `get_latest_events`.
- `get_file` через `getFile` + загрузка файла; `get_user_info` / `get_group_info` через `getChat`.

### MX (Matrix)

- Явно 10002: `get_friend_list` (в протоколе нет понятия друзей), фрагменты 2.
- Пересылка не удалась (34100): каналы 12, `get_latest_events`.
- `upload_file` возвращает `mxc://` file_id; `get_file` возвращает байты, `type=url` возвращает 10004.

### YH (Yunhu Bot)

- Явно 10002: `get_friend_list`, `get_group_list`, `get_group_member_info`, `get_group_member_list`, `set_group_name`, `leave_group`, фрагменты 2.
- Пересылка не удалась (34100): каналы 12, мета-действия 4 (`get_latest_events` / `get_supported_actions` / `get_status` / `get_version` не реализованы).
- Запросы информации (`get_self_info` / `get_user_info` / `get_group_info`) через неофициальные Web API; `delete_message` требует `chat_id` / `chat_type` (†); `get_file` через CDN (защита от кражи ссылок), `call_api` возвращает base64.

### YHU (Yunhu User)

- ? (5): `get_self_info`, `get_group_info`, `get_group_member_list`, `delete_message` (†), `send_message` (Send DSL).
- U (23): `call_api` перенаправляет только `/send`, `/edit`, `/recall` и другие платформенные эндпоинты, остальные стандартные имена действий явно возвращают 10002; `get_user_info` не реализован (платформа расширяется до `get_user`).
- Мета-действия 3 — локальное состояние (N); `get_group_member_list` с необязательным расширением `keywords`.

### BILI (Bilibili)

- ? (3): `get_self_info`, `get_user_info`, `send_message`.
- U (25): остальные действия `call_api` возвращают 10002.
- Мета-действия 3 реализованы локально (N); `get_status` возвращает `{"status": "ok"}`, без `good` / `bots`.

### Allons

- ? (2): `send_message` (Send DSL), `delete_message`.
- U (29): остальные стандартные имена действий (включая мета-действия 3) явно возвращают 10002, не пересылаются как HTTP-пути.

### WeCom (WeCom Enterprise)

- U (23): `get_friend_list`, группы 6, `delete_message`, каналы 12, `get_latest_events` пересылаются в эндпоинт (34100); фрагменты 2 явно возвращают 10002.
- `upload_file` / `get_file` через `media/upload` / `media/get` (временные материалы `media_id`).

### MP (WeChat Official Account)

- U (24): `get_user_info`, `get_friend_list`, группы 6, `delete_message`, каналы 12, `get_latest_events` пересылаются в эндпоинт (34100); фрагменты 2 явно возвращают 10002.
- `upload_file` / `get_file` через временные материалы `media_id`; неавторизованные аккаунты ограничены в активной отправке (возвращают 10003 за пределами контекста пассивных ответов).

### Email / MC (Minecraft) / SB (Sandbox) / WH (Webhook)

- Четыре платформы идентичны: N = `get_self_info`, `send_message`, мета-действия 3; остальные 26 действий U (все `call_api` возвращают 10002).
- В MC `send_message` через RCON, только текстовый сегмент (пустое сообщение / недопустимый target_id возвращают 10002); платформа расширяется до `get_player_list` / `exec`.
- В WH `send_message` требует конфигурации `outgoing_url`, отсутствие конфигурации возвращает 10002.

### Term (Terminal)

- N (8): `get_self_info`, `get_user_info`, `get_friend_list`, `get_group_list` (всегда пустой список), `send_message`, мета-действия 3.
- U (23): `get_group_info`, `get_group_member_info`, `get_group_member_list`, `delete_message` явно возвращают 10002; `set_group_name`, `leave_group`, каналы 12, файлы 4, `get_latest_events` возвращают 10002.

## Платформы без открытой документации

Следующие платформы/серверные части не имеют открытой документации по API. В таблице матрицы ячейки, зависящие от поведения платформы, помечены знаком ? (код реализации адаптера можно проверить в соответствующем `Core.py`, но доступность функций нельзя подтвердить по открытой документации):

| Платформа | ? диапазон | Описание |
|-----------|-----------|----------|
| SnowLuma | все 31 | Прозрачная передача протокола OB11 + стандартное отображение, серверная реализация не имеет открытой документации |
| Oopz | 12 собственных маршрутов + send_message | Приватный Web API |
| Allons | send_message, delete_message | Приватный HTTP API |
| Bilibili IM | get_self_info, get_user_info, send_message | Отправка и получение IM не имеют открытой документации |
| YunhuUser | get_self_info, get_group_info, get_group_member_list, delete_message, send_message | Пользовательский протокол не имеет открытой документации |

Ячейки U для этих платформ представляют явное поведение адаптера (10002), и не зависят от отсутствия документации; локальные метадействия (N) также не зависят от возможностей платформы.

## Заметки о расхождениях подписей

| Адаптер | Действие | Отклонение |
|--------|------|------|
| YH | `delete_message` | Необходимы именованные параметры `chat_id` и `chat_type` (`group` / `user`), отсутствие возвращает 10003 |
| YHU | `delete_message` | Необходимы позиционные параметры `chat_id` и `chat_type` (int), стандартный вызов с одним параметром невозможен |
| OB11 / SL | `upload_file` | Необходимы `group_id` или `user_id` (отображаются как `upload_group_file` / `upload_private_file`), отсутствие возвращает 10003 |
| QQ | `upload_file` | Необходимы `target_type` (user / group) и `target_id` (совместимо с `group_id` / `user_id`), отсутствие возвращает 10003 |
| YHU | `get_group_member_list` | Дополнительно доступный необязательный параметр `keywords` (фильтрация поиска) |

## Связанные документы

**Хотите уточнить параметры и поля возврата действий**:
- [Стандарт API-действий](api-action-spec.md) - единый интерфейс для 31 действия и базовая структура для файловых действий
- [Стандарт API-ответов](api-response.md) - сегментация retcode и стандартная структура ответа

**Хотите реализовать / дополнить стандартные действия адаптера**:
- [Руководство по стандартизации адаптеров (общий план)](standardization-guide.md) - базовый уровень OB12 и процесс публикации расширений
- [Спецификация методов отправки](send-method-spec.md) - Send DSL и обратное преобразование в Raw_ob12

**Хотите посмотреть полные возможности и расширенные действия для конкретной платформы**:
- [Руководство по особенностям платформы](../platform-guide/README.md) - возможности и расширения для каждой платформы