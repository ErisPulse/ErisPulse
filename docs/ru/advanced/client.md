# Сетевой клиент

> [!TIP]
> **Когда нужно читать эту статью**: при необходимости исходящих HTTP / WebSocket-запросов. Если не требуется, пропустите, это не повлияет на использование других функций.

ErisPulse предоставляет унифицированный сетевой клиент, объединяющий HTTP-запросы, WebSocket-соединения и управление пулом соединений. Общедоступный интерфейс клиента представлен типами, независимыми от реализации (бэкенда), модули и адаптеры **должны** использовать этот клиент, а не импортировать сторонние HTTP-библиотеки; текущая внутренняя реализация основана на aiohttp, а底层 объекты доступны только через `raw` (эвакуационный люк).

## Обзор

Основные функции сетевого клиента:

- **Единый интерфейс**: предоставляет методы `get` / `post` / `put` / `delete` / `patch` / `request`
- **WebSocket-клиент**: через `ws_connect` устанавливает WebSocket-соединение
- **Автоматическое логирование**: все запросы автоматически записываются в лог и статистику
- **Интеграция с жизненным циклом**: каждый запрос запускает событие `client.request`, WebSocket-соединение запускает событие `client.ws.connect`
- **Поддержка повторных попыток**: можно настроить количество и интервал автоматических повторных попыток
- **Управление таймаутами**: отдельные таймауты подключения и запроса
- **Повторное использование соединений**: встроенный менеджер пула HTTP-сессий (текущая реализация на основе aiohttp)
- **Система исключений**: исключения底层 библиотеки автоматически преобразуются в исключения ErisPulse (`ClientError`)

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
from ErisPulse import client   # import с корневого модуля (ErisPulse.Core.client с глубокой вложенностью по-прежнему совместим)

ws = await client.ws_connect("wss://example.com/ws")

async for text in ws.iter_text():
    await ws.send_text(f"Echo: {text}")
```

#### Автоматическая регистрация исходящих соединений в пул (2.10+)

Соединение, созданное через `ws_connect`, **по умолчанию автоматически регистрируется** в пуле фреймворка (отключение с `track=False`):
можно просматривать через `connections.list(owner=...)`, рассылать по нему; при закрытии соединения / разрыве удалённой стороны автоматически отписывается;
**при выгрузке модуля / остановке адаптера фреймворк автоматически закрывает все исходящие соединения**, предотвращая утечки.

```python
from ErisPulse import client, connections

ws = await client.ws_connect("wss://example.com/ws")
print(ws.id, ws.owner)   # уже зарегистрировано: id соединения и владелец

# При отсутствии контекста owner (например, в обратном вызове из потока инструментов) явно указать владельца, чтобы при выгрузке можно было автоматически освободить ресурсы:
ws2 = await client.ws_connect("wss://example.com/ws2", owner="MyAdapter")
```

Подробнее см. [Пул соединений и рассылка](connections.md).

## HttpResponse

Все методы запросов возвращают объект `HttpResponse`, общедоступный интерфейс которого представлен типами ErisPulse:

```python
from ErisPulse.Core import client

resp = await client.get("https://httpbin.org/get")

resp.status       # int - HTTP-код состояния (например, 200, 404)
resp.reason       # str | None - описание состояния (например, "OK")
resp.headers      # HttpHeaders - неизменяемое, нечувствительное к регистру отображение заголовков ответа
resp.content      # bytes - необработанные байты тела ответа (уже предварительно прочитаны и закэшированы)
resp.content_type # str | None - Content-Type
resp.charset      # str | None - кодировка
resp.url          # str - конечный URL (может измениться из-за перенаправлений)
resp.raw          #底层原生响应对象（逃生舱，非稳定契约）

