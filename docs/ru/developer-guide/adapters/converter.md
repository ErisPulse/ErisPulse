# Руководство по реализации конвертера событий

> [!TIP]
> **Когда нужно читать это**：Обязательно при разработке адаптера (конвертер событий). Если не нужно, пропустите, это не повлияет на использование других функций.

После получения платформой собственных событий, конвертер (Converter) преобразует их в унифицированный формат OneBot12, используемый ErisPulse. Именно этот класс определяет, как события платформы поступают в фреймворк.

## Ответственность Converter

```
Платформенные события ──→ Converter.convert() ──→ События OneBot12
```

Converter отвечает только за **прямое преобразование** (направление получения), то есть за преобразование данных событий платформы в стандартный формат OneBot12. Обратное преобразование (направление отправки) обрабатывается методом `Send.Raw_ob12()`.

### Основные принципы

1. **Без потерь**: исходные данные должны быть полностью сохранены в поле `{platform}_raw`
2. **Совместимость со стандартом**: преобразованные события должны соответствовать стандарту OneBot12
3. **Платформенные расширения**: специфические данные платформы хранятся в полях с префиксом `{platform}_`

## Базовый класс BaseConverter (рекомендуется)

Начиная с версии 2.7.0, фреймворк предоставляет базовый класс `BaseConverter` (`ErisPulse.Core.Bases`), который封装ует общие поля событий OneBot12 и вспомогательные методы для сообщений, позволяя конвертеру сосредоточиться на сопоставлении типов:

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
|------|------|
| `id` | `raw_event["event_id"]`, по умолчанию генерируется UUID |
| `time` | `raw_event["timestamp"]`, по умолчанию текущее время |
| `platform` | переданный в конструкторе `platform` |
| `self` | `{"platform": ..., "user_id": raw_event["bot_id"]}` |
| `{platform}_raw` | исходное событие (соответствует принципу "без потерь") |
| `{platform}_raw_type` | тип исходного события |

Часто используемые вспомогательные методы для сообщений (все статические, можно использовать напрямую):

```python
converter.text("hi")          # {"type": "text", "data": {"text": "hi"}}
converter.at("123456")        # {"type": "at", "data": {"user_id": "123456"}}
converter.image("file.png")   # {"type": "image", "data": {"file": "file.png"}}
```

> При ручной реализации конструктор общих полей `build_base_event` является обязательным шаблонным кодом, использование `BaseConverter` позволяет избежать этой части и автоматически обеспечивает "без потерь" (исходное событие всегда сохраняется в `{platform}_raw`).

## Метод convert()

### Подпись метода

```python
def convert(self, raw_event: dict) -> dict:
    """
    Преобразует платформенные события в формат OneBot12

    :param raw_event: данные платформенных событий
    :return: словарь события в формате OneBot12
    """
    pass
```

### Структура возвращаемого значения

Словарь преобразованного события должен содержать следующие стандартные поля:

```python
{
    "id": "Уникальный идентификатор события",
    "time": 1234567890,           # Unix timestamp (секунды)
    "type": "message",             # Тип события
    "detail_type": "private",      # Подтип
    "platform": "myplatform",      # Название платформы
    "self": {
        "platform": "myplatform",
        "user_id": "bot_user_id"
    },

    # Поля для сообщений
    "user_id": "sender_id",
    "message": [...],              # Список сегментов сообщений OneBot12
    "alt_message": "Простой текст",

    # Обязательно сохранить исходные данные
    "myplatform_raw": { ... },     # Полные данные исходного события
    "myplatform_raw_type": "Название типа исходного события",
}
```

## Обязательные поля сопоставления

### Общие поля (все типы событий)

| OB12 Поле | Тип | Описание |
|-----------|------|------|
| `id` | str | Уникальный идентификатор события |
| `time` | int | Unix timestamp (секунды) |
| `type` | str | Тип события: `message` / `notice` / `request` / `meta` |
| `detail_type` | str | Подтип: `private` / `group` / `friend` и т.д. |
| `platform` | str | Название платформы, совпадает с именем зарегистрированного адаптера |
| `self` | dict | Информация о боте: `{"platform": "...", "user_id": "..."}` |

