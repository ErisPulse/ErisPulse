# Сетевой клиент

> [!TIP]
> **Когда нужно читать эту статью:** При необходимости исходящих HTTP / WebSocket-запросов. Если не нужно, пропустите, это не повлияет на использование других функций.

ErisPulse предоставляет унифицированный сетевой клиент, объединяющий HTTP-запросы, WebSocket-соединения и управление пулями соединений. Общедоступный интерфейс клиента — это собственные абстрактные типы ErisPulse (независимо от бэкенда), модули и адаптеры **должны использовать** этот клиент, а не импортировать сторонние HTTP-библиотеки; текущая внутренняя реализация основана на aiohttp, а底层 объекты доступны только через `raw` "спасательную капсулу".

## Обзор

Основные функции сетевого клиента:

- **Единый интерфейс:** Предоставляет методы `get` / `post` / `put` / `delete` / `patch` / `request`
- **WebSocket-клиент:** Через `ws_connect` устанавливает WebSocket-соединение
- **Автоматическое логирование:** Все запросы автоматически записываются в лог и собираются статистические данные
- **Интеграция жизненного цикла:** Каждый запрос запускает событие `client.request`, а подключение WebSocket — событие `client.ws.connect`
- **Поддержка повторных попыток:** Можно настроить количество и интервал автоматических повторных попыток
- **Управление таймаутами:** Отдельные таймауты для подключения и запроса
- **Внутреннее управление пулом соединений:** Встроенный пул соединений HTTP-сессий (текущая реализация на основе aiohttp)
- **Система исключений:** Исключения底层 библиотеки автоматически преобразуются в исключения ErisPulse (`ClientError`)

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
from ErisPulse import client   # 2.10+ корневой импорт (ErisPulse.Core.client по глубокому пути по-прежнему совместим)

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### Автоматическая регистрация исходящих соединений в пул (2.10+)

Соединения, созданные через `ws_connect`, **по умолчанию регистрируются** в пуле соединений фреймворка (отключение с помощью `track=False`):
их можно увидеть с помощью `connections.list(owner=...)`, можно рассылать по ним сообщения; при закрытии соединения или отключении удалённой стороны оно автоматически удаляется;
**при отключении модуля или остановке адаптера фреймворк автоматически закрывает все исходящие соединения**, предотвращая утечку.

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # уже зарегистрировано: идентификатор соединения и владелец

# Когда контекст owner недоступен (например, в обратном вызове из потока инструментов), явно укажите владельца, чтобы при отключении можно было автоматически освободить ресурсы:
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

Подробнее см. [Пул соединений и рассылка](connections.md).

## HttpResponse

Все методы запроса возвращают объект `HttpResponse`, общедоступный интерфейс которого — это собственные типы ErisPulse:

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP-код состояния (например, 200, 404)
resp.reason       # str | None - описание состояния (например, "OK")
resp.headers      # HttpHeaders - неизменяемое, нечувствительное к регистру отображение заголовков ответа
resp.content      # bytes - исходные байты тела ответа (предварительно прочитаны и закэшированы)
resp.content_type # str | None - Content-Type
resp.charset      # str | None - кодировка символов
resp.url          # str - конечный URL (возможно, изменился из-за перенаправления)
resp.raw          #底层原生响应对象（逃生舱，非稳定契约）

