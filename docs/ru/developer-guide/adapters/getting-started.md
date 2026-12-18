# Введение в разработку адаптеров

> [!TIP]
> **Когда следует читать эту статью**: это первая статья в пути разработки адаптеров (обязательно к прочтению). Здесь вы узнаете, как создать адаптер с нуля, поймете его границы ответственности и структуру проекта. Прочитав эту статью, вы можете перейти к [конвертеру событий](converter.md) и [подробному руководству по SendDSL](send-dsl.md).

После прочтения этой статьи вы получите минимально рабочий адаптер, способный принимать события и отправлять сообщения (основной класс + конвертер + Send), а также поймете, какова ответственность каждого компонента — все работы по подключению новой платформы начинаются здесь.

## Введение в адаптеры

### Что такое адаптер

Адаптер — это мост между ErisPulse и различными платформами сообщений, отвечающий за:

1. **Прямое преобразование**: получение событий платформы и преобразование их в стандартный формат OneBot12 (Converter)
2. **Обратное преобразование**: преобразование сегментов сообщения OneBot12 в вызовы API платформы (`Raw_ob12`)
3. Управление подключением к платформе (WebSocket/WebHook)
4. Предоставление унифицированного интерфейса отправки сообщений SendDSL

### Архитектура адаптера

```mermaid
flowchart LR
    subgraph receive["Прямое преобразование (прием)"]
        direction TB
        P1["Событие платформы"] --> C1["Converter.convert()"] --> O1["Событие OneBot12"] --> S1["Система событий"] --> M1["Обработка модуля"]
    end
    subgraph send["Обратное преобразование (отправка)"]
        direction TB
        M2["Модуль формирует сообщение"] --> R1["Send.Raw_ob12()"] --> N1["Вызов API платформы"] --> R2["Стандартный формат ответа"]
    end
```

## Структура каталогов

Стандартная структура пакета адаптера:

```
MyAdapter/
├── pyproject.toml          # Конфигурация проекта
├── README.md               # Описание проекта
├── LICENSE                 # Лицензия
└── MyAdapter/
    ├── __init__.py          # Входная точка пакета
    ├── Core.py               # Основной класс адаптера
    └── Converter.py          # Конвертер событий
```

## Быстрый старт

### 1. Создание проекта

Рекомендуется использовать шаблонный генератор для создания полного скелета (с pyproject, основным классом и конвертером):

```bash
# Стандартный проект (для публикации)
epsdk create adapter -n MyAdapter

# Локальный адаптер-плагин (не требует упаковки, можно просто поместить в каталог plugins/ для автоматической загрузки, см. раздел "Локальная разработка")
epsdk create adapter -n MyAdapter --local
```

Генератор по умолчанию создает скелет сервера WebSocket; при необходимости можно выбрать шаблон для другого типа подключения с помощью `--template` (генерируется готовый базовый класс, `start`/`shutdown` не нужно писать самостоятельно):

```bash
epsdk create adapter -n MyAdapter --template polling   # Тип HTTP-опроса (getUpdates)
epsdk create adapter -n MyAdapter --template webhook   # Тип HTTP-обратного вызова (платформа отправляет)
epsdk create adapter -n MyAdapter --template account   # Тип подключения по аккаунту (одно подключение на аккаунт)
```

