# Документация по функциям платформы Yunhu

YunhuAdapter — это адаптер, построенный на протоколе Yunhu, объединяющий все модули функций Yunhu и предоставляющий единый интерфейс для обработки событий и операций сообщений.

---

## Информация о документации

- Версия соответствующего модуля: 4.7.0
- Ответственный: ErisPulse
- Последнее обновление: 2026-12-13

## Основная информация

- Описание платформы: Yunhu — это корпоративная платформа мгновенной связи
- Название адаптера: YunhuAdapter
- Поддержка нескольких аккаунтов: поддержка идентификации и настройки нескольких аккаунтов ботов Yunhu с помощью bot_id
- Поддержка цепочечных модификаторов: поддержка цепочечных методов модификаторов, таких как `.Reply()`
- Совместимость с OneBot12: поддержка отправки сообщений в формате OneBot12

## Обновление до стандарта v5 (4.4.0)

Данный адаптер успешно завершил выравнивание по стандарту v5 (инкрементальное обновление, API-совместимость):

- **Полный набор API-методов официального сервера** (расширения API DSL): редактирование сообщений, массовая отправка, список сообщений, пользовательские/глобальные доски, запрет/удаление участников группы, настройка типа сообщений в группе, CRUD-операции с тегами групп, добавление тегов пользователям
- **Стандартный компонент keyboard** (стандартный компонент для межплатформенной взаимодействия): {"type": "keyboard", "data": {"rows": [[{"label", "type": "callback|link", "data"}]]}} автоматически преобразуется в кнопки Yunhu; модификаторы .Buttons(rows) / .Keyboard(rows) принимают общую структуру (оригинальная структура обратная совместимость)
- **Стандартные поля для взаимодействия с обратной связью**: события кнопки/взаимодействия A2UI включают стандартные поля interaction_id / button_data
- **Назначение задачи spawn_background**: задачи WS-соединения используют `runtime.spawn_background`
- **Мягкая зависимость от фреймворка**: при запуске проверяется ErisPulse>=2.7.1 и выводится предупреждение; при запуске выводится лог версии

### Платформенные расширенные действия (методы call / Api)

```python
from ErisPulse import sdk
yunhu = sdk.adapter.get("yunhu")

# Методы Api (официальные API сервера)
await yunhu.Api.edit_message(msg_id, recv_id, "group", "text", {"text": "новый контент"})
await yunhu.Api.batch_send(["userId1", "userId2"], "text", {"text": "анонс"})
await yunhu.Api.get_message_list(group_id, "group", before=10)
await yunhu.Api.set_user_board(chat_id, "group", "контент доски", expire_time=3600)
await yunhu.Api.dismiss_global_board()
await yunhu.Api.gag_group_member(group_id, user_id, 600)      # запрет на 600 секунд, 0=отмена
await yunhu.Api.remove_group_member(group_id, user_id)
await yunhu.Api.set_group_msg_type_limit(group_id, "text,image")
await yunhu.Api.create_group_tag(group_id, "VIP", color="#FF5733")
await yunhu.Api.add_user_tag(group_id, user_id, "VIP")

# Обратная связь с кнопкой (стандартные поля)
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_button(event):
    if event.get("platform") == "yunhu" and event.get("button_data"):
        data = event["button_data"]     # универсальное получение значений
        interaction_id = event["interaction_id"]
```

> Полное описание стандарта см. в [Гид по стандартизации компонентов взаимодействия](../standards/standardization-guide.md).

## Обновление официального API до v4.7.0

В этом обновлении адаптер соответствует документации Yunhu v2 для API сервера и полей событий:

- **Официальный список групп**: `get_group_list` (GET /bot/groups), `get_group_member_list` / `get_group_member_info` (GET /group/members, требуется разрешение на список участников от владельца/администратора)
- **Официальная информация о боте**: `get_self_info` использует GET /bot/info (включая статус приостановки/заблокированности); при запуске получение bot_id использует официальный интерфейс, пустая проверка группы служит резервным вариантом
- **Официальная информация о группе**: `get_group_info` использует GET /group/info, возвращает права (allowEditGroupInfo и т.д.), ограничения типа сообщений и статус блокировки
- **Уведомления @**: в отправленные сообщения в группу записывается `content.at` список ID пользователей (пользователи, упомянутые @, получат уведомление)
- **Стандартизация кнопок**: стандартизированные строки кнопок выводят `text` / `actionType` (1 — переход, 2 — копирование, 3 — отправка отчета); оригинальная структура `{text, actionType}` прозрачно передается
- **Типы контента**: добавлены статьи `yunhu_post`, видеозвонки `yunhu_live` и неизвестные типы `yunhu_content`
- **Коды ошибок**: платформа 1002 → 10003; 1003/1004/1005/1007 → 34100 (message прозрачная передача)
- **Ограничения на медиа**: максимальный размер загрузки изображений 10 МБ, видео/файлов 20 МБ; при запрете время только принимает 0/600/3600/21600/43200/-1
- **Не распознанные события**: теперь превращаются в `notice` + `detail_type="yunhu.unrecognized_event"` (больше не генерируются `type="unknown"`)

## Стандартизация (4.6.2)

В этом обновлении адаптер завершил стандартизацию, структура ответа и коды ошибок соответствуют [Спецификации ответа API](../standards/api-response.md).

### Замкнутый цикл аккаунтов и нескольких аккаунтов

