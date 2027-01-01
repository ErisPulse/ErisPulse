# `ErisPulse.CLI.commands.create` 模块

---

## 模块概述


Create 命令实现

脚手架工具，快速创建 Module / Adapter / CLI 扩展 / Driver 项目模板

---

## 类列表


### `class CreateCommand(Command)`

create 命令

脚手架工具，快速创建 Module / Adapter / CLI 扩展 / Driver 项目模板


#### 方法列表


##### `_camel_to_snake(name: str) -> str`（staticmethod）

**内部方法** 将 PascalCase/CamelCase 名称转换为 snake_case。

---


##### `_to_converter_name(name: str) -> str`（staticmethod）

**内部方法** 根据适配器名称生成转换器类名。

---


##### `_to_package_name(name: str) -> str`（staticmethod）

**内部方法** 根据组件名称生成 Python 包名（erispulse_<snake>）。

---


##### `_validate_name(name: str) -> bool`（staticmethod）

**内部方法** 名称以字母开头，仅含字母、数字和下划线。

---


##### `_write_project_gitignore(project_dir: Path) -> None`（staticmethod）

**内部方法** 写入项目忽略规则，保留已有文件。

---


##### `_scaffold_text(name: str) -> dict[str, str]`（staticmethod）

**内部方法** 获取当前语言文案并替换组件名称占位符。

---


##### `add_arguments(parser: ArgumentParser) -> None`

注册脚手架命令参数。
- **parser** (`ArgumentParser`): 当前命令的参数解析器。

**返回值** (`None`): 无返回值。

---


##### `execute(args: Namespace) -> None`

创建模块、适配器、CLI 扩展、驱动或可发布插件项目。
- **args** (`Namespace`): 已解析的脚手架命令参数。

**返回值** (`None`): 无返回值。

---


##### `_interactive_select_type() -> str`

交互式选择创建类型（Module / Adapter / CLI / Driver / Pack）

**返回值** (`str`): 返回 "module" / "adapter" / "cli" / "driver" / "pack"

---


##### `_select_driver_category() -> str`

交互式选择驱动类目（storage / client / server）

**返回值** (`str`): 返回 "storage" / "client" / "server"

---


##### `_ask_missing(args, field_name: str, prompt_text: str, default: str = '') -> str`

获取参数值，若缺失则交互式提示输入

- **args** (`Any`): 解析后的命令参数对象
- **field_name** (`str`): 参数字段名
- **prompt_text** (`str`): 提示文本
- **default** (`str`): 默认值 (默认: "")

**返回值** (`str`): 获取到的参数值

---


##### `_create_pack(args)`

将本地插件（plugins/ 目录）转换为可发布的标准项目结构

交互式选择插件目录中的插件，识别类型（模块/适配器）后输入包元信息，
输出含 pyproject.toml（entry-point 按插件类型生成）与插件源码的完整
项目目录，可直接 ``pip install -e .`` 或打包发布。

- **args** (`Any`): 解析后的命令参数对象

**返回值** (`None`): 无返回值

---


##### `_create_module(args, name: str)`

创建 Module 项目脚手架

- **args** (`Any`): 解析后的命令参数对象
- **name** (`str`): 模块名称

**返回值** (`None`): 无返回值

---


##### `_create_module_local(args, name: str)`

创建本地插件（--local）：生成 plugins/ 目录结构，免打包安装

- **args** (`Any`): 解析后的命令参数对象
- **name** (`str`): 模块名称

**返回值** (`None`): 无返回值

---


##### `_create_adapter_local(args, name: str)`

创建本地适配器插件（--local）：生成 plugins/ 目录结构，免打包安装

- **args** (`Any`): 解析后的命令参数对象
- **name** (`str`): 适配器名称

**返回值** (`None`): 无返回值

---


##### `_create_adapter(args, name: str)`

创建 Adapter 项目脚手架

- **args** (`Any`): 解析后的命令参数对象
- **name** (`str`): 适配器名称

**返回值** (`None`): 无返回值

---


##### `_create_cli(args, name: str)`

创建 CLI 扩展项目脚手架（Command 子类 + erispulse.cli.commands 入口点）

- **args** (`Any`): 解析后的命令参数对象
- **name** (`str`): 组件名称

**返回值** (`None`): 无返回值

---


##### `_create_driver_storage(args, name: str)`

创建存储驱动项目脚手架（ConfigClass/I18nClass/Dialect/Storage + register）

- **args** (`Any`): 解析后的命令参数对象
- **name** (`str`): 组件名称

**返回值** (`None`): 无返回值

---