> Различия между четырьмя типами подключения и минимальной реализацией базовых классов смотрите в [Основных концепциях адаптера - Базовые классы для типов подключения](core-concepts.md#连接模式半成品基类). Полные рабочие примеры смотрите в репозитории `examples/example-adapter-polling/`, `examples/example-adapter-webhook/` и `examples/example-adapter-account/`.

Также можно создать вручную:

```bash
mkdir MyAdapter && cd MyAdapter
```

### 2. Создание pyproject.toml

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "Адаптер для платформы MyAdapter"
readme = "README.md"
requires-python = ">=3.10"
license = { file = "LICENSE" }
authors = [ { name = "yourname", email = "your@mail.com" } ]

dependencies = [
    "ErisPulse>=2.4.0"  # ErisPulse уже включает aiohttp, обычно не нужно отдельно зависеть
]

[project.urls]
"homepage" = "https://github.com/yourname/MyAdapter"

[project.entry-points."erispulse.adapter"]
"MyAdapter" = "MyAdapter:MyAdapter"
```

### 3. Создание основного класса адаптера

Фреймворк предоставляет `ConfigClass` / `AccountConfigClass` для декларативного управления конфигурацией; адаптеру достаточно объявить класс конфигурации, чтобы фреймворк автоматически загрузил, проверил и сгенерировал шаблон конфигурации.

```python
# MyAdapter/Core.py
from dataclasses import dataclass, field
# Рекомендуемый импорт из корня (2.10+): часто используемые символы импортируются из корневого пакета, глубокие пути по-прежнему поддерживаются
from ErisPulse import BaseAdapter, BaseConfig

@dataclass
class MyAdapterConfig(BaseConfig):
    """Конфигурация MyAdapter"""
    api_endpoint: str = field(
        default="https://api.example.com",
        metadata={
            "description": {"i18n": "my_adapter.api_endpoint", "default": "Адрес API"},
            "required": False,
            "ui": {"widget": "text", "group": "connection", "order": 1},
        },
    )
    token: str = field(
        default="",
        metadata={
            "description": {"i18n": "my_adapter.token", "default": "Токен платформы"},
            "required": True,
            "secret": True,
            "ui": {"widget": "password", "group": "basic", "order": 2},
        },
    )

class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig  # Объявляем класс конфигурации, фреймворк автоматически управляет
    
    # Не нужно переопределять __init__! Фреймворк автоматически обрабатывает:
    # - self.sdk / self.logger автоматически устанавливаются
    # - self.cfg в реальном времени читает конфигурацию
    # - self.Send / self.Request автоматически инициализируются
    
    def _setup_converter(self):
        from .Converter import MyPlatformConverter
        return MyPlatformConverter()
```

> ⚠️ **О `__init__`**: в новой версии `BaseAdapter.__init__(self, sdk=None)` автоматически обрабатывает ссылку на SDK, инициализацию логгера и загрузку конфигурации. Большинству адаптеров **не нужно переопределять `__init__`**. Подробнее см. [Примечания по __init__](#init-注意事项).

> ⚠️ **О `super().__init__()`**: `BaseAdapter.__init__()` отвечает за создание фабрик Send и Request. Если забыть вызвать, все операции отправки сообщений и запросов будут вызывать `AttributeError`. Подробнее см. [Примечания по __init__](#init-注意事项).

### 4. Реализация обязательных методов

```python
class MyAdapter(BaseAdapter):
    # ... код __init__ ...
    
    async def start(self):
        """Запуск адаптера (обязательно реализовать)"""
        # Регистрация маршрута WebSocket или WebHook
        router.register_websocket(
            module_name="myplatform",
            path="/ws",
            handler=self._ws_handler
        )
        self.logger.info("Адаптер запущен")
    
    async def shutdown(self):
        """Остановка адаптера (обязательно реализовать)"""
        router.unregister_websocket(
            module_name="myplatform",
            path="/ws"
        )
        # Очистка подключений и ресурсов
        self.logger.info("Адаптер остановлен")
    
    async def call_api(self, endpoint: str, **params):
        """Вызов API платформы (обязательно реализовать)"""
        raise NotImplementedError("Необходимо реализовать call_api")
```

#### Отправка мета-событий

Адаптер должен активно отправлять мета-события, чтобы фреймворк отслеживал состояние онлайн бота. Для этого достаточно использовать `emit_meta()`:

```python
class MyAdapter(BaseAdapter):
    async def _ws_handler(self, websocket):
        bot_id = self._get_bot_id()

        # Бот в сети
        await self.emit_meta("connect", bot_id, user_name="MyBot")

        try:
            while True:
                data = await websocket.receive_text()
                event = self.convert(data)
                if event:
                    await self.adapter.emit(event)
        except WebSocketDisconnect:
            pass
        finally:
            # Бот в офлайн
            await self.emit_meta("disconnect", bot_id)
```

> Подробное управление состоянием бота и мета-события см. в [Рекомендациях по разработке адаптеров - Управление состоянием бота и мета-события](best-practices.md#bot-状态管理与-meta-事件).

### 5. Реализация класса Send

Декораторы `At`/`AtAll`/`Reply` уже реализованы в базовом классе SendDSL, адаптеру нужно только реализовать `Raw_ob12` и конкретные методы отправки.

Фреймворк предоставляет два важных вспомогательных метода:
- `self._apply_modifiers(message)` — автоматически объединяет декораторы At/AtAll/Reply в сегменты сообщения
- `self.send_context` — получает контекст отправки (тип цели, идентификатор цели, идентификатор аккаунта)

```python
import asyncio

class MyAdapter(BaseAdapter):
    # ... другие методы ...
    
    class Send(BaseAdapter.Send):

        def Raw_ob12(self, message, **kwargs):
            """
            Отправка сообщения в формате OneBot12 (обязательно реализовать)

            Используем _apply_modifiers для автоматического объединения состояния декораторов,
            используем send_context для получения контекста отправки.
            """
            async def _do_send():
                segments = self._apply_modifiers(message)
                return await self._adapter.call_api(
                    endpoint="/send_message",
                    message=segments,
                    **self.send_context,
                    **kwargs
                )
            return asyncio.create_task(_do_send())

        # Методы Text/Image/Voice/Video/File/Location уже унаследованы от базового класса SendDSL,
        # по умолчанию делегируют вызов Raw_ob12, повторная реализация не требуется.
        # При необходимости платформенного поведения можно переопределить отдельный метод:
        # def Text(self, text: str):
        #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

**Особенности реализации методов отправки медиа (Image/Video/File):**

- Базовый класс по умолчанию будет封装 `file` параметр в сегмент OneBot12 и передавать его в `Raw_ob12`, адаптер должен обработать загрузку/отправку в `Raw_ob12`
- Параметр `file` должен поддерживать как `bytes` бинарные данные, так и `str` URL
- При передаче URL нужно сначала скачать файл, а затем отправить на платформу
- Платформа обычно требует сначала вызвать загрузочный API для получения идентификатора файла, а затем вызвать API отправки

**Действия с файлами (upload_file / get_file) и ресурсы ep:**

- Внутренний класс Api наследует от базового класса `upload_file` / `get_file`: по умолчанию сначала прозрачно передает `call_api`, если адаптер возвращает `10002` (не поддерживаемое действие), то фреймворк использует базовый файловый бэкенд (`sdk.file`) для обработки — `upload_file` сохраняет и выдает `ep:<sha256>` file_id, `get_file` анализирует id с префиксом `ep:` (платформенный идентификатор не обрабатывается, остается прозрачным)
- При наличии собственных API для файлов адаптер переопределяет `Api.upload_file` / `Api.get_file` и сопоставляет их с API платформы; если нет, то не нужно реализовывать, будет использоваться прозрачный бэкенд с возвратом `10002`
- Параметр `file` в методах отправки медиа (Image/Voice/Video/File) поддерживает `ep:` идентификаторы файлов фреймворка: базовый класс после маппинга фреймворка приводит к локальному ресурсу и передает адаптеру для загрузки, адаптер обрабатывает только семантику загрузки платформы
- Получение вложений событий (event.get_files() / event.get_file()) будет анализировать медиа-сегменты как `ep:` ресурсы, см. [Введение в разработку модулей](../modules/getting-started.md)

**Метод `__getattr__` магический:**

- Реализация метода нечувствительна к регистру (Text/text/TEXT можно вызвать)
- Нedefinированные методы должны возвращать подсказку, а не ошибку

**Метод `Raw_ob12`:**

- Преобразует стандартный формат OneBot12 сообщения в формат платформы для отправки
- Использует `self._apply_modifiers(message)` для автоматической обработки декораторов At/AtAll/Reply
- Использует `**self.send_context` для передачи информации о цели и аккаунте

### 6. Реализация конвертера

```python
# MyAdapter/Converter.py
import time
import uuid

class MyPlatformConverter:
    def convert(self, raw_event):
        """Преобразует событие платформы в стандартный формат OneBot12"""
        if not isinstance(raw_event, dict):
            return None
        
        onebot_event = {
            "id": str(raw_event.get("event_id", uuid.uuid4())),
            "time": int(time.time()),
            "type": self._convert_event_type(raw_event.get("type")),
            "detail_type": self._convert_detail_type(raw_event),
            "platform": "myplatform",
            "self": {
                "platform": "myplatform",
                "user_id": str(raw_event.get("bot_id", ""))
            },
            "myplatform_raw": raw_event,
            "myplatform_raw_type": raw_event.get("type", "")
        }
        
        return onebot_event
    
    def _convert_event_type(self, event_type):
        """Преобразует тип события"""
        type_map = {
            "message": "message",
            "notice": "notice"
        }
        return type_map.get(event_type, "unknown")
    
    def _convert_detail_type(self, raw_event):
        """Преобразует подробный тип"""
        return "private"  # Упрощённый пример
```

### 7. Реализация класса Request (операции запроса)

Если ваша платформа поддерживает запросы от друзей, приглашения в группы и т.д., которые требуют решения бота, можно реализовать внутренний класс Request:

```python
from ErisPulse import BaseAdapter, RequestDSL

class MyAdapter(BaseAdapter):
    # ... Send и другие методы ...

    class Request(RequestDSL):
        """Реализация операций запроса (запросы от друзей, приглашения в группы и т.д.)"""

        # Публичные методы accept()/reject() предоставляются базовым классом (шлюз авторизации + упаковка задачи),
        # адаптер переопределяет только _do_accept / _do_reject, возвращая стандартный словарь ответа
        async def _do_accept(self, **kwargs) -> dict:
            """Принять запрос"""
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=True,
                **kwargs,
            )
            return {
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }

        async def _do_reject(self, **kwargs) -> dict:
            """Отклонить запрос (аналогично _do_accept: approve=False)"""
            result = await self._adapter.call_api(
                endpoint="/set_request",
                request_id=self._request_id,
                account_id=self.request_context.get("account_id"),
                approve=False,
                **kwargs,
            )
            return {
                "status": "ok" if result.get("code") == 0 else "failed",
                "retcode": result.get("code", 0),
                "data": None,
                "message_id": "",
                "message": result.get("message", ""),
            }
```

Использование модулями:

```python
from ErisPulse import request

@request.on_friend_request()
async def handle_friend_request(event):
    # Через удобный метод Event
    await event.approve()
    # Или через адаптер напрямую
    await adapter.myplatform.Request("req_id").accept()
```

> Если платформа не поддерживает операции запроса, можно не реализовывать внутренний класс Request. Базовый класс по умолчанию возвращает `retcode=10002` (не поддерживаемая операция). Подробнее см. [Спецификация операций запроса](../../standards/request-action-spec.md).

### 8. Создание входной точки пакета

```python
# MyAdapter/__init__.py
from .Core import MyAdapter
```

## Локальная разработка (без упаковки)

Как и модули, адаптеры можно размещать в локальном каталоге плагинов (по умолчанию `plugins/`, можно настроить через `ErisPulse.framework.plugins_dir`) и разрабатывать без `pip install -e .`:

```bash
# Генерация локального адаптера-плагина
epsdk create adapter -n MyAdapter --local
# Структура:
# plugins/
# └── MyAdapter/
#     ├── __init__.py
#     ├── Core.py
#     └── Converter.py
```

При запуске фреймворк автоматически сканирует каталог плагинов и загружает адаптеры (так же, как и адаптеры из entry-point пакетов: включение, объявление конфигурации, горячая перезагрузка, очистка при выгрузке):

- **Правила идентификации**: пакетный каталог (с `__init__.py`) или одиночный `.py` файл; приоритет отдается классу с именем `Main`, иначе первому подклассу `BaseAdapter` / `BaseModule` в плагине
- **Перекрытие по имени**: при одинаковом имени локальный плагин имеет приоритет над пакетом из PyPI (удобно для отладки)
- **Горячая перезагрузка**: мониторинг каталога плагинов с включенной `sdk.enable_plugin_hot_reload()` также охватывает адаптеры; горячая перезагрузка кода адаптера доступна с версии 2.11: `await sdk.adapter.reload("platform_name")` или `await sdk.reload_adapter("platform_name")` (предварительная проверка синтаксиса → очистка и выгрузка → очистка кэша и повторный импорт → повторная регистрация и запуск, при ошибке автоматическая откатка; подробнее см. [Обзор архитектуры](../../architecture.md))

### От локального плагина к публикации

После локальной проверки используйте `pack` подкоманду, чтобы преобразовать плагин в публичный стандартный проект (интерактивный выбор плагина, дополнение метаинформации, генерация pyproject с entry-point):

```bash
epsdk create pack
# Выбор плагина в каталоге → Ввод имени проекта/описания/автора → Генерация каталога MyAdapter/
cd MyAdapter
pip install -e .   # Преобразование в стандартный пакет; затем следуйте процессу публикации на PyPI
```

> **Примечание**: после преобразования рекомендуется удалить исходный файл из `plugins/`, чтобы избежать повторной загрузки локального плагина и пакета (при одинаковом имени локальный плагин имеет приоритет, что может создать ложное ощущение, что пакет заработал).

## Зависимости (опционально, 2.8.0+)

Адаптер может объявить зависимости от других адаптеров или модулей для обеспечения взаимодействия и опциональных функций:

```python
from typing import ClassVar

class MyAdapter(BaseAdapter):
    # Жёсткая зависимость: если отсутствует, запуск пропускается (предупреждение + status=skipped-dependency событие)
    depends: ClassVar[dict] = {
        "adapters": ["onebot11"],   # Зависимые адаптеры (по названию платформы)
        "modules": ["TranslateEngine"],  # Зависимые модули (по зарегистрированному имени)
    }
    # Опциональная зависимость: если отсутствует, запуск не влияет; при загрузке/выгрузке модуля вызывается обратный вызов (опциональная функция)
    optional_modules: ClassVar[list] = ["TranslateEngine"]
```

- **Порядок запуска**: адаптер, объявивший жёсткую зависимость от модуля, будет запущен **после инициализации модуля**
- **Обратные вызовы для опциональных зависимостей**: вызывается `on_dependency_ready(module_name)` при готовности модуля опциональной зависимости; вызывается `on_dependency_lost(module_name)` при выгрузке модуля (по умолчанию пустой метод, можно переопределить) — переопределение для поздней загрузки и горячей перезагрузки:

```python
async def on_dependency_ready(self, module_name):
    """Опциональный модуль готов: включить соответствующую опциональную функцию"""
    if module_name == "TranslateEngine":
        self._translate = self.sdk.TranslateEngine

async def on_dependency_lost(self, module_name):
    """Опциональный модуль отсутствует: понизить функциональность"""
    if module_name == "TranslateEngine":
        self._translate = None
```

> [!NOTE]
> Эта функция требует ErisPulse **2.8.0+**.

## `__init__` 注意ы

В адаптерах есть три уровня, где может потребоваться переопределение `__init__`. Ниже приведены правильные подходы для каждого уровня.

### 1. Уровень BaseAdapter (в большинстве случаев не нужно переопределять)

`BaseAdapter.__init__(self, sdk=None)` отвечает за создание фабрики `Send` / `Request` и автоматически выполняет следующие действия:

- Принимает параметр `sdk` и устанавливает `self.sdk`, `self.logger`
- Если объявлен `ConfigClass`, можно получить доступ к глобальной конфигурации через `self.cfg`
- Если объявлен `AccountConfigClass`, можно получить доступ к конфигурации нескольких аккаунтов через `self.accounts`

**В большинстве случаев переопределять `__init__` не нужно** — достаточно просто объявить `ConfigClass`:

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig  # После объявления конфигурация будет автоматически управляться фреймворком
    
    async def start(self):
        cfg = self.cfg  # Типобезопасное чтение в реальном времени
        ...
```

Если действительно нужно настроить инициализацию, вызовите `super().__init__(sdk)`:

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # Передайте sdk
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

### 2. Внутренний класс Send (в большинстве случаев не нужно переопределять)

`SendDSL.__init__` отвечает за передачу состояния в цепочке вызовов (тип цели, идентификатор цели, аккаунт и т.д.). **В большинстве случаев вам нужно переопределять только методы** (`Raw_ob12`, `Text` и т.д.), а не `__init__`.

Если всё же нужно переопределить (например, для инициализации платформенно-специфичного состояния), **обязательно передайте все параметры**:

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        # Параметры: adapter, target_type, target_id, account_id
        def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
            super().__init__(adapter, target_type, target_id, account_id)  # ← Обязательно передайте
            self._my_state = None  # Инициализация платформенно-специфичного состояния
```

**Почему обязательно нужно передавать?** Каждый шаг цепочки вызовов создаёт новый экземпляр через `self.__class__(...)`:

```python
adapter.Send.To("user", "123")               # → Send(adapter, "user", "123", None)
adapter.Send.To("user", "123").Using("bot1")  # → Send(adapter, "user", "123", "bot1")
```

Если сигнатура `__init__` не совпадает или не вызывается `super()`, цепочка вызовов будет прервана.

### 3. Внутренний класс Request (в большинстве случаев не нужно переопределять)

Аналогично Send. Параметры: `adapter`, `request_id`, `account_id`:

```python
class MyAdapter(BaseAdapter):
    class Request(RequestDSL):
        # Параметры: adapter, request_id, account_id
        def __init__(self, adapter, request_id=None, account_id=None):
            super().__init__(adapter, request_id, account_id)  # ← Обязательно передайте
            self._my_state = None  # Инициализация платформенно-специфичного состояния
```

### Сводка

| Уровень | Когда переопределять | Что обязательно сделать |
|------|------------|-----------|
| **BaseAdapter** | Когда нужно настроить логику инициализации | `super().__init__(sdk)` (передайте параметр sdk) |
| **Send внутренний класс** | Когда нужно инициализировать состояние, связанное с отправкой | `super().__init__(adapter, target_type, target_id, account_id)` |
| **Request внутренний класс** | Когда нужно инициализировать состояние, связанное с запросом | `super().__init__(adapter, request_id, account_id)` |
| Все три уровня | В большинстве случаев | **Просто объявите ConfigClass, не трогайте `__init__`** |

### 9. Информация о подключении и обнаружение маршрутов

После регистрации маршрутов адаптером фреймворк сохраняет всю информацию о маршрутах. Пользователи могут получить доступ к информации о подключении адаптера с помощью следующих API:

```python
from ErisPulse import sdk

# Получить полную информацию о подключении адаптера
info = sdk.adapter.get_connection_info("myplatform")
# {
#   "platform": "myplatform",
#   "status": "started",
#   "connection": {
#     "base_url": "http://localhost:8080",
#     "http_routes": [
#       {"path": "/myplatform/webhook", "method": "POST",
#        "url": "http://localhost:8080/myplatform/webhook"}
#     ],
#     "websocket_routes": [
#       {"path": "/myplatform/ws",
#        "url": "ws://localhost:8080/myplatform/ws"}
#     ]
#   }
# }

# Получить список всех пространств имён (адаптеров/модулей) с маршрутизацией
namespaces = sdk.router.list_namespaces()
# {"myplatform": {"http": ["/myplatform/webhook"], "websocket": ["/myplatform/ws"]}}

# Получить полные URL-адреса подключения для пространства имён
urls = sdk.router.get_module_urls("myplatform")
# {"base_url": "http://localhost:8080", "http": [...], "websocket": [...]}

# Получить подробную информацию о маршрутах для пространства имён
routes = sdk.router.get_module_routes("myplatform")
# {"http": [{"path": "/myplatform/webhook", "methods": ["POST"]}],
#  "websocket": [{"path": "/myplatform/ws", "auth": false}]}
```

> **Примечание:** `get_connection_info()` возвращает информацию, удобную для отображения пользователю (например, веб-интерфейсу), чтобы помочь настроить адреса обратного вызова или WebSocket на стороне платформы. При регистрации маршрута `module_name` должен полностью совпадать с именем платформы, зарегистрированной в ErisPulse, иначе обнаружение маршрутов не будет корректно сопоставлено.

### 10. Поддержка SSE (Server-Sent Events)

ErisPulse имеет встроенную поддержку SSE, независимую от сервера. Модули и адаптеры могут зарегистрировать конечные точки SSE с помощью `@sdk.router.sse()`.

#### Основное использование

```python
import asyncio
from ErisPulse import sdk

@sdk.router.sse("MyModule", "/events")
async def event_stream(sse):
    """Отправка событий SSE"""
    count = 0
    while not sse.closed:
        await sse.send({"count": count}, event="update")
        count += 1
        await asyncio.sleep(1)
```

#### Использование параметров запроса

Обработчик может объявить параметр `request`, чтобы получить доступ к информации о клиентском запросе:

```python
@sdk.router.sse("MyModule", "/events")
async def event_stream(request, sse):
    token = request.query_params.get("token")
    if not validate_token(token):
        await sse.close()
        return

    while not sse.closed:
        data = await fetch_data(token)
        await sse.send(data)
        await asyncio.sleep(5)
```

#### API SseEmitter

| Метод | Описание |
|------|------|
| `sse.send(data, event=None, id=None, retry=None)` | Отправка события SSE. Если data не является строкой, он автоматически сериализуется в JSON |
| `sse.close()` | Безопасное закрытие соединения SSE (безопасный вызов, можно вызывать несколько раз) |
| `sse.closed` | Указывает, закрыто ли соединение |
| `sse.request` | Абстракция запроса клиента `HttpRequest` (можно читать query params, headers; если не предоставлен, равен `None`) |

#### Использование в RouteGroup

```python
api = sdk.router.group("MyModule", "/api", version="1")

@api.sse("/events")
async def events(sse):
    await sse.send({"msg": "hello"})
```

#### Обнаружение маршрутов

Маршруты SSE автоматически появляются в API обнаружения маршрутов:

```python
# list_namespaces будет содержать ключ "sse"
sdk.router.list_namespaces()
# {"MyModule": {"http": [...], "websocket": [...], "sse": ["/MyModule/events"]}}

# get_module_routes будет помечать streaming: true
sdk.router.get_module_routes("MyModule")
# {"http": [...], "websocket": [...], "sse": [{"path": "/MyModule/events", "streaming": true}]}

# get_module_urls будет генерировать полный URL
sdk.router.get_module_urls("MyModule")
# {"sse": [{"path": "/MyModule/events", "url": "http://localhost:8080/MyModule/events"}]}
```

> **Дизайн, независимый от сервера**: `SseEmitter` использует обратные вызовы для декомпозиции с нижележащими HTTP-фреймворками. Фреймворк предоставляет `register_sse()` и декоратор `@sse` в качестве единого входа для регистрации, адаптеры не обязаны напрямую зависеть от какого-либо нижележащего HTTP-фреймворка, чтобы реализовать конечные точки SSE.

## Далее

### Завершение трех основных компонентов адаптера

- [Конвертер событий](converter.md) - реализация преобразования событий платформы в стандартный формат OneBot12 и распространённые ошибки
- [Подробное руководство по SendDSL](send-dsl.md) - цепочка отправки сообщений, методы-декораторы и правила отправки
- [Основные концепции адаптера](core-concepts.md) - механизм BaseAdapter / жизненный цикл / многоаккаунтность

### После запуска скелета

- [Рекомендации по разработке адаптеров](best-practices.md) - инженерное завершение обработки ошибок, повторных подключений, таймаутов
- [Руководство по публикации и магазину модулей](../publishing.md) - публикация на PyPI и в магазин модулей