- **Внедрение `self.account_id` в события** (внутреннее имя аккаунта): события, полученные в `self` объекте, содержат имя аккаунта, сгенерировавшего событие, `event.reply()` автоматически маршрутизируется к **аккаунту, обработавшему событие**, многоконтурная сцена не требует ручного `Using(bot_id)`
- **Двойные совместимые поля `call_api`**: `account_id` (стандартное имя) / `_account_id` (старое имя) могут указывать аккаунт, фреймворк ApiDSL (`Api.Using(...)`) автоматически адаптируется
- **`Send` читает `send_context`** (резервный аккаунт события): в контексте обработки событий вызов `Send` по умолчанию возвращается к исходному аккаунту

### Стандартизация кодов ошибок

| retcode | Значение | Описание |
|---------|----------|----------|
| 0 | Успешно | — |
| 33001 | Ошибка сети | Ошибка подключения к серверу Yunhu и т.п. |
| 34100 | Ошибка платформы | Yunhu вернул ошибку; исходный ответ сохранен в `yunhu_raw` |
| 10002 | Не поддерживается | Ресурс не существует (бот/пользователь/группа не существует) или стандартное действие без соответствующей возможности платформы |
| 10003 | Ошибка параметров | Отсутствуют или недействительные параметры |

> **Изменения 4.6.2**: после завершения `_platform`, `make_response` автоматически сопровождается `yunhu_raw`, ошибка платформы возвращается как `34100`; "бот/пользователь/группа не существует" из `34001` изменено на `10002` (ресурс не существует).

### Изменение структуры ответа

Оригинальное нестандартное поле `self` на верхнем уровне перемещено в `data.self_info` (включая bot_id), на верхнем уровне остаются только стандартные поля и `yunhu_raw`:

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

### Невозможные события больше не игнорируются

События Yunhu, которые невозможно распознать, теперь генерируют событие `type="unknown"` (поле `detail_type` содержит оригинальный тип события, оригинальные данные сохраняются в `yunhu_raw`) и выводят предупреждающий лог, модуль может использовать это для отслеживания неподдерживаемых типов событий.

### Соглашения по расширенным платформенным методам

Исторические расширенные платформенные методы (edit_message / batch_send / set_user_board / gag_group_member / create_group_tag и т.д.) продолжают оставаться доступными; **новые расширения платформы должны использовать `Api.call("yunhu.xxx", **params)`** (см. раздел «Расширенные платформенные действия» ниже).

---

## Поддерживаемые типы отправки сообщений

Все методы отправки реализованы с помощью цепочечной синтаксической конструкции, например:
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("user", user_id).Text("Hello World!")
```

Поддерживаемые типы отправки включают:
- `.Text(text: str)` — отправка текстового сообщения.
- `.Html(html: str)` — отправка HTML-форматированного сообщения. `.HTML(html)` является псевдонимом (для согласования с именем стандартного метода Send).
- `.Markdown(markdown: str)` — отправка Markdown-форматированного сообщения.
- `.MergeForward(nodes, title="Объединённая переписка")` — отправка объединённого пересланного сообщения (отображается в виде карточки HTML-сворачиваемого `<details>` элемента, отправляется через HTML-канал).
- `.A2UI(text: str)` — отправка сообщения в формате A2UI.
- `.Image(file: bytes, stream: bool = False, filename: str = None)` — отправка изображения, поддержка потоковой загрузки и пользовательского имени файла.
- `.Video(file: bytes, stream: bool = False, filename: str = None)` — отправка видео, поддержка потоковой загрузки и пользовательского имени файла.
- `.File(file: bytes, stream: bool = False, filename: str = None)` — отправка файла, поддержка потоковой загрузки и пользовательского имени файла.
- `.Batch(target_ids: List[str], message: str, content_type: str = "text", **kwargs)` — массовая отправка сообщений.
- `.Edit(msg_id: str, text: str, content_type: str = "text", buttons: List = None)` — редактирование существующего сообщения.
- `.Recall(msg_id: str)` — отмена отправки сообщения.
- `.Board(content: str, content_type: str = "text")` — публикация информационной доски. Область действия определяется `To()` (указанный целевой объект=локальная доска, не указан=глобальная доска). Цепочечные модификаторы: `.Expire(duration)` относительное истечение (секунды), `.ExpireAt(timestamp)` абсолютное истечение (секундный временной штамп), `.ForMember(member_id)` доска для участника группы; **при пустом контенте автоматически отменяется публикация доски**. Продолжает поддерживать старый стиль `Board("local", "анонс")` явного указания scope.
- `.DismissBoard()` — отмена публикации информационной доски. Область действия также определяется `To()`, поддерживает `.ForMember(member_id)`; продолжает поддерживать старый стиль `DismissBoard("local")`.
- `.Stream(content_type: str, content_generator: AsyncGenerator, **kwargs)` — отправка потокового сообщения.

### Методы управления группой

Все методы управления группой необходимо вызывать с помощью цепочечной синтаксической конструкции, указывая группу, например:
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

await yunhu.Send.To("group", group_id).Kick(user_id)
```

