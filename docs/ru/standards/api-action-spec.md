# Стандарт действий API ErisPulse

> [!TIP]
> **Когда нужно читать эту статью**: если вы реализуете стандартные действия DSL API (get_user_info / delete_message и т.д.) в адаптере или вызываете эти стандартные действия между модулями на разных платформах и вам нужно убедиться в параметрах и данных. Если не нужно, то можете пропустить.

В данном документе определены **единственные интерфейсы для стандартных действий API OneBot12** в адаптерах ErisPulse, что позволяет разработчикам модулей программировать на основе стандартных интерфейсов, а адаптеры отвечают за отображение на нативные API платформ.

> **Охват**: В стандартных действиях OneBot12, `ApiDSL` предоставляет строго типизированные методы для пользователей / групп / каналов (Guild) / управления сообщениями / мета (Meta) обычных интерфейсов (send_message обрабатывается `SendDSL.Raw_ob12`). Действия с файлами (upload_file / get_file) доступны по умолчанию, см. §3.5. Расширения платформы вызываются через `Api.call("prefix.action", ...)`. В спецификации есть 31 действие, доступных через вызов SDK: 3 действия с пользователями, 6 с группами, 12 с каналами, 2 с сообщениями, 4 с файлами, 4 мета-действия; два действия с разделением на части разбиты на этапы Python-методов. Наличие входной точки не означает, что конкретный адаптер поддерживает их, необходимо проверять фактическую реализацию и `get_supported_actions`.

## 1. Предыстория разработки

ErisPulse использует OneBot12 в качестве протокола для сообщений, событий и действий, а также предоставляет удобные интерфейсы и расширения; охват каждой платформы должен проверяться отдельно, нельзя предполагать полную совместимость из-за наличия методов SDK.

`ApiDSL` решает эту проблему, предоставляя строго типизированные стандартные методы действий:

```
Код модуля (унифицированный для всех платформ)             Реализация адаптера (платформенно-зависимая)
─────────────────              ──────────────────
adapter.Api.get_user_info("123")  →  call_api адаптера / переопределение
adapter.Api.get_group_list()      →  call_api адаптера / переопределение
adapter.Api.delete_message("id")  →  call_api адаптера / переопределение
```

## 2. Трехуровневая структура DSL

У адаптеров ErisPulse есть три параллельных внутренних класса DSL, каждый со своей задачей:

```
BaseAdapter
├── Send(SendDSL)       ← Отправка сообщений (Text/Image/Raw_ob12)
├── Request(RequestDSL)  ← Обработка запросов (accept/reject)
└── Api(ApiDSL)          ← Стандартные API-действия (пользователи/группы/каналы/управление сообщениями/файлы/мета)★
```

| DSL | Задача | Стиль методов | Возвращаемое значение |
|-----|------|---------|--------|
| `Send` | Отправка сообщений | Цепочка + `asyncio.Task` | Стандартный ответ |
| `Request` | Обработка событий запросов | `asyncio.Task` | Стандартный ответ |
| `Api` | Запросы/управление | `async` методы | Стандартный ответ |

## 3. Список стандартных действий

### 3.1 Действия с пользователями

| Метод | OB12 действие | Параметры | Возвращаемые данные |
|------|----------|------|----------|
| `get_self_info()` | `get_self_info` | Нет | `user_id`, `user_name`, `user_displayname` |
| `get_user_info(user_id)` | `get_user_info` | `user_id: str` | `user_id`, `user_name`, `user_displayname`, `user_remark` |
| `get_friend_list()` | `get_friend_list` | Нет | `list[get_user_info ответ]` |

### 3.2 Действия с группами

| Метод | OB12 действие | Параметры | Возвращаемые данные |
|------|----------|------|----------|
| `get_group_info(group_id)` | `get_group_info` | `group_id: str` | `group_id`, `group_name` |
| `get_group_list()` | `get_group_list` | Нет | `list[get_group_info ответ]` |
| `get_group_member_info(group_id, user_id)` | `get_group_member_info` | `group_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_group_member_list(group_id)` | `get_group_member_list` | `group_id: str` | `list[get_group_member_info ответ]` |
| `set_group_name(group_id, group_name)` | `set_group_name` | `group_id: str`, `group_name: str` | Нет |
| `leave_group(group_id)` | `leave_group` | `group_id: str` | Нет |