### Дополнительные поля для сообщений

| OB12 Поле | Тип | Описание |
|-----------|------|------|
| `user_id` | str | ID отправителя |
| `message` | list[dict] | Список сегментов сообщений OneBot12 |
| `alt_message` | str | Резервный текст |

### Дополнительные поля для уведомлений

| OB12 Поле | Тип | Описание |
|-----------|------|------|
| `user_id` | str | ID связанного пользователя |
| `operator_id` | str | ID оператора (например, при изменении участников группы) |

## Соглашение о событиях для определения принадлежности упоминания

Функции фреймворка, такие как принудительное упоминание бота (`must_at_bot` / `ignore_other_mentions`), приоритет упоминания (`@`) и фильтрация эхо-сообщений зависят от двух результатов преобразования:

1. **Сегмент упоминания**: платформенное событие `@` преобразуется в `{"type": "mention", "data": {"user_id": "..."}}`, если `user_id` отсутствует, фреймворк не видит упоминания (`@всех` и т.п. не генерируют `user_id`, и не учитываются как упоминания)
2. **Поле `self`**: `{"platform": ..., "user_id": "ID бота"}`, в адаптерах с несколькими аккаунтами также должно быть `account_id` (имя аккаунта) — фреймворк использует это для определения, является ли упомянутый аккаунт собственным

При отсутствии результатов преобразования поведение фреймворка (также направление для диагностики проблем с отсутствием срабатывания команд / блокировкой упоминаний):

| Отсутствующий результат | Поведение |
|---|---|
| Не генерируется сегмент упоминания | Фреймворк не видит упоминаний: `must_at_bot` никогда не выполняется (все команды в группах отклоняются); `ignore_other_mentions` не блокирует сообщения (команды с упоминанием других аккаунтов срабатывают) |
| Не генерируется поле `self` | Неизвестен аккаунт бота: `must_at_bot` всегда считает, что упоминание отсутствует (команды в группах отклоняются); `ignore_other_mentions` не работает (остаётся разрешающим, не блокирует упоминание других); фильтрация эхо-сообщений сводится к сравнению `user_id` |

При наследовании от базового класса `AccountAdapter` поле `self` автоматически заполняется базовым классом (см. [Основные понятия адаптера](core-concepts.md)), конвертер должен только генерировать сегмент упоминания.

## Преобразование сегментов сообщений

OneBot12 стандартизирует следующие типы сегментов сообщений:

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

Если платформа не поддерживает определённый тип сегмента, его можно опустить или преобразовать в наиболее близкий стандартный тип.

## Соглашение о рендеринге alt_message

`alt_message` — это резервный текст сообщения, используемый для архивации логов, текстового анализа `extract_text` и резервного распределения команд. При генерации `alt_message` адаптеры должны следовать следующим соглашениям (особенно для сегментов упоминания):

- **Сегмент упоминания** должен рендериться как `@имя` (никнейм); если платформа не предоставляет никнейм, следует использовать `@{user_id}`; если `user_id` равен `all` (`@всех`), рендерится как `@всех`
- Если отсутствуют и никнейм, и `user_id`, этот сегмент следует опустить, не выводя пустой `"@"` — например, `"@ помощь"` загрязнит текстовый анализ и командное распознавание
- Обратите внимание на ловушку `data.get("user_name", fallback)`: если при создании сегмента `user_name` по умолчанию содержит пустую строку, ключ будет существовать, и `fallback` никогда не сработает; следует использовать конструкцию `data.get("user_name") or data.get("user_id")`
- Стиль рендеринга остальных сегментов (например, `[изображение]`, `[аудио]`) и способ соединения между сегментами (`""` или `" "`) следует сохранять, не навязывая единый стиль

