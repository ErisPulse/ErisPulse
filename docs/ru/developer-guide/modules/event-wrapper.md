# Документация по классу Event

> [!NOTE]
> **Обязательное чтение для разработчиков L1** — одна из пяти ключевых статей в "Читательской дорожке" главной страницы. Необходимо для разработки модулей.

Параметр `event` в обработчиках, благодаря классу Event, может напрямую использовать `.get_text()` / `.reply()` / `.wait_reply()`. В этой статье представлен полный список методов — обращайтесь к ней при написании обработчиков событий, все методы и их поведение здесь описаны.

## Добавление аннотаций типа для параметра event

Параметр `event` в обработчиках событий — это **обёртка Event** (подкласс dict). **Рекомендуется** добавлять аннотацию `Event` (работает и без аннотации, но она полезна для автодополнения в IDE и статической проверки):

```python
from ErisPulse.Core.Event import Event

@message.on_private_message()
async def handler(event: Event):
    text = event.get_text()   # IDE автоматически подсказывает все удобные методы
    await event.reply(text)   # Опечатки будут обнаружены на этапе статической проверки
```

Без аннотации IDE не распознаёт методы Event (`get_text()` / `reply()` / `wait_reply()` / методы расширения платформы не подсказываются), приходится полагаться на память.

> **Внимание:** `event` в обработчиках событий — это **обёртка Event** (аннотация `Event`); `event` в методах жизненного цикла модуля `on_load` / `on_unload` — это обычный **dict** (аннотация `dict`), не путайте их.

## Основные особенности

- **Полная совместимость со словарём**: Event наследуется от dict
- **Удобные методы**: Предоставляются множество удобных методов
- **Доступ через точку**: Поддерживается доступ к полям события через точку
- **Обратная совместимость**: Все методы необязательны

## Основные методы и поля

```python
from ErisPulse.Core.Event import command, Event

@command("info")
async def info_command(event: Event):
    event_id = event.get_id()
    platform = event.get_platform()
    time = event.get_time()
    print(f"ID: {event_id}, Платформа: {platform}, Время: {time}")
```

## Методы сообщений

```python
from ErisPulse.Core.Event import message, Event

@message.on_private_message()
async def private_handler(event: Event):
    text = event.get_text()
    user_id = event.get_user_id()
    nickname = event.get_user_nickname()
    await event.reply(f"Привет, {nickname}!")
```

## Определение типа сообщения

```python
from ErisPulse.Core.Event import message, Event

@message.on_group_message()
async def group_handler(event: Event):
    is_private = event.is_private_message()
    is_group = event.is_group_message()
    is_at = event.is_at_message()
    await event.reply(f"Тип: {'Личное сообщение' if is_private else 'Группа'}")
```

## Ответы

```python
from ErisPulse.Core.Event import command, Event

@command("ask")
async def ask_command(event: Event):
    await event.reply("Введите ваше имя:")
    reply = await event.wait_reply(timeout=30)
    if reply:
        name = reply.get_text()
        await event.reply(f"Привет, {name}!")

@command("price")
async def price_command(event: Event):
    await event.reply("Введите сумму (например: 5元):")
    # Ответ должен соответствовать регулярному выражению, иначе ждём до таймаута
    reply = await event.wait_reply(timeout=30, regex=r"\d+\s*元")
    if reply:
        await event.reply(f"Получена сумма: {reply.get_text()}")
```

#### Помимо reply: send_chain

Для сценариев, где `reply()` не подходит — специальные методы платформы (например, Expire/Board), последовательные модификаторы, отправка без содержимого — используйте `event.send_chain`, чтобы получить цепочку отправки с уже заданным целевым и отправляющим аккаунтом, свободно добавляйте модификаторы и отправляйте:

```python
await event.send_chain.At(event.user_id).Text("Содержимое")     # Цепочка модификаторов + отправка
```

Список методов модификаторов см. в [Спецификации методов отправки](../../standards/send-method-spec.md).

## Расширенные возможности интерактивных сессий

> [!NOTE]
> Эти возможности доступны в ErisPulse **2.8.0+**.

