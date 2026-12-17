# Менеджер маршрутизации

> [!TIP]
> **Когда читать эту статью**: если вам нужны HTTP / WebSocket / SSE маршруты (включая трансляцию через пулы соединений). Если не нужно, пропустите, это не повлияет на использование других функций.

Менеджер маршрутизации ErisPulse предоставляет единый HTTP, WebSocket и SSE маршрутизатор, поддерживающий регистрацию маршрутов и управление жизненным циклом с помощью нескольких адаптеров. Маршруты, запросы, WebSocket/SSE и ответы выражаются через собственные абстракции ErisPulse (независимо от бэкенда), а слой границы отвечает за перевод в текущую веб-стек (в настоящее время FastAPI + Uvicorn).

## Обзор

Основные функции менеджера маршрутизации:

- **Декоратор маршрутизации**: поддержка декораторов `@http` / `@get` / `@post` / `@put` / `@delete` / `@ws` / `@sse` для быстрой регистрации
- **Автоматическая инъекция**: обработчики маршрутов не требуют импорта типов FastAPI, фреймворк автоматически инжектирует абстрактные объекты
- **Абстракция ответа**: обработчики возвращают собственные классы ответов ErisPulse (JSON / текст / HTML / перенаправление / файл / поток), независимо от бэкенда, унифицированный перевод
- **Группировка маршрутов**: поддержка `RouteGroup` с префиксом и версией
- **Промежуточные обработчики маршрутов**: поддержка глобального соответствия шаблонов для перехвата запросов
- **Ограничение скорости**: встроенный алгоритм скользящего окна
- **Поддержка CORS**: включение кросс-доменных ресурсов одним кликом
- **Безопасные заголовки**: автоматическое добавление безопасных заголовков ответа
- **Автоматическая документация**: интерактивная документация на основе OpenAPI
- **Поддержка WebSocket**: полное управление подключениями WebSocket, пользовательская аутентификация и хуки жизненного цикла
- **Интеграция жизненного цикла**: глубокая интеграция с системой жизненного цикла ErisPulse
- **Поддержка SSL/TLS**: поддержка HTTPS и WSS безопасных соединений
- **Главная страница**: поддержка регистрации быстрых кнопок входа модуля на корневом маршруте `/`, поддержка локализации

## Абстрактные типы

ErisPulse предоставляет серверные абстрактные типы, чтобы модули не зависели напрямую от нижележащего веб-фреймворка:

| Абстрактный тип | Описание |
|---------|------|
| `HttpRequest` | Обертка HTTP-запроса (независимо от бэкенда, `.raw` — кабина экстренной посадки) |
| `WebSocketConnection` | Абстракция серверного WebSocket-соединения (собственные методы отправки/приема / модель нагрузки / хуки жизненного цикла) |
| `WebSocketDisconnect` | Исключение WebSocket разрыва (собственная система исключений, атрибуты `code` / `reason`) |
| `WSMessage` | Модель нагрузки WebSocket-сообщения (`TEXT` / `BINARY` / `CLOSE` / `ERROR`) |
| `WebSocketCloseCode` | Константы кода закрытия WebSocket (`NORMAL` / `GOING_AWAY` / `POLICY_VIOLATION` / `INTERNAL_ERROR` и т.д.) |
| `ClientAddress` | Адрес клиента (`host` / `port`) |
| `ConnectionState` | Хранение состояния уровня соединения (свойства и доступ через словарь) |
| `SseEmitter` | Эмиттер событий SSE (независимо от бэкенда, `request` — `HttpRequest \| None`) |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | Модель ответа JSON / текст / HTML |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | Модель ответа перенаправление / файл / поток |

> `WebSocketConnection` наследуется от `WebSocketConnectionBase`, и с клиентским WebSocket (`ClientWebSocket`) разделяет одинаковые интерфейсы send/receive/iter/close. Клиентские и серверные WebSocket могут использовать одинаковый код бизнес-логики.
>
> Общий контракт для запросов, WebSocket и SSE полностью представлен собственными типами ErisPulse; низкоуровневые объекты доступны только через `.raw` или при явном указании оригинального `fastapi.WebSocket` / возвращении оригинального `fastapi.Response`, которые прозрачно передаются. Эти прозрачные передачи являются **кабинами экстренной посадки** (нестабильный контракт), бизнес-код должен в первую очередь использовать собственные абстрактные типы.

### Модели ответа (независимо от бэкенда)

