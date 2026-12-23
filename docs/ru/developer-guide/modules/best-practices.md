# Лучшие практики разработки модулей

> [!TIP]
> **Когда стоит читать эту статью**: после написания первого модуля рекомендуется прочитать (оптимальные практики инженерии). Если не нужно — пропустите, это не повлияет на использование других функций.

Здесь собраны инженерные соглашения для разработки модулей: асинхронные операции не блокируют цикл событий, конфигурация задается декларативно, управляемые ресурсы освобождаются при отключении — следуя этим правилам, можно избежать утечек памяти, остаточных фоновых задач, сбоев горячей перезагрузки — наиболее распространённые проблемы при разработке модулей.

## Дизайн модуля

### 1. Принцип единственной ответственности

Каждый модуль должен отвечать только за одну основную функцию:

```python
# Хороший дизайн: каждый модуль отвечает за одну функцию
class WeatherModule(BaseModule):
    """Модуль для запроса погоды"""
    pass

class NewsModule(BaseModule):
    """Модуль для запроса новостей"""
    pass

# Плохой дизайн: один модуль отвечает за несколько несвязанных функций
class UtilityModule(BaseModule):
    """Содержит погоду, новости, анекдоты и другие функции"""
    pass
```

### 2. Нормы именования модулей

```toml
[project]
name = "ErisPulse-ModuleName"  # Используйте префикс ErisPulse-
```

### 3. Чёткое управление конфигурацией

Рекомендуется использовать декларативную конфигурацию (`ConfigClass` + `BaseConfig`), чтобы получить типовую безопасность, автоматическое создание шаблонов и поддержку форм в веб-интерфейсе:

```python
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_url: str = field(default="https://api.example.com", metadata={
        "description": {"i18n": "my_module.api_url", "default": "Адрес API"},
    })
    timeout: int = field(default=30, metadata={
        "description": {"i18n": "my_module.timeout", "default": "Время ожидания (секунды)"},
    })
    cache_ttl: int = field(default=3600, metadata={
        "description": {"i18n": "my_module.cache_ttl", "default": "Время жизни кэша (секунды)"},
    })

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    async def do_something(self):
        cfg = self.cfg  # Типовую безопасность, чтение в реальном времени
        await self._fetch(cfg.api_url, timeout=cfg.timeout)
```

