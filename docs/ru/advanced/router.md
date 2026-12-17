# Маршрутизатор

> [!TIP]
> **Когда нужно читать эту статью**: при необходимости маршрутизации HTTP / WebSocket / SSE (включая трансляцию в пуле соединений). Если не требуется, пропустите, это не повлияет на использование других функций.

Маршрутизатор ErisPulse предоставляет централизованное управление маршрутизацией HTTP и WebSocket, поддерживает регистрацию маршрутов и управление жизненным циклом для нескольких адаптеров. Маршруты, запросы и ответы выражаются через собственные абстракции ErisPulse (независимо от бэкенда), а граница отвечает за перевод в текущую веб-стек (в настоящее время FastAPI + Uvicorn).

## Обзор

Основные функции маршрутизатора:

- **Декораторы маршрутизации**: поддержка декораторов `@http` / `@get` / `@post` / `@put` / `@delete` / `@ws` для быстрой регистрации
- **Автоматическая инъекция**: обработчики маршрутов не требуют импорта типов FastAPI, фреймворк автоматически инжектирует абстрактные объекты
- **Абстрактные ответы**: обработчики возвращают собственные классы ответов ErisPulse (JSON / текст / HTML / перенаправление / файл / поток), независимо от бэкенда, унифицированный перевод
- **Группировка маршрутов**: поддержка `RouteGroup` с префиксом и версией
- **Маршрутизация промежуточного ПО**: поддержка глобального режима сопоставления для перехвата запросов
- **Ограничение скорости**: встроенный алгоритм ограничения скорости с скользящим окном
- **Поддержка CORS**: возможность включения кросс-доменных ресурсов
- **Безопасные заголовки**: автоматическое добавление безопасных заголовков ответа
- **Автоматическая документация**: интерактивная документация на основе OpenAPI
- **Поддержка WebSocket**: полное управление соединениями WebSocket, пользовательская аутентификация и хуки жизненного цикла
- **Интеграция жизненного цикла**: глубокая интеграция с системой жизненного цикла ErisPulse
- **Поддержка SSL/TLS**: поддержка безопасных соединений HTTPS и WSS
- **Главная страница**: поддержка регистрации кнопок быстрого доступа модулей на корневом маршруте `/`, поддержка локализации

## Абстрактные типы

ErisPulse предоставляет абстрактные типы серверной части, чтобы модули не зависели напрямую от FastAPI:

| Абстрактный тип | Описание |
|----------------|----------|
| `HttpRequest` | Обертка для HTTP-запроса, стиль интерфейса соответствует `fastapi.Request` |
| `WebSocketConnection` | Обертка для WebSocket-соединения, дополнительно предоставляет хуки жизненного цикла |
| `WebSocketDisconnect` | Исключение разрыва WebSocket |
| `JsonResponse` / `TextResponse` / `HtmlResponse` | Семантические модели ответа JSON / текст / HTML |
| `RedirectResponse` / `FileResponse` / `StreamResponse` | Семантические модели ответа перенаправления / файла / потока |

> `WebSocketConnection` наследуется от `WebSocketConnectionBase`, с клиентским WebSocket (`ClientWebSocket`) разделяет одинаковые интерфейсы send/receive/iter/close. Клиентский и серверный WebSocket могут использовать одинаковый бизнес-логический код.
>
> Объекты запроса и WebSocket доступны через атрибут `.raw` для доступа к базовому оригинальному объекту; возврат оригинального `fastapi.Response` будет передан без изменений. Передача оригинальных объектов является **спасательной капсулой** (нестабильный контракт), бизнес-код должен в первую очередь использовать собственные абстрактные типы.

### Модели ответов (независимые от бэкенда)

Обработчики маршрутов могут напрямую возвращать собственные классы ответов ErisPulse (импортированные из корневого пакета), которые маршрутизатор переводит в текущий веб-стек; общие контракты не зависят от конкретных типов ответов веб-фреймворка. Все классы ответов используют общие поля `status_code` (по умолчанию 200), `headers` (`dict[str, str]`) и `media_type`.

