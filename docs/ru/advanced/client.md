# Сетевой клиент

> [!TIP]
> **Когда нужно читать эту статью:** При необходимости исходящих HTTP / WebSocket / SSE-запросов. Если не нужно, пропустите, это не повлияет на использование других функций.

ErisPulse предоставляет унифицированный сетевой клиент, объединяющий HTTP-запросы, WebSocket-соединения, потоки событий SSE и управление пулами соединений. Общие интерфейсы клиента (ответы, сообщения, события, заголовки, иерархия исключений) являются собственными абстрактными типами ErisPulse (независимо от бэкенда), модули и адаптеры **должны использовать** этот клиент, а не импортировать сторонние HTTP-библиотеки; текущая внутренняя реализация основана на aiohttp, базовые объекты доступны только через `raw`-эвакуационный люк.

## Обзор

Основные функции сетевого клиента:

- **Единый интерфейс**: методы `get` / `post` / `put` / `delete` / `patch` / `request`
- **WebSocket-клиент**: через `ws_connect` устанавливается клиентское WebSocket-соединение, унифицированный вывод собственных `WSMessage`
- **SSE-клиент**: через `sse` устанавливается `text/event-stream`-длинное соединение, постепенный парсинг в собственные `SseEvent`
- **Автоматическое логирование**: все запросы автоматически записываются в логи и статистику
- **Интеграция жизненного цикла**: каждый запрос запускает событие жизненного цикла `client.request`, WebSocket-соединения запускают событие `client.ws.connect`
- **Поддержка повторных попыток**: можно настроить количество и интервал автоматических повторных попыток
- **Управление тайм-аутами**: отдельные тайм-ауты для подключения и запроса
- **Восстановление пула соединений**: встроенный менеджер пула HTTP-сессий (текущая реализация на основе aiohttp)
- **Иерархия исключений**: исключения底层 HTTP-библиотеки автоматически преобразуются в исключения ErisPulse (`ClientError`-иерархия)

## Быстрый старт

### HTTP-запросы

```python
from ErisPulse.Core import client

# GET-запрос
resp = await client.get("https://httpbin.org/get")
data = await resp.json()
print(resp.status)  # 200

# POST-запрос
resp = await client.post(
    "https://httpbin.org/post",
    json={"key": "value"},
)
data = await resp.json()
```

### WebSocket-соединение

```python
from ErisPulse import client   # Глобальный импорт с версии 2.10+ (глубокие пути ErisPulse.Core.client по-прежнему совместимы)

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### Автоматическая регистрация исходящих соединений в пул (с версии 2.10+)

Соединения, созданные через `ws_connect`, **по умолчанию автоматически регистрируются** в пуле соединений фреймворка (отключить можно с помощью `track=False`):
их можно увидеть через `connections.list(owner=...)`, можно отправлять в них широковещательные сообщения; соединение автоматически удаляется при закрытии / отключении удалённой стороны;
**при деактивации модуля / остановке адаптера фреймворк автоматически закрывает** все исходящие соединения, предотвращая утечки.

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # Уже зарегистрировано: идентификатор соединения и владелец

# Когда контекст owner недоступен (например, в обратном вызове инструментального потока) явно указать владельца, чтобы при деактивации можно было автоматически освободить:
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

Подробнее в разделе [Пул соединений и широковещательная рассылка](connections.md).

## HttpResponse

Все методы запроса возвращают объект `HttpResponse`, общие интерфейсы являются собственными типами ErisPulse:

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP-код состояния (например, 200, 404)
resp.reason       # str | None - описание состояния (например, "OK")
resp.headers      # HttpHeaders - неизменяемое, регистронезависимое сопоставление заголовков ответа
resp.content      # bytes - исходный байтовый массив тела ответа (уже предварительно прочитан и закэширован)
resp.content_type # str | None - Content-Type
resp.charset      # str | None - кодировка символов
resp.url          # str - конечный URL (может измениться из-за перенаправления)
resp.raw          # Низкоуровневый оригинальный объект ответа (эвакуационный люк, нестабильный контракт)

# Стандартные интерфейсы чтения
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # Декодирование JSON
text = await resp.text("gbk")  # Указание кодировки
```