### 3.3 Управление сообщениями

| Метод | OB12 действие | Параметры | Описание |
|------|----------|------|------|
| `delete_message(message_id)` | `delete_message` | `message_id: str` | Отмена/удаление сообщения |

> **Отправка сообщений** (`send_message`) обрабатывается `SendDSL` через `Raw_ob12`, не повторяется в `ApiDSL`.

### 3.4 Действия с каналами (Guild)

Система OneBot12 для каналов разделена на два уровня: **канал (guild)** и **подканал (channel)**.

| Метод | OB12 действие | Параметры | Возвращаемые данные |
|------|----------|------|----------|
| `get_guild_info(guild_id)` | `get_guild_info` | `guild_id: str` | `guild_id`, `guild_name` |
| `get_guild_list()` | `get_guild_list` | Нет | `list[get_guild_info ответ]` |
| `set_guild_name(guild_id, guild_name)` | `set_guild_name` | `guild_id: str`, `guild_name: str` | Нет |
| `get_guild_member_info(guild_id, user_id)` | `get_guild_member_info` | `guild_id: str`, `user_id: str` | `user_id`, `user_name`, `user_displayname` |
| `get_guild_member_list(guild_id)` | `get_guild_member_list` | `guild_id: str` | `list[get_guild_member_info ответ]` |
| `leave_guild(guild_id)` | `leave_guild` | `guild_id: str` | Нет |
| `get_channel_info(guild_id, channel_id)` | `get_channel_info` | `guild_id: str`, `channel_id: str` | `channel_id`, `channel_name` |
| `get_channel_list(guild_id, *, joined_only)` | `get_channel_list` | `guild_id: str`, `joined_only: bool=false` | `list[get_channel_info ответ]` |
| `set_channel_name(guild_id, channel_id, channel_name)` | `set_channel_name` | `guild_id`, `channel_id`, `channel_name` | Нет |
| `get_channel_member_info(guild_id, channel_id, user_id)` | `get_channel_member_info` | `guild_id`, `channel_id`, `user_id` | `user_id`, `user_name`, `user_displayname` |
| `get_channel_member_list(guild_id, channel_id)` | `get_channel_member_list` | `guild_id`, `channel_id` | `list[get_channel_member_info ответ]` |
| `leave_channel(guild_id, channel_id)` | `leave_channel` | `guild_id`, `channel_id` | Нет |

> Система каналов и группы (group) независимы: платформы Discord / QQ канал / Kook реализуют интерфейсы каналов, традиционные QQ / WeChat реализуют интерфейсы групп, оба могут существовать одновременно или только один.

### 3.5 Действия с файлами и ресурсами

> [!TIP]
> **Доступно по умолчанию**: `upload_file` / `get_file` сначала прозрачно передаются адаптеру; если адаптер возвращает `10002 Unsupported Action`, то используется файловый бэкенд по умолчанию (sdk.file, встроенный локальный бэкенд), обеспечивая нулевую конфигурацию для закрытия цепочки загрузки и получения, без маркировки поддержки. Если адаптер возвращает успешный результат, то он прозрачно передается, поведение не меняется. Фреймворк подписывает `file_id` в виде `ep:<sha256>` (адресация по содержимому, одинаковое содержимое — одинаковый id); префикс `ep:` в id будет обрабатываться фреймворком независимо от текущего адаптера. ID без префикса платформы должны обрабатываться адаптером, который создал эту ссылку, нельзя только по наличию этого поля в сообщении утверждать, что текущий адаптер может загрузить или повторно использовать этот ресурс. Если адаптер не поддерживает ID без `ep:` возвращает `10002 Unsupported Action` (фреймворк не поддерживает платформенные ID); если действие реализовано, но не поддерживается запрашиваемый способ получения, то возвращается стандартная ошибка `10004 Unsupported Param`, не возвращайте недоступный URL или путь (локальный бэкенд фреймворка поддерживает `path` / `data`, не выдает URL). В конфигурационном разделе `[ErisPulse.file]`: `enabled` (по умолчанию true, false возвращает адаптеру прозрачную передачу) / `dir` / `quota_mb` / `max_file_mb` (по умолчанию 64.0, максимальный размер файла в MB, 0 = неограниченно, превышение отклоняет сохранение) / `ttl_hours` / `cleanup_interval` (по умолчанию 3600 секунд, 0 = отключить периодическую очистку) / `inbound_pin` (по умолчанию false, true включает предварительное извлечение медиа-сегментов входящих событий и сохранение в файловый бэкенд фреймворка, выдача `ep:` file_id).
>
> `SendDSL.File(file, filename)` по-прежнему является удобным входом для прямой передачи URL / пути / байтов (см. [спецификацию методов отправки](send-method-spec.md)), не эквивалентно `upload_file`, который завершает регистрацию ресурса.

