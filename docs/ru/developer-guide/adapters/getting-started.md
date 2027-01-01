# Введение в разработку адаптеров

> [!TIP]
> **Когда читать это**: это вводная статья по разработке адаптеров (обязательно прочитайте). От нуля до создания адаптера, понимание границ ответственности адаптера и структуры проекта — все это здесь; после прочтения переходите к [конвертеру событий](converter.md) и [подробному руководству по SendDSL](send-dsl.md).

Следуя этой статье, вы получите минимально рабочий адаптер, способный принимать события и отправлять сообщения (основной класс + конвертер + Send), и четко поймете, какова ответственность каждого компонента — вся работа по подключению новой платформы начинается здесь.

## Введение в адаптеры

### Что такое адаптер?

Адаптер — это мост между ErisPulse и различными платформами сообщений, отвечающий за:

1. **Прямое преобразование**: получение событий платформы и их преобразование в стандартный формат OneBot12 (Converter)
2. **Обратное преобразование**: преобразование сегментов сообщений OneBot12 в вызовы API платформы (`Raw_ob12`)
3. Управление подключением к платформе (WebSocket/WebHook)
4. Предоставление унифицированного интерфейса отправки сообщений SendDSL

### Архитектура адаптера

```mermaid
flowchart LR
    subgraph receive["Прямое преобразование (прием)"]
        direction TB
        P1["Событие платформы"] --> C1["Converter.convert()"] --> O1["Событие в формате OneBot12"] --> S1["Система событий"] --> M1["Модуль обработки"]
    end
    subgraph send["Обратное преобразование (отправка)"]
        direction TB
        M2["Модуль строит сообщение"] --> R1["Send.Raw_ob12()"] --> N1["Вызов API платформы"] --> R2["Стандартный формат ответа"]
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
    ├── __init__.py          # Точка входа пакета
    ├── Core.py               # Основной класс адаптера
    └── Converter.py          # Конвертер событий
```

## Быстрый старт

### 1. Создание проекта

Рекомендуется использовать шаблон для генерации полной структуры (с pyproject, основным классом и конвертером):

```bash
# Стандартный проект (для публикации)
epsdk create adapter -n MyAdapter

# Локальный адаптер-плагин (не требует упаковки, достаточно поместить в папку plugins для автоматической загрузки, см. ниже "Локальная разработка")
epsdk create adapter -n MyAdapter --local
```

Шаблон по умолчанию генерирует костяк сервера WebSocket; если тип подключения к платформе отличается, используйте `--template` для выбора шаблона режима связи (генерируется готовый базовый класс, `start`/`shutdown` не нужно реализовывать самостоятельно):

```bash
epsdk create adapter -n MyAdapter --template polling   # Тип HTTP-опроса (getUpdates-запрос)
epsdk create adapter -n MyAdapter --template webhook   # Тип HTTP-вебхука (платформа отправляет события)
epsdk create adapter -n MyAdapter --template account   # Тип подключения по аккаунту (одно подключение на аккаунт)
```