Можно и дальше использовать ручной способ чтения и записи конфигурации (см. [Основные понятия модуля](core-concepts.md#управление-конфигурацией)).

### Декларативные ключи перевода (v2.7.0+)

Модуль может объявить ключи перевода через `I18nClass`, и фреймворк автоматически зарегистрирует их в системе перевода, без необходимости вызова `i18n.register()`.

```python
from ErisPulse.Core.Bases import BaseI18n, I18nKey

class MyModule(BaseModule):
    class I18nClass(BaseI18n):
        # Ключ перевода с плейсхолдером
        welcome: I18nKey = I18nKey(
            default="Welcome, {name}!",
            zh_CN="Добро пожаловать, {name}!",
            zh_TW="歡迎你，{name}！",
            en="Welcome, {name}!",
            ja="ようこそ、{name}！",
            ru="Добро пожаловать, {name}!",
        )
        # Описание поля конфигурации
        api_url: I18nKey = I18nKey(
            default="API URL",
            zh_CN="Адрес API",
            zh_TW="API 位址",
            en="API URL",
            ja="API URL",
            ru="API URL",
        )
```

Подробное использование смотри в [документации по i18n](../../advanced/i18n.md#рекомендуемый-способ-объявления-ключей-перевода-через-i18nclass-v270).

## Асинхронное программирование

### 1. Использование асинхронных библиотек

```python
# Рекомендуется использовать встроенный HTTP-клиент SDK (асинхронный, автоматическое логирование и статистика)
from ErisPulse.Core import client

class MyModule(BaseModule):
    async def fetch_data(self, url):
        resp = await client.get(url)
        return await resp.json()

# Также можно использовать sdk.client (результат тот же)
from ErisPulse import sdk

class MyModule(BaseModule):
    async def fetch_data(self, url):
        resp = await sdk.client.get(url)
        return await resp.json()

# Не используйте прямой импорт aiohttp (трудно управлять в рамках фреймворка)
import aiohttp

class MyModule(BaseModule):
    async def fetch_data(self, url):
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                return await response.json()

# Не используйте requests (синхронный, блокирует цикл событий)
import requests

class MyModule(BaseModule):
    def fetch_data(self, url):
        return requests.get(url).json()  # Блокирует цикл событий
```

### 2. Правильные асинхронные операции

```python
from ErisPulse.Core.Event import Event  # Рекомендуется использовать аннотацию event: Event; дополнительные аннотации смотри в epsdk types

async def handle_command(self, event: Event):
    # Асинхронные операции, требующие ожидания: просто await (жизненный цикл ясен)
    result = await self._long_operation()

async def on_load(self, event: dict):
    # Фоновые задачи (опрос/таймеры/fire-and-forget): используйте self.spawn(),
    # при отключении модуля фреймворк автоматически отменяет задачу после on_unload, избегая утечек
    self.spawn(self._poll())
```

> [!NOTE]
> Рекомендуется использовать `self.spawn()` (ErisPulse **2.8.0+**). **С версии 2.8.3** непосредственное использование `asyncio.create_task` также автоматически присоединяется к модулю (Task Factory автоматически регистрирует, задача отменяется при отключении, больше не утечек `self` ссылок); `self.spawn()` по-прежнему рекомендуется — поддерживает переключение потоков, явное указание `owner=`. **До версии 2.8.3** непосредственные задачи не присоединяются, удерживают `self` ссылку, что приводит к утечке модуля при горячей перезагрузке, необходимо использовать `self.spawn()`. Подробнее смотри [управление жизненным циклом](../../advanced/lifecycle.md#фоновые-задачи-принадлежность-и-автоматическая-отмена).

### 3. Управление ресурсами

```python
async def on_load(self, event):
    # Клиент SDK автоматически управляет пулом соединений, не нужно создавать session вручную
    pass
    
async def on_unload(self, event):
    # Если нужно использовать кастомный клиент, помните очистить ресурсы
    pass
```

## Обработка событий

### 1. Использование обёртки Event

```python
from ErisPulse.Core.Event import Event
# Использование удобных методов обёртки Event
@command("info")
async def info_command(event: Event):
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"Привет, {nickname}!")

# А не прямой доступ к словарю
@command("info")
async def info_command(event: Event):
    user_id = event["user_id"]  # Менее ясно, легко ошибиться
```

### 2. Разумное использование ленивой загрузки

```python
# Модуль с редким использованием команд: объявите триггер activate_on, автоматически активируется при первом совпадении команды (поддерживает ленивую загрузку)
class CommandModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True, activate_on=[
            {"command": {"name": "dice", "help": "Бросить кубик", "aliases": ["d"]}},
        ])

# Модуль с редким использованием слушателя: объявите триггер события, автоматически активируется при поступлении события
class ListenerModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True, activate_on=[
            {"notice": "group_member_increase"},
        ])

# Модуль с высокой частотой срабатывания (обрабатывается каждое сообщение) или модуль, который должен быть готов при запуске: немедленная загрузка
class HotListenerModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=False)

# Утилитарные модули подходят для ленивой загрузки
class UtilityModule(BaseModule):
    @staticmethod
    def get_load_strategy():
        return ModuleLoadStrategy(lazy_load=True)
```

> Полный синтаксис `activate_on` (три формы событий / сокращённая и dict-декларация команд / цепочка help-возврата) смотри в [системе ленивой загрузки модулей](../../advanced/lazy-loading.md#активация-по-событиям-activate_on).

### 3. Регистрация обработчиков событий

```python
from ErisPulse.Core.Event import Event
async def on_load(self, event):
    # Регистрация обработчиков событий в on_load
    @command("hello")
    async def hello_handler(event: Event):
        await event.reply("Привет!")
    
    @message.on_group_message()
    async def group_handler(event: Event):
        self.logger.info("Получено групповое сообщение")
    
    # Не нужно вручную отменять регистрацию, фреймворк сам это сделает
```

## Утилитарный модуль: при управлении чужими объектами нужно перехватывать "уведомление об отключении"

**Когда это нужно**: ваш модуль хранит объекты для других модулей (повторяющиеся обратные вызовы, подписчики, соединения, кэш-записи и т.д.). Если эти ссылки не будут удалены после отключения модуля-владельца, экземпляр не сможет быть собран — это наиболее распространённая причина утечек памяти в утилитарных модулях.

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.runtime import off_cleanup, on_cleanup

class MyToolModule(BaseModule):
    def __init__(self):
        self._entries = {}  # {имя модуля: управляемый объект}

    def register(self, entry):
        owner = on_cleanup(self._drop)   # ① При регистрации добавить в цепочку очистки, автоматически определить вызывающий модуль
        self._entries.setdefault(owner, []).append(entry)

    def _drop(self, owner: str):
        self._entries.pop(owner, None)   # ② При отключении модуля-владельца фреймворк автоматически вызовет: удалить его объекты

    async def on_unload(self, event):
        off_cleanup(self._drop)          # ③ При отключении модуля-владельца отменить хук
```

Вот и всё, фреймворк гарантирует:

- При **отключении / отключении модуля-владельца** (или при закрытии адаптера) `_drop("имя модуля-владельца")` обязательно будет вызван
- **Определение вызывающего модуля полностью автоматическое**: если модуль-владелец вызывает `sdk.MyToolModule.register(...)` в `on_load`, или через `sdk.module.call("MyToolModule", "register", ...)`, идентификация будет корректной
- Не нужно беспокоиться о времени — хук вызывается в цепочке очистки фреймворка, раньше диагностики утечек, не приведёт к ложным срабатываниям

Последствия при отсутствии подключения: при полном отключении модуля-владельца экземпляр не может быть собран (диагностика утечек сообщает "непересборка"); если модуль-владелец сам не отменяет уведомление в `on_unload`, утечка будет постоянной.

**Обычные модули (не управляющие чужими объектами) не должны беспокоиться об этом** — очистка ресурсов (команды / обработчики / маршруты / фоновые задачи и т.д.) модуля автоматически управляется фреймворком.

> Подробности о времени срабатывания, правилах определения вызывающего модуля, таймаутах и обработке ошибок смотри в [системе принадлежности · руководство по утилитарным модулям](../../advanced/ownership.md#руководство-по-утилитарным-модулям-управление-дескрипторами-других-модулей).

## Обработка ошибок

### 1. Классификация обработки ошибок

```python
from ErisPulse.Core.Event import Event
from ErisPulse.Core.Bases.errors import ClientError

async def handle_event(self, event: Event):
    try:
        result = await self._process(event)
    except ValueError as e:
        # Ожидаемая бизнес-ошибка
        self.logger.warning(f"Бизнес-предупреждение: {e}")
        await event.reply(f"Ошибка параметра: {e}")
    except ClientError as e:
        # Ошибка сети (ошибки aiohttp на низком уровне автоматически преобразованы)
        self.logger.error(f"Ошибка сети {e.method} {e.url}: {e}")
        await event.reply("Ошибка сети, попробуйте позже")
    except Exception as e:
        # Неожиданная ошибка
        self.logger.error(f"Неизвестная ошибка: {e}", exc_info=True)
        await event.reply("Ошибка обработки, обратитесь к администратору")
        raise
```

### 2. Обработка таймаута

```python
# Рекомендуется использовать встроенный клиент SDK (встроен таймаут и повторы)
from ErisPulse.Core import client
from ErisPulse.Core.Bases.errors import ClientTimeoutError

async def fetch_with_timeout(self, url, timeout=30):
    try:
        resp = await client.get(url, timeout=timeout)
        return await resp.json()
    except ClientTimeoutError:
        self.logger.warning(f"Таймаут запроса: {url}")
        raise
```

## Система хранения

### 1. Использование транзакций

```python
# Использование транзакций для обеспечения согласованности данных
async def update_user(self, user_id, data):
    with self.sdk.storage.transaction():
        self.sdk.storage.set(f"user:{user_id}:profile", data["profile"])
        self.sdk.storage.set(f"user:{user_id}:settings", data["settings"])

# ❌ Без транзакций возможна несогласованность данных
async def update_user(self, user_id, data):
    self.sdk.storage.set(f"user:{user_id}:profile", data["profile"])
    # Если здесь произойдёт ошибка, предыдущее значение не будет отменено
    self.sdk.storage.set(f"user:{user_id}:settings", data["settings"])
```

### 2. Массовые операции

```python
# Использование массовых операций для повышения производительности
def cache_multiple_items(self, items):
    self.sdk.storage.set_multi({
        f"item:{k}": v for k, v in items.items()
    })

# ❌ Низкая эффективность при множественных вызовах
def cache_multiple_items(self, items):
    for k, v in items.items():
        self.sdk.storage.set(f"item:{k}", v)
```

## Запись логов

### 1. Разумное использование уровней логирования

```python
# DEBUG: Подробная отладочная информация (только для разработки)
self.logger.debug(f"Входные параметры: {params}")

# INFO: Обычная информация о работе
self.logger.info("Модуль загружен")
self.logger.info(f"Обработка запроса: {request_id}")

# WARNING: Предупреждения, не влияющие на основную функциональность
self.logger.warning(f"Параметр {key} не установлен, используется значение по умолчанию")
self.logger.warning("API отвечает медленно, возможно, нужно оптимизировать")

# ERROR: Ошибки
self.logger.error(f"Ошибка запроса API: {e}")
self.logger.error(f"Ошибка обработки события: {e}", exc_info=True)

# CRITICAL: Критические ошибки, требующие немедленного вмешательства
self.logger.critical("Ошибка подключения к базе данных, бот не может нормально работать")
```

### 2. Структурированные логи

```python
# Использование структурированных логов, удобно для анализа
self.logger.info(f"Обработка запроса: request_id={request_id}, user_id={user_id}, duration={duration}ms")

# ❌ Использование неструктурированных логов
self.logger.info(f"Обработка запроса, от пользователя {user_id}, затрачено {duration} миллисекунд")
```

## Оптимизация производительности

### 1. Использование кэша

```python
class MyModule(BaseModule):
    def __init__(self):
        self._cache = {}
        self._cache_lock = asyncio.Lock()
    
    async def get_data(self, key):
        async with self._cache_lock:
            if key in self._cache:
                return self._cache[key]
            
            # Получение из базы данных
            data = await self._fetch_from_db(key)
            
            # Кэширование данных
            self._cache[key] = data
            return data
```

### 2. Избегание блокирующих операций

```python
from ErisPulse.Core.Event import Event
# Использование асинхронных операций
async def process_message(self, event: Event):
    # Асинхронная обработка
    await self._async_process(event)

# ❌ Блокирующая операция
async def process_message(self, event: Event):
    # Синхронная операция, блокирует цикл событий
    result = self._sync_process(event)
```

## Безопасность

### 1. Защита конфиденциальных данных

```python
# Конфиденциальные данные хранятся в конфигурации (декларативный ConfigClass, secret-поля не попадают в логи/экспорт)
from dataclasses import dataclass, field
from ErisPulse.Core.Bases import BaseModule, BaseConfig

@dataclass
class MyModuleConfig(BaseConfig):
    api_key: str = field(
        default="",
        metadata={"description": "Ключ API", "secret": True},
    )

class MyModule(BaseModule):
    ConfigClass = MyModuleConfig

    def check_api_key(self):
        if not self.cfg.api_key or self.cfg.api_key == "YOUR_API_KEY_HERE":
            raise ValueError("Пожалуйста, настройте действительный ключ API в config.toml")

# ❌ Конфиденциальные данные в коде
class MyModule(BaseModule):
    API_KEY = "sk-1234567890"  # Не делайте так!
```

### 2. Проверка входных данных

```python
from ErisPulse.Core.Event import Event
# Проверка пользовательского ввода
async def process_command(self, event: Event):
    user_input = event.get_text()
    
    # Проверка длины ввода
    if len(user_input) > 1000:
        await event.reply("Слишком длинный ввод, введите снова")
        return
    
    # Проверка формата ввода
    if not re.match(r'^[a-zA-Z0-9]+$', user_input):
        await event.reply("Неверный формат ввода")
        return
```

## Тестирование

### 1. Юнит-тесты

```python
import pytest
from ErisPulse.Core.Bases import BaseModule

class TestMyModule:
    def test_config_defaults(self):
        """Тест значений по умолчанию конфигурации"""
        config = MyModule.ConfigClass()
        assert config.timeout == 30
```

### 2. Интеграционные тесты

```python
@pytest.mark.asyncio
async def test_command_handling():
    """Тест обработки команд"""
    module = MyModule()
    await module.on_load({})
    
    # Симуляция события команды
    event = create_test_command_event("hello")
    await module.handle_command(event)
```

## Жизненный цикл HTTP-маршрутов

Маршруты HTTP/WebSocket, зарегистрированные модулем через `router`, управляются фреймворком по **принципу принадлежности**:

- Пространство имён при регистрации является идентификатором принадлежности; **при перезагрузке / отключении фреймворк автоматически очищает все маршруты и ресурсы подключения в этом пространстве**, не нужно вручную отменять регистрацию
- Поэтому **в `on_load` обязательно нужно повторно регистрировать маршруты**. Не используйте булевы флаги на уровне экземпляра для "регистрации только один раз": перезагрузка конфигурации вызывает stop/start и **переиспользует тот же экземпляр**, флаги приведут к тому, что маршруты будут удалены и **навсегда потеряны**, что проявится как 404 интерфейса и восстановление только после перезапуска процесса

```python
class MyModule(BaseModule):
    async def on_load(self):
        # Всегда повторно регистрируйте маршруты при загрузке
        router.register_http_route("MyModule", "/api/panel", self._panel, methods=["GET"])
```

Если нужно вручную отменить маршруты заранее (например, динамически отключить какой-то вход), можно явно отменить регистрацию:

```python
from ErisPulse.Core import router

router.unregister_http_route("MyModule", "/api/panel")
```

- Передние / вызывающие стороны могут получить 404 маршрута в окне горячей перезагрузки, это кратковременное явление; для интерактивных страниц, ориентированных на браузер, рекомендуется делать ограниченные автоматические повторные попытки при 404

## Развертывание

### 1. Управление версиями

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
```

Следуйте семантическому версионированию:
- MAJOR.MINOR.PATCH
- Главная версия: несовместимые изменения API
- Подверсия: добавление функций, обратно совместимых
- Исправление: исправления ошибок, обратно совместимые

### 2. Заголовок README

README, сгенерированный `epsdk create`, уже содержит заголовок ErisPulse (логотип + строка с бейджами). Два рекомендуемых варианта:

**Вариант A — только логотип ErisPulse (по умолчанию):**

```markdown
<div align="center">

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" width="180" alt="MyModule" />

# MyModule

**Одно предложение описания**

<p>
  <a href="https://pypi.org/project/ErisPulse-MyModule/"><img src="https://img.shields.io/pypi/v/ErisPulse-MyModule?style=for-the-badge&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://pypi.org/project/ErisPulse-MyModule/"><img src="https://img.shields.io/badge/Python-3.11+-FFD43B?style=for-the-badge&logo=python&logoColor=blue" alt="Python"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <a href="https://github.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/Powered_by-ErisPulse-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="ErisPulse"></a>
</p>

</div>
```

**Вариант B — значок модуля × логотип ErisPulse (если есть пользовательский значок):**

```markdown
<div align="center">

<img src=".github/assets/MyModuleIcon.svg" width="120" alt="MyModule" />
<span style="font-size:44px;color:#c8c8c8;margin:0 18px;vertical-align:middle;">×</span>
<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/.github/assets/ErisPulseLogo.png" height="120" alt="ErisPulse" />

# MyModule
(Строка с бейджами такая же)
</div>
```

Можно по желанию добавить бейджи GitHub Stars, Downloads и т.д. Логотип можно загрузить в проект локально (`.github/assets/ErisPulseLogo.png`) и использовать относительный путь.

## Связанные документы

### Возврат к учебному пути

- [Начало разработки модулей](getting-started.md) - Создание первого модуля
- [Основные понятия модуля](core-concepts.md) - Понимание архитектуры модуля

### Глубокое изучение по сценариям

- [Обёртка Event](event-wrapper.md) - Подробности обработки событий
- [Руководство по публикации и магазину модулей](../publishing.md) - Публикация модуля на PyPI и в магазине модулей