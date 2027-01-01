# Руководство по реализации конвертера событий

> [!TIP]
> **Когда это нужно читать**: обязательно при разработке адаптера (конвертер событий). Если не нужно, пропустите — это не повлияет на использование других функций.

После получения адаптером оригинального события платформы, конвертер событий (Converter) преобразует его в единый формат OneBot12 от ErisPulse — именно этот класс определяет, как события платформы попадают в фреймворк.

## Задачи Converter

```
Оригинальное событие платформы ──→ Converter.convert() ──→ Событие в стандарте OneBot12
```

Converter отвечает только за **прямое преобразование** (направление получения), то есть за преобразование данных оригинального события платформы в стандартный формат OneBot12. Обратное преобразование (направление отправки) обрабатывается методом `Send.Raw_ob12()`.

### Основные принципы

1. **Без потерь**: исходные данные должны быть полностью сохранены в поле `{platform}_raw`
2. **Совместимость с стандартом**: преобразованные события должны соответствовать формату OneBot12
3. **Платформенные расширения**: платформенные специфические данные должны храниться в полях с префиксом `{platform}_`

## Базовый класс BaseConverter (рекомендуется)

Начиная с версии 2.7.0, фреймворк предоставляет базовый класс `BaseConverter` (`ErisPulse.Core.Bases`), который封装ует общее построение полей OneBot12 и вспомогательные методы для сообщений, позволяя конвертеру сосредоточиться на отображении типов:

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

`build_base_event()` заполняет следующие общие поля:

| Поле | Источник |
|------|----------|
| `id` | `raw_event["event_id"]`, в случае отсутствия генерируется UUID |
| `time` | `raw_event["timestamp"]`, в случае отсутствия — текущее время |
| `platform` | `platform`, переданный при создании |
| `self` | `{"platform": ..., "user_id": raw_event["bot_id"]}` |
| `{platform}_raw` | Оригинальное событие (соответствует принципу "без потерь") |
| `{platform}_raw_type` | Тип оригинального события |

Часто используемые вспомогательные методы сообщений (все статические, можно переиспользовать):

```python
converter.text("hi")          # {"type": "text", "data": {"text": "hi"}}
converter.at("123456")        # {"type": "mention", "data": {"user_id": "123456"}}
converter.image("file.png")   # {"type": "image", "data": {"file": "file.png"}}
```

> При ручной реализации конструктор общих полей `build_base_event` — это обязательный шаблонный код, использование `BaseConverter` позволяет избежать его повторного написания и гарантировать "без потерь" (оригинальное событие всегда попадает в `{platform}_raw`).

## Метод convert()

### Подпись метода

```python
def convert(self, raw_event: dict) -> dict:
    """
    Преобразует оригинальное событие платформы в формат OneBot12

    :param raw_event: Данные оригинального события платформы
    :return: Словарь события в формате OneBot12
    """
    pass
```

### Структура возвращаемого значения

Преобразованный словарь события должен содержать следующие стандартные поля:

```python
{
    "id": "Уникальный идентификатор события",
    "time": 1234567890,           # Unix-время (в секундах)
    "type": "message",             # Тип события
    "detail_type": "private",      # Подтип события
    "platform": "myplatform",      # Название платформы
    "self": {
        "platform": "myplatform",
        "user_id": "bot_user_id"
    },

    # Поля сообщений
    "user_id": "sender_id",
    "message": [...],              # Список сообщений в формате OneBot12
    "alt_message": "Чистый текст",

    # Должны сохраняться исходные данные
    "myplatform_raw": { ... },     # Оригинальные данные события платформы
    "myplatform_raw_type": "Название типа оригинального события",
}
```

## Обязательное сопоставление полей

### Общие поля (для всех типов событий)

| Поле OB12 | Тип | Описание |
|-----------|------|----------|
| `id` | str | Уникальный идентификатор события |
| `time` | int | Unix-время (в секундах) |
| `type` | str | Тип события: `message` / `notice` / `request` / `meta` |
| `detail_type` | str | Подтип события: `private` / `group` / `friend` и т.д. |
| `platform` | str | Название платформы, совпадает с именем адаптера |
| `self` | dict | Информация о боте: `{"platform": "...", "user_id": "..."}` |

### Дополнительные поля для событий сообщений