```python
# Напоминание сессии: если 5 минут без ответа, напомнить, после ответа отменить
reminder = event.remind(300, "Ещё здесь? Если не хочешь, напиши «выход»")
reminder.cancel()  # Можно также отменить вручную

# Повышение приоритета: при таймауте обязательно выполнить, например, уведомить администратора
event.escalate(1800, lambda e: notify_master("Тикет просрочен"))

# Ожидание нескольких ответов: ждём "подтверждение" и "отказ", срабатывает первый
which, reply = await event.select(
    event.expect(pattern="подтверждение*", user="10001"),
    event.expect(pattern="отказ*", user="10002"),
    timeout=60,
)
if which is None:
    await event.reply("Таймаут, не получено одобрение")

# Ожидание в сессии: ответы из любой переписки в группе подходят (совместная работа)
reply = await event.wait_reply(session=True, prompt="Кто-нибудь поможет?")

# История сообщений сессии: последние 20 сообщений текущей сессии (включая бота, контекст для ИИ, база для предотвращения повтора)
messages = await event.history(20)

# Транзакции сообщений: при ошибке автоматически отменяются отправленные в транзакции сообщения
async with event.message_tx():
    await event.reply("Обработка, подождите...")
    result = await do_something()
    await event.reply(f"Готово: {result}")
```

## Получение информации о команде

```python
from ErisPulse.Core.Event import command, Event

@command("cmdinfo")
async def cmdinfo_command(event: Event):
    cmd_name = event.get_command_name()
    cmd_args = event.get_command_args()
    await event.reply(f"Команда: {cmd_name}, Параметры: {cmd_args}")
```

## Методы уведомлений

```python
from ErisPulse.Core.Event import notice, Event

@notice.on_friend_add()
async def friend_add_handler(event: Event):
    await event.reply("Добро пожаловать в друзья!")
```

## Справочник методов

### Основные методы

#### Основная информация о событии
- `get_id()` - Получить ID события
- `get_time()` - Получить временную метку события (Unix, секунды)
- `get_type()` - Получить тип события (message/notice/request/meta)
- `get_detail_type()` - Получить подробный тип события (private/group/friend и т.д.)
- `get_platform()` - Получить название платформы

#### Информация о боте
- `get_self_platform()` - Получить название платформы бота
- `get_self_user_id()` - Получить ID пользователя бота
- `get_self_bot_id()` - Получить идентификатор входящего бота (область / идентичность / учетная запись: `self.user_id` имеет приоритет, при отсутствии используется `self.account_id`)
- `get_self_account_id()` - Получить ID аккаунта бота (направление исходящего маршрута: `self.account_id` имеет приоритет, `get_file` / `Using` и другие исходящие вызовы привязываются к этому аккаунту)
- `get_self_info()` - Получить полную информацию о боте в виде словаря

#### Идентификаторы сессии
- `get_target_id()` - Получить единый идентификатор цели (для групповых чатов возвращает `group_id`, для каналов — `channel_id`, для личных сообщений — `user_id`, возвращается первое непустое значение в порядке group → channel → guild → thread → user)
- `get_session_id()` - Получить уникальный идентификатор сессии, формат: `{platform}:{detail_type}:{target_id}`

### Методы событий сообщений

#### Содержание сообщения
- `get_message()` - Получить массив сообщений в формате OneBot12
- `get_alt_message()` - Получить альтернативный текст сообщения
- `get_text()` - Получить чистый текст (альтернативный текст сообщения)
- `get_message_text()` - Получить чистый текст (альтернативный текст сообщения)

#### Информация об отправителе
- `get_user_id()` - Получить ID пользователя-отправителя
- `get_user_nickname()` - Получить никнейм отправителя
- `get_sender()` - Получить полную информацию об отправителе в виде словаря

#### Информация о группе/канале
- `get_group_id()` - Получить ID группы (для сообщений в группе)
- `get_channel_id()` - Получить ID канала (для сообщений в канале)
- `get_guild_id()` - Получить ID сервера (для сообщений на сервере)
- `get_thread_id()` - Получить ID темы/подканала (для сообщений в теме)

#### Связанные с @ упоминаниями
- `has_mention()` - Содержит ли сообщение упоминание бота
- `get_mentions()` - Получить список всех упомянутых пользователей

### Определение типа сообщения

#### Основные проверки
- `is_message()` - Является ли событие сообщением
- `is_private_message()` - Является ли сообщение личным
- `is_group_message()` - Является ли сообщение групповым
- `is_at_message()` - Является ли сообщение упоминанием (альтернативное название `has_mention()`)

