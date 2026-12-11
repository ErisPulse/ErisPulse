# Введение в разработку драйверов хранилища

> [!TIP]
> **Когда следует прочитать эту статью**: Когда вы хотите добавить в ErisPulse новый тип хранилища (собственную базу данных, Redis, облачное хранилище), чтобы `sdk.storage` мог напрямую использовать ваше хранилище, и бизнес-код при этом не требовал изменений. Если вы используете только sqlite / mysql / postgres, пропустите эту статью и посмотрите [Backend хранилища](../../advanced/storage-backends.md).

Следуя этой инструкции, вы получите драйвер хранилища, который можно установить и зарегистрировать одним пакетом, а его включение осуществляется изменением конфигурации.

## Создание с помощью epsdk create

Средство для создания SDK напрямую генерирует каркас с теми же параметрами, что и шаблонный репозиторий (четыре компонента: ConfigClass / I18nClass / Dialect / Storage + register, объявление точки входа и автономное тестирование):

```bash
epsdk create driver -n MyStorage --driver-category storage
```

Интерактивный режим `epsdk create`, выбрав `4. Driver`, затем `1. Storage`, эквивалентен. Категории драйверов `client` / `server` находятся в планах, выбор которых пока не активен и не генерирует проект. Сгенерированная директория `MyStorage/`: реализация драйвера находится в `src/erispulse_my_storage/driver.py`, после чего достаточно заменить имя регистрации и детали диалекта, как указано в следующем списке переименований.

## Начало с шаблона

Репозиторий шаблона содержит структуру, локальные тесты и CI-проверки:

```bash
git clone https://github.com/ErisPulse/ErisPulse-StorageDriverTemplate.git my-storage
cd my-storage
```

Структура шаблона:

```
my-storage/
├── pyproject.toml                          # entry-points для erispulse.driver.storage
├── src/erispulse_storage_template/
│   ├── __init__.py                         # Импорт вызывает register()
│   └── driver.py                           # ConfigClass + I18nClass + Dialect + Storage
└── tests/                                  # Локальные модульные тесты (без подключения к базе данных)
```

## Список изменений имен

В четырех местах имена должны быть одинаковыми, если изменить одно, но не изменить другое, то пакет не зарегистрируется или конфигурация не будет прочитана:

| Место | Значение шаблона | Изменить на |
|---|---|---|
| Папка пакета / `pyproject.toml` поле `name` | `erispulse_storage_template` / `ErisPulse-StorageDriverTemplate` | Название вашего пакета |
| `TemplateDialect.name` | `template` | Регистрационное имя (например, `mydb`) |
| Ключ entry-point в `pyproject.toml` | `template` | То же регистрационное имя |
| Путь ключа i18n | `core.storage.cfg.template.*` | `core.storage.cfg.<регистрационное имя>.*` |

Регистрационное имя одновременно является именем секции конфигурации: `ErisPulse.storage.<регистрационное имя>`.

## Объявление зависимостей драйвера

Зависимости клиентов баз данных объявляются вашим пакетом и устанавливаются вместе с пакетом, фреймворк не устанавливает никаких зависимостей во время выполнения:

```toml
[project]
dependencies = [
    "ErisPulse>=x.y.z,<3",
    "your-db-client>=x.y.z",
]

[project.entry-points."erispulse.driver.storage"]
mydb = "erispulse_storage_mydb"
```

В диалекте используется `driver_module` для объявления имени импорта клиента, при отсутствии фреймворк выдает ошибку и указывает инструкции по установке:

```python
class MyDialect(SQLDialect):
    name = "mydb"
    driver_module = "your_db_client"
```

## Установка и включение

```bash
pip install -e .
```

`config/config.toml`:

```toml
[ErisPulse.storage]
backend = "mydb"

[ErisPulse.storage.mydb]
host = "127.0.0.1"
port = 5432
database = "erispulse"
```

Параметры конфигурации объявляются в вашем `ConfigClass`, отсутствующие параметры берутся со значением по умолчанию поля.

## Проверка регистрации

```python
from ErisPulse.Core.storage import get_registered_backends

print(get_registered_backends())   # Регистрация успешна, если присутствует 'mydb'
```

Все бизнес-коды должны использовать фасад, а не импортировать классы бэкенда напрямую:

```python
from ErisPulse import sdk

await sdk.storage.aset("greeting", {"hello": "world"})
value = await sdk.storage.aget("greeting")
```

## Далее

- Хотите разобраться в соглашениях между именами регистрации / диалектами / секциями конфигурации / ключами i18n, или реализовать пулы соединений и исполнительные воронки → [Основные концепции драйвера](core-concepts.md)
- Драйвер должен быть опубликован для использования другими, или поведение на реальном устройстве не соответствует ожиданиям → [Лучшие практики драйвера](best-practices.md)
- Хотите просто узнать, какой из существующих бэкендов выбрать и как заполнить параметры подключения → [Хранилища бэкендов](../../advanced/storage-backends.md)