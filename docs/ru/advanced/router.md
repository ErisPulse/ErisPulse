# Маршрутизатор

> [!TIP]
> **Когда читать эту статью:** При необходимости маршрутизации HTTP / WebSocket / SSE (включая трансляцию в пуле соединений). Если не требуется, пропустите, это не повлияет на использование других функций.

Маршрутизатор ErisPulse предоставляет единое управление маршрутизацией HTTP, WebSocket и SSE, поддерживает регистрацию маршрутов с несколькими адаптерами и управление жизненным циклом. Маршруты, запросы, WebSocket/SSE и ответы выражаются через собственные абстракции ErisPulse (независимо от бэкенда), а слой границы отвечает за перевод в текущую веб-стек (в настоящее время это FastAPI + Uvicorn).

## Обзор

Основные функции маршрутизатора:

- **Маршрутизация с помощью декораторов:** Поддержка декораторов `@http` / `@get` / `@post` / `@put` / `@delete` / `@ws` / `@sse` для быстрой регистрации
- **Автоматическая инъекция:** Обработчики маршрутов не требуют импорта типов FastAPI, фреймворк автоматически инжектирует абстрактные объекты
- **Абстракция ответа:** Обработчики возвращают собственные классы ответов ErisPulse (JSON / текст / HTML / перенаправление / файл / поток), независимо от бэкенда, унифицированный перевод
- **Группировка маршрутов:** Поддержка `RouteGroup` с префиксом и номером версии
- **Маршрутизация промежуточного ПО:** Поддержка глобального шаблонного сопоставления запросов
- **Ограничение скорости:** Встроенное ограничение скорости с использованием скользящего окна
- **Поддержка CORS:** Включение междоменного ресурсного обмена одним кликом
- **Безопасные заголовки:** Автоматическое добавление безопасных заголовков ответа
- **Автоматическая документация:** Интерактивная документация на основе OpenAPI
- **Поддержка WebSocket:** Полное управление подключениями WebSocket, пользовательская аутентификация и хуки жизненного цикла
- **Интеграция жизненного цикла:** Глубокая интеграция с системой жизненного цикла ErisPulse
- **Поддержка SSL/TLS:** Поддержка безопасных соединений HTTPS и WSS
- **Главная страница:** Поддержка регистрации быстрых кнопок входа модуля по корневому маршруту `/`, поддержка локализации

## Абстрактные типы

ErisPulse предоставляет абстрактные типы сервера, чтобы модули не зависели напрямую от нижележащего веб-фреймворка:

| Абстрактный тип | Описание |
|-----------------|----------|
| `HttpRequest` | Обертка HTTP-запроса (независимо от бэкенда, `.raw` — кабина спасения) |
| `WebSocketConnection` | Абстракция серверного WebSocket-соединения (собственные методы отправки/приема / модель нагрузки / хуки жизненного цикла) |
| `WebSocketDisconnect` | Исключение разрыва WebSocket (собственная система исключений, атрибуты `code` / `reason`) |
| `WSMessage` | Модель нагрузки WebSocket (TEXT / BINARY / CLOSE / ERROR) |
| `WebSocketCloseCode` | Константы кода закрытия WebSocket (NORMAL / GOING_AWAY / POLICY_VIOLATION / INTERNAL_ERROR и др.) |
| `ClientAddress` | Адрес клиента (host / port) |
| `ConnectionState` | Хранение состояния на уровне соединения (атрибуты и доступ через словарь) |
| `SseEmitter` | Эмиттер событий SSE (независимо от бэкенда, `request` — `HttpRequest \| None`) |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | Модель ответа JSON / чистый текст / HTML |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | Модель ответа перенаправления / файла / потока |

> `WebSocketConnection` наследуется от `WebSocketConnectionBase` и имеет те же интерфейсы send/receive/iter/close, что и клиентский WebSocket (`ClientWebSocket`). Клиентские и серверные WebSocket могут использовать одинаковый бизнес-логический код.
>
> Все общие контракты для запросов, WebSocket и SSE являются собственными типами ErisPulse; оригинальные объекты нижележащего уровня доступны только через `.raw` или при явном указании оригинального `fastapi.WebSocket` / возврате оригинального `fastapi.Response`. Эти прозрачные проекции являются **кабинами спасения** (нестабильный контракт), бизнес-код должен в первую очередь использовать собственные абстрактные типы.