| Класс ответа | Параметры конструктора | Описание |
|--------------|------------------------|----------|
| `JsonResponse` | `content, status_code=200, headers=None` | JSON-данные, по умолчанию `application/json` |
| `TextResponse` | `text, status_code=200, headers=None` | Простой текст, по умолчанию `text/plain` |
| `HtmlResponse` | `html, status_code=200, headers=None` | HTML-текст, по умолчанию `text/html` |
| `RedirectResponse` | `url, status_code=307, headers=None` | Перенаправление, по умолчанию 307 |
| `FileResponse` | `path, media_type=None, filename=None, headers=None` | Ответ с файлом, можно указать имя загрузки |
| `StreamResponse` | `stream, media_type=None, status_code=200, headers=None` | Потоковый ответ, синхронный/асинхронный итератор байтов |
| `HttpResponse` | `content, status_code=200, headers=None, media_type=None` | Базовый класс ответа с байтами (ErisPulse.Core.Bases.HttpResponse) |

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

> Код состояния, заголовки ответа и тип медиа при переводе границы сохраняются без изменений; `FileResponse` / `StreamResponse` реализуются текущим веб-стеком.

## Декораторы маршрутизации (рекомендуется)

### Формы регистрации: одинарный параметр (рекомендуется) и двойной параметр

Декораторы маршрутизации поддерживают две формы, **рекомендуется одинарный параметр** — аналогично триггерам команд и событий, пространство имен автоматически присваивается текущему модулю:

```python
from ErisPulse import router

# Одинарный параметр (рекомендуется): автоматически присваивается модуль/имя → фактический путь /имя_модуля/имя
@router.get("/hello")
async def hello():
    return {"ok": True}

# Одинарный WebSocket: @ws("chat") → /имя_модуля/chat
@router.ws("chat")
async def chat(ws):
    ...

# Двойной параметр: явно указать имя модуля (правила не меняются, используется при регистрации в модуле/инструментальном коде)
@router.get("другой_модуль", "/info")
async def get_info(request):
    return {"method": request.method, "path": str(request.url)}
```

> [!NOTE]
> Одинарная форма требует регистрации в контексте загрузки модуля/адаптера (контекст уже инжектирован фреймворком);
> Вызов вне контекста приведет к исключению `ValueError` и предложит явно передать имя модуля.

### HTTP-декораторы

```python
from ErisPulse import router, HttpRequest

# Можно явно указать абстрактный тип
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

> **Правила автоматической инъекции**: если первый параметр обработчика называется `request` или `req` и не имеет аннотации типа FastAPI, фреймворк автоматически инжектирует `HttpRequest`. Обработчики без параметров или с параметрами, не являющимися запросом, не затрагиваются.

#### Соглашение о возвращаемом ответе (2.10+)

Обработчик может возвращать собственный объект ответа, кортеж или вспомогательную функцию `respond()`, граница переводит:

```python
from ErisPulse import JsonResponse, TextResponse, respond

# Прямой возврат собственного объекта ответа (рекомендуется)
@router.get("/hello")
async def hello():
    return TextResponse("hello", status_code=200, headers={"X-Custom": "1"})

# Кортеж: по типу тела тело размещается в типе
@router.post("/login")
async def login(request):
    if not check_token(request):
        # str → текстовый ответ; bytes/bytearray → ответ с байтами; dict/list → JSON-ответ
        return "unauthorized", 401
    return {"user_id": 1}, 200, {"X-Request-Cost": "12ms"}

# respond() возвращает JsonResponse, message объединяется в тело dict
@router.get("/me")
async def me():
    return respond({"user_id": 1}, status_code=200, message="ok")
```

- **Кортеж**: `(body, status_code)` / `(body, status_code, headers)`; `str` → `TextResponse`, `bytes` / `bytearray` → `HttpResponse`, `dict` / `list` → `JsonResponse`, остальные типы обрабатываются как JSON
- **Простой возврат**: dict / str сохраняют поведение без изменений
- **Прямой пропуск**: возврат оригинального объекта `Response` текущего веб-стека пропускается без изменений, как **спасательная капсула** (нестабильный контракт, предпочтительно использовать собственные классы ответов)

Параметры пути / запроса можно использовать с аннотациями FastAPI (например, `item_id: int`, `page: int = 1`), промежуточное ПО см. в разделе [Маршрутизация промежуточного ПО](#маршрутизация-промежуточного-по).

### WebSocket-декораторы

```python
from ErisPulse import WebSocketConnection, WebSocketDisconnect

# Базовый WebSocket (одинарная форма)
@router.ws("ws")
async def websocket_handler(ws):
    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# WebSocket с хуками жизненного цикла