Полная передача (маленькие файлы):

| Метод | OB12 действие | Параметры | Возвращаемые данные |
|------|----------|------|----------|
| `upload_file(*, type, name, ...)` | `upload_file` | `type`, `name`, `url`/`path`/`data`, `headers?`, `sha256?` | `file_id` |
| `get_file(file_id, type)` | `get_file` | `file_id: str`, `type: str` | `name`, `sha256` (фреймворк по умолчанию), `url`/`path`/`data` |

`get_file` параметр `type` по умолчанию соответствует источнику: `ep:` id фреймворка по умолчанию `data`, платформенные id по умолчанию `url`; явное указание `type="url"` при обработке `ep:` возвращает `10004`.

`upload_file` параметр `type`:
- `"url"`: загрузка по URL (требуется предоставить `url`)
- `"path"`: загрузка по локальному пути (требуется предоставить `path`)
- `"data"`: загрузка по двоичным данным (требуется предоставить `data`)

#### 3.5.1 Передача с разделением (большие файлы)

OneBot12 `upload_file_fragmented` / `get_file_fragmented` различают этапы по `stage`. `ApiDSL` разбивает действия на отдельные методы (offset — смещение в байтах, `data` в JSON — Base64);
адаптер должен реализовать или делегировать эти действия поддерживающему бэкенду, нельзя декларировать поддержку, если SDK имеет методы этапов:

**Три этапа разделенной загрузки**: `prepare` → `transfer` (цикл по частям) → `finish`

| Метод | Этап | Параметры | Возвращаемые данные |
|------|-----------|------|----------|
| `upload_file_fragmented_prepare(name, total_size)` | `prepare` | `name: str`, `total_size: int` | `file_id` (используется в течение передачи) |
| `upload_file_fragmented_transfer(file_id, offset, data)` | `transfer` | `file_id`, `offset: int`, `data: bytes` | Нет |
| `upload_file_fragmented_finish(file_id, sha256)` | `finish` | `file_id`, `sha256: str` (проверка целостности файла) | `file_id` |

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

**Два этапа разделенного скачивания**: `prepare` → `transfer` (цикл по частям)

| Метод | Этап | Параметры | Возвращаемые данные |
|------|-----------|------|----------|
| `get_file_fragmented_prepare(file_id)` | `prepare` | `file_id` | `name`, `total_size`, `sha256` |
| `get_file_fragmented_transfer(file_id, offset, size)` | `transfer` | `file_id`, `offset: int`, `size: int` | `data` (данные текущей части) |

#### 3.5.2 Граница между платформенными действиями с ресурсами и вложениями сообщений

Два уровня не смешиваются:

- **Платформенные действия с ресурсами** (`upload_file` / `get_file` / разделенные) действительны только тогда, когда у платформы есть таблица регистрации ресурсов: QQBot `file_info`, ресурсы Kook url, `media_id` для WeChat Public Account / Enterprise WeChat, `mxc://` для Matrix, `fileKey` для Yunhu. Платформы без таблицы регистрации (Discord, Email, Minecraft, Terminal, Sandbox, Webhook) возвращают `10002`, что является семантически корректным, а не отсутствием возможностей.
- **Вложения сообщений** (медиа-сегменты) есть на каждой платформе, но имеют разные формы: URL, multipart, `media_id`, `mxc://`, `file_path`, MIME base64, `base64://`. Этот уровень унифицируется внутренней моделью файлов фреймворка:
  - Входящие: `event.get_files()` / `event.get_file()` преобразуют любую форму в байты и через `sdk.file.store` создают `ep:` (адресация по содержимому, управление квотой / TTL / `max_file_mb`); `source_file_id` сохраняет платформенный оригинальный идентификатор. URL в сегменте используется только как метаданные источника — URL может устареть, требует аутентификации или не может быть внешним, не используется в качестве основного хранилища.
  - Если платформенный идентификатор не удается распарсить, но в сегменте есть URL, то происходит возврат к загрузке по этому URL (сценарий прямой CDN-ссылки, как в Discord и т.д.).
  - Исходящие: бизнес передает `ep:` / url / path / bytes, адаптер-конвертер преобразует в платформенную форму; платформы без таблицы регистрации напрямую встраивают байты (например, вложение в формате MIME для Email).