| Поле OB12 | Тип | Описание |
|-----------|------|----------|
| `user_id` | str | ID отправителя |
| `message` | list[dict] | Список сообщений в формате OneBot12 |
| `alt_message` | str | Резервный чистый текст |

### Дополнительные поля для уведомлений

| Поле OB12 | Тип | Описание |
|-----------|------|----------|
| `user_id` | str | ID связанного пользователя |
| `operator_id` | str | ID оператора (например, при изменении участников группы) |

## Контракт событий для определения принадлежности упоминания

Функции фреймворка для определения принадлежности команды (`must_at_bot` / `ignore_other_mentions`), привилегий упоминания (`@`), и фильтрации эхо-сообщений зависят от двух результатов преобразования:

1. **Упоминание (`mention`)**: платформенное упоминание преобразуется в `{"type": "mention", "data": {"user_id": "..."}}`, если `user_id` отсутствует, фреймворк не видит упоминания (`@всех` и другие широковещательные формы не генерируют `user_id`, и они не учитываются как упоминания)
2. **Поле `self`**: `{"platform": ..., "user_id": "ID бота"}`, для адаптеров с несколькими аккаунтами также должно быть `account_id` (имя аккаунта) — фреймворк использует это для определения "является ли упомянутый аккаунт моим аккаунтом"

При отсутствии результатов преобразования поведение фреймворка (также направление для диагностики проблем "команда не сработала / упоминание не сработало"):

| Отсутствующий результат | Поведение |
|---|---|
| Упоминание не генерируется | Фреймворк не видит упоминаний: `must_at_bot` никогда не выполняется (все команды в группе отклоняются); `ignore_other_mentions` не блокирует сообщения (команды с упоминанием других аккаунтов срабатывают) |
| Поле `self` не генерируется | Неизвестна информация о боте: `must_at_bot` всегда считает, что упоминание не было сделано (команды в группе отклоняются); `ignore_other_mentions` не работает (остается разрешение, не выполняется проверка на упоминание других аккаунтов); фильтрация эхо-сообщений сводится к сравнению `user_id` |

При наследовании от базового класса `AccountAdapter` поле `self` автоматически заполняется базовым классом (см. [Основные концепции адаптера](core-concepts.md)), конвертеру нужно только генерировать упоминание.

## Преобразование сообщений

OneBot12 стандарт определяет следующие типы сообщений:

```python
# Текст
{"type": "text", "data": {"text": "Hello"}}

# Изображение
{"type": "image", "data": {"file": "https://example.com/img.jpg"}}

# Аудио
{"type": "audio", "data": {"file": "https://example.com/audio.mp3"}}

# Видео
{"type": "video", "data": {"file": "https://example.com/video.mp4"}}

# Файл
{"type": "file", "data": {"file": "https://example.com/doc.pdf"}}

# Упоминание
{"type": "mention", "data": {"user_id": "123"}}

# @всех
{"type": "mention_all", "data": {}}

# Ответ
{"type": "reply", "data": {"message_id": "msg_123"}}
```

Если платформа не поддерживает определённый тип сообщения, можно опустить этот элемент или преобразовать его в наиболее близкий стандартный тип.

## Соглашение по рендерингу alt_message

`alt_message` — это резервный чистый текст для сообщений, используемый для архивации логов, `extract_text` и распределения команд. При генерации `alt_message` адаптеры должны следовать следующим соглашениям (особенно упоминания):

- **Упоминание (`mention`)**: сначала отображается `@никнейм`; если платформа не предоставляет никнейм, используется `@{user_id}`; если `user_id` равен `all` (упоминание всех), отображается `@всех`
- **Если отсутствуют и никнейм, и `user_id`**: этот элемент опускается, не выводится пустой `"@"` — например, `"@ помощь"` загрязнит текстовое сопоставление и интерпретацию команд
- Обратите внимание на ловушку `data.get("user_name", fallback)`: если при создании элемента сообщения `user_name` по умолчанию содержит пустую строку, ключ будет существовать, и `fallback` никогда не сработает; следует использовать `data.get("user_name") or data.get("user_id")`
- Стиль рендеринга остальных элементов сообщений (например, `[изображение]`, `[аудио]`) и способ соединения между элементами (`""` или `" "`) сохраняется в соответствии с существующим стилем адаптера, без принудительного унифицирования