- `.Kick(user_id: str)` — удаление участника группы. Бот должен иметь права "Разрешить удаление участников группы".
- `.Ban(user_id: str, duration: int = 600)` — запрет пользователя. `duration` — продолжительность запрета (секунды), 0 — отмена, -1 — пожизненный запрет. Бот должен иметь права "Разрешить запрет пользователей".
- `.CreateTag(tag: str, color: str = None, desc: str = None, sort: int = None)` — создание тега группы. `color` в формате #RRGGBB, `sort` — чем меньше, тем выше в списке. Бот должен иметь права "Разрешить управление тегами группы".
- `.EditTag(tag: str, new_tag: str = None, color: str = None, desc: str = None, sort: int = None)` — изменение тега группы. Параметры необязательны, не передаются — не изменяются. Бот должен иметь права "Разрешить управление тегами группы".
- `.DeleteTag(tag: str)` — удаление тега группы. Бот должен иметь права "Разрешить управление тегами группы".
- `.GetTagList()` — получение списка тегов группы. Возвращает ответ с массивом `list`.
- `.AddUserTag(user_id: str, tag: str)` — добавление тега пользователю. Бот должен иметь права "Разрешить управление тегами группы".
- `.RemoveUserTag(user_id: str, tag: str)` — удаление тега у пользователя. Бот должен иметь права "Разрешить управление тегами группы".
- `.SetMsgTypeLimit(types: str)` — ограничение типов сообщений в группе. `types` — имена типов сообщений, разделённые запятыми (например, `"text,image,video"`), пустая строка означает неограниченные типы. Бот должен иметь права "Разрешить изменение информации о группе".

### Методы получения сообщений

Получение истории сообщений указанного диалога (пользователь/группа) необходимо вызывать с помощью цепочечной синтаксической конструкции, указывая цель, например:
```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

result = await yunhu.Send.To("group", group_id).GetMessages(before=10)
```

- `.GetMessages(message_id: str = None, before: int = None, after: int = None)` — получение истории сообщений диалога. Возвращает ответ с массивом `list` и общим количеством `total`.
  - `message_id` — ID сообщения (необязательно). Если не указан, в сочетании с `before` возвращает последние N сообщений.
  - `before` — возвращает N сообщений до указанного ID.
  - `after` — возвращает N сообщений после указанного ID.
  - > **Важно:** `before` и `after` должны быть указаны хотя бы один и больше 0, иначе сервер не вернёт никаких сообщений.

Область действия доски определяется `To()` автоматически:
- Указание `To(target_type, target_id)` → локальная доска (указанный пользователь/группа)
- Не указано `To()` → глобальная доска

```python
# Локальная доска (относительное истечение через 60 секунд)
await yunhu.Send.To("group", group_id).Expire(60).Board("анонс", content_type="markdown")

# Доска для участника группы (видна только указанному участнику)
await yunhu.Send.To("group", group_id).ForMember(user_id).Board("видно только тебе")

# Абсолютный временной штамп истечения
await yunhu.Send.To("group", group_id).ExpireAt(1785208268).Board("анонс по истечении времени")

# Глобальная доска
await yunhu.Send.Board("глобальный анонс")

# Очистка локальной доски (пустой контент → автоматическая отмена публикации)
await yunhu.Send.To("group", group_id).Board("")
```

### Параметры кнопок

Параметр `buttons` — это вложенный список, представляющий макет и функции кнопок. Каждый объект кнопки содержит следующие поля:

| Поле         | Тип   | Обязательно | Описание                                                                 |
|--------------|--------|----------|----------------------------------------------------------------------|
| `text`       | string | Да       | Текст на кнопке                                                         |
| `actionType` | int    | Да       | Тип действия：<br>`1`: переход по URL<br>`2`: копирование<br>`3`: отправка отчета            |
| `url`        | string | Нет       | Используется, когда `actionType=1`, указывает целевой URL для перехода                         |
| `value`      | string | Нет       | Когда `actionType=2`, это значение копируется в буфер обмена<br>Когда `actionType=3`, это значение отправляется подписчику |

Пример:
```python
buttons = [
    [
        {"text": "Копировать", "actionType": 2, "value": "xxxx"},
        {"text": "Перейти", "actionType": 1, "url": "http://www.baidu.com"},
        {"text": "Отправить отчет", "actionType": 3, "value": "xxxxx"}
    ]
]
await yunhu.Send.To("user", user_id).Buttons(buttons).Text("Сообщение с кнопками")
```
> **Важно:**
> - Только пользователи, нажавшие кнопку **Отправить отчет**, получат уведомление, **копирование** и **переход по URL** не могут получить уведомление.

### Цепочечные модификаторы (могут быть комбинированы)

Цепочечные модификаторы возвращают `self`, поддерживают цепочечное использование, должны вызываться перед окончательным методом отправки:

- `.Reply(message_id: str)` — ответить на указанное сообщение.
- `.At(user_id: str)` — упомянуть указанного пользователя.
- `.AtAll()` — упомянуть всех.
- `.Buttons(buttons: List)` — добавить кнопки.

### Примеры цепочечного вызова

```python
# Базовая отправка
await yunhu.Send.To("user", user_id).Text("Hello")

# Ответ на сообщение
await yunhu.Send.To("group", group_id).Reply(msg_id).Text("Ответ на сообщение")

# Ответ + кнопки
await yunhu.Send.To("group", group_id).Reply(msg_id).Buttons(buttons).Text("Сообщение с ответом и кнопками")
```

### Примеры управления группой

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# Удаление участника группы
await yunhu.Send.To("group", group_id).Kick(user_id)

# Запрет пользователя (10 минут)
await yunhu.Send.To("group", group_id).Ban(user_id, duration=600)

# Отмена запрета
await yunhu.Send.To("group", group_id).Ban(user_id, duration=0)

# Пожизненный запрет
await yunhu.Send.To("group", group_id).Ban(user_id, duration=-1)

