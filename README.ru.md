<img src=".github/assets/mascot-hero.png" align="right" width="300" alt="ErisPulse" style="margin-left: 24px; margin-bottom: 16px; border-radius: 12px;" />

[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [日本語](README.ja.md) | [Русский](README.ru.md)

# ErisPulse

**Написан один раз, развернут на QQ / Telegram / Kook / Yunhu / WeChat Official Account / OneBot12 / ... на нескольких платформах.**

Робот-фреймворк с асинхронной модульной архитектурой, основанной на интерфейсе стандарта OneBot12. Бизнес-логика кода пишется один раз, адаптеры скрывают различия между платформами; система плагинов, горячая перезагрузка и полный инструментарий разработчика доступны сразу после установки.

<p>
  <a href="https://pypi.org/project/ErisPulse/"><img src="https://img.shields.io/pypi/v/ErisPulse?style=for-the-badge&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://pypi.org/project/ErisPulse/"><img src="https://img.shields.io/badge/Python-3.10+-FFD43B?style=for-the-badge&logo=python&logoColor=blue" alt="Python"></a>
  <a href="https://github.com/botuniverse/onebot-11"><img src="https://img.shields.io/badge/OneBot-11-black?style=for-the-badge" alt="OneBot 11"></a>
  <a href="https://12.onebot.dev/"><img src="https://img.shields.io/badge/OneBot-12-black?style=for-the-badge" alt="OneBot 12"></a>
  <a href="https://hub.docker.com/r/erispulse/erispulse"><img src="https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue?style=for-the-badge" alt="License"></a>
  <a href="https://pepy.tech/project/ErisPulse"><img src="https://img.shields.io/pepy/dt/ErisPulse?style=for-the-badge&color=blue" alt="Downloads"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/stargazers"><img src="https://img.shields.io/github/stars/ErisPulse/ErisPulse?style=for-the-badge&logo=github&color=yellow" alt="Stars"></a>
  <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json&style=for-the-badge" alt="Ruff"></a>
  <a href="https://socket.dev/pypi/package/erispulse"><img src="https://img.shields.io/badge/Socket-Secure-2ea043?style=for-the-badge&logo=socket&logoColor=white" alt="Socket"></a>
  <a href="https://www.erisdev.com"><img src="https://img.shields.io/badge/Документация-erisdev.com-FF6B9D?style=for-the-badge&logo=bookstack&logoColor=white" alt="Документация"></a>
  <a href="https://deepwiki.com/ErisPulse/ErisPulse"><img src="https://img.shields.io/badge/DeepWiki-ErisPulse-8A2BE2?style=for-the-badge&logo=readthedocs&logoColor=white" alt="DeepWiki"></a>
  <a href="https://www.erisdev.com/#market"><img src="https://img.shields.io/badge/Рынок%20модулей-erisdev.com-C724B1?style=for-the-badge&logo=webpack&logoColor=white" alt="Рынок модулей"></a>
  <a href="https://github.com/ErisPulse/ErisPulse/discussions"><img src="https://img.shields.io/badge/GitHub-Обсуждения-181717?style=for-the-badge&logo=github" alt="Обсуждения"></a>
</p>

<br clear="both">

---

<div align="center">

### Основные особенности

</div>

<table>
<tr>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_event_driven.png.png" width="50" alt="Архитектура на основе событий" /></td><td width="12"></td><td><img src=".github/assets/eris/event.gif" width="64" alt="" /></td></tr></table>

### Архитектура на основе событий

Единая модель событий на базе OneBot12, один обработчик подходит для всех адаптеров

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_cross_platform.png.png" width="50" alt="Кроссплатформенная совместимость" /></td><td width="12"></td><td><img src=".github/assets/eris/cross-platform.gif" width="64" alt="" /></td></tr></table>

### Кроссплатформенная совместимость

Более 15 платформ, включая QQ / Telegram / Kook / Yunhu, бизнес-код не требует изменений

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_modular.png" width="50" alt="Модульная архитектура" /></td><td width="12"></td><td><img src=".github/assets/eris/modular.gif" width="64" alt="" /></td></tr></table>

### Модульная архитектура

Плагины можно подключать и отключать без перезапуска, управление областью видимости на уровне платформы / бота / сессии

</td>
</tr>
<tr>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_hot_reload.png" width="50" alt="Горячая перезагрузка" /></td><td width="12"></td><td><img src=".github/assets/eris/hot-reload.gif" width="64" alt="" /></td></tr></table>

### Горячая перезагрузка

Сохранение кода — и он сразу применяется, горячая перезагрузка без задержек

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_ai_assist.png" width="50" alt="Помощь ИИ" /></td><td width="12"></td><td><img src=".github/assets/eris/ai-assist.gif" width="64" alt="" /></td></tr></table>

### Помощь ИИ

Описание требований на естественном языке, генерация готовых модулей

</td>
<td width="33%" align="center" valign="top">
<br/>

<table align="center"><tr><td><img src=".github/assets/icon/icon_lightweight.png" width="50" alt="Лёгкость и элегантность" /></td><td width="12"></td><td><img src=".github/assets/eris/lightweight.gif" width="64" alt="" /></td></tr></table>

### Лёгкость и элегантность

Цепочечный API: @ пользователя, ответ, повтор, массовая отправка — всё одной строкой

</td>
</tr>
</table>

---


## Как это работает

ErisPulse скрывает различия между платформами через слой адаптеров, позволяя бизнес-коду заботиться только о событиях:

```mermaid
graph LR
    P["15+ платформ<br/>QQ · Telegram · Kook · Yunhu · WeChat Official Account · Email · Webhook ..."]
    A["Слой адаптеров<br/>нативные протоколы → стандартные события OneBot12"]
    Event["Шина событий Event<br/>middleware → dispatch command/message/notice/request/meta"]
    M["Бизнес-модули<br/>обработчики @command / @message · ваши модули"]
    P --> A --> Event --> M
    M -.->|"event.reply() / SendDSL"| Event
```

- **Слой адаптеров** преобразует нативные протоколы платформ в стандартные события OneBot12, и бизнес-модули не видят различий между платформами
- **Шина Event** сначала выполняет цепочку middleware, затем распределяет события по типам в пять категорий обработчиков
- **Ваш код** подписывается на события декораторами и отвечает через `event.reply()` или SendDSL — ответное сообщение идёт тем же путём обратно к платформе

Подробности дизайна — состав модулей, процесс инициализации, события жизненного цикла и др. — см. в [обзоре архитектуры](docs/ru/architecture.md).

---

## Быстрый старт

### Сценарий установки одним нажатием (рекомендуется)

Сценарий установки автоматически определит вашу среду (Docker, Python, uv), предложит наиболее подходящий способ установки и поддерживает несколько языков (китайский/English/日本語/Русский/繁體中文).

Windows (PowerShell):
```powershell
irm https://get.erisdev.com/install | iex
```

macOS / Linux:
```bash
curl -fsSL https://get.erisdev.com/install | bash
```

> Bash, поставляемый с macOS, имеет версию 3.2, поэтому сначала выполните `brew install bash`.

<table>
<tr>
<td align="center" width="50%">

**Демонстрация установки с помощью Docker**

<a href="https://asciinema.org/a/wer52CAbD3IAnpR5"><img src=".github/assets/install/install_docker.svg" alt="Демонстрация установки ErisPulse с помощью Docker" width="100%"></a>

</td>
<td align="center" width="50%">

**Демонстрация установки с помощью uv tool**

<a href="https://asciinema.org/a/baydIQctPL4p7TX1"><img src=".github/assets/install/install_uv_tool.svg" alt="Демонстрация установки ErisPulse с помощью uv tool" width="100%"></a>

</td>
</tr>
</table>

### Использование Docker (рекомендуется)

```bash
docker pull erispulse/erispulse:latest
```

<details>
<summary>Не работает Docker Hub?</summary>

Если Docker Hub недоступен, можно использовать GitHub Container Registry:

```bash
docker pull ghcr.io/erispulse/erispulse:latest
```

При использовании образа ghcr.io необходимо изменить `docker-compose.yml` в параметре image:
```yaml
image: ghcr.io/erispulse/erispulse:latest
```

</details>

<details>
<summary>Быстрый запуск</summary>

```bash
# Скачать docker-compose.yml
curl -O https://raw.githubusercontent.com/ErisPulse/ErisPulse/main/docker-compose.yml

# Установить токен для входа в Dashboard и запустить
ERISPULSE_DASHBOARD_TOKEN=your-token docker compose up -d
```

После запуска перейдите по адресу `http://<host>:8000/Dashboard` и войдите в панель управления Dashboard с помощью установленного токена.

> Образ содержит в себе фреймворк ErisPulse и панель управления Dashboard, поддерживает архитектуры `linux/amd64` и `linux/arm64`.
>
> **Длительное хранение данных**: конфигурационные файлы и установленные модули/адаптеры сохраняются на хост-машине через тома, поэтому при перезапуске контейнера данные не будут потеряны. Обновление самого фреймворка выполняется через горячее обновление в Dashboard.

</details>

<details>
<summary>Переменные среды Docker</summary>

| Переменная | Значение по умолчанию | Описание |
|------|--------|------|
| `ERISPULSE_DASHBOARD_TOKEN` | пусто | Токен для входа в Dashboard (автоматически записывается в конфигурацию при установке) |
| `ERISPULSE_PORT` | `8000` | Порт для отображения Dashboard |
| `ERISPULSE_TAG` | `latest` | Тег образа, можно установить `dev` для использования предварительного образа |
| `CONTAINER_NAME` | `erispulse` | Имя контейнера |
| `TZ` | `Asia/Shanghai` | Часовой пояс контейнера |
| `LANG` | `en_US.UTF-8` | Язык системы, автоматически определяет язык интерфейса запуска |
| `ERISPULSE_LANG` | пусто | Принудительный язык интерфейса запуска: `zh` / `zh_TW` / `en` / `ja` / `ru` (переопределяет `LANG`) |

</details>

### Магазин приложений 1Panel

Установите ErisPulse одним нажатием кнопки через [1Panel](https://1panel.cn), подробнее см. [ErisPulse-1Panel](https://github.com/ErisPulse/ErisPulse-1Panel).

```bash
bash <(curl -sL https://get-1panel.erisdev.com/install.sh)
```

ErisPulse уже доступен в магазине сторонних приложений 1Panel, можно установить с помощью стороннего репозитория [okxlin/appstore](https://github.com/okxlin/appstore).

### Установка с помощью pip

```bash
pip install ErisPulse
```

Если вы хотите использовать `epsdk` как глобальный командный интерфейс, не запуская в виртуальной среде, рекомендуется `uv tool install`:

```bash
uv tool install ErisPulse
```

> Также можно использовать сценарий установки одним нажатием, который автоматически определит вашу среду и предложит настройку (в меню сценария также есть опция «Глобальная установка CLI (uv tool)»).

### Инициализация проекта

```bash
# Интерактивная инициализация
epsdk init

# Быстрая инициализация (указать имя проекта)
epsdk init -q -n my_bot
```

### Создание первого бота

Создайте файл `main.py`:

<table>
<tr>
<td width="50%" valign="top">

**Обработчик команд**

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command

@command("hello", help="Отправить приветственное сообщение")
async def hello_handler(event):
    user_name = event.get_user_nickname() or "друг"
    await event.reply(f"Привет, {user_name}!")

@command("ping", help="Проверить, работает ли бот")
async def ping_handler(event):
    await event.reply("Pong! Бот работает нормально.")

if __name__ == "__main__":
    import asyncio
    asyncio.run(sdk.run(keep_running=True))
```

</td>
<td width="50%" valign="top">

**Описание результатов**

Отправка `/hello`

Бот отвечает: `Привет, {имя пользователя}!`

---

Отправка `/ping`

Бот отвечает: `Pong! Бот работает нормально.`

---

**Способы запуска**

```bash
epsdk run main.py
# или в режиме разработки
epsdk run main.py --reload
```

</td>
</tr>
</table>

Более подробную информацию см. в:
- [Руководство по быстрому старту](docs/ru/quick-start.md)
- [Введение](docs/ru/getting-started/)

---

## Один и тот же код. Несколько платформ.

*Абсолютно одинаковые обработчики команд. Разные платформы. Ни единого изменения бизнес-логики.*

<table>
<tr>
<td align="center" width="33%">

**Kook**

<img src=".github/assets/demo-kook.png" alt="Демонстрация Kook" />

</td>
<td align="center" width="33%">

**QQ**

<img src=".github/assets/demo-qq.png" alt="Демонстрация QQ" />

</td>
<td align="center" width="33%">

**Yunhu**

<img src=".github/assets/demo-yunhu.png" alt="Демонстрация Yunhu" />

</td>
</tr>
</table>

## Экосистема модулей

Экосистема модулей, поддерживаемая командой и сообществом — панель управления [Dashboard](https://github.com/ErisPulse/ErisPulse-Dashboard), AI-нативная серверная прямо в чате [MyServer](https://github.com/wsu2059q/ErisPulse-MyServer), модуль AI-агентов [QvQChat](https://github.com/wsu2059q/ErisPulse-QvQChat), а также десятки функциональных модулей от сообщества:

<table>
<tr>
<td align="center" width="33%">

**Dashboard** — Веб-панель управления

<img src="https://raw.githubusercontent.com/ErisPulse/ErisPulse-Dashboard/main/.github/assets/overview.png" alt="Dashboard" />

</td>
<td align="center" width="33%">

**MyServer** — AI-нативная серверная прямо в чате

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-MyServer/main/.github/assets/console.png" alt="MyServer" />

</td>
<td align="center" width="33%">

**QvQChat** — Модуль AI-агентов

<img src="https://raw.githubusercontent.com/wsu2059q/ErisPulse-QvQChat/main/.github/assets/fleet-demo.png" alt="QvQChat" />

</td>
</tr>
</table>

Маркет модулей: https://www.erisdev.com/#market

---


---

## Цепочечная отправка DSL

@ пользователя, ответ, повтор, таймаут, callback при успехе — сложная логика отправки записывается одной цепочкой:

```python
yunhu = sdk.adapter.get("yunhu")

# Одиночная отправка: @пользователь + ответ + повторы + callback при успехе
await (yunhu.Send.To("group", "123").At("456").Reply("msg_789")
       .Retry(3).Timeout(10)
       .Hook(lambda r: print("Отправка успешна!")).Text("Привет"))

# Массово: несколько сообщений одной цепочкой
results = await (yunhu.Send.To("user", "123").Build()
                 .Text("Уведомление 1").Image("pic.jpg").Retry(2).send_all())
```

> Все цепочечные методы — Hook / Retry / Timeout / OnProgress / Defer / Build и др. — описаны в [документации SendDSL](docs/ru/developer-guide/adapters/send-dsl.md).

---

## Пример многошагового диалога

Сбор информации, валидация ввода, подтверждение отправки — без ручного управления состоянием диалога:

```python
from ErisPulse.Core.Event import command

@command("register")
async def register_handler(event):
    conv = event.conversation(timeout=60)
    await conv.say("Добро пожаловать в регистрацию!")
    data = await conv.collect([
        {"key": "name", "prompt": "Введите имя"},
        {"key": "age", "prompt": "Введите возраст",
         "validator": lambda e: e.get_text().strip().isdigit(),
         "retry_prompt": "Возраст должен быть числом, введите ещё раз"},
    ])
    if data and await conv.confirm(f"Подтвердить регистрацию? Имя: {data['name']}, возраст: {data['age']}"):
        await event.reply(f"Регистрация успешна! Добро пожаловать, {data['name']}")
```

> Полные возможности — вопросы с выбором (choose), ветвления (branch / goto), персистентность и др. — см. в [Conversation: многошаговые диалоги](docs/ru/advanced/conversation.md).

---

## Основные модули

Единый входной SDK, объединяющий все основные возможности:

```mermaid
graph LR
    SDK["Единый входной SDK"]
    SDK --> Ext["События и расширения<br/>Event · Adapter · Module · SendDSL"]
    SDK --> Infra["Инфраструктура<br/>Router · Storage · Config"]
    SDK --> Runtime["Рантайм<br/>Lifecycle · Logger · HttpClient"]
```

| Модуль | Описание |
|--------|----------|
| **Event** | Система событий, предоставляющая пять типов событий: command / message / notice / request / meta + многоконтекстный диалог Conversation |
| **Adapter** | Управление адаптерами, базовый класс BaseAdapter унифицирует преобразование событий и SendDSL-отправку, поддерживает более 15 платформ, включая QQ / Telegram / Kook / Yunhu / WeChat Public Account |
| **Module** | Управление модулями, базовый класс BaseModule + декларация зависимостей и топологическая сортировка при загрузке |
| **SendDSL** | Потоковая отправка, сложные логики, такие как @/ответ/повтор/таймаут/массовая отправка, реализуются одной строкой |
| **Router** | Система маршрутизации HTTP/WebSocket (FastAPI + Uvicorn) |
| **Storage** | Хранилище на основе SQLite + общие SQL-цепочки запросов |
| **Config** | Управление конфигурацией в формате TOML |
| **Lifecycle** | Точки вставки событий жизненного цикла (core.init / adapter.* / module.*) |
| **Logger** | Модульная система логирования, поддерживающая под-логгеры |
| **HttpClient** | Единый HTTP/WS-клиент (на основе aiohttp), встроенные повторы и исключительная система ErisPulse |

Дополнительные сведения о дизайне (процесс инициализации, события жизненного цикла, стратегии загрузки модулей) см. в [Обзор архитектуры](docs/ru/architecture.md).

---

## Scope — трёхмерная плоскость управления разрешениями

Не изменяя код модулей, единообразно объявляйте в конфигурации «в каких пределах они действуют»:

```toml
[ErisPulse.scope.platforms.onebot11]
modules = ["Chat", "Tool*"]           # ① Измерение модулей: на этой платформе открыты только эти модули (glob / regex)

[ErisPulse.scope.identity.users.onebot11]
deny = ["u_bad", "spam_*"]            # ② Измерение идентификации: события пользователей из чёрного списка отбрасываются сразу

[ErisPulse.scope.actions.MyModule]
send = { allow = ["Text"] }           # ③ Исходящее измерение: этому модулю разрешено отправлять только текст
api = { deny = ["set_*", "leave_*"] } #    и запрещены API управления
```

```python
# Также можно настраивать во время выполнения — применяется мгновенно (чтение/запись как в словарь с поддержкой точечных путей)
sdk.scope.set_action("MyModule", "api", deny=["set_*"])
```

> Подробнее см. [Scope](docs/ru/advanced/scope.md)

---

## Переопределение событий — меняйте поведение любых типов событий, не трогая код модулей

Сменить слово-триггер или добавить команде ограничение по администратору — исходный код модуля не трогается, достаточно конфигурации:

```toml
# Переопределение условий срабатывания обработчиков сообщений (AND с условиями в коде; поддерживаются все типы: meta/message/notice/request/command)
[ErisPulse.event.overrides.message.ChatModule]
pattern = "болталка*"

# Переопределение параметров команд (master / hidden / aliases / prefix и др., приоритет у пользователя)
[ErisPulse.event.overrides.command.MyModule.restart]
master = true
```

> Подробнее см. [Переопределение событий](docs/ru/getting-started/event-handling.md)

---

## Экосистема

ErisPulse — это больше, чем фреймворк. Установил — и начал, не нужно изобретать всё с нуля.

<table>
<tr>
<td align="center" width="25%">

**Фреймворк**

Основной runtime

Единая модель событий и сообщений

</td>
<td align="center" width="25%">

**Dashboard**

Визуальное управление

Плагины · Логи · Конфигурация

[Онлайн-демо →](https://dashdemo.erisdev.com/)

</td>
<td align="center" width="25%">

**AI Builder**

Естественный язык → готовый модуль

[Попробовать сейчас →](https://builder.erisdev.com)

</td>
<td align="center" width="25%">

**Маркет модулей**

Плагины, готовые к работе сразу после установки

[Смотреть модули →](https://www.erisdev.com/#market)

</td>
</tr>
<tr>
<td align="center" width="25%">

**Адаптеры**

Подключение 15+ платформ

</td>
<td align="center" width="25%">

**ErisPulse-App**

Официальный клиент для множества платформ

Запуск прямо с телефона · Постоянно в трее на рабочем столе

[Скачать и установить →](https://github.com/ErisPulse/ErisPulse-App/releases)

</td>
<td align="center" width="25%">

**Docker**

Поддержка мультиархитектуры

`erispulse/erispulse`

</td>
<td align="center" width="25%">

**Документация & CLI**

[erisdev.com](https://www.erisdev.com)

`epsdk` — инструмент-скафолд

</td>
</tr>
</table>

---

## Поддерживаемые платформы

Будем рады вашим адаптерам! Не знаете, с чего начать? Смотрите [руководство для контрибьюторов](docs/ru/contributing/README.md).

| Адаптер | Описание |
|--------|------|
| <img src=".github/assets/adapter_logo/kook.svg" height="20" alt="Kook" /> [Kook](https://github.com/shanfishapp/ErisPulse-KookAdapter) | Платформа мгновенных сообщений Kook (Kaiheila) |
| <img src=".github/assets/adapter_logo/matrix.svg" height="20" alt="Matrix" /> [Matrix](https://github.com/ErisPulse/ErisPulse-MatrixAdapter) | Децентрализованный протокол связи Matrix |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot11](https://github.com/ErisPulse/ErisPulse-OneBot11Adapter) | Универсальный протокол ботов OneBot v11 |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [OneBot12](https://github.com/ErisPulse/ErisPulse-OneBot12Adapter) | Стандартный протокол OneBot v12 |
| <img src=".github/assets/adapter_logo/onebot.png" height="20" alt="OneBot" /> [SnowLuma](https://github.com/ErisPulse/ErisPulse-SnowLumaAdapter) | Адаптер OneBot v11 на основе бэкенда SnowLuma (NTQQ hook) |
| <img src=".github/assets/adapter_logo/qqbot.svg" height="20" alt="QQ" /> [QQ](https://github.com/ErisPulse/ErisPulse-QQBotAdapter) | Официальная платформа ботов QQ |
| <img src=".github/assets/adapter_logo/sandbox.png" height="20" alt="Sandbox" /> [Песочница](https://github.com/ErisPulse/ErisPulse-SandboxAdapter) | Отладка в веб-интерфейсе без подключения к реальной платформе |
| <img src=".github/assets/adapter_logo/terminal.svg" height="20" alt="Terminal" /> [Терминал](https://github.com/ErisPulse/ErisPulse-TerminalAdapter) | Командная строка как чат — разработка и отладка с нулевой настройкой |
| <img src=".github/assets/adapter_logo/telegram.svg" height="20" alt="Telegram" /> [Telegram](https://github.com/ErisPulse/ErisPulse-TelegramAdapter) | Глобальная платформа мгновенных сообщений |
| [Bilibili](https://github.com/ErisPulse/ErisPulse-BilibiliAdapter) | Личные сообщения Bilibili, вход по Cookie / QR-коду |
| <img src=".github/assets/adapter_logo/email.svg" height="20" alt="Email" /> [Почта](https://github.com/ErisPulse/ErisPulse-EmailAdapter) | Адаптер приёма и отправки электронной почты |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [Yunhu](https://github.com/ErisPulse/ErisPulse-YunhuAdapter) | Корпоративная платформа мгновенных сообщений (подключение ботов) |
| <img src=".github/assets/adapter_logo/yunhu.png" height="20" alt="Yunhu" /> [Yunhu User](https://github.com/wsu2059q/ErisPulse-YunhuUserAdapter) | Адаптер подключения на основе пользовательского протокола Yunhu |
| [Oopz](https://github.com/ErisPulse/ErisPulse-OopzAdapter) | Голосовое сообщество Oopz (протокол сообщества, вход через аккаунт пользователя, рекомендуется использовать запасной аккаунт) |
| [Кафе Хуафэн](https://github.com/ErisPulse/ErisPulse-Ideaura/) | Allons! \(・ω・) / |
| <img src=".github/assets/adapter_logo/discord.svg" height="20" alt="Discord" /> [Discord](https://github.com/ErisPulse/ErisPulse-DiscordAdapter) | Глобальная платформа для сообществ с поддержкой серверов, каналов и личных сообщений |
| [Minecraft](https://github.com/ErisPulse/ErisPulse-MinecraftAdapter) | Сервер Minecraft Java Edition (RCON), выполнение команд и прослушивание логов |
| <img src=".github/assets/adapter_logo/webhook.svg" height="20" alt="Webhook" /> [Webhook](https://github.com/ErisPulse/ErisPulse-WebhookAdapter) | Универсальный HTTP-адаптер-мост для интеграции с любыми системами |
| <img src=".github/assets/adapter_logo/wechatmp.svg" height="20" alt="WechatMp" /> [WeChat Official Account](https://github.com/ErisPulse/ErisPulse-WechatMpAdapter) | Официальная платформа публичных аккаунтов WeChat |
| [WeCom](https://github.com/ErisPulse/ErisPulse-WeComAdapter) | Бот собственного приложения WeCom, приём колбэков и проактивные сообщения |
| [WeChat ClawBot](https://github.com/ErisPulse/ErisPulse-WechatClaw) | Официальный канал WeChat ClawBot (iLink Bot API), привязка личного аккаунта по QR-коду |

Подробнее в [подробном описании адаптеров](docs/ru/platform-guide/README.md)

---

## Сообщество

Общайтесь с нами:

- Telegram: <https://t.me/ErisPulse>
- QQ-группа: <https://qm.qq.com/q/TOwnCmypcy>
- Группа Yunhu: <https://yhfx.jwznb.com/share?key=VWJL4fTWXepa&ts=1781889199>

Проект оказался полезен? Поддержите нашу дальнейшую разработку на [Afdian](https://ifdian.net/a/YingXinche)!

---

## Спонсорство

ErisPulse — это проект с открытым исходным кодом под лицензией MIT — весь код и документация всегда будут бесплатными и открытыми, спонсорство никогда не изменит этого.

[![ErisPulse Sponsors](https://raw.githubusercontent.com/ErisPulse/ErisPulse/Develop/v2/.github/assets/sponsors/sponsor-card.png)](https://ifdian.net/a/YingXinche)

---

## Star History

Если ErisPulse вам помог, поставьте Star ⭐ — это самый прямой способ показать проект большему числу разработчиков.

[![Star History Chart](https://api.star-history.com/svg?repos=ErisPulse/ErisPulse&type=Date)](https://star-history.com/#ErisPulse/ErisPulse&Date)

---

### Руководство по внесению вклада

Для благополучия проекта ErisPulse нужна и ваша помощь! Мы приветствуем любые формы вклада:

1. **Сообщения об ошибках** — создавайте баг-репорты в [GitHub Issues](https://github.com/ErisPulse/ErisPulse/issues)
2. **Запросы функций** — делитесь новыми идеями в [обсуждениях сообщества](https://github.com/ErisPulse/ErisPulse/discussions)
3. **Вклад в код** — перед отправкой PR прочитайте [стиль кода](docs/ru/styleguide/) и [руководство по внесению вклада](CONTRIBUTING.md)
4. **Улучшение документации** — помогайте развивать документацию и примеры кода

**Первый вклад?** Начните здесь 👉 [Первый вклад на практике](docs/ru/contributing/first-contribution.md)

[Присоединяйтесь к обсуждениям сообщества](https://github.com/ErisPulse/ErisPulse/discussions)

---

<div align="center">

### Благодарности

<img src=".github/assets/thanks.png" width="200" alt="Благодарность" />

Слой стандартизации основных адаптеров опирается на [спецификацию OneBot12](https://12.onebot.dev/) и извлекает из неё пользу.

Раннее развитие ErisPulse было бы невозможно без поддержки сообщества разработчиков Yunhu — многие идеи, адаптеры и практический опыт родились именно там.

Также благодарим всех разработчиков и авторов проектов, внёсших вклад в ErisPulse, экосистему OneBot и сообщество open source.

</div>