### Методы уведомлений

#### Информация об операторе
- `get_operator_id()` - Получить ID оператора
- `get_operator_nickname()` - Получить никнейм оператора

#### Определение типа уведомления
- `is_notice()` - Является ли событие уведомлением
- `is_group_member_increase()` - Событие увеличения участников группы
- `is_group_member_decrease()` - Событие уменьшения участников группы
- `is_friend_add()` - Событие добавления друга (соответствует `detail_type == "friend_increase"`)
- `is_friend_delete()` - Событие удаления друга (соответствует `detail_type == "friend_decrease"`)

### Методы запросов

#### Информация о запросе
- `get_comment()` - Получить комментарий к запросу

#### Определение типа запроса
- `is_request()` - Является ли событие запросом
- `is_friend_request()` - Является ли запросом добавления друга
- `is_group_request()` - Является ли запросом в группу

#### Одобрение/отклонение запроса (approve / reject)

Регистрация обработчика запросов и принятие решения:

```python
from ErisPulse.Core.Event import request

@request.on_friend_request()
async def handle_friend(event):
    request_id = event.get_request_id()   # Идентификатор запроса (при отсутствии approve/reject выбрасывает ValueError)
    if event.get_comment() == "暗号":
        result = await event.approve()    # Одобрить (с комментарием: approve(comment="欢迎") )
    else:
        result = await event.reject()     # Отклонить
    if result.get("status") != "ok":
        # Стандартный формат ответа, при ошибке message объясняет причину (например, 34001: запрос просрочен)
        pass

@request.on_group_request()               # Запрос в группу / приглашение
async def handle_group(event):
    await event.approve()
```

> Действия по одобрению/отклонению выполняются через DSL адаптера `Request`. Формат ответа, коды ошибок и требования к реализации адаптера см. в [спецификации действий запроса](../../standards/request-action-spec.md). Также доступен универсальный регистратор `request.on_request()` (без различения типов).

#### Управление цепочкой (done / is_processed / is_stopped)

- `done(claim=True)` - Подтвердить (по умолчанию) или просто блокировать последующие низкоприоритетные обработчики
- `is_processed()` - Было ли событие уже подтверждено
- `is_stopped()` - Была ли цепочка обработки события остановлена