# Создание тега группы
await yunhu.Send.To("group", group_id).CreateTag("VIP-пользователь", color="#FF5733", desc="VIP-член")

# Изменение тега группы
await yunhu.Send.To("group", group_id).EditTag("VIP-пользователь", new_tag="SVIP-пользователь", color="#33C4FF")

# Удаление тега группы
await yunhu.Send.To("group", group_id).DeleteTag("VIP-пользователь")

# Получение списка тегов группы
result = await yunhu.Send.To("group", group_id).GetTagList()

# Добавление тега пользователю
await yunhu.Send.To("group", group_id).AddUserTag(user_id, "VIP-пользователь")

# Удаление тега у пользователя
await yunhu.Send.To("group", group_id).RemoveUserTag(user_id, "VIP-пользователь")

# Установка ограничения типа сообщений
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("text,image,video")

# Отмена ограничения типа сообщений
await yunhu.Send.To("group", group_id).SetMsgTypeLimit("")
```

### Примеры получения сообщений

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# Получение последних 10 сообщений группы (всего возвращается 10 сообщений)
result = await yunhu.Send.To("group", group_id).GetMessages(before=10)

# Получение 10 сообщений до указанного ID в группе (всего возвращается 11 сообщений)
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10)

# Получение по 10 сообщений до и после указанного ID в группе (всего возвращается 21 сообщение)
result = await yunhu.Send.To("group", group_id).GetMessages(message_id="msg_xxx", before=10, after=10)

# Получение истории сообщений диалога с пользователем
result = await yunhu.Send.To("user", user_id).GetMessages(message_id="msg_xxx", before=10)
```

### Поддержка OneBot12 сообщений

Адаптер поддерживает отправку сообщений в формате OneBot12, что облегчает совместимость между платформами:

- `.Raw_ob12(message: List[Dict], **kwargs)` — отправка сообщения в формате OneBot12.

```python
# Отправка сообщения в формате OneBot12
ob12_msg = [{"type": "text", "data": {"text": "Hello"}}]
await yunhu.Send.To("user", user_id).Raw_ob12(ob12_msg)

# В сочетании с цепочечными модификаторами
ob12_msg = [{"type": "text", "data": {"text": "Ответ на сообщение"}}]
await yunhu.Send.To("group", group_id).Reply(msg_id).Raw_ob12(ob12_msg)
```

## Стандартные API действия (ApiDSL)

> [!NOTE]
> Эта функция требует ErisPulse **2.7.0+** и YunhuAdapter **4.3.0+**.

Помимо `Send` цепочечной отправки, адаптер предоставляет внутренний класс `Api`, который предоставляет стандартные API действия OneBot12 и расширенные действия платформы Yunhu. Все методы возвращают стандартный формат ответа.

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# Информация (get_self_info/get_group_info/get_group_list и т.д. используют официальные открытые API; get_user_info использует публичный веб API)
result = await yunhu.Api.get_self_info()              # Информация о боте (включая статус приостановки/заблокированности)
result = await yunhu.Api.get_user_info("7058262")     # Информация о любом пользователе (публичный веб API)
result = await yunhu.Api.get_group_info("635409929")  # Информация о группе (включая права бота)
result = await yunhu.Api.get_group_list()             # Список групп, в которых находится бот
result = await yunhu.Api.get_group_member_list("635409929")  # Список участников группы (требуется разрешение на список участников)
result = await yunhu.Api.get_status()                 # Статус работы
result = await yunhu.Api.get_version()                # Информация о версии

# Файловые операции
result = await yunhu.Api.upload_file(type="path", name="a.png", path="./a.png")
result = await yunhu.Api.get_file("https://chat-file.jwznb.com/xxx")

# Отмена сообщения (требуется дополнительно указать chat_id + chat_type)
await yunhu.Api.delete_message("msg_id", chat_id="123", chat_type="group")

# Многоконтурные аккаунты: указание аккаунта бота
info = await yunhu.Api.Using("bot1").get_self_info()
```

### Поддерживаемые стандартные действия

| Метод | Описание | Источник данных |
|------|------|---------|
| `get_self_info()` | Информация о боте | Официальный открытый API (GET /bot/info; при сбое возвращается публичный веб API) |
| `get_user_info(user_id)` | Информация о пользователе (любой пользователь может запросить) | Публичный веб API (user/homepage) |
| `get_group_info(group_id)` | Информация о группе (данные/права/заблокированность/ограничения сообщений) | Официальный открытый API (GET /group/info) |
| `get_group_list(page=1, size=20)` | Список групп, в которых находится бот | Официальный открытый API (GET /bot/groups) |
| `get_group_member_list(group_id, page=1, size=100)` | Список участников группы (требуется разрешение на список участников) | Официальный открытый API (GET /group/members) |
| `get_group_member_info(group_id, user_id)` | Информация об одном участнике группы (постраничный поиск) | Официальный открытый API (GET /group/members) |
| `upload_file(*, type, name, ...)` | Загрузка файла (image/video/file, лимит 10 МБ для изображений, 20 МБ для видео/файлов); `call_api("upload_file", ...)` перенаправляется | Бот открытый API |
| `get_file(file_id)` | Получение файла (file_id — это URL, автоматически скачивается с Referer и возвращается в base64); `call_api("get_file", ...)` перенаправляется | Прокси-скачивание |
| `delete_message(message_id, *, chat_id, chat_type)` | Отмена сообщения | Бот открытый API (/bot/recall) |
| `get_status()` | Статус работы (локальный ответ) | Локальный адаптер |
| `get_version()` | Информация о версии (локальный ответ) | Локальный адаптер |
| `get_supported_actions()` | Список поддерживаемых действий (локальный ответ, не зависит от аккаунта и сети); `call_api("get_supported_actions")` аналогично | Локальный адаптер |

#### Объявление действий (get_supported_actions)

data — это отсортированный массив названий действий, перечисленных только в реализации адаптера:

`delete_message` / `get_file` / `get_group_info` / `get_group_list` / `get_group_member_info` / `get_group_member_list` / `get_self_info` / `get_status` / `get_supported_actions` / `get_user_info` / `get_version` / `upload_file`

- `delete_message` требует дополнительных `chat_id` + `chat_type` (при отсутствии возвращается 10003); `upload_file` автоматически определяет тип image/video/file
- Не реализованные стандартные действия (см. следующий раздел) возвращаются локально с кодом 10002 до анализа аккаунта и сети, не включаются в объявление
- Платформенные эндпоинты (например, /bot/send) и `yunhu.*` расширенные действия прозрачно передаются в открытый API, не включаются в объявление
- `send_message` отправляется через Send DSL, не включается в объявление действий call_api; `call_api("send_message")` при вызове напрямую возвращает 10002

#### Медиа-сообщения и защита от кражи (4.6.3)

CDN медиа Yunhu (`chat-img.jwznb.com` и др.) включает **защиту от кражи с помощью Referer**: прямой `GET` всегда возвращает `403`, необходимо передавать `Referer: https://im.jwzhd.com/`.