- Вложения на платформах без модели файлов не проходят через процесс upload / get-id, но все равно полноценно передаются и получены; `10002` не означает отсутствие возможностей с вложениями.

### 3.6 Мета-действия

Мета-действия не привязаны к конкретному аккаунту, не требуют `Using()` для указания бота.

| Метод | OB12 действие | Параметры | Возвращаемые данные |
|------|----------|------|----------|
| `get_latest_events(limit, timeout)` | `get_latest_events` | `limit: int=0`, `timeout: int=0` | Массив объектов событий (без мета-событий) |
| `get_supported_actions()` | `get_supported_actions` | Нет | `list[str]` поддерживаемые имена действий |
| `get_status()` | `get_status` | Нет | `good: bool`, `bots: list[{self, online, ...}]` |
| `get_version()` | `get_version` | Нет | `impl`, `version`, `onebot_version` |

### 3.7 Общие расширения действий

| Метод | Описание |
|------|------|
| `call(action, **params)` | Эскейп-капсула для платформенных расширений действий, следует правилу именования OB12 `{prefix}.{action}` |

## 4. Способы использования

### 4.1 Базовый вызов

```python
from ErisPulse import adapter

# Получение информации о пользователе (унифицировано для всех платформ)
result = await adapter.myplatform.Api.get_user_info("123456")
if result["status"] == "ok":
    user_name = result["data"]["user_name"]
    print(f"Имя пользователя: {user_name}")

# Получение списка групп
result = await adapter.myplatform.Api.get_group_list()
groups = result["data"]

# Отмена сообщения
await adapter.myplatform.Api.delete_message("msg_123456")
```

### 4.2 Указание аккаунта бота (многопользовательский режим)

```python
# Использование указанного аккаунта бота для выполнения операций
info = await adapter.myplatform.Api.Using("bot1").get_self_info()
```

### 4.3 Платформенные расширенные действия

```python
# Вызов платформенного расширенного действия (рекомендуется использовать правило именования {prefix}.{action})
result = await adapter.telegram.Api.call(
    "telegram.send_sticker",
    sticker_id="CAACAgIAAxkBAA...",
)
```

### 4.4 Использование в обработчике событий

```python
from ErisPulse.Core.Event import message

@message()
async def handle(event):
    # Получение подробной информации об отправителе
    user_id = event.get_user_id()
    platform = event.get_platform()

    result = await getattr(adapter, platform).Api.get_user_info(user_id)
    if result["status"] == "ok":
        user_name = result["data"]["user_name"]
        await event.reply(f"Привет, {user_name}!")
```

## 5. Реализация адаптера

### 5.1 Поведение по умолчанию (без конфигурации)

По умолчанию реализация `ApiDSL` передает имя стандартного действия как `endpoint` непосредственно в `adapter.call_api()`:

```python
# По умолчанию реализация ApiDSL эквивалентна:
async def get_user_info(self, user_id: str) -> dict:
    return await self._adapter.call_api("get_user_info", user_id=user_id, account_id=self._account_id)
```