@router.ws("/ws/chat")
async def chat(ws: WebSocketConnection):
    @ws.on_disconnect
    async def on_disconnect(ws, reason="unknown"):
        print(f"Пользователь отключился: {reason}")

    @ws.on_error
    async def on_error(ws, error=""):
        print(f"Ошибка подключения: {error}")

    async for msg in ws.iter_text():
        await ws.send_text(f"Echo: {msg}")

# WebSocket с аутентификацией (токен читается из переменной окружения, не следует жестко кодировать в коде)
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

> **Внимание**: обработчики WebSocket и обработчики аутентификации также поддерживают автоматическую инъекцию. Нет необходимости аннотировать тип WebSocket для получения `WebSocketConnection`; только в экстренных случаях следует указывать тип WebSocket, рекомендуется всегда использовать абстрактные типы.

### Автоматическая регистрация подключений (пул подключений, 2.10+)

Подключения, созданные с помощью `@ws` / `@sse`, **по умолчанию автоматически регистрируются** в пуле подключений фреймворка (`track=False` отключает это):
внутри handler `ws.id` / `ws.join_group(...)` доступны, любые модули могут
`connections.list(namespace=...)` просматривать подключения модуля и транслировать в группы.
См. [Пул подключений и трансляция](connections.md).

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
    summary="Данные",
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

**Описание параметров:**

| Параметр | Описание | Значение по умолчанию |
|----------|----------|-----------------------|
| `module_name` | Имя модуля (обязательно) | - |
| `path` | Путь WebSocket | - |
| `handler` | Обработчик | - |
| `auth_handler` | Функция аутентификации, возвращает `False` приведет к автоматическому закрытию соединения | `None` |
| `auto_accept` | Автоматически ли `accept()` | `True` |

> **Рекомендуется**: использовать `auth_handler` для подтверждения подключения, а не отключать `auto_accept`. Только если вам нужно полностью контролировать процесс подключения, установите `auto_accept=False`.

## Хуки жизненного цикла WebSocket

`WebSocketConnection` предоставляет обратные вызовы при разрыве соединения и ошибке, без необходимости ручного try/catch:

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

## Промежуточное ПО маршрутизатора

Промежуточное ПО поддерживает сопоставление по шаблону glob:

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

Начиная с версии 2.7.0, каждый HTTP-запрос будет иметь уникальный идентификатор `X-Request-ID`, используемый для логирования / трассировки:

- **Правило генерации**: приоритетно использовать `X-Request-ID`, переданный клиентом (в распределенных трассировках); в противном случае генерировать UUID
- **Заголовок ответа**: ответ будет возвращать `X-Request-ID`, чтобы клиент мог сопоставить запрос с логами
- **События жизненного цикла**: в данных событий `server.request` и `server.response` добавлено поле `request_id`

```python
# В модуле слушать события запроса, сопоставляя request_id
@sdk.lifecycle.on("server.request")
async def on_request(data):
    print(f"[{data['request_id']}] {data['method']} {data['path']}")

@sdk.lifecycle.on("server.response")
async def on_response(data):
    print(f"[{data['request_id']}] -> {data['status_code']}")
```

Клиент может установить собственный ID для трассировки между сервисами:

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

Автоматически добавляются безопасные заголовки `X-Content-Type-Options`, `X-Frame-Options`, `X-XSS-Protection` и др.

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

Пути маршрутизации автоматически добавляют префикс имени модуля, чтобы избежать конфликтов:

```python
# Регистрация пути "/api" в модуле "my_module"
# Фактический путь: "/my_module/api"
router.register_http_route("my_module", "/api", handler)
```

> [!WARNING]
> Пути маршрутизации (включая префикс имени модуля) **чувствительны к регистру**. При регистрации имя модуля сохраняется в том же регистре, что и при фактическом пути: при регистрации модуля с именем `Test` и путем `/api` фактический путь будет `/Test/api`, запрос `/test/api` вернет 404.

## Системные маршруты

Маршрутизатор автоматически предоставляет следующие системные маршруты:

### Проверка работоспособности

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

Корневой маршрут `/` отображает страницу бренда ErisPulse, автоматически проверяет доступность Dashboard и добавляет кнопку входа.

## Кнопки главной страницы

Маршрутизатор позволяет внешним модулям регистрировать кнопки быстрого доступа на корневом маршруте `/`, чтобы пользователи могли быстро получить доступ к страницам управления модулей.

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
|----------|------|----------|------------|
| `name` | `str` / `dict` | Текст кнопки; при передаче словаря `{"i18n": "ключ", "default": "текст"}` используется локализация | Да |
| `url` | `str` | Адрес ссылки кнопки | Да |
| `icon_svg` | `str` | Необязательный SVG-иконка | Нет |