Обработчики маршрутов могут напрямую возвращать собственные классы ответов ErisPulse (импортируемые из корневого пакета), которые маршрутизатор переводит в ответы текущего веб-стека; общий контракт не зависит от конкретных типов ответов веб-фреймворка. Все классы ответов используют общие поля `status_code` (по умолчанию 200), `headers` (`dict[str, str]`) и `media_type`.

| Класс ответа | Параметры конструктора | Описание |
|--------|---------|------|
| `JsonResponse` | `content, status_code=200, headers=None` | JSON-данные, по умолчанию `application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | Чистый текст, по умолчанию `text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTML-текст, по умолчанию `text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | Перенаправление, по умолчанию 307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | Файл ответа, можно указать имя файла для скачивания |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | Потоковый ответ, синхронный/асинхронный байтовый итератор |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | Базовый класс ответа на байты (ErisPulse.Core.Bases.HttpResponse) |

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

> Код состояния, заголовки ответа и медиа-тип при переводе границы сохраняются без изменений; `FileResponse` / `StreamResponse` реализуются текущим веб-стеком для соответствующей передачи.

## Декоратор маршрутизации (рекомендуется)

### Формы регистрации: одинарный параметр (рекомендуется) и двойной параметр

Декоратор маршрутизации поддерживает две формы, **рекомендуется одинарный параметр** — согласуется с триггерами команд / событий, пространство имен автоматически присваивается текущему модулю:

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

# Двойной параметр: явно указать имя модуля (правила не меняются, используется при регистрации в других модулях/вспомогательных кодах)
@router.get("other_module", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]
> Одинарный параметр требует регистрации в контексте загрузки модуля/адаптера (фреймворк уже инжектирует принадлежность);
> Вызов вне контекста принадлежности вызовет `ValueError` и предупреждение о необходимости явного указания имени модуля.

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

> **Правила автоматической инъекции**: если первый параметр обработчика имеет имя `request` или `req` и не имеет аннотации типа FastAPI, фреймворк автоматически инжектирует `HttpRequest`. Обработчики без параметров или с другими именами параметров не затрагиваются.

#### Соглашение о возвращаемых значениях (2.10+)

Обработчики могут возвращать собственные объекты ответа, кортежи соглашения или вспомогательную функцию `respond()`, слой границы унифицирует перевод:

```python
from ErisPulse import JsonResponse, TextResponse, respond

# Прямое возвращение собственного объекта ответа (рекомендуется)
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# Соглашение о кортеже: по типу тела тела умно распределяется
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → текстовый ответ; bytes/bytearray → ответ на байтах; dict/list → JSON-ответ
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# `respond()` возвращает собственный JsonResponse, message объединяется только в тело dict-ответа
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **Соглашение о кортеже**: `(body, status_code)` / `(body, status_code, headers)`; `str` → `TextResponse`, `bytes` / `bytearray` → `HttpResponse` на байтах, `dict` / `list` → `JsonResponse`, остальные типы обрабатываются как JSON
- **Наглое возвращение**: dict / str сохраняют прежнее поведение без изменений
- **Прозрачная передача**: при возврате оригинального объекта `Response` текущего веб-стека он прозрачно передается, как **кабина экстренной посадки** (нестабильный контракт, приоритетно используйте собственные классы ответа)