### Модель ответа (независимо от бэкенда)

Обработчики маршрутов могут напрямую возвращать собственные классы ответов ErisPulse (импортируются из корневого пакета), которые маршрутизатор переводит в ответ текущего веб-стека; общий контракт не зависит от конкретных типов ответа веб-фреймворка. Все классы ответов имеют общие поля `status_code` (по умолчанию 200), `headers` (`dict[str, str]`) и `media_type`.

| Класс ответа | Параметры конструктора | Описание |
|--------------|------------------------|----------|
| `JsonResponse` | `content, status_code=200, headers=None` | Данные JSON, по умолчанию `application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | Чистый текст, по умолчанию `text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTML-текст, по умолчанию `text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | Перенаправление, по умолчанию 307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | Ответ с файлом, можно указать имя файла для загрузки |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | Потоковый ответ, синхронный/асинхронный итератор байтов |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | Базовый класс ответа с сырыми байтами (ErisPulse.Core.Bases.HttpResponse) |

```python
from ErisPulse import (
    JsonResponse,
    TextResponse,
    HtmlResponse,
    RedirectResponse,
    FileResponse,
    StreamResponse,
)

@router.get("/json")
async def get_json():
    return JsonResponse({"ok": True}, status_code=200, headers={"X-Custom": "1"})

@router.get("/text")
async def get_text():
    return TextResponse("plain text")

@router.get("/page")
async def get_page():
    return HtmlResponse("<h1>Hello</h1>")

@router.get("/old")
async def old_path():
    return RedirectResponse("/new", status_code=307)

@router.get("/file")
async def download():
    return FileResponse("/srv/files/report.pdf", filename="report.pdf")

@router.get("/stream")
async def stream():
    async def gen():
        yield b"chunk1"
        yield b"chunk2"
    return StreamResponse(gen(), media_type="application/octet-stream")
```

> Код состояния, заголовки ответа и медиа-тип при переводе границы сохраняются без изменений; `FileResponse` / `StreamResponse` поддерживаются соответствующими реализациями текущего веб-стека.

## Декораторы маршрутизации (рекомендуется)

### Регистрация формы: одинарный параметр (рекомендуется) и двойной параметр

Декораторы маршрутизации поддерживают две формы, **рекомендуется одинарный параметр** — согласован с триггерами команд / событий, пространство имен автоматически присваивается текущему модулю:

```python
from ErisPulse import router

# Одинарный параметр (рекомендуется): автоматически присваивается модуль/hello → фактический путь /my_module/hello
@router.get("/hello")
async def hello():
    return {"ok": True}

# Одинарный параметр WebSocket: @ws("chat") → /my_module/chat
@router.ws("chat")
async def chat(ws):
    ...

# Двойной параметр: явно указать имя модуля (правила не меняются, используется при регистрации в модулях/инструментах)
@router.get("other_module", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]
> Одинарный параметр требует регистрации в контексте загрузки модуля/адаптера (фреймворк уже вставил присвоение); вызов вне контекста присвоения вызывает `ValueError` и предупреждение о необходимости явного указания имени модуля.

### HTTP декораторы

```python
from ErisPulse import router, HttpRequest

# Можно также явно указать абстрактный тип
@router.post("/data")
async def post_data(request: HttpRequest):
    data = await request.json()
    return {"received": data}

@router.put("/data/{item_id}")
async def update_data(request):
    return {"updated": True}

@router.delete("/data/{item_id}")
async def delete_data(request):
    return {"deleted": True}
```

> **Правила автоматической инъекции:** Когда первый параметр обработчика называется `request` или `req` и не имеет аннотации типа FastAPI, фреймворк автоматически инжектирует `HttpRequest`. Обработчики без параметров или с параметрами, не являющимися именами запроса, не затрагиваются.