**Стандартные интерфейсы и эвакуационный люк**:

- **Стандартные интерфейсы**: `status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` и `read()` / `text()` / `json()`. При этом `headers` является неизменяемым сопоставлением ErisPulse, регистронезависимым (поддерживает `headers["Content-Type"]`, `in`, `.get()`), `url` — строка, `content` — `bytes`; код бизнес-логики не взаимодействует с типами низкоуровневой библиотеки.
- **Эвакуационный люк**: `raw` сохраняет низкоуровневый оригинальный объект ответа (эвакуационный люк, нестабильный контракт), используется только тогда, когда абстрактный интерфейс не может выразить необходимость; при смене реализации фреймворка структура `raw` может измениться разрушительно. `read()` / `text()` / `json()` и `content` всегда являются рекомендуемыми интерфейсами доступа.

## Методы запроса

### GET

```python
from ErisPulse.Core import client

resp = await client.get(
    "https://api.example.com/users",
    params={"page": "1", "limit": "10"},
    headers={"Authorization": "Bearer token"},
)
```

### POST

```python
from ErisPulse.Core import client

# JSON-тело запроса
resp = await client.post(
    "https://api.example.com/users",
    json={"name": "Alice", "age": 30},
)

# Форма-тело запроса
resp = await client.post(
    "https://api.example.com/login",
    data={"username": "admin", "password": "123"},
)

# Сырые данные
resp = await client.post(
    "https://api.example.com/upload",
    data=b"raw bytes",
    headers={"Content-Type": "application/octet-stream"},
)

# Загрузка файлов (используя параметр files, без импорта низкоуровневой библиотеки)
# Формат: {имя_поля: объект_файла/bytes/(имя_файла, файл)/(имя_файла, файл, тип_контента)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "头像"},            # Необязательно: одновременно передавать обычные поля формы
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# Упрощённая запись: передача объекта файла напрямую
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# Загрузка данных в памяти (без сохранения на диск)
import io

resp = await client.post(
    "https://api.example.com/upload",
    files={"file": ("data.txt", io.BytesIO(b"file content"), "text/plain")},
)
```

### PUT / DELETE / PATCH

```python
from ErisPulse.Core import client

resp = await client.put("https://api.example.com/users/1", json={"name": "Bob"})
resp = await client.delete("https://api.example.com/users/1")
resp = await client.patch("https://api.example.com/users/1", json={"age": 31})
```

### Общий request

```python
from ErisPulse.Core import client

resp = await client.request(
    "OPTIONS",
    "https://api.example.com/resource",
    headers={"Origin": "https://example.com"},
)
```

## Параметры

### Параметры HTTP-запроса

| Параметр | Тип | Описание |
|------|------|------|
| `url` | `str` | URL-адрес запроса |
| `params` | `dict[str, str]` | Параметры запроса (опционально) |
| `headers` | `dict[str, str]` | Дополнительные заголовки запроса (опционально) |
| `data` | `Any` | Тело запроса (форма или сырые данные) (опционально) |
| `json` | `Any` | JSON-тело запроса (опционально) |
| `files` | `dict[str, Any]` | Поля загрузки файлов (опционально, автоматически формируется multipart/form-data) |
| `timeout` | `float` | Тайм-аут запроса (секунды) (опционально, перезаписывает значение по умолчанию) |
| `max_retries` | `int` | Максимальное количество повторных попыток (опционально, перезаписывает значение по умолчанию) |

### Параметры ws_connect

| Параметр | Тип | Описание |
|------|------|------|
| `url` | `str` | URL-адрес сервера WebSocket |
| `headers` | `dict[str, str]` | Дополнительные заголовки запроса (опционально) |
| `heartbeat` | `float` | Интервал в секундах для пинга (опционально) |

## Тайм-ауты и повторные попытки