> **Поле аккаунта**: Фреймворк автоматически адаптирует привязку аккаунта в зависимости от фактического потребления `call_api` адаптером (стандартное имя `account_id`; старое имя `_account_id` автоматически переименовывается; функция тела `params.pop` также распознает), если поле не потребляется, оно удаляется, чтобы избежать утечки в платформенные параметры, и выдается одно предупреждение — форма потребления подробнее см. [Разработка адаптера - Привязка аккаунта](../developer-guide/adapters/core-concepts.md#привязка-аккаунта).

**Сценарий применения**: Когда底层 бэкенд адаптера сам следует протоколу OneBot12 для стандартных действий, `call_api` естественным образом поддерживает имена стандартных действий (например, при прямом подключении к сервису, следующему этому протоколу).

### 5.2 Переопределение стандартных методов (отображение на нативные API платформы)

Адаптер может переопределить отдельные стандартные методы, отображая их на нативные API платформы:

```python
class MyAdapter(BaseAdapter):

    class Api(BaseAdapter.Api):
        """Реализация стандартных API-действий для MyPlatform"""

        async def get_user_info(self, user_id: str) -> dict:
            # Отображение на нативный API платформы
            raw = await self._adapter._request("GET", f"/users/{user_id}")
            if raw.get("code") != 0:
                # Ошибка на стороне платформы: используйте диапазон 341xx～345xx для самоприсвоенных последних трех цифр (346xx зарезервирован фреймворком, не используйте)
                return self._adapter.make_error(retcode=34400, message="Пользователь не существует")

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

        async def get_friend_list() -> dict:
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

### 5.3 Не поддерживаемые действия

Не перекрытые стандартные методы адаптера используют реализацию по умолчанию (делегируются `call_api`). Если `call_api` также не поддерживает это действие, следует вернуть стандартный ответ об ошибке:

```python
async def call_api(self, endpoint: str, **params):
    if endpoint not in self._supported_endpoints:
        return self.make_error(retcode=10002, message=f"Не поддерживаемое действие: {endpoint}")
    # ... вызов API платформы
```

Разработчики модулей могут проверить поддержку по коду возврата:

```python
result = await adapter.myplatform.Api.get_friend_list()
if result["retcode"] == 10002:
    print("Платформа не поддерживает получение списка друзей")
```

## 6. Формат ответа

Все методы `ApiDSL` возвращают стандартный формат ответа API (см. [Стандарт ответа API](api-response.md)):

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

> **Важно**: У методов получения информации `message_id` — пустая строка (только у методов отправки сообщений есть `message_id`).

## 7. Отношения с SendDSL / RequestDSL

| Сценарий | Используемый DSL | Пример |
|------|---------|------|
| Отправка сообщений | `Send` | `adapter.Send.To("group", "123").Text("hi")` |
| Принятие/отклонение запросов | `Request` | `adapter.Request("req_id").accept()` |
| Получение информации о пользователе/группе | `Api` | `adapter.Api.get_user_info("123")` |
| Отмена сообщения | `Api` | `adapter.Api.delete_message("msg_id")` |
| Выход из группы | `Api` | `adapter.Api.leave_group("group_id")` |

## 8. Проверочный список реализации адаптера

### Стандартные действия
- [ ] `call_api` может обрабатывать имена стандартных действий (или переопределить соответствующий метод `ApiDSL`)
- [ ] Не поддерживаемые действия возвращают `retcode=10002`
- [ ] Ответы соответствуют стандартному формату ответа API
- [ ] Поле `data` содержит поля, определенные в стандарте OB12
- [ ] Платформы с каналами должны реализовать `get_guild_*` / `get_channel_*` / `leave_guild` / `leave_channel`
- [ ] Следовать требованиям OneBot12 и предоставлять стандартные мета-действия; `get_latest_events` должен поддерживаться только через HTTP-коммуникацию
- [ ] `get_supported_actions` в `data` — это массив имен действий; перечислить все реализованные действия (может не включать `get_latest_events`), а не список методов SDK
- [ ] Информация о поддержке файловых действий, способах получения и области действия `file_id` указана; прямая передача `SendDSL.File` не является доказательством реализации файловых действий

### Расширенные действия
- [ ] Платформенные расширенные действия используют именование `{prefix}.{action}`
- [ ] Параметры и ответы расширенных действий по-прежнему соответствуют структуре запроса/ответа OneBot12

## 9. Сопутствующие документы

**Сопутствующие документы при реализации возвращаемых значений Api DSL**:
- [Стандарт ответа API](api-response.md) - Стандартный формат ответа API адаптера

**Другие DSL в одном адаптере**:
- [Спецификация методов отправки](send-method-spec.md) - Нормы именования и параметров методов Send
- [Спецификация действий запросов](request-action-spec.md) - Использование Request DSL

**Сопутствующие документы со стороны событий**:
- [Стандарт преобразования событий](event-conversion.md) - Формат событий и стандарт сегментов сообщений