#### Соглашение о возврате ответов (2.10+)

Обработчики могут возвращать собственные объекты ответа, кортежи соглашений или вспомогательную функцию `respond()`, слой границы унифицирует перевод:

```python
from ErisPulse import JsonResponse, TextResponse, respond

# Прямой возврат собственного объекта ответа (рекомендуется)
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# Соглашение о кортеже: умное распределение по типу тела
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → текстовый ответ; bytes/bytearray → ответ с сырыми байтами; dict/list → JSON-ответ
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# `respond()` возвращает собственный JsonResponse, message объединяется только в тело ответа dict
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **Соглашение о кортеже:** `(body, status_code)` / `(body, status_code, headers)`; `str` → `TextResponse`, `bytes` / `bytearray` → `HttpResponse` с сырыми байтами, `dict` / `list` → `JsonResponse`, остальные типы обрабатываются как JSON
- **Несколько возвратов:** dict / str сохраняют существующее поведение без изменений
- **Прозрачный проход:** Возврат оригинального объекта `Response` текущего веб-стека прозрачно передается, как **кабина спасения** (нестабильный контракт, предпочтительно использовать собственные классы ответа)

Параметры пути / запроса можно использовать с аннотациями FastAPI (например, `item_id: int`, `page: int = 1`), промежуточное ПО см. в разделе [Маршрутизация промежуточного ПО](#маршрутизация-промежуточного-пО).

### WebSocket декораторы

```python
from ErisPulse import (
    WebSocketConnection,
    WebSocketDisconnect,
    WebSocketCloseCode,
    WSMessage,
)

# Базовый WebSocket (одинарный параметр): явно ловить собственное исключение разрыва
@router.ws("ws")
async def websocket_handler(ws: WebSocketConnection):
    while True:
        try:
            msg = await ws.receive_text()
        except WebSocketDisconnect as e:
            print(f"Разрыв: code={e.code}, reason={e.reason}")
            break
        await ws.send_text(f"Echo: {msg}")