Полная семантика подтверждения и блокировки (взаимодействие приоритетов, подтверждение команд) см. в [введении к обработке событий · управление цепочкой: подтверждение и блокировка](../../getting-started/event-handling.md#链路控制认领与阻断).

### Функции ответа

#### Основной ответ
- `reply(content, method="Text", at_sender=False, quote=False, at_users=None, reply_to=None, at_all=False, via=None, **kwargs)` - Общий метод ответа
  - `content`: Содержимое отправки (текст, URL и т.д.)
  - `method`: Метод отправки, по умолчанию "Text", доступны "Image"/"Voice"/"Video"/"File" и т.д.
  - `at_sender`: @ отправителя (автоматически извлекает user_id)
  - `quote`: Ссылка на текущее сообщение (автоматически извлекает message_id)
  - `at_users`: Список @ пользователей, например `["user1", "user2"]`
  - `reply_to`: Ручное указание ID сообщения для ответа
  - `at_all`: @ всех участников
  - `**kwargs`: Дополнительные параметры (например, user_id для метода Mention)

- `reply_ob12(message)` - Ответ в формате OneBot12
  - `message`: Список или словарь сообщений OneBot12, можно использовать MessageBuilder для построения

#### Проверка поддержки платформой
- `supports(method)` - Проверить, поддерживает ли платформа метод отправки (например, `"Image"` / `"Voice"`), возвращает `bool`
- `available_methods()` - Список всех доступных методов отправки на текущей платформе, возвращает список названий методов

#### Функция пересылки

> **Важно**: Функция пересылки должна реализовываться через Send DSL адаптера, Event-обёртка не предоставляет прямого метода пересылки.

```python
# Пересылка сообщения в группу
adapter = sdk.adapter.get(event.get_platform())
target_id = event.get_group_id()  # или указать другой ID группы
await adapter.Send.To("group", target_id).Text(event.get_text())
```

> **Развертывание с несколькими аккаунтами**: При отправке в рамках цепочки обработки событий **не требуется явно указывать аккаунт** — фреймворк в момент входа события вводит идентификатор аккаунта, связанный с событием, в контекст вызова, `Send` / `Api` / `Request` цепочки без явного указания автоматически привязываются к аккаунту, который инициировал событие (явное `Using()` имеет приоритет; в сценариях без контекста события, например таймеров, используется аккаунт по умолчанию). Таким образом, пересылка в примере выше будет выполнена от аккаунта, который получил это событие, без дополнительного кода.

#### Повторная обработка для нескольких аккаунтов

При наличии нескольких аккаунтов в одной физической группе одно и то же сообщение может быть получено каждым аккаунтом по отдельности. Фреймворк обрабатывает это по `ErisPulse.framework.cross_account_policy` (по умолчанию `off` — не связывает):

- `mark`: Последующие копии распределяются как обычно, но в верхнем уровне события вставляется поле `multi_receipt` (`{"event_id": ID первого полученного события, "self_id": аккаунт первого получателя}`) — модули могут читать это поле и самостоятельно определять, пропускать ли ответ
- `drop`: Копии отбрасываются на входе распределения, модули не видят
- **Преимущества упоминания**: Копии, где упоминание адресовано самому аккаунту (`self.user_id` / `self.account_id`), не участвуют в ассоциации (не вставляется `multi_receipt`, не отбрасываются) — модули, обрабатывающие события упоминаний (`on_at_message`), всегда получают свои собственные события
- **Привязка аккаунта к сессии**: `ErisPulse.framework.session_accounts` может точно привязать сессию к единственному аккаунту (только привязанному аккаунту сессия будет обрабатываться, другие копии отбрасываются; независимо от политики, преимущества упоминания сохраняются)

> Формат конфигурации, синтаксис префиксов и трёхуровневое разделение дубликатов см. в [основных концепциях адаптера](../adapters/core-concepts.md) и [описании конфигурационного файла](../../user-guide/configuration.md).

### Функция ожидания ответа

- `wait_reply(prompt=None, timeout=60.0, callback=None, validator=None, method="Text", pattern=None, regex=None)` - Ожидание ответа пользователя
  - `prompt`: Сообщение-подсказка, если указано, будет отправлено пользователю
  - `timeout`: Время ожидания (секунды), по умолчанию 60 секунд
  - `callback`: Функция обратного вызова, выполняется при получении ответа
  - `validator`: Функция проверки, используется для проверки корректности ответа
  - `method`: Метод отправки подсказки, по умолчанию "Text"
  - `pattern`: Шаблон глоб (glob) (`*` / `?` / `[seq]`), текст ответа должен соответствовать, в противном случае продолжается ожидание
  - `regex`: Регулярное выражение, текст ответа должен соответствовать (один из `pattern` или `regex`), в противном случае продолжается ожидание
  - Возвращает объект Event пользователя, при таймауте возвращает None

#### Интерактивные методы

- `confirm(prompt=None, timeout=60.0, yes_words=None, no_words=None, method="Text", hint=False)` - Подтверждение диалога
  - Возвращает `True` (подтверждение) / `False` (отрицание) / `None` (таймаут)
  - Встроенные слова подтверждения на китайском и английском автоматически распознаются, можно задать собственный набор слов
  - `method`: Метод отправки, по умолчанию "Text"; поддерживает "Image"/"Markdown" и другие не-текстовые методы
  - `hint`: Добавлять ли автоматически подсказку с вариантами (например, "（是/否）"), по умолчанию False

- `choose(prompt, options, timeout=60.0, method="Text", options_format="auto", merge_prompt=False, placeholder="{options}")` - Выбор из меню
  - `options`: Список текстов вариантов
  - Возвращает индекс варианта (от 0), при таймауте возвращает `None`
  - `method`: Метод отправки, по умолчанию "Text"; текстовые методы (Text/Markdown/md/Html/h5) по умолчанию объединяют варианты в конец
  - `options_format`: Формат вариантов (по умолчанию: "auto", автоматически выбирается в зависимости от метода)
    - `"auto"`: Markdown → маркированный список (`- 1.选项`), Html → нумерованный список (`<ol>`), остальные → простой текстовый список
    - `"list"`: Каждый вариант на отдельной строке, например ``1. 选项A\n2. 选项B``
    - `"inline"`: Варианты на одной строке, например ``1.A | 2.B``
    - `"md"`: Markdown маркированный список
    - `"html"`: Html нумерованный список
    - `callable`: Пользовательская функция, принимает ``list[str]`` и возвращает ``str``
  - `merge_prompt`: Принудительно объединять ли в одно сообщение, по умолчанию False
    - `False` (по умолчанию): Текстовые методы объединяют автоматически; не-текстовые методы сначала отправляют prompt, затем Text с вариантами
    - `True`: Независимо от метода объединяются в одно сообщение, отправляется с указанным методом
  - `placeholder`: Заполнитель для вставки вариантов, по умолчанию `{options}`; текст в prompt с этим тегом заменяется на варианты, если пустая строка, варианты всегда добавляются в конец

- `collect(fields, timeout_per_field=60.0)` - Сбор данных формы
  - `fields`: Список полей, каждое содержит `key`, `prompt`, необязательный `validator`, необязательный `method`
  - Возвращает словарь `{key: value}`, при таймауте любого поля возвращает `None`
  - Каждое поле может иметь ключ `method` для указания метода отправки, например при сборе изображения: `{"key": "avatar", "prompt": "请发送头像", "method": "Image"}`
  - Каждое поле может иметь ключ `options` (список), при наличии — поле становится выбором (автоматически вызывается choose)
  - Каждое поле может иметь ключи `options_format`, `merge_prompt`, `placeholder`, управляющие форматом вариантов, поведением объединения сообщений и заполнителем

- `wait_for(event_type="message", condition=None, timeout=60.0)` - Ожидание произвольного события
  - `condition`: Фильтрующая функция, возвращает `True` при совпадении
  - Возвращает соответствующий Event, при таймауте возвращает `None`

- `conversation(timeout=60.0)` - Создание контекста многошагового диалога
  - Возвращает объект `Conversation`, поддерживающий `say()`/`wait()`/`confirm()`/`choose()`/`collect()`/`stop()`
  - Свойство `is_active` указывает, активен ли диалог

#### Примеры интерактивных методов

**confirm() - Подтверждение диалога:**

```python
from ErisPulse.Core.Event import Event
@command("delete", help="删除数据")
async def delete_handler(event: Event):
    if await event.confirm("确定要删除所有数据吗？"):
        sdk.storage.delete("all_data")
        await event.reply("数据已删除")
    else:
        await event.reply("已取消")
```

**confirm() - С подсказкой:**

```python
# hint=True добавит в конец подсказки "（是/否）"
if await event.confirm("确定继续？", hint=True):
    await event.reply("已继续")
# Пользователь увидит: 确定继续？（是/否）
```

**choose() - Меню выбора:**

```python
from ErisPulse.Core.Event import Event
@command("color", help="选择颜色")
async def color_handler(event: Event):
    choice = await event.choose("请选择颜色：", ["红色", "绿色", "蓝色"])
    if choice is not None:
        colors = ["红色", "绿色", "蓝色"]
        await event.reply(f"你选择了：{colors[choice]}")
```

**choose() - Форматирование и объединение сообщений:**

```python
# inline формат: варианты отображаются в одной строке
choice = await event.choose("请选择：", ["A", "B", "C"], options_format="inline")
# Вывод: 1.A | 2.B | 3.C

# Пользовательская функция форматирования
choice = await event.choose("请选择：", ["猫", "狗"],
    options_format=lambda opts: " / ".join(opts))
# Вывод: 猫 / 狗

# options_format="auto" (по умолчанию): автоматически выбирается в зависимости от метода
# Markdown → маркированный список
choice = await event.choose(
    "## 请选择", ["猫", "狗"],
    method="Markdown",  # auto автоматически распознаёт как md-список
)
# Вывод:
# ## 请选择
# - 1. 猫
# - 2. 狗

# Html → нумерованный список
choice = await event.choose(
    "<h2>请选择</h2>", ["猫", "狗"],
    method="Html", merge_prompt=True,  # auto автоматически распознаёт как html-список
)
# Вывод:
# <h2>请选择</h2>
# <ol><li>1. 猫</li><li>2. 狗</li></ol>

# Режим объединения + заполнитель
choice = await event.choose(
    "## 请选择\n{options}\n请回复编号",
    ["猫", "狗"],
    method="Markdown", merge_prompt=True,
)

# Пользовательский заполнитель
choice = await event.choose(
    "请选择: [choices]",
    ["猫", "狗"],
    placeholder="[choices]",
)
```

**collect() - Сбор формы:**

```python
from ErisPulse.Core.Event import Event
@command("register", help="注册")
async def register_handler(event: Event):
    data = await event.collect([
        {"key": "name", "prompt": "请输入姓名："},
        {"key": "age", "prompt": "请输入年龄：",
         "validator": lambda e: e.get_text().isdigit()},
    ])
    if data:
        await event.reply(f"注册成功！{data['name']}，{data['age']}岁")
```

**Ответ с не-Text методами:**

```python
await event.reply("http://example.com/img.jpg", method="Image")
await event.reply("http://example.com/audio.mp3", method="Voice")

from ErisPulse.Core.Event import MessageBuilder
segments = MessageBuilder.text("看这张图：").image("http://example.com/img.jpg").build()
await event.reply_ob12(segments)
```

> Полное использование многошагового диалога с Conversation см. в [многошаговом диалоге](../../advanced/conversation.md).

### Информация о команде

#### Основа команды
- `get_command_name()` - Получить имя команды
- `get_command_args()` - Получить список аргументов команды
- `get_command_raw()` - Получить исходный текст команды
- `get_command_info()` - Получить полную информацию о команде в виде словаря
- `is_command()` - Является ли событие командой

### Исходные данные

- `get_raw()` - Получить исходные данные события платформы
- `get_raw_type()` - Получить исходный тип события платформы

### Платформенные расширения

Адаптер может регистрировать платформенно-специфичные методы для Event-обёртки. Методы доступны только на экземплярах Event для соответствующей платформы, при попытке доступа с других платформ будет выброшено `AttributeError`.

Методы платформы переопределяют встроенные методы через `Event.__getattribute__`, поэтому можно переопределить встроенные методы интеракции, такие как `confirm`, `choose`, `collect`, `wait_reply`, предоставив специфичную реализацию (например, кнопки, карточки). Встроенная реализация экспортируется как `_builtin_*` функции для переопределения.

```python
# Email событие - только методы email
event = Event({"platform": "email", "email_raw": {"subject": "Hello"}})
event.get_subject()      # ✅ Возвращает "Hello"
event.get_chat_type()    # ❌ AttributeError

# Telegram событие - только методы Telegram
event = Event({"platform": "telegram", "telegram_raw": {"chat": {"type": "private"}}})
event.get_chat_type()    # ✅ Возвращает "private"
event.get_subject()      # ❌ AttributeError

# Встроенные методы доступны всегда
event.get_text()         # ✅ На любой платформе
event.reply("hi")        # ✅ На любой платформе
```

### Запрос зарегистрированных методов

```python
from ErisPulse.Core.Event import get_platform_event_methods

methods = get_platform_event_methods("email")
# ["get_subject", "get_from", ...]
```

### Поддержка `hasattr` и `dir`

```python
hasattr(event, "get_subject")   # Возвращает True только при platform="email"
"get_subject" in dir(event)     # То же самое
```

### Расширение для всех платформ (шаблоны)

`register_event_method` и `register_event_mixin` поддерживают передачу `"*"` в качестве названия платформы, регистрируя методы, доступные на **всех** платформах. Подходит для функций, требующих переносимости, таких как AI-диалоги, управление контекстом и т.д.

```python
from ErisPulse.Core.Event.wrapper import register_event_method

@register_event_method("*")
async def ai_chat(self, prompt: str):
    # self — экземпляр Event, доступен к событию и встроенным методам
    await self.reply(f"AI: {prompt}")
```

После регистрации `event.ai_chat(...)` доступен в любом обработчике событий на любой платформе.

Приоритет разрешения методов (от высшего к низшему): платформенно-специфичные методы → методы со шаблоном → встроенные методы → доступ по ключу словаря.

> Способ регистрации расширений адаптерами см. в [API системы событий - Расширение для всех платформ (шаблоны)](../../api-reference/event-system.md#跨平台扩展通配符).

## Связанные документы

### Продолжение пути разработки модулей

- [Введение в разработку модулей](getting-started.md) - Создание первого модуля
- [Лучшие практики разработки модулей](best-practices.md) - Разработка качественных модулей

### Глубокое изучение интерактивных возможностей

- [Многошаговый диалог Conversation](../../advanced/conversation.md) - Полная система диалога, основанная на `wait_reply` (сбор, проверка, ветвление)