```python
from ErisPulse.Core import Client

# Создание клиента с пользовательскими тайм-аутами
client = Client(
    timeout=60,           # Общий тайм-аут запроса 60 секунд
    connect_timeout=5,    # Тайм-аут подключения 5 секунд
    max_retries=3,        # Автоматические повторные попытки при сбое 3 раза
    retry_delay=2,        # Интервал повторных попыток 2 секунды
)

# Переопределение тайм-аута для одного запроса
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> Класс клиента с версии 2.8.0 переименован в `Client` (имя свойства `sdk.client` не изменилось); старое имя `HttpClient` сохранено как совместимый псевдоним, старый код не требует изменений.

## Настройка заголовков по умолчанию

```python
client = Client(
    headers={
        "Authorization": "Bearer token",
        "X-App-Id": "my-app",
    },
    user_agent="MyBot/1.0",
)
```

## Статистика запросов

```python
from ErisPulse.Core import client

# Просмотр статистики
stats = client.stats
# {"total_requests": 42, "total_errors": 1, "total_bytes_sent": 0, "total_bytes_received": 0}

# Сброс статистики
client.reset_stats()
```

## Жизненный цикл событий

### События HTTP-запросов

После завершения каждого запроса запускается событие `client.request`, которое можно использовать для мониторинга:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### События WebSocket-соединения

После установления каждого WebSocket-соединения запускается событие `client.ws.connect`:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS соединение: {event_data['url']}")
```

## Контекстный менеджер

```python
# Использование как контекстного менеджера, автоматическое закрытие сессии
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket-клиент

Через `client.ws_connect()` устанавливается WebSocket-клиентское соединение, возвращается объект `ClientWebSocket`. Клиент и сервер WebSocket разделяют один и тот же базовый класс `WebSocketConnectionBase`, интерфейсы send/receive/iter полностью совпадают; публичные интерфейсы клиента являются собственными типами ErisPulse (`WSMessage` / `HttpHeaders` / `str` / `WSMessage.type` семантика), низкоуровневые объекты доступны только через `raw`-эвакуационный люк.

### Основное использование

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### Получение сообщений

#### Высокоуровневые методы (рекомендуется)

Автоматически фильтрует типы сообщений, при разрыве соединения выбрасывает `WebSocketDisconnect` (входит в семейство исключений `ClientError`):

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# Одно сообщение
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# Итерация сообщений (автоматически останавливается при разрыве)
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### Низкоуровневые методы

Использование `receive()` и `iter_messages()` для обработки необработанных типов сообщений, можно различать `text` / `bytes` / `close` / `error`:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# Одно сообщение
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BYTES / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# Итерация сообщений (автоматически останавливается при CLOSE/ERROR)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"Текст: {msg.data}")
    elif msg.type == WSMessage.BYTES:
        print(f"Двоичные: {len(msg.data)} байт")
    elif msg.type == WSMessage.CLOSE:
        print(f"Закрытие: code={msg.close_code}, reason={msg.reason}")
```

### WSMessage

`WSMessage` — это унифицированный тип WebSocket-сообщения, независимый от низкоуровневой библиотеки:

| Свойство | Тип | Описание |
|------|------|------|
| `type` | `str` | Тип сообщения: `WSMessage.TEXT` / `WSMessage.BYTES` / `WSMessage.CLOSE` / `WSMessage.ERROR` (`WSMessage.BINARY` — совместимый псевдоним для `BYTES`) |
| `data` | `Any` | Текст — `str`, двоичные — `bytes`, закрытие — `None`, ошибка — строка с описанием |
| `close_code` | `int \| None` | Код закрытия (только для сообщений `CLOSE`) |
| `reason` | `str \| None` | Причина закрытия (только для сообщений `CLOSE`) |

### Свойства ClientWebSocket

| Свойство | Тип | Описание |
|------|------|------|
| `url` | `str` | URL-адрес handshake-запроса |
| `headers` | `HttpHeaders` | Заголовки handshake-запроса (только для чтения, регистронезависимое сопоставление) |
| `closed` | `bool` | Закрыто ли соединение |
| `close_code` | `int \| None` | Код закрытия (неизвестен или не закрыт — `None`) |
| `raw` | `object` | Низкоуровневый оригинальный объект (эвакуационный люк, нестабильный контракт) |

### Жизненный цикл хуки

Аналогично `серверному WebSocketConnection`, поддерживает `on_disconnect` и `on_error`回调ы:

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws")