- При получении медиа-сообщения (image/video/file) в событии медиа-сегмент `data.headers.Referer` уже содержит это значение; модули, загружающие самостоятельно, должны передавать этот заголовок
- Или использовать `call_api("get_file", file_id=<url>)`, адаптер прокси-скачивает и возвращает base64 (автоматически обрабатывает защиту от кражи)

```python
seg = event["message"][0]          # {"type": "image", "data": {...}}
img = await bot.call_api("get_file", file_id=seg["data"]["url"])
raw_bytes = base64.b64decode(img["data"]["base64"])
```

> **Важно:** `get_user_info` реализовано через **нестандартный публичный веб API** (chat-web-go.jwzhd.com); `get_self_info` / `get_group_info` уже переключены на официальный открытый API; `get_self_info` при сбое возвращается публичный веб API. Ошибки возвращаются в стандартном формате ответа.

### Не поддерживаемые стандартные действия

Следующие стандартные действия не поддерживаются платформой Yunhu, при вызове возвращается `retcode=10002` (не поддерживаемое действие):
- `get_friend_list` (бот открытый API "список пользователей бота" еще не запущен)
- `set_group_name` / `leave_group`
- Действия системы каналов (Guild): `get_guild_info` / `get_guild_list` / `set_guild_name` / `get_guild_member_info` / `get_guild_member_list` / `leave_guild` / `get_channel_info` / `get_channel_list` / `set_channel_name` / `get_channel_member_info` / `get_channel_member_list` / `leave_channel`
- Основное действие `get_latest_events`
- `send_message` (только `call_api` прямой вызов; отправка через Send DSL)
- `upload_file_fragmented` / `get_file_fragmented` (включая методы этапов prepare/transfer/finish; Yunhu не поддерживает фрагментированную передачу)

### Расширенные платформенные действия

Через `Api.call("yunhu.xxx", **params)` вызываются расширенные действия Yunhu (параметры в стиле OB12, адаптер автоматически переводит в поля Yunhu):

| Расширенное действие | Описание | Соответствующий Send метод |
|---------|------|---------------|
| `yunhu.recall` | Отмена сообщения (msg_id, chat_id, chat_type) | `Send.To(...).Recall(msg_id)` |
| `yunhu.kick` | Удаление участника группы (group_id, user_id) | `Send.To("group", g).Kick(uid)` |
| `yunhu.ban` | Запрет (group_id, user_id, duration) | `Send.To("group", g).Ban(uid, duration)` |
| `yunhu.unban` | Отмена запрета (group_id, user_id) | `Send.To("group", g).Ban(uid, duration=0)` |
| `yunhu.tag.create/edit/delete/list` | CRUD-операции с тегами группы (group_id, ...) | `Send.To("group", g).CreateTag(...)` и т.д. |
| `yunhu.tag.relate` / `yunhu.tag.relate_cancel` | Добавление/удаление тега у пользователя | `Send.To("group", g).AddUserTag(...)` и т.д. |
| `yunhu.set_member_title` / `yunhu.unset_member_title` | **Синоним семантики титула участника** (тег ≈ титул, внутреннее отображение на tag.relate) | — |
| `yunhu.msg_type_limit` | Ограничение типа сообщений в группе (group_id, type) | `Send.To("group", g).SetMsgTypeLimit(...)` |
| `yunhu.get_messages` | Получение истории сообщений (chat_id, chat_type, message_id?, before?, after?) | `Send.To(...).GetMessages(...)` |
| `yunhu.bot_info` | Публичный запрос информации о боте (bot_id) | — |
| `yunhu.user_homepage` | Публичный запрос домашней страницы пользователя (user_id) | — |

```python
# Пример расширенного действия
await yunhu.Api.call("yunhu.kick", group_id="123", user_id="456")
await yunhu.Api.call("yunhu.set_member_title", group_id="123", user_id="456", title="VIP")
result = await yunhu.Api.call("yunhu.get_messages", chat_id="123", chat_type="group", before=10)
```