```python
# Пример рендеринга элемента упоминания
data = seg.get("data") or {}
user_id = str(data.get("user_id") or "").strip()
user_name = str(data.get("user_name") or "").strip()
if user_id == "all":
    parts.append("@всех")
elif user_name:
    parts.append(f"@{user_name}")
elif user_id:
    parts.append(f"@{user_id}")
```

## Платформенные расширенные поля

Платформенные специфические данные следует хранить с префиксом `{platform}_`, чтобы избежать конфликта с стандартными полями:

```python
{
    // Стандартные поля
    "type": "message",
    "detail_type": "group",
    // ...

    // Расширенные поля платформы
    "myplatform_raw": { ... },          // Оригинальные данные события (обязательно)
    "myplatform_raw_type": "chat",      // Тип оригинального события (обязательно)

    // Другие платформенные поля
    "myplatform_group_name": "Название группы",
    "myplatform_sender_role": "admin",
}
```

> **Важно**: поле `{platform}_raw` обязательно, система событий ErisPulse и модули могут зависеть от него для доступа к платформенным исходным данным.

## Полный пример

Вот полная реализация класса Converter:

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

## Пример преобразования мультимедийных сообщений

В реальных платформах сообщения часто содержат изображения, упоминания, ответы и другие мультимедийные элементы. Ниже приведён пример `_convert_message_segments` для обработки различных типов сообщений:

```python
def _convert_message_segments(self, raw_content: list) -> list:
    """Преобразует список элементов сообщения платформы в стандартный список OneBot12"""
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
                "data": {"text": f"[Неподдерживаемый тип сообщения: {item_type}]"}
            })

    return segments
```

## Распространённые ошибки

### 1. Отсутствие поля `{platform}_raw`

Это самая распространённая ошибка. Отсутствие поля с исходными данными приведёт к тому, что модули не смогут получить специфические данные платформы.

```python
base_event["myplatform_raw"] = raw_event        # Обязательно!
base_event["myplatform_raw_type"] = event_type   # Обязательно!
```

### 2. Неправильный формат временной метки

OneBot12 требует, чтобы поле `time` было Unix-временем в секундах (целое число). Если платформа возвращает миллисекунды или строку в формате ISO, нужно преобразовать:

```python
import time

# Миллисекунды → секунды
"time": raw_event.get("timestamp", 0) // 1000

# ISO-строка → секунды
"time": int(time.mktime(time.strptime(raw_event["created_at"], "%Y-%m-%dT%H:%M:%S")))
```

### 3. Отсутствие поля `self`

Поле `self` содержит информацию о боте, `user_id` — это ID аккаунта бота. В сценариях с несколькими ботами это поле критически важно:

```python
"self": {
    "platform": self.platform,
    "user_id": raw_event.get("bot_id", ""),   # ID самого бота
}
```

### 4. Использование некорректных значений `detail_type`

`detail_type` должен использовать стандартные значения OneBot12, такие как `private`, `group`, `friend_increase`, `group_member_increase` и т.д. Не используйте платформенные названия.

### 5. Согласованность преобразований

Убедитесь, что типы сообщений, созданные конвертером, соответствуют методам отправки в Send. Например, если конвертер преобразует изображение платформы в `{"type": "image", ...}`, то метод `Image()` в Send должен уметь отправлять изображение.

## Лучшие практики

1. **Всегда сохраняйте исходные данные**: поле `{platform}_raw` не должно опускаться
2. **Используйте стандартные типы сообщений**: по возможности преобразуйте сообщения платформы в стандартные типы OneBot12
3. **Разумно устанавливайте `detail_type`**: используйте стандартные типы (`private`/`group`/`channel` и т.д.), не придумывайте свои
4. **Обрабатывайте граничные случаи**: оригинальное событие может не содержать некоторых полей, используйте `.get()` и разумные значения по умолчанию
5. **Учитывайте производительность**: метод `convert()` вызывается для каждого события, избегайте длительных операций внутри него

## Связанные документы

### Продолжение пути разработки адаптера

- [Основные концепции адаптера](core-concepts.md) - Общая архитектура адаптера
- [SendDSL подробно](send-dsl.md) - Обратное преобразование (направление отправки)

### Следование официальным спецификациям

- [Стандарт преобразования событий](../../standards/event-conversion.md) - Официальный стандарт преобразования событий
- [Система типов сессий](../../standards/session-types.md) - Правила отображения типов сессий