# Стандартные методы чтения
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # разобрать JSON
text = await resp.text("gbk")  # указать кодировку
```

**Стандартный интерфейс и "спасательная капсула":**

- **Стандартный интерфейс:** `status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` и `read()` / `text()` / `json()`. При этом `headers` — это неизменяемое отображение ErisPulse, нечувствительное к регистру (поддерживает `headers["Content-Type"]` и `in`), `url` — строка, `content` — `bytes`; бизнес-код не должен использовать типы底层库.
- **"Спасательная капсула":** `raw` сохраняет底层 объект ответа (текущий aiohttp.ClientResponse), используется только тогда, когда абстрактный интерфейс не может выразить нужную информацию; при смене реализации бэкенда структура `raw` может измениться. `read()` / `text()` / `json()` и `content` — рекомендуемые интерфейсы доступа.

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

# Форма запроса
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

# Загрузка файлов (используя параметр files, без импорта底层请求ной библиотеки)
# Формат: {имя поля: объект файла/bytes/(имя_файла, файл)/(имя_файла, файл, тип_содержимого)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "аватарка"},            # необязательно: можно одновременно передавать обычные поля формы
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# Упрощённый синтаксис: передача объекта файла напрямую
resp = await client.post(
    "https://api.example.com/upload",
    files={"file": open("photo.png", "rb")},
)

# Загрузка данных из памяти (без сохранения на диск)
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

### Общий метод request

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
| `params` | `dict[str, str]` | Параметры запроса (необязательно) |
| `headers` | `dict[str, str]` | Дополнительные заголовки запроса (необязательно) |
| `data` | `Any` | Тело запроса (форма или сырые данные) (необязательно) |
| `json` | `Any` | JSON-тело запроса (необязательно) |
| `files` | `dict[str, Any]` | Поля для загрузки файлов (необязательно, автоматически формирует multipart/form-data) |
| `timeout` | `float` | Таймаут запроса (секунды) (необязательно, переопределяет значение по умолчанию) |
| `max_retries` | `int` | Максимальное количество повторных попыток запроса (необязательно, переопределяет значение по умолчанию) |

### Параметры ws_connect

| Параметр | Тип | Описание |
|------|------|------|
| `url` | `str` | URL-адрес сервера WebSocket |
| `headers` | `dict[str, str]` | Дополнительные заголовки запроса (необязательно) |
| `heartbeat` | `float` | Интервал в секундах для пингов (необязательно) |

## Таймауты и повторные попытки

```python
from ErisPulse.Core import Client

# Создание клиента с настраиваемыми таймаутами
client = Client(
    timeout=60,           # Общее время ожидания запроса 60 секунд
    connect_timeout=5,    # Таймаут подключения 5 секунд
    max_retries=3,        # Автоматические повторные попытки 3 раза
    retry_delay=2,        # Интервал повторных попыток 2 секунды
)

# Переопределение таймаута для одного запроса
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

## Жизненные циклы событий

### События HTTP-запросов

Событие `client.request` запускается после завершения каждого запроса, может использоваться для мониторинга:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### События WebSocket-соединений

Событие `client.ws.connect` запускается после установления каждого WebSocket-соединения:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS-соединение: {event_data['url']}")
```

## Контекстный менеджер

```python
# Использование как контекстного менеджера, автоматически закрывает сессию
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket-клиент

WebSocket-клиент создается через `client.ws_connect()`, возвращается объект `ClientWebSocket`. Клиент и сервер WebSocket используют один и тот же базовый класс `WebSocketConnectionBase`, интерфейсы send/receive/iter полностью совпадают.

### Базовое использование

```python
from ErisPulse.Core import client

ws = await client.ws_connect("wss://example.com/ws", heartbeat=30)

await ws.send_text("Hello")
await ws.send_bytes(b"\x00\x01\x02")
await ws.send_json({"type": "ping"})
```

### Получение сообщений

#### Высокоуровневые методы (рекомендуется)

Автоматически фильтруют типы сообщений, при разрыве бросают `WebSocketDisconnect`:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# Получение одного сообщения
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

Использование `receive()` и `iter_messages()` для обработки сырых типов сообщений, можно различать TEXT / BINARY / CLOSE / ERROR:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# Получение одного сообщения
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BINARY / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# Итерация сырых сообщений (автоматически останавливается при CLOSE/ERROR)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"Текст: {msg.data}")
    elif msg.type == WSMessage.BINARY:
        print(f"Двоичные данные: {len(msg.data)} байт")