> **Теги и титулы**: Семантика "тегов" в Yunhu эквивалентна OneBot12 титулу участника `title`. `yunhu.set_member_title` является оригинальным синонимом `yunhu.tag.relate`, оба внутренне отображаются на один эндпоинт. В событиях сообщений роль отправителя `senderUserLevel` отображается в стандартное поле `role` (`owner/admin/member`).

## Возвращаемые значения методов отправки

Все методы отправки возвращают объект задачи, который можно await-ить для получения результата отправки. Возвращаемый результат соответствует стандартизированному формату возврата адаптера ErisPulse:

```python
{
    "status": "ok",           // Статус выполнения
    "retcode": 0,             // Код возврата
    "data": {...},            // Данные ответа (self_info содержит bot_id, см. раздел «Структура ответа»)
    "message_id": "123456",   // ID сообщения
    "message": "",            // Сообщение об ошибке
    "yunhu_raw": {...}        // Исходные данные ответа
}
```

> **Изменение 4.6.2:** Оригинальное нестандартное поле `self` на верхнем уровне было перемещено в `data.self_info`. Для получения bot_id используйте `result["data"]["self_info"]["user_id"]`.

## Уникальные типы событий

Необходимо использовать platform=="yunhu" для проверки и использования функций платформы.

### Основные различия

1. Уникальные типы событий:
    - Формы (например, команды формы): yunhu_form
    - Эмодзи/стикеры: yunhu_expression
    - Сообщения статьи: yunhu_post (post_id/post_title/post_content/post_content_type)
    - Сообщения видеозвонка: yunhu_live (live_video/live_audio)
    - Клик по кнопке: yunhu_button_click
    - Клик по кнопке A2UI: yunhu_a2ui_button
    - Настройки бота: yunhu_bot_setting
    - Быстрое меню: yunhu_shortcut_menu
    - Не распознанные события: notice + `detail_type="yunhu.unrecognized_event"` (оригинальный тип в yunhu_raw_type)
    - Не распознанные типы сообщений: yunhu_content (оригинальный content сохранен)
2. Расширение стандартных полей (4.3.0+):
    - В событиях сообщений добавлено стандартное поле `role` (отображается с `senderUserLevel` в `owner`/`admin`/`member`)
    - Добавлено поле `user_avatar` (URL аватара отправителя)
3. Расширенные поля:
    - Все уникальные поля имеют префикс yunhu_
    - Сохраняются исходные данные в поле yunhu_raw
    - В личных сообщениях self.user_id обозначает ID бота

### Примеры специальных полей

```python
# Команда формы
{
  "type": "message",
  "detail_type": "private",
  "yunhu_command": {
    "name": "имя команды формы",
    "id": "идентификатор команды",
    "form": {
      "идентификатор_поля1": {
        "id": "идентификатор_поля1",
        "type": "input/textarea/select/radio/checkbox/switch",
        "label": "метка поля",
        "value": "значение поля"
      }
    }
  }
}

# Событие кнопки
{
  "type": "notice",
  "detail_type": "yunhu_button_click",
  "user_id": "идентификатор пользователя",
  "user_nickname": "никнейм пользователя",
  "message_id": "идентификатор сообщения",
  "yunhu_button": {
    "id": "идентификатор кнопки (пусто, если платформа не предоставляет)",
    "value": "значение кнопки",
    "msg_id": "идентификатор сообщения",
    "recv_id": "идентификатор получателя",
    "recv_type": "тип получателя"
  }
}

# Событие кнопки A2UI
{
  "type": "notice",
  "detail_type": "yunhu_a2ui_button",
  "user_id": "идентификатор пользователя",
  "user_nickname": "никнейм пользователя",
  "message_id": "идентификатор сообщения",
  "yunhu_a2ui": {
    "recv_id": "идентификатор получателя",
    "recv_type": "тип получателя",
    "action_name": "имя действия",
    "source_component_id": "идентификатор исходного компонента",
    "form_context": {},
    "interaction_json": "строка JSON данных взаимодействия"
  }
}

### Пример обработки события кнопки

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    """Обработка уведомления Yunhu

    Используйте универсальный декоратор on_notice() для обработки всех уведомлений,
    затем различайте типы уведомлений по detail_type
    event.reply() автоматически ответит через платформу Yunhu
    """

# Проверка, является ли событие кликом кнопки
    if event.get("detail_type") == "yunhu_button_click":
        user_id = event.get_user_id()
        user_nickname = event.get_user_nickname()
        button_value = event.get("yunhu_button", {}).get("value", "")

        print(f"Пользователь {user_nickname}({user_id}) нажал кнопку: {button_value}")

# Используйте event.reply() для автоматической отправки ответа (платформа автоматически выберет правильный способ отправки)
        if button_value == "confirm":
            await event.reply("Вы нажали кнопку подтверждения!")
        elif button_value == "cancel":
            await event.reply("Операция отменена")
        else:
            await event.reply(f"Получен ваш выбор: {button_value}")

# Обработка события быстрого меню
    elif event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get("yunhu_menu", {}).get("id", "")
        await event.reply(f"Активировано быстрое меню: {menu_id}")

# Обработка изменения настроек бота
    elif event.get("detail_type") == "yunhu_bot_setting":
        settings = event.get("yunhu_setting", {})
        await event.reply(f"Настройки обновлены: {settings}")

# Обработка события кнопки A2UI
    elif event.get("detail_type") == "yunhu_a2ui_button":
        a2ui = event.get("yunhu_a2ui", {})
        action_name = a2ui.get("action_name", "")
        form_context = a2ui.get("form_context", {})
        await event.reply(f"Действие A2UI: {action_name}, данные формы: {form_context}")
```

