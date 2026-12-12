# Руководство по публикации и магазину модулей

> [!TIP]
> **Когда читать эту статью**: при публикации продукта в PyPI / магазин модулей. Если не требуется, пропустите, это не повлияет на использование других функций.

Опубликуйте модуль или адаптер, разработанный вами, в магазине модулей ErisPulse, чтобы другие пользователи могли легко находить и устанавливать ваш продукт.

## Обзор магазина модулей

Магазин модулей ErisPulse — это централизованный реестр модулей, через который пользователи могут просматривать, искать и устанавливать модули и адаптеры, предоставленные сообществом, с помощью инструментов командной строки.

### Просмотр и обнаружение

```bash
# Вывести список всех доступных пакетов
epsdk list-remote

# Показать только модули
epsdk list-remote -t modules

# Показать только адаптеры
epsdk list-remote -t adapters

# Принудительно обновить список доступных пакетов
epsdk list-remote -r
```

Вы также можете посетить [официальный сайт ErisPulse](https://www.erisdev.com/#market) или [ErisPulse Workbench](https://workbench.erisdev.com/) и онлайн просматривать список модулей. Все функции учетной записи, управления модулями и доменах хостинга в Workbench описаны в [ErisPulse Workbench](../ecosystem/workbench.md).

### Поддерживаемые типы отправки

| Тип | Описание | Группа entry-point |
|------|------|----------------|
| Модуль (Module) | Расширение функциональности бота, реализация бизнес-логики | `erispulse.module` |
| Адаптер (Adapter) | Подключение к новым платформам сообщений | `erispulse.adapter` |

## Быстрая публикация

Весь процесс состоит из трех шагов: настройка проекта → публикация на PyPI → отправка в магазин модулей.

### 1. Настройка pyproject.toml

Убедитесь, что в директории проекта есть `pyproject.toml` и `README.md`, и настройте entry-points в зависимости от типа:

#### Модуль

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "Описание функциональности модуля"
requires-python = ">=3.10"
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
requires-python = ">=3.10"

[project.entry-points."erispulse.adapter"]
"myplatform" = "MyAdapter:MyAdapter"
```

> **Важно**: рекомендуется, чтобы имя пакета начиналось с `ErisPulse-`, чтобы пользователи могли легко распознать пакеты экосистемы ErisPulse. Ключ entry-point (например, `"MyModule"`) будет использоваться как имя модуля в SDK.

### 2. Публикация на PyPI

```bash
# Сборка и публикация (требуется учетная запись PyPI)
pip install build twine
python -m build
python -m twine upload dist/*
```

После успешной публикации проверьте установку:

```bash
pip install ErisPulse-MyModule
```

### 3. Отправка в магазин модулей (ErisPulse Workbench)

Включение и аутентификация модуля в магазине выполняется через **ErisPulse Workbench**: **[https://workbench.erisdev.com/](https://workbench.erisdev.com/)**. После отправки модуль поступает в репозиторий индекса через `repository_dispatch`, и после выполнения workflow модуль появляется в магазине (обычно в течение нескольких минут). Вход в Workbench, токены, присвоение принадлежности и домены хостинга подробно описаны в [ErisPulse Workbench](../ecosystem/workbench.md).

#### Способ 1: Отправка через веб-интерфейс (рекомендуется для первого использования)

1. Откройте Workbench и войдите с помощью учетной записи **GitHub / Codeberg** (модули, опубликованные ранее, можно найти на странице модуля и выбрать «Присвоить принадлежность»).
2. В левом меню выберите «Отправить новый модуль» → заполните форму: имя / тип (module · adapter) / имя пакета PyPI / описание (не менее 10 символов) / автор / адрес репозитория (github.com или codeberg.org) / категория (1 Инструменты · 2 Развлечения · 3 Управление · 4 Уведомления · 5 ИИ · 6 Платформы · 7 Анализ) / теги / минимальная версия SDK.
3. Отправка модуля в магазин происходит сразу, и он помечается как «Не проверено» (это означает, что модуль еще не прошел официальную проверку, и при установке пользователи получат предупреждение о риске, требующее подтверждения); после прохождения аутентификации статус изменится на «Проверено».

#### Способ 2: Автоматическая отправка через API (для CLI / CI-сценариев)

**① Создание токена доступа**: на странице «Открытые интерфейсы → Токены доступа» Workbench → заполните имя → «Создать токен». Формат: `epat_` + 40 шестнадцатеричных символов, **отображается только один раз**; для аккаунтов с двухфакторной аутентификацией можно выбрать «Без динамического кода», после чего для чувствительных интерфейсов больше не потребуется `totp_code`.

**② Правила вызова**:

```http
Authorization: Bearer epat_…
Content-Type: application/json
```

Тело запроса должно быть **UTF-8-кодированным JSON**. В терминале Windows по умолчанию используется кодировка GBK, и при отправке китайских символов в UTF-8 байтах сервер отклонит запрос (ошибка `415 ENCODING_INVALID` с указанием проблемного поля) — сначала выполните `chcp 65001`, или сохраните тело запроса в файле с кодировкой UTF-8 и отправьте с помощью `curl --data-binary @body.json`.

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

**④ Запросы и управление**: `GET /api/modules/ops?name=MyModule&type=module` для проверки статуса отправки/проверки; `POST /api/modules/manage` для редактирования / подтверждения / удаления; `POST /api/modules/batch` для массовых операций. Полный список эндпоинтов доступен в встроенном «Документе использования» Workbench (токены / присвоение принадлежности / управление модулями / FAQ).

### 4. Управление опубликованным модулем

Войдите в Workbench → «Список модулей» → на странице модуля вы можете редактировать описание, репозиторий, теги и т.д. (номер версии автоматически синхронизируется с PyPI), удалить модуль, запросить присвоение принадлежности; в API используйте эндпоинты `manage` / `batch`.

> Модуль, только что отправленный, может появиться в списке через несколько минут.

## Обновление опубликованного модуля

1. Обновите `version` в `pyproject.toml`
2. Снова соберите и загрузите: `python -m build && python -m twine upload dist/*`
3. Магазин модулей автоматически синхронизирует последнюю версию с PyPI

Пользователи могут обновить модуль с помощью `epsdk upgrade MyModule`.

## Проверочный список перед публикацией

Перед отправкой на PyPI проверьте следующие пункты:

### Качество кода

- [ ] Все публичные API имеют аннотации типов (подписи функций и возвращаемые значения)
- [ ] Все публичные методы имеют строку документации (в формате `"""..."""`, включая `:param` / `:return` / `:raises`)
- [ ] Проходит проверку `ruff check` (без предупреждений)
- [ ] Крытие тестами ≥ 80%
- [ ] Проходит все тесты `pytest`

### Совместимость

- [ ] В `pyproject.toml` указана минимальная версия SDK: `dependencies = ["ErisPulse>=x.y.z"]`
- [ ] В `get_meta()` в `ModuleMeta(min_sdk_version="x.y.z")` указана минимальная версия SDK для запуска (для адаптеров — классовая переменная `min_sdk_version`; для драйверов — переменная пакета; для расширений CLI — классовая переменная подкласса `Command`) — при низкой версии SDK в среде пользователя фреймворк будет явно сообщать об ошибке и пропускать модуль на этапе загрузки, а не генерировать трудноотслеживаемые исключения во время выполнения
- [ ] Тестировано на Python 3.10 / 3.11 / 3.12 / 3.13
- [ ] Тестировано на целевой операционной системе (Windows / Linux / macOS, если применимо)
- [ ] Нет циклических импортов зависимостей

### Конфигурация

- [ ] Если используется декларативная конфигурация (с `ConfigClass` + `BaseConfig` / `BotAccountConfig`), поля конфигурации имеют `description` (рекомендуется в формате i18n) и метаданные `ui`
- [ ] Если зарегистрированы ключи перевода i18n, они покрывают все 5 языков (zh-CN / zh-TW / en / ja / ru)
- [ ] Чувствительные поля помечены `secret=True`

### Документация

- [ ] `README.md` содержит инструкции по установке и базовые примеры использования
- [ ] `README.md` объясняет способ конфигурирования (пример файла конфигурации + переменные окружения)
- [ ] `CHANGELOG.md` содержит все изменения
- [ ] Адаптер обновил документацию по функциональности платформы (поддерживаемые типы Send, типы событий и т.д.)

### Публикация

- [ ] Номер версии в `pyproject.toml` обновлен
- [ ] Сборка прошла успешно: `python -m build`
- [ ] Загружен на PyPI: `python -m twine upload dist/*`
- [ ] Установка прошла успешно: `pip install ErisPulse-xxx && epsdk run`

## Тестирование в режиме разработки

До официальной публикации можно протестировать локально в режиме редактирования:

```bash
epsdk install -e /path/to/MyModule
# или
pip install -e /path/to/MyModule
```

## Часто задаваемые вопросы

### Обязательно ли имя пакета начинается с `ErisPulse-`?

Нет, это не обязательно, но настоятельно рекомендуется. Это помогает пользователям распознавать пакеты экосистемы ErisPulse на PyPI.

### Можно ли зарегистрировать несколько модулей в одном пакете?

Да. В `entry-points` можно настроить несколько пар ключ-значение:

```toml
[project.entry-points."erispulse.module"]
"ModuleA" = "MyPackage:ModuleA"
"ModuleB" = "MyPackage:ModuleB"
```

### Сколько времени занимает проверка?

Обычно от 1 до 3 рабочих дней. Вы можете проверить статус проверки в «Моих модулях» в магазине модулей.

## Распространение приложений через Docker-образы

Если ваше приложение не подходит для публикации на PyPI (например, содержит приватные зависимости или требует предварительной настройки среды), вы можете опубликовать Docker-образ через **GitHub Container Registry (GHCR)**, чтобы другие пользователи могли запускать его с помощью `docker pull`.

### Сценарии применения

- У вас есть **полное приложение бота** (модуль + конфигурация + скрипт запуска), которое вы хотите распространять одним кликом
- Модуль/адаптер зависит от **приватных пакетов** или имеет специальный процесс установки, который не подходит для PyPI
- Вы хотите предоставить **готовое решение для развертывания**, чтобы снизить порог входа для пользователей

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

Если модулю требуются дополнительные системные зависимости (например, клиент SSH), добавьте их после `RUN uv pip install`:

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*
```

> `erispulse/erispulse:latest` уже включает ErisPulse, ErisPulse-Dashboard, среду выполнения Python и uv, их не нужно устанавливать повторно.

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

> `GITHUB_TOKEN` предоставляется автоматически GitHub Actions, создавать ключ вручную не нужно.

### 3. Запуск сборки

Сборка запускается при отправке кода или создании тега:

```bash
# Отправка на ветку main запускает сборку
git push origin main

# Или создание тега запускает сборку
git tag v1.0.0
git push origin v1.0.0
```

Также можно запустить вручную на странице **Actions** репозитория.

### 4. Настройка образа как публичного

По умолчанию образы GHCR являются **private**, чтобы другие пользователи могли получать их без входа, необходимо изменить на **Public** в настройках GitHub:

1. Перейдите в репозиторий → **Packages** → нажмите на соответствующий пакет
2. **Package settings** → **Danger Zone** → **Change visibility** → **Public**

### 5. Использование пользователем

После завершения сборки пользователь может запустить образ одной командой:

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

### Одновременная публикация в Docker Hub

Расширьте workflow, добавив вход в Docker Hub до входа в GHCR и в `images` укажите адрес Docker Hub:

```yaml
      - name: Вход в Docker Hub
        uses: docker/login-action@v3
        with:
          registry: docker.io
          username: ${{ secrets.DOCKERHUB_USERNAME }}
          password: ${{ secrets.DOCKERHUB_TOKEN }}

      - name: Извлечение Docker-метаданных
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: |
            docker.io/<your-dockerhub-username>/my-bot
            ghcr.io/${{ github.repository_owner }}/my-bot
```

> Необходимо добавить `DOCKERHUB_USERNAME` и `DOCKERHUB_TOKEN` в **Settings → Secrets** репозитория.

### Docker-образ vs PyPI-публикация

| Характеристика | Docker-образ (GHCR) | Публикация на PyPI |
|------|---------------------|-----------|
| Способ распространения | `docker pull` для запуска | `pip install` + ручная настройка |
| Область применения | Полное приложение/решение | Отдельный модуль/адаптер |
| Приватные зависимости | Поддерживается изначально | Требует приватного PyPI-источника |
| Магазин модулей | Не применимо | Можно отправить в магазин модулей |
| Многоархитектурность | Поддерживает amd64/arm64 | Независим от архитектуры |

Эти два способа не исключают друг друга — вы можете одновременно публиковать модуль на PyPI в магазине модулей и предоставлять готовый Docker-образ через GHCR.

## Дальнейшие действия

### Проверка качества перед публикацией

- [Модульные тесты (ErisPulse-Testing)](testing.md) — используйте автоматические тесты для проверки контрольного списка выше
- [Лучшие практики модуля](modules/best-practices.md) / [Лучшие практики адаптера](adapters/best-practices.md) — завершающие инженерные шаги перед публикацией

### После публикации: как заставить пользователей использовать

- [CLI-команды](../user-guide/cli-reference.md) — действия пользователей `epsdk install` / `epsdk upgrade`
- [Руководство по функциональности платформы](../platform-guide/README.md) — место, где авторы адаптеров должны поддерживать документацию платформы