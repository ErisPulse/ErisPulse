## 摘要

将 Develop/v2 的三组点分标识符安全修复回移至稳定线，发布 2.12.5（保留 2.12 基线的既有语义与 API 面）。

- `fix: 作用域含点身份 ID 改引号分段整键存取并迁移旧嵌套配置`（dev #521）
- `fix: 命令 ACL 用户标识条目支持统一匹配语法`（dev #520）
- `fix: 配置路径解析支持引号键段避免含点账户与状态键被拆层`（dev #522）

## 修复内容

1. `作用域` 含 "." 的 Bot / 会话 / 用户 ID 绑定此前被按点分路径拆层，判定取不到绑定回落 `default_allow`（fail-open）：路径改引号分段按完整 ID 单键存取，配置树与持久化同步支持引号段。
2. `命令` ACL 用户标识条目接入统一匹配语法（精确 / glob / `re:` 正则，大小写不敏感），此前按 `platform:uid` 整串字面比较导致 glob 名单静默不生效；deny 优先与 `acl_default_allow` 语义不变。
3. `配置` 点分路径解析支持引号键段：含点账户名 / 平台名 / 模块名不再被拆成嵌套表（账户静默消失、状态键错位），新增公共路径构造 `quote_config_path`。

## 迁移说明

- 作用域配置中历史因拆层产生的嵌套绑定在加载时自动拍平为含点单键并回写一次配置，同时输出 WARN 说明迁移的配置节。
- 含 "." 的身份 ID 整体作为单个键书写（如 `[ErisPulse.scope.bots.matrix."@bot:server"]`）；既有裸键路径零迁移。
- 用户标识本身含 `*` / `?` / `[` 且需字面匹配的 ACL 条目，请改写为 `re:` 转义写法。

## 门禁

- `uv run pytest`：见下
- `uv run ruff check .`：通过
- `uv run basedpyright src/ErisPulse`：0 errors
- `python -m scripts.tools check import-layers`：通过（懒导入 559 / 基线 561）
- `python -m scripts.tools check import-cycles`：通过（顶层环边 0）
- `python -m scripts.tools check i18n-locales`：五语言键集合一致