### Использование цепочечного вызова для отправки сообщения с кнопками

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

buttons = [
    [
        {"text": "Подтвердить", "actionType": 3, "value": "confirm"},
        {"text": "Отменить", "actionType": 3, "value": "cancel"},
        {"text": "Подробнее", "actionType": 1, "url": "http://example.com/detail"}
    ]
]

# Отправка сообщения с кнопками в группу
await yunhu.Send.To("group", "123456").Buttons(buttons).Text("Пожалуйста, подтвердите следующую операцию")

# Отправка сообщения с кнопками в личную переписку
await yunhu.Send.To("user", "789").Buttons(buttons).Text("Пожалуйста, выберите ваши предпочтения")
```

### Отправка A2UI сообщения

```python
from ErisPulse import sdk

yunhu = sdk.adapter.get("yunhu")

# Отправка A2UI сообщения
await yunhu.Send.To("user", user_id).A2UI("Содержимое карточки A2UI")
```

# Настройки бота
{
  "type": "notice",
  "detail_type": "yunhu_bot_setting",
  "group_id": "идентификатор группы (может быть пустым)",
  "user_nickname": "никнейм пользователя",
  "yunhu_setting": {
    "идентификатор_параметра": {
      "id": "идентификатор параметра",
      "type": "input/radio/checkbox/select/switch",
      "value": "значение параметра"
    }
  }
}

# Быстрое меню
{
  "type": "notice",
  "detail_type": "yunhu_shortcut_menu",
  "user_id": "идентификатор пользователя",
  "user_nickname": "никнейм пользователя",
  "group_id": "идентификатор группы (если это чат в группе)",
  "yunhu_menu": {
    "id": "идентификатор меню",
    "type": "тип меню (целое число)",
    "action": "действие меню (целое число)"
  }
}
```

## Расширения методов Event Mixin

Адаптер зарегистрировал следующие методы, специфичные для платформы, доступные только при `platform == "yunhu"`:

| Метод | Тип возвращаемого значения | Описание |
|------|----------|------|
| `get_raw_event()` | `dict` | Получить исходные данные события Yunhu (в `yunhu_raw`) |
| `get_sender_level()` | `str` | Уровень отправителя Yunhu (owner/administrator/member/unknown) |
| `get_sender_role()` | `str` | Роль отправителя в стандарте OneBot12 (owner/admin/member) |
| `get_sender_title()` | `str` | Титул отправителя (доступ к полю title, зарезервирован) |
| `get_sender_avatar()` | `str` | URL аватара отправителя |
| `get_command()` | `dict` | Данные команды (только для событий команды, `yunhu_command`) |
| `get_button_value()` | `str` | Значение `value` кнопки в событии клика кнопки (`yunhu_button.value`) |
| `get_a2ui_action()` | `str` | actionName кнопки A2UI |
| `get_a2ui_form_context()` | `dict` | Контекст формы кнопки A2UI |
| `get_menu_id()` | `str` | Идентификатор события быстрого меню (`yunhu_menu.id`) |
| `get_setting()` | `dict` | Данные настроек в событии изменения настроек бота (`yunhu_setting`) |
| `is_command_message()` | `bool` | Является ли сообщение командой |
| `is_button_click()` | `bool` | Является ли событием клика кнопки |
| `is_a2ui_button()` | `bool` | Является ли событием кнопки A2UI |

```python
from ErisPulse.Core.Event import notice

@notice.on_notice()
async def handle_yunhu_notice(event):
    if event.get("platform") != "yunhu":
        return

    if event.is_button_click():
        value = event.get_button_value()
        await event.reply(f"Вы нажали кнопку: {value}")

    if event.get("detail_type") == "yunhu_shortcut_menu":
        menu_id = event.get_menu_id()
```

## Объяснение расширенных полей

- Все специфические поля имеют префикс `yunhu_`, чтобы избежать конфликта с стандартными полями
- Оригинальные данные сохраняются в поле `yunhu_raw`, что позволяет получить полные исходные данные платформы Yunhu
- `self.user_id` обозначает ID бота (получается из bot_id в конфигурации)
- Команды формы предоставляются в виде структурированных данных через `yunhu_command`
- События клика кнопки предоставляются через `yunhu_button`
- События кнопки A2UI предоставляются через `yunhu_a2ui`
- Изменения настроек бота предоставляются через `yunhu_setting`
- Операции быстрого меню предоставляются через `yunhu_menu`
- Сообщения эмодзи/стикеров предоставляются через сегмент сообщения `yunhu_expression` (sticker_id, ID пакета стикеров, размер изображения и т.д.)

### Сегмент сообщения эмодзи/стикера (yunhu_expression)

Когда пользователь отправляет эмодзи или стикер, тип сегмента сообщения — `yunhu_expression`:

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

| Поле | Тип | Описание |
|------|------|------|
| `sticker_id` | string | Уникальный идентификатор стикера |
| `sticker_pack_id` | string | ID пакета стикеров |
| `expression_id` | string | ID эмодзи |
| `image_name` | string | Путь к файлу изображения стикера |
| `width` | int | Ширина изображения (опционально) |
| `height` | int | Высота изображения (опционально) |

