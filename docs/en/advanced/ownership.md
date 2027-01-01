# Ownership (Owner) System

> [!TIP]
> **When to read this**: when troubleshooting resource leaks, understanding the unload/cleanup chain, or declaring owned resources. Skip if not needed; it won't affect other features.

> **After reading you will know**: how the owner context automatically assigns resources, a full view of owned resources, the complete cleanup sequence during unload/disable, and which resources are not cleaned up with unload (design boundaries).
>
> **This article does not cover**: when resources "take effect" (see [Scope](scope.md)); recommended writing style for background tasks and forced cancellation boundaries (see [Lifecycle Management · Background Task Ownership and Automatic Cancellation](lifecycle.md#后台任务归属与自动取消)).

Ownership is the foundation for plug-and-play modules: all framework resources registered during module loading are automatically named, and all are reclaimed with a single click when the module is unloaded/disabled—module authors only need to declare resources, without writing manual cleanup logic.

> **Related systems**: Scope determines "whether resources take effect" during event dispatching, while ownership determines "who owns the resources and who gets cleaned up on unload" during the lifecycle. For more details on scope, see [Unified Control Plane (Scope)](scope.md); for background tasks, see [Lifecycle Management](lifecycle.md#后台任务归属与自动取消).

{!--< tips >!--}
1. Ownership is automatically recorded at the **moment of registration** via `current_owner`, requiring zero changes to module code.
2. Unload/Disable share the same cleanup chain (`_cleanup_module_registrations`), where failure in each step only triggers a warning, not interruption.
3. User-configured resources (persistent overrides / scope rules / command ACLs) are **not** cleaned up with module unload.
4. External handles hosted by utility modules can be attached to the cleanup chain via `on_cleanup(cb)`; when the other module is unloaded, the callback is automatically triggered (see [Guide to Utility Modules](#工具模块指南托管其它模块的句柄)).
{!--< /tips >!--}

## Owner Context Mechanism

The owner is passed through the context variable `current_owner` (`ErisPulse.runtime.context`):

```python
from ErisPulse.runtime import owner_scope, get_current_owner

with owner_scope("MyModule"):
    # All resources registered within this interval are automatically assigned to MyModule
    assert get_current_owner() == "MyModule"
```

The framework automatically injects the owner at the following times (module/adapter code does not need to manually wrap):

| Timing | Owner Value | Location |
|------|----------|------|
| Module `load()` | Module name | Instance + `on_load` throughout |
| Adapter `start()` / `restart()` | Platform name | Adapter startup throughout |
| `activate_on` lazy-load stub registration | Module name | Placeholder command/processor registration |
| Event handler execution | Processor's owning module name | handler / command entry re-injected |
| Entry script (`__main__`) top-level direct call to registration API | `__main__` (entry owner) | Implicit assignment when no owner context, see next section |

Re-injection during execution means that command processors declared in `on_load` that call registration APIs (e.g., `sdk.adapter.on()`, `overrides.*.set(persist=False)`) during their runtime are also automatically assigned to the module.

### Implicit Assignment for Entry Scripts

Embedded writing (directly writing handlers in `main.py`) has no module/adapter to carry it. When the top-level of the entry script directly calls registration APIs without an owner context, it is assigned to the entry owner `__main__`, overriding: commands, event handlers, `sdk.adapter.on()` / `middleware`, routes (decorators and `register_*_route`), route middlewares and home entries, lifecycle hooks, log subscriptions, master identity provider, custom session types, platform event method injection, conversation recovery factories, and connection registrations.

- **Recovery**: `ownership.reclaim("__main__")` recovers all at once; `sdk.uninit()` executes it automatically, and repeated `init()` / `uninit()` in the same process does not accumulate.
- **Visibility**: `ownership.counts("__main__")` checks registered resources; the entry owner persists with the process and is not counted in orphan scans.
- **Scope**: Resources from the entry script do not participate in module-level scope filtering (behavior is consistent with pre-assignment).
- **Execution**: During the entry handler's runtime, `current_owner == "__main__"`, and any background tasks derived from it are assigned to the entry owner.

Boundary: assignment only recognizes the **direct caller**—only when directly registered in the top level of the entry script, or within functions/handlers defined in the entry script, is it assigned. Resources registered in other files imported from the entry script (e.g., `handlers.py`) remain unassigned and need to be explicitly wrapped with `owner_scope("name")` for cleanup; background tasks created outside handlers have no assignment and are canceled by `sdk.uninit()`'s global fallback; route decorators still require explicit namespaces (`@sdk.router.get("MyApi", "/path")`).

### bind_owner: Embedding Assignment into Callbacks and Thread Entrances

`owner_scope` applies to code blocks; `bind_owner(fn)` embeds the context "into" the function itself—capturing `current_owner` at the moment of packaging, and thereafter, regardless of who or from which thread or event loop it is called, it executes with the original owner. New threads default to an empty context (Timer/watcher/third-party thread pool trigger paths `current_owner` is None), and tasks created within them do not enter the assignment table, so they cannot be canceled during module unload (one of the sources of cross-loop residue); after being packaged, assignment travels with it:

```python
from ErisPulse.runtime import bind_owner

class MyModule(BaseModule):
    async def on_load(self, event):
        # Before handing off to a third-party scheduler/thread pool, wrap it first:
        external_scheduler.submit(bind_owner(self._poll))

    async def _poll(self):
        # During runtime, current_owner == "MyModule", and it can be correctly reclaimed during unload
        ...
```

- `async` functions remain `async`, and owner is effective across all `await`; regular functions are only effective during synchronous execution.
- The framework's own entry points (`self.spawn()` / command handlers) are already automatically assigned ownership; this function is only used for **trigger paths outside the framework** (external schedulers, `threading.Timer`, callback registries, etc.).

## Full View of Owned Resources

All resources registered within the module's loading context are recorded and automatically reclaimed during unload/disable:

| Resource | Registration Method | Cleanup Call |
|------|----------|----------|
| Command | `@command()` / command dict declaration | `command.unregister_by_owner()` |
| Event Handler | `@message` / `@notice` / `@request` / `@meta` | `handler.unregister_by_owner()` |
| Adapter Event Listener | `sdk.adapter.on()` / `raw=True` | `adapter.unregister_handlers_by_owner()` |
| Adapter Middleware | `@sdk.adapter.middleware` | Same as above |
| Routes (HTTP/WS/SSE) | `router.http()` / `websocket()` / `sse()` | Dual fallback by namespace + owner |
| Route Middleware | `@router.middleware()` / `add_middleware()` | `router.unregister_all_by_owner()` |
| Dashboard Home Entry | `router.register_home_entry()` | `unregister_home_entries_by_owner()` |
| Custom Session Type | `register_custom_type()` | `unregister_custom_types_by_owner()` |
| Platform Event Method Injection | `register_event_method()` / `register_event_mixin()` | `unregister_event_methods_by_owner()` (automatically reclaimed during module unload, old closures no longer leak) |
| Background Task | `self.spawn()` | `cancel_owner_tasks()` |
| External Assignment Cleanup Hook (Utility Module Hosting) | `runtime.on_cleanup(cb)` | `run_owner_cleanups()` (triggered within the unload/disable/adapter shutdown chain) |
| Lifecycle Hook | `lifecycle.register()` | `lifecycle.unregister_by_owner()` |
| Master Identity Provider | `master.provider` | `master.unregister_by_owner()` |
| i18n Translation Key | `I18nClass` declaration (domain=module name) | `i18n.unregister_domain()` |
| Event Override (Runtime) | `overrides.*.set(persist=False)` | `overrides.unregister_by_owner()` |
| Interactive Session (wait_reply waiting / lease) | `event.wait_reply()` / `sdk.interaction.acquire()` | `interaction.cancel_by_owner()` (the waiting party immediately receives cancellation) |
| Context Data | `runtime/context` recorded by owner | Precise cleanup by module |

Corresponding resources on the adapter side (with platform name as owner) are reclaimed by `_cleanup_adapter_resources` during adapter `shutdown()` / `restart()`, plus:

| Resource | Cleanup Call |
|------|----------|
| Adapter's own `on()` handlers and middleware | `adapter.unregister_handlers_by_owner(platform)` |
| Platform Event Method Extension (`EventMixin`) | `unregister_platform_event_methods(platform)` |
| Custom Session Type | `unregister_custom_types_by_owner(platform)` |
| Interactive Session (wait_reply / lease suspended on this platform) | `interaction.cancel_by_platform(platform)` |
| i18n Translation Domain (domain=configuration key) | `i18n.unregister_domain(配置键)` |
| Fine-grained Namespace Route | `router.unregister_all_by_owner(platform)` |
| External Assignment Cleanup Hook | `run_owner_cleanups(platform)` |
| Resources registered via `track()` | `release_owner_tracked(platform)` |

## Unload/Disable Cleanup Sequence

`unload()` and `disable()` share the same cleanup chain (each step is independently try/except, failure only logs, **does not interrupt subsequent cleanup**):

```mermaid
flowchart TD
    A["unload / disable"] --> B["on_unload()（超时保护）"]
    B --> C["兜底取消后台任务（cancel_owner_tasks）"]
    C --> C1["外部归属清理钩子<br/>（工具模块 on_cleanup 登记，run_owner_cleanups 触发）"]
    C1 --> D["_cleanup_module_registrations<br/>＝ 归属权门面 ownership.reclaim_sync()"]
    D --> D1["i18n 翻译域"]
    D1 --> D2["路由：命名空间 + owner 兜底<br/>（按路由对象同一性精确删除，<br/>含中间件 / 首页入口）"]
    D2 --> D3["适配器事件处理器 / 中间件"]
    D3 --> D4["命令 + 事件处理器"]
    D4 --> D5["自定义会话类型"]
    D5 --> D5b["平台事件方法注入"]
    D5b --> D6["运行时事件覆写（persist=False）"]
    D6 --> D7["主人身源 provider"]
    D7 --> D8["生命周期钩子"]
    D8 --> E["移除 SDK 属性 + 懒加载代理"]
    E --> F["自动轻审计：孤儿 owner 告警"]
```

`sdk.uninit()` at exit has another global fallback: all adapters shutdown → all modules unload → `router.stop()` (clear routes/middleware/home entries) → `cancel_all_background_tasks()` → clear event handlers and hooks.

## Unified Ownership Facade (ownership)

The sixteen steps of the cleanup chain converge under the unified ownership facade `ErisPulse.Core.ownership`, with four verbs covering "unregister, count, scan, audit"—the `*_by_owner` unregister functions of subsystems remain unchanged, serving as internal implementations of the facade:

| Verb | Purpose |
|------|------|
| `ownership.reclaim(owner)` | Unregister all resources under owner (task cancellation → cleanup hooks → registered resources; asynchronous complete version) |
| `ownership.reclaim_sync(owner)` | Unregister registered resources (synchronous version, for synchronous unload paths) |
| `ownership.counts(owner=None)` | Read-only count resources under owner (None for all owners) |
| `ownership.orphans()` | Orphan scan: resources registered while owner has been unregistered (concrete list of leaks) |
| `ownership.audit(owner, deep=)` | Leak audit report (count + orphan + optional gc instance普查) |

```python
from ErisPulse.Core import ownership

ownership.reclaim_sync("MyModule")       # {'commands': 1, 'routes_http': 2, ...}
ownership.counts("MyModule")             # Count of registered resources
ownership.orphans()                      # [{"owner": "ghost", "total": 2, ...}]
```

**Audit Entry**:

- **Automatic light audit** after unload/reload: discovering orphan owner resources triggers a WARNING alert (zero overhead count scan).
- `sdk.module.audit(name, deep=True)`: Module instance gc普查—when an instance cannot be recycled, it provides the referencing type (locating "who holds the old instance"); global pause overhead, only used for explicit troubleshooting.
- Deep普查 is an explicit operation, not set by configuration keys, and does not perform automatic repair.

## Nested Lifecycle (ownership.nest)

> This feature requires ErisPulse **2.12+**.

Allows one module (parent) to host another batch of owners (children), with the parent being reclaimed, the children are reclaimed as a whole. Typical scenarios: running sub-plugins inside a script engine module, dashboard hosting panel extensions, utility modules hosting external registry entries.

```python
from ErisPulse.Core import ownership

ownership.nest("ScriptEngine", "ScriptEngine.plugin_a")
ownership.nest("ScriptEngine", "ScriptEngine.plugin_b")

ownership.nested_children("ScriptEngine")
# frozenset({"ScriptEngine.plugin_a", "ScriptEngine.plugin_b"})

ownership.unnest("ScriptEngine", "ScriptEngine.plugin_a")
```

| Item | Convention |
|----|------|
| Reclaim Order | Children before parents; same level in reverse registration order (later registered first reclaimed) |
| Reclaim Scope | Resource level (tasks / connections / routes / commands / tracked resources / cleanup hooks), **does not trigger child's module-level `on_unload`** |
| Loop Detection | `nest` rejects self-loop and existing reverse chain, returns `False` and alerts |
| Child Dies First | Child reclaimed independently (via `reclaim` / `reclaim_sync`) automatically `unnest`, parent side does not retain dangling relationship |
| Timeout | Single child reclaim is constrained by `CLEANUP_CALLBACK_TIMEOUT_SECS`; timeout alerts, removes parent-child relationship and continues |
| Observability | `ownership.counts(parent)` increases `nested` count; `ownership.orphans()` does transitive closure for nesting relationships, orphaned relationships from parent's disappearance are still exposed |

**Why not trigger child's `on_unload`**: Complete module unload needs to go through manager-level process (lazy proxy, sdk attributes, event broadcast), while `ownership` facade only handles resource cleanup, cross-layer calls introduce unload lock re-entry risk. If child's `on_unload` is needed, the parent should explicitly call it in its own `on_unload`:

```python
await self.sdk.module.unload(child, reason="cascade")
```

Synchronous entry (e.g., `sdk.module.disable`) first marks asynchronous cascade, background tasks reclaim child resources; `reclaim_sync` only self-cascades child's registered resources when no asynchronous cascade is in progress.

## Hot Reload Failure Rollback

Hot reload is "**snapshot before unload → automatic recovery on failure → replay on_load**": if the new version has syntax errors, missing dependencies, or fails to load, the old instance and registration state (registered entries, sdk attributes, sys.modules entries) are automatically restored, and the `on_load` of the old instance is replayed within the ownership context (with `reason` as `"rollback"`), reconnecting external resources broken during the unload phase; after completion, the `module.rollback` event is emitted (payload `{module_name, success}`).

Adapter hot reload failure also restores the old registration state; if the old instance was in running state and the old startup task has ended, it will replay `start()` after rollback, and emit the `adapter.rollback` event (payload `{adapter_name, replayed, success}`). Disconnection/offline unload side effects are irreversible. Replay and `adapter.rollback` events require ErisPulse **2.12+**.

Boundary explanation:

- If replay fails or times out, it only alerts, does not rollback rollback—the old instance stays in the "ended" state (consistent with behavior before 2.11.2), and logs will clearly indicate this.
- Third-party manual caching of references to old instances during runtime is not in the restore range.
- If the target package has been unloaded (entry-point disappeared), it is considered a successful unload, and no rollback is performed.
- The `on_unload` payload carries `reason` (`unload` / `reload` / `disable` / `cascade` / `dormant` / `load-failed`), and modules can delay closing resources that need to survive across reloads during `reload`.

The complete capabilities, cross-loop semantics, and module-side rules of hot reload are described in the next section.

## Hot Reload Boundaries

Hot reload can replace code, rebuild registration, and rollback failed reloads—it's **not a process restart**. It recycles only the **runtime resources registered in the ownership system**; resources not belonging to any owner, user configuration semantics data, and third-party library internal cached references will not disappear with reload.

### Capability Boundaries

| Object | Behavior After Reload | Explanation |
|------|-----------|------|
| Module code / class definition | Supported, re-imported | Old `sys.modules` entries are cleared |
| `on_unload` / `on_load` | Supported, triggered in order | On failure rollback, replay `on_load` (see previous section) |
| Commands / handlers / routes / lifecycle hooks | Supported, automatically unregistered and re-registered | Cleared through the ownership cleanup chain |
| `spawn_background` / `spawn_later` / `spawn_thread` | Supported, canceled by owner | Threads are only registered for observation, cannot be forcibly killed |
| Any `asyncio.create_task` on the main loop | Supported, automatically assigned and canceled | Task factory interception (including internally created by third-party libraries) |
| Tasks spawned on the storage bridge loop | Supported, automatically assigned and canceled | Bridge loop also has a task factory installed |
| Resources registered via `ownership.track()` | Supported, `release()` called | Loop-bound resources out of reach of task factory |
| `on_cleanup` hooks | Supported, triggered | Utility modules use this to discard hosted handles |
| Persistent overrides (`persist=True`) / configuration files | Not processed, retained | User assets |
| Third-party library internal cached object references | Not processed | Framework does not see them, modules need to manually dereference |
| Modules' own `new` event loops / raw threads | Not recycled | See the following rules |

### Three-Tier Resource Governance

1. **Seamless Interception Layer**—Event loop-level task factory. Any task creation within the owner context is automatically assigned, covering the main loop and storage bridge loop.
2. **Ownership-based Scheduling Layer**—`spawn_background` / `spawn_later` / `spawn_thread`.
3. **Cooperative Registration Layer**—`ownership.track()` / `on_cleanup()`, used for structurally out-of-reach resources (Loop-bound connection pools, third-party clients).

### Event Loop Boundaries

| Loop | Who Creates | Task Factory Installed | Purpose |
|------|--------|-----------|------|
| Main Loop | `sdk.run()` / `sdk.init()` | Already installed | All business code |
| Storage Bridge Loop | `AsyncBridge` (first synchronous storage call) | Already installed | Background execution of synchronous storage APIs |
| Temporary Loop | `spawn_background` fallback | Not installed, closed after use | Last resort when main loop is not ready |

**Temporary loop is a last resort**: it blocks the calling thread synchronously, and subtasks spawned internally after the loop is closed are lost (logs have `temp_loop_fallback` warning). Seeing this warning indicates that the module scheduled a background task at the wrong time.

**Cross-loop cancellation is best effort**: `cancel_owner_tasks` finds tasks on other still-running loops, uses `call_soon_threadsafe` to submit cancellation and logs a `cross_loop_task_residual` warning, but **does not wait** for their completion (cross-loop waiting is unsafe). Seeing this warning should check if a custom event loop was created.

**Cancellation waiting has an upper limit**: `cancel_owner_tasks` sends cancellation to tasks on the same loop and waits at most the timeout period before returning. If a task swallows `CancelledError`, it will not be waited indefinitely; the task will remain until it finishes or the process exits—handlers and background tasks should not swallow cancellation.

### Module-side Rules

```python
# Recommended
spawn_background(self._poll())            # Owned background task
spawn_later(30, lambda: self._cleanup())  # Owned delayed task
spawn_thread("poller", self._loop_body)   # Owned thread (entry automatically carries owner)
ownership.track(pool)                     # Explicitly register Loop-bound resource
await sdk.storage.aget(key)               # Directly use asynchronous API in asynchronous context

# Avoid
asyncio.create_task(self._poll())         # Bare call: no reference easily garbage collected
asyncio.new_event_loop()                  # Custom loop: ownership system cannot reach
threading.Thread(target=self._loop_body)  # Bare thread: no owner context at entry
self._storage.get(key)                    # Synchronous call to storage in asynchronous context: blocks main loop
```

### Troubleshooting Checklist

1. Is there a `cross_loop_task_residual` in logs? → Resources are on a custom loop.
2. Is there a `temp_loop_fallback` in logs? → Background tasks were scheduled before the main loop was ready.
3. Is there a `attached to a different loop` error? → Check if a custom loop was created or if a connection object was reused across loops.
4. Does `ownership.orphans()` have output? → Resources under an owner are still alive after unload.

## Design Boundaries: Resources Not Cleaned on Unload

Ownership only recycles **runtime resources registered by module code**. The following resources belong to **user configuration semantics** (control is with the user, possibly intentionally configured), and remain persistent after module unload:

| Resource | Semantics | Explanation |
|------|------|------|
| `overrides.*.set(persist=True)` | Persistent override | Written to configuration file, effective across restarts; not deleted on module unload (user explicitly configured) |
| `scope.set_action()` and other scope rules | Permission control plane | Managed by user/Dashboard, not removed when module is unloaded |
| `overrides.acl.set(persist=True)` | Command ACL | Same as above |
| Conversation `save()` persistence | Multi-turn conversation archive | Data assets are not cleaned up |

Runtime temporary writes (`persist=False`) are recycled with the owner—**persistence or not is the boundary between "user assets" and "module runtime state"**.

## Internal Implementation: How Ownership Works

**In one sentence**: The attribution chain (contextvar propagation) determines "who is responsible," and the cancellation chain (task registration table) determines "whether it can be canceled on unload"—both chains operate independently, and correct resource cleanup requires both.

The ownership system consists of **two independent chains**; understanding their division of labor is the premise for troubleshooting ownership issues.

### Attribution Chain (contextvar Propagation)

`runtime/context.py`'s `current_owner` and other ContextVar are responsible for **attribution**—"which owner is responsible for resources registered or calls initiated at this moment." The propagation rules follow Python contextvars semantics:

| Execution Path | Context Propagates | Attribution Result |
|---------|----------------|---------|
| Synchronous call chain / `await` chain | ✅ Propagates | Correct attribution |
| `owner_scope` within `asyncio.create_task` | ✅ Propagates (task copies context at creation) | Framework calls within the task are correctly attributed |
| `run_in_executor` / raw thread | ❌ Does not propagate | Attribution lost |
| Custom event loop | ❌ Does not propagate | Attribution lost |

> Attribution ≠ Registration: Context propagation only affects "who is responsible," whether a resource can be cleaned up depends on whether it entered the following cancellation chain.

### Cancellation Chain (Task Registration Table)

`runtime/tasks.py`'s `_owner_tasks` registration table is responsible for **lifecycle management**—"which unfinished tasks belong to which owner, and are uniformly canceled on unload." Ways for tasks to enter the registration table:

1. **Explicit Scheduling**: `spawn_background()` / `self.spawn()` → captures `current_owner` at creation (or explicitly via `owner=` parameter) → registers into the table;
2. **Task Factory Automatic Registration** (2.8.3): `install_owner_task_factory()` is installed into the main event loop at framework startup—**any** task creation (including `create_task` inside third-party libraries) passes through the factory, reads `current_owner`, and registers if not None.

The registration table self-cleans: each task carries a `done_callback`, and is removed from the table upon completion, with no leaks.

### Cancellation Sequence (Module Unload)

```
module.unload()
  → on_unload(event)                    # Module self-cleanup (with timeout protection as a fallback)
  → Framework unregisters commands/events/hooks/routes for this owner
  → cancel_owner_tasks(owner)           # Task registration table as a fallback for cancellation
      → Cancel each task individually (excluding the task itself executing the cancellation logic)
      → await gather(pending, timeout)  # Wait for recycling (timeout no longer blocks)
```

### Troubleshooting Approach

- **Resources not cleaned up** → Check the registration table: `get_owner_tasks("MyModule")` contains the task; if not, the registration path did not go through the attribution chain (import phase / thread / independent loop), refer to the table above to locate.
- **Incorrect attribution** → Check `get_current_owner()` at the error moment; for asynchronous delayed execution (callbacks/tasks), attribution is taken from the context at creation time, not execution time.

## Module Author Guide

### Recommended Writing Style

```python
from ErisPulse import sdk
from ErisPulse.Core.Event import command
from ErisPulse.runtime import owner_scope, spawn_background

class MyModule(BaseModule):
    async def on_load(self, event):
        # Framework resources: automatically assigned, no manual cleanup needed
        self.task = self.spawn(self.polling())      # Background task
        sdk.router.register_home_entry("我的模块", "/my")  # Home entry

        # Module-specific resources: include in owner_scope to integrate into the ownership system
        with owner_scope("MyModule"):
            self.client.on_event(self._handle)      # Hypothetical custom registration

    async def on_unload(self, event):
        # Framework resources have been automatically reclaimed, only clean up owner_scope coverage is not needed
        await self.client.close()
```

### Precautions

- **Registration during import phase has no attribution**: Hooks/processors registered at the module top level (during import) occur before `owner_scope`, and are treated as framework-level resources (owner=None) and **not cleaned up**. Always register inside `on_load()`. The top-level registration in the entry script `__main__` is an exception: implicit attribution to the entry owner (see [Implicit Attribution in Entry Scripts](#入口脚本的隐式归属)).
- **Custom domain i18n registration**: `i18n.register(domain=...)` with a domain not equal to the module name will not be automatically reclaimed; keep the domain equal to the module name.
- **Background tasks recommended `self.spawn()`**: Since 2.8.3, bare `asyncio.create_task` will also **automatically implicitly assign** (Task Factory automatically registers, and is canceled on unload as a fallback); however, `self.spawn()` is still the recommended writing style—supports non-main loop thread scheduling back to the main loop, explicit `owner=` specification, and fire-and-forget to prevent GC. **Before version 2.8.3**, bare tasks are not assigned, and `self.spawn()` must be used.
- The cleanup chain "failure only logs": single-step cleanup exceptions do not block the cleanup of other resources, and logs at DEBUG/WARNING level are visible; enable TRACE for troubleshooting.

### Registration Timing → Attribution Result Comparison Table

| Registration Scenario | Attribution Result | Explanation |
|---------|---------|------|
| Registered via framework API (commands/events/lifecycle/routes decorators) inside `on_load()` | Attributed to module | Automatically unregistered on unload |
| Registered during import phase at module top level | **No attribution** (owner=None) | Not cleaned up; do not use |
| Top-level direct registration in entry script (`__main__`) | Attributed to entry owner `__main__` | Recycled by `sdk.uninit()`; see [Implicit Attribution in Entry Scripts](#入口脚本的隐式归属) |
| Background tasks created via `self.spawn()` | Attributed to module | Automatically canceled on unload |
| Registered via third-party API inside `owner_scope("Name")` | Attributed to module | Depends on third-party callbacks executing synchronously within scope |
| Bare `asyncio.create_task` (including `loop.create_task` / `ensure_future`) | **Automatically attributed** (Task Factory, 2.8.3+) | Reads `current_owner` at creation instant, automatically registers if owner context, and is canceled on unload as a fallback; see [Internal Implementation](#内部实现归属如何工作) |
| Tasks created inside third-party library asynchronous callbacks (aiohttp / APScheduler, etc.) | **Automatically attributed** (Task Factory, 2.8.3+) | If `current_owner` is injected during callback execution (e.g., during framework handler execution), the task is automatically registered |
| `run_in_executor` (thread pool) | **No attribution** (not asyncio.Task) | Thread is not governed by task factory, must manually manage lifecycle |
| Registration in a custom event loop | **No attribution** | Task Factory is only installed in the main loop; contextvars also do not propagate across event loops |

> Principle: **Attribution follows the `current_owner` context at the moment of registration**; any asynchronous delay, thread pool, or independent loop will deviate from this context—explicitly enter `owner_scope` when attribution is needed.

## Guide for Utility Modules: Hosting Handles of Other Modules

**Scenario**: Timers, registries, connection pools, and similar "utility modules" will hold things for other modules—when the other module calls `sdk.Cron.on_trigger(handler)` in `on_load()`, your container stores a callback pointing to the other module's instance. The framework will automatically clean up all framework resources registered by the other module, but it cannot clean up the references you **privately hold in your container**: after the other module is unloaded, your container still holds its instance, and it cannot be reclaimed by GC (memory leak, `purge` leak diagnosis reports "unreclaimable").

**Solution**: In the same function where you register the other module's things, call `on_cleanup()`, and the framework will automatically call your cleanup function when the other module is unloaded/disabled:

```python
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.runtime import off_cleanup, on_cleanup

class CronModule(BaseModule):
    def __init__(self):
        self._entries = {}  # {module name: list of callbacks for that module}

    def on_trigger(self, handler):
        # Automatically recognize the calling module name (direct call in on_load / module.call are both correct),
        # the return value is the resolved owner, which can be directly used as a naming key
        owner = on_cleanup(self._drop)
        self._entries.setdefault(owner, []).append(handler)

    def _drop(self, owner: str):
        """Automatically called by the framework when the other module is unloaded/disabled: just drop its handles"""
        self._entries.pop(owner, None)

    async def on_unload(self, event):
        off_cleanup(self._drop)  # ③ Unregister the hook before self-unload to avoid the hook table holding self
```

Framework guarantees the following behaviors:

| Focus | Behavior |
|--------|------|
| Trigger Timing | When the other module unloads/disables, or when the adapter shuts down—both occur within the framework cleanup chain, before `purge` leak diagnosis |
| Caller Identification | Direct call takes `current_owner`; called via `module.call()` takes the caller (`current_caller`); can also `on_cleanup(cb, owner="module name")` to explicitly specify. **Mandatory verification**: if owner cannot be resolved (all three sources are missing), a `ValueError` is thrown—private utility modules should register hooks within their own loading context |
| Callback Signature | `cb(owner: str)`, synchronous or asynchronous is acceptable; asynchronous has timeout protection (`CLEANUP_CALLBACK_TIMEOUT_SECS`, default 10 seconds) |
| Fault Tolerance | Single callback exception/timeout only logs, does not affect other hooks and the cleanup chain |
| Duplicate Registration | Same `(owner, callback)` is idempotent and deduplicated |

**When not needed**: If the other module registers framework resources (commands, event handlers, routes, background tasks, etc.), the framework has already automatically cleaned them up (see [Full View of Owned Resources](#归属资源全景)). Only the handles you privately hold in your container need `on_cleanup`. For a module development perspective, see the quick reference in [Best Practices · Utility Modules](../developer-guide/modules/best-practices.md#工具模块托管别人东西时要接住卸载通知).

## Related Documentation

Choose the next step based on intent:

- **Want to control "whether resources take effect" (permission plane)** → [Scope](scope.md)—ownership manages "who owns the resources and who gets cleaned up on unload," while scope manages "when resources take effect."
- **Background task / timer's fallback cancellation** → [Lifecycle Management · Background Task Ownership and Automatic Cancellation](lifecycle.md#后台任务归属与自动取消)
- **Isolate for gray release with independent owner** → [Shadow Modules and Gray Release](shadow.md)
- **Quick reference and recommended writing style from a module development perspective** → [Module Best Practices](../developer-guide/modules/best-practices.md)