> Различия между четырьмя режимами подключения и минимальная реализация базовых классов для режимов связи см. в [Основных концепциях адаптера - Базовые классы для режимов подключения](core-concepts.md#连接模式半成品基类). Полные рабочие примеры смотрите в репозитории `examples/example-adapter-polling/`, `examples/example-adapter-webhook/` и `examples/example-adapter-account/`.

Также можно создать вручную:

```bash
mkdir MyAdapter && cd MyAdapter
```

### 2. Создание pyproject.toml

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "Адаптер MyAdapter для платформы"
readme = "README.md"
requires-python = ">=3.11"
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

Рамка предоставляет `ConfigClass` / `AccountConfigClass` для декларативного управления конфигурацией; адаптеру нужно только объявить класс конфигурации, и рамка автоматически загрузит, проверит и сгенерирует шаблон конфигурации.

```python
# MyAdapter/Core.py
from dataclasses import dataclass, field
# Рекомендуемый импорт с корня (2.10+): часто используемые символы импортируются напрямую из корневого пакета, глубокие пути по-прежнему совместимы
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
    ConfigClass = MyAdapterConfig  # Объявляем класс конфигурации, рамка автоматически управляет
    
    # Не нужно переопределять __init__! Рамка автоматически обрабатывает:
    # - self.sdk / self.logger автоматически устанавливаются
    # - self.cfg в реальном времени читает конфигурацию
    # - self.Send / self.Request автоматически инициализируются
    
    def _setup_converter(self):
        from .Converter import MyPlatformConverter
        return MyPlatformConverter()
```

> ⚠️ **О `__init__`**: в новой версии `BaseAdapter.__init__(self, sdk=None)` автоматически обрабатывает ссылку на SDK, инициализацию логирования и загрузку конфигурации. Большинству адаптеров **не нужно переопределять `__init__`**. Подробнее см. [Примечания по __init__](#init-注意事项).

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
        # Очистка соединений и ресурсов
        self.logger.info("Адаптер остановлен")
    
    async def call_api(self, endpoint: str, **params):
        """Вызов API платформы (обязательно реализовать)"""
        raise NotImplementedError("Необходимо реализовать call_api")
```

#### Отправка мета-событий

Адаптер должен активно отправлять мета-события, чтобы рамка отслеживала состояние онлайн бота. Это можно сделать одной строкой с помощью `emit_meta()`:

```python
class MyAdapter(BaseAdapter):
    async def _ws_handler(self, websocket):
        bot_id = self.platform  # Имя платформы, зарегистрированное как идентификатор бота

        # Бот в сети
        await self.emit_meta("connect", bot_id, user_name="MyBot")

        try:
            while True:
                data = await websocket.receive_text()
                event = self.convert(data)
                if event:
                    await self.emit_event(event)
        except WebSocketDisconnect:
            pass
        finally:
            # Бот вышел из сети
            await self.emit_meta("disconnect", bot_id)
```

> Подробное управление состоянием бота и описание мета-событий см. в [Лучших практиках адаптера - Управление состоянием бота](best-practices.md#bot-状态管理与-meta-事件).

### 5. Реализация класса Send

Декораторы `At`/`AtAll`/`Reply` уже реализованы в базовом классе SendDSL; адаптеру нужно только реализовать `Raw_ob12` и конкретные методы отправки.

Рамка предоставляет два ключевых вспомогательных метода:
- `self._apply_modifiers(message)` — автоматически объединяет декораторы At/AtAll/Reply в сегменты сообщения
- `self.send_context` — получает словарь контекста отправки (`target_type`, `target_id`, `account_id`)

```python
import asyncio

class MyAdapter(BaseAdapter):
    # ... другие методы ...
    
    class Send(BaseAdapter.Send):

        def Raw_ob12(self, message, **kwargs):
            """
            Отправка сообщения в формате OneBot12 (обязательно реализовать)

            Использует _apply_modifiers для автоматического объединения состояния декораторов,
            использует send_context для получения контекста отправки.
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

        # Методы Text/Image/Voice/Video/File уже унаследованы от базового класса SendDSL,
        # по умолчанию делегируют вызов Raw_ob12, повторная реализация не требуется.
        # Если нужна платформенно-специфическая логика, можно перегрузить отдельные методы:
        # def Text(self, text: str):
        #     return self.Raw_ob12([{"type": "text", "data": {"text": text}}])
```

**Особенности реализации методов отправки медиа (Image/Video/File):**

- Базовый класс по умолчанию помещает параметр `file` в сегменты OneBot12 и передает их в `Raw_ob12`, адаптер должен обрабатывать загрузку/отправку в `Raw_ob12`
- Параметр `file` должен поддерживать как `bytes` (бинарные данные), так и `str` (URL)
- При передаче URL нужно сначала загрузить файл, а затем отправить на платформу
- Платформа обычно требует сначала вызвать интерфейс загрузки, чтобы получить идентификатор файла, а затем вызвать интерфейс отправки

**Файловые действия (upload_file / get_file) и ресурсы ep:**

- Внутренний класс Api наследует методы базового класса `upload_file` / `get_file`: по умолчанию прозрачно передает `call_api`, при возврате `10002` (не поддерживаемое действие) от платформы используется базовый файловый бэкенд (sdk.file) — `upload_file` сохраняет и выдает `ep:<sha256>` file_id, `get_file` анализирует `ep:` префикс id (платформенно-специфичный id не поддерживается, остается прозрачным)
- Если платформа имеет собственные файловые интерфейсы, переопределите `Api.upload_file` / `Api.get_file` и отобразите их на API платформы; если нет, не нужно реализовывать, будет использоваться `10002` прозрачный бэкенд
- Методы отправки медиа (Image/Voice/Video/File) с параметром `file` поддерживают `ep:` идентификаторы файлов от рамки: базовый класс после сопоставления файлов рамки приводит к локальным ресурсам и передает адаптеру для загрузки, адаптер должен обрабатывать семантику загрузки на платформе
- Прямое получение вложений событий (event.get_files() / event.get_file()) анализирует сегменты медиа как `ep:` ресурсы, см. [Введение в разработку модулей](../modules/getting-started.md)

**Метод `__getattr__`:**

- Реализует методы независимо от регистра (Text, text, TEXT вызываются одинаково)
- Неопределенные методы должны возвращать информационное сообщение, а не вызывать ошибку

**Метод `Raw_ob12`:**

- Преобразует стандартный формат OneBot12 сообщения в формат платформы и отправляет
- Использует `self._apply_modifiers(message)` для автоматической обработки декораторов At/AtAll/Reply
- Использует `**self.send_context` для передачи информации о цели отправки и учетной записи

### 6. Реализация конвертера

```python
# MyAdapter/Converter.py
import time
import uuid

class MyPlatformConverter:
    def convert(self, raw_event):
        """Преобразование платформенного события в стандартный формат OneBot12"""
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
        """Преобразование типа события"""
        type_map = {
            "message": "message",
            "notice": "notice"
        }
        return type_map.get(event_type, "unknown")
    
    def _convert_detail_type(self, raw_event):
        """Преобразование детального типа"""
        return "private"  # Упрощенный пример
```

### 7. Реализация класса Request (операции запроса)

Если ваша платформа поддерживает запросы от друзей, приглашения в группы и т.д., которые требуют решения от бота, можно реализовать внутренний класс Request:

```python
from ErisPulse import BaseAdapter, RequestDSL

class MyAdapter(BaseAdapter):
    # ... Send и другие методы ...

    class Request(RequestDSL):
        """Реализация операций запроса (запросы от друзей, приглашения в группы и т.д.)"""

        # Публичные входные точки accept()/reject() предоставляются базовым классом (защита прав доступа + обертка задач),
        # адаптер должен переопределить _do_accept / _do_reject, возвращая стандартный словарь ответа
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

Способ использования модулями:

```python
from ErisPulse import request

@request.on_friend_request()
async def handle_friend_request(event):
    # Через удобный метод события
    await event.approve()
    # Или через адаптер напрямую
    await adapter.myplatform.Request("req_id").accept()
```

> Если платформа не поддерживает операции запроса, можно не реализовывать внутренний класс Request. Базовый класс по умолчанию возвращает `retcode=10002` (не поддерживаемая операция). Подробнее см. [Спецификация операций запроса](../../standards/request-action-spec.md).

### 8. Создание точки входа пакета

```python
# MyAdapter/__init__.py
from .Core import MyAdapter
```

## Локальная разработка (без упаковки)

Как и модули, адаптеры можно размещать в локальной директории плагинов (по умолчанию `plugins/`, можно настроить через `ErisPulse.framework.plugins_dir`), чтобы разрабатывать без `pip install -e .`:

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

При запуске рамки автоматически сканирует директорию плагинов и загружает в ней модули и адаптеры (все равно как entry-point пакеты: включение, объявление конфигурации, горячая перезагрузка, очистка при удалении — все одинаково):

- **Правила распознавания**: пакетная директория (с `__init__.py`) или одиночный `.py` файл; приоритет отдаётся классу с именем `Main`, иначе берётся первый подкласс `BaseAdapter` / `BaseModule` в плагине
- **Приоритет при совпадении имён**: локальный плагин имеет приоритет над пакетом PyPI с тем же именем (удобно для отладки)
- **Горячая перезагрузка**: `sdk.enable_plugin_hot_reload()` включает мониторинг директории плагинов и перезагрузку адаптеров при изменении кода (с 2.11 поддерживается горячая перезагрузка адаптеров: `await sdk.adapter.reload("platform_name")` или `await sdk.reload_adapter("platform_name")` — проверка синтаксиса → очистка → перезагрузка → повторная регистрация → запуск, при ошибке автоматический откат; подробнее см. [Обзор архитектуры](../../architecture.md))

### От локального плагина к публикации

После локальной проверки используйте подкоманду `pack` для быстрой конвертации плагина в стандартный проект (интерактивный выбор плагина, дополнение метаинформации, генерация pyproject с entry-point):

```bash
epsdk create pack
# Выбор плагина из директории плагинов → Ввод имени проекта/описания/автора → Генерация каталога MyAdapter/
cd MyAdapter
pip install -e .   # Преобразование в стандартный пакет; затем следуйте инструкциям публикации на PyPI
```

> **Совет**: после конвертации рекомендуется удалить оригинальный файл из `plugins/`, чтобы избежать повторной загрузки локального плагина и пакета (они имеют одинаковое имя, локальный плагин имеет приоритет, что может ввести в заблуждение, что пакет активен).

## Объявление зависимостей (опционально, 2.8.0+)

Адаптер может объявлять зависимости от других адаптеров или модулей, чтобы обеспечить взаимодействие и опциональные функции:

```python
from typing import ClassVar

class MyAdapter(BaseAdapter):
    # Жёсткая зависимость: отсутствие приводит к пропуску запуска (предупреждение + статус=skipped-dependency)
    depends: ClassVar[dict] = {
        "adapters": ["onebot11"],   # Зависимые адаптеры (по названию платформы)
        "modules": ["TranslateEngine"],  # Зависимые модули (по зарегистрированному имени)
    }
    # Опциональная зависимость: отсутствие не влияет на запуск; модуль получает обратный вызов при загрузке/выгрузке (опциональный режим функций)
    optional_modules: ClassVar[list] = ["TranslateEngine"]
```

- **Порядок запуска**: адаптеры, объявившие жёсткую зависимость от модуля, **запускаются после инициализации модуля**
- **Обратный вызов по опциональной зависимости**: `optional_modules` (или жёсткая зависимость от модуля) вызывает `on_dependency_ready(module_name)` при загрузке модуля; вызывает `on_dependency_lost(module_name)` при выгрузке модуля (по умолчанию пустой метод, можно переопределить) — переопределение для сценариев поздней загрузки и горячей перезагрузки:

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

## Примечания по `__init__`

В разработке адаптеров есть три уровня, где может потребоваться переопределение `__init__`. Ниже приведены правильные подходы для каждого уровня.

### 1. Уровень BaseAdapter (в большинстве случаев не нужно переопределять)

`BaseAdapter.__init__(self, sdk=None)` отвечает за создание фабрик Send / Request и автоматически выполняет следующие действия:

- Принимает параметр `sdk` и устанавливает `self.sdk`, `self.logger`
- Если объявлена `ConfigClass`, через `self.cfg` можно читать глобальную конфигурацию в реальном времени
- Если объявлена `AccountConfigClass`, через `self.accounts` можно читать конфигурацию нескольких аккаунтов в реальном времени

**В большинстве случаев не нужно переопределять `__init__`**, достаточно объявить `ConfigClass`:

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig  # Объявлено, рамка автоматически управляет конфигурацией
    
    async def start(self):
        cfg = self.cfg  # Типобезопасно, читается в реальном времени
        ...
```

Если действительно нужно пользовательскую инициализацию, вызовите `super().__init__(sdk)`:

```python
class MyAdapter(BaseAdapter):
    ConfigClass = MyAdapterConfig
    
    def __init__(self, sdk=None):
        super().__init__(sdk)  # Передать sdk
        self.converter = self._setup_converter()
        self.convert = self.converter.convert
```

### 2. Внутренний класс Send (в большинстве случаев не нужно переопределять)

`SendDSL.__init__` отвечает за передачу состояния в цепочке вызовов (тип цели, ID цели, аккаунт). **В большинстве случаев вам нужно переопределять только методы** (`Raw_ob12`, `Text` и т.д.), а не `__init__`.

Если действительно нужно (например, инициализация платформенно-специфического состояния), **обязательно передайте все параметры**:

```python
class MyAdapter(BaseAdapter):
    class Send(BaseAdapter.Send):
        # Параметры: adapter, target_type, target_id, account_id
        def __init__(self, adapter, target_type=None, target_id=None, account_id=None):
            super().__init__(adapter, target_type, target_id, account_id)  # ← Обязательно передать
            self._my_state = None  # Инициализация платформенно-специфического состояния
```

**Почему обязательно передавать?** Цепочка вызовов в каждом шаге создает новый экземпляр с помощью `self.__class__(...)`:

```python
adapter.Send.To("user", "123")               # → Send(adapter, "user", "123", None)
adapter.Send.To("user", "123").Using("bot1")  # → Send(adapter, "user", "123", "bot1")
```

Если подпись `__init__` не совпадает или не вызван `super()`, цепочка вызовов прервется.

### 3. Внутренний класс Request (в большинстве случаев не нужно переопределять)

То же самое, что и Send. Параметры: `adapter`, `request_id`, `account_id`:

```python
class MyAdapter(BaseAdapter):
    class Request(RequestDSL):
        # Параметры: adapter, request_id, account_id
        def __init__(self, adapter, request_id=None, account_id=None):
            super().__init__(adapter, request_id, account_id)  # ← Обязательно передать
            self._my_state = None  # Инициализация платформенно-специфического состояния
```

### Сводка

| Уровень | Когда переопределять | Обязательные действия |
|------|------------|-----------|
| **BaseAdapter** | При необходимости пользовательской логики инициализации | `super().__init__(sdk)` (передать параметр sdk) |
| **Send внутренний класс** | При необходимости инициализации состояния отправки | `super().__init__(adapter, target_type, target_id, account_id)` |
| **Request внутренний класс** | При необходимости инициализации состояния запроса | `super().__init__(adapter, request_id, account_id)` |
| Все три уровня | В большинстве случаев | **Объявить ConfigClass, не трогать `__init__`** |

### 9. Информация о подключении и обнаружение маршрутов

После регистрации маршрутов адаптером, рамка запоминает всю информацию о маршрутах. Пользователь может получить полную информацию о подключении адаптера с помощью следующих API:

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

# Перечислить все пространства имен (адаптеры/модули) и их маршруты
namespaces = sdk.router.list_namespaces()
# {"myplatform": {"http": ["/myplatform/webhook"], "websocket": ["/myplatform/ws"]}}

# Получить полные URL-адреса подключения для пространства имен
urls = sdk.router.get_module_urls("myplatform")
# {"base_url": "http://localhost:8080", "http": [...], "websocket": [...]}

# Получить подробную информацию о маршрутах для пространства имен
routes = sdk.router.get_module_routes("myplatform")
# {"http": [{"path": "/myplatform/webhook", "methods": ["POST"]}],
#  "websocket": [{"path": "/myplatform/ws", "auth": false}]}
```

> **Совет**: информация, возвращаемая `get_connection_info()`, подходит для отображения пользователю (например, в веб-интерфейсе), чтобы помочь настроить URL-адреса обратного вызова или подключения WebSocket на стороне платформы. При регистрации маршрута `module_name` должен полностью совпадать с именем платформы, зарегистрированной в ErisPulse, иначе обнаружение маршрутов не будет корректно сопоставлено.

### 10. Поддержка SSE (Server-Sent Events)

ErisPulse имеет встроенную поддержку SSE, независимую от сервера, модули и адаптеры могут зарегистрировать конечные точки SSE с помощью `@sdk.router.sse()`.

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

Обработчик может объявить параметр `request`, чтобы получить информацию о клиентском запросе:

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
| `sse.send(data, event=None, id=None, retry=None)` | Отправка события SSE. Не-строковые данные автоматически сериализуются в JSON |
| `sse.close()` | Безопасное закрытие соединения SSE (безопасный вызов, можно несколько раз) |
| `sse.closed` | Закрыто ли соединение |
| `sse.request` | Абстракция запроса клиента `HttpRequest` (можно читать query params, headers; если не предоставлен, то `None`) |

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

# get_module_urls будет генерировать полные URL
sdk.router.get_module_urls("MyModule")
# {"sse": [{"path": "/MyModule/events", "url": "http://localhost:8080/MyModule/events"}]}
```

> **Дизайн, независимый от сервера**: `SseEmitter` использует обратные вызовы и декоплируется от нижележащих HTTP-фреймворков. Рамка предоставляет `register_sse()` и `@sse` декораторы как единый входной интерфейс регистрации, адаптеры не должны напрямую зависеть от какого-либо нижележащего HTTP-фреймворка, чтобы реализовать конечные точки SSE.

## Далее

### Дополните три основных компонента адаптера

- [Конвертер событий](converter.md) - детали реализации преобразования событий платформы в формат OneBot12 и распространённые ошибки
- [Подробное руководство по SendDSL](send-dsl.md) - цепочка отправки сообщений, методы декораторов и правила отправки
- [Основные концепции адаптера](core-concepts.md) - механизм BaseAdapter / жизненный цикл / многоконтактные аккаунты

### После запуска основной структуры

- [Лучшие практики адаптера](best-practices.md) - инженерное завершение с повторными попытками подключения, таймерами, обработкой ошибок
- [Руководство по публикации и магазину модулей](../publishing.md) - публикация в PyPI и магазине модулей