# WebSocket с хуками жизненного цикла
@router.ws("/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_disconnect(ws, reason="unknown"):
        print(f"Пользователь отключился: {reason}")

    @ws.on_error
    async def on_error(ws, error=""):
        print(f"Ошибка соединения: {error}")

    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# Собственная модель нагрузки сообщения: по типу распределять текст / бинарные / события закрытия
@router.ws("/ws/room")
async def room(ws: WebSocketConnection):
    async for msg in ws.iter_messages():
        if msg.type == WSMessage.TEXT:
            await ws.send_text(msg.data)
        elif msg.type == WSMessage.BINARY:
            await ws.send_bytes(msg.data)
    print(f"Соединение закрыто: code={ws.close_code}, reason={ws.close_reason}")

# Активное закрытие: использовать собственные константы кода
@router.ws("/ws/guarded", auto_accept=False)
async def guarded(ws: WebSocketConnection):
    if ws.query_params.get("token") != "secret":
        await ws.close(code=WebSocketCloseCode.POLICY_VIOLATION, reason="denied")
        return
    await ws.accept()

# WebSocket с аутентификацией (токен читается из переменной среды, не вставлять в код)
import os

async def ws_auth(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    expected = os.environ.get("ERISPULSE_WS_TOKEN", "")
    return bool(expected) and token == expected

@router.ws("secure_ws", auth_handler=ws_auth)
async def secure_ws_handler(ws):
    while True:
        data = await ws.receive_text()
        await ws.send_text(f"Echo: {data}")
```

Общие свойства и состояние `WebSocketConnection`:

| Свойство / Метод | Тип | Описание |
|------------------|-----|----------|
| `ws.url` / `ws.base_url` | `str` | URL соединения / базовый URL |
| `ws.headers` | `HttpHeaders` | Заголовки запроса (только для чтения, нечувствительны к регистру) |
| `ws.query_params` / `ws.path_params` / `ws.cookies` | `dict` | Параметры запроса / параметры пути / Cookie |
| `ws.client` | `ClientAddress \| None` | Адрес клиента (host / port) |
| `ws.state` | `ConnectionState` | Состояние на уровне соединения (чтение и запись через атрибуты и словарь) |
| `ws.closed` / `ws.close_code` / `ws.close_reason` | `bool` / `int \| None` / `str \| None` | Состояние закрытия соединения и причина |
| `receive_text` / `receive_bytes` / `receive_json` | `str` / `bytes` / `dict` | Семантический прием; при разрыве выбрасывается `WebSocketDisconnect` |
| `receive_message` / `iter_messages` | `WSMessage` | Семантический прием с собственной моделью нагрузки (TEXT / BINARY / CLOSE / ERROR) |
| `send_text` / `send_bytes` / `send_json` | `None` | Семантическая отправка |
| `close(code=1000, reason=None)` | `None` | Закрыть соединение, по умолчанию проверка принадлежности |
| `accept(subprotocol=None, headers=None)` | `None` | Принять соединение |
| `ws.raw` | `object` | Оригинальный объект нижележащего уровня (кабина спасения, нестабильный контракт) |

> **Внимание:** Обработчики WebSocket и аутентификации также поддерживают автоматическую инъекцию. Нет необходимости в аннотации параметра, чтобы получить `WebSocketConnection`; только в сценариях кабины спасения нужно указывать оригинальный тип WebSocket (например, `fastapi.WebSocket`, нестабильный контракт), рекомендуется всегда использовать абстрактные типы.

### SSE (Server-Sent Events)

```python
from ErisPulse import HttpRequest, SseEmitter

@router.sse("/events")
async def event_stream(sse: SseEmitter):
    await sse.send({"msg": "hello"}, event="update")
    await sse.close()

# При первом аргументе обработчика, объявленного как request / HttpRequest, инжектируется HttpRequest
@router.sse("/logs")
async def log_stream(request: HttpRequest, sse: SseEmitter):
    token = request.query_params.get("token")
    # sse.request и сессионный запрос являются абстрактным HttpRequest
    client_token = sse.request.query_params.get("token")
    await sse.send(f"token={token == client_token}", event="log")
```

`SseEmitter` использует только собственные типы (request — `HttpRequest | None`):

| Метод / Свойство | Описание |
|------------------|----------|
| `sse.send(data, event=None, id=None, retry=None)` | Отправить событие SSE; не-строковые `data` автоматически сериализуются в JSON |
| `sse.close(force=False)` | Закрыть соединение SSE (по умолчанию проверка принадлежности, можно вызывать несколько раз) |
| `sse.closed` | Закрыто ли соединение |
| `sse.request` | Абстрактный запрос клиента (HttpRequest \| None, можно читать параметры запроса, заголовки и т.д.) |

### Автоматическая регистрация соединений (пул соединений, 2.10+)

Соединения, созданные с помощью `@ws` / `@sse`, **по умолчанию автоматически регистрируются** в пуле соединений фреймворка (отключить можно с помощью `track=False`): в handler `ws.id` / `ws.join_group(...)` доступны, любая модульная часть может использовать `connections.list(namespace=...)` для просмотра соединений модуля и трансляции в группы. Подробнее см. [Пул соединений и трансляция](connections.md).

## Традиционный способ регистрации

```python
async def hello_handler(request):
    return {"message": "Hello World"}

# Базовая регистрация
router.register_http_route(
    module_name="my_module",
    path="/hello",
    handler=hello_handler,
    methods=["GET"],
)

# С ограничением скорости и информацией о документации
router.register_http_route(
    module_name="my_module",
    path="/api/data",
    handler=data_handler,
    methods=["POST"],
    rate_limit="10/minute",
    summary="Данные интерфейса",
    tags=["API"],
)
```

### Регистрация WebSocket

```python
from ErisPulse.Core import WebSocketConnection

async def websocket_handler(ws: WebSocketConnection):
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# Базовая регистрация
router.register_websocket(
    module_name="my_module",
    path="/ws",
    handler=websocket_handler,
)

# Регистрация с аутентификацией (рекомендуется)
async def auth_handler(ws: WebSocketConnection) -> bool:
    token = ws.query_params.get("token")
    return token == "secret"

router.register_websocket(
    module_name="my_module",
    path="/secure_ws",
    handler=websocket_handler,
    auth_handler=auth_handler,
)
```

**Параметры:**

| Параметр | Описание | Значение по умолчанию |
|----------|----------|-----------------------|
| `module_name` | Имя модуля (обязательно) | - |
| `path` | Путь WebSocket | - |
| `handler` | Обработчик функции | - |
| `auth_handler` | Функция аутентификации, возвращает `False` автоматически закрывает соединение | `None` |
| `auto_accept` | Автоматически вызывать `accept()` | `True` |

> **Рекомендуется:** Использовать `auth_handler` для подтверждения соединения, а не отключать `auto_accept`. Только в том случае, если вам нужно полностью контролировать процесс соединения, установите `auto_accept=False`.

## Хуки жизненного цикла WebSocket

`WebSocketConnection` предоставляет обратные вызовы для разрыва соединения и ошибок, без необходимости вручную использовать try/catch:

```python
from ErisPulse.Core import WebSocketConnection

@router.ws("my_module", "/ws")
async def my_ws(ws: WebSocketConnection):
    # Регистрация декоратором
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"Причина разрыва: {reason}")

    # Также можно вызывать напрямую
    async def on_err(ws, error=""):
        print(f"Ошибка: {error}")
    ws.on_error(on_err)

    # Нормальная бизнес-логика
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")
```

## Группировка маршрутов

```python
# Создание маршрутов с префиксом
group = router.group("my_module", prefix="/v1")

@group.get("/users")
async def list_users(request):
    return {"users": []}

@group.post("/users")
async def create_user(request):
    return {"created": True}

# Фактический путь: /my_module/v1/users
```

## Маршрутизация промежуточного ПО

Промежуточное ПО поддерживает шаблоны сопоставления путей с помощью глоба, автоматически различая前置 и пост-中间件 по параметрам: если параметр содержит имя `response` (и число параметров ≥ 2), это пост-中间件, иначе —前置中间件.

```python
from ErisPulse import JsonResponse

# Pre-middleware: (request) -> request | Response
# Возврат Response (собственный класс ответа или оригинальный ответ) прерывает выполнение: последующие промежуточные ПО и обработчики не выполняются
@router.middleware("/my_module/*")
async def auth_middleware(request):
    if not request.headers.get("Authorization"):
        return JsonResponse({"error": "Unauthorized"}, status_code=401)
    return request

# Post-middleware: (request, response) -> response
# Возврат Response (собственный класс ответа или оригинальный ответ) заменяет ответ; возврат None означает сохранение оригинального ответа
@router.middleware("/my_module/admin/*")
async def admin_middleware(request, response):
    return response
```

Порядок выполнения: глобальный前置 → маршрут前置 → обработчик → маршрут пост (обратный порядок) → глобальный пост (обратный порядок).

## Идентификатор запроса (X-Request-ID)

Начиная с версии 2.7.0, каждый HTTP-запрос будет сопровождаться идентификатором `X-Request-ID` для логирования / трассировки цепочки:

- **Правило генерации:** Приоритетно использовать `X-Request-ID` из заголовка запроса клиента (сценарий распределенной трассировки); в противном случае генерируется UUID
- **Заголовок ответа:** Ответ будет возвращать `X-Request-ID`, чтобы клиент мог сопоставить запрос с логами
- **События жизненного цикла:** В данных событий `server.request` и `server.response` добавлено поле `request_id`

```python
# В модуле监听请求事件, по request_id связать запрос-ответ
@sdk.lifecycle.on("server.request")
async def on_request(data):
    print(f"[{data['request_id']}] {data['method']} {data['path']}")

@sdk.lifecycle.on("server.response")
async def on_response(data):
    print(f"[{data['request_id']}] -> {data['status_code']}")
```

Клиент может задать собственный ID для отслеживания между сервисами:

```bash
curl -H "X-Request-ID: my-trace-id" http://localhost:8080/my_module/health
```

## Ограничение скорости

Использование алгоритма скользящего окна для ограничения скорости маршрутов:

```python
@router.get("my_module", "/limited", rate_limit="10/minute")
async def limited_endpoint(request):
    return {"ok": True}

@router.post("my_module", "/submit", rate_limit="5/minute")
async def submit_data(request):
    return {"submitted": True}
```

Формат ограничения скорости: `{количество}/{временной интервал}`, например `10/minute`, `100/hour`.

## Настройка CORS

```python
router.setup_cors(
    allow_origins=["https://example.com"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
```

Также можно настроить через `config.toml`:

```toml
[router.cors]
allow_origins = ["https://example.com"]
allow_methods = ["GET", "POST"]
allow_headers = ["*"]
```

## Безопасные заголовки

```python
router.setup_security_headers()
```

Автоматически добавляются заголовки безопасности `X-Content-Type-Options`, `X-Frame-Options`, `X-XSS-Protection` и др.

Также можно настроить через `config.toml`:

```toml
[router.security]
enabled = true
```

## Автоматическая документация

Router по умолчанию включает интерактивную документацию OpenAPI:

```python
# Отключить документацию
router.disable_docs()

# Настроить информацию документации
router.set_docs_info(
    title="My API",
    description="API 文档",
    version="1.0.0"
)
```

## Обработка путей

Пути маршрутов автоматически добавляют модульное имя в качестве префикса, чтобы избежать конфликтов:

```python
# Регистрация пути "/api" в модуле "my_module"
# Фактический путь доступа: "/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]
> Пути маршрутов (включая префикс модуля) **чувствительны к регистру**. Имя модуля при регистрации определяет регистр фактического пути: если имя модуля "Test", зарегистрированный путь "/api" будет фактически "/Test/api", и обращение к "/test/api" вернет 404.

## Системные маршруты

Маршрутизатор автоматически предоставляет следующие системные маршруты:

### Проверка здоровья

```
GET /health
# Возвращает:
{"status": "ok", "service": "ErisPulse Router"}
```

### Главная страница

```
GET /
# Возвращает страницу бренда ErisPulse
```

Главная страница `/` отображает страницу бренда ErisPulse, автоматически проверяя доступность Dashboard и добавляя кнопку входа.

## Главная кнопка входа

Маршрутизатор позволяет внешним модулям регистрировать кнопки быстрого входа на корневой маршрут `/`, чтобы пользователи могли быстро получить доступ к панелям управления модулей.

### Регистрация кнопки

```python
# Простая регистрация
router.register_home_entry(
    name="我的面板",
    url="/mymodule/admin",
)

# Регистрация с иконкой (SVG)
router.register_home_entry(
    name="控制台",
    url="/console",
    icon_svg='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 17l6-6-6-6"/><path d="M12 19h8"/></svg>',
)

# Поддержка локализации (формат словаря i18n проекта)
router.register_home_entry(
    name={"i18n": "mymodule.home.entry", "default": "我的面板"},
    url="/mymodule/admin",
)
```

**Параметры:**

| Параметр | Тип | Описание | Обязательно |
|----------|------|----------|------------|
| `name` | `str` / `dict` | Текст кнопки; при передаче `{"i18n": "key", "default": "文本"}` используется локализация | Да |
| `url` | `str` | Адрес ссылки кнопки | Да |
| `icon_svg` | `str` | Необязательный SVG-иконный тег | Нет |

### Автоматическая регистрация Dashboard

При обнаружении доступности `sdk.Dashboard` маршрутизатор автоматически добавляет кнопку Dashboard в начало списка входов, без необходимости ручной регистрации.

## Интеграция жизненного цикла

```python
from ErisPulse.Core import lifecycle

@lifecycle.on("server.start")
async def on_server_start(event):
    print(f"Сервер запущен: {event['data']['base_url']}")

@lifecycle.on("server.stop")
async def on_server_stop(event):
    print("Сервер останавливается...")
```

## Расширенные свойства объекта запроса

Помимо базовых свойств `method` / `query` / `headers` / `json` / `body`, `HttpRequest` также предоставляет расширенные возможности (часто используются в промежуточном ПО аутентификации, длительных задачах с оповещением о разрыве соединения):

| Свойство / Метод | Описание |
|------------------|----------|
| `request.session` | Словарь сессии (требуется поддержка промежуточного ПО сессии), сохраняется между запросами |
| `request.auth` | Информация об аутентификации (записывается промежуточным ПО аутентификации) |
| `request.user` | Объект текущего пользователя (записывается промежуточным ПО аутентификации) |
| `request.url_for(name, **params)` | Обратный маршрут: генерация URL по имени маршрута |
| `await request.is_disconnected()` | Является ли клиент отключенным (используется для выхода из длительных задач с оповещением о разрыве) |
| `request.raw` | Оригинальный объект запроса Starlette (кабина спасения, см. раздел совместимости ниже) |

## Кабина спасения: router.app и оригинальные объекты

`router.app` напрямую предоставляет экземпляр нижележащего приложения FastAPI (лениво создается, при первом доступе загружается веб-стек и регистрируются основные маршруты), покрывает сценарии, которые декораторы не могут выразить — монтирование под-приложений, глобальные промежуточные ПО, интеграция с текущей веб-экосистемой:

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # Зависит от оригинальных возможностей FastAPI/Starlette
```

> [!WARNING]
> **Граница совместимости:** `router.app`, `.raw` свойства (`request.raw` / `ws.raw` / `sse.request.raw`), обработчики с аннотацией оригинального типа WebSocket (`fastapi.WebSocket`) и прямой возврат оригинального `fastapi.Response` являются кабинами спасения, а не стабильным контрактом — получаемый экземпляр — это текущий веб-стек (FastAPI/Starlette). Если фреймворк в будущем изменит реализацию нижележащего веб-стека, код, зависящий от структуры `app` (порядок промежуточного ПО, специфические API Starlette) или конструкции оригинальных типов, столкнется с **разрушительными изменениями**. Предпочтительно использовать `@router.http` / `HttpRequest` / `WebSocketConnection` / `SseEmitter` и собственные классы ответа (`JsonResponse` / `TextResponse` и т.д.) абстрактного уровня, ограничить использование оригинальных вызовов в отдельном адаптере модуля — при смене реализации достаточно изменить только одну точку.

## Лучшие практики

1. **Предпочтение абстрактных типов:** Используйте `HttpRequest` / `WebSocketConnection` / `SseEmitter` / `WSMessage` / `WebSocketCloseCode` и собственные классы ответа (`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`), избегайте жесткой привязки к нижележащему фреймворку
2. **Использование автоматической инъекции:** Первый параметр обработчика называется `request` или `req`, без каких-либо аннотаций типов можно получить `HttpRequest`
3. **Предпочтение одинарного параметра:** В контексте загрузки модуля предпочтительна форма с одним параметром (автоматическое присвоение пространства имен); при регистрации в модулях/инструментах явно передавайте имя модуля
4. **Использование группировки маршрутов:** Используйте `group()` для организации нескольких маршрутов одного модуля
5. **Рассмотрение безопасности:** Реализуйте механизмы аутентификации и безопасные заголовки для чувствительных операций
6. **Разумное ограничение скорости:** Установите ограничение скорости для высокочастотных интерфейсов
7. **Использование хуков жизненного цикла и собственных исключений:** Через `@ws.on_disconnect` / `@ws.on_error` обрабатывайте жизненный цикл WebSocket, ловите разрывы и ошибки через `WebSocketDisconnect`
8. **Ограничение использования кабины спасения:** `router.app` / `.raw` / аннотации оригинальных типов / прозрачный проход оригинальных ответов используются только тогда, когда абстрактный уровень не может выразить, и зависимость ограничена одной точкой, чтобы снизить площадь адаптации при смене нижележащего фреймворка

## Связанные документы

- [Сетевой клиент](client.md) - Использование встроенного клиентского запроса для отправки запросов
- [Руководство по разработке модулей](../developer-guide/modules/getting-started.md) - Ознакомьтесь с регистрацией маршрутов модуля
- [Лучшие практики](../developer-guide/modules/best-practices.md) - Советы по использованию маршрутов