@ws.on_disconnect
async def handle_disconnect(ws, reason="unknown"):
    print(f"Соединение разорвано: {reason}")

@ws.on_error
async def handle_error(ws, error=""):
    print(f"Ошибка соединения: {error}")
```

### Закрытие соединения

```python
await ws.close(code=1000, reason="Normal closure")
```

## SSE-клиент

Через `client.sse()` устанавливается `text/event-stream`-длинное соединение, возвращается `ClientSseStream`: одновременно является асинхронным контекстным менеджером и асинхронным итератором, последовательно выдаёт `SseEvent`.

### Основное использование

```python
from ErisPulse.Core import client

async with client.sse("https://example.com/events") as stream:
    async for event in stream:
        print(event.event, event.data)
        if event.event == "close":
            break
```

### Переподключение после разрыва

`last_event_id` будет отправлен как заголовок `Last-Event-ID` (если в заголовке уже есть такой же заголовок, он не будет перезаписан); `stream.last_event_id` хранит последний действительный идентификатор события, полученный из уже принятых событий:

```python
async with client.sse(
    "https://example.com/events",
    last_event_id=last_seen_id,
) as stream:
    async for event in stream:
        last_seen_id = stream.last_event_id or last_seen_id
```

### SseEvent

`SseEvent` — это унифицированная модель событий, независимая от низкоуровневой HTTP-библиотеки:

| Свойство | Тип | Описание |
|------|------|------|
| `event` | `str` | Тип события, по умолчанию `message` |
| `data` | `str` | Данные события (многострочные `data:` объединяются с помощью символа новой строки) |
| `id` | `str \| None` | Значение поля `id:` текущего кадра |
| `retry` | `int \| None` | Интервал повторного подключения (миллисекунды) из текущего кадра `retry:` |

### Парсинг и жизненный цикл

- Поддержка LF / CRLF / CR-разделителей строк и объединение строк через чанки; байтовый ввод декодируется по частям в UTF-8
- `data:` многострочные объединяются; комментарии/пинги (начинающиеся с `:`) игнорируются; пустые строки разделяют кадры, блоки без данных не раздаются
- Некорректный ответ (>= 400) выбрасывает `HTTPStatusError`, сбой передачи выбрасывает `ClientConnectionError` / `ClientTimeoutError` и другие исключения семейства `ClientError`
- Выход из `async with`, преждевременный `break` или выход из контекста или отмена задачи автоматически закрывает базовое соединение; `aclose()` — идемпотентна

## Иерархия исключений

ErisPulse определяет унифицированную иерархию исключений, через `sdk.client` инициированные запросы автоматически преобразуют исключения底层 HTTP-библиотеки в исключения ErisPulse.

> **Обратная совместимость**: старые модули/адаптеры, использующие напрямую底层库 (в настоящее время aiohttp), не затронуты. Преобразование исключений происходит только при инициировании запросов через `sdk.client`, код, использующий底层库 напрямую, по-прежнему поймает исключения底层库; оба способа могут сосуществовать.
>
> **Независимость от бэкенда**: публичные интерфейсы клиента (HTTP-ответ, WS-сообщения и свойства соединения, SSE-события и поток) и иерархия исключений не раскрывают типы底层库; `raw` — это эвакуационный люк для оригинальных объектов. Текущая реализация основана на aiohttp, в будущем можно заменить底层 реализацию, сохраняя неизменным публичный контракт.

### Иерархия исключений

```
ErisPulseError
└── ClientError                  # Базовый класс для всех исключений клиентских запросов HTTP/WS/SSE
    ├── ClientConnectionError    # Ошибка соединения (не удалось разрешить DNS, соединение было отклонено, недоступна сеть)
    ├── ClientTimeoutError       # Ошибка тайм-аута соединения или запроса
    ├── HTTPStatusError          # Ошибка HTTP-статус-кода 4xx/5xx
    └── WebSocketError           # Базовый класс для исключений WebSocket
        ├── WebSocketDisconnect  # Разрыв соединения WebSocket (общий для клиента и сервера)
        └── WebSocketHandshakeError  # Ошибка рукопожатия WebSocket (статус / url)
