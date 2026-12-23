# Руководство по публикации и магазину модулей

> [!TIP]
> **Когда нужно читать эту статью**: при публикации проекта в PyPI / магазин модулей. Если не нужно, можно пропустить, это не повлияет на использование других функций.

Опубликуйте свой модуль или адаптер в магазине модулей ErisPulse, чтобы другие пользователи могли легко найти и установить ваш проект.

## Обзор магазина модулей

Магазин модулей ErisPulse — это централизованная система регистрации модулей, через которую пользователи могут просматривать, искать и устанавливать модули и адаптеры, предоставленные сообществом, с помощью инструментов командной строки.

### Просмотр и обнаружение

```bash
# Показать все доступные пакеты
epsdk list-remote

# Показать только модули
epsdk list-remote -t modules

# Показать только адаптеры
epsdk list-remote -t adapters

# Принудительное обновление списка удалённых пакетов
epsdk list-remote -r
```

Вы также можете посетить [официальный сайт ErisPulse](https://www.erisdev.com/#market) или [ErisPulse Workbench](https://workbench.erisdev.com/) для просмотра списка модулей онлайн. Все функции работы с аккаунтом, модулями и доменами хостинга описаны в [ErisPulse Workbench](../ecosystem/workbench.md).

### Поддерживаемые типы публикаций

| Тип | Описание | Группа entry-point |
|------|------|----------------|
| Модуль (Module) | Расширение функциональности бота, реализация бизнес-логики | `erispulse.module` |
| Адаптер (Adapter) | Подключение к новым платформам сообщений | `erispulse.adapter` |

## Быстрая публикация

Весь процесс состоит из трёх шагов: настройка проекта → публикация в PyPI → отправка в магазин модулей.

### 1. Настройка pyproject.toml

Убедитесь, что в корне проекта есть `pyproject.toml`, `README.md`, и настройте entry-points в зависимости от типа:

#### Модуль

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "Описание функциональности модуля"
requires-python = ">=3.11"
license = { text = "MIT" }
authors = [ { name = "yourname" } ]
dependencies = [
    "ErisPulse>=2.0.0",
]

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

#### Адаптер

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "Описание функциональности адаптера"
requires-python = ">=3.11"

[project.entry-points."erispulse.adapter"]
"myplatform" = "MyAdapter:MyAdapter"
```

> **Важно**: Рекомендуется начинать имя пакета с `ErisPulse-`, чтобы пользователи могли легко распознать пакеты экосистемы ErisPulse. Ключ entry-point (например, `"MyModule"`) будет использоваться как имя модуля в SDK.

### 2. Публикация в PyPI

```bash
# Сборка + публикация (требуется аккаунт PyPI)
pip install build twine
python -m build
python -m twine upload dist/*
```

После успешной публикации проверьте установку:

```bash
pip install ErisPulse-MyModule
```

### 3. Публикация в магазине модулей (ErisPulse Workbench)

Публикация и аутентификация модулей осуществляется через **ErisPulse Workbench**: **[https://workbench.erisdev.com/](https://workbench.erisdev.com/)**. После отправки модуль будет добавлен в индекс магазина через `repository_dispatch`, и после завершения workflow модуль появится в магазине (обычно за несколько минут). Подробности о входе в Workbench, токенах, привязке и доменах хостинга см. в [ErisPulse Workbench](../ecosystem/workbench.md).

#### Способ 1: Веб-интерфейс (рекомендуется для первого использования)

1. Откройте Workbench и войдите с помощью аккаунта **GitHub / Codeberg** (модули, созданные ранее, можно найти на странице модуля и выбрать «Вернуть принадлежность»)
2. Слева выберите «Добавить новый модуль» → заполните форму: имя / тип (module · adapter) / имя пакета PyPI / описание (не менее 10 символов) / автор / адрес репозитория (github.com или codeberg.org) / категория (1 Инструменты · 2 Развлечения · 3 Управление · 4 Уведомления · 5 ИИ · 6 Платформы · 7 Анализ) / теги / минимальная версия SDK
3. Отправка модуля активирует его и помечает как «Не проверено» (это означает, что модуль ещё не прошёл официальную проверку; при установке пользователи получат предупреждение о риске и должны будут подтвердить); после прохождения проверки статус изменится на «Проверено»

#### Способ 2: API (для CLI / CI сценариев)

**① Создание токена доступа**: на странице Workbench «Открытые интерфейсы → Токены доступа» → введите имя → «Создать токен». Формат: `epat_` + 40 шестнадцатеричных символов, **показывается только при создании**; при включённой двухфакторной аутентификации можно поставить галочку «Без динамического кода», и после этого для чувствительных интерфейсов больше не потребуется `totp_code`.

**② Правила вызова**:

```http
Authorization: Bearer epat_…
Content-Type: application/json
```

Тело запроса должно быть **UTF-8 закодированным JSON**. В Windows терминал по умолчанию использует GBK, и при отправке кириллицы она будет записана в виде не-UTF-8 байтов, что приведёт к отказу сервера (ошибка `415 ENCODING_INVALID` и указание проблемного поля) — сначала выполните `chcp 65001`, или сохраните тело запроса в файле UTF-8 и отправьте через `curl --data-binary @body.json`.

**③ Отправка модуля**:

```bash
curl -X POST https://workbench.erisdev.com/api/modules/submit \
  -H "Authorization: Bearer epat_…" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "MyModule",
    "type": "module",
    "package": "ErisPulse-MyModule",
    "description": "Описание модуля, не менее 10 символов",
    "author": "Your Name",
    "repository": "https://github.com/you/MyModule",
    "category": 1,
    "tags": ["Инструменты"],
    "i18n": ["zh", "en"],
    "min_sdk_version": ">=2.7.0"
  }'
```

**④ Запрос и управление**: `GET /api/modules/ops?name=MyModule&type=module` для проверки статуса публикации и проверки; `POST /api/modules/manage` для редактирования, подтверждения или удаления; `POST /api/modules/batch` для массовых операций. Полный список эндпоинтов см. в встроенном «Документе» Workbench (токены / привязка / управление модулями / FAQ).

### 4. Управление опубликованными модулями

Войдите в Workbench → «Список модулей» → на странице своего модуля можно редактировать описание, репозиторий, теги и т.д. (номер версии будет автоматически синхронизирован с PyPI), удалить модуль, начать процесс привязки; для API используйте эндпоинты `manage` / `batch`.

> Новые модули могут появиться в списке через несколько минут.

## Обновление опубликованных модулей

1. Обновите `version` в `pyproject.toml`
2. Пересоберите и перезагрузите: `python -m build && python -m twine upload dist/*`
3. Магазин модулей автоматически синхронизирует последнюю версию с PyPI

Пользователи могут обновить модуль с помощью `epsdk upgrade MyModule`.

## Список проверки перед публикацией

Перед отправкой на PyPI, пожалуйста, проверьте следующее:

### Качество кода

- [ ] Все публичные API имеют аннотации типов (подписи и возвращаемые значения функций)
- [ ] Все публичные методы имеют строку документации (формат `"""..."""`, включая `:param` / `:return` / `:raises`)
- [ ] Пройдено `ruff check` (без предупреждений)
- [ ] Крытие тестами ≥ 80%
- [ ] Пройдены все тесты `pytest`

### Совместимость

- [ ] В `pyproject.toml` указан минимальный SDK: `dependencies = ["ErisPulse>=x.y.z"]`
- [ ] В `get_meta()` указан минимальный SDK: `ModuleMeta(min_sdk_version="x.y.z")` (для адаптеров используется свойство класса `min_sdk_version`; для драйверов — свойство модуля; для CLI-расширений — свойство подкласса `Command`) — при низкой версии SDK в среде пользователя фреймворк будет явно сообщать об ошибке и пропускать загрузку, а не генерировать трудно отслеживаемые исключения во время выполнения
- [ ] Протестировано на Python 3.11 / 3.12 / 3.13 / 3.14 / 3.15
- [ ] Протестировано на целевой операционной системе (Windows / Linux / macOS, если применимо)
- [ ] Нет циклических зависимостей

### Конфигурация

- [ ] При использовании декларативной конфигурации (`ConfigClass` + `BaseConfig` / `BotAccountConfig`), поля конфигурации имеют `description` (рекомендуется в формате i18n) и метаданные `ui`
- [ ] Если зарегистрированы ключи перевода i18n, они покрывают все 5 языков (zh-CN / zh-TW / en / ja / ru)
- [ ] Чувствительные поля помечены `secret=True`

### Документация

- [ ] `README.md` содержит инструкции по установке и примеры использования
- [ ] `README.md` объясняет способ конфигурации (пример файла конфигурации + переменные окружения)
- [ ] `CHANGELOG.md` содержит все изменения
- [ ] Адаптер обновил документацию по особенностям платформы (поддерживаемые типы Send, типы событий и т.д.)

### Публикация

- [ ] `pyproject.toml` версия обновлена
- [ ] Сборка прошла успешно: `python -m build`
- [ ] Отправлено на PyPI: `python -m twine upload dist/*`
- [ ] Установка проверена: `pip install ErisPulse-xxx && epsdk run`

## Тестирование в режиме разработки

Перед публикацией можно протестировать локально в режиме редактирования:

```bash
epsdk install -e /path/to/MyModule
# или
pip install -e /path/to/MyModule
```

## Часто задаваемые вопросы

### Нужно ли имя пакета начинать с `ErisPulse-`?

Не обязательно, но рекомендуется. Это поможет пользователям легко распознавать пакеты экосистемы ErisPulse на PyPI.

### Можно ли зарегистрировать несколько модулей в одном пакете?

Да. Добавьте несколько пар ключ-значение в `entry-points`:

```toml
[project.entry-points."erispulse.module"]
"ModuleA" = "MyPackage:ModuleA"
"ModuleB" = "MyPackage:ModuleB"
```

### Сколько времени занимает проверка?

Обычно 1–3 рабочих дня. Статус проверки можно увидеть в «Моих модулях» в магазине модулей.

## Распространение приложений через Docker-образы

Если ваше приложение не подходит для публикации на PyPI (например, содержит приватные зависимости или требует предварительной настройки окружения), вы можете опубликовать Docker-образ через **GitHub Container Registry (GHCR)**, чтобы другие пользователи могли запускать его с помощью `docker pull`.

### Сценарии использования

- У вас есть **полное приложение-бот** (модуль + конфигурация + точка входа), которое вы хотите распространить одним кликом
- Модуль/адаптер зависит от **приватных пакетов** или имеет специальный процесс установки, который не подходит для PyPI
- Вы хотите предоставить **готовое решение**, которое можно запустить без дополнительных действий, чтобы снизить порог входа для пользователей

### 1. Создание Dockerfile

Создайте образ на основе официального образа ErisPulse, добавив только ваш модуль:

```dockerfile
FROM erispulse/erispulse:latest

LABEL org.opencontainers.image.title="ErisPulse-MyModule" \
      org.opencontainers.image.description="Описание модуля" \
      org.opencontainers.image.url="https://github.com/yourname/ErisPulse-MyModule" \
      org.opencontainers.image.source="https://github.com/yourname/ErisPulse-MyModule"

COPY pyproject.toml README.md ./
COPY MyModule/ ./MyModule/

RUN uv pip install --system -e .
```

Если модулю нужны дополнительные системные зависимости (например, клиент SSH), добавьте их после `RUN uv pip install`:

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*
```

> `erispulse/erispulse:latest` уже включает ErisPulse, ErisPulse-Dashboard, Python-интерпретатор и uv, поэтому их не нужно повторно устанавливать.

### 2. Создание GitHub Actions workflow

Создайте файл `.github/workflows/docker-publish.yml`:

```yaml
name: Публикация Docker-образа

on:
  workflow_dispatch:
  push:
    branches:
      - main
    tags:
      - "v*"

permissions:
  contents: read
  packages: write

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: ${{ github.repository_owner }}/my-bot

jobs:
  docker-publish:
    runs-on: ubuntu-latest

    steps:
      - name: Клонирование кода
        uses: actions/checkout@v4

      - name: Настройка QEMU (поддержка нескольких архитектур)
        uses: docker/setup-qemu-action@v3

      - name: Настройка Docker Buildx
        uses: docker/setup-buildx-action@v3

      - name: Вход в GitHub Container Registry
        uses: docker/login-action@v3
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Извлечение метаданных Docker
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}
          tags: |
            type=semver,pattern={{version}}
            type=semver,pattern={{major}}.{{minor}}
            type=raw,value=latest

      - name: Сборка и отправка Docker-образа
        uses: docker/build-push-action@v6
        with:
          context: .
          file: ./Dockerfile
          platforms: linux/amd64,linux/arm64
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
```

> `GITHUB_TOKEN` предоставляется автоматически GitHub Actions, не нужно создавать ключ вручную.

### 3. Запуск сборки

Сборка запускается при отправке кода или теге:

```bash
# Отправка на ветку main
git push origin main

# Или создание тега
git tag v1.0.0
git push origin v1.0.0
```

Также можно запустить вручную на странице **Actions** в репозитории.

### 4. Настройка образа как публичного

По умолчанию образы GHCR являются **private**, и для их использования другими пользователями без входа нужно изменить настройки на **public**:

1. Перейдите в репозиторий → **Packages** → выберите нужный пакет
2. **Package settings** → **Danger Zone** → **Change visibility** → **Public**

### 5. Использование пользователем

После завершения сборки пользователи могут запустить образ одной командой:

```bash
docker run -d \
  --name my-bot \
  -p 8000:8000 \
  -v $(pwd)/config:/app/config \
  -e TZ=Asia/Shanghai \
  -e ERISPULSE_DASHBOARD_TOKEN=your-token \
  --restart unless-stopped \
  ghcr.io/<your-username>/my-bot:latest
```

Или с помощью `docker-compose.yml`:

```yaml
services:
  my-bot:
    image: ghcr.io/<your-username>/my-bot:latest
    container_name: my-bot
    ports:
      - "8000:8000"
    volumes:
      - ./config:/app/config
    environment:
      - TZ=Asia/Shanghai
      - ERISPULSE_DASHBOARD_TOKEN=${ERISPULSE_DASHBOARD_TOKEN:-}
    restart: unless-stopped
```

### Публикация в Docker Hub

Для публикации в Docker Hub расширьте workflow, добавив вход в Docker Hub и указав адрес Docker Hub в `images`:

```yaml
      - name: Вход в Docker Hub
        uses: docker/login-action@v3
        with:
          registry: docker.io
          username: ${{ secrets.DOCKERHUB_USERNAME }}
          password: ${{ secrets.DOCKERHUB_TOKEN }}

      - name: Извлечение метаданных Docker
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: |
            docker.io/<your-dockerhub-username>/my-bot
            ghcr.io/${{ github.repository_owner }}/my-bot
```

> Необходимо добавить `DOCKERHUB_USERNAME` и `DOCKERHUB_TOKEN` в **Settings → Secrets** репозитория.

### Docker-образ vs PyPI публикация

| Характеристика | Docker-образ (GHCR) | PyPI публикация |
|------|---------------------|-----------|
| Способ распространения | `docker pull` для запуска | `pip install` + ручная конфигурация |
| Область применения | Полные приложения/решения | Отдельные модули/адаптеры |
| Приватные зависимости | Поддерживается из коробки | Требует приватного PyPI-источника |
| Магазин модулей | Не поддерживается | Можно отправить в магазин модулей |
| Многоархитектурность | Поддерживает amd64/arm64 | Независим от архитектуры |

Оба способа не исключают друг друга — вы можете одновременно публиковать модуль на PyPI для магазина модулей и предоставлять готовый Docker-образ через GHCR.

## Дальнейшие действия

### Проверка качества перед публикацией

- [Тестирование модулей (ErisPulse-Testing)](testing.md) — используйте автоматизированные тесты для проверки пунктов списка
- [Лучшие практики модулей](modules/best-practices.md) / [Лучшие практики адаптеров](adapters/best-practices.md) — завершающие шаги по инженерной подготовке перед публикацией

### После публикации: как пользователи могут использовать

- [Команды CLI](../user-guide/cli-reference.md) — действия пользователей: `epsdk install` / `epsdk upgrade`
- [Руководство по особенностям платформы](../platform-guide/README.md) — место, где авторы адаптеров могут поддерживать документацию по платформе