```python
# Пример рендеринга сегмента упоминания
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

Специфические данные платформы следует хранить с префиксом `{platform}_`, чтобы избежать конфликта с стандартными полями:

```python
{
    # Стандартные поля
    "type": "message",
    "detail_type": "group",
    # ...

    # Платформенные расширенные поля
    "myplatform_raw": { ... },          # Исходные данные события (обязательно)
    "myplatform_raw_type": "chat",      # Тип исходного события (обязательно)

    # Другие специфические поля платформы
    "myplatform_group_name": "Название группы",
    "myplatform_sender_role": "админ",
}
```

> **Важно**: Поле `{platform}_raw` обязательно, система событий ErisPulse и модули могут зависеть от него для доступа к исходным данным платформы.

## Полный пример

Ниже представлен полный пример реализации конвертера:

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

## Пример преобразования сообщений с мультимедиа

На практике сообщения платформы обычно содержат изображения, упоминания, ответы и другие мультимедийные элементы. Ниже приведён пример `_convert_message_segments` для обработки различных типов сообщений:

```python
def _convert_message_segments(self, raw_content: list) -> list:
    """Преобразует список сегментов платформенного сообщения в стандартные сегменты OneBot12"""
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

Это самая распространённая ошибка. Отсутствие поля с исходными данными приведёт к невозможности доступа к специфическим данным платформы.

```python
base_event["myplatform_raw"] = raw_event        # Обязательно!
base_event["myplatform_raw_type"] = event_type   # Обязательно!
```

### 2. Неправильный формат временной метки

OneBot12 требует, чтобы поле `time` содержало Unix timestamp в секундах (целое число). Если платформа возвращает миллисекунды или строку в формате ISO, нужно преобразовать:

```python
import time

# Миллисекунды → секунды
"time": raw_event.get("timestamp", 0) // 1000

# Строка ISO → секунды
"time": int(time.mktime(time.strptime(raw_event["created_at"], "%Y-%m-%dT%H:%M:%S")))
```

### 3. Отсутствие поля `self`

Поле `self` содержит информацию о боте, `user_id` — это ID аккаунта бота. В сценариях с несколькими ботами это поле имеет решающее значение:

```python
"self": {
    "platform": self.platform,
    "user_id": raw_event.get("bot_id", ""),   # ID самого бота
}
```

### 4. Использование нестандартных значений `detail_type`

`detail_type` должен использовать стандартные значения OneBot12, такие как `private`, `group`, `friend_increase`, `group_member_increase` и т.д. Не используйте названия, специфичные для платформы.

### 5. Согласованность преобразования

Убедитесь, что типы сегментов сообщений, созданных конвертером, соответствуют методам, поддерживаемым в Send. Например, если конвертер преобразует изображение платформы в `{"type": "image", ...}`, то метод `Image()` в Send должен уметь отправлять изображения.

## Лучшие практики

1. **Всегда сохраняйте исходные данные**: поле `{platform}_raw` не должно опускаться
2. **Используйте стандартные сегменты сообщений**: по возможности преобразуйте сообщения платформы в стандартные сегменты OneBot12
3. **Разумно устанавливайте `detail_type`**: используйте стандартные типы (`private`/`group`/`channel` и т.д.), не придумывайте свои
4. **Обрабатывайте граничные случаи**: исходное событие может содержать недостающие поля, используйте `.get()` и разумные значения по умолчанию
5. **Учитывайте производительность**: метод `convert()` вызывается для каждого события, избегайте выполнения длительных операций в нём

## Связанные документы

### Продолжение пути разработки адаптера

- [Основные понятия адаптера](core-concepts.md) - Общая архитектура адаптера
- [SendDSL подробно](send-dsl.md) - Обратное преобразование (направление отправки)

### Следование официальному стандарту

- [Стандарт преобразования событий](../../standards/event-conversion.md) - Официальный стандарт преобразования событий
- [Система типов сессий](../../standards/session-types.md) - Правила сопоставления типов сессий