```

### WSMessage

`WSMessage` — это унифицированный тип WebSocket-сообщения, не зависящий от底层库:

| Свойство | Тип | Описание |
|------|------|------|
| `type` | `str` | Тип сообщения: `WSMessage.TEXT` / `WSMessage.BINARY` / `WSMessage.CLOSE` / `WSMessage.ERROR` |
| `data` | `Any` | Данные сообщения |

### Свойства ClientWebSocket

| Свойство | Тип | Описание |
|------|------|------|
| `url` | Текущий底层对象表示 | URL-адрес соединения |
| `headers` | Текущий底层 объект表示 | Заголовки запроса |
| `closed` | `bool` | Закрыто ли соединение |
| `raw` | `object` |底层原生对象（逃生舱，非稳定契约） |

### Жизненные циклы хуки

Аналогично `серверному WebSocketConnection`, поддерживаются `on_disconnect` и `on_error`回调:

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

## Система исключений

ErisPulse определяет унифицированную иерархию исключений, исключения底层请求ной библиотеки автоматически преобразуются в исключения ErisPulse при запросах через `sdk.client`.

> **Обратная совместимость:** Старые модули/адаптеры, использующие напрямую底层库 (текущая реализация aiohttp), не затронуты. Преобразование исключений происходит только при запросах через `sdk.client`, код, использующий напрямую aiohttp, по-прежнему будет ловить исключения `aiohttp.ClientError` и другие оригинальные исключения. Оба способа могут сосуществовать.
>
> **Независимость от бэкенда:** Общедоступные ответные поверхности клиента (заголовки / URL / содержимое / стандартные методы чтения) и система исключений не раскрывают底层库 типы; `resp.raw` — это объект-спасательная капсула. Текущая реализация основана на aiohttp, но в будущем можно заменить底层请求ную реализацию, сохранив неизменным общий контракт.

### Иерархия исключений

```
ErisPulseError
├── ClientError                  # Базовый класс для всех исключений HTTP/WS-клиента
│   ├── ClientConnectionError    # Ошибка подключения (DNS-ошибка, отказ в подключении, недоступность сети)
│   ├── ClientTimeoutError       # Ошибка таймаута подключения или запроса
│   └── HTTPStatusError          # Ошибка HTTP-статуса 4xx/5xx
└── WebSocketError               # Базовый класс WebSocket-исключений
    └── WebSocketDisconnect      # WebSocket-соединение разорвано (общий для клиента и сервера)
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
)

# Обработка исключений HTTP-запроса
try:
    resp = await client.get("https://api.example.com/data")
    data = await resp.json()
except ClientConnectionError:
    print("Невозможно подключиться к серверу")
except ClientTimeoutError:
    print("Таймаут запроса")
except ClientError as e:
    print(f"Запрос не удался: {e}")

# Обработка исключений WebSocket
try:
    ws = await client.ws_connect("wss://example.com/ws")
    async for text in ws.iter_text():
        await ws.send_text(f"Echo: {text}")
except WebSocketDisconnect as e:
    print(f"Соединение разорвано: code={e.code}, reason={e.reason}")
except WebSocketError as e:
    print(f"Ошибка WebSocket: {e}")
```

### Общая обработка

Использование `ClientError` для общей обработки всех исключений HTTP/WS-клиента:

```python
from ErisPulse.Core.Bases.errors import ClientError

try:
    resp = await client.get("https://api.example.com/data")
except ClientError as e:
    print(f"Ошибка клиента: {e}")
```

### HTTPStatusError

Если нужно проверить код состояния после запроса и выбросить исключение, можно использовать вручную:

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

> Также можно использовать `from ErisPulse import sdk` для доступа к `sdk.client`, результат будет идентичен.

## Лучшие практики

1. **Предпочтительное использование глобального клиента:** Используйте `from ErisPulse.Core import client` для получения глобального синглтона, что упрощает управление и мониторинг фреймворком
2. **Использование стандартного интерфейса клиента:** Используйте `text()` / `json()` / `content` и `headers` / `url` с собственными типами ErisPulse, чтобы в будущем при замене底层 реализации не нужно было изменять код; используйте `raw` "спасательную капсулу" только тогда, когда абстрактный интерфейс не может выразить нужную информацию
3. **Использование системы исключений ErisPulse:** При запросах через `sdk.client` ловите `ClientError`, а не исключения底层库, чтобы код не зависел от конкретной HTTP-библиотеки. Код, использующий напрямую底层库, не затронут
4. **Разумная установка таймаутов:** Устанавливайте разумные значения таймаутов в зависимости от скорости ответа API, чтобы избежать длительных блокировок
5. **Использование механизма повторных попыток:** Включайте повторные попытки для нестабильных API, чтобы повысить надежность
6. **Мониторинг статистики запросов:** Используйте `sdk.client.stats` или событие `client.request` для мониторинга запросов
7. **Использование высокоуровневых методов WebSocket:** Предпочтительно использовать `iter_text` / `iter_json` и другие высокоуровневые методы, используйте `iter_messages` только тогда, когда нужно различать типы сообщений

## Связанные документы

- [Менеджер маршрутизации](router.md) - HTTP/WebSocket маршрутизация (серверный WebSocketConnection и клиент используют один и тот же базовый класс)
- [Руководство по разработке адаптеров](../developer-guide/adapters/getting-started.md) - использование HTTP-клиента в адаптерах
- [Менеджер жизненных циклов](lifecycle.md) - отслеживание событий запросов