Пример использования:
```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event.get_platform() == "yunhu":
        for segment in event.get("message", []):
            if segment.get("type") == "yunhu_expression":
                data = segment["data"]
                print(f"Получен стикер: sticker_id={data['sticker_id']}, ID пакета={data['sticker_pack_id']}")
```

---

## Конфигурация нескольких ботов

### Описание конфигурации

Адаптер Yunhu поддерживает одновременную конфигурацию и работу нескольких аккаунтов ботов Yunhu.

```toml
# config.toml
[Yunhu_Adapter.accounts.bot1]
token = "your_bot1_token"  # API токен бота (обязательно)
mode = "ws"  # Режим приема (необязательно, по умолчанию "ws", возможные значения: "ws", "webhook")
webhook_path = "/webhook/bot1"  # Путь для вебхука (необязательно, по умолчанию "/webhook")
enabled = true  # Включить ли аккаунт (необязательно, по умолчанию true)

[Yunhu_Adapter.accounts.bot2]
token = "your_bot2_token"  # Токен второго бота
webhook_path = "/webhook/bot2"  # Отдельный путь для вебхука
enabled = true
```

**Описание конфигурационных параметров:**
- `token`: API токен, предоставленный платформой Yunhu (обязательно)
- `mode`: Режим приема (необязательно, по умолчанию "ws", возможные значения "ws", "webhook")
- `webhook_path`: HTTP путь для приема событий Yunhu (необязательно, по умолчанию "/webhook", используется только в режиме webhook)
- `enabled`: Включить ли этот аккаунт (необязательно, по умолчанию true)

**Важные замечания:**
1. ID бота на платформе Yunhu определяется автоматически во время запуска, не нужно указывать его в конфигурации
2. При использовании режима webhook каждый бот должен иметь отдельный `webhook_path`, чтобы получать свои собственные события вебхука
3. При настройке вебхука на платформе Yunhu, для каждого бота нужно указать соответствующий URL, например:
   - Bot1: `https://your-domain.com/webhook/bot1`
   - Bot2: `https://your-domain.com/webhook/bot2`

### Использование Send DSL для указания бота

Метод `Using()` можно использовать для указания, какой бот должен отправить сообщение. Этот метод поддерживает два типа параметров:
- **Имя аккаунта**: имя бота в конфигурации (например, `bot1`, `bot2`)
- **bot_id**: значение `bot_id` в конфигурации

```python
from ErisPulse.Core import adapter
yunhu = adapter.get("yunhu")

# Использование имени аккаунта для отправки сообщения
await yunhu.Send.Using("bot1").To("user", "user123").Text("Hello from bot1!")

# Использование bot_id для отправки сообщения (система автоматически найдет соответствующий аккаунт)
await yunhu.Send.Using("30535459").To("group", "group456").Text("Hello from bot!")

# Если не указать, будет использован первый включенный бот
await yunhu.Send.To("user", "user123").Text("Hello from default bot!")
```

> **Совет:** При использовании `bot_id` система автоматически найдет соответствующий аккаунт в конфигурации. Это особенно полезно при обработке событий, где можно использовать `event["self"]["user_id"]` для ответа на сообщение от того же бота.

### ID бота в событиях

Полученные события автоматически содержат информацию о `bot_id` (с 4.6.2 также вводится внутреннее имя аккаунта `self.account_id`):

```python
from ErisPulse.Core.Event import message

@message.on_message()
async def handle_message(event):
    if event["platform"] == "yunhu":
        # Получить ID бота, который вызвал событие
        bot_id = event["self"]["user_id"]
        account_id = event["self"].get("account_id", "")  # Внутреннее имя аккаунта (например, bot1)
        print(f"Сообщение от бота: {bot_id} (аккаунт: {account_id})")

        # С 4.6.2 event.reply() автоматически маршрутизируется к аккаунту, который обработал событие, можно просто ответить
        await event.reply("Ответное сообщение")

        # Можно также явно указать аккаунт для отправки
        yunhu = adapter.get("yunhu")
        await yunhu.Send.Using(bot_id).To(
            event["detail_type"],
            event["user_id"] if event["detail_type"] == "private" else event["group_id"]
        ).Text("Ответное сообщение")
```

> **Совет:** `call_api` поддерживает двойные совместимые поля аккаунта: `account_id` (стандартное имя) и `_account_id` (старое имя), фреймворк ApiDSL `Using()` и `send_context` (резервный аккаунт) автоматически адаптируются.

### Логи

Адаптер автоматически включает информацию о `bot_id` в логи, что упрощает отладку и отслеживание:

```
[INFO] [yunhu] [bot:30535459] Получено личное сообщение от пользователя user123
[INFO] [yunhu] [bot:12345678] Сообщение отправлено успешно, message_id: abc123
```

### Интерфейс управления

```python
# Получить все аккаунты
bots = yunhu.bots

# Проверить, включен ли аккаунт
bot_status = {
    bot_name: bot_config.enabled
    for bot_name, bot_config in yunhu.bots.items()
}

# Динамически включить/отключить аккаунт (требуется перезапуск адаптера)
yunhu.bots["bot1"].enabled = False
```

### Совместимость со старой конфигурацией

Старые настройки `[Yunhu_Adapter.bots.*]` (с полем `bot_id`) автоматически переносятся в формат `accounts` (поле `bot_id` теперь автоматически определяется во время запуска, значение в конфигурации игнорируется); рекомендуется как можно скорее перейти на новый формат.