# Стандартные методы чтения
body = await resp.read()       # bytes
text = await resp.text()       # str
data = await resp.json()       # разобранный JSON
text = await resp.text("gbk")  # указать кодировку
```

**Стандартный интерфейс и эвакуационный люк**:

- **Стандартный интерфейс**: `status` / `reason` / `headers` / `content` / `content_type` / `charset` / `url` и `read()` / `text()` / `json()`. `headers` — это неизменяемое отображение ErisPulse, нечувствительное к регистру (поддерживает `headers["Content-Type"]` / `in` / `.get()`), `url` — строка, `content` — `bytes`; бизнес-код не взаимодействует с типами底层库.
- **Эвакуационный люк**: `raw` сохраняет底层原生响应对象 (текущий aiohttp.ClientResponse), используется только тогда, когда абстрактный интерфейс не может выразить; при смене реализации底层库 структура `raw` может измениться разрушительно. `read()` / `text()` / `json()` и `content` — рекомендуемые методы доступа.

## Методы запросов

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

# Тело формы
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

# Загрузка файлов (использование параметра files, без импорта底层请求库)
# Формат: {имя поля: объект файла/bytes/(имя_файла, файл)/(имя_файла, файл, content_type)}
resp = await client.post(
    "https://api.example.com/upload",
    data={"description": "头像"},            # необязательно: также передать обычные поля формы
    files={
        "file": ("photo.png", open("photo.png", "rb"), "image/png"),
    },
)

# Упрощённая запись: передача объекта файла напрямую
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
| `timeout` | `float` | Таймаут запроса (секунды) (опционально, переопределяет значение по умолчанию) |
| `max_retries` | `int` | Максимальное количество повторных попыток запроса (опционально, переопределяет значение по умолчанию) |

### Параметры ws_connect

| Параметр | Тип | Описание |
|------|------|------|
| `url` | `str` | URL-адрес WebSocket-сервера |
| `headers` | `dict[str, str]` | Дополнительные заголовки запроса (опционально) |
| `heartbeat` | `float` | Интервал таймера-сердцебиения в секундах (опционально) |

## Таймауты и повторные попытки

```python
from ErisPulse.Core import Client

# Создание клиента с пользовательскими таймаутами
client = Client(
    timeout=60,           # Общий таймаут запроса 60 секунд
    connect_timeout=5,    # Таймаут подключения 5 секунд
    max_retries=3,        # Автоматические повторные попытки при неудаче 3 раза
    retry_delay=2,        # Интервал повторных попыток 2 секунды
)

# Переопределение таймаута для одного запроса
resp = await client.get("https://slow-api.example.com/data", timeout=120)
```

> [!NOTE]
> Класс клиента с 2.8.0 переименован в `Client` (имя свойства `sdk.client` не изменилось); старое имя `HttpClient` сохранено как совместимый псевдоним, старый код не требует изменений.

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

После завершения каждого запроса запускается событие `client.request`, которое можно использовать для мониторинга:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.request")
async def on_request(event_data):
    print(f"{event_data['method']} {event_data['url']} -> {event_data['status']} ({event_data['elapsed']}s)")
```

### События WebSocket-соединений

После установления каждого WebSocket-соединения запускается событие `client.ws.connect`:

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("client.ws.connect")
async def on_ws_connect(event_data):
    print(f"WS-соединение: {event_data['url']}")
```

## Контекстное управление

```python
# Использование как контекстного менеджера, автоматическое закрытие сессии
async with Client(timeout=30) as client:
    resp = await client.get("https://httpbin.org/get")
    data = await resp.json()
```

## WebSocket-клиент

Создание WebSocket-клиента с помощью `client.ws_connect()` возвращает объект `ClientWebSocket`. Клиент и серверный WebSocket разделяют один и тот же базовый класс `WebSocketConnectionBase`, интерфейсы send/receive/iter полностью совпадают.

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

Автоматически фильтруют типы сообщений, при разрыве выбрасывают `WebSocketDisconnect`:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import WebSocketDisconnect

ws = await client.ws_connect("wss://example.com/ws")

# Получение одного сообщения
text = await ws.receive_text()    # str
data = await ws.receive_bytes()   # bytes
obj = await ws.receive_json()     # dict / list

# Итерация по сообщениям (автоматически останавливается при разрыве)
async for text in ws.iter_text():
    print(text)

async for data in ws.iter_bytes():
    print(data)

async for obj in ws.iter_json():
    print(obj)
```

#### Низкоуровневые методы

Использование `receive()` и `iter_messages()` для обработки необработанных типов сообщений, можно различать TEXT / BINARY / CLOSE / ERROR:

```python
from ErisPulse.Core import client
from ErisPulse.Core.Bases.websocket import WSMessage

ws = await client.ws_connect("wss://example.com/ws")

# Получение одного необработанного сообщения
msg = await ws.receive()
# msg.type  -> WSMessage.TEXT / WSMessage.BINARY / WSMessage.CLOSE / WSMessage.ERROR
# msg.data  -> str | bytes | None

# Итерация по необработанным сообщениям (автоматически останавливается при CLOSE/ERROR)
async for msg in ws.iter_messages():
    if msg.type == WSMessage.TEXT:
        print(f"Текст: {msg.data}")
    elif msg.type == WSMessage.BINARY:
        print(f"Двоичные данные: {len(msg.data)} bytes")
```