```

### Обработка исключений

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import (
    ClientError,
    ClientConnectionError,
    ClientTimeoutError,
    HTTPStatusError,
    WebSocketDisconnect,
    WebSocketError,
    WebSocketHandshakeError,
)

# Обработка исключений при HTTP-запросе
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("Невозможно подключиться к серверу")
except ClientTimeoutError:
    print("Запрос таймаут")
except ClientError as e:
    print(f"Запрос не удался: {e}")

# Обработка исключений WebSocket
try:
    ws = await client.ws_connect("wss://example.com/ws")
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")
except WebSocketDisconnect as e:
    print(f"Соединение разорвано: code={e.code}, reason={e.reason}")
except WebSocketHandshakeError as e:
    print(f"Ошибка рукопожатия: status={e.status}, url={e.url}")
except WebSocketError as e:
    print(f"Ошибка WebSocket: {e}")
```

### Общая обработка

Использование `ClientError` для общей обработки всех исключений HTTP/WS-клиентских запросов:

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"Ошибка клиента: {e}")
```

### HTTPStatusError

Когда необходимо проверить код состояния после запроса и выбросить исключение, можно использовать вручную:

```python
from ErisPulse.Core.Bases.errors import HTTPStatusError

resp = await client.get("https://api.example.com/data")
if resp.status >= 400:
    raise HTTPStatusError(resp.status, await resp.text())
```

## Использование в адаптерах

Адаптеры могут использовать глобальный клиент или создавать экземпляр клиента для отправки платформенных API-запросов:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases import BaseAdapter
from ErisPulse.Core.Bases.errors import ClientError

class MyAdapter(BaseAdapter):
    async def call_api(self, endpoint, **params):
        try:
            resp = await client.post(
                f"https://api.platform.com/{endpoint}",
                json=params,
                headers={"Authorization": f"Bearer {self.token}"},
            )
            return await resp.json()
        except ClientError as e:
            self.logger.error(f"Ошибка вызова API: {e}")
            raise
```

> Также можно использовать `from ErisPulse import sdk` и `sdk.client`, эффект будет идентичен.

## Рекомендуемые практики

1. **Предпочтение глобального клиента**: Используйте `from ErisPulse.Core import client` для получения глобального экземпляра, что упрощает управление и мониторинг фреймворком
2. **Использование стандартных интерфейсов клиента**: Используйте `text()` / `json()` / `content` и `headers` / `url` с собственными типами для ответа, будущая замена底层 реализации не потребует изменения кода; используйте `raw`-эвакуационный люк только тогда, когда абстрактный интерфейс не может выразить необходимость
3. **Использование иерархии исключений ErisPulse**: При использовании `sdk.client` для запросов ловите `ClientError`, а не исключения底层 библиотеки, обеспечивая независимость кода от конкретной HTTP-библиотеки. Старый код, использующий底层 библиотеку напрямую, не затронут
4. **Разумная настройка тайм-аутов**: Установите разумные значения тайм-аутов в зависимости от скорости ответа API, чтобы избежать длительных блокировок
5. **Использование механизма повторных попыток**: Включите повторные попытки для нестабильных API, повышая надежность
6. **Мониторинг статистики запросов**: Используйте `sdk.client.stats` или события жизненного цикла `client.request` для мониторинга запросов
7. **Использование высокоуровневых методов WebSocket**: Предпочтительно использовать `iter_text` / `iter_json` и другие высокоуровневые методы, только при необходимости различения типов сообщений используйте `iter_messages`; общие интерфейсы WebSocket/SSE используют только собственные типы и исключения семейства `ClientError`
8. **Использование асинхронного контекста для SSE**: Используйте `async with client.sse(url) as stream` для управления жизненным циклом, автоматически освобождая соединение при раннем выходе или отмене

## Связанные документы

- [Менеджер маршрутизации](router.md) - HTTP/WebSocket серверные маршруты (серверное WebSocketConnection и клиент разделяют один и тот же базовый класс)
- [Руководство по разработке адаптеров](../developer-guide/adapters/getting-started.md) - Использование HTTP-клиента в адаптерах
- [Менеджер жизненного цикла](lifecycle.md) - Наблюдение за событиями запросов