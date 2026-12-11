from dataclasses import dataclass, field

# 推荐根导入（2.10+）：常用符号直接从 ErisPulse 根包导入，
# 深路径（ErisPulse.Core.* 等）仍保持兼容
from ErisPulse import (
    SDK,
    BaseConfig,
    BaseI18n,
    BaseModule,
    Depends,
    Event,
    Field,
    I18nKey,
    Model,
    ModuleMeta,
    command,
    message,
    notice,
    relationship,
)
from ErisPulse.runtime import off_cleanup, on_cleanup


class Main(BaseModule):
    """
    MyModule模块示例

    这是一个自定义模块示例，继承自BaseModule基类
    使用声明式配置管理（ConfigClass），通过 self.cfg 实时读取配置
    同时演示了通过 I18nClass 声明翻译键的推荐写法
    """

    # 配置类以嵌套类形式声明（需 @dataclass 装饰），框架自动识别 ConfigClass
    @dataclass
    class ConfigClass(BaseConfig):
        """
        MyModule 模块配置

        docstring 中用 :ivar 字段名: 描述 声明的字段说明，
        会在未写 metadata description 时自动作为字段描述（注释/schema 兜底）
        :ivar max_history: 保留的最大历史记录条数
        """

        welcome_message: str = field(
            default="欢迎添加我为好友！",
            metadata={
                "description": "新好友欢迎消息",
                "ui": {"widget": "text", "group": "basic", "order": 1},
            },
        )
        echo_enabled: bool = field(
            default=True,
            metadata={
                "description": "是否启用回显命令",
                "ui": {"widget": "switch", "group": "basic", "order": 2},
            },
        )
        debug_mode: bool = field(
            default=False,
            metadata={
                "description": "调试模式（输出详细日志）",
                "ui": {"widget": "switch", "group": "advanced", "order": 3},
            },
        )
        # 类型化容器：成员类型自动进入面板 schema（list 控件免手写 ui.item），
        # 加载期按元素类型规范化（标量转换），校验递归检查成员
        watched_users: list[str] = field(
            default_factory=list,
            metadata={
                "description": "关注用户列表（platform:user_id）",
                "ui": {"group": "advanced", "order": 4},
            },
        )
        # example 字段：默认不写入 config.toml（不落盘），仅记录在 config.full.example
        # 运行时走默认值，用户在示例文件中按需复制到 config.toml 后生效
        max_history: int = field(
            default=100,
            metadata={"example": True, "min": 1, "max": 1000},
        )

    # 翻译键集合以嵌套类形式声明，框架自动识别 I18nClass 并注册到 i18n 系统
    # 属性名会与模块名拼接为完整键路径（如 MyModule.greeting）
    class I18nClass(BaseI18n):
        """MyModule 翻译键声明

        此处省略 ``key=``，由属性名 + 类名前缀自动派生完整键
        （如 ``module.MyModule.greeting``）。等价写法是显式传
        ``key=...``（CLI 脚手架模板采用该风格），二者效果一致。
        """

        greeting_prompt: I18nKey = I18nKey(
            default="Please enter your name:",
            zh_CN="请输入你的名字:",
            en="Please enter your name:",
            ja="あなたの名前を入力してください:",
            ru="Пожалуйста, введите ваше имя:",
            zh_TW="請輸入你的名字:",
        )
        greeting: I18nKey = I18nKey(
            default="Hello, {name}! Nice to meet you.",
            zh_CN="你好，{name}！很高兴认识你。",
            en="Hello, {name}! Nice to meet you.",
            ja="こんにちは，{name}さん！はじめまして。",
            ru="Привет, {name}! Рад знакомству.",
            zh_TW="你好，{name}！很高興認識你。",
        )
        timeout_hint: I18nKey = I18nKey(
            default="Timeout, please try again.",
            zh_CN="等待超时，请重试。",
            en="Timeout, please try again.",
            ja="タイムアウトしました。もう一度試してください。",
            ru="Время ожидания истекло, попробуйте снова.",
            zh_TW="等待逾時，請重試。",
        )

    def __init__(self, sdk: SDK = None):
        self.sdk = sdk
        self.logger = self.sdk.logger.get_child("MyModule")
        # 存储后端（sqlite/mysql/postgres 由配置决定）；异步 handler 内推荐 await self.storage.aget/aset(...)
        self.storage = self.sdk.storage
        self.adapter = self.sdk.adapter
        # 工具模块模式示例：托管的外部回调（记名到调用方模块）
        self._subscribers: dict[str, list] = {}

        self.logger.info("MyModule 初始化完成")

    @staticmethod
    def get_meta() -> ModuleMeta:
        """
        返回模块介绍元信息（推荐返回 ModuleMeta 配置类实例，与 get_load_strategy 对齐）

        services 字段（可选）：对外服务白名单（模块间调用契约）。声明后其他模块可通过
        `await sdk.module.call("MyModule", "get_welcome_message")` 调用白名单内方法；
        缺省时公开方法全开放（开发者无感，限制由用户通过 scope.actions 配置）。

        dict 形态可为每个服务声明 description 与 parameters 参数提示（均支持 i18n 字典），
        供 `sdk.module.services()` 服务目录（AI 智能体发现能力的主要入口）消费；
        未声明的参数自动取方法 docstring 的 :param: 行。
        """
        return ModuleMeta(
            name="MyModule",
            description="自定义模块示例",
            version="1.0.0",
            author="ErisDev",
            group="示例",
            tags=["示例", "demo"],
            services=[
                {
                    "name": "get_welcome_message",
                    "description": "返回欢迎消息",
                    "parameters": {"name": "可选的用户名，空串返回默认欢迎语"},
                },
                # 简单形态：介绍与参数提示自动取 docstring（首行 / :param: 行）
                "subscribe",
            ],
        )

    @staticmethod
    def get_load_strategy():
        """
        返回模块加载策略
        """
        from ErisPulse.loaders import ModuleLoadStrategy
        return ModuleLoadStrategy(
            lazy_load=False,
            priority=100,
            # 依赖声明（可选，2.8.0+）：缺失依赖的模块会被跳过加载；
            # 被依赖模块卸载/热重载时，本模块将级联卸载/重载
            # depends=["OtherModule"],
        )

    async def get_welcome_message(self, name: str = "") -> str:
        """
        对外服务（provides 白名单内）：返回欢迎消息

        其他模块通过 `await sdk.module.call("MyModule", "get_welcome_message", "Alice")`
        调用本方法；执行期间框架自动将 owner 归因到 MyModule。

        :param name: 可选的用户名
        :return: 组装后的欢迎消息
        """
        msg = self.cfg.welcome_message
        return f"{msg}（{name}）" if name else msg

    async def subscribe(self, callback) -> str:
        """
        对外服务（工具模块模式示例）：托管外部回调并接入归属权清理

        其他模块在自己的 on_load 中调用 `sdk.MyModule.subscribe(cb)`，或经
        `await sdk.module.call("MyModule", "subscribe", cb)` 调用均可——
        on_cleanup 自动识别调用方模块名。
        调用方模块被卸载 / 禁用时框架自动回调 `_drop_subscriber`，
        本模块抛弃其句柄，保证对方实例可被正常回收（框架联动清理）。

        :param callback: 外部回调（同步/异步均可）
        :return: 解析并记名的归属者（调用方模块名）
        """
        owner = on_cleanup(self._drop_subscriber)
        self._subscribers.setdefault(owner, []).append(callback)
        self.logger.info(f"已托管 {owner} 的回调")
        return owner

    def _drop_subscriber(self, owner: str):
        """归属清理钩子：对方模块被卸载/禁用时由框架自动调用，抛弃其句柄"""
        self._subscribers.pop(owner, None)

    async def on_load(self, event: dict) -> bool:
        """
        当模块被加载时调用

        :param event: 事件内容
        :return: 处理结果
        """
        await self._register_commands()
        await self._register_message_handlers()

        # 后台任务推荐使用 self.spawn()（2.8.0+）：
        # 任务自动归属本模块，模块卸载时框架在 on_unload 之后兜底取消，
        # 防止任务持有 self 引用导致模块无法被回收
        self.spawn(self._background_poll())

        self.logger.info(f"模块已加载: {event}")
        return True

    async def _background_poll(self):
        """示例后台任务：模块卸载时会被框架兜底取消"""
        import asyncio

        while True:
            await asyncio.sleep(60)

    async def on_unload(self, event: dict) -> bool:
        """
        当模块被卸载时调用

        :param event: 事件内容
        :return: 处理结果
        """
        # 注销本模块登记的归属清理钩子，避免钩子表持有 self
        off_cleanup(self._drop_subscriber)
        self.logger.info(f"模块已卸载: {event}")
        return True

    def on_config_update(self, old_config, new_config):
        """配置热更新回调"""
        self.logger.info("模块配置已热更新")
        if old_config:
            self.logger.info(f"旧配置: {old_config}")
        self.logger.info(f"新配置: {new_config}")

    async def _register_commands(self):
        """注册命令处理器"""
        # 命令权限（可选）：permission 为调用函数，返回 True 才执行命令；
        # master=True 限定框架主人（仅开发者默认值，用户可在命令覆写配置
        # ErisPulse.event.overrides.command.<module>.<cmd>.master = true/false 覆写收紧或放开）；
        # 跨命令的用户黑白名单用命令 ACL
        # （ErisPulse.event.overrides.acl 或 overrides.acl.set(name, allow/deny)，命令名支持 glob）；
        # 模块级可用性 / 事件准入 / 出站限制由作用域 scope 管理（用户可控）
        @command("hello", help="发送问候消息")
        async def hello_command(event: Event):
            await event.reply("Hello World!")
            sender = event.get_sender()
            self.logger.info(f"收到来自 {sender['user_id']} 的hello命令")

        @command("help", aliases=["h"], help="显示帮助信息")
        async def help_command(event: Event):
            help_text = command.help()
            await event.reply(help_text)

        @command("echo", help="回显消息", usage="/echo <内容>")
        async def echo_command(event: Event):
            # 实时读取配置（每次访问都反映最新值）
            cfg = self.cfg
            if not cfg.echo_enabled:
                return

            args = event.get_command_args()

            if not args:
                await event.reply("请提供要回显的内容")
            else:
                response = " ".join(args)
                await event.reply(response)

        @command("interactive", help="交互式命令示例", usage="/interactive")
        async def interactive_command(event: Event):
            from ErisPulse import i18n
            await event.reply(i18n.t("MyModule.greeting_prompt"))

            # 会话定时提醒：30 秒无回复则温和催一次（用户回复自动取消）
            event.remind(30, "（还在吗？直接输入名字就好啦）")

            reply = await event.wait_reply(timeout=60)

            if reply:
                name = reply.get_text()
                await event.reply(i18n.t("MyModule.greeting", name=name))
            else:
                await event.reply(i18n.t("MyModule.timeout_hint"))

        # 声明式参数与选项（推荐写法）：args= 声明位置参数、options= 声明选项，
        # 框架自动完成类型转换并按名注入处理器参数；用户输入错误时框架自动
        # 回复本地化提示与用法（/help 也会自动展示参数用法），无需手写解析。
        # 类型支持 str / int / float / bool / literal(枚举) / duration(时长) / rest(剩余文本)
        @command(
            "roll",
            args="<count:int> [sides:int=6]",
            options={"verbose": "-v/--verbose", "label": "--label"},
            help="掷骰子示例",
        )
        async def roll_command(event: Event, count: int, sides: int = 6, verbose: bool = False, label: str = ""):
            import random

            total = sum(random.randint(1, sides) for _ in range(count))
            prefix = f"[{label}] " if label else ""
            detail = f"（详细模式：{count} 次 {sides} 面骰）" if verbose else ""
            await event.reply(f"{prefix}掷了 {count} 次 {sides} 面骰，总点数：{total}{detail}")

        # 命令治理（推荐写法）：冷却 / 限流 / 废弃一行声明，替代手写计时与窗口。
        # 键粒度 user（默认）/ session / global；命中默认静默丢弃，*_reply= 可选回复。
        # 时长语法与 args= 的 duration 一致（"1d" / "1h30m"）；限流为滑动窗口 "次数/窗口"。
        @command(
            "daily",
            cooldown="1d",
            cooldown_key="user",
            cooldown_reply="今天已签到",
            help="每日签到示例（冷却声明）",
        )
        async def daily_command(event: Event):
            await event.reply("签到成功！")

        @command(
            "search",
            rate_limit="5/minute",
            rate_limit_key="user",
            usage_limit="100/day",
            usage_limit_key="user",
            help="搜索示例（限流 + 配额声明）",
        )
        async def search_command(event: Event):
            # rate_limit= 滑动窗口防瞬时刷屏（秒/分钟级）；
            # usage_limit= 自然周期业务配额（当日 0 点起算，次日自动重置）——
            # 两者语义不同可同时声明（冷却先判，均位于权限与参数解析通过之后）
            await event.reply("搜索结果")

        # 依赖注入（推荐写法）：公共依赖抽为函数，处理器以 Depends(...) 声明，
        # 框架在调用前自动以上下文对象调用依赖函数并按名注入。
        # 可用于命令 / 事件处理器 / 生命周期钩子 / SSE 路由全部注入点
        async def get_user_name(event: Event):
            return event.get_user_name() or event.get_user_id()

        # 模块持久化状态（2.11+ 推荐）：self.state 是自动带
        # module.state.MyModule. 前缀的 KV 视图，模块卸载重载后仍在——
        # 「计数器 / 开关 / 上次运行时间」这类小状态无需建表或裸写 storage 键
        @command("counter", help="计数器示例（self.state 持久化）", usage="/counter [reset]")
        async def counter_command(event: Event):
            args = event.get_command_args()
            if args and args[0] == "reset":
                self.state.set("counter", 0)
                await event.reply("计数器已重置为 0")
                return

            count = self.state.get("counter", 0) + 1
            self.state.set("counter", count)
            await event.reply(f"本模块已执行该命令 {count} 次（重启不丢失）")

        # 数据模型（ORM，可选）：继承 Model 声明字段即得自动建表与 CRUD，
        # 后端由 ErisPulse.storage.backend 配置决定（sqlite/mysql/postgres 透明切换）
        class NoteRecord(Model):
            __tablename__ = "mymodule_notes"

            id: int = Field(primary_key=True, autoincrement=True)
            content: str = Field(max_length=255)
            created_by: str = Field(default="")
            created_at: float = Field(auto_now_add=True)   # 插入时自动打点（浮点纪秒）

            # has-many：外键（note_id）声明在对方表 → 返回查询集，
            # await note.attachments.all() / .count() / .create(note 补全主键)
            attachments = relationship("NoteAttachment", foreign_key="note_id")

        class NoteAttachment(Model):
            __tablename__ = "mymodule_note_attachments"

            id: int = Field(primary_key=True, autoincrement=True)
            note_id: int = Field(foreign_key="mymodule_notes.id")
            url: str = Field(max_length=255)

            # belongs-to：外键声明在本表 → await att.note 直接得到 NoteRecord 或 None
            note = relationship("NoteRecord", foreign_key="note_id")

        async def _init_note_tables():
            """建表（幂等）：模块加载时调用一次；关系用法见上方 relationship 注释"""
            await NoteRecord.create_table()
            await NoteAttachment.create_table()

        await _init_note_tables()

        @command("greet", args="[name:str]", help="问候示例（依赖注入）")
        async def greet_command(event: Event, name: str = "", user_name=Depends(get_user_name)):
            target = name or user_name
            await event.reply(f"你好，{target}！")

        # 附件直取（2.13+）：get_files() 解析当前事件全部媒体段为框架 ep: 资源，
        # get_file() 取首个附件，二者共享按事件实例缓存的解析结果（重复调用不重复下载）；
        # ErisPulse.file.inbound_pin = true 时事件构造即后台预取，此处优先复用预取结果
        @command("files", help="取当前消息附件并回发首张图片", usage="/files")
        async def files_command(event: Event):
            attachments = await event.get_files()   # 全部附件（data 字节载荷）
            first = await event.get_file()          # 首个附件（无附件时为 None）
            if first is None:
                await event.reply("当前消息没有附件")
                return
            self.logger.info(f"收到 {len(attachments)} 个附件，首个：{first['name']}")
            # 回发 ep: 框架 file_id：Send.Image 经框架文件映射归一为本地资源后交适配器上传
            await event.send_chain().Image(first["file_id"])

    async def _register_message_handlers(self):
        """注册消息和通知处理器"""
        @message.on_private_message()
        async def private_message_handler(event: Event):
            cfg = self.cfg
            if cfg.debug_mode:
                self.logger.info(f"收到私聊消息，发送者: {event.get_user_nickname()}, 内容: {event.get_text()}")

        @message.on_group_message()
        async def group_message_handler(event: Event):
            if event.is_at_message():
                mentions = event.get_mentions()
                self.logger.info(f"收到@消息，被@的用户: {mentions}")
                await event.reply("我收到了你的@消息！")

        # pattern（glob 通配符）/ regex（正则）二选一：不匹配的消息不会触发
        # 处理器节流（推荐写法）：throttle= 声明防刷屏——同键事件在间隔内
        # 至多处理一条，其余静默丢弃；与 pattern= / regex= 条件叠加生效；
        # debounce=（窗口内只执行最后一条）语义互斥，同声明注册期报错
        @message.on_message(pattern="签到*", throttle="5s", throttle_key="user")
        async def signin_handler(event: Event):
            await event.reply("签到成功")

        @message.on_message(regex=r"\d+\s*元")
        async def price_handler(event: Event):
            await event.reply(f"收到金额：{event.get_text()}")

        @notice.on_friend_add()
        async def friend_add_handler(event: Event):
            self.logger.info(f"新好友添加: {event.get_user_nickname()}")

            # 实时读取配置
            cfg = self.cfg
            await event.reply(cfg.welcome_message)

    def hello(self):
        """可以被其他模块调用的方法"""
        self.logger.info("Hello World!")
        # 其它模块可以通过 sdk.MyModule.hello() 调用此方法
