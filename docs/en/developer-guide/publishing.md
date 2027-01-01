# Publishing and Module Store Guide

> [!TIP]
> **When to read this**: When publishing your work to PyPI / the Module Store. Skip if not needed, as it does not affect the use of other features.

Publish your developed module or adapter to the ErisPulse Module Store, allowing other users to easily discover and install it.

## Overview of the Module Store

The ErisPulse Module Store is a centralized module registry. Users can browse, search, and install community-contributed modules and adapters via the CLI tool.

### Browsing and Discovery

```bash
# List all available packages remotely
epsdk list-remote

# View only modules
epsdk list-remote -t modules

# View only adapters
epsdk list-remote -t adapters

# Force refresh the remote package list
epsdk list-remote -r
```

You can also visit the [ErisPulse official website](https://www.erisdev.com/#market) or the "Module List" section of [ErisPulse Workbench](https://workbench.erisdev.com/) to browse the module store online. For all features related to account management, module management, and hosting domains, see [ErisPulse Workbench](../ecosystem/workbench.md).

### Supported Submission Types

| Type | Description | Entry-point Group |
|------|-------------|-------------------|
| Module | Extends bot functionality, implements business logic | `erispulse.module` |
| Adapter | Connects to new message platforms | `erispulse.adapter` |

## Quick Publishing

The entire process requires only three steps: configure the project → publish to PyPI → submit to the module store.

### 1. Configure pyproject.toml

Ensure the project directory contains `pyproject.toml` and `README.md`, and configure entry-points according to the type:

#### Module

```toml
[project]
name = "ErisPulse-MyModule"
version = "1.0.0"
description = "Module function description"
requires-python = ">=3.11"
license = { text = "MIT" }
authors = [ { name = "yourname" } ]
dependencies = [
    "ErisPulse>=2.0.0",
]

[project.entry-points."erispulse.module"]
"MyModule" = "MyModule:Main"
```

#### Adapter

```toml
[project]
name = "ErisPulse-MyAdapter"
version = "1.0.0"
description = "Adapter function description"
requires-python = ">=3.11"

[project.entry-points."erispulse.adapter"]
"myplatform" = "MyAdapter:MyAdapter"
```

> **Note**: Package names are recommended to start with `ErisPulse-` for easy identification by users. The key name of the entry-point (e.g., `"MyModule"`) will be the access name of the module in the SDK.

### 2. Publish to PyPI

```bash
# Build + Publish (requires a PyPI account)
pip install build twine
python -m build
python -m twine upload dist/*
```

After successful publication, verify installation:

```bash
pip install ErisPulse-MyModule
```

### 3. Submit to the Module Store (ErisPulse Workbench)

Module inclusion and authentication are unified and managed by **ErisPulse Workbench**: **[https://workbench.erisdev.com/](https://workbench.erisdev.com/)**. After submission, a `repository_dispatch` event is triggered to the module index repository, and the workflow completes within minutes, adding it to the store. For login, tokens, ownership claims, and hosting domains in Workbench, see [ErisPulse Workbench](../ecosystem/workbench.md).

#### Method 1: Web Submission (Recommended for First Use)

1. Open Workbench and log in with a **GitHub / Codeberg** account (for legacy modules, you can claim ownership on the module details page).
2. Click "Submit New Module" on the left → fill in the form: name / type (module · adapter) / PyPI package name / description (≥10 characters) / author / repository address (github.com or codeberg.org) / category (1 Tool · 2 Entertainment · 3 Management · 4 Notification · 5 AI · 6 Platform · 7 Analysis) / tags / minimum SDK version.
3. Submitting will take effect immediately and mark it as "Unverified" (indicating it has not been officially reviewed; users will receive a risk prompt requiring confirmation upon installation); after passing "Certification Review," it will be marked as "Verified."

#### Method 2: API Submission (CLI / CI scenarios)

**① Generate Access Token**: In Workbench, go to "Open Interface → Access Tokens" → fill in the name → "Generate Token." The format is `epat_` + 40 hexadecimal digits, **displayed only once** upon generation; accounts with two-step verification can check "No TOTP Code" to disable TOTP requests for sensitive interfaces.

**② Request Convention**:

```http
Authorization: Bearer epat_…
Content-Type: application/json
```

The request body must be **UTF-8 encoded JSON**. Windows terminals default to GBK, and Chinese characters will be written as non-UTF-8 bytes, which the server will reject (error `415 ENCODING_INVALID` will be reported with the problematic field) — first execute `chcp 65001`, or save the request body as a UTF-8 file and submit using `curl --data-binary @body.json`.

**③ Submit Module**:

```bash
curl -X POST https://workbench.erisdev.com/api/modules/submit \
  -H "Authorization: Bearer epat_…" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "MyModule",
    "type": "module",
    "package": "ErisPulse-MyModule",
    "description": "Module description, at least 10 characters",
    "author": "Your Name",
    "repository": "https://github.com/you/MyModule",
    "category": 1,
    "tags": ["Tool"],
    "i18n": ["zh", "en"],
    "min_sdk_version": ">=2.7.0"
  }'
```

**④ Query and Manage**: Use `GET /api/modules/ops?name=MyModule&type=module` to check submission and review status; use `POST /api/modules/manage` to edit, promote, or delete; use `POST /api/modules/batch` for batch operations. The full endpoint list is available in the built-in "Usage Documentation" in Workbench (tokens / ownership claims / module management / FAQ).

### 4. Manage Published Modules

Log in to Workbench "Module List" → your module details page, where you can edit description, repository, tags, etc. (version numbers are automatically synced from PyPI), delete modules, or initiate ownership claims; on the API side, use the `manage` / `batch` endpoints.

> Newly submitted modules may take a few minutes to appear in the list.

## Update Published Modules

1. Update the `version` in `pyproject.toml`
2. Rebuild and upload: `python -m build && python -m twine upload dist/*`
3. The module store will automatically sync the latest version from PyPI

Users can upgrade using `epsdk upgrade MyModule`.

## Pre-Publish Checklist

Before pushing to PyPI, please confirm the following items one by one:

### Code Quality

- [ ] All public APIs have type annotations (function signatures and return values)
- [ ] All public methods have docstrings (`"""..."""` format, including `:param` / `:return` / `:raises`)
- [ ] Passed `ruff check` (no warnings)
- [ ] Test coverage ≥ 80%
- [ ] All `pytest` tests passed

### Compatibility

- [ ] `pyproject.toml` declares the minimum SDK version: `dependencies = ["ErisPulse>=x.y.z"]`
- [ ] The minimum SDK version at runtime is declared in `get_meta()`'s `ModuleMeta(min_sdk_version="x.y.z")` (for adapters, use class attribute `min_sdk_version`; for drivers, use package-level attribute; for CLI extensions, use class attribute of `Command` subclass) — if the user's environment SDK is too low, the framework will report an error during loading and skip it, rather than causing hard-to-locate runtime exceptions
- [ ] Tested on Python 3.11 / 3.12 / 3.13 / 3.14 / 3.15
- [ ] Tested on target operating systems (Windows / Linux / macOS, as applicable)
- [ ] No circular import dependencies

### Configuration

- [ ] If using declarative configuration (`ConfigClass` + `BaseConfig` / `BotAccountConfig`), configuration fields have `description` (recommended in i18n format) and `ui` metadata
- [ ] If i18n translation keys are registered, all 5 languages are covered (zh-CN / zh-TW / en / ja / ru)
- [ ] Sensitive fields are marked with `secret=True`

### Documentation

- [ ] `README.md` has installation instructions and basic usage examples
- [ ] `README.md` explains the configuration method (configuration file example + environment variables)
- [ ] `CHANGELOG.md` records all changes
- [ ] Adapter updates include platform feature documentation (supported Send types, event types, etc.)

### Publishing

- [ ] `pyproject.toml` version number has been updated
- [ ] Build passed: `python -m build`
- [ ] Pushed to PyPI: `python -m twine upload dist/*`
- [ ] Installation verified: `pip install ErisPulse-xxx && epsdk run`

## Development Mode Testing

Before formal release, you can test locally using editable mode:

```bash
epsdk install -e /path/to/MyModule
# or
pip install -e /path/to/MyModule
```

## Frequently Asked Questions

### Does the package name have to start with `ErisPulse-`?

Not mandatory, but strongly recommended. This helps users identify packages in the ErisPulse ecosystem on PyPI.

### Can one package register multiple modules?

Yes. Multiple key-value pairs can be configured in `entry-points`:

```toml
[project.entry-points."erispulse.module"]
"ModuleA" = "MyPackage:ModuleA"
"ModuleB" = "MyPackage:ModuleB"
```

### How long does the review take?

Typically within 1-3 working days. You can check the verification status in the module store "My Modules" section.

## Distributing Applications via Docker Images

If your application is not suitable for publishing to PyPI (e.g., it includes private dependencies or requires a pre-configured environment), you can distribute it via a **GitHub Container Registry (GHCR)** Docker image, allowing other users to `docker pull` and launch it with one click.

### Applicable Scenarios

- You have a **complete robot application** (module + configuration + entry script) and want to distribute it with one click
- Your module/adapter depends on **private packages** or has a special installation process unsuitable for PyPI
- You want to provide an **out-of-the-box deployment solution** to lower the user's usage threshold

### 1. Create Dockerfile

Based on the ErisPulse official image, just add your module:

```dockerfile
FROM erispulse/erispulse:latest

LABEL org.opencontainers.image.title="ErisPulse-MyModule" \
      org.opencontainers.image.description="Module description" \
      org.opencontainers.image.url="https://github.com/yourname/ErisPulse-MyModule" \
      org.opencontainers.image.source="https://github.com/yourname/ErisPulse-MyModule"

COPY pyproject.toml README.md ./
COPY MyModule/ ./MyModule/

RUN uv pip install --system -e .
```

If your module requires additional system dependencies (e.g., SSH client), add them after `RUN uv pip install`:

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*
```

> `erispulse/erispulse:latest` already includes ErisPulse, ErisPulse-Dashboard, Python runtime, and uv, so there is no need to install them again.

### 2. Create GitHub Actions Workflow

In `.github/workflows/docker-publish.yml`, create:

```yaml
name: Publish Docker Image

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
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Set up QEMU (multi-architecture support)
        uses: docker/setup-qemu-action@v3

      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@v3

      - name: Login to GitHub Container Registry
        uses: docker/login-action@v3
        with:
          registry: ${{ env.REGISTRY }}
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Extract Docker metadata
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}
          tags: |
            type=semver,pattern={{version}}
            type=semver,pattern={{major}}.{{minor}}
            type=raw,value=latest

      - name: Build and push Docker image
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

> `GITHUB_TOKEN` is automatically provided by GitHub Actions, no need to create a secret manually.

### 3. Trigger Build

Push code or tag to trigger automatic build:

```bash
# Push to main branch to trigger
git push origin main

# Or tag to trigger
git tag v1.0.0
git push origin v1.0.0
```

You can also trigger manually on the GitHub repository's **Actions** page.

### 4. Set Image as Public

GHCR images are private by default. You need to set them to Public in GitHub so other users can pull without logging in:

1. Go to the repository → **Packages** → click the corresponding Package
2. **Package settings** → **Danger Zone** → **Change visibility** → **Public**

### 5. User Usage

After the build is complete, users can start with `docker run` in one line:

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

Or use `docker-compose.yml`:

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

### Publish Simultaneously to Docker Hub

Extend the workflow, add Docker Hub login before the login step, and add Docker Hub address to `images`:

```yaml
      - name: Login to Docker Hub
        uses: docker/login-action@v3
        with:
          registry: docker.io
          username: ${{ secrets.DOCKERHUB_USERNAME }}
          password: ${{ secrets.DOCKERHUB_TOKEN }}

      - name: Extract Docker metadata
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: |
            docker.io/<your-dockerhub-username>/my-bot
            ghcr.io/${{ github.repository_owner }}/my-bot
```

> You need to add `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` in the repository **Settings → Secrets**.

### Docker Image vs PyPI Publishing

| Feature | Docker Image (GHCR) | PyPI Publishing |
|-------|---------------------|-----------------|
| Distribution Method | `docker pull` to run instantly | `pip install` + manual configuration |
| Suitable Scope | Complete applications/solutions | Single modules/adapters |
| Private Dependencies | Natively supported | Requires private PyPI source |
| Module Store | Not applicable | Can be submitted to the module store |
| Multi-architecture | Supports amd64/arm64 | Architecture-agnostic |

The two methods are not mutually exclusive—you can publish your module to the module store via PyPI while also providing an out-of-the-box Docker image via GHCR.

## Next Steps

### Ensure Quality Before Publishing

- [Module Testing (ErisPulse-Testing)](testing.md) — Use automated testing to run through the checklist above first
- [Module Best Practices](modules/best-practices.md) / [Adapter Best Practices](adapters/best-practices.md) — Engineering finishing touches before publishing

### Make It Usable for Users After Publishing

- [CLI Commands](../user-guide/cli-reference.md) — User-side `epsdk install` / `epsdk upgrade` behavior
- [Platform Features Guide](../platform-guide/README.md) — Landing point for adapter authors to maintain platform documentation