Параметры пути / запроса можно использовать с аннотациями FastAPI (например, `item_id: int`, `page: int = 1`), промежуточные обработчики см. в разделе [Промежуточные обработчики маршрутов](#промежуточные-обработчики-маршрутов).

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

# Собственная модель нагрузки сообщений: по типу распределяется текст / бинарное / событие закрытия
@router.ws("/ws/room")
async def room(ws: WebSocketConnection):
    async for msg in ws.iter_messages():
        if msg.type == WSMessage.TEXT:
            await ws.send_text(msg.data)
        elif msg.type == WSMessage.BINARY:
            await ws.send_bytes(msg.data)
    print(f"Соединение закрыто: code={ws.close_code}, reason={ws.close_reason}")

# Активное закрытие: используя собственные константы кода
@router.ws("/ws/guarded", auto_accept=False)
async def guarded(ws: WebSocketConnection):
    if ws.query_params.get("token") != "secret":
        await ws.close(code=WebSocketCloseCode.POLICY_VIOLATION, reason="denied")
        return
    await ws.accept()

# WebSocket с аутентификацией (токен читается из переменной окружения, не используйте жестко в коде)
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
|-------------|------|------|
| `ws.url` / `ws.base_url` | `str` | URL соединения / базовый URL |
| `ws.headers` | `HttpHeaders` | Заголовки запроса (только для чтения, без учета регистра) |
| `ws.query_params` / `ws.path_params` / `ws.cookies` | `dict` | Параметры запроса / параметры пути / Куки |
| `ws.client` | `ClientAddress \| None` | Адрес клиента (`host` / `port`) |
| `ws.state` | `ConnectionState` | Состояние уровня соединения (чтение и запись через свойства и словарь) |
| `ws.closed` / `ws.close_code` / `ws.close_reason` | `bool` / `int \| None` / `str \| None` | Состояние закрытия соединения и причина закрытия |
| `receive_text` / `receive_bytes` / `receive_json` | `str` / `bytes` / `dict` | Семантический прием; при разрыве выбрасывается `WebSocketDisconnect` |
| `receive_message` / `iter_messages` | `WSMessage` | Семантический прием с собственной моделью нагрузки (`TEXT` / `BINARY` / `CLOSE` / `ERROR`) |
| `send_text` / `send_bytes` / `send_json` | `None` | Семантическая отправка |
| `close(code=1000, reason=None)` | `None` | Закрытие соединения, по умолчанию проверка принадлежности |
| `accept(subprotocol=None, headers=None)` | `None` | Принятие соединения |
| `ws.raw` | `object` | Низкоуровневый оригинальный объект (кабина экстренной посадки, нестабильный контракт) |

> **Примечание**: обработчики WebSocket и аутентификации также поддерживают автоматическую инъекцию. Не нужно делать аннотацию типа, чтобы получить `WebSocketConnection`; только в экстренных случаях нужно указывать оригинальный тип WebSocket (например, `fastapi.WebSocket`, нестабильный контракт), рекомендуется всегда использовать абстрактные типы.

### SSE (Server-Sent Events)

```python
from ErisPulse import HttpRequest, SseEmitter

@router.sse("/events")
async def event_stream(sse: SseEmitter):
    await sse.send({"msg": "hello"}, event="update")
    await sse.close()

# При первом параметре обработчика, объявленном request / HttpRequest, инжектируется HttpRequest
@router.sse("/logs")
async def log_stream(request: HttpRequest, sse: SseEmitter):
    token = request.query_params.get("token")
    # sse.request и сессионный запрос совпадают с абстракцией HttpRequest
    client_token = sse.request.query_params.get("token")
    await sse.send(f"token={token == client_token}", event="log")
```

`SseEmitter` использует только собственные типы (request — `HttpRequest | None`):

| Метод / Свойство | Описание |
|-------------|------|
| `sse.send(data, event=None, id=None, retry=None)` | Отправка события SSE; если `data` не является `str`, автоматически сериализуется в JSON |
| `sse.close(force=False)` | Закрытие соединения SSE (по умолчанию проверка принадлежности, можно вызывать несколько раз) |
| `sse.closed` | Закрыто ли соединение |
| `sse.request` | Абстракция запроса клиента (`HttpRequest \| None`, можно читать параметры запроса, заголовки и т.д.) |

### Автоматическая регистрация подключений (пул соединений, 2.10+)

Подключения, созданные с помощью `@ws` / `@sse`, **по умолчанию автоматически регистрируются** в пуле соединений фреймворка (`track=False` отключает это): в обработчике можно использовать `ws.id` / `ws.join_group(...)`, любые модули могут просматривать подключения текущего модуля с помощью `connections.list(namespace=...)` и транслировать в группы. Подробнее см. [Пул соединений и трансляция](connections.md).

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

# С лимитом скорости и информацией о документации
router.register_http_route(
    module_name="my_module",
    path="/api/data",
    handler=data_handler,
    methods=["POST"],
    rate_limit="10/minute",
    summary="Данные API",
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
|------|------|--------|
| `module_name` | Имя модуля (обязательно) | - |
| `path` | Путь WebSocket | - |
| `handler` | Обработчик | - |
| `auth_handler` | Функция аутентификации, возвращает `False`, чтобы автоматически закрыть соединение | `None` |
| `auto_accept` | Автоматически ли `accept()` | `True` |

> **Рекомендуется**: использовать `auth_handler` для подтверждения подключения, а не отключать `auto_accept`. Только в том случае, если вам нужно полностью контролировать процесс подключения, установите `auto_accept=False`.

## Хуки жизненного цикла WebSocket

`WebSocketConnection` предоставляет обратные вызовы для отключения и ошибок, без необходимости вручную использовать try/catch:

```python
from ErisPulse.Core import WebSocketConnection

@router.ws("my_module", "/ws")
async def my_ws(ws: WebSocketConnection):
    # Регистрация декоратором
    @ws.on_disconnect
    async def on_close(ws, reason="unknown"):
        print(f"Причина разрыва: {reason}")

    # Можно также вызвать напрямую
    async def on_err(ws, error=""):
        print(f"Ошибка: {error}")
    ws.on_error(on_err)

    # Обычная бизнес-логика
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")
```

## Группировка маршрутов

```python
# Создание группы маршрутов с префиксом
group = router.group("my_module", prefix="/v1")

@group.get("/users")
async def list_users(request):
    return {"users": []}

@group.post("/users")
async def create_user(request):
    return {"created": True}

# Фактический путь: /my_module/v1/users
```

## Промежуточные обработчики маршрутов

Промежуточные обработчики поддерживают шаблоны glob для соответствия пути:

```python
@router.middleware("/my_module/*")
async def auth_middleware(request, call_next):
    token = request.headers.get("Authorization")
    if not token:
        return {"error": "Unauthorized"}
    return await call_next(request)

@router.middleware("/my_module/admin/*")
async def admin_middleware(request, call_next):
    return await call_next(request)
```

## Идентификатор запроса (X-Request-ID)

Начиная с версии 2.7.0, каждый HTTP-запрос будет сопровождаться идентификатором `X-Request-ID` для логирования и трассировки цепочки:

- **Правило генерации**: приоритетно использовать переданный клиентом заголовок `X-Request-ID` (для распределённой трассировки); в противном случае генерировать UUID
- **Заголовок ответа**: ответ будет возвращать `X-Request-ID`, чтобы клиент мог сопоставить запрос и логи
- **События жизненного цикла**: в данных событий `server.request` и `server.response` добавлено поле `request_id`

```python
# В модуле监听 событий запроса, связывая запрос-ответ по request_id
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

Автоматически добавляются безопасные заголовки `X-Content-Type-Options`, `X-Frame-Options`, `X-XSS-Protection` и т.д.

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
    description="API документация",
    version="1.0.0"
)
```

## Обработка путей

Пути маршрутов автоматически добавляют префикс с именем модуля, чтобы избежать конфликтов:

```python
# Регистрация пути "/api" в модуле "my_module"
# Фактический путь доступа: "/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]
> Пути маршрутов (включая префикс с именем модуля) **чувствительны к регистру**. При регистрации модульное имя будет использоваться в том же регистре, что и фактический путь: если модуль назван `Test`, зарегистрированный путь `/api` будет иметь фактический путь `/Test/api`, и обращение к `/test/api` вернёт 404.

## Системные маршруты

Менеджер маршрутизации автоматически предоставляет следующие системные маршруты:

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

На корневом маршруте `/` отображается страница бренда ErisPulse, автоматически проверяется доступность Dashboard и добавляются кнопки входа.

## Кнопка входа на главной странице

Менеджер маршрутизации позволяет внешним модулям регистрировать кнопки быстрого входа на корневом маршруте `/`, что удобно для быстрого доступа к административным страницам модулей.

### Регистрация кнопки

```python
# Простая регистрация
router.register_home_entry(
    name="Моя панель",
    url="/mymodule/admin",
)

# Регистрация с иконкой (SVG)
router.register_home_entry(
    name="Консоль",
    url="/console",
    icon_svg='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 17l6-6-6-6"/><path d="M12 19h8"/></svg>',
)

# Регистрация с поддержкой локализации (формат словаря i18n проекта)
router.register_home_entry(
    name={"i18n": "mymodule.home.entry", "default": "Моя панель"},
    url="/mymodule/admin",
)
```

**Описание параметров:**

| Параметр | Тип | Описание | Обязательно |
|------|------|------|------|
| `name` | `str` / `dict` | Текст для отображения кнопки; при передаче словаря `{"i18n": "key", "default": "текст"}` используется локализация | Да |
| `url` | `str` | Адрес ссылки для кнопки | Да |
| `icon_svg` | `str` | Необязательная метка SVG-иконки | Нет |

### Автоматическая регистрация Dashboard

При обнаружении доступности `sdk.Dashboard` менеджер маршрутизации автоматически добавляет кнопку Dashboard в начало списка входов, без необходимости ручной регистрации.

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

Помимо основных свойств `HttpRequest` (`method` / `query` / `headers` / `json` / `body`), объект `HttpRequest` также предоставляет расширенные возможности (часто используются в промежуточных обработчиках аутентификации, обнаружении отключения, длительных задачах):

| Свойство / Метод | Описание |
|-------------|------|
| `request.session` | Словарь сессии (требуется поддержка промежуточного обработчика сессии), сохраняется между запросами |
| `request.auth` | Информация об аутентификации (записывается промежуточным обработчиком аутентификации) |
| `request.user` | Объект текущего пользователя (записывается промежуточным обработчиком аутентификации) |
| `request.url_for(name, **params)` | Обратный маршрут: генерация URL по имени маршрута |
| `await request.is_disconnected()` | Указывает, отключился ли клиент (используется для выхода из длительных задач или опроса SSE) |
| `request.raw` | Низкоуровневый объект Starlette запроса (кабина экстренной посадки, см. раздел совместимости ниже) |

## Кабина экстренной посадки: router.app и оригинальные объекты

`router.app` напрямую предоставляет экземпляр базового приложения FastAPI (лениво создается, при первом доступе загружает веб-стек и регистрирует основные маршруты), покрывает сценарии, которые невозможно выразить с помощью декораторов — подключение подприложений, глобальные промежуточные обработчики, интеграция с текущей веб-экосистемой:

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # Зависит от оригинальных возможностей FastAPI/Starlette
```

> [!WARNING]
> **Граница совместимости**: `router.app`, `.raw` свойства (`request.raw` / `ws.raw` / `sse.request.raw`), аннотация обработчика оригинального типа WebSocket (`fastapi.WebSocket`) и прямой возврат оригинального `fastapi.Response` являются кабинами экстренной посадки, а не стабильным контрактом — получаемый экземпляр — это текущий веб-стек (FastAPI/Starlette). Если фреймворк в будущем изменит реализацию нижележащего веб-стека, код, зависящий от структуры `app` (порядок промежуточных обработчиков, специфические API Starlette) или конструкторы оригинальных типов, столкнется с **разрушительными изменениями**. Приоритетно используйте `@router.http` / `HttpRequest` / `WebSocketConnection` / `SseEmitter` и собственные классы ответов (`JsonResponse` / `TextResponse` и т.д.) через абстрактный слой, ограничьте использование оригинальных вызовов в отдельном адаптерном слое модуля — при смене реализации адаптера нужно изменить только одну точку.

## Лучшие практики

1. **Приоритетно используйте абстрактные типы**: используйте `HttpRequest` / `WebSocketConnection` / `SseEmitter` / `WSMessage` / `WebSocketCloseCode` и собственные классы ответов (`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`), избегайте жесткой привязки к нижележащему фреймворку
2. **Используйте автоматическую инъекцию**: первый параметр обработчика называется `request` или `req`, без каких-либо аннотаций типов можно получить `HttpRequest`
3. **Приоритет одинарного параметра**: в контексте загрузки модуля приоритетно одинарный параметр (автоматическое присвоение пространства имен); при регистрации в других модулях/вспомогательном коде явно передавайте имя модуля
4. **Используйте группировку маршрутов**: для нескольких маршрутов одного модуля используйте `group()` для организации
5. **Учитывайте безопасность**: реализуйте механизмы аутентификации и безопасные заголовки для чувствительных операций
6. **Разумно настройте ограничение скорости**: установите ограничение скорости для часто вызываемых интерфейсов
7. **Используйте хуки жизненного цикла и собственные исключения**: через `@ws.on_disconnect` / `@ws.on_error` обрабатывайте жизненный цикл WebSocket, улавливайте разрывы и ошибки с помощью `WebSocketDisconnect`
8. **Ограничьте использование кабины экстренной посадки**: `router.app` / `.raw` / аннотация оригинального типа / прозрачный возврат оригинального ответа используются только тогда, когда абстрактный слой не может выразить, и зависимость ограничена одной точкой, чтобы снизить адаптацию при смене нижележащего фреймворка

## Связанные документы

- [Сетевой клиент](client.md) - Использование встроенного клиентского запроса для отправки запросов
- [Руководство по разработке модулей](../developer-guide/modules/getting-started.md) - Ознакомьтесь с регистрацией маршрутов модулей
- [Лучшие практики](../developer-guide/modules/best-practices.md) - Рекомендации по использованию маршрутов