### WSMessage

`WSMessage` — унифицированный тип WebSocket-сообщения, не зависящий от底层库:

| Свойство | Тип | Описание |
|------|------|------|
| `type` | `str` | Тип сообщения: `WSMessage.TEXT` / `WSMessage.BINARY` / `WSMessage.CLOSE` / `WSMessage.ERROR` |
| `data` | `Any` | Данные сообщения (`TEXT` — str, `BINARY` — bytes, `CLOSE` — код закрытия) |
| `reason` | `str` | Причина закрытия (используется только для сообщений CLOSE, по умолчанию пустая строка) |

### Свойства ClientWebSocket

| Свойство | Тип | Описание |
|------|------|------|
| `url` | URL-адрес | Адрес соединения |
| `headers` | Заголовки | Заголовки запроса |
| `closed` | `bool` | Закрыто ли соединение |
| `raw` | `object` |底层原生 объект (эвакуационный люк, нестабильный контракт) |

### Жизненные циклы хуки

Аналогично `серверному WebSocketConnection`, поддерживает обратные вызовы `on_disconnect` и `on_error`:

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

ErisPulse определяет унифицированную иерархию исключений, исключения底层库 автоматически преобразуются в исключения ErisPulse при запросах через `sdk.client`.

> **Обратная совместимость**: старые модули/адаптеры, использующие底层库 напрямую (aiohttp), не затронуты. Преобразование исключений происходит только при запросах через `sdk.client`, код, использующий aiohttp напрямую, по-прежнему ловит исключения `aiohttp.ClientError` и т.д. Оба способа могут сосуществовать.
>
> **Независимость от реализации**: публичные атрибуты ответа (headers / url / content / стандартные методы чтения) и система исключений не раскрывают底层库; `resp.raw` — это объект-эвакуационный люк. Текущая реализация основана на aiohttp, в будущем можно заменить底层库, сохранив публичный контракт.

### Иерархия исключений

```
ErisPulseError
├── ClientError                  # Базовый класс для всех исключений HTTP/WS-клиента
│   ├── ClientConnectionError    # Ошибка подключения (DNS-ошибка, отказ в подключении, недоступность сети)
│   ├── ClientTimeoutError       # Ошибка таймаута подключения или запроса
│   └── HTTPStatusError          # HTTP-ошибки 4xx/5xx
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
    print("Запрос превысил таймаут")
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

При необходимости проверки кода состояния и выброса исключения после запроса, можно использовать `HTTPStatusError` вручную:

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

> Также можно использовать `from ErisPulse import sdk` с `sdk.client`, результат будет таким же.

## Лучшие практики

1. **Предпочтение глобального клиента**: получение глобального синглтона через `from ErisPulse.Core import client` для удобства управления и мониторинга фреймворком
2. **Использование стандартного интерфейса клиента**: использование `text()` / `json()` / `content` и `headers` / `url` для доступа к ответу через типы ErisPulse, при смене底层库 код не требует изменений; `raw` — эвакуационный люк, использовать только когда стандартный интерфейс не может выразить
3. **Использование системы исключений ErisPulse**: при запросах через `sdk.client` ловить `ClientError`, а не исключения底层库, обеспечивая независимость кода от конкретной HTTP-библиотеки. Код, использующий底层库 напрямую, не затронут
4. **Разумная настройка таймаутов**: установка разумного времени ожидания в зависимости от скорости ответа API, чтобы избежать длительных блокировок
5. **Использование механизма повторных попыток**: включение повторов для нестабильных API для повышения надежности
6. **Мониторинг статистики запросов**: использование `sdk.client.stats` или события `client.request` для мониторинга состояния запросов
7. **Использование высокоуровневых методов WebSocket**: предпочтение `iter_text` / `iter_json` и т.д., использовать `iter_messages` только при необходимости различать типы сообщений

## Связанные документы

- [Менеджер маршрутизации](router.md) - HTTP/WebSocket-маршрутизация (серверный WebSocketConnection и клиент разделяют один и тот же базовый класс)
- [Руководство по разработке адаптеров](../developer-guide/adapters/getting-started.md) - использование HTTP-клиента в адаптерах
- [Управление жизненным циклом](lifecycle.md) - прослушивание событий запросов