### Автоматическая регистрация Dashboard

При обнаружении доступности `sdk.Dashboard` маршрутизатор автоматически добавляет кнопку Dashboard в начало списка входа, без необходимости ручной регистрации.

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

`HttpRequest` помимо `method` / `query` / `headers` / `json` / `body` базовых свойств,
также предоставляет расширенные возможности (часто используются в промежуточном ПО аутентификации, длительных задачах с перерывом):

| Свойство / Метод | Описание |
|------------------|----------|
| `request.session` | Сессионный dict (требует поддержки промежуточного ПО сессий), сохраняется между запросами |
| `request.auth` | Информация об аутентификации (записывается промежуточным ПО аутентификации) |
| `request.user` | Объект текущего пользователя (записывается промежуточным ПО аутентификации) |
| `request.url_for(name, **params)` | Обратный маршрут: генерирует URL по имени маршрута |
| `await request.is_disconnected()` | Отключился ли клиент (используется для выхода из длительных задач SSE / опроса) |
| `request.raw` | Базовый объект запроса Starlette (спасательная капсула, см. примечание совместимости в следующем разделе) |

## Спасательная капсула: router.app и оригинальные ответы

`router.app` напрямую предоставляет экземпляр нижележащего приложения FastAPI (лениво создается, первый вызов загружает веб-стек и регистрирует основные маршруты), для покрытия сценариев, которые невозможно выразить с помощью декораторов — монтирование подприложений, глобальные промежуточные ПО, интеграция с текущей веб-экосистемой:

```python
from ErisPulse.Core import router

app = router.app
app.mount("/static", ...)  # Зависит от оригинальных возможностей FastAPI/Starlette
```

> [!WARNING]
> **Граница совместимости**: `router.app` и возврат оригинального `fastapi.Response` в обработчиках являются спасательной капсулой, а не стабильным контрактом — получается экземпляр текущего веб-стека (FastAPI/Starlette). Если фреймворк в будущем перейдет на реализацию нижележащего веба, код, зависящий от структуры `app` (порядок промежуточного ПО, специфические API Starlette) или оригинального ответа, столкнется с **разрушительными изменениями**. Предпочтительно использовать `@router.http` / `HttpRequest` и собственные классы ответов (`JsonResponse` / `TextResponse` и т.д.), а использование `app` и оригинальных ответов ограничить в отдельном адаптере модуля — при переходе достаточно изменить только одну точку.

## Лучшие практики

1. **Предпочтение абстрактных типов**: используйте `HttpRequest` / `WebSocketConnection` и собственные классы ответов (`JsonResponse` / `TextResponse` / `HtmlResponse` / `RedirectResponse` / `FileResponse` / `StreamResponse`), избегайте жесткой привязки к нижележащему фреймворку
2. **Использование автоматической инъекции**: первый параметр обработчика называется `request` или `req`, без каких-либо аннотаций типа FastAPI, получает `HttpRequest`
3. **Предпочтение одинарной формы**: в контексте загрузки модуля предпочтительна одинарная форма (автоматическое присвоение пространства имен); при регистрации в модуле/инструментальном коде явно передавайте имя модуля
4. **Использование группировки маршрутов**: для нескольких маршрутов одного модуля используйте `group()` для организации
5. **Рассмотрение безопасности**: реализуйте механизмы аутентификации и безопасные заголовки для чувствительных операций
6. **Разумное ограничение скорости**: установите ограничение скорости для частых интерфейсов
7. **Использование хуков жизненного цикла**: через `@ws.on_disconnect` / `@ws.on_error` обрабатывайте ошибки WebSocket, избегайте ручного try/catch
8. **Ограничение использования спасательной капсулы**: `router.app` / `request.raw` / прямой возврат оригинального ответа используются только тогда, когда абстрактный слой не может выразить, и зависимость ограничена одной точкой, чтобы снизить адаптацию при смене нижележащего фреймворка

## Связанные документы

- [Сетевой клиент](client.md) - Использование встроенного клиента для отправки запросов
- [Руководство по разработке модулей](../developer-guide/modules/getting-started.md) - Ознакомьтесь с регистрацией маршрутов модуля
- [Лучшие практики](../developer-guide/modules/best-practices.md) - Рекомендации по использованию маршрутов