# Введение в разработку расширений CLI

> [!TIP]
> **Когда нужно читать эту статью**: если вы хотите добавить подкоманду в `epsdk` (управление проектом, генератор шаблонов, инструмент диагностики, публикации), чтобы она появлялась в справке при установке пакета. Если вы хотите использовать существующие команды, пропустите эту статью и ознакомьтесь с [справочником CLI](../../user-guide/cli-reference.md).

Следуя этой инструкции, вы получите внешнюю команду `epsdk <ваша команда>`.

## Генерация с помощью epsdk create

Средство генерации шаблонов SDK создает структуру, соответствующую шаблонному репозиторию (подкласс Command, объявление точки входа, скрипты для автономного тестирования и ручного предварительного просмотра):

```bash
epsdk create cli -n MyCommand
```

В интерактивном режиме `epsdk create` выберите `3. CLI` — это эквивалентно. В результате будет создан каталог `MyCommand/`, реализация команды находится в `src/erispulse_my_command/command.py`, в `pyproject.toml` уже объявлены точки входа `erispulse.cli.commands`; замените имена команды и пути классов, как указано ниже.

## Начало с шаблона

```bash
git clone https://github.com/ErisPulse/ErisPulse-CliTemplate.git my-cli
cd my-cli
```

Структура шаблона:

```
my-cli/
├── pyproject.toml                          # entry-points组 erispulse.cli.commands
├── src/erispulse_cli_template/
│   ├── __init__.py                         # __version__
│   └── command.py                          # DemoCommand(Command)
└── tests/
    ├── test_command.py                     # Автономные тесты
    └── manual/preview.py                   # Локальный предварительный просмотр, не зависит от сканирования точек входа
```

## Список замен

| Место | Значение шаблона | Заменить на |
|---|---|---|
| Директория пакета / `name` в `pyproject.toml` | `erispulse_cli_template` / `ErisPulse-CliTemplate` | Ваше имя пакета |
| Имя класса команды `name` | `demo` | Ваше имя подкоманды |
| `aliases` | `["dm"]` | Ваши сокращения |
| Ключ и значение entry-point в `pyproject.toml` | `demo = "erispulse_cli_template.command:DemoCommand"` | Ссылка на ваш класс |

## Реализация команды

Метод `add_arguments` только регистрирует параметры, а `execute` только выполняет, оба метода синхронные:

```python
from argparse import ArgumentParser, Namespace

from ErisPulse.CLI.base import Command


class HelloCommand(Command):
    name = "hello"
    description = "Вывести приветствие"
    aliases = ["hi"]
    category = "misc"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--name", default="ErisPulse", help="Имя")

    def execute(self, args: Namespace) -> None:
        print(f"Привет, {args.name}")
```

## Объявление точки входа

```toml
[project.entry-points."erispulse.cli.commands"]
hello = "erispulse_cli_hello.command:HelloCommand"
```

Точка входа может указывать на подкласс `Command`, а также на модуль с несколькими подклассами `Command` — в последнем случае все подклассы внутри модуля будут зарегистрированы по очереди.

## Установка и проверка

```bash
pip install -e .
epsdk hello --name Мир
epsdk hi --name Мир
epsdk --help
```

Справка группируется по `category`, и ваша команда появится в соответствующей группе.

## Локальный просмотр

Можно просматривать команду без установки пакета (встроен в шаблон, это ручной скрипт, не входит в CI):

```bash
PYTHONPATH=src python tests/manual/preview.py hello --name Мир
PYTHONPATH=src python tests/manual/preview.py hello --help
```

## Дальнейшие шаги

- Хотите разобраться в значениях `category`, механизме обнаружения, зависимостях и fallback для i18n → [Основные понятия расширений CLI](core-concepts.md)
- Команда будет опубликована для использования другими → [Лучшие практики расширений CLI](best-practices.md)
- Хотите узнать, как использовать существующие команды → [Справочник CLI](